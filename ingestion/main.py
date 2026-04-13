"""
Agentia — Ingestion Pipeline Service
Supporte : PDF, DOCX, CSV, TXT, URL
Modes : Webhook temps-réel + Batch nocturne APScheduler
"""
import io
import logging
import uuid
from typing import List, Optional

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from langchain_community.document_loaders import (
    PyPDFLoader,
    Docx2txtLoader,
    CSVLoader,
    TextLoader,
    WebBaseLoader,
)
from langchain.text_splitter import RecursiveCharacterTextSplitter
import asyncpg

from shared.config import settings
from shared.models import DocumentStatus, HealthResponse, IngestResponse

logging.basicConfig(level=settings.LOG_LEVEL)
logger = logging.getLogger("ingestion.main")

app = FastAPI(
    title="Agentia — Ingestion Pipeline",
    description="Pipeline d'ingestion de documents multi-tenant (webhook + batch)",
    version=settings.APP_VERSION,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

_pg_pool: Optional[asyncpg.Pool] = None
_scheduler = AsyncIOScheduler()

# ── Splitter de texte ─────────────────────────────────────────────────────────
text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=settings.RAG_CHUNK_SIZE,
    chunk_overlap=settings.RAG_CHUNK_OVERLAP,
    length_function=len,
    separators=["\n\n", "\n", ". ", " ", ""],
)


async def get_pg() -> asyncpg.Pool:
    global _pg_pool
    if _pg_pool is None:
        _pg_pool = await asyncpg.create_pool(settings.POSTGRES_DSN)
        await _init_db(_pg_pool)
    return _pg_pool


async def _init_db(pool: asyncpg.Pool):
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS ingested_documents (
                id SERIAL PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                content_type TEXT,
                status TEXT DEFAULT 'pending',
                chunks_created INTEGER DEFAULT 0,
                error_message TEXT,
                created_at TIMESTAMPTZ DEFAULT NOW(),
                indexed_at TIMESTAMPTZ
            );
            CREATE INDEX IF NOT EXISTS idx_docs_tenant ON ingested_documents(tenant_id);
            CREATE INDEX IF NOT EXISTS idx_docs_status ON ingested_documents(status);
        """)


# ═════════════════════════════════════════════════════════════════════════════
# Fonctions de parsing par type de fichier
# ═════════════════════════════════════════════════════════════════════════════

async def _parse_file(content: bytes, filename: str, content_type: str) -> List[str]:
    """Parse un fichier et retourne une liste de textes bruts."""
    ext = filename.lower().split(".")[-1]
    texts = []

    try:
        if ext == "pdf":
            import tempfile, os
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(content)
                tmp_path = tmp.name
            try:
                loader = PyPDFLoader(tmp_path)
                docs = loader.load()
                texts = [d.page_content for d in docs if d.page_content.strip()]
            finally:
                os.unlink(tmp_path)

        elif ext in ("docx", "doc"):
            import tempfile, os
            with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
                tmp.write(content)
                tmp_path = tmp.name
            try:
                loader = Docx2txtLoader(tmp_path)
                docs = loader.load()
                texts = [d.page_content for d in docs if d.page_content.strip()]
            finally:
                os.unlink(tmp_path)

        elif ext == "csv":
            import tempfile, os
            with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="wb") as tmp:
                tmp.write(content)
                tmp_path = tmp.name
            try:
                loader = CSVLoader(tmp_path)
                docs = loader.load()
                texts = [d.page_content for d in docs if d.page_content.strip()]
            finally:
                os.unlink(tmp_path)

        elif ext in ("txt", "md"):
            texts = [content.decode("utf-8", errors="ignore")]

        else:
            # Fallback: traiter comme texte brut
            texts = [content.decode("utf-8", errors="ignore")]

    except Exception as e:
        logger.error(f"Parsing error for {filename}: {e}")
        raise ValueError(f"Impossible de parser le fichier '{filename}': {e}")

    return texts


async def _parse_url(url: str) -> List[str]:
    """Parse le contenu d'une URL."""
    loader = WebBaseLoader([url])
    docs = loader.load()
    return [d.page_content for d in docs if d.page_content.strip()]


async def _chunk_and_index(
    tenant_id: str,
    filename: str,
    texts: List[str],
) -> int:
    """Découpe en chunks et envoie au RAG Service pour indexation."""
    if not texts:
        return 0

    # Chunking
    full_text = "\n\n".join(texts)
    chunks = text_splitter.split_text(full_text)

    if not chunks:
        return 0

    # Préparer les métadonnées pour chaque chunk
    metadatas = [
        {
            "source": filename,
            "chunk_index": i,
            "tenant_id": tenant_id,
        }
        for i in range(len(chunks))
    ]

    # Envoyer au RAG Service pour vectorisation et indexation
    async with httpx.AsyncClient(timeout=120.0) as client:
        r = await client.post(
            f"{settings.RAG_SERVICE_URL}/index",
            json={
                "tenant_id": tenant_id,
                "texts": chunks,
                "metadatas": metadatas,
            },
        )
        r.raise_for_status()
        data = r.json()
        return data.get("indexed_count", len(chunks))


