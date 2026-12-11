"""PostgreSQL access: SQLAlchemy sessions for the web app and raw psycopg connections for scripts."""

import json
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


from app.config import get_settings


@contextmanager
def get_conn():
    """Raw psycopg 3 connection for scripts and plain SQL.

    Commits on success, rolls back on error, always closes.
    """
    url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is missing from .env")
    with psycopg.connect(url, row_factory=dict_row, connect_timeout=10) as conn:
        yield conn


def audit(conn, actor, tenant, action, detail):
    """Record an audit event.

    Args:
        conn: Open database connection; the caller controls the transaction.
        actor: Who performed the action (user subject or service name).
        tenant: Tenant/workspace the action belongs to.
        action: Short action name, e.g. 'ingest_ready'.
        detail: JSON-serializable dict with extra information about the event.
    """
    conn.execute(
        "INSERT INTO audit_events (actor, tenant_id, action, detail) VALUES (%s, %s, %s, %s)",
        (actor, tenant, action, json.dumps(detail)),
    )
