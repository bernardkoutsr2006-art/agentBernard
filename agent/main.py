"""
Agentia — Agent Orchestrator Service (FastAPI)
Expose les endpoints /agent/chat et /agent/stream
"""
import json
import logging
import time
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from agent.callbacks.monitoring import start_metrics_server
from agent.graph.agent_graph import agent_graph
from shared.config import settings
from shared.models import (
    AgentFinalResponse,
    AgentRequest,
    AgentResponse,
    HealthResponse,
    RoutingDecision,
)

logging.basicConfig(
    level=settings.LOG_LEVEL,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("agent.main")

app = FastAPI(
    title="Agentia — Agent Orchestrator",
    description="LangGraph + Groq Agent Service (interne, non exposé directement)",
    version=settings.APP_VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup_event():
    """Démarrage du serveur de métriques Prometheus."""
    start_metrics_server(port=settings.PROMETHEUS_PORT)
    logger.info(f"🚀 Agent Orchestrator démarré — Modèle: {settings.GROQ_MODEL}")


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    return HealthResponse(service="agent-orchestrator")


@app.post("/agent/chat", response_model=AgentResponse, tags=["Agent"])
async def chat(request: AgentRequest):
    """
    Endpoint principal : invoque le graphe LangGraph et retourne la réponse complète.
    """
    start = time.time()
    session_id = request.session_id or str(uuid.uuid4())

    # Construire l'état initial du graphe
    initial_state = {
        "session_id": session_id,
        "tenant_context": request.tenant_context.model_dump(),
        "user_input": request.user_input,
        "messages": [],
        "chat_history": [],
        "conversation_summary": None,
        "routing_decision": RoutingDecision.DIRECT,
        "retrieved_documents": [],
        "rag_context": "",
        "tool_calls_pending": [],
        "tool_results": [],
        "final_response": None,
        "response_metadata": {},
        "processing_steps": [],
        "tokens_used": 0,
        "latencies": {},
        "error": None,
    }

    try:
        # Invoquer le graphe LangGraph
        final_state = await agent_graph.ainvoke(
            initial_state,
            config={"configurable": {"thread_id": session_id}},
        )

        # Extraire la réponse finale
        raw_response = final_state.get("final_response")
        if isinstance(raw_response, str):
            try:
                response_obj = AgentFinalResponse(**json.loads(raw_response))
            except Exception:
                response_obj = AgentFinalResponse(response_text=raw_response)
        elif isinstance(raw_response, dict):
            response_obj = AgentFinalResponse(**raw_response)
        else:
            response_obj = AgentFinalResponse(
                response_text="Une erreur inattendue s'est produite.",
                requires_human_review=True,
            )

        processing_time = (time.time() - start) * 1000

        return AgentResponse(
            session_id=session_id,
            tenant_id=request.tenant_context.tenant_id,
            response=response_obj,
            processing_time_ms=processing_time,
            routing_decision=final_state.get("routing_decision", RoutingDecision.DIRECT),
            tokens_used=final_state.get("tokens_used", 0),
        )

    except Exception as e:
        logger.error(f"Graph invocation failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Erreur interne de l'agent: {str(e)}")


@app.post("/agent/stream", tags=["Agent"])
async def stream_chat(request: AgentRequest):
    """
    Endpoint streaming SSE — retourne les tokens au fur et à mesure via LangGraph.
    """
    session_id = request.session_id or str(uuid.uuid4())

    initial_state = {
        "session_id": session_id,
        "tenant_context": request.tenant_context.model_dump(),
        "user_input": request.user_input,
        "messages": [],
        "chat_history": [],
        "conversation_summary": None,
        "routing_decision": RoutingDecision.DIRECT,
        "retrieved_documents": [],
        "rag_context": "",
        "tool_calls_pending": [],
        "tool_results": [],
        "final_response": None,
        "response_metadata": {},
        "processing_steps": [],
        "tokens_used": 0,
        "latencies": {},
        "error": None,
    }

    async def event_stream():
        try:
            async for event in agent_graph.astream_events(
                initial_state,
                config={"configurable": {"thread_id": session_id}},
                version="v2",
            ):
                kind = event.get("event", "")
                if kind == "on_chat_model_stream":
                    chunk = event.get("data", {}).get("chunk")
                    if chunk and hasattr(chunk, "content") and chunk.content:
                        yield json.dumps({"type": "token", "content": chunk.content})
                elif kind == "on_chain_start":
                    node = event.get("name", "")
                    if node in ("rag_retrieval", "tool_executor", "memory_load"):
                        yield json.dumps({"type": "step", "step": node})
            yield json.dumps({"type": "done"})
        except Exception as e:
            yield json.dumps({"type": "error", "message": str(e)})

    return StreamingResponse(
        (f"data: {chunk}\n\n" async for chunk in event_stream()),
        media_type="text/event-stream",
    )
