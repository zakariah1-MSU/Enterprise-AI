"""Initialize Atlas tables in Render PostgreSQL from infra/schema.sql.

Usage (from project root): python scripts/init_db.py
Safe to rerun: the supplied schema uses CREATE ... IF NOT EXISTS.
"""

import sys
from pathlib import Path

from app.config import get_settings
from app.db import get_conn

SCHEMA = Path(__file__).parent.parent / "infra" / "schema.sql"
# Tables that must exist after the schema runs; checked to confirm success.
REQUIRED = ("documents", "feedback", "audit_events", "approvals", "chat_messages")


def main():
    """Apply the schema and check that every required table exists.

    Returns a process exit code: 0 on success, 1 on any error.
    """
    url = get_settings().database_url
    # Catch a missing URL or one still containing placeholder text from .env.example.
    if not url or "YOUR_" in url or "USERNAME:" in url:
        print("ERROR: Set a real DATABASE_URL in the project .env file.")
        return 1
    if not SCHEMA.is_file():
        print(f"ERROR: Schema not found: {SCHEMA}")
        return 1
    print("Connecting to Render PostgreSQL (credentials hidden)...")
    try:
        with get_conn() as conn:
            # Execute as one transaction: either the schema succeeds or it rolls back.
            with conn.transaction():
                conn.execute(SCHEMA.read_text(encoding="utf-8"))
            # Verify the result. to_regclass() returns NULL when a table doesn't exist.
            with conn.cursor() as cur:
                cur.execute("SELECT current_database()")
                dbname = cur.fetchone()[0]
                cur.execute("SELECT to_regclass(%s)", ("public.chat_messages",))
                if cur.fetchone()[0] is None:
                    raise RuntimeError("chat_messages table was not created")
                for table in REQUIRED:
                    cur.execute("SELECT to_regclass(%s)", (f"public.{table}",))
                    if cur.fetchone()[0] is None:
                        raise RuntimeError(f"Missing table: {table}")
        print(f"SUCCESS: Database {dbname!r} initialized; verified {len(REQUIRED)} tables.")
        print("You can safely rerun this script. Existing rows are preserved.")
        return 0
    except Exception as exc:
        print(f"ERROR: Database initialization failed: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
