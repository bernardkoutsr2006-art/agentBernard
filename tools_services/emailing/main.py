"""
Agentia — Emailing Service (Mock réaliste)
"""
import uuid
from datetime import datetime
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from shared.config import settings
from shared.models import HealthResponse

app = FastAPI(title="Agentia — Emailing Service", version=settings.APP_VERSION)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

MOCK_CAMPAIGNS = {
    "tenant_startup_alpha": [
        {"campaign_id": "camp_001", "name": "Newsletter Avril", "status": "sent",
         "sent_count": 342, "open_rate": 28.4, "click_rate": 6.2, "date": "2026-04-01"},
        {"campaign_id": "camp_002", "name": "Promo Spring Deal", "status": "sent",
         "sent_count": 180, "open_rate": 34.1, "click_rate": 9.8, "date": "2026-03-15"},
        {"campaign_id": "camp_003", "name": "Onboarding Séquence", "status": "scheduled",
         "sent_count": 0, "open_rate": 0, "click_rate": 0, "date": "2026-04-20"},
    ],
    "tenant_startup_beta": [
        {"campaign_id": "camp_101", "name": "Welcome Email", "status": "sent",
         "sent_count": 89, "open_rate": 52.0, "click_rate": 18.5, "date": "2026-04-05"},
    ],
}


class SendCampaignPayload(BaseModel):
    tenant_id: str
    campaign_name: str
    subject: str
    segment: str = "all"


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(service="emailing")


@app.get("/campaigns")
async def get_campaigns(tenant_id: str = Query(...)):
    campaigns = MOCK_CAMPAIGNS.get(tenant_id, [])
    avg_open = sum(c["open_rate"] for c in campaigns if c["status"] == "sent") / max(len([c for c in campaigns if c["status"] == "sent"]), 1)
    return {
        "tenant_id": tenant_id,
        "campaigns": campaigns,
        "total": len(campaigns),
        "avg_open_rate": round(avg_open, 1),
    }


@app.post("/send")
async def send_campaign(payload: SendCampaignPayload):
    tenant_campaigns = MOCK_CAMPAIGNS.setdefault(payload.tenant_id, [])
    # Simuler le nombre de destinataires selon le segment
    segment_counts = {"all": 200, "leads": 80, "customers": 120, "churned": 30}
    recipients = segment_counts.get(payload.segment, 100)

    new_campaign = {
        "campaign_id": f"camp_{uuid.uuid4().hex[:6]}",
        "name": payload.campaign_name,
        "subject": payload.subject,
        "status": "sent",
        "sent_count": recipients,
        "open_rate": 0.0,  # Sera mis à jour après envoi réel
        "click_rate": 0.0,
        "segment": payload.segment,
        "date": datetime.utcnow().strftime("%Y-%m-%d"),
    }
    tenant_campaigns.append(new_campaign)
    return {
        "success": True,
        "campaign": new_campaign,
        "message": f"Campagne '{payload.campaign_name}' envoyée à {recipients} destinataires",
    }


@app.get("/stats")
async def get_email_stats(tenant_id: str = Query(...)):
    campaigns = MOCK_CAMPAIGNS.get(tenant_id, [])
    sent = [c for c in campaigns if c["status"] == "sent"]
    return {
        "tenant_id": tenant_id,
        "total_campaigns": len(campaigns),
        "total_emails_sent": sum(c["sent_count"] for c in sent),
        "avg_open_rate": round(sum(c["open_rate"] for c in sent) / max(len(sent), 1), 1),
        "avg_click_rate": round(sum(c["click_rate"] for c in sent) / max(len(sent), 1), 1),
    }
