"""
Agentia — Memory Service (FastAPI)
Gestion de la mémoire multi-couche : Redis (session) + PostgreSQL (long terme)
+ ConversationSummaryBufferMemory (résumé automatique)
"""
import json
import logging
from typing import List, Optional

import redis.asyncio as aioredis
import asyncpg
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

from shared.config import settings
from shared.models import (
    ChatMessage,
    HealthResponse,
    MemoryLoadRequest,
    MemoryLoadResponse,
    MemorySaveRequest,
    MessageRole,
)

logging.basicConfig(level=settings.LOG_LEVEL)
logger = logging.getLogger("memory.main")

app = FastAPI(
    title="Agentia — Memory Service",
    description="Mémoire multi-couche : Redis session + PostgreSQL long terme + résumés",
    version=settings.APP_VERSION,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ── Connexions globales ───────────────────────────────────────────────────────
_redis: Optional[aioredis.Redis] = None
_pg_pool: Optional[asyncpg.Pool] = None


async def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = await aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis


async def get_pg() -> asyncpg.Pool:
    global _pg_pool
    if _pg_pool is None:
        _pg_pool = await asyncpg.create_pool(settings.POSTGRES_DSN)
        await _init_db(_pg_pool)
    return _pg_pool


async def _init_db(pool: asyncpg.Pool):
    """Crée les tables PostgreSQL si elles n'existent pas."""
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS conversation_history (
                id SERIAL PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS idx_conv_tenant_session
                ON conversation_history(tenant_id, session_id);

            CREATE TABLE IF NOT EXISTS conversation_summaries (
                id SERIAL PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                session_id TEXT NOT NULL,
                summary TEXT NOT NULL,
                updated_at TIMESTAMPTZ DEFAULT NOW(),
                UNIQUE(tenant_id, session_id)
            );
        """)
    logger.info("✅ Tables PostgreSQL initialisées")


@app.on_event("startup")
async def startup():
    await get_redis()
    await get_pg()
    logger.info("✅ Memory Service démarré")


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(service="memory")


# ── Load Memory ───────────────────────────────────────────────────────────────
@app.get("/memory/load", response_model=MemoryLoadResponse)
async def load_memory(tenant_id: str, session_id: str, max_messages: int = 20):
    """
    Charge la mémoire d'une session :
    1. Tente Redis en premier (rapide, messages récents)
    2. Fallback sur PostgreSQL si Redis vide
    3. Retourne aussi le résumé ConversationSummaryBufferMemory
    """
    redis = await get_redis()
    pg = await get_pg()

    redis_key = f"conv:{tenant_id}:{session_id}"
    messages: List[ChatMessage] = []
    summary: Optional[str] = None

    # ── Étape 1 : Charger depuis Redis (N derniers messages) ─────────────────
    try:
        cached = await redis.lrange(redis_key, -max_messages, -1)
        if cached:
            for raw in cached:
                data = json.loads(raw)
                messages.append(ChatMessage(
                    role=data["role"],
                    content=data["content"],
                ))
            logger.debug(f"✅ {len(messages)} messages chargés depuis Redis")
    except Exception as e:
        logger.warning(f"Redis load failed: {e}")

    # ── Étape 2 : Fallback PostgreSQL si Redis vide ──────────────────────────
    if not messages:
        try:
            async with pg.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT role, content FROM conversation_history
                    WHERE tenant_id=$1 AND session_id=$2
                    ORDER BY created_at DESC LIMIT $3
                    """,
                    tenant_id, session_id, max_messages
                )
                messages = [
                    ChatMessage(role=r["role"], content=r["content"])
                    for r in reversed(rows)
                ]
        except Exception as e:
            logger.warning(f"PostgreSQL load failed: {e}")

    # ── Étape 3 : Charger le résumé ───────────────────────────────────────────
    try:
        async with pg.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT summary FROM conversation_summaries WHERE tenant_id=$1 AND session_id=$2",
                tenant_id, session_id
            )
            if row:
                summary = row["summary"]
    except Exception as e:
        logger.warning(f"Summary load failed: {e}")

    # ConversationSummaryBufferMemory : garder fenêtre + résumé
    window_messages = messages[-settings.MEMORY_WINDOW_SIZE:]

    return MemoryLoadResponse(
        tenant_id=tenant_id,
        session_id=session_id,
        messages=window_messages,
        summary=summary,
    )


