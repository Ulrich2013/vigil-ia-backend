"""
vigil-ia / app/routers/unified_risk.py
──────────────────────────────────────────────────────────────────────────────
Router Vigil IA — Endpoints du score unifié et du module PME.

Nouveaux endpoints Phase 1 :
  GET  /unified-risk/alerts/{alert_uid}     → Score unifié d'une alerte fraude
  GET  /pme/profiles                        → Liste paginée des PME
  GET  /pme/profiles/{client_uid}           → Profil PME d'un client
  GET  /pme/dashboard                       → Résumé tableau de bord PME
  GET  /pme/cashflow/{client_uid}           → Score CashFlow recalculé
  GET  /georisk/combined                    → Carte GeoRisk combinée fraude+PME
  POST /alerts/{alert_uid}/ai-analysis      → Analyse Claude sur données réelles
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query

from app.models.entities import (
    AlertStatus,
    PMEHealthLevel,
)
from app.schemas.api import (
    AIAnalysisOut,
    CashFlowResultOut,
    CashFlowSignalOut,
    GeoRiskPMEPoint,
    PMEDashboardSummary,
    PMEProfileOut,
    CashFlowSnapshotOut,
    PaginatedResponse,
    SignalOut,
    UnifiedRiskScoreOut,
)
from app.services.audit_service import create_audit_log
from app.services.cashflow_scoring import CashFlowScoringService
from app.services.repository import repo
from app.services.risk_membrane import RiskMembraneService

router = APIRouter(tags=["vigil-ia"])


# ─── Helpers de sérialisation ───────────────────────────────────────────────

def _pme_to_out(p) -> PMEProfileOut:
    return PMEProfileOut(
        pme_uid=p.pme_uid,
        client_uid=p.client_uid,
        company_name=p.company_name,
        sector=p.sector,
        city=p.city,
        province=p.province,
        postal_code=p.postal_code,
        annual_revenue_estimate=p.annual_revenue_estimate,
        employee_count=p.employee_count,
        account_open_since=p.account_open_since,
        current_balance=p.current_balance,
        average_monthly_balance=p.average_monthly_balance,
        credit_limit=p.credit_limit,
        credit_utilization_pct=p.credit_utilization_pct,
        days_until_projected_zero=p.days_until_projected_zero,
        cashflow_trend=p.cashflow_trend.value,
        health_score=p.health_score,
        health_level=p.health_level.value,
        snapshots_90d=[
            CashFlowSnapshotOut(
                date=s.date, balance=s.balance,
                inflow=s.inflow, outflow=s.outflow, net=s.net,
            )
            for s in p.snapshots_90d
        ],
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _unified_to_out(u) -> UnifiedRiskScoreOut:
    return UnifiedRiskScoreOut(
        client_uid=u.client_uid,
        fraud_score=u.fraud_score,
        fraud_level=u.fraud_level.value,
        fraud_alert_type=u.fraud_alert_type,
        fraud_signals=[SignalOut(**s) for s in u.fraud_signals],
        has_pme_profile=u.has_pme_profile,
        pme_health_score=u.pme_health_score,
        pme_health_level=u.pme_health_level.value if u.pme_health_level else None,
        pme_cashflow_trend=u.pme_cashflow_trend.value if u.pme_cashflow_trend else None,
        pme_days_to_zero=u.pme_days_to_zero,
        pme_cashflow_signals=[
            CashFlowSignalOut(
                code=s.code, label=s.label, penalty=s.penalty, detail=s.detail,
            )
            for s in u.pme_cashflow_signals
        ],
        city_risk_index=u.city_risk_index,
        city=u.city,
        unified_score=u.unified_score,
        unified_level=u.unified_level.value,
        primary_hypothesis=u.primary_hypothesis,
        secondary_hypothesis=u.secondary_hypothesis,
        context_explanation=u.context_explanation,
        recommended_action=u.recommended_action,
        probability_fraud=u.probability_fraud,
        probability_distress=u.probability_distress,
        probability_normal=u.probability_normal,
        scored_at=u.scored_at,
    )


# ─── Endpoints Unified Risk ─────────────────────────────────────────────────

@router.get("/unified-risk/alerts/{alert_uid}", response_model=UnifiedRiskScoreOut)
def get_unified_risk_for_alert(alert_uid: str) -> UnifiedRiskScoreOut:
    """
    Calcule (ou retourne depuis le cache) le score unifié Vigil IA
    pour une alerte fraude existante.

    Fusionne :
      - les signaux fraude de l'alerte (Sentinelle)
      - le profil CashFlow du client PME si disponible (FinIQ)
      - l'indice GeoRisk de la ville de la transaction (Sentinelle)
    """
    alert = repo.alerts.get(alert_uid)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")

    # Retourne le cache si disponible
    cached = repo.get_unified_score(alert_uid)
    if cached:
        return _unified_to_out(cached)

    # Récupère les données nécessaires
    tx     = repo.transactions.get(alert.transaction_uid)
    client = repo.clients.get(alert.client_uid)
    if tx is None or client is None:
        raise HTTPException(status_code=404, detail="Transaction ou client introuvable.")

    # Score CashFlow si profil PME disponible
    pme_profile  = repo.get_pme_profile(alert.client_uid)
    cashflow_res = CashFlowScoringService.score(pme_profile) if pme_profile else None

    # Indice GeoRisk de la ville
    city_risks   = {r["city"]: r["risk_index"] for r in repo.city_risk_summary()}
    city_risk_index = city_risks.get(tx.city, 30.0)

    # Reconstruction du ScoreResult depuis l'alerte (pour éviter de re-scorer)
    from app.services.fraud_scoring import ScoreResult
    from app.models.entities import RiskLevel
    fraud_result = ScoreResult(
        risk_score=alert.risk_score,
        risk_level=alert.risk_level,
        alert_type=alert.alert_type,
        explanation=alert.explanation,
        recommended_action=alert.recommended_action,
        signals=alert.signals,
    )

    unified = RiskMembraneService.fuse(
        client_uid=alert.client_uid,
        city=tx.city,
        fraud_result=fraud_result,
        cashflow_result=cashflow_res,
        city_risk_index=city_risk_index,
    )

    # Mise en cache
    repo.cache_unified_score(alert_uid, unified)

    return _unified_to_out(unified)


# ─── Endpoints PME ──────────────────────────────────────────────────────────

@router.get("/pme/dashboard", response_model=PMEDashboardSummary)
def pme_dashboard() -> PMEDashboardSummary:
    """Résumé agrégé du portefeuille PME pour le tableau de bord."""
    return PMEDashboardSummary(**repo.pme_dashboard_summary())


@router.get("/pme/profiles", response_model=PaginatedResponse)
def list_pme_profiles(
    sector:       str | None = None,
    health_level: str | None = None,
    city:         str | None = None,
    limit:        int = Query(50, ge=1, le=200),
    offset:       int = Query(0, ge=0),
) -> PaginatedResponse:
    """Liste paginée des PMEs — filtrée par secteur, niveau de santé ou ville."""
    total, profiles = repo.list_pme_profiles(
        sector=sector,
        health_level=health_level,
        city=city,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[_pme_to_out(p).model_dump() for p in profiles],
    )


@router.get("/pme/profiles/{client_uid}", response_model=PMEProfileOut)
def get_pme_profile(client_uid: str) -> PMEProfileOut:
    """Retourne le profil PME complet d'un client avec ses snapshots 90j."""
    profile = repo.get_pme_profile(client_uid)
    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="Aucun profil PME pour ce client. Il s'agit peut-être d'un particulier.",
        )
    return _pme_to_out(profile)


