"""
vigil-ia / app/routers/system.py
──────────────────────────────────────────────────────────────────────────────
Router système — santé + régénération du seed.
Mis à jour : passe les pme_profiles au repo.set_data().
"""
from __future__ import annotations

from fastapi import APIRouter

from app.core.config import settings
from app.schemas.api import SeedResponse
from app.seed.fake_data import generate_demo_dataset
from app.services.repository import repo

router = APIRouter(tags=["system"])


@router.get("/health")
def health_check() -> dict:
    return {
        "status":      "ok",
        "app_name":    settings.app_name,
        "version":     settings.app_version,
        "environment": "vigil-ia-sqlite",
        "database":    "SQLite — vigil_ia.db",
    }


@router.post("/seed/regenerate", response_model=SeedResponse)
def regenerate_seed_data(
    clients:      int = 350,
    transactions: int = 5000,
) -> SeedResponse:
    clients_d, txs_d, alerts_d, branches_d, pmes_d = generate_demo_dataset(
        client_count=clients,
        transaction_count=transactions,
    )
    repo.set_data(
        clients=clients_d,
        transactions=txs_d,
        alerts=alerts_d,
        branches=branches_d,
        pme_profiles=pmes_d,
    )
    return SeedResponse(
        clients=len(clients_d),
        transactions=len(txs_d),
        alerts=len(alerts_d),
        pme_profiles=len(pmes_d),
        message=f"Vigil IA — {len(clients_d)} clients, {len(txs_d)} transactions, "
                f"{len(alerts_d)} alertes, {len(pmes_d)} PMEs générés et persistés en SQLite.",
    )
