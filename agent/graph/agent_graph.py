"""
Agentia — Compilation du Graphe LangGraph
C'est ici que tous les nœuds et arêtes sont assemblés.
"""
import logging

from langgraph.graph import END, START, StateGraph

from agent.graph.edges import (
    route_after_llm,
    route_after_semantic_router,
    route_after_tools,
)
from agent.graph.nodes import (
    greeting_node,
    llm_node,
    memory_load_node,
    memory_save_node,
    rag_retrieval_node,
    semantic_router_node,
    tool_executor_node,
)
from agent.graph.state import AgentState

logger = logging.getLogger("agent.graph")


def build_agent_graph():
    """
    Construit et compile le graphe LangGraph de l'agent.
    
    Flux principal :
    START
      → memory_load          (charge l'historique)
      → semantic_router      (classifie la requête)
         ├─ greeting         → memory_save → END
         ├─ rag_retrieval    → llm
         └─ llm (direct)
              ↓
             llm_node
              ├─ tool_calls? → tool_executor → llm (re-passe) → memory_save → END
              └─ réponse     → memory_save → END
    """
    graph = StateGraph(AgentState)

    # ── Ajout des nœuds ───────────────────────────────────────────────────────
    graph.add_node("memory_load", memory_load_node)
    graph.add_node("semantic_router", semantic_router_node)
    graph.add_node("greeting", greeting_node)
    graph.add_node("rag_retrieval", rag_retrieval_node)
    graph.add_node("llm", llm_node)
    graph.add_node("tool_executor", tool_executor_node)
    graph.add_node("memory_save", memory_save_node)

    # ── Flux de base ──────────────────────────────────────────────────────────
    graph.add_edge(START, "memory_load")
    graph.add_edge("memory_load", "semantic_router")

    # ── Routage conditionnel après le routeur sémantique ─────────────────────
    graph.add_conditional_edges(
        "semantic_router",
        route_after_semantic_router,
        {
            "greeting": "greeting",
            "rag_retrieval": "rag_retrieval",
            "llm": "llm",
        },
    )

    # ── Après RAG → toujours LLM ──────────────────────────────────────────────
    graph.add_edge("rag_retrieval", "llm")

    # ── Après Greeting → sauvegarde → END ─────────────────────────────────────
    graph.add_edge("greeting", "memory_save")

    # ── Routage conditionnel après LLM ────────────────────────────────────────
    graph.add_conditional_edges(
        "llm",
        route_after_llm,
        {
            "tool_executor": "tool_executor",
            "memory_save": "memory_save",
        },
    )

    # ── Après tool_executor → re-passe par LLM pour synthèse ─────────────────
    graph.add_conditional_edges(
        "tool_executor",
        route_after_tools,
        {
            "llm": "llm",
            "memory_save": "memory_save",
        },
    )

    # ── Fin du graphe ─────────────────────────────────────────────────────────
    graph.add_edge("memory_save", END)

    # Compiler le graphe
    compiled = graph.compile()
    logger.info("✅ Graphe LangGraph compilé avec succès")

    return compiled


# Instance singleton du graphe (chargé une seule fois au démarrage)
agent_graph = build_agent_graph()