@router.get("/pme/cashflow/{client_uid}", response_model=CashFlowResultOut)
def get_cashflow_score(client_uid: str) -> CashFlowResultOut:
    """Recalcule le score CashFlow en temps réel pour un client PME."""
    profile = repo.get_pme_profile(client_uid)
    if profile is None:
        raise HTTPException(status_code=404, detail="Profil PME introuvable.")
    result = CashFlowScoringService.score(profile)
    return CashFlowResultOut(
        pme_uid=result.pme_uid,
        health_score=result.health_score,
        health_level=result.health_level.value,
        cashflow_trend=result.cashflow_trend.value,
        days_to_zero=result.days_to_zero,
        signals=[
            CashFlowSignalOut(code=s.code, label=s.label, penalty=s.penalty, detail=s.detail)
            for s in result.signals
        ],
        explanation=result.explanation,
        recommended_action=result.recommended_action,
        scored_at=result.scored_at,
    )


# ─── Endpoint GeoRisk combiné ───────────────────────────────────────────────

@router.get("/georisk/combined", response_model=list[GeoRiskPMEPoint])
def georisk_combined() -> list[GeoRiskPMEPoint]:
    """
    Retourne les données de la carte GeoRisk enrichie Vigil IA.
    Superpose pour chaque ville :
      - les alertes fraude (depuis Sentinelle)
      - la santé des PMEs (depuis CashFlow)
    → Permet d'afficher 2 couches sur la même carte Leaflet.
    """
    from statistics import mean as _mean

    city_fraud = {r["city"]: r for r in repo.city_risk_summary()}
    pme_by_city: dict[str, list] = {}
    for p in repo.pme_profiles.values():
        pme_by_city.setdefault(p.city, []).append(p)

    all_cities = set(city_fraud.keys()) | set(pme_by_city.keys())
    points: list[GeoRiskPMEPoint] = []

    for city_name in all_cities:
        fraud_data = city_fraud.get(city_name, {})
        pme_list   = pme_by_city.get(city_name, [])

        if not fraud_data and not pme_list:
            continue

        # Coordonnées
        lat = fraud_data.get("latitude") or (
            _mean(p.snapshots_90d[0].balance for p in pme_list if p.snapshots_90d) if pme_list else 0
        )
        lon = fraud_data.get("longitude") or 0

        # Si on n'a les coordonnées que depuis les PMEs, on prend le premier
        if not fraud_data and pme_list:
            from app.seed.fake_data import QUEBEC_CITIES
            city_ref = next((c for c in QUEBEC_CITIES if c["city"] == city_name), None)
            if city_ref:
                lat = city_ref["lat"]
                lon = city_ref["lon"]

        pme_critical = sum(1 for p in pme_list if p.health_level == PMEHealthLevel.CRITICAL)
        pme_at_risk  = sum(1 for p in pme_list if p.health_level == PMEHealthLevel.AT_RISK)
        avg_health   = _mean(p.health_score for p in pme_list) if pme_list else 100.0

        fraud_idx  = fraud_data.get("risk_index", 0.0)
        # Score PME danger (inverse du score santé)
        pme_danger = (100 - avg_health) if pme_list else 0.0
        # Score combiné pondéré : 60% fraude + 40% PME
        combined   = fraud_idx * 0.60 + pme_danger * 0.40

        points.append(GeoRiskPMEPoint(
            city=city_name,
            province=fraud_data.get("province", "QC"),
            latitude=lat,
            longitude=lon,
            fraud_risk_index=round(fraud_idx, 2),
            fraud_alerts_count=fraud_data.get("alerts_count", 0),
            fraud_amount_at_risk=fraud_data.get("amount_at_risk", 0.0),
            pme_count=len(pme_list),
            pme_critical_count=pme_critical,
            pme_at_risk_count=pme_at_risk,
            pme_avg_health_score=round(avg_health, 1),
            combined_risk_index=round(combined, 2),
        ))

    points.sort(key=lambda p: p.combined_risk_index, reverse=True)
    return points


