"""
Agentia — Shared Pydantic Models
Utilisés par tous les microservices pour garantir la cohérence des données.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class MessageRole(str, Enum):
    SYSTEM = "system"
    HUMAN = "human"
    AI = "ai"
    TOOL = "tool"


class RoutingDecision(str, Enum):
    GREETING = "greeting"
    RAG = "rag"
    TOOLS = "tools"
    DIRECT = "direct"


class DocumentStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"


# ---------------------------------------------------------------------------
# Core Tenant / Auth
# ---------------------------------------------------------------------------

class TenantContext(BaseModel):
    tenant_id: str
    startup_name: str
    sector: str = "Non spécifié"
    user_role: str = "Utilisateur"
    tier: str = "free"  # free | pro | enterprise


class TokenPayload(BaseModel):
    sub: str  # user_id
    tenant_id: str
    startup_name: str
    sector: str = "Non spécifié"
    user_role: str = "Utilisateur"
    tier: str = "free"
    exp: Optional[int] = None


# ---------------------------------------------------------------------------
# Chat / Agent
# ---------------------------------------------------------------------------

class ChatMessage(BaseModel):
    role: MessageRole
    content: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AgentRequest(BaseModel):
    session_id: str = Field(default_factory=lambda: str(uuid4()))
    user_input: str
    tenant_context: TenantContext
    stream: bool = False
    max_tokens: int = 2048
    temperature: float = 0.1


class ToolCallResult(BaseModel):
    tool_name: str
    success: bool
    result: Any
    error_message: Optional[str] = None
    latency_ms: float = 0.0


class AgentFinalResponse(BaseModel):
    """Structure de sortie JSON stricte que Groq doit produire (PydanticOutputParser)."""
    response_text: str = Field(description="Réponse principale à l'utilisateur")
    sources: List[str] = Field(default_factory=list, description="Sources RAG utilisées")
    tool_calls_made: List[str] = Field(default_factory=list, description="Outils appelés")
    confidence: float = Field(default=0.9, ge=0.0, le=1.0, description="Niveau de confiance")
    follow_up_suggestions: List[str] = Field(
        default_factory=list,
        description="3 questions de suivi suggérées"
    )
    requires_human_review: bool = Field(
        default=False,
        description="True si la réponse nécessite une validation humaine"
    )


class AgentResponse(BaseModel):
    session_id: str
    tenant_id: str
    response: AgentFinalResponse
    processing_time_ms: float
    tokens_used: int = 0
    routing_decision: RoutingDecision = RoutingDecision.DIRECT
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ---------------------------------------------------------------------------
# RAG / Documents
# ---------------------------------------------------------------------------

class DocumentChunk(BaseModel):
    chunk_id: str = Field(default_factory=lambda: str(uuid4()))
    content: str
    tenant_id: str
    source_filename: str
    chunk_index: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)
    embedding: Optional[List[float]] = None


class IngestRequest(BaseModel):
    tenant_id: str
    filename: str
    content_type: str  # "pdf" | "docx" | "csv" | "txt" | "url"
    source_url: Optional[str] = None  # pour les URLs


class IngestResponse(BaseModel):
    tenant_id: str
    filename: str
    status: DocumentStatus
    chunks_created: int = 0
    message: str = ""


class RetrievalRequest(BaseModel):
    query: str
    tenant_id: str
    top_k: int = 10
    rerank_top_n: int = 5
    use_multi_query: bool = True
    use_parent_doc: bool = False


class RetrievedDocument(BaseModel):
    content: str
    source: str
    score: float
    metadata: Dict[str, Any] = Field(default_factory=dict)


class RetrievalResponse(BaseModel):
    query: str
    tenant_id: str
    documents: List[RetrievedDocument]
    total_retrieved: int
    reranked: bool = False


# ---------------------------------------------------------------------------
# Memory
# ---------------------------------------------------------------------------

class MemoryLoadRequest(BaseModel):
    tenant_id: str
    session_id: str
    max_messages: int = 20


class MemoryLoadResponse(BaseModel):
    tenant_id: str
    session_id: str
    messages: List[ChatMessage]
    summary: Optional[str] = None  # Résumé ConversationSummaryBufferMemory


class MemorySaveRequest(BaseModel):
    tenant_id: str
    session_id: str
    human_message: str
    ai_message: str


# ---------------------------------------------------------------------------
# Tool Services
# ---------------------------------------------------------------------------

class CRMContact(BaseModel):
    id: str
    name: str
    email: str
    company: str
    status: str  # lead | prospect | customer
    value: float = 0.0


class AnalyticsMetric(BaseModel):
    metric_name: str
    value: float
    unit: str
    period: str  # day | week | month


class EmailCampaign(BaseModel):
    campaign_id: str
    name: str
    status: str  # draft | sent | scheduled
    open_rate: float = 0.0
    click_rate: float = 0.0


# ---------------------------------------------------------------------------
# Monitoring
# ---------------------------------------------------------------------------

class MonitoringEvent(BaseModel):
    event_type: str  # "llm_call" | "retrieval" | "tool_call" | "error"
    tenant_id: str
    session_id: str
    latency_ms: float
    tokens_used: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

class HealthResponse(BaseModel):
    service: str
    status: str = "ok"
    version: str = "1.0.0"
    timestamp: datetime = Field(default_factory=datetime.utcnow)
