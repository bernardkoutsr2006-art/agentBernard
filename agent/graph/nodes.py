"""
Agentia — LangGraph Nodes
Chaque fonction est un nœud du graphe d'agent.
"""
import logging
import time
from typing import Any, Dict

import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from agent.callbacks.monitoring import AgentiaCallbackHandler, routing_decisions_total
from agent.graph.state import AgentState
from agent.parsers.output_parsers import parse_llm_output, parse_routing_decision
from agent.prompts.system_prompt import ROUTING_PROMPT, build_agent_prompt
from agent.tools.microservice_tools import ALL_TOOLS
from shared.config import settings
from shared.models import RoutingDecision

logger = logging.getLogger("agent.nodes")


def _build_llm(tenant_id: str, session_id: str, streaming: bool = False) -> ChatGroq:
    """Instancie le LLM Groq avec les callbacks de monitoring."""
    callback = AgentiaCallbackHandler(tenant_id=tenant_id, session_id=session_id)
    return ChatGroq(
        model=settings.GROQ_MODEL,
        api_key=settings.GROQ_API_KEY,
        temperature=settings.GROQ_TEMPERATURE,
        max_tokens=settings.GROQ_MAX_TOKENS,
        streaming=streaming,
        callbacks=[callback],
    )


def _build_summary_llm() -> ChatGroq:
    """LLM léger pour la génération de résumés de mémoire."""
    return ChatGroq(
        model=settings.GROQ_SUMMARY_MODEL,
        api_key=settings.GROQ_API_KEY,
        temperature=0.0,
        max_tokens=512,
    )


# ══════════════════════════════════════════════════════════════════════════════
# Node 1 : Chargement de la Mémoire
# ══════════════════════════════════════════════════════════════════════════════
async def memory_load_node(state: AgentState) -> Dict[str, Any]:
    """
    Charge l'historique de conversation depuis Redis/PostgreSQL via le Memory Service.
    """
    t0 = time.time()
    tenant_id = state["tenant_context"]["tenant_id"]
    session_id = state["session_id"]

    chat_history = []
    summary = None

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(
                f"{settings.MEMORY_SERVICE_URL}/memory/load",
                params={"tenant_id": tenant_id, "session_id": session_id},
            )
            if r.status_code == 200:
                data = r.json()
                for msg in data.get("messages", []):
                    if msg["role"] == "human":
                        chat_history.append(HumanMessage(content=msg["content"]))
                    elif msg["role"] == "ai":
                        chat_history.append(AIMessage(content=msg["content"]))
                summary = data.get("summary")
    except Exception as e:
        logger.warning(f"Memory load failed (non-fatal): {e}")

    latency = (time.time() - t0) * 1000
    return {
        "chat_history": chat_history,
        "conversation_summary": summary,
        "processing_steps": state.get("processing_steps", []) + ["memory_load"],
        "latencies": {**state.get("latencies", {}), "memory_load": latency},
    }


# ══════════════════════════════════════════════════════════════════════════════
# Node 2 : Routeur Sémantique
# ══════════════════════════════════════════════════════════════════════════════
async def semantic_router_node(state: AgentState) -> Dict[str, Any]:
    """
    Classifie la requête utilisateur en 4 catégories pour éviter d'activer
    toute la chaîne RAG/Tools pour de simples salutations.
    """
    t0 = time.time()
    tenant_id = state["tenant_context"]["tenant_id"]
    user_input = state["user_input"]

    # Utiliser le LLM léger pour le routage
    llm = _build_summary_llm()
    prompt = ROUTING_PROMPT.format(user_input=user_input)

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        decision = parse_routing_decision(response.content)
    except Exception as e:
        logger.error(f"Routing error: {e}")
        decision = RoutingDecision.DIRECT

    routing_decisions_total.labels(
        tenant_id=tenant_id,
        decision=decision.value
    ).inc()

    latency = (time.time() - t0) * 1000
    logger.info(f"🔀 Routing [{tenant_id}]: {decision.value} ({latency:.0f}ms)")

    return {
        "routing_decision": decision,
        "processing_steps": state.get("processing_steps", []) + [f"router:{decision.value}"],
        "latencies": {**state.get("latencies", {}), "routing": latency},
    }


