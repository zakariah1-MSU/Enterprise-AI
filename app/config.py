from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    aws_region: str="us-east-2"
    aws_access_key_id: str=""
    aws_secret_access_key: str=""
    s3_bucket_name: str=""
    database_url: str=""
    bedrock_embed_model: str="amazon.titan-embed-text-v2:0"
    bedrock_chat_model: str="amazon.titan-chat-v1:0"
    embed_dim: int=1024
    max_upload_bytes: int=10 * 1024 * 1024  # 10 MB
    pinecone_api_key: str=""
    pinecone_index_name: str="enterprise-ai-index"
    pinecone_cloud: str="aws"
    pinecone_region: str="us-east-1"
    pinecone_ready_timeout: int=180  # seconds
    min_relevance_score: float=0.25  # Minimum relevance score for search results
    hitl_enabled: bool=True  # Enable Human-in-the-Loop (HITL) feedback
    memory_turns: int=6  # Number of conversation turns to retain in memory

@lru_cache()
def get_settings() -> Settings:
    return Settings()