# ═════════════════════════════════════════════════════════════════════════════
# Endpoints
# ═════════════════════════════════════════════════════════════════════════════

@app.on_event("startup")
async def startup():
    await get_pg()
    # Démarrer le scheduler batch nocturne
    _scheduler.add_job(
        batch_reindex_job,
        "cron",
        hour=2, minute=0,
        id="nightly_batch",
    )
    _scheduler.start()
    logger.info("✅ Ingestion Service démarré + Scheduler batch activé (2h00 chaque nuit)")


@app.on_event("shutdown")
async def shutdown():
    _scheduler.shutdown()


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(service="ingestion")


@app.post("/ingest/upload", response_model=IngestResponse)
async def upload_document(
    file: UploadFile = File(...),
    tenant_id: str = Form(...),
):
    """
    Webhook temps-réel : reçoit un fichier et l'indexe immédiatement.
    Supporte : PDF, DOCX, CSV, TXT, MD
    """
    if file.size and file.size > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(400, f"Fichier trop volumineux (max {settings.MAX_FILE_SIZE_MB}MB)")

    pg = await get_pg()
    doc_id = str(uuid.uuid4())

    # Enregistrer en base avec status "processing"
    async with pg.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO ingested_documents (tenant_id, filename, content_type, status)
            VALUES ($1, $2, $3, 'processing')
            """,
            tenant_id, file.filename, file.content_type
        )

    try:
        content = await file.read()
        texts = await _parse_file(content, file.filename, file.content_type)
        chunks_count = await _chunk_and_index(tenant_id, file.filename, texts)

        async with pg.acquire() as conn:
            await conn.execute(
                """
                UPDATE ingested_documents
                SET status='indexed', chunks_created=$1, indexed_at=NOW()
                WHERE tenant_id=$2 AND filename=$3 AND status='processing'
                """,
                chunks_count, tenant_id, file.filename
            )

        logger.info(f"✅ {file.filename} indexé : {chunks_count} chunks pour {tenant_id}")
        return IngestResponse(
            tenant_id=tenant_id,
            filename=file.filename,
            status=DocumentStatus.INDEXED,
            chunks_created=chunks_count,
            message=f"Document indexé avec succès ({chunks_count} chunks)",
        )

    except Exception as e:
        async with pg.acquire() as conn:
            await conn.execute(
                "UPDATE ingested_documents SET status='failed', error_message=$1 WHERE tenant_id=$2 AND filename=$3",
                str(e), tenant_id, file.filename
            )
        logger.error(f"Ingestion failed for {file.filename}: {e}")
        raise HTTPException(500, f"Erreur d'indexation: {str(e)}")


@app.post("/ingest/url")
async def ingest_url(tenant_id: str, url: str):
    """Ingère le contenu d'une URL (documentation, blog, etc.)."""
    try:
        texts = await _parse_url(url)
        chunks_count = await _chunk_and_index(tenant_id, url, texts)
        return IngestResponse(
            tenant_id=tenant_id,
            filename=url,
            status=DocumentStatus.INDEXED,
            chunks_created=chunks_count,
            message=f"URL indexée avec succès ({chunks_count} chunks)",
        )
    except Exception as e:
        raise HTTPException(500, f"Erreur d'ingestion URL: {str(e)}")


@app.get("/ingest/documents")
async def list_documents(tenant_id: str):
    """Liste tous les documents indexés pour un tenant."""
    pg = await get_pg()
    async with pg.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT filename, content_type, status, chunks_created, created_at, indexed_at
            FROM ingested_documents WHERE tenant_id=$1
            ORDER BY created_at DESC
            """,
            tenant_id
        )
    return {"tenant_id": tenant_id, "documents": [dict(r) for r in rows]}


# ═════════════════════════════════════════════════════════════════════════════
# Batch nocturne (APScheduler — 2h00)
# ═════════════════════════════════════════════════════════════════════════════

async def batch_reindex_job():
    """
    Job batch nocturne : ré-indexe les documents en état 'pending' ou 'failed'.
    """
    logger.info("🌙 Début du batch d'ingestion nocturne...")
    pg = await get_pg()

    async with pg.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, tenant_id, filename FROM ingested_documents WHERE status IN ('pending', 'failed')"
        )

    logger.info(f"📋 {len(rows)} document(s) à retraiter")
    for row in rows:
        logger.info(f"  → Retraitement : {row['filename']} (tenant: {row['tenant_id']})")
        # Note: pour retraiter, il faudrait stocker le fichier (S3/MinIO en prod)
        # Ici on marque juste pour démonstration
        async with pg.acquire() as conn:
            await conn.execute(
                "UPDATE ingested_documents SET status='pending' WHERE id=$1",
                row["id"]
            )

    logger.info("✅ Batch nocturne terminé")
