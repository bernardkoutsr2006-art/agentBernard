"""
Agentia — Configuration centralisée (pydantic-settings)
Lit automatiquement les variables depuis le fichier .env
"""
from functools import lru_cache
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ──────────────────────────────────────────────────────────
    APP_NAME: str = "Agentia"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    ENVIRONMENT: str = "development"  # development | staging | production

    # ── Groq LLM ─────────────────────────────────────────────────────────────
    GROQ_API_KEY: str = Field(..., description="Clé API Groq (obligatoire)")
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    GROQ_SUMMARY_MODEL: str = "llama-3.1-8b-instant"  # Modèle léger pour résumés
    GROQ_TEMPERATURE: float = 0.1
    GROQ_MAX_TOKENS: int = 2048
    GROQ_STREAMING: bool = True

    # ── Embeddings (local, gratuit) ──────────────────────────────────────────
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    EMBEDDING_DEVICE: str = "cpu"  # "cpu" ou "cuda"

    # ── Re-ranking (local, gratuit) ──────────────────────────────────────────
    RERANKER_MODEL: str = "BAAI/bge-reranker-base"
    RERANKER_TOP_N: int = 5

    # ── Qdrant (Vector Store) ─────────────────────────────────────────────────
    QDRANT_URL: str = "http://qdrant:6333"
    QDRANT_COLLECTION: str = "agentia_docs"
    QDRANT_VECTOR_SIZE: int = 384  # all-MiniLM-L6-v2 output dim

    # ── Redis ────────────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://redis:6379/0"
    REDIS_SESSION_TTL: int = 86400 * 7  # 7 jours

    # ── PostgreSQL ───────────────────────────────────────────────────────────
    POSTGRES_DSN: str = "postgresql://agentia:agentia_pass@postgres:5432/agentia_db"

    # ── JWT Auth ─────────────────────────────────────────────────────────────
    JWT_SECRET_KEY: str = "CHANGE_ME_IN_PRODUCTION_USE_LONG_RANDOM_STRING"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60 * 24  # 24 heures

    # ── Rate Limiting ────────────────────────────────────────────────────────
    RATE_LIMIT_FREE: str = "60/minute"
    RATE_LIMIT_PRO: str = "300/minute"
    RATE_LIMIT_ENTERPRISE: str = "1000/minute"

    # ── Services URLs (inter-microservices) ──────────────────────────────────
    AGENT_SERVICE_URL: str = "http://agent:8001"
    RAG_SERVICE_URL: str = "http://rag:8002"
    MEMORY_SERVICE_URL: str = "http://memory:8003"
    INGESTION_SERVICE_URL: str = "http://ingestion:8004"
    CRM_SERVICE_URL: str = "http://crm:8010"
    ANALYTICS_SERVICE_URL: str = "http://analytics:8011"
    EMAILING_SERVICE_URL: str = "http://emailing:8012"

    # ── RAG Configuration ────────────────────────────────────────────────────
    RAG_CHUNK_SIZE: int = 512
    RAG_CHUNK_OVERLAP: int = 64
    RAG_TOP_K_RETRIEVE: int = 10
    RAG_MULTI_QUERY_VARIANTS: int = 3

    # ── Memory Configuration ─────────────────────────────────────────────────
    MEMORY_WINDOW_SIZE: int = 10  # Nb de messages récents à garder intacts
    MEMORY_MAX_TOKEN_LIMIT: int = 2000  # Budget tokens pour la mémoire

    # ── Ingestion ────────────────────────────────────────────────────────────
    INGESTION_BATCH_CRON: str = "0 2 * * *"  # 2h00 chaque nuit
    MAX_FILE_SIZE_MB: int = 50

    # ── Monitoring ───────────────────────────────────────────────────────────
    PROMETHEUS_PORT: int = 9090
    LOG_LEVEL: str = "INFO"


@lru_cache()
def get_settings() -> Settings:
    """Retourne l'instance singleton des settings (mis en cache)."""
    return Settings()


# Alias pratique pour les imports
settings = get_settings()
