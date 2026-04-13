"""
Agentia — MultiQueryRetriever + ParentDocumentRetriever
"""
import logging
from typing import List

from langchain.retrievers import MultiQueryRetriever
from langchain_groq import ChatGroq

from rag.store.qdrant_store import search_for_tenant
from shared.config import settings

logger = logging.getLogger("rag.retriever")


async def multi_query_retrieve(
    query: str,
    tenant_id: str,
    top_k: int = 10,
    num_variants: int = 3,
) -> List[dict]:
    """
    Génère plusieurs variantes de la query via Groq,
    puis fusionne et déduplique les résultats de recherche.
    """
    # Générer les variantes de la question
    llm = ChatGroq(
        model=settings.GROQ_SUMMARY_MODEL,
        api_key=settings.GROQ_API_KEY,
        temperature=0.3,
        max_tokens=256,
    )

    from agent.prompts.system_prompt import MULTI_QUERY_PROMPT
    from langchain_core.messages import HumanMessage

    variant_prompt = MULTI_QUERY_PROMPT.format(
        original_question=query,
        num_variants=num_variants,
    )

    try:
        response = await llm.ainvoke([HumanMessage(content=variant_prompt)])
        variants = [q.strip() for q in response.content.split("\n") if q.strip()]
        variants = variants[:num_variants]  # Limiter au nombre demandé
    except Exception as e:
        logger.warning(f"MultiQuery generation failed, using original query: {e}")
        variants = []

    all_queries = [query] + variants
    logger.info(f"🔍 MultiQuery: {len(all_queries)} requêtes pour tenant {tenant_id}")

    # Rechercher pour chaque variante
    seen_contents = set()
    merged_results = []

    for q in all_queries:
        try:
            results = await search_for_tenant(tenant_id, q, top_k=top_k)
            for doc in results:
                # Déduplication par contenu tronqué
                content_key = doc["content"][:100]
                if content_key not in seen_contents:
                    seen_contents.add(content_key)
                    merged_results.append(doc)
        except Exception as e:
            logger.warning(f"Search failed for query variant: {e}")

    # Trier par score décroissant
    merged_results.sort(key=lambda x: x.get("score", 0), reverse=True)
    return merged_results[:top_k]
