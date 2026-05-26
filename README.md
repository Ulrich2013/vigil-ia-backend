# Vigil IA v1.0 — Backend FastAPI + SQLite

> Plateforme de risque bancaire unifié — Fraude · CashFlow PME · GeoRisk · IA Claude

## Architecture

```
Vigil IA v1.0
├── FraudScoringService      (Sentinelle — 12 signaux fraude)
├── CashFlowScoringService   (FinIQ — 8 signaux santé PME)
├── RiskMembraneService      (Score unifié : 50% fraude + 35% PME + 15% géo)
├── AIAnalysisService        (Claude sur vraies alertes Sentinelle)
└── SQLiteRepository         (Persistance réelle — vigil_ia.db)
```

## Installation

```bash
# 1. Cloner / extraire le projet
cd vigil-ia-backend

# 2. Environnement Python
python -m venv .venv
source .venv/bin/activate          # Linux/Mac
.venv\Scripts\activate             # Windows

# 3. Dépendances
pip install -r requirements.txt

# 4. Variables d'environnement
cp .env.example .env
# Éditer .env — ajouter ANTHROPIC_API_KEY

# 5. Lancer
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Démarrage automatique

- **Premier lancement** → SQLite créé + seed automatique (350 clients · 5 000 txs · ~140 PMEs)
- **Lancements suivants** → données préservées (décisions analystes, audit trail)
- **Réinitialiser** → supprimer `vigil_ia.db` et relancer

## API — Nouveaux endpoints Vigil IA

```
GET  /api/v1/unified-risk/alerts/{uid}    → Score unifié Membrane (fraude + PME + géo)
GET  /api/v1/pme/dashboard                → KPIs portefeuille PME
GET  /api/v1/pme/profiles                 → Liste PMEs paginée + filtres
GET  /api/v1/pme/profiles/{client_uid}    → Profil PME complet + snapshots 90j
GET  /api/v1/pme/cashflow/{client_uid}    → Score CashFlow recalculé live
GET  /api/v1/georisk/combined             → Carte fraude + stress PME
POST /api/v1/alerts/{uid}/ai-analysis     → Analyse Claude IA
```

## Documentation interactive

→ http://localhost:8000/docs

## Migration PostgreSQL (future)

```bash
# Une seule ligne dans .env suffit
DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/vigil_ia
pip install psycopg2-binary
# Toutes les requêtes fonctionnent sans modification
```