# ─── Endpoint AI Analysis ───────────────────────────────────────────────────

@router.post("/alerts/{alert_uid}/ai-analysis", response_model=AIAnalysisOut)
async def ai_analyze_alert(
    alert_uid:     str,
    analyst_email: str = Query("analyste@banque-demo.ca"),
) -> AIAnalysisOut:
    """
    Appelle Claude IA avec le contexte complet de l'alerte (vraies données).

    Si un profil PME existe pour ce client, le score unifié Vigil IA est
    automatiquement calculé et inclus dans le prompt Claude.

    Nécessite ANTHROPIC_API_KEY dans le fichier .env.
    """
    from app.services.ai_analysis import AIAnalysisService

    alert = repo.alerts.get(alert_uid)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")

    tx     = repo.transactions.get(alert.transaction_uid)
    client = repo.clients.get(alert.client_uid)
    if tx is None or client is None:
        raise HTTPException(status_code=404, detail="Transaction ou client introuvable.")

    # Score unifié si PME
    unified = None
    pme_profile = repo.get_pme_profile(alert.client_uid)
    if pme_profile:
        cached = repo.get_unified_score(alert_uid)
        if cached:
            unified = cached
        else:
            from app.services.fraud_scoring import ScoreResult
            fraud_result = ScoreResult(
                risk_score=alert.risk_score,
                risk_level=alert.risk_level,
                alert_type=alert.alert_type,
                explanation=alert.explanation,
                recommended_action=alert.recommended_action,
                signals=alert.signals,
            )
            cashflow_res = CashFlowScoringService.score(pme_profile)
            city_risks   = {r["city"]: r["risk_index"] for r in repo.city_risk_summary()}
            unified = RiskMembraneService.fuse(
                client_uid=alert.client_uid,
                city=tx.city,
                fraud_result=fraud_result,
                cashflow_result=cashflow_res,
                city_risk_index=city_risks.get(tx.city, 30.0),
            )
            repo.cache_unified_score(alert_uid, unified)

    try:
        result = await AIAnalysisService.analyze_alert(
            alert=alert,
            amount=tx.amount,
            transaction_type=tx.transaction_type,
            city=tx.city,
            client_age_group=client.age_group,
            client_risk_profile=client.risk_profile,
            client_avg_tx=client.average_transaction_amount,
            unified=unified,
        )
    except EnvironmentError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Erreur API Claude : {e}")

    # Audit trail
    create_audit_log(
        user_email=analyst_email,
        action="AI_ANALYSIS_REQUESTED",
        entity_type="FraudAlert",
        entity_uid=alert_uid,
        previous_value=None,
        new_value=f"Analyse IA générée — score unifié: {unified.unified_score if unified else 'N/A'}",
        note="Analyse Claude Vigil IA",
    )

    return AIAnalysisOut(**result)
