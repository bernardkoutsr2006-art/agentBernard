# Agentia 🤖 — Plateforme IA B2B Ultra-Robuste

> **Agent IA autonome multi-tenant** construit avec LangGraph + Groq (`llama-3.3-70b-versatile`) dans une architecture microservices.

---

## 🏗️ Architecture

```
Client → API Gateway → Agent Orchestrateur (LangGraph)
                              ↓           ↓         ↓
                           RAG         Memory    Tool Services
                         (Qdrant)  (Redis+PG)  (CRM/Analytics/Email)
```

## 🎯 Fonctionnalités

| Module | Technologie | Description |
|--------|-------------|-------------|
| **LLM** | Groq · llama-3.3-70b | Inférence ultra-rapide |
| **Orchestration** | LangGraph StateGraph | Agent autonome fiable |
| **RAG** | Qdrant + MultiQueryRetriever | Documents multi-tenant |
| **Re-ranking** | BGE-reranker-base (local) | Précision maximale |
| **Mémoire** | Redis + PostgreSQL | Session + long terme |
| **Résumé** | ConversationSummaryBufferMemory | Contexte infini |
| **Auth** | JWT multi-tenant | Isolation totale |
| **Embeddings** | all-MiniLM-L6-v2 (local) | 100% gratuit |
| **Monitoring** | Prometheus + AsyncCallbackHandler | Latences en temps réel |
| **Frontend** | HTML/CSS/JS premium | Dashboard complet |

---

## 🚀 Démarrage Rapide

### 1. Prérequis
- Docker Desktop installé et démarré
- Clé API Groq (gratuite sur [console.groq.com](https://console.groq.com))

### 2. Configuration
```bash
# Copier le fichier d'environnement
cp .env.example .env

# Éditer .env et ajouter votre clé Groq
# GROQ_API_KEY=gsk_votre_cle_ici
```

### 3. Lancement
```bash
docker compose up --build
```

### 4. Accès
| Service | URL |
|---------|-----|
| **Frontend Dashboard** | http://localhost:3000 |
| **API Gateway** (Swagger) | http://localhost:8000/docs |
| **Agent Service** | http://localhost:8001/docs |
| **RAG Service** | http://localhost:8002/docs |
| **Memory Service** | http://localhost:8003/docs |
| **Ingestion Service** | http://localhost:8004/docs |
| **Prometheus Metrics** | http://localhost:9090/metrics |

---

## 🔑 Authentification

Récupérez les tokens JWT de démo :
```bash
curl http://localhost:8000/auth/demo-tokens
```

Utilisez le token dans vos requêtes :
```bash
curl -X POST http://localhost:8000/v1/chat \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "user_input": "Analyse nos KPIs du mois",
    "tenant_context": {
      "tenant_id": "tenant_startup_alpha",
      "startup_name": "StartupAlpha",
      "sector": "FinTech",
      "user_role": "CEO",
      "tier": "pro"
    }
  }'
```

---

## 📄 Upload de Documents (RAG)

```bash
curl -X POST http://localhost:8000/v1/documents/upload \
  -H "Authorization: Bearer <TOKEN>" \
  -F "file=@votre_document.pdf" \
  -F "tenant_id=tenant_startup_alpha"
```

---

## 🔐 Sécurité Multi-Tenant

- Chaque tenant est isolé par `tenant_id` dans Qdrant (filtre `must`)
- Les JWT contiennent le `tenant_id` et sont validés à chaque requête
- L'agent refuse catégoriquement de croiser les données entre tenants
- Suppression RGPD : `DELETE /v1/documents/{tenant_id}`

---

## 🧩 Flux du Graphe LangGraph

```
START
  → memory_load       (Redis/PostgreSQL)
  → semantic_router   (greeting/rag/tools/direct)
     ├─ greeting  → memory_save → END
     └─ rag_retrieval → llm
                         ├─ tools? → tool_executor → llm → memory_save → END
                         └─ réponse → memory_save → END
```

---

## 🛠️ Développement

```bash
# Lancer uniquement l'infrastructure
docker compose up qdrant redis postgres -d

# Lancer un service en mode dev
cd agent
pip install -r requirements.txt
uvicorn main:app --reload --port 8001
```

---

## 📊 Monitoring

Les métriques Prometheus sont exposées sur `:9090/metrics` :
- `agentia_llm_requests_total` — Nombre d'appels Groq
- `agentia_llm_latency_seconds` — Latence d'inférence
- `agentia_retrieval_latency_seconds` — Latence RAG
- `agentia_tool_calls_total` — Appels d'outils par status
- `agentia_routing_decisions_total` — Distribution du routing

---

## 📁 Structure

```
agentia/
├── gateway/          # API Gateway (Auth + Rate Limiting)
├── agent/            # Orchestrateur LangGraph + Groq
│   ├── graph/        # Nœuds, arêtes, état du graphe
│   ├── prompts/      # System Prompt V2
│   ├── tools/        # Tools CRM/Analytics/Emailing
│   ├── parsers/      # PydanticOutputParser + Retry
│   └── callbacks/    # Monitoring Prometheus
├── rag/              # Service RAG (Qdrant)
├── memory/           # Redis + PostgreSQL + Résumés
├── ingestion/        # Pipeline documents (webhook + batch)
├── tools_services/   # CRM, Analytics, Emailing
├── shared/           # Modèles Pydantic + Config + Auth
├── frontend/         # Dashboard Web premium
└── docker-compose.yml
```

---

## 📜 Licence

MIT — Libre d'utilisation pour vos projets commerciaux.
