"""
vigil-ia / app/schemas/api.py
──────────────────────────────────────────────────────────────────────────────
Schémas Pydantic pour l'API Vigil IA.
Conserve TOUS les schémas originaux de Sentinelle + nouveaux schémas Phase 1.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


# ─── Schémas originaux Sentinelle (inchangés) ─────────────────────────────

class ClientOut(BaseModel):
    client_uid:                 str
    age_group:                  str
    city:                       str
    province:                   str
    postal_code:                str
    risk_profile:               str
    average_transaction_amount: float
    usual_devices:              list[str]
    usual_cities:               list[str]
    created_at:                 datetime


class TransactionOut(BaseModel):
    transaction_uid:      str
    client_uid:           str
    amount:               float
    transaction_type:     str
    channel:              str
    beneficiary_name:     str
    is_new_beneficiary:   bool
    device_id:            str
    is_new_device:        bool
    city:                 str
    province:             str
    postal_code:          str
    latitude:             float
    longitude:            float
    transaction_datetime: datetime
    metadata:             dict[str, Any]
    created_at:           datetime


class SignalOut(BaseModel):
    code:   str
    label:  str
    points: int
    detail: str


class AlertOut(BaseModel):
    alert_uid:          str
    transaction_uid:    str
    client_uid:         str
    risk_score:         int
    risk_level:         str
    alert_type:         str
    explanation:        str
    recommended_action: str
    signals:            list[SignalOut]
    status:             str
    assigned_to:        str | None
    created_at:         datetime
    updated_at:         datetime


class AlertStatusUpdate(BaseModel):
    status:         Literal["NEW", "IN_REVIEW", "ESCALATED", "CLOSED", "FALSE_POSITIVE"]
    analyst_email:  str   = Field(..., examples=["analyste.fraude@banque-demo.ca"])
    note:           str | None = Field(None, examples=["Validation effectuée avec le client."])


class AuditLogOut(BaseModel):
    log_uid:        str
    user_email:     str
    action:         str
    entity_type:    str
    entity_uid:     str
    previous_value: str | None
    new_value:      str | None
    note:           str | None
    created_at:     datetime


class DashboardSummary(BaseModel):
    transactions_analyzed: int
    alerts_total:          int
    alerts_critical:       int
    alerts_high:           int
    alerts_medium:         int
    amount_at_risk:        float
    average_risk_score:    float
    top_cities:            list[dict[str, Any]]
    top_alert_types:       list[dict[str, Any]]
    generated_at:          datetime


class GeoRiskPoint(BaseModel):
    alert_uid:           str
    transaction_uid:     str
    risk_score:          int
    risk_level:          str
    alert_type:          str
    city:                str
    postal_code:         str
    latitude:            float
    longitude:           float
    amount:              float
    transaction_datetime: datetime


class CityRiskSummary(BaseModel):
    city:                    str
    province:                str
    latitude:                float
    longitude:               float
    transactions_count:      int
    alerts_count:            int
    critical_alerts_count:   int
    amount_at_risk:          float
    average_risk_score:      float
    risk_index:              float


class PaginatedResponse(BaseModel):
    total:  int
    limit:  int
    offset: int
    items:  list[Any]


class SeedResponse(BaseModel):
    clients:      int
    transactions: int
    alerts:       int
    pme_profiles: int = 0
    message:      str


# ─── Nouveaux schémas Vigil IA — Phase 1 ──────────────────────────────────

class CashFlowSnapshotOut(BaseModel):
    date:    datetime
    balance: float
    inflow:  float
    outflow: float
    net:     float


class CashFlowSignalOut(BaseModel):
    code:    str
    label:   str
    penalty: int
    detail:  str


class PMEProfileOut(BaseModel):
    pme_uid:                    str
    client_uid:                 str
    company_name:               str
    sector:                     str
    city:                       str
    province:                   str
    postal_code:                str
    annual_revenue_estimate:    float
    employee_count:             int
    account_open_since:         datetime
    current_balance:            float
    average_monthly_balance:    float
    credit_limit:               float
    credit_utilization_pct:     float
    days_until_projected_zero:  int | None
    cashflow_trend:             str
    health_score:               int
    health_level:               str
    snapshots_90d:              list[CashFlowSnapshotOut]
    created_at:                 datetime
    updated_at:                 datetime


class PMEDashboardSummary(BaseModel):
    total_pme:                  int
    critical_count:             int
    at_risk_count:              int
    watch_count:                int
    healthy_count:              int
    total_amount_at_risk:       float
    average_health_score:       float
    top_sectors_at_risk:        list[dict[str, Any]]
    pme_with_deficit_imminent:  int


class CashFlowResultOut(BaseModel):
    pme_uid:            str
    health_score:       int
    health_level:       str
    cashflow_trend:     str
    days_to_zero:       int | None
    signals:            list[CashFlowSignalOut]
    explanation:        str
    recommended_action: str
    scored_at:          datetime


class UnifiedRiskScoreOut(BaseModel):
    client_uid:           str
    # Fraude
    fraud_score:          int
    fraud_level:          str
    fraud_alert_type:     str
    fraud_signals:        list[SignalOut]
    # PME
    has_pme_profile:      bool
    pme_health_score:     int | None
    pme_health_level:     str | None
    pme_cashflow_trend:   str | None
    pme_days_to_zero:     int | None
    pme_cashflow_signals: list[CashFlowSignalOut]
    # Géo
    city_risk_index:      float
    city:                 str
    # Unifié
    unified_score:        int
    unified_level:        str
    primary_hypothesis:   str
    secondary_hypothesis: str
    context_explanation:  str
    recommended_action:   str
    # Probabilités
    probability_fraud:    float
    probability_distress: float
    probability_normal:   float
    scored_at:            datetime


class AIAnalysisOut(BaseModel):
    alert_uid:        str
    analysis:         str
    model:            str
    has_pme_context:  bool
    unified_score:    int | None
    analyzed_at:      str


class GeoRiskPMEPoint(BaseModel):
    """Point sur la carte GeoRisk avec superposition PME — pour la carte enrichie."""
    city:                 str
    province:             str
    latitude:             float
    longitude:            float
    # Fraude (Sentinelle)
    fraud_risk_index:     float
    fraud_alerts_count:   int
    fraud_amount_at_risk: float
    # PME (FinIQ CashFlow)
    pme_count:            int
    pme_critical_count:   int
    pme_at_risk_count:    int
    pme_avg_health_score: float
    # Score combiné pour la couleur de la carte
    combined_risk_index:  float