# ══════════════════════════════════════════════════════════════════════════════
# Node 3 : Récupération RAG
# ══════════════════════════════════════════════════════════════════════════════
async def rag_retrieval_node(state: AgentState) -> Dict[str, Any]:
    """
    Appelle le Service RAG pour récupérer les documents pertinents.
    Filtre strictement par tenant_id.
    """
    t0 = time.time()
    tenant_id = state["tenant_context"]["tenant_id"]
    user_input = state["user_input"]

    retrieved_docs = []
    rag_context = "Aucun document interne pertinent trouvé pour cette requête."

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(
                f"{settings.RAG_SERVICE_URL}/retrieve",
                json={
                    "query": user_input,
                    "tenant_id": tenant_id,
                    "top_k": settings.RAG_TOP_K_RETRIEVE,
                    "rerank_top_n": 5,
                    "use_multi_query": True,
                },
            )
            if r.status_code == 200:
                data = r.json()
                retrieved_docs = data.get("documents", [])

                if retrieved_docs:
                    # Formater le contexte pour l'injection dans le prompt
                    context_parts = []
                    for i, doc in enumerate(retrieved_docs, 1):
                        source = doc.get("source", "Document interne")
                        score = doc.get("score", 0)
                        content = doc.get("content", "")
                        context_parts.append(
                            f"[Document {i} | Source: {source} | Pertinence: {score:.2f}]\n{content}"
                        )
                    rag_context = "\n\n---\n\n".join(context_parts)
    except Exception as e:
        logger.warning(f"RAG retrieval failed: {e}")
        rag_context = "⚠️ Service RAG temporairement indisponible."

    latency = (time.time() - t0) * 1000
    logger.info(f"📚 RAG [{tenant_id}]: {len(retrieved_docs)} docs ({latency:.0f}ms)")

    return {
        "retrieved_documents": retrieved_docs,
        "rag_context": rag_context,
        "processing_steps": state.get("processing_steps", []) + ["rag_retrieval"],
        "latencies": {**state.get("latencies", {}), "rag": latency},
    }


# ══════════════════════════════════════════════════════════════════════════════
# Node 4 : LLM Principal (Groq + Tools)
# ══════════════════════════════════════════════════════════════════════════════
async def llm_node(state: AgentState) -> Dict[str, Any]:
    """
    Invoque le LLM Groq avec le prompt complet (RAG + mémoire + tools).
    Utilise le PydanticOutputParser pour structurer la sortie.
    """
    t0 = time.time()
    tenant = state["tenant_context"]

    # Construire les variables du prompt
    retrieved_context = state.get("rag_context", "Aucun contexte disponible.")
    chat_history = state.get("chat_history", [])

    # Ajouter le résumé en tête de l'historique si disponible
    if state.get("conversation_summary"):
        summary_msg = SystemMessage(
            content=f"[Résumé des échanges précédents]\n{state['conversation_summary']}"
        )
        chat_history = [summary_msg] + chat_history

    # Build LLM avec tools
    llm = _build_llm(
        tenant_id=tenant["tenant_id"],
        session_id=state["session_id"],
    )
    llm_with_tools = llm.bind_tools(ALL_TOOLS)

    # Build prompt
    prompt = build_agent_prompt()
    chain = prompt | llm_with_tools

    try:
        response = await chain.ainvoke({
            "agent_name": "Agentia",
            "startup_name": tenant["startup_name"],
            "tenant_id": tenant["tenant_id"],
            "sector": tenant.get("sector", "Non spécifié"),
            "user_role": tenant.get("user_role", "Utilisateur"),
            "service_name": "Service spécifique",
            "retrieved_context": retrieved_context,
            "chat_history": chat_history,
            "user_input": state["user_input"],
        })

        # Extraire les tool calls si présents
        tool_calls = []
        if hasattr(response, "tool_calls") and response.tool_calls:
            tool_calls = response.tool_calls
            logger.info(f"🛠️ {len(tool_calls)} tool(s) appelé(s) par l'agent")

        final_response = None
        if not tool_calls:
            # Parser la réponse finale
            from agent.parsers.output_parsers import parse_llm_output
            final_response = parse_llm_output(response.content)

    except Exception as e:
        logger.error(f"LLM invocation failed: {e}")
        from shared.models import AgentFinalResponse
        final_response = AgentFinalResponse(
            response_text=(
                f"Je rencontre une difficulté technique. Veuillez réessayer. "
                f"Détail : {str(e)[:100]}"
            ),
            requires_human_review=True,
            confidence=0.0,
        )
        tool_calls = []

    latency = (time.time() - t0) * 1000
    logger.info(f"🤖 LLM [{tenant['tenant_id']}]: {latency:.0f}ms")

    updates: Dict[str, Any] = {
        "messages": [AIMessage(content=response.content if not tool_calls else "")],
        "tool_calls_pending": tool_calls,
        "processing_steps": state.get("processing_steps", []) + ["llm"],
        "latencies": {**state.get("latencies", {}), "llm": latency},
    }
    if final_response:
        updates["final_response"] = final_response.model_dump_json()

    return updates


