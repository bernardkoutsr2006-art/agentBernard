"""
Agentia — Analytics Service (Mock réaliste avec KPIs par tenant)
"""
from datetime import datetime, timedelta
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from shared.config import settings
from shared.models import HealthResponse

app = FastAPI(title="Agentia — Analytics Service", version=settings.APP_VERSION)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

MOCK_ANALYTICS = {
    "tenant_startup_alpha": {
        "month": {
            "mrr": 14200, "mrr_growth": 12.5, "churn_rate": 2.1,
            "nps": 67, "new_customers": 8, "active_users": 342,
            "cac": 480, "ltv": 8500, "ltv_cac_ratio": 17.7,
            "revenue": 42600, "expenses": 31000, "burn_rate": 31000,
            "runway_months": 14, "conversion_rate": 3.8,
        },
        "week": {
            "mrr": 14200, "active_users": 289, "new_signups": 23,
            "support_tickets": 7, "avg_response_time_ms": 340,
        },
    },
    "tenant_startup_beta": {
        "month": {
            "mrr": 3800, "mrr_growth": 5.2, "churn_rate": 4.5,
            "nps": 42, "new_customers": 3, "active_users": 89,
            "cac": 900, "ltv": 3200, "ltv_cac_ratio": 3.6,
            "revenue": 11400, "expenses": 14000, "burn_rate": 14000,
            "runway_months": 6, "conversion_rate": 1.9,
        },
    },
}

MOCK_REPORTS = {
    "sales": {
        "title": "Rapport Commercial",
        "summary": "Croissance constante sur le pipeline. 3 deals en phase de closing.",
        "highlights": ["MRR en hausse de 12.5%", "8 nouveaux clients ce mois", "Taux de conversion: 3.8%"],
        "risks": ["Churn légèrement au-dessus du benchmark (2.1% vs 1.5% secteur)"],
        "recommendations": ["Mettre en place un programme de fidélisation", "Réduire le cycle de vente moyen"],
    },
    "marketing": {
        "title": "Rapport Marketing",
        "summary": "CAC en amélioration grâce aux campagnes inbound.",
        "highlights": ["CAC réduit de 15% vs mois précédent", "NPS: 67 (Good)"],
        "risks": ["Dépendance forte sur 1 canal d'acquisition"],
        "recommendations": ["Diversifier les canaux d'acquisition", "Lancer une campagne email de réactivation"],
    },
    "finance": {
        "title": "Rapport Financier",
        "summary": "Runway de 14 mois. Rentabilité prévue dans 8 mois.",
        "highlights": ["Revenue: 42 600€", "Burn rate: 31 000€/mois"],
        "risks": ["Burn rate élevé si croissance ralentit"],
        "recommendations": ["Identifier 2-3 postes d'économies", "Préparer le prochain tour de financement"],
    },
}


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(service="analytics")


@app.get("/kpis")
async def get_kpis(tenant_id: str = Query(...), period: str = Query("month")):
    data = MOCK_ANALYTICS.get(tenant_id, {})
    kpis = data.get(period, data.get("month", {}))
    return {"tenant_id": tenant_id, "period": period, "kpis": kpis, "generated_at": datetime.utcnow().isoformat()}


@app.get("/reports")
async def get_report(tenant_id: str = Query(...), type: str = Query("sales")):
    tenant_data = MOCK_ANALYTICS.get(tenant_id, {}).get("month", {})
    report = MOCK_REPORTS.get(type, MOCK_REPORTS["sales"]).copy()
    report["tenant_id"] = tenant_id
    report["period"] = "Dernier mois"
    report["data"] = tenant_data
    report["generated_at"] = datetime.utcnow().isoformat()
    return report


@app.get("/metrics")
async def get_metrics(tenant_id: str = Query(...)):
    """Métriques temps réel pour le dashboard."""
    data = MOCK_ANALYTICS.get(tenant_id, {}).get("month", {})
    return {
        "tenant_id": tenant_id,
        "metrics": [
            {"name": "MRR", "value": data.get("mrr", 0), "unit": "€", "trend": "+12.5%"},
            {"name": "Active Users", "value": data.get("active_users", 0), "unit": "", "trend": "+8%"},
            {"name": "NPS", "value": data.get("nps", 0), "unit": "/100", "trend": "+5pts"},
            {"name": "Churn Rate", "value": data.get("churn_rate", 0), "unit": "%", "trend": "-0.3%"},
            {"name": "LTV/CAC", "value": data.get("ltv_cac_ratio", 0), "unit": "x", "trend": "+1.2x"},
            {"name": "Runway", "value": data.get("runway_months", 0), "unit": "mois", "trend": "stable"},
        ],
        "timestamp": datetime.utcnow().isoformat(),
    }
