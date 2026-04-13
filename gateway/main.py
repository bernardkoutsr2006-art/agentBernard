"""
Agentia — API Gateway
Point d'entrée unique : Auth JWT, Rate Limiting, Routing vers l'Agent
"""
import time
import uuid
import httpx
import logging

from fastapi import FastAPI, Depends, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from shared.config import settings
from shared.models import AgentRequest, AgentResponse, HealthResponse, TenantContext
from shared.security import get_current_tenant, generate_demo_tokens

logging.basicConfig(level=settings.LOG_LEVEL)
logger = logging.getLogger("gateway")

# ── Rate Limiter ─────────────────────────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(
    title="Agentia — API Gateway",
    description="Point d'entrée sécurisé de la plateforme Agentia (multi-tenant B2B)",
    version=settings.APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restreindre en production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Middleware : Request ID & Logging ────────────────────────────────────────
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = str(uuid.uuid4())[:8]
    request.state.request_id = request_id
    start = time.time()
    response = await call_next(request)
    duration = (time.time() - start) * 1000
    logger.info(
        f"[{request_id}] {request.method} {request.url.path} "
        f"→ {response.status_code} ({duration:.1f}ms)"
    )
    response.headers["X-Request-ID"] = request_id
    return response


# ── Health ───────────────────────────────────────────────────────────────────
@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    return HealthResponse(service="gateway")


@app.get("/health/services", tags=["System"])
async def health_services():
    """Vérifie l'état de tous les microservices downstream."""
    services = {
        "agent": settings.AGENT_SERVICE_URL,
        "rag": settings.RAG_SERVICE_URL,
        "memory": settings.MEMORY_SERVICE_URL,
        "ingestion": settings.INGESTION_SERVICE_URL,
    }
    results = {}
    async with httpx.AsyncClient(timeout=3.0) as client:
        for name, url in services.items():
            try:
                r = await client.get(f"{url}/health")
                results[name] = "ok" if r.status_code == 200 else "degraded"
            except Exception:
                results[name] = "unreachable"
    return {"services": results, "gateway": "ok"}


# ── Auth : Token Generation (Demo) ──────────────────────────────────────────
@app.get("/auth/demo-tokens", tags=["Auth"])
async def get_demo_tokens():
    """Génère des tokens JWT de démonstration pour 2 startups simulées."""
    return generate_demo_tokens()


# ── Main Chat Endpoint ───────────────────────────────────────────────────────
@app.post("/v1/chat", response_model=AgentResponse, tags=["Agent"])
@limiter.limit(settings.RATE_LIMIT_FREE)
async def chat(
    request: Request,
    body: AgentRequest,
    tenant: TenantContext = Depends(get_current_tenant),
):
    """
    Endpoint principal de chat. Transmet la requête à l'Agent Orchestrateur.
    Le tenant est extrait du JWT Bearer automatiquement.
    """
    # Injecter le contexte tenant dans la requête
    body.tenant_context = tenant

    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            response = await client.post(
                f"{settings.AGENT_SERVICE_URL}/agent/chat",
                json=body.model_dump(mode="json"),
            )
            response.raise_for_status()
            return AgentResponse(**response.json())
        except httpx.TimeoutException:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="L'agent met trop de temps à répondre. Réessayez.",
            )
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=e.response.status_code,
                detail=f"Erreur agent : {e.response.text}",
            )


# ── Streaming Endpoint (SSE) ─────────────────────────────────────────────────
@app.post("/v1/stream", tags=["Agent"])
@limiter.limit(settings.RATE_LIMIT_FREE)
async def stream_chat(
    request: Request,
    body: AgentRequest,
    tenant: TenantContext = Depends(get_current_tenant),
):
    """
    Streaming SSE — renvoie les tokens au fur et à mesure (UX temps réel).
    """
    body.tenant_context = tenant
    body.stream = True

    async def event_generator():
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST",
                f"{settings.AGENT_SERVICE_URL}/agent/stream",
                json=body.model_dump(mode="json"),
            ) as r:
                async for chunk in r.aiter_text():
                    if chunk:
                        yield f"data: {chunk}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── Document Ingestion Proxy ─────────────────────────────────────────────────
@app.post("/v1/documents/upload", tags=["Documents"])
async def upload_document(
    request: Request,
    tenant: TenantContext = Depends(get_current_tenant),
):
    """Proxy vers le service d'ingestion. Transmet le fichier avec le tenant_id."""
    body = await request.body()
    headers = dict(request.headers)
    headers["X-Tenant-ID"] = tenant.tenant_id

    async with httpx.AsyncClient(timeout=120.0) as client:
        try:
            response = await client.post(
                f"{settings.INGESTION_SERVICE_URL}/ingest/upload",
                content=body,
                headers=headers,
            )
            return JSONResponse(content=response.json(), status_code=response.status_code)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))


@app.get("/v1/documents", tags=["Documents"])
async def list_documents(tenant: TenantContext = Depends(get_current_tenant)):
    """Liste les documents indexés pour le tenant courant."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            f"{settings.INGESTION_SERVICE_URL}/ingest/documents",
            params={"tenant_id": tenant.tenant_id},
        )
        return r.json()
