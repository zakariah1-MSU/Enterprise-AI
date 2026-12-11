"""FastAPI web application: serves the UI and the HTTP API for chat, uploads and feedback."""

import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.aws import client
from app.config import get_settings
from app.db import audit, get_conn
from app.demo_context import Principal, principal
from app.guardrails import classify_input
from app.memory import history, list_messages, save_turn
from app.observability import initialize
from app.rag import chat
from worker.ingest import process_s3_key

# Start tracing before the app begins handling requests.
initialize()

# Directory containing this file; static assets and templates live under it.
BASE = Path(__file__).resolve().parent
app = FastAPI(title="Enterprise AI", docs_url="/api/docs")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


# --- Request bodies ---


class Upload(BaseModel):
    """Request to upload a document."""

    filename: str = Field(min_length=1, max_length=180)


class Ask(BaseModel):
    """A chat question. Omit conversation_id to start a new conversation."""

    question: str = Field(min_length=3, max_length=2000)
    conversation_id: uuid.UUID | None = None


class Feedback(BaseModel):
    """User rating of an answer: -1 (bad), 0 (neutral) or 1 (good), with an optional note."""

    document_id: str | None = None
    rating: int = Field(ge=-1, le=1)
    note: str = Field(default="", max_length=500)


# --- Routes ---


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    """Render the single-page web UI."""
    return templates.TemplateResponse(
        "index.html", {"request": request, "region": get_settings().aws_region, "mode": "single-workspace demo"}
    )


@app.get("/health/live")
def live():
    """Liveness probe: returns 200 while the process is running."""
    return {"status": "alive"}


@app.get("/health/ready")
def ready():
    """Readiness probe: returns 200 when the database answers, 503 otherwise."""
    try:
        with get_conn() as conn:
            conn.execute("SELECT 1").fetchone()
            return {"status": "ready"}
    except Exception as e:
        raise HTTPException(503, "Database Unavailable") from e


@app.post("/api/documents/upload")
def create_upload(body: Upload, p: Principal = Depends(principal)):
    """Register a new document and return a presigned S3 URL for the browser to upload it to.

    Step 1 of 2: creates a 'pending' documents row, then hands out a 5-minute
    presigned PUT URL. The client calls /api/documents/complete after uploading.
    """
    suffix = Path(body.filename).suffix.lower()
    if suffix not in (".pdf", ".docx", ".txt", ".md"):
        raise HTTPException(400, "Allowed types: PDF, DOCX, TXT, MD")
    doc_id = str(uuid.uuid4())
    # The key is built server-side from the tenant and a fresh id; the user-supplied
    # filename is never part of the S3 path (avoids path traversal / overwrites).
    key = f"tenants/{p.tenant}/incoming/{doc_id}/v1{suffix}"
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO documents(id,tenant_id,title,owner_sub,
                allowed_groups,s3_key,status,current_version)
                VALUES (%s,%s,%s,%s,%s,%s,'pending',1)""",
            (doc_id, p.tenant, body.filename, p.subject, ["workspace"], key),
        )
        audit(conn, p.subject, p.tenant, "upload_document", {"document_id": doc_id})
    url = client("s3").generate_presigned_url(
        "put_object",
        Params={"Bucket": get_settings().s3_bucket_name, "Key": key, "ContentType": "application/octet-stream"},
        ExpiresIn=300,
    )
    return {"document_id": doc_id, "upload_url": url, "headers": {"Content-Type": "application/octet-stream"}}


class CompleteUpload(BaseModel):
    """Notification that the browser finished uploading a document to S3."""

    document_id: uuid.UUID


@app.post("/api/documents/complete")
def complete_upload(body: CompleteUpload, p: Principal = Depends(principal)):
    """Ingest an uploaded document (step 2 of 2) and return once it is searchable.

    Ingestion runs synchronously inside the request, so large files hold the
    request open until parsing, embedding and indexing finish.
    """
    with get_conn() as conn:
        row = conn.execute(
            """SELECT s3_key, status FROM documents WHERE id=%s AND tenant_id=%s """, (body.document_id, p.tenant)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Document not found")
    if row["status"] == "ready":
        return {"status": "ready"}
    if row["status"] == "processing":
        raise HTTPException(409, "Already processing")
    try:
        process_s3_key(row["s3_key"])
    except Exception as e:
        raise HTTPException(502, "Ingestion Failed. check server logs and document status.") from e
    return {"status": "ready"}


@app.get("/api/documents")
def documents(p: Principal = Depends(principal)):
    """List up to 100 of the tenant's documents the caller can see (shared group or owner)."""
    # `&&` is Postgres array overlap: true if any of the caller's groups is in allowed_groups.
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id,title,status,current_version,created_at,allowed_groups FROM documents
            WHERE tenant_id=%s AND (allowed_groups && %s::text[] OR owner_sub=%s)
            ORDER BY created_at DESC LIMIT 100""",
            (p.tenant, list(p.groups), p.subject),
        ).fetchall()
    return {"documents": rows}


@app.post("/api/chat")
def ask(body: Ask, p: Principal = Depends(principal)):
    """Answer a question from the caller's authorized documents.

    Order of checks: input guardrail (blocked -> 400 + audit), then HITL routing
    (action-like requests are queued for approval instead of answered), then the
    RAG graph with conversation memory, then output-guardrail auditing.
    """
    reason = classify_input(body.question)
    if reason:
        with get_conn() as conn:
            audit(conn, p.subject, p.tenant, "guardrail_input_blocked", {"reason": reason})
        raise HTTPException(400, f"Input Guardrail blocked this request ({reason}).")
    # Human-in-the-loop: requests that look like actions are recorded for an admin
    # to review instead of being answered. Nothing is ever executed automatically.
    if get_settings().hitl_enabled and any(
        x in body.question.lower() for x in ("delete", "export", "send to", "update policy")
    ):
        with get_conn() as conn:
            row = conn.execute(
                "INSERT INTO approvals(tenant_id, requester, question, status) VALUES (%s,%s,%s,%s) RETURNING id",
                (p.tenant, p.subject, body.question, "pending"),
            ).fetchone()
            audit(conn, p.subject, p.tenant, "approval_requested", {"id": str(row["id"])})
        return {
            "answer": (
                "This request requires administrator approval before any action. Open the Approvals tab to review it."
            ),
            "sources": [],
            "status": "pending_approval",
            "approval_id": str(row["id"]),
        }
    # Continue the given conversation, or start a new one.
    conversation_id = body.conversation_id or uuid.uuid4()
    prior = history(p.tenant, conversation_id)
    result = chat(p, body.question, prior)
    save_turn(p.tenant, conversation_id, body.question, result["answer"])
    # The graph's output guardrail swaps a leaking answer for a fixed message; detect it
    # here so the block is audited and no source excerpts are returned alongside it.
    if result.get("answer") == "The response was blocked by the sensitive-data output guardrail.":
        with get_conn() as conn:
            audit(conn, p.subject, p.tenant, "guardrail_output_blocked", {"conversation_id": str(conversation_id)})
        result["status"] = "guardrail_blocked"
        result["sources"] = []
    return {**result, "conversation_id": str(conversation_id)}


@app.get("/api/conversations/{conversation_id}/messages")
def conversation_messages(conversation_id: uuid.UUID, p: Principal = Depends(principal)):
    """Return up to 100 messages of a conversation in the caller's tenant, oldest first."""
    return {"conversation_id": str(conversation_id), "messages": list_messages(p.tenant, conversation_id)}


