"""
vigil-ia / app/models/db_models.py
──────────────────────────────────────────────────────────────────────────────
Modèles ORM SQLAlchemy — tables SQLite de Vigil IA.

Séparation claire :
  • Les entités Python (entities.py) sont utilisées par les services et routers.
  • Les modèles DB (ce fichier) sont utilisés uniquement par le repository.
  • Chaque modèle DB a deux méthodes de conversion :
      from_entity(entity) → crée un modèle DB depuis une entité Python
      to_entity()         → crée une entité Python depuis un modèle DB

Cette séparation garantit que les routers et services ne dépendent jamais
directement de SQLAlchemy — ils restent testables et portables.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean, DateTime, Float, Index, Integer,
    String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.entities import (
    AlertStatus,
    AuditLog,
    Branch,
    CashFlowSnapshot,
    CashFlowTrend,
    Client,
    FraudAlert,
    PMEHealthLevel,
    PMEProfile,
    RiskLevel,
    Transaction,
)


# ── Helpers JSON ────────────────────────────────────────────────────────────

def _j(obj: Any) -> str:
    """Sérialise en JSON compact."""
    return json.dumps(obj, default=str, ensure_ascii=False)

def _jl(text: str | None) -> list:
    """Désérialise JSON → list, retourne [] si None/vide."""
    if not text:
        return []
    return json.loads(text)

def _jd(text: str | None) -> dict:
    """Désérialise JSON → dict, retourne {} si None/vide."""
    if not text:
        return {}
    return json.loads(text)


# ══════════════════════════════════════════════════════════════════════════════
# TABLE : clients
# ══════════════════════════════════════════════════════════════════════════════

class DBClient(Base):
    __tablename__ = "clients"

    id:                          Mapped[int]   = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_uid:                  Mapped[str]   = mapped_column(String(100), unique=True, index=True, nullable=False)
    age_group:                   Mapped[str]   = mapped_column(String(50))
    city:                        Mapped[str]   = mapped_column(String(100), index=True)
    province:                    Mapped[str]   = mapped_column(String(50))
    postal_code:                 Mapped[str]   = mapped_column(String(20))
    risk_profile:                Mapped[str]   = mapped_column(String(50))
    average_transaction_amount:  Mapped[float] = mapped_column(Float)
    usual_devices_json:          Mapped[str]   = mapped_column(Text, default="[]")
    usual_cities_json:           Mapped[str]   = mapped_column(Text, default="[]")
    created_at:                  Mapped[datetime] = mapped_column(DateTime, default=func.now())

    @classmethod
    def from_entity(cls, c: Client) -> "DBClient":
        return cls(
            client_uid=c.client_uid,
            age_group=c.age_group,
            city=c.city,
            province=c.province,
            postal_code=c.postal_code,
            risk_profile=c.risk_profile,
            average_transaction_amount=c.average_transaction_amount,
            usual_devices_json=_j(c.usual_devices),
            usual_cities_json=_j(c.usual_cities),
            created_at=c.created_at,
        )

    def to_entity(self) -> Client:
        return Client(
            client_uid=self.client_uid,
            age_group=self.age_group,
            city=self.city,
            province=self.province,
            postal_code=self.postal_code,
            risk_profile=self.risk_profile,
            average_transaction_amount=self.average_transaction_amount,
            usual_devices=_jl(self.usual_devices_json),
            usual_cities=_jl(self.usual_cities_json),
            created_at=self.created_at,
        )


# ══════════════════════════════════════════════════════════════════════════════
# TABLE : transactions
# ══════════════════════════════════════════════════════════════════════════════

class DBTransaction(Base):
    __tablename__ = "transactions"

    id:                   Mapped[int]      = mapped_column(Integer, primary_key=True, autoincrement=True)
    transaction_uid:      Mapped[str]      = mapped_column(String(100), unique=True, index=True, nullable=False)
    client_uid:           Mapped[str]      = mapped_column(String(100), index=True)
    amount:               Mapped[float]    = mapped_column(Float)
    transaction_type:     Mapped[str]      = mapped_column(String(100), index=True)
    channel:              Mapped[str]      = mapped_column(String(100))
    beneficiary_name:     Mapped[str]      = mapped_column(String(255))
    is_new_beneficiary:   Mapped[bool]     = mapped_column(Boolean, default=False)
    device_id:            Mapped[str]      = mapped_column(String(255))
    is_new_device:        Mapped[bool]     = mapped_column(Boolean, default=False)
    city:                 Mapped[str]      = mapped_column(String(100), index=True)
    province:             Mapped[str]      = mapped_column(String(50))
    postal_code:          Mapped[str]      = mapped_column(String(20))
    latitude:             Mapped[float]    = mapped_column(Float)
    longitude:            Mapped[float]    = mapped_column(Float)
    transaction_datetime: Mapped[datetime] = mapped_column(DateTime, index=True)
    metadata_json:        Mapped[str]      = mapped_column(Text, default="{}")
    created_at:           Mapped[datetime] = mapped_column(DateTime, default=func.now())

    __table_args__ = (
        Index("ix_tx_city_type", "city", "transaction_type"),
        Index("ix_tx_client_date", "client_uid", "transaction_datetime"),
    )

    @classmethod
    def from_entity(cls, t: Transaction) -> "DBTransaction":
        return cls(
            transaction_uid=t.transaction_uid,
            client_uid=t.client_uid,
            amount=t.amount,
            transaction_type=t.transaction_type,
            channel=t.channel,
            beneficiary_name=t.beneficiary_name,
            is_new_beneficiary=t.is_new_beneficiary,
            device_id=t.device_id,
            is_new_device=t.is_new_device,
            city=t.city,
            province=t.province,
            postal_code=t.postal_code,
            latitude=t.latitude,
            longitude=t.longitude,
            transaction_datetime=t.transaction_datetime,
            metadata_json=_j(t.metadata),
            created_at=t.created_at,
        )

    def to_entity(self) -> Transaction:
        return Transaction(
            transaction_uid=self.transaction_uid,
            client_uid=self.client_uid,
            amount=self.amount,
            transaction_type=self.transaction_type,
            channel=self.channel,
            beneficiary_name=self.beneficiary_name,
            is_new_beneficiary=self.is_new_beneficiary,
            device_id=self.device_id,
            is_new_device=self.is_new_device,
            city=self.city,
            province=self.province,
            postal_code=self.postal_code,
            latitude=self.latitude,
            longitude=self.longitude,
            transaction_datetime=self.transaction_datetime,
            metadata=_jd(self.metadata_json),
            created_at=self.created_at,
        )


# ══════════════════════════════════════════════════════════════════════════════
# TABLE : fraud_alerts
# ══════════════════════════════════════════════════════════════════════════════

class DBAlert(Base):
    __tablename__ = "fraud_alerts"

    id:                  Mapped[int]      = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_uid:           Mapped[str]      = mapped_column(String(100), unique=True, index=True, nullable=False)
    transaction_uid:     Mapped[str]      = mapped_column(String(100), index=True)
    client_uid:          Mapped[str]      = mapped_column(String(100), index=True)
    risk_score:          Mapped[int]      = mapped_column(Integer, index=True)
    risk_level:          Mapped[str]      = mapped_column(String(20), index=True)
    alert_type:          Mapped[str]      = mapped_column(String(100), index=True)
    explanation:         Mapped[str]      = mapped_column(Text)
    recommended_action:  Mapped[str]      = mapped_column(Text)
    signals_json:        Mapped[str]      = mapped_column(Text, default="[]")
    status:              Mapped[str]      = mapped_column(String(30), index=True, default="NEW")
    assigned_to:         Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at:          Mapped[datetime] = mapped_column(DateTime, default=func.now(), index=True)
    updated_at:          Mapped[datetime] = mapped_column(DateTime, default=func.now())

    __table_args__ = (
        Index("ix_alert_risk_status", "risk_level", "status"),
        Index("ix_alert_score_created", "risk_score", "created_at"),
    )

    @classmethod
    def from_entity(cls, a: FraudAlert) -> "DBAlert":
        return cls(
            alert_uid=a.alert_uid,
            transaction_uid=a.transaction_uid,
            client_uid=a.client_uid,
            risk_score=a.risk_score,
            risk_level=a.risk_level.value,
            alert_type=a.alert_type,
            explanation=a.explanation,
            recommended_action=a.recommended_action,
            signals_json=_j(a.signals),
            status=a.status.value,
            assigned_to=a.assigned_to,
            created_at=a.created_at,
            updated_at=a.updated_at,
        )

    def to_entity(self) -> FraudAlert:
        return FraudAlert(
            alert_uid=self.alert_uid,
            transaction_uid=self.transaction_uid,
            client_uid=self.client_uid,
            risk_score=self.risk_score,
            risk_level=RiskLevel(self.risk_level),
            alert_type=self.alert_type,
            explanation=self.explanation,
            recommended_action=self.recommended_action,
            signals=_jl(self.signals_json),
            status=AlertStatus(self.status),
            assigned_to=self.assigned_to,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )


# ══════════════════════════════════════════════════════════════════════════════
# TABLE : audit_logs
# ══════════════════════════════════════════════════════════════════════════════

class DBAuditLog(Base):
    __tablename__ = "audit_logs"

    id:             Mapped[int]       = mapped_column(Integer, primary_key=True, autoincrement=True)
    log_uid:        Mapped[str]       = mapped_column(String(100), unique=True, index=True)
    user_email:     Mapped[str]       = mapped_column(String(255), index=True)
    action:         Mapped[str]       = mapped_column(String(255))
    entity_type:    Mapped[str]       = mapped_column(String(100))
    entity_uid:     Mapped[str]       = mapped_column(String(100), index=True)
    previous_value: Mapped[str | None]  = mapped_column(Text, nullable=True)
    new_value:      Mapped[str | None]  = mapped_column(Text, nullable=True)
    note:           Mapped[str | None]  = mapped_column(Text, nullable=True)
    created_at:     Mapped[datetime]  = mapped_column(DateTime, default=func.now(), index=True)

    @classmethod
    def from_entity(cls, log: AuditLog) -> "DBAuditLog":
        return cls(
            log_uid=log.log_uid,
            user_email=log.user_email,
            action=log.action,
            entity_type=log.entity_type,
            entity_uid=log.entity_uid,
            previous_value=log.previous_value,
            new_value=log.new_value,
            note=log.note,
            created_at=log.created_at,
        )

    def to_entity(self) -> AuditLog:
        return AuditLog(
            log_uid=self.log_uid,
            user_email=self.user_email,
            action=self.action,
            entity_type=self.entity_type,
            entity_uid=self.entity_uid,
            previous_value=self.previous_value,
            new_value=self.new_value,
            note=self.note,
            created_at=self.created_at,
        )


# ══════════════════════════════════════════════════════════════════════════════
# TABLE : branches
# ══════════════════════════════════════════════════════════════════════════════

class DBBranch(Base):
    __tablename__ = "branches"

    id:          Mapped[int]   = mapped_column(Integer, primary_key=True, autoincrement=True)
    branch_uid:  Mapped[str]   = mapped_column(String(100), unique=True, index=True)
    branch_name: Mapped[str]   = mapped_column(String(255))
    bank_name:   Mapped[str]   = mapped_column(String(255), index=True)
    city:        Mapped[str]   = mapped_column(String(100))
    province:    Mapped[str]   = mapped_column(String(50))
    postal_code: Mapped[str]   = mapped_column(String(20))
    latitude:    Mapped[float] = mapped_column(Float)
    longitude:   Mapped[float] = mapped_column(Float)

    @classmethod
    def from_entity(cls, b: Branch) -> "DBBranch":
        return cls(
            branch_uid=b.branch_uid,
            branch_name=b.branch_name,
            bank_name=b.bank_name,
            city=b.city,
            province=b.province,
            postal_code=b.postal_code,
            latitude=b.latitude,
            longitude=b.longitude,
        )

    def to_entity(self) -> Branch:
        return Branch(
            branch_uid=self.branch_uid,
            branch_name=self.branch_name,
            bank_name=self.bank_name,
            city=self.city,
            province=self.province,
            postal_code=self.postal_code,
            latitude=self.latitude,
            longitude=self.longitude,
        )


# ══════════════════════════════════════════════════════════════════════════════
# TABLE : pme_profiles
# ══════════════════════════════════════════════════════════════════════════════

class DBPMEProfile(Base):
    __tablename__ = "pme_profiles"

    id:                         Mapped[int]       = mapped_column(Integer, primary_key=True, autoincrement=True)
    pme_uid:                    Mapped[str]       = mapped_column(String(100), unique=True, index=True)
    client_uid:                 Mapped[str]       = mapped_column(String(100), unique=True, index=True)
    company_name:               Mapped[str]       = mapped_column(String(255))
    sector:                     Mapped[str]       = mapped_column(String(100), index=True)
    city:                       Mapped[str]       = mapped_column(String(100), index=True)
    province:                   Mapped[str]       = mapped_column(String(50))
    postal_code:                Mapped[str]       = mapped_column(String(20))
    annual_revenue_estimate:    Mapped[float]     = mapped_column(Float)
    employee_count:             Mapped[int]       = mapped_column(Integer)
    account_open_since:         Mapped[datetime]  = mapped_column(DateTime)
    current_balance:            Mapped[float]     = mapped_column(Float)
    average_monthly_balance:    Mapped[float]     = mapped_column(Float)
    credit_limit:               Mapped[float]     = mapped_column(Float)
    credit_utilization_pct:     Mapped[float]     = mapped_column(Float)
    days_until_projected_zero:  Mapped[int | None] = mapped_column(Integer, nullable=True)
    cashflow_trend:             Mapped[str]       = mapped_column(String(20), index=True)
    health_score:               Mapped[int]       = mapped_column(Integer, index=True)
    health_level:               Mapped[str]       = mapped_column(String(20), index=True)
    snapshots_json:             Mapped[str]       = mapped_column(Text, default="[]")
    created_at:                 Mapped[datetime]  = mapped_column(DateTime, default=func.now())
    updated_at:                 Mapped[datetime]  = mapped_column(DateTime, default=func.now())

    @classmethod
    def from_entity(cls, p: PMEProfile) -> "DBPMEProfile":
        # Sérialise les CashFlowSnapshot en liste de dicts
        snaps = [
            {
                "date":    s.date.isoformat(),
                "balance": s.balance,
                "inflow":  s.inflow,
                "outflow": s.outflow,
                "net":     s.net,
            }
            for s in p.snapshots_90d
        ]
        return cls(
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
            snapshots_json=_j(snaps),
            created_at=p.created_at,
            updated_at=p.updated_at,
        )

    def to_entity(self) -> PMEProfile:
        snaps = [
            CashFlowSnapshot(
                date=datetime.fromisoformat(s["date"]),
                balance=s["balance"],
                inflow=s["inflow"],
                outflow=s["outflow"],
                net=s["net"],
            )
            for s in _jl(self.snapshots_json)
        ]
        return PMEProfile(
            pme_uid=self.pme_uid,
            client_uid=self.client_uid,
            company_name=self.company_name,
            sector=self.sector,
            city=self.city,
            province=self.province,
            postal_code=self.postal_code,
            annual_revenue_estimate=self.annual_revenue_estimate,
            employee_count=self.employee_count,
            account_open_since=self.account_open_since,
            current_balance=self.current_balance,
            average_monthly_balance=self.average_monthly_balance,
            credit_limit=self.credit_limit,
            credit_utilization_pct=self.credit_utilization_pct,
            days_until_projected_zero=self.days_until_projected_zero,
            cashflow_trend=CashFlowTrend(self.cashflow_trend),
            health_score=self.health_score,
            health_level=PMEHealthLevel(self.health_level),
            snapshots_90d=snaps,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )


# ══════════════════════════════════════════════════════════════════════════════
# TABLE : unified_risk_cache  (cache des scores Membrane)
# ══════════════════════════════════════════════════════════════════════════════

class DBUnifiedRiskCache(Base):
    __tablename__ = "unified_risk_cache"

    id:        Mapped[int]      = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_uid: Mapped[str]      = mapped_column(String(100), unique=True, index=True)
    data_json: Mapped[str]      = mapped_column(Text)            # UnifiedRiskScore sérialisé
    scored_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())
