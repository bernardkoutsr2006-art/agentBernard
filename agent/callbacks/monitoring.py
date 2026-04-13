"""
Agentia — AsyncCallbackHandler pour le monitoring (sans LangSmith)
Mesure les latences, tokens, appels d'outils → métriques Prometheus + logs structurés
"""
import json
import logging
import time
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatGenerationChunk, GenerationChunk, LLMResult
from prometheus_client import Counter, Gauge, Histogram, start_http_server

logger = logging.getLogger("agent.monitoring")

# ── Métriques Prometheus ──────────────────────────────────────────────────────
llm_request_total = Counter(
    "agentia_llm_requests_total",
    "Nombre total d'appels LLM",
    ["tenant_id", "model"],
)
llm_tokens_total = Counter(
    "agentia_llm_tokens_total",
    "Total de tokens utilisés",
    ["tenant_id", "type"],  # type: prompt / completion
)
llm_latency_histogram = Histogram(
    "agentia_llm_latency_seconds",
    "Latence des appels LLM en secondes",
    ["tenant_id"],
    buckets=[0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0],
)
retrieval_latency_histogram = Histogram(
    "agentia_retrieval_latency_seconds",
    "Latence du RAG en secondes",
    ["tenant_id"],
    buckets=[0.05, 0.1, 0.25, 0.5, 1.0, 2.0],
)
tool_calls_total = Counter(
    "agentia_tool_calls_total",
    "Nombre d'appels d'outils",
    ["tenant_id", "tool_name", "status"],
)
active_sessions_gauge = Gauge(
    "agentia_active_sessions",
    "Sessions actives en ce moment",
    ["tenant_id"],
)
routing_decisions_total = Counter(
    "agentia_routing_decisions_total",
    "Distributions des décisions de routing",
    ["tenant_id", "decision"],
)


def start_metrics_server(port: int = 9090):
    """Démarre le serveur Prometheus sur le port donné."""
    try:
        start_http_server(port)
        logger.info(f"📊 Prometheus metrics server démarré sur :{port}/metrics")
    except Exception as e:
        logger.warning(f"Prometheus déjà démarré ou erreur : {e}")


class AgentiaCallbackHandler(AsyncCallbackHandler):
    """
    Handler async personnalisé qui intercepte tous les événements LangChain :
    - Appels LLM (début, fin, erreur)
    - Appels d'outils
    - Retrieval RAG
    Et les envoie vers Prometheus + logs structurés JSON.
    """

    def __init__(self, tenant_id: str, session_id: str):
        super().__init__()
        self.tenant_id = tenant_id
        self.session_id = session_id
        self._llm_start_time: float = 0.0
        self._retrieval_start_time: float = 0.0

    # ── LLM Events ───────────────────────────────────────────────────────────

    async def on_llm_start(
        self,
        serialized: Dict[str, Any],
        prompts: List[str],
        **kwargs: Any,
    ) -> None:
        self._llm_start_time = time.time()
        model = serialized.get("kwargs", {}).get("model_name", "unknown")
        llm_request_total.labels(tenant_id=self.tenant_id, model=model).inc()
        logger.info(json.dumps({
            "event": "llm_start",
            "tenant_id": self.tenant_id,
            "session_id": self.session_id,
            "model": model,
            "prompt_length": sum(len(p) for p in prompts),
        }))

    async def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        latency = time.time() - self._llm_start_time
        llm_latency_histogram.labels(tenant_id=self.tenant_id).observe(latency)

        total_tokens = 0
        prompt_tokens = 0
        completion_tokens = 0

        if response.llm_output:
            usage = response.llm_output.get("token_usage", {})
            prompt_tokens = usage.get("prompt_tokens", 0)
            completion_tokens = usage.get("completion_tokens", 0)
            total_tokens = usage.get("total_tokens", 0)

        llm_tokens_total.labels(tenant_id=self.tenant_id, type="prompt").inc(prompt_tokens)
        llm_tokens_total.labels(tenant_id=self.tenant_id, type="completion").inc(completion_tokens)

        logger.info(json.dumps({
            "event": "llm_end",
            "tenant_id": self.tenant_id,
            "session_id": self.session_id,
            "latency_ms": round(latency * 1000, 1),
            "tokens": {
                "prompt": prompt_tokens,
                "completion": completion_tokens,
                "total": total_tokens,
            },
        }))

    async def on_llm_error(self, error: Exception, **kwargs: Any) -> None:
        logger.error(json.dumps({
            "event": "llm_error",
            "tenant_id": self.tenant_id,
            "session_id": self.session_id,
            "error": str(error),
        }))

    # ── Tool Events ───────────────────────────────────────────────────────────

    async def on_tool_start(
        self,
        serialized: Dict[str, Any],
        input_str: str,
        **kwargs: Any,
    ) -> None:
        tool_name = serialized.get("name", "unknown")
        logger.info(json.dumps({
            "event": "tool_start",
            "tenant_id": self.tenant_id,
            "session_id": self.session_id,
            "tool": tool_name,
        }))

    async def on_tool_end(self, output: str, **kwargs: Any) -> None:
        tool_name = kwargs.get("name", "unknown")
        tool_calls_total.labels(
            tenant_id=self.tenant_id,
            tool_name=tool_name,
            status="success",
        ).inc()
        logger.info(json.dumps({
            "event": "tool_end",
            "tenant_id": self.tenant_id,
            "session_id": self.session_id,
            "tool": tool_name,
            "output_length": len(output),
        }))

    async def on_tool_error(self, error: Exception, **kwargs: Any) -> None:
        tool_name = kwargs.get("name", "unknown")
        tool_calls_total.labels(
            tenant_id=self.tenant_id,
            tool_name=tool_name,
            status="error",
        ).inc()
        logger.error(json.dumps({
            "event": "tool_error",
            "tenant_id": self.tenant_id,
            "session_id": self.session_id,
            "tool": tool_name,
            "error": str(error),
        }))

    # ── Retriever Events ──────────────────────────────────────────────────────

    async def on_retriever_start(
        self,
        serialized: Dict[str, Any],
        query: str,
        **kwargs: Any,
    ) -> None:
        self._retrieval_start_time = time.time()
        logger.info(json.dumps({
            "event": "retrieval_start",
            "tenant_id": self.tenant_id,
            "session_id": self.session_id,
            "query": query[:100],
        }))

    async def on_retriever_end(self, documents: Any, **kwargs: Any) -> None:
        latency = time.time() - self._retrieval_start_time
        retrieval_latency_histogram.labels(tenant_id=self.tenant_id).observe(latency)
        logger.info(json.dumps({
            "event": "retrieval_end",
            "tenant_id": self.tenant_id,
            "session_id": self.session_id,
            "latency_ms": round(latency * 1000, 1),
            "docs_retrieved": len(documents) if documents else 0,
        }))
