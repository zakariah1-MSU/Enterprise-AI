"""Application configuration loaded from environment variables and the .env file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings.

    Each field maps to an environment variable of the same name (case-insensitive),
    e.g. ``aws_region`` <- ``AWS_REGION``. Values are read from the process
    environment first, then from the ``.env`` file. Unknown variables are ignored.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- AWS (S3 storage and Bedrock models) ---
    aws_region: str = "us-east-2"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    s3_bucket_name: str = ""  # Bucket that holds uploaded source documents

    # --- PostgreSQL ---
    database_url: str = ""  # e.g. postgresql://user:pass@host:5432/dbname

    # --- Bedrock models ---
    bedrock_embed_model: str = "amazon.titan-embed-text-v2:0"  # Model used to embed text chunks and queries
    bedrock_chat_model: str = "amazon.nova-lite-v1:0"  # Model used to generate answers
    embed_dim: int = 1024  # Embedding vector size; must match the Pinecone index dimension

    # --- Document ingestion ---
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MB

    # --- Pinecone vector database ---
    pinecone_api_key: str = ""
    pinecone_index_name: str = "enterprise-ai-index"
    pinecone_cloud: str = "aws"  # Cloud provider for the serverless index
    pinecone_region: str = "us-east-1"  # Region for the serverless index
    pinecone_ready_timeout: int = 180  # seconds

    # --- RAG / chat behaviour ---
    min_relevance_score: float = 0.25  # Minimum relevance score for search results
    hitl_enabled: bool = True  # Enable Human-in-the-Loop (HITL) feedback
    memory_turns: int = 6  # Number of conversation turns to retain in memory

    # --- RIUS Observability ---
    rius_api_key: str = ""
    rius_disabled: bool = False
    rius_service_name: str = "enterprise-ai-26"


@lru_cache
def get_settings() -> Settings:
    """Return the application settings, built once and cached for the process lifetime."""
    return Settings()
