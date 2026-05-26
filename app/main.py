"""
vigil-ia / app/main.py
──────────────────────────────────────────────────────────────────────────────
Application FastAPI Vigil IA avec persistance SQLite.

Logique de démarrage :
  1. SQLAlchemy crée les tables si elles n'existent pas (idempotent).
  2. Si la base est vide (premier lancement) → seed automatique.
  3. Si la base contient déjà des données → aucun seed (données préservées).

Conséquence : après le premier lancement, les décisions des analystes
(statuts d'alertes, notes d'audit) survivent à tous les redémarrages.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.routers import alerts, audit, dashboard, georisk, system, transactions
from app.routers.unified_risk import router as unified_risk_router
from app.seed.fake_data import generate_demo_dataset
from app.services.repository import repo

logging.basicConfig(level=logging.INFO, format="%(levelname)s │ %(name)s │ %(message)s")
log = logging.getLogger("vigil-ia")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Vigil IA — Plateforme de Risque Bancaire Unifié",
        version="1.0.0",
        description=(
            "**Vigil IA** fusionne Sentinelle Bancaire (détection fraude) "
            "et FinIQ Québec (CashFlow PME, AML, Open Banking) "
            "avec persistance **SQLite** — zéro installation requise.\n\n"
            "**Modules actifs :**\n"
            "- FraudScoringService — 12 signaux fraude\n"
            "- CashFlowScoringService — 8 signaux santé PME\n"
            "- RiskMembraneService — score unifié (50% fraude + 35% PME + 15% géo)\n"
            "- AIAnalysisService — Claude IA sur vraies données\n"
            "- GeoRisk combiné — carte fraude + stress PME"
        ),
        contact={"name": "Vigil IA", "email": "api@vigilia.ca"},
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.on_event("startup")
    def startup() -> None:
        """
        Démarrage conditionnel :
          - Base vide   → génère et persiste les données de démo
          - Base existante → charge silencieusement, données préservées
        """
        if repo.is_empty():
            log.info("Base SQLite vide — génération des données de démo…")
            clients, txs, alerts_d, branches, pmes = generate_demo_dataset(
                client_count=settings.seed_client_count,
                transaction_count=settings.seed_transaction_count,
            )
            repo.set_data(
                clients=clients,
                transactions=txs,
                alerts=alerts_d,
                branches=branches,
                pme_profiles=pmes,
            )
            log.info(
                "Seed terminé — %d clients · %d transactions · %d alertes · %d PMEs",
                len(clients), len(txs), len(alerts_d), len(pmes),
            )
        else:
            log.info("Base SQLite existante — données préservées. Prêt.")

    # ── Routers ──────────────────────────────────────────────────────────────
    pfx = settings.api_prefix
    app.include_router(system.router,           prefix=pfx)
    app.include_router(dashboard.router,        prefix=pfx)
    app.include_router(transactions.router,     prefix=pfx)
    app.include_router(alerts.router,           prefix=pfx)
    app.include_router(georisk.router,          prefix=pfx)
    app.include_router(audit.router,            prefix=pfx)
    app.include_router(unified_risk_router,     prefix=pfx)

    return app


app = create_app()
