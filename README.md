# Enterprise AI (Atlas)

Enterprise AI is a FastAPI application for asking grounded questions across organizational documents. It uploads files to Amazon S3, extracts and chunks their text, creates embeddings with Amazon Bedrock, stores the vectors in Pinecone, and answers questions through an access-controlled LangGraph RAG pipeline.

The included web interface is a single-workspace demonstration named **Atlas**. It supports document upload, cited chat, conversation history, feedback, administrative metrics, deterministic guardrail checks, and a human-in-the-loop approval queue.

## Features

- Upload PDF, DOCX, TXT, and Markdown documents up to 10 MB.
- Parse, chunk, embed, and index documents in Pinecone.
- Retrieve evidence through tenant, owner, and group access controls.
- Generate cited answers with Amazon Bedrock and conversation context.
- Show source excerpts, pages, and inline citations.
- Block prompt-injection patterns and common secret formats.
- Queue action-like requests for administrator review without executing them.
- Persist conversations, feedback, approvals, document status, and audit events in PostgreSQL.
- Expose liveness and readiness health checks plus interactive API documentation.
- Send optional, content-safe Rius traces for application observability.

## Technology

- **Web/API:** FastAPI, Uvicorn, Jinja2
- **RAG orchestration:** LangGraph
- **LLM and embeddings:** Amazon Bedrock
- **Document storage:** Amazon S3
- **Vector database:** Pinecone
- **Database:** PostgreSQL
- **Document parsing:** pypdf, python-docx
- **Package and environment management:** Python 3.13+, uv

## Architecture

```text
Browser
  -> FastAPI web application
  -> S3 document upload
  -> Document ingestion worker
  -> Bedrock embeddings -> Pinecone
  -> Bedrock chat + retrieved evidence
  -> PostgreSQL metadata, memory, audit, feedback, approvals
```

The ingestion flow validates the file size and format, extracts text, creates overlapping chunks, embeds each chunk, and writes chunk metadata for document-level access control. Chat requests retrieve only passages visible to the current principal, return a fixed no-evidence response when retrieval finds nothing, and run a deterministic output check before returning the answer.

## Prerequisites

Install:

