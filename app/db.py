import json
from contextlib import contextmanager

import psycopg
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings


database_url = get_settings().database_url


def _libpq_url(url: str) -> str:
    """Plain postgresql:// URL for psycopg.connect (strips any SQLAlchemy driver suffix)."""
    scheme, sep, rest = url.partition('://')
    return f"{scheme.split('+')[0]}{sep}{rest}" if sep else url


def _sqlalchemy_url(url: str) -> str:
    """Force SQLAlchemy to use psycopg 3 (psycopg2 is not installed)."""
    url = _libpq_url(url)
    for prefix in ('postgresql://', 'postgres://'):
        if url.startswith(prefix):
            return 'postgresql+psycopg://' + url[len(prefix):]
    return url


engine = create_engine(_sqlalchemy_url(database_url), echo=False, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """FastAPI dependency: use with Depends(get_db), not in a `with` statement."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def get_conn():
    """Raw psycopg 3 connection for scripts and plain SQL.

    Commits on success, rolls back on error, always closes.
    """
    with psycopg.connect(_libpq_url(database_url)) as conn:
        yield conn


def audit(conn, actor, tenent, action, detail):
    conn.execute(
        'INSERT INTO audit_events (actor, tenent_id, action, detail) VALUES (%s, %s, %s, %s)',
        (actor, tenent, action, json.dumps(detail))
    )
