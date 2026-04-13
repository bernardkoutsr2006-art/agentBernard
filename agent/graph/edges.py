"""
Agentia — LangGraph Edges (Logique de routage conditionnel)
"""
from typing import Literal

from agent.graph.state import AgentState
from shared.models import RoutingDecision


# ── Edge 1 : Après le routeur sémantique ────────────────────────────────────
def route_after_semantic_router(
    state: AgentState,
) -> Literal["greeting", "rag_retrieval", "llm", "llm"]:
    """
    Décide du prochain nœud selon la décision du routeur sémantique.
    """
    decision = state.get("routing_decision", RoutingDecision.DIRECT)

    if decision == RoutingDecision.GREETING:
        return "greeting"
    elif decision == RoutingDecision.RAG:
        return "rag_retrieval"
    elif decision == RoutingDecision.TOOLS:
        # Charge d'abord le RAG aussi (contexte utile même pour les tools)
        return "rag_retrieval"
    else:
        # DIRECT : va directement au LLM
        return "llm"


# ── Edge 2 : Après le nœud LLM ───────────────────────────────────────────────
def route_after_llm(
    state: AgentState,
) -> Literal["tool_executor", "memory_save"]:
    """
    Si l'agent a demandé des tool calls → exécuter les tools.
    Sinon → sauvegarder la réponse en mémoire.
    """
    pending_tools = state.get("tool_calls_pending", [])
    if pending_tools:
        return "tool_executor"
    return "memory_save"


# ── Edge 3 : Après l'exécution des tools ────────────────────────────────────
def route_after_tools(
    state: AgentState,
) -> Literal["llm", "memory_save"]:
    """
    Après exécution des tools, repasse toujours par le LLM pour synthétiser
    les résultats et construire la réponse finale.
    """
    # Si quelque chose a échoué de manière critique, on termine
    results = state.get("tool_results", [])
    all_failed = all(not r.get("success", True) for r in results) if results else False

    if all_failed:
        return "memory_save"
    return "llm"
