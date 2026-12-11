"""Document ingestion worker: S3 file -> text -> chunks -> embeddings -> Pinecone.

Document status moves through: pending -> processing -> ready (or failed).
"""

import io
import logging
from pathlib import Path

from docx import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.aws import client, embed
from app.config import get_settings
from app.db import audit, get_conn
from app.observability import initialize, trace
from app.vector import upsert

initialize()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("enterprise.worker")


def parse(blob: bytes, suffix: str):
    """Extract text from a file's bytes based on its extension.

    Returns a list of ``(page_number, text)`` tuples. PDFs yield one tuple per page;
    DOCX and plain text files yield a single tuple for page 1.
    """
    if suffix == ".pdf":
        reader = PdfReader(io.BytesIO(blob))
        # extract_text() can return None for image-only pages; treat that as empty.
        return [(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]
    elif suffix == ".docx":
        doc = Document(io.BytesIO(blob))
        return [(1, "\n".join(p.text for p in doc.paragraphs))]
    # Anything else is treated as UTF-8 text.
    return [(1, blob.decode("utf-8"))]


def chunks(text, size=1200, overlap=180):
    """Split ``text`` into overlapping chunks of about ``size`` characters and yield them.

    The overlap keeps sentences that cross a chunk boundary searchable from both sides.
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size,
        chunk_overlap=overlap,
        length_function=len,
    )
    yield from splitter.split_text(text)


@trace("process_S3_key")
def process_s3_key(key):
    """Ingest the uploaded document stored at S3 ``key`` into the vector index.

    Steps: claim the document row, download and validate the file, extract and
    chunk its text, embed each chunk, upsert the vectors to Pinecone, then mark
    the document 'ready' and write an audit event. On any error the document is
    marked 'failed' and the exception is re-raised. Already-ready or in-progress
    documents are skipped.
    """
    s = get_settings()
    # Lock the row (FOR UPDATE) so two workers cannot process the same document.
    with get_conn() as conn:
        doc = conn.execute("SELECT * FROM documents WHERE s3_key=%s FOR UPDATE", (key,)).fetchone()
        if not doc or doc["status"] == "ready":
            return
        if doc["status"] not in ("pending", "failed"):
            return
        conn.execute("UPDATE documents SET status='processing' WHERE id=%s", (doc["id"],))
    try:
        obj = client("s3").get_object(Bucket=s.s3_bucket_name, Key=key)
        # Check the size twice: first the reported size, then the actual bytes read
        # (reading at most max+1 bytes so a huge object can't exhaust memory).
        if obj["ContentLength"] > s.max_upload_bytes:
            raise ValueError("Upload too large")
        blob = obj["Body"].read(s.max_upload_bytes + 1)
        if len(blob) > s.max_upload_bytes:
            raise ValueError("Upload too large")
        # Reject files with a .pdf extension that are not actually PDFs.
        if Path(key).suffix.lower() == ".pdf" and not blob.startswith(b"%PDF"):
            raise ValueError("Invalid PDF")
        pages = parse(blob, Path(key).suffix.lower())
        # Flatten into (page_number, chunk_text) pairs so each chunk keeps its page for citations.
        parts = [(page, part) for page, text in pages for part in chunks(text)]
        if not parts:
            raise ValueError("No Extractable text; Scanned PDFs need tesseract OCR")
        vectors = []
        for i, (page, part) in enumerate(parts):
            # Vector id = document:version:chunk, so a new version doesn't overwrite the old one.
            # Metadata stores the text for citations and the ACL fields used by search filters.
            vectors.append(
                {
                    "id": f"{doc['id']}:{doc['current_version']}:{i}",
                    "values": embed(part),
                    "metadata": {
                        "document_id": str(doc["id"]),
                        "title": doc["title"],
                        "page": page,
                        "text": part,
                        "owner_sub": doc["owner_sub"],
                        "allowed_groups": doc["allowed_groups"],
                    },
                }
            )
        # Keep batches small; Pinecone metadata must fit the index's limits.
        for i in range(0, len(vectors), 50):
            upsert(doc["tenant_id"], vectors[i : i + 50])
        with get_conn() as conn:
            conn.execute("UPDATE documents SET status='ready' WHERE id=%s", (doc["id"],))
            audit(
                conn,
                doc["owner_sub"],
                doc["tenant_id"],
                "ingest_ready",
                {"document_id": str(doc["id"]), "chunks": len(parts)},
            )
        log.info("Ingested document %s chunks=%d", doc["id"], len(parts))
    except Exception:
        log.exception("Ingestion failed for key %s", key)
        # Mark as failed so the document can be retried later.
        with get_conn() as conn:
            conn.execute("UPDATE documents SET status='failed' WHERE id=%s", (doc["id"],))
        raise