- Python 3.13 or newer
- [uv](https://docs.astral.sh/uv/)
- PostgreSQL, including access to a database account with table and schema creation permissions
- An AWS account with Bedrock and S3 access
- A Pinecone account

Required AWS permissions include:

- Bedrock model invocation for the configured embedding and chat models
- S3 read/write access to the configured bucket

Make sure the Bedrock models selected in `.env` are enabled in the selected AWS region.

## Setup

### 1. Clone and install dependencies

```powershell
git clone https://github.com/zakariah1-MSU/Enterprise-AI.git
cd Enterprise-AI
uv sync
```

This project is configured for Python 3.13 and uses `pyproject.toml` and `uv.lock`.

### 2. Configure environment variables

Create a `.env` file from the example:

```powershell
Copy-Item .env.example .env
```

Replace placeholder values and configure the services:

```dotenv
# AWS
AWS_ACCESS_KEY_ID=your-access-key
AWS_SECRET_ACCESS_KEY=your-secret-key
AWS_REGION=us-east-2
S3_BUCKET_NAME=your-bucket

# Bedrock
BEDROCK_EMBED_MODEL=amazon.titan-embed-text-v2:0
BEDROCK_CHAT_MODEL=amazon.nova-lite-v1:0
EMBED_DIM=1024

# Pinecone
PINECONE_API_KEY=your-pinecone-key
PINECONE_INDEX_NAME=enterprise-ai-index
PINECONE_CLOUD=aws
PINECONE_REGION=us-east-1
PINECONE_READY_TIMEOUT=180

# PostgreSQL
DATABASE_URL=postgresql://user:password@host:5432/database

# Optional Rius observability
RIUS_API_KEY=
RIUS_SERVICE_NAME=enterprise-ai-26
RIUS_DISABLED=true
RIUS_CAPTURE_CONTENT=false
```

Do not commit `.env`. The Pinecone index must use cosine similarity and a dimension of `EMBED_DIM`.

### 3. Initialize PostgreSQL

The application will not start a database on its own. Apply the schema:

```powershell
uv run python scripts\init_db.py
```

The script creates or verifies the required tables and is safe to rerun.

### 4. Start the application

```powershell
uv run uvicorn app.main:app --reload
```

Open:

- Web interface: <http://127.0.0.1:8000/>
- Interactive API docs: <http://127.0.0.1:8000/api/docs>
- Liveness check: <http://127.0.0.1:8000/health/live>
- Readiness check: <http://127.0.0.1:8000/health/ready>

## Usage

1. Open the web interface.
2. Upload a PDF, DOCX, TXT, or Markdown file in the **Documents** tab.
3. Wait for ingestion to finish and the document status to become `ready`.
4. Ask a question in **Knowledge chat**.
5. Review answer citations and source excerpts.
6. Use **Approvals** to decide on action-like requests. Decisions are recorded only; no action is executed.

Example chat API request:

```powershell
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/chat" `
  -Method Post `
  -ContentType "application/json" `
  -Body '{"question":"What is our leave policy?"}'
```

Example chat API request with a conversation ID:

```powershell
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/chat" `
  -Method Post `
  -ContentType "application/json" `
  -Body '{"question":"How does it handle holidays?","conversation_id":"00000000-0000-0000-0000-000000000001"}'
```

The chat response includes `answer`, `sources`, `status`, and `conversation_id`.

## Configuration Reference

| Variable | Purpose | Default |
| --- | --- | --- |
| `AWS_ACCESS_KEY_ID` | AWS credential | empty |
| `AWS_SECRET_ACCESS_KEY` | AWS credential | empty |
| `AWS_REGION` | AWS and Bedrock region | `us-east-2` |
| `S3_BUCKET_NAME` | Uploaded document bucket | empty |
| `BEDROCK_EMBED_MODEL` | Bedrock embedding model | `amazon.titan-embed-text-v2:0` |
| `BEDROCK_CHAT_MODEL` | Bedrock chat model | `amazon.nova-lite-v1:0` |
| `EMBED_DIM` | Embedding and Pinecone index dimension | `1024` |
| `PINECONE_API_KEY` | Pinecone credential | empty |
| `PINECONE_INDEX_NAME` | Pinecone index name | `enterprise-ai-index` |
| `PINECONE_CLOUD` | Pinecone serverless cloud | `aws` |
| `PINECONE_REGION` | Pinecone serverless region | `us-east-1` |
| `PINECONE_READY_TIMEOUT` | Index readiness timeout in seconds | `180` |
| `DATABASE_URL` | PostgreSQL connection string | empty |
| `MAX_UPLOAD_BYTES` | Maximum upload size in bytes | `10485760` |
| `MIN_RELEVANCE_SCORE` | Minimum Pinecone match score | `0.25` |
| `HITL_ENABLED` | Enable action-request approvals | `true` |
| `MEMORY_TURNS` | Conversation turns retained in prompts | `6` |
| `RIUS_API_KEY` | Optional Rius API key | empty |
| `RIUS_SERVICE_NAME` | Rius service name | `enterprise-ai-26` |
| `RIUS_DISABLED` | Disable Rius tracing | `false` |

## Demo Security Model

This repository is a demonstration. It currently uses a hard-coded principal:

- Subject: `demo-operator`
- Tenant: `demo-workspace`
- Groups: `workspace`
- Admin: `true`

The UI has no login, tokens, or user accounts. Replace `app/demo_context.py` and the dependency in `app/main.py` with real authentication and authorization before exposing the application to production data.

The HITL workflow records and reviews approval decisions but does not execute a delete, export, policy update, or external action.

## Tests

The repository currently includes manual smoke scripts rather than a complete automated test suite:

```powershell
uv run python test\test_config.py
uv run python test\test_aws.py
```

`test_config.py` verifies settings loading. `test_aws.py` checks Bedrock embeddings and chat access.

Before submitting a change, also run:

```powershell
uv run ruff check .
uv run uvicorn app.main:app --reload
```

## Help and Documentation

- Open the interactive API documentation at `/api/docs`.
- Check `/health/live` and `/health/ready` for process and database status.
- Review application logs for ingestion, Bedrock, Pinecone, PostgreSQL, and Rius errors.
- Report bugs or request improvements through [GitHub Issues](https://github.com/zakariah1-MSU/Enterprise-AI/issues).

## Maintainers and Contributing

This project is maintained under the [zakariah1-MSU](https://github.com/zakariah1-MSU) organization.

Contributions are welcome. Please open an issue before substantial changes, keep configuration and secrets out of commits, and test both the API and web workflow. A dedicated `CONTRIBUTING.md` guide is not currently included.

No license file is currently included in this repository. Contact the maintainers before reuse or redistribution.
