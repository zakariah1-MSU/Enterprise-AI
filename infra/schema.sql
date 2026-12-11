-- Enterprise AI database schema (PostgreSQL).
-- Idempotent: every statement uses IF NOT EXISTS, so it is safe to rerun (see scripts/init_db.py).
-- tenant_id is on every table so data can be isolated per workspace.

-- Uploaded documents and their ingestion status. One row per file in S3.
-- owner_sub and allowed_groups are copied into Pinecone metadata for access-controlled search.
CREATE TABLE IF NOT EXISTS documents (
 id uuid PRIMARY KEY, tenant_id text NOT NULL, title text NOT NULL, owner_sub text NOT NULL,
 allowed_groups text[] NOT NULL, s3_key text NOT NULL UNIQUE,
 status text NOT NULL CHECK(status IN ('pending','processing','ready','failed','retired')),
 current_version integer NOT NULL DEFAULT 1, created_at timestamptz NOT NULL DEFAULT now()
);
-- Speeds up listing a tenant's documents by status.
CREATE INDEX IF NOT EXISTS documents_acl_idx ON documents(tenant_id,status);

-- User ratings of answers: -1 = bad, 0 = neutral, 1 = good.
CREATE TABLE IF NOT EXISTS feedback (
 id bigserial PRIMARY KEY, tenant_id text NOT NULL, actor text NOT NULL,
 rating integer NOT NULL CHECK(rating BETWEEN -1 AND 1), note text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);

-- Append-only audit log of significant actions (ingestion, deletions, approvals, ...).
CREATE TABLE IF NOT EXISTS audit_events (
 id bigserial PRIMARY KEY, actor text NOT NULL, tenant_id text NOT NULL,
 action text NOT NULL, detail jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
-- Supports "latest events for a tenant" queries.
CREATE INDEX IF NOT EXISTS audit_tenant_time ON audit_events(tenant_id,created_at DESC);

-- Human-in-the-loop (HITL) review queue: questions waiting for a reviewer's decision.
CREATE TABLE IF NOT EXISTS approvals (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id text NOT NULL,
 requester text NOT NULL, question text NOT NULL, status text NOT NULL DEFAULT 'pending',
 reviewer text, created_at timestamptz NOT NULL DEFAULT now(), reviewed_at timestamptz
);
CREATE INDEX IF NOT EXISTS approvals_tenant_idx ON approvals(tenant_id,status);

-- Persistent short-term conversation memory (Aurora, no local database).
CREATE TABLE IF NOT EXISTS chat_messages (
 id bigserial PRIMARY KEY,
 tenant_id text NOT NULL,
 conversation_id uuid NOT NULL,
 role text NOT NULL CHECK(role IN ('user','assistant')),
 content text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
-- Fetches the most recent messages of a conversation (id DESC = newest first).
CREATE INDEX IF NOT EXISTS chat_messages_session_idx ON chat_messages(tenant_id,conversation_id,id DESC);
