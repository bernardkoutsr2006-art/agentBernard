"""
Agentia — Tools LangChain : CRM, Analytics, Emailing
Chaque tool appelle le microservice correspondant via HTTP async.
"""
import logging
from typing import Optional

import httpx
from langchain_core.tools import tool

from shared.config import settings

logger = logging.getLogger("agent.tools")

_TIMEOUT = httpx.Timeout(15.0)


# ── Helper : appel HTTP vers un microservice ──────────────────────────────────
async def _call_service(url: str, tenant_id: str, params: dict = None) -> dict:
    """Appel GET async vers un microservice avec gestion d'erreur gracieuse."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            r = await client.get(url, params={"tenant_id": tenant_id, **(params or {})})
            r.raise_for_status()
            return {"success": True, "data": r.json()}
    except httpx.TimeoutException:
        logger.warning(f"Timeout: {url}")
        return {"success": False, "error": f"Service indisponible (timeout) : {url}"}
    except httpx.HTTPStatusError as e:
        logger.error(f"HTTP Error {e.response.status_code}: {url}")
        return {"success": False, "error": f"Erreur HTTP {e.response.status_code}"}
    except Exception as e:
        logger.error(f"Erreur inattendue: {e}")
        return {"success": False, "error": str(e)}


async def _post_service(url: str, payload: dict) -> dict:
    """Appel POST async vers un microservice."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            r = await client.post(url, json=payload)
            r.raise_for_status()
            return {"success": True, "data": r.json()}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ══════════════════════════════════════════════════════════════════════════════
# CRM Tools
# ══════════════════════════════════════════════════════════════════════════════

@tool
async def get_crm_contacts(tenant_id: str, status_filter: Optional[str] = None) -> str:
    """
    Récupère la liste des contacts/leads du CRM pour la startup.
    
    Args:
        tenant_id: Identifiant unique du tenant (startup)
        status_filter: Filtre optionnel ('lead', 'prospect', 'customer')
    
    Returns:
        JSON avec la liste des contacts et leurs statuts
    """
    params = {"status": status_filter} if status_filter else {}
    result = await _call_service(
        f"{settings.CRM_SERVICE_URL}/contacts",
        tenant_id=tenant_id,
        params=params,
    )
    if result["success"]:
        contacts = result["data"]
        return f"✅ CRM - {len(contacts.get('contacts', []))} contacts trouvés : {contacts}"
    return f"⚠️ CRM indisponible : {result['error']}"


@tool
async def get_crm_pipeline(tenant_id: str) -> str:
    """
    Récupère l'état du pipeline commercial (deals en cours, valeurs, étapes).
    
    Args:
        tenant_id: Identifiant unique du tenant (startup)
    
    Returns:
        JSON avec les deals du pipeline et leur valeur totale
    """
    result = await _call_service(
        f"{settings.CRM_SERVICE_URL}/pipeline",
        tenant_id=tenant_id,
    )
    if result["success"]:
        return f"✅ Pipeline CRM : {result['data']}"
    return f"⚠️ Service CRM pipeline indisponible : {result['error']}"


@tool
async def create_crm_contact(
    tenant_id: str,
    name: str,
    email: str,
    company: str,
    status: str = "lead",
) -> str:
    """
    Crée un nouveau contact dans le CRM de la startup.
    
    Args:
        tenant_id: Identifiant unique du tenant
        name: Nom complet du contact
        email: Adresse email du contact  
        company: Société du contact
        status: Statut initial ('lead', 'prospect', 'customer')
    
    Returns:
        Confirmation de création avec l'ID du contact
    """
    result = await _post_service(
        f"{settings.CRM_SERVICE_URL}/contacts",
        payload={
            "tenant_id": tenant_id,
            "name": name,
            "email": email,
            "company": company,
            "status": status,
        },
    )
    if result["success"]:
        return f"✅ Contact créé : {result['data']}"
    return f"⚠️ Impossible de créer le contact : {result['error']}"


# ══════════════════════════════════════════════════════════════════════════════
# Analytics Tools
# ══════════════════════════════════════════════════════════════════════════════

@tool
async def get_analytics_kpis(tenant_id: str, period: str = "month") -> str:
    """
    Récupère les KPIs clés de la startup (MRR, churn, NPS, croissance).
    
    Args:
        tenant_id: Identifiant unique du tenant
        period: Période d'analyse ('day', 'week', 'month', 'quarter', 'year')
    
    Returns:
        JSON avec tous les indicateurs de performance clés
    """
    result = await _call_service(
        f"{settings.ANALYTICS_SERVICE_URL}/kpis",
        tenant_id=tenant_id,
        params={"period": period},
    )
    if result["success"]:
        return f"✅ KPIs ({period}) : {result['data']}"
    return f"⚠️ Service Analytics indisponible : {result['error']}"


@tool
async def get_analytics_report(tenant_id: str, report_type: str = "sales") -> str:
    """
    Génère un rapport analytique détaillé.
    
    Args:
        tenant_id: Identifiant unique du tenant
        report_type: Type de rapport ('sales', 'marketing', 'product', 'finance')
    
    Returns:
        Rapport analytique structuré avec données et tendances
    """
    result = await _call_service(
        f"{settings.ANALYTICS_SERVICE_URL}/reports",
        tenant_id=tenant_id,
        params={"type": report_type},
    )
    if result["success"]:
        return f"✅ Rapport {report_type} : {result['data']}"
    return f"⚠️ Rapport indisponible : {result['error']}"


# ══════════════════════════════════════════════════════════════════════════════
# Emailing Tools
# ══════════════════════════════════════════════════════════════════════════════

@tool
async def get_email_campaigns(tenant_id: str) -> str:
    """
    Récupère la liste des campagnes email et leurs statistiques.
    
    Args:
        tenant_id: Identifiant unique du tenant
    
    Returns:
        JSON avec toutes les campagnes, taux d'ouverture et de clics
    """
    result = await _call_service(
        f"{settings.EMAILING_SERVICE_URL}/campaigns",
        tenant_id=tenant_id,
    )
    if result["success"]:
        return f"✅ Campagnes email : {result['data']}"
    return f"⚠️ Service Email indisponible : {result['error']}"


@tool
async def send_email_campaign(
    tenant_id: str,
    campaign_name: str,
    subject: str,
    recipient_segment: str = "all",
) -> str:
    """
    Planifie et envoie une campagne email à un segment de contacts.
    
    Args:
        tenant_id: Identifiant unique du tenant
        campaign_name: Nom de la campagne
        subject: Objet de l'email
        recipient_segment: Segment cible ('all', 'leads', 'customers', 'churned')
    
    Returns:
        Confirmation d'envoi avec le nombre de destinataires
    """
    result = await _post_service(
        f"{settings.EMAILING_SERVICE_URL}/send",
        payload={
            "tenant_id": tenant_id,
            "campaign_name": campaign_name,
            "subject": subject,
            "segment": recipient_segment,
        },
    )
    if result["success"]:
        return f"✅ Campagne envoyée : {result['data']}"
    return f"⚠️ Envoi impossible : {result['error']}"


# ── Liste de tous les tools disponibles ──────────────────────────────────────
ALL_TOOLS = [
    get_crm_contacts,
    get_crm_pipeline,
    create_crm_contact,
    get_analytics_kpis,
    get_analytics_report,
    get_email_campaigns,
    send_email_campaign,
]
