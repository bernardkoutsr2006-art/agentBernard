"""
Agentia — Re-ranking avec BAAI/bge-reranker-base (local, gratuit)
Prend les top-K résultats et les re-classe pour ne garder que les top-N les plus pertinents.
"""
import logging
from typing import List, Optional

logger = logging.getLogger("rag.reranker")

# Singleton du modèle de reranking
_reranker = None


def get_reranker():
    """Charge le modèle de reranking une seule fois (lazy loading)."""
    global _reranker
    if _reranker is None:
        try:
            from sentence_transformers import CrossEncoder
            from shared.config import settings
            logger.info(f"⏳ Chargement du reranker : {settings.RERANKER_MODEL}")
            _reranker = CrossEncoder(settings.RERANKER_MODEL)
            logger.info("✅ Reranker chargé")
        except ImportError:
            logger.warning("sentence-transformers non installé, reranking désactivé")
            _reranker = None
    return _reranker


def rerank_documents(
    query: str,
    documents: List[dict],
    top_n: int = 5,
) -> List[dict]:
    """
    Re-classe les documents par pertinence réelle (pas juste similarité vectorielle).
    
    Args:
        query: La question de l'utilisateur
        documents: Liste de documents récupérés par le retriever vectoriel
        top_n: Nombre de documents à garder après re-ranking
    
    Returns:
        Liste triée et réduite des documents les plus pertinents
    """
    if not documents:
        return []

    reranker = get_reranker()

    if reranker is None:
        # Fallback : retourner les top_n premiers par score vectoriel
        logger.warning("Reranker indisponible — retour par score vectoriel")
        return sorted(documents, key=lambda x: x.get("score", 0), reverse=True)[:top_n]

    # Préparer les paires (query, document_content) pour le CrossEncoder
    pairs = [(query, doc["content"]) for doc in documents]

    try:
        # Score de pertinence réelle (pas de similarité cosinus)
        scores = reranker.predict(pairs)

        # Associer les scores aux documents
        for doc, score in zip(documents, scores):
            doc["rerank_score"] = float(score)

        # Trier par rerank_score décroissant
        reranked = sorted(documents, key=lambda x: x.get("rerank_score", 0), reverse=True)

        logger.info(
            f"✅ Reranking : {len(documents)} → {min(top_n, len(reranked))} docs conservés"
        )
        return reranked[:top_n]

    except Exception as e:
        logger.error(f"Reranking failed: {e}")
        return documents[:top_n]
