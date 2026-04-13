"""
Agentia — CRM Tool Service (Mock réaliste)
Simule un CRM avec données par tenant pour démonstration.
"""
import random
import uuid
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from shared.config import settings
from shared.models import CRMContact, HealthResponse

app = FastAPI(title="Agentia — CRM Service", version=settings.APP_VERSION)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ── Données mock par tenant ───────────────────────────────────────────────────
MOCK_DATA = {
    "tenant_startup_alpha": {
        "contacts": [
            CRMContact(id="c1", name="Marie Dupont", email="marie@acme.fr", company="ACME Corp", status="customer", value=12500.0),
            CRMContact(id="c2", name="Jean Martin", email="jean@startup.io", company="StartupIO", status="prospect", value=5000.0),
            CRMContact(id="c3", name="Sophie Chen", email="sophie@scale.ai", company="ScaleAI", status="lead", value=0.0),
            CRMContact(id="c4", name="Thomas Berger", email="t.berger@finco.de", company="FinCo", status="customer", value=28000.0),
        ],
        "pipeline": {
            "total_value": 45500.0,
            "deals": [
                {"name": "ACME Renouvellement", "stage": "closing", "value": 15000, "probability": 90},
                {"name": "StartupIO Expansion", "stage": "negotiation", "value": 8000, "probability": 60},
                {"name": "ScaleAI Découverte", "stage": "qualification", "value": 3000, "probability": 20},
            ]
        }
    },
    "tenant_startup_beta": {
        "contacts": [
            CRMContact(id="c5", name="Alice Bernard", email="alice@healthplus.fr", company="HealthPlus", status="customer", value=7500.0),
            CRMContact(id="c6", name="Marc Lefèvre", email="marc@biotech.eu", company="BioTech EU", status="lead", value=0.0),
        ],
        "pipeline": {
            "total_value": 7500.0,
            "deals": [
                {"name": "HealthPlus Plan Pro", "stage": "closing", "value": 7500, "probability": 85},
            ]
        }
    }
}

def _get_tenant_data(tenant_id: str) -> dict:
    """Retourne les données mock du tenant ou des données vides."""
    return MOCK_DATA.get(tenant_id, {"contacts": [], "pipeline": {"total_value": 0, "deals": []}})


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(service="crm")


@app.get("/contacts")
async def get_contacts(
    tenant_id: str = Query(...),
    status: Optional[str] = Query(None),
):
    data = _get_tenant_data(tenant_id)
    contacts = data["contacts"]
    if status:
        contacts = [c for c in contacts if c.status == status]
    return {
        "tenant_id": tenant_id,
        "contacts": [c.model_dump() for c in contacts],
        "total": len(contacts),
    }


@app.post("/contacts")
async def create_contact(payload: dict):
    tenant_id = payload.get("tenant_id")
    new_contact = CRMContact(
        id=str(uuid.uuid4())[:8],
        name=payload.get("name", ""),
        email=payload.get("email", ""),
        company=payload.get("company", ""),
        status=payload.get("status", "lead"),
    )
    if tenant_id in MOCK_DATA:
        MOCK_DATA[tenant_id]["contacts"].append(new_contact)
    return {"created": True, "contact": new_contact.model_dump()}


@app.get("/pipeline")
async def get_pipeline(tenant_id: str = Query(...)):
    data = _get_tenant_data(tenant_id)
    return {"tenant_id": tenant_id, "pipeline": data["pipeline"]}


@app.get("/stats")
async def get_stats(tenant_id: str = Query(...)):
    data = _get_tenant_data(tenant_id)
    contacts = data["contacts"]
    return {
        "tenant_id": tenant_id,
        "total_contacts": len(contacts),
        "by_status": {
            "lead": len([c for c in contacts if c.status == "lead"]),
            "prospect": len([c for c in contacts if c.status == "prospect"]),
            "customer": len([c for c in contacts if c.status == "customer"]),
        },
        "total_pipeline_value": data["pipeline"]["total_value"],
    }
