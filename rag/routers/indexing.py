"""
Agentia — RAG Service : Endpoint d'indexation (appelé par l'Ingestion Service)
"""
from fastapi import APIRouter
from rag.store.qdrant_store import add_documents_for_tenant
from typing import List
from pydantic import BaseModel

router = APIRouter()


class IndexRequest(BaseModel):
    tenant_id: str
    texts: List[str]
    metadatas: List[dict]


@router.post("/index")
async def index_documents(request: IndexRequest):
    """
    Indexe des chunks de texte dans Qdrant pour un tenant donné.
    Appelé par le Service d'Ingestion après le découpage.
    """
    count = await add_documents_for_tenant(
        tenant_id=request.tenant_id,
        texts=request.texts,
        metadatas=request.metadatas,
    )
    return {"indexed_count": count, "tenant_id": request.tenant_id}
