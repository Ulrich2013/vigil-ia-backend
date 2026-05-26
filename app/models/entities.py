"""
vigil-ia / app/models/entities.py
──────────────────────────────────────────────────────────────────────────────
Modèles de données Vigil IA — Phase 1.

Conserve TOUS les modèles originaux de Sentinelle Bancaire (Client, Transaction,
FraudAlert, AuditLog, Branch) et y ajoute les nouveaux modèles de la fusion :

  PMEProfile          → profil financier d'une entreprise cliente
  CashFlowSnapshot    → instantané de trésorerie à un moment donné
  CashFlowSignal      → signal individuel du moteur CashFlow
  CashFlowResult      → résultat complet du scoring CashFlow
  UnifiedRiskScore    → fusion fraude + cashflow + géo (la Membrane)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


# ─── Enums partagés ────────────────────────────────────────────────────────

class RiskLevel(str, Enum):
    LOW      = "LOW"
    MEDIUM   = "MEDIUM"
    HIGH     = "HIGH"
    CRITICAL = "CRITICAL"


class AlertStatus(str, Enum):
    NEW            = "NEW"
    IN_REVIEW      = "IN_REVIEW"
    ESCALATED      = "ESCALATED"
    CLOSED         = "CLOSED"
    FALSE_POSITIVE = "FALSE_POSITIVE"


class CashFlowTrend(str, Enum):
    """Direction de la trésorerie sur les 30 derniers jours."""
    IMPROVING  = "IMPROVING"   # solde moyen en hausse
    STABLE     = "STABLE"      # variation < 5 %
    DECLINING  = "DECLINING"   # solde moyen en baisse
    CRITICAL   = "CRITICAL"    # trajectoire vers déficit < 30j


class PMEHealthLevel(str, Enum):
    """Niveau de santé financière de la PME — miroir de RiskLevel pour cohérence visuelle."""
    HEALTHY   = "HEALTHY"    # score 75-100
    WATCH     = "WATCH"      # score 50-74
    AT_RISK   = "AT_RISK"    # score 25-49
    CRITICAL  = "CRITICAL"   # score 0-24


# ─── Modèles originaux Sentinelle (inchangés) ──────────────────────────────

@dataclass(slots=True)
class Client:
    client_uid:                  str
    age_group:                   str
    city:                        str
    province:                    str
    postal_code:                 str
    risk_profile:                str
    average_transaction_amount:  float
    usual_devices:               list[str]
    usual_cities:                list[str]
    created_at:                  datetime = field(default_factory=datetime.utcnow)


@dataclass(slots=True)
class Transaction:
    transaction_uid:       str
    client_uid:            str
    amount:                float
    transaction_type:      str
    channel:               str
    beneficiary_name:      str
    is_new_beneficiary:    bool
    device_id:             str
    is_new_device:         bool
    city:                  str
    province:              str
    postal_code:           str
    latitude:              float
    longitude:             float
    transaction_datetime:  datetime
    metadata:              dict[str, Any] = field(default_factory=dict)
    created_at:            datetime       = field(default_factory=datetime.utcnow)


@dataclass(slots=True)
class FraudAlert:
    alert_uid:          str
    transaction_uid:    str
    client_uid:         str
    risk_score:         int
    risk_level:         RiskLevel
    alert_type:         str
    explanation:        str
    recommended_action: str
    signals:            list[dict[str, Any]]
    status:             AlertStatus       = AlertStatus.NEW
    assigned_to:        str | None        = None
    created_at:         datetime          = field(default_factory=datetime.utcnow)
    updated_at:         datetime          = field(default_factory=datetime.utcnow)


@dataclass(slots=True)
class AuditLog:
    log_uid:        str
    user_email:     str
    action:         str
    entity_type:    str
    entity_uid:     str
    previous_value: str | None
    new_value:      str | None
    note:           str | None = None
    created_at:     datetime   = field(default_factory=datetime.utcnow)


@dataclass(slots=True)
class Branch:
    branch_uid:   str
    branch_name:  str
    bank_name:    str
    city:         str
    province:     str
    postal_code:  str
    latitude:     float
    longitude:    float


# ─── Nouveaux modèles Vigil IA — Phase 1 ───────────────────────────────────

@dataclass(slots=True)
class CashFlowSnapshot:
    """
    Représente le solde moyen de trésorerie d'une PME à une date donnée.
    Généré par fake_data.py pour le MVP ; sera alimenté par de vraies données
    comptables (ERP, open banking) en Phase 2.
    """
    date:           datetime   # date de l'instantané (J-N)
    balance:        float      # solde de trésorerie en $
    inflow:         float      # encaissements du mois
    outflow:        float      # décaissements du mois
    net:            float      # inflow - outflow


@dataclass(slots=True)
class PMEProfile:
    """
    Profil financier complet d'une PME cliente de la banque.
    Lié à un Client existant via client_uid.
    Contient l'historique de trésorerie sur 90 jours et les métriques clés.
    """
    pme_uid:                    str
    client_uid:                 str           # FK → Client.client_uid
    company_name:               str
    sector:                     str           # ex: "Construction", "Restauration"
    city:                       str
    province:                   str
    postal_code:                str
    annual_revenue_estimate:    float         # chiffre d'affaires estimé ($)
    employee_count:             int
    account_open_since:         datetime      # ancienneté du compte bancaire
    current_balance:            float         # solde actuel ($)
    average_monthly_balance:    float         # moyenne 90 jours ($)
    credit_limit:               float         # limite de crédit accordée ($)
    credit_utilization_pct:     float         # utilisation de la ligne (0-100)
    days_until_projected_zero:  int | None    # J-X avant solde nul — None si stable
    cashflow_trend:             CashFlowTrend
    health_score:               int           # 0-100 calculé par CashFlowScoringService
    health_level:               PMEHealthLevel
    snapshots_90d:              list[CashFlowSnapshot] = field(default_factory=list)
    created_at:                 datetime               = field(default_factory=datetime.utcnow)
    updated_at:                 datetime               = field(default_factory=datetime.utcnow)


@dataclass(slots=True)
class CashFlowSignal:
    """Un signal individuel détecté par CashFlowScoringService."""
    code:        str    # identifiant machine ex: "declining_balance_90d"
    label:       str    # label français ex: "Solde en déclin sur 90 jours"
    penalty:     int    # points de pénalité (négatifs → abaissent le score santé)
    detail:      str    # explication détaillée pour l'analyste


@dataclass(slots=True)
class CashFlowResult:
    """Résultat complet du CashFlowScoringService pour une PME."""
    pme_uid:            str
    health_score:       int              # 0-100 (100 = excellente santé)
    health_level:       PMEHealthLevel
    cashflow_trend:     CashFlowTrend
    days_to_zero:       int | None       # None si trajectoire stable
    signals:            list[CashFlowSignal]
    explanation:        str
    recommended_action: str
    scored_at:          datetime = field(default_factory=datetime.utcnow)


@dataclass(slots=True)
class UnifiedRiskScore:
    """
    La Membrane de Risque Unifiée — cœur de Vigil IA.

    Fusionne en un seul objet :
      • le score de fraude (FraudScoringService — Sentinelle)
      • le score de santé PME (CashFlowScoringService — FinIQ)
      • le contexte géographique (GeoRisk — Sentinelle)

    Produit une interprétation contextuelle impossible à obtenir séparément :
    "Ce client PME en détresse financière J-31 fait un virement atypique →
     probabilité fraude sociale 34% | probabilité insolvabilité 61% →
     action : appel de protection, PAS gel du compte."
    """
    client_uid:              str

    # ── Composante fraude (depuis FraudScoringService) ──────────────────
    fraud_score:             int            # 0-100
    fraud_level:             RiskLevel
    fraud_alert_type:        str
    fraud_signals:           list[dict[str, Any]]

    # ── Composante santé PME (depuis CashFlowScoringService) ────────────
    has_pme_profile:         bool           # False si client particulier
    pme_health_score:        int | None     # 0-100 ou None si particulier
    pme_health_level:        PMEHealthLevel | None
    pme_cashflow_trend:      CashFlowTrend | None
    pme_days_to_zero:        int | None
    pme_cashflow_signals:    list[CashFlowSignal]

    # ── Composante géographique (depuis repository.city_risk_summary) ───
    city_risk_index:         float          # 0-100
    city:                    str

    # ── Score unifié fusionné ───────────────────────────────────────────
    unified_score:           int            # 0-100 — pondération des 3 composantes
    unified_level:           RiskLevel

    # ── Interprétation contextuelle ─────────────────────────────────────
    primary_hypothesis:      str   # ex: "FRAUDE_SOCIALE_PROBABLE"
    secondary_hypothesis:    str   # ex: "DETRESSE_FINANCIERE_PME"
    context_explanation:     str   # explication en français pour l'analyste
    recommended_action:      str   # action recommandée contextuelle

    # ── Probabilités estimées (0.0-1.0) ─────────────────────────────────
    probability_fraud:       float   # P(fraude)
    probability_distress:    float   # P(détresse financière)
    probability_normal:      float   # P(transaction normale)

    scored_at:               datetime = field(default_factory=datetime.utcnow)
