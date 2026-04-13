"""
Agentia — RAG Service (FastAPI)
Expose les endpoints de retrieval et de gestion des documents.
"""
import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from rag.retriever.multi_query import multi_query_retrieve
from rag.retriever.reranker import rerank_documents
from rag.store.qdrant_store import (
    delete_tenant_documents,
    get_qdrant_client,
    search_for_tenant,
)
from shared.config import settings
from shared.models import (
    HealthResponse,
    RetrievalRequest,
    RetrievalResponse,
    RetrievedDocument,
)

from rag.routers.indexing import router as indexing_router

logging.basicConfig(level=settings.LOG_LEVEL)
logger = logging.getLogger("rag.main")

app = FastAPI(
    title="Agentia — RAG Service",
    description="Service de Retrieval-Augmented Generation multi-tenant avec Qdrant",
    version=settings.APP_VERSION,
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(indexing_router)


@app.on_event("startup")
async def startup():
    # Initialiser Qdrant au démarrage
    get_qdrant_client()
    logger.info("✅ RAG Service démarré — Qdrant connecté")


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(service="rag")


@app.post("/retrieve", response_model=RetrievalResponse)
async def retrieve(request: RetrievalRequest):
    """
    Endpoint principal de retrieval.
    1. MultiQueryRetriever (si activé)
    2. Re-ranking BGE
    3. Retourne les top-N documents filtrés par tenant_id
    """
    try:
        # Étape 1 : Retrieval (simple ou multi-query)
        if request.use_multi_query:
            raw_docs = await multi_query_retrieve(
                query=request.query,
                tenant_id=request.tenant_id,
                top_k=request.top_k,
                num_variants=settings.RAG_MULTI_QUERY_VARIANTS,
            )
        else:
            raw_docs = await search_for_tenant(
                tenant_id=request.tenant_id,
                query=request.query,
                top_k=request.top_k,
            )

        # Étape 2 : Re-ranking
        reranked_docs = rerank_documents(
            query=request.query,
            documents=raw_docs,
            top_n=request.rerank_top_n,
        )

        # Construire la réponse
        documents = [
            RetrievedDocument(
                content=doc["content"],
                source=doc.get("source", "Document interne"),
                score=doc.get("rerank_score", doc.get("score", 0.0)),
                metadata=doc.get("metadata", {}),
            )
            for doc in reranked_docs
        ]

        return RetrievalResponse(
            query=request.query,
            tenant_id=request.tenant_id,
            documents=documents,
            total_retrieved=len(raw_docs),
            reranked=True,
        )

    except Exception as e:
        logger.error(f"Retrieval error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Erreur de retrieval: {str(e)}")


@app.delete("/documents/{tenant_id}")
async def delete_documents(tenant_id: str):
    """Supprime tous les documents d'un tenant (GDPR)."""
    await delete_tenant_documents(tenant_id)
    return {"message": f"Documents du tenant {tenant_id} supprimés"}


@app.get("/stats/{tenant_id}")
async def get_stats(tenant_id: str):
    """Statistiques d'indexation pour un tenant."""
    client = get_qdrant_client()
    from qdrant_client.http import models as qmodels
    count = client.count(
        collection_name=settings.QDRANT_COLLECTION,
        count_filter=qmodels.Filter(
            must=[qmodels.FieldCondition(
                key="tenant_id",
                match=qmodels.MatchValue(value=tenant_id)
            )]
        ),
    )
    return {"tenant_id": tenant_id, "indexed_chunks": count.count}