# ══════════════════════════════════════════════════════════════════════════════
# Node 5 : Exécution des Tools
# ══════════════════════════════════════════════════════════════════════════════
async def tool_executor_node(state: AgentState) -> Dict[str, Any]:
    """
    Exécute les tool calls que l'agent a demandés.
    Retourne les résultats pour une nouvelle passe LLM.
    """
    from langchain_core.tools import BaseTool
    from agent.tools.microservice_tools import ALL_TOOLS

    tool_map: Dict[str, BaseTool] = {t.name: t for t in ALL_TOOLS}
    results = []
    tool_messages = []

    for call in state.get("tool_calls_pending", []):
        tool_name = call.get("name")
        tool_args = call.get("args", {})
        # Injecter le tenant_id automatiquement
        tool_args["tenant_id"] = state["tenant_context"]["tenant_id"]

        t0 = time.time()
        if tool_name in tool_map:
            try:
                result = await tool_map[tool_name].ainvoke(tool_args)
                latency = (time.time() - t0) * 1000
                results.append({
                    "tool_name": tool_name,
                    "success": True,
                    "result": result,
                    "latency_ms": latency,
                })
                from langchain_core.messages import ToolMessage
                tool_messages.append(
                    ToolMessage(content=str(result), tool_call_id=call.get("id", tool_name))
                )
            except Exception as e:
                logger.error(f"Tool {tool_name} failed: {e}")
                results.append({"tool_name": tool_name, "success": False, "error": str(e)})
        else:
            logger.warning(f"Tool inconnu: {tool_name}")

    return {
        "tool_results": results,
        "tool_calls_pending": [],
        "messages": tool_messages,
        "processing_steps": state.get("processing_steps", []) + ["tool_executor"],
    }


# ══════════════════════════════════════════════════════════════════════════════
# Node 6 : Sauvegarde Mémoire
# ══════════════════════════════════════════════════════════════════════════════
async def memory_save_node(state: AgentState) -> Dict[str, Any]:
    """Sauvegarde l'échange courant dans Redis/PostgreSQL."""
    tenant_id = state["tenant_context"]["tenant_id"]
    session_id = state["session_id"]
    final_response = state.get("final_response", "{}")

    import json as _json
    try:
        response_data = _json.loads(final_response) if isinstance(final_response, str) else {}
        ai_text = response_data.get("response_text", "")
    except Exception:
        ai_text = str(final_response)

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(
                f"{settings.MEMORY_SERVICE_URL}/memory/save",
                json={
                    "tenant_id": tenant_id,
                    "session_id": session_id,
                    "human_message": state["user_input"],
                    "ai_message": ai_text,
                },
            )
    except Exception as e:
        logger.warning(f"Memory save failed (non-fatal): {e}")

    return {
        "processing_steps": state.get("processing_steps", []) + ["memory_save"],
    }


# ══════════════════════════════════════════════════════════════════════════════
# Node 7 : Réponse Greeting Rapide
# ══════════════════════════════════════════════════════════════════════════════
async def greeting_node(state: AgentState) -> Dict[str, Any]:
    """Répond rapidement aux salutations sans activer le RAG ni les tools."""
    tenant = state["tenant_context"]
    llm = _build_summary_llm()
    greeting_prompt = (
        f"Tu es l'assistant IA de la startup {tenant['startup_name']}. "
        f"L'utilisateur dit : '{state['user_input']}'. "
        f"Réponds de manière chaleureuse et professionnelle en 2-3 phrases."
    )
    response = await llm.ainvoke([HumanMessage(content=greeting_prompt)])

    from shared.models import AgentFinalResponse
    final = AgentFinalResponse(
        response_text=response.content,
        confidence=1.0,
        follow_up_suggestions=[
            "Comment puis-je analyser votre pipeline commercial ?",
            "Voulez-vous un rapport sur vos KPIs ?",
            "Avez-vous des documents à analyser ?",
        ],
    )
    return {
        "final_response": final.model_dump_json(),
        "processing_steps": state.get("processing_steps", []) + ["greeting"],
    }
