"""Short-term conversation memory stored in the chat_messages table (Postgres)."""

import uuid

from app.config import get_settings
from app.db import get_conn


def history(tenant: str, conversation_id: uuid.UUID):
    """Return the last ``memory_turns`` turns (2 rows per turn) of a conversation, oldest first."""
    # Inner query takes the newest N rows; outer query restores chronological order for the prompt.
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT role,content FROM (
            SELECT id,role,content,created_at FROM chat_messages
            WHERE tenant_id=%s AND conversation_id=%s ORDER BY id DESC LIMIT %s
        ) recent ORDER BY id ASC""",
            (tenant, conversation_id, get_settings().memory_turns * 2),
        ).fetchall()
    return rows


def save_turn(tenant: str, conversation_id: uuid.UUID, question: str, response: str):
    """Append one question/answer pair to the conversation as a 'user' row and an 'assistant' row."""
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO chat_messages(tenant_id,conversation_id,role,content)
                        VALUES (%s,%s,'user',%s),(%s,%s,'assistant',%s)""",
            (tenant, conversation_id, question, tenant, conversation_id, response),
        )


def list_messages(tenant: str, conversation_id: uuid.UUID):
    """Return up to the first 100 messages of a conversation, oldest first, for display."""
    with get_conn() as conn:
        return conn.execute(
            """SELECT role,content,created_at FROM chat_messages
          WHERE tenant_id=%s AND conversation_id=%s ORDER BY id ASC LIMIT 100""",
            (tenant, conversation_id),
        ).fetchall()
