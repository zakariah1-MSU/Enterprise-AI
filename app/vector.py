"""Pinecone vector store: index setup, upserts, access-controlled search and deletes.

Each tenant gets its own Pinecone namespace so data never mixes between tenants.
"""

import logging
import time
from functools import lru_cache

from pinecone import Pinecone, ServerlessSpec

from app.config import get_settings
from app.observability import trace

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def index():
    """Return a handle to the configured Pinecone index, creating it if needed.

    The result is cached, so the setup below runs only once per process. Steps:
    1. Look up the index; create a serverless cosine index if it does not exist.
    2. Check that its dimension and metric match the embedding model.
    3. Wait until the index reports ready (up to ``pinecone_ready_timeout`` seconds).
    """
    s = get_settings()
    if not s.pinecone_api_key or not s.pinecone_index_name:
        raise RuntimeError("Pinecone api key or index name is not set")
    pc = Pinecone(api_key=s.pinecone_api_key)
    name = s.pinecone_index_name

    try:
        info = pc.describe_index(name)
    except Exception as e:
        # 404 means the index does not exist yet; anything else is a real error.
        if getattr(e, "status", None) != 404:
            raise
        log.info("Creating Pinecone index %s with dimension %d, metric=cosine", name, s.embed_dim)
        try:
            pc.create_index(
                name=name,
                dimension=s.embed_dim,
                metric="cosine",
                spec=ServerlessSpec(cloud=s.pinecone_cloud, region=s.pinecone_region),
            )
        except Exception as e:
            # 409 means another process created it at the same time, which is fine.
            if getattr(e, "status", None) != 409:
                raise
        info = pc.describe_index(name)

    # An existing index must match the embedding size and similarity metric.
    if int(info.dimension) != s.embed_dim:
        raise ValueError(
            f"Pinecone index {name} dimension={info.dimension}, expected {s.embed_dim}. "
            "Use a different index name or matching EMBED_DIM."
        )
    if str(info.metric).lower() != "cosine":
        raise ValueError(f"Pinecone index {name} must use cosine metric, got {info.metric}")

    # Newly created serverless indexes take a while to come online; poll until ready.
    deadline = time.monotonic() + s.pinecone_ready_timeout
    while not pc.describe_index(name).status["ready"]:
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Pinecone index {name} was not ready within {s.pinecone_ready_timeout}s")
        time.sleep(3)
    log.info("Pinecone index %s ready", name)
    return pc.Index(name)


def namespace(tenant):
    """Return the Pinecone namespace for a tenant, isolating each tenant's vectors."""
    return f"tenant-{tenant}"


@trace("upsert")
def upsert(tenant, records):
    """Insert or update vector records (dicts with id, values and metadata) in the tenant's namespace."""
    return index().upsert(vectors=records, namespace=namespace(tenant))


@trace("search")
def search(tenant, vector, groups, owner, limit=5):
    """Find the ``limit`` chunks most similar to ``vector`` that the caller may access.

    A chunk is visible if one of the caller's ``groups`` is in its ``allowed_groups``,
    or if the caller (``owner``) owns the document. Returns a list of
    ``{'id', 'score', 'metadata'}`` dicts, best match first.
    """
    # Metadata filter that enforces document-level access control inside Pinecone.
    acl = {"$or": [{"allowed_groups": {"$in": list(groups)}}, {"owner_sub": {"$eq": owner}}]}
    result = index().query(vector=vector, top_k=limit, include_metadata=True, namespace=namespace(tenant), filter=acl)
    return [{"id": m.id, "score": m.score, "metadata": m.metadata or {}} for m in result.matches]


@trace("delete")
def delete_document(tenant, ids):
    """Delete the given vector ids from the tenant's namespace. Does nothing if ``ids`` is empty."""
    if ids:
        index().delete(ids=ids, namespace=namespace(tenant))
