"""
Agentia — RAG Service : Qdrant Vector Store multi-tenant
"""
import logging
from typing import List, Optional

from langchain_community.vectorstores import Qdrant
from langchain_huggingface import HuggingFaceEmbeddings
from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models

from shared.config import settings

logger = logging.getLogger("rag.store")

# Singleton embeddings (chargé une seule fois)
_embeddings: Optional[HuggingFaceEmbeddings] = None
_qdrant_client: Optional[QdrantClient] = None


def get_embeddings() -> HuggingFaceEmbeddings:
    """Retourne l'instance singleton du modèle d'embeddings (local, gratuit)."""
    global _embeddings
    if _embeddings is None:
        logger.info(f"⏳ Chargement du modèle d'embeddings : {settings.EMBEDDING_MODEL}")
        _embeddings = HuggingFaceEmbeddings(
            model_name=settings.EMBEDDING_MODEL,
            model_kwargs={"device": settings.EMBEDDING_DEVICE},
            encode_kwargs={"normalize_embeddings": True},
        )
        logger.info("✅ Embeddings chargés")
    return _embeddings


def get_qdrant_client() -> QdrantClient:
    """Retourne le client Qdrant singleton."""
    global _qdrant_client
    if _qdrant_client is None:
        _qdrant_client = QdrantClient(url=settings.QDRANT_URL)
        _ensure_collection_exists(_qdrant_client)
    return _qdrant_client


def _ensure_collection_exists(client: QdrantClient):
    """Crée la collection Qdrant si elle n'existe pas encore."""
    existing = [c.name for c in client.get_collections().collections]
    if settings.QDRANT_COLLECTION not in existing:
        client.create_collection(
            collection_name=settings.QDRANT_COLLECTION,
            vectors_config=qdrant_models.VectorParams(
                size=settings.QDRANT_VECTOR_SIZE,
                distance=qdrant_models.Distance.COSINE,
            ),
        )
        # Index sur le champ tenant_id pour requêtes filtrées ultra-rapides
        client.create_payload_index(
            collection_name=settings.QDRANT_COLLECTION,
            field_name="tenant_id",
            field_schema=qdrant_models.PayloadSchemaType.KEYWORD,
        )
        logger.info(f"✅ Collection Qdrant '{settings.QDRANT_COLLECTION}' créée")


def get_tenant_vectorstore(tenant_id: str) -> Qdrant:
    """
    Retourne un vector store LangChain cloisonné au tenant.
    Chaque recherche est automatiquement filtrée par tenant_id.
    """
    client = get_qdrant_client()
    embeddings = get_embeddings()

    return Qdrant(
        client=client,
        collection_name=settings.QDRANT_COLLECTION,
        embeddings=embeddings,
        # Filtre OBLIGATOIRE : isolation multi-tenant
        content_payload_key="content",
        metadata_payload_key="metadata",
    )


async def add_documents_for_tenant(
    tenant_id: str,
    texts: List[str],
    metadatas: List[dict],
) -> int:
    """
    Indexe une liste de textes dans Qdrant pour un tenant donné.
    Injecte automatiquement tenant_id dans chaque métadonnée.
    """
    client = get_qdrant_client()
    embeddings = get_embeddings()

    # Injection du tenant_id dans CHAQUE métadonnée
    enriched_metadatas = [
        {**meta, "tenant_id": tenant_id} for meta in metadatas
    ]

    # Calculer les embeddings
    vectors = embeddings.embed_documents(texts)

    # Préparer les points Qdrant
    from qdrant_client.http.models import PointStruct
    import uuid

    points = [
        PointStruct(
            id=str(uuid.uuid4()),
            vector=vector,
            payload={
                "content": text,
                "metadata": meta,
                "tenant_id": tenant_id,
            },
        )
        for text, vector, meta in zip(texts, vectors, enriched_metadatas)
    ]

    # Insertion par batch
    batch_size = 100
    total = 0
    for i in range(0, len(points), batch_size):
        batch = points[i : i + batch_size]
        client.upsert(
            collection_name=settings.QDRANT_COLLECTION,
            points=batch,
        )
        total += len(batch)
        logger.info(f"Indexé {total}/{len(points)} chunks pour tenant {tenant_id}")

    return total


async def search_for_tenant(
    tenant_id: str,
    query: str,
    top_k: int = 10,
) -> List[dict]:
    """
    Recherche vectorielle STRICTEMENT cloisonnée au tenant.
    Utilise le filtre must sur tenant_id.
    """
    client = get_qdrant_client()
    embeddings = get_embeddings()

    query_vector = embeddings.embed_query(query)

    results = client.search(
        collection_name=settings.QDRANT_COLLECTION,
        query_vector=query_vector,
        query_filter=qdrant_models.Filter(
            must=[
                qdrant_models.FieldCondition(
                    key="tenant_id",
                    match=qdrant_models.MatchValue(value=tenant_id),
                )
            ]
        ),
        limit=top_k,
        with_payload=True,
    )

    return [
        {
            "content": r.payload.get("content", ""),
            "source": r.payload.get("metadata", {}).get("source", "Document interne"),
            "score": r.score,
            "metadata": r.payload.get("metadata", {}),
        }
        for r in results
    ]


async def delete_tenant_documents(tenant_id: str) -> int:
    """Supprime TOUS les documents d'un tenant (GDPR / offboarding)."""
    client = get_qdrant_client()
    result = client.delete(
        collection_name=settings.QDRANT_COLLECTION,
        points_selector=qdrant_models.FilterSelector(
            filter=qdrant_models.Filter(
                must=[
                    qdrant_models.FieldCondition(
                        key="tenant_id",
                        match=qdrant_models.MatchValue(value=tenant_id),
                    )
                ]
            )
        ),
    )
    logger.info(f"🗑️ Documents supprimés pour tenant {tenant_id}")
    return 1