@app.post("/api/feedback")
def feedback(body: Feedback, p: Principal = Depends(principal)):
    """Store a user's rating of an answer."""
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO feedback(tenant_id,actor,rating,note) VALUES (%s,%s,%s,%s)",
            (p.tenant, p.subject, body.rating, body.note),
        )
    return {"saved": True}


@app.get("/api/admin/metrics")
def metrics(p: Principal = Depends(principal)):
    """Return the tenant's document counts by status and feedback counts by rating."""
    with get_conn() as conn:
        docs = conn.execute(
            "SELECT status,count(*) AS total FROM documents WHERE tenant_id=%s GROUP BY status", (p.tenant,)
        ).fetchall()
        fb = conn.execute(
            "SELECT rating,count(*) AS total FROM feedback WHERE tenant_id=%s GROUP BY rating", (p.tenant,)
        ).fetchall()
    return {"documents": docs, "feedback": fb}


class ApprovalDecision(BaseModel):
    """An admin's decision on a pending approval: True approves, False rejects."""

    approve: bool


@app.get("/api/approvals")
def list_approvals(p: Principal = Depends(principal)):
    """Admin only: list the tenant's 100 most recent approval requests, newest first."""
    if not p.admin:
        raise HTTPException(403, "Admin only")
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id,requester,question,status,reviewer,created_at,reviewed_at FROM approvals
                WHERE tenant_id=%s ORDER BY created_at DESC LIMIT 100""",
            (p.tenant,),
        ).fetchall()
    return {"approvals": rows}


@app.post("/api/approvals/{approval_id}/decision")
def decide(approval_id: uuid.UUID, body: ApprovalDecision, p: Principal = Depends(principal)):
    """Admin only: approve or reject a pending request. Records the decision; executes nothing."""
    if not p.admin:
        raise HTTPException(403, "Admin only")
    # `AND status='pending'` makes the decision one-shot: a second decision matches no row -> 404.
    with get_conn() as conn:
        row = conn.execute(
            """UPDATE approvals SET status=%s,reviewer=%s,reviewed_at=now()
                WHERE id=%s AND tenant_id=%s AND status='pending' RETURNING id""",
            ("approved" if body.approve else "rejected", p.subject, approval_id, p.tenant),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Pending approval not found")
    with get_conn() as conn:
        audit(conn, p.subject, p.tenant, "approval_decided", {"id": str(approval_id), "approved": body.approve})
    # Approval is a decision record only; it never automatically executes a destructive action.
    return {"status": "approved" if body.approve else "rejected", "executed": False}


@app.get("/api/admin/guardrails")
def guardrail_metrics(p: Principal = Depends(principal)):
    """Admin only: count input/output guardrail blocks recorded in the audit log."""
    if not p.admin:
        raise HTTPException(403, "Admin only")
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT action,count(*) AS total FROM audit_events
            WHERE tenant_id=%s AND action IN ('guardrail_input_blocked','guardrail_output_blocked')
            GROUP BY action ORDER BY action""",
            (p.tenant,),
        ).fetchall()
    return {"events": rows, "mode": "deterministic_demo", "managed_bedrock_guardrails": False}
