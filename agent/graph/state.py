"""
Agentia — LangGraph Agent State
Définit l'état partagé entre tous les nœuds du graphe.
"""
from typing import Annotated, Any, Dict, List, Optional
from typing_extensions import TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

from shared.models import (
    RetrievedDocument,
    RoutingDecision,
    TenantContext,
    ToolCallResult,
)


class AgentState(TypedDict):
    """
    État complet de l'agent LangGraph.
    Chaque nœud lit et écrit dans ce dictionnaire partagé.
    """
    # ── Identité de la session ────────────────────────────────────────────────
    session_id: str
    tenant_context: TenantContext

    # ── Input utilisateur ─────────────────────────────────────────────────────
    user_input: str

    # ── Messages LangChain (liste append-only grâce à add_messages) ───────────
    messages: Annotated[List[BaseMessage], add_messages]

    # ── Mémoire chargée (depuis Redis/Postgres) ───────────────────────────────
    chat_history: List[BaseMessage]
    conversation_summary: Optional[str]

    # ── Routing Sémantique ────────────────────────────────────────────────────
    routing_decision: RoutingDecision

    # ── RAG ───────────────────────────────────────────────────────────────────
    retrieved_documents: List[RetrievedDocument]
    rag_context: str  # Texte formaté des documents récupérés

    # ── Tool Calling ──────────────────────────────────────────────────────────
    tool_calls_pending: List[Dict[str, Any]]
    tool_results: List[ToolCallResult]

    # ── Output final ─────────────────────────────────────────────────────────
    final_response: Optional[str]
    response_metadata: Dict[str, Any]

    # ── Monitoring ────────────────────────────────────────────────────────────
    processing_steps: List[str]  # Trace des étapes pour debug
    tokens_used: int
    latencies: Dict[str, float]  # {"rag": 120ms, "llm": 450ms, ...}
    error: Optional[str]  # Erreur éventuelle à propager à l'utilisateur