# ── Save Memory ───────────────────────────────────────────────────────────────
@app.post("/memory/save")
async def save_memory(request: MemorySaveRequest):
    """
    Sauvegarde un échange (human + ai) dans Redis ET PostgreSQL.
    Déclenche la génération de résumé si la fenêtre est pleine.
    """
    redis = await get_redis()
    pg = await get_pg()

    redis_key = f"conv:{request.tenant_id}:{request.session_id}"

    human_msg = json.dumps({"role": "human", "content": request.human_message})
    ai_msg = json.dumps({"role": "ai", "content": request.ai_message})

    # ── Redis : append + TTL ──────────────────────────────────────────────────
    try:
        pipe = redis.pipeline()
        pipe.rpush(redis_key, human_msg, ai_msg)
        pipe.expire(redis_key, settings.REDIS_SESSION_TTL)
        await pipe.execute()
    except Exception as e:
        logger.warning(f"Redis save failed: {e}")

    # ── PostgreSQL : persistance long terme ───────────────────────────────────
    try:
        async with pg.acquire() as conn:
            await conn.executemany(
                """
                INSERT INTO conversation_history (tenant_id, session_id, role, content)
                VALUES ($1, $2, $3, $4)
                """,
                [
                    (request.tenant_id, request.session_id, "human", request.human_message),
                    (request.tenant_id, request.session_id, "ai", request.ai_message),
                ]
            )
    except Exception as e:
        logger.warning(f"PostgreSQL save failed: {e}")

    # ── Vérifier si on doit générer un résumé ────────────────────────────────
    try:
        length = await redis.llen(redis_key)
        if length > settings.MEMORY_WINDOW_SIZE * 2:
            await _generate_and_save_summary(
                tenant_id=request.tenant_id,
                session_id=request.session_id,
                redis=redis,
                pg=pg,
                redis_key=redis_key,
            )
    except Exception as e:
        logger.warning(f"Summary trigger failed: {e}")

    return {"status": "saved"}


async def _generate_and_save_summary(tenant_id, session_id, redis, pg, redis_key):
    """
    ConversationSummaryBufferMemory :
    Résume les anciens messages via Groq llama-3.1-8b-instant (léger+gratuit).
    Garde uniquement les N derniers messages dans Redis.
    """
    try:
        # Récupérer tous les messages "anciens" (avant la fenêtre)
        all_messages = await redis.lrange(redis_key, 0, -(settings.MEMORY_WINDOW_SIZE + 1))
        if not all_messages:
            return

        conversation_text = "\n".join([
            f"{json.loads(m)['role'].upper()}: {json.loads(m)['content']}"
            for m in all_messages
        ])

        from agent.prompts.system_prompt import SUMMARY_PROMPT
        llm = ChatGroq(
            model=settings.GROQ_SUMMARY_MODEL,
            api_key=settings.GROQ_API_KEY,
            temperature=0.0,
            max_tokens=300,
        )

        prompt = SUMMARY_PROMPT.format(conversation=conversation_text)
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        summary_text = response.content.strip()

        # Sauvegarder le résumé en PostgreSQL
        async with pg.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO conversation_summaries (tenant_id, session_id, summary, updated_at)
                VALUES ($1, $2, $3, NOW())
                ON CONFLICT (tenant_id, session_id) DO UPDATE
                SET summary = EXCLUDED.summary, updated_at = NOW()
                """,
                tenant_id, session_id, summary_text
            )

        # Tronquer Redis : garder seulement la fenêtre récente
        await redis.ltrim(redis_key, -settings.MEMORY_WINDOW_SIZE * 2, -1)
        logger.info(f"✅ Résumé généré pour {tenant_id}:{session_id}")

    except Exception as e:
        logger.error(f"Summary generation failed: {e}")


@app.delete("/memory/{tenant_id}/{session_id}")
async def clear_session(tenant_id: str, session_id: str):
    """Efface la mémoire d'une session (RGPD / fin de session)."""
    redis = await get_redis()
    pg = await get_pg()

    await redis.delete(f"conv:{tenant_id}:{session_id}")
    async with pg.acquire() as conn:
        await conn.execute(
            "DELETE FROM conversation_history WHERE tenant_id=$1 AND session_id=$2",
            tenant_id, session_id
        )
    return {"status": "cleared"}


@app.get("/memory/sessions/{tenant_id}")
async def list_sessions(tenant_id: str):
    """Liste toutes les sessions actives d'un tenant."""
    pg = await get_pg()
    async with pg.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT session_id, COUNT(*) as message_count, MAX(created_at) as last_active
            FROM conversation_history WHERE tenant_id=$1
            GROUP BY session_id ORDER BY last_active DESC
            """,
            tenant_id
        )
    return {"tenant_id": tenant_id, "sessions": [dict(r) for r in rows]}
