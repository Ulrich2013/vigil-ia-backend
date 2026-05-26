"""
vigil-ia / app/routers/alerts.py
──────────────────────────────────────────────────────────────────────────────
Router alertes — identique à Sentinelle + un seul ajout :
  repo.update_alert(alert) après le PATCH statut
  → La modification est maintenant persistée en SQLite.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query

from app.models.entities import AlertStatus, RiskLevel
from app.schemas.api import AlertOut, AlertStatusUpdate, PaginatedResponse
from app.services.audit_service import create_audit_log
from app.services.repository import repo

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _alert_to_out(alert) -> AlertOut:
    return AlertOut(
        alert_uid=alert.alert_uid,
        transaction_uid=alert.transaction_uid,
        client_uid=alert.client_uid,
        risk_score=alert.risk_score,
        risk_level=alert.risk_level.value,
        alert_type=alert.alert_type,
        explanation=alert.explanation,
        recommended_action=alert.recommended_action,
        signals=alert.signals,
        status=alert.status.value,
        assigned_to=alert.assigned_to,
        created_at=alert.created_at,
        updated_at=alert.updated_at,
    )


@router.get("", response_model=PaginatedResponse)
def list_alerts(
    limit:      int             = Query(100, ge=1, le=500),
    offset:     int             = Query(0, ge=0),
    risk_level: RiskLevel | None = None,
    status:     AlertStatus | None = None,
    city:       str | None      = None,
    alert_type: str | None      = None,
) -> PaginatedResponse:
    total, rows = repo.list_alerts(
        limit=limit, offset=offset,
        risk_level=risk_level, status=status,
        city=city, alert_type=alert_type,
    )
    return PaginatedResponse(
        total=total, limit=limit, offset=offset,
        items=[_alert_to_out(a).model_dump() for a in rows],
    )


@router.get("/{alert_uid}", response_model=AlertOut)
def get_alert(alert_uid: str) -> AlertOut:
    alert = repo.alerts.get(alert_uid)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    return _alert_to_out(alert)


@router.patch("/{alert_uid}/status", response_model=AlertOut)
def update_alert_status(alert_uid: str, payload: AlertStatusUpdate) -> AlertOut:
    alert = repo.alerts.get(alert_uid)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")

    previous_status = alert.status.value
    alert.status      = AlertStatus(payload.status)
    alert.assigned_to = payload.analyst_email
    alert.updated_at  = datetime.utcnow()

    # ── NOUVEAU : persistance SQLite ──────────────────────────────────────
    repo.update_alert(alert)

    create_audit_log(
        user_email=payload.analyst_email,
        action="UPDATE_ALERT_STATUS",
        entity_type="FraudAlert",
        entity_uid=alert.alert_uid,
        previous_value=previous_status,
        new_value=alert.status.value,
        note=payload.note,
    )
    return _alert_to_out(alert)
