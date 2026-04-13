"""
Agentia — Output Parsers (PydanticOutputParser + RetryOutputParser)
Garantit que Groq retourne toujours un JSON structuré valide.
"""
import json
import logging
from typing import Optional

from langchain.output_parsers import RetryOutputParser
from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import PromptTemplate
from pydantic import BaseModel, Field

from shared.models import AgentFinalResponse

logger = logging.getLogger("agent.parsers")


# ── Parser principal ──────────────────────────────────────────────────────────
def get_response_parser() -> PydanticOutputParser:
    """Retourne le parser Pydantic pour AgentFinalResponse."""
    return PydanticOutputParser(pydantic_object=AgentFinalResponse)


# ── Parser avec retry automatique ────────────────────────────────────────────
def get_retry_parser(llm) -> RetryOutputParser:
    """
    Wraps le PydanticOutputParser avec RetryOutputParser.
    Si Groq retourne un JSON malformé, il demande automatiquement une correction.
    """
    base_parser = get_response_parser()
    return RetryOutputParser.from_llm(
        parser=base_parser,
        llm=llm,
        max_retries=2,
    )


# ── Format Instructions ───────────────────────────────────────────────────────
def get_format_instructions() -> str:
    """Instructions de formatage JSON à injecter dans le prompt."""
    parser = get_response_parser()
    return parser.get_format_instructions()


# ── Parse robuste avec fallback ───────────────────────────────────────────────
def parse_llm_output(raw_output: str, llm=None) -> AgentFinalResponse:
    """
    Tente de parser la sortie LLM avec plusieurs stratégies en cascade :
    1. PydanticOutputParser direct
    2. Extraction JSON par regex
    3. Fallback : réponse texte brut encapsulée dans AgentFinalResponse
    """
    parser = get_response_parser()

    # Stratégie 1 : Parser Pydantic direct
    try:
        return parser.parse(raw_output)
    except Exception:
        logger.warning("PydanticOutputParser a échoué, tentative extraction JSON...")

    # Stratégie 2 : Extraction JSON brut
    try:
        import re
        json_match = re.search(r'\{.*\}', raw_output, re.DOTALL)
        if json_match:
            data = json.loads(json_match.group())
            return AgentFinalResponse(**data)
    except Exception:
        logger.warning("Extraction JSON a échoué, utilisation du fallback texte...")

    # Stratégie 3 : Fallback propre
    logger.error("Tous les parsers ont échoué — retour fallback")
    return AgentFinalResponse(
        response_text=raw_output.strip(),
        sources=[],
        tool_calls_made=[],
        confidence=0.5,
        follow_up_suggestions=[
            "Pouvez-vous reformuler votre question ?",
            "Avez-vous des documents à me fournir ?",
        ],
        requires_human_review=True,
    )


# ── Parser pour le routeur sémantique ────────────────────────────────────────
from shared.models import RoutingDecision

def parse_routing_decision(raw: str) -> RoutingDecision:
    """Parse la décision de routage retournée par Groq."""
    raw = raw.strip().lower()
    for decision in RoutingDecision:
        if decision.value in raw:
            return decision
    logger.warning(f"Routing inconnu '{raw}', fallback → direct")
    return RoutingDecision.DIRECT
