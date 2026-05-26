"""
vigil-ia / app/services/repository.py
──────────────────────────────────────────────────────────────────────────────
SQLiteRepository — remplace InMemoryRepository avec persistance réelle.

Interface IDENTIQUE à l'ancien InMemoryRepository :
  • repo.clients.get(uid)
  • repo.transactions[uid]
  • repo.alerts.get(uid)
  • repo.list_alerts(...)
  • repo.list_transactions(...)
  • repo.dashboard_summary()
  • repo.city_risk_summary()
  • repo.add_audit_log(log)
  • repo.set_data(...)
  • repo.pme_profiles  (dict-like via DictProxy)
  • repo.get_pme_profile(client_uid)
  • repo.pme_dashboard_summary()
  • repo.cache_unified_score(alert_uid, score)
  • repo.get_unified_score(alert_uid)

Aucun router ni service n'a besoin d'être modifié.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime
from statistics import mean
from typing import Any, Iterable

from sqlalchemy import func, select, update

from app.database import Base, engine, get_session
from app.models.db_models import (
    DBAlert,
    DBAuditLog,
    DBBranch,
    DBClient,
    DBPMEProfile,
    DBTransaction,
    DBUnifiedRiskCache,
)
from app.models.entities import (
    AlertStatus,
    AuditLog,
    Branch,
    Client,
    FraudAlert,
    PMEHealthLevel,
    PMEProfile,
    RiskLevel,
    Transaction,
    UnifiedRiskScore,
)


# ── Proxy dict — émule repo.alerts.get() et repo.transactions[uid] ──────────

class _DictProxy:
    """
    Adaptateur qui fait croire au code existant qu'il parle à un dict
    alors qu'il parle à SQLite.

    Utilisé pour :
      repo.alerts.get(alert_uid)
      repo.transactions[transaction_uid]
      repo.transactions.get(transaction_uid)
      repo.clients.get(client_uid)
    """
    def __init__(self, db_model, entity_cls):
        self._model = db_model
        self._entity = entity_cls

    def get(self, uid: str, default=None):
        uid_col = self._uid_col()
        with get_session() as s:
            row = s.execute(
                select(self._model).where(uid_col == uid)
            ).scalar_one_or_none()
        if row is None:
            return default
        return row.to_entity()

    def __getitem__(self, uid: str):
        result = self.get(uid)
        if result is None:
            raise KeyError(uid)
        return result

    def __contains__(self, uid: str) -> bool:
        return self.get(uid) is not None

    def values(self):
        with get_session() as s:
            rows = s.execute(select(self._model)).scalars().all()
        return [r.to_entity() for r in rows]

    def items(self):
        entities = self.values()
        uid_col_name = self._uid_col_name()
        return [(getattr(e, uid_col_name), e) for e in entities]

    def _uid_col(self):
        m = self._model
        if m is DBAlert:       return m.alert_uid
        if m is DBTransaction: return m.transaction_uid
        if m is DBClient:      return m.client_uid
        if m is DBBranch:      return m.branch_uid
        raise ValueError(f"Modèle inconnu : {m}")

    def _uid_col_name(self) -> str:
        m = self._model
        if m is DBAlert:       return "alert_uid"
        if m is DBTransaction: return "transaction_uid"
        if m is DBClient:      return "client_uid"
        if m is DBBranch:      return "branch_uid"
        raise ValueError(f"Modèle inconnu : {m}")


# ── Proxy PME dict — émule repo.pme_profiles[client_uid] ───────────────────

class _PMEDictProxy:
    """Proxy dict pour les PMEProfiles — indexé par client_uid."""

    def get(self, client_uid: str, default=None) -> PMEProfile | None:
        with get_session() as s:
            row = s.execute(
                select(DBPMEProfile).where(DBPMEProfile.client_uid == client_uid)
            ).scalar_one_or_none()
        return row.to_entity() if row else default

    def values(self):
        with get_session() as s:
            rows = s.execute(select(DBPMEProfile)).scalars().all()
        return [r.to_entity() for r in rows]

    def __len__(self) -> int:
        with get_session() as s:
            return s.execute(
                select(func.count()).select_from(DBPMEProfile)
            ).scalar_one()

    def __bool__(self) -> bool:
        return self.__len__() > 0


# ── Repository principal ─────────────────────────────────────────────────────

class SQLiteRepository:
    """
    Repository SQLite — interface identique à InMemoryRepository.
    Crée les tables au démarrage si elles n'existent pas.
    """

    def __init__(self) -> None:
        # Crée toutes les tables (idempotent — CREATE TABLE IF NOT EXISTS)
        Base.metadata.create_all(bind=engine)

        # Proxies dict pour compatibilité avec le code existant
        self.alerts       = _DictProxy(DBAlert,       FraudAlert)
        self.transactions = _DictProxy(DBTransaction,  Transaction)
        self.clients      = _DictProxy(DBClient,       Client)
        self.pme_profiles = _PMEDictProxy()

    # ── Chargement initial ───────────────────────────────────────────────────

    def set_data(
        self,
        clients:      Iterable[Client],
        transactions: Iterable[Transaction],
        alerts:       Iterable[FraudAlert],
        branches:     Iterable[Branch],
        pme_profiles: Iterable[PMEProfile] | None = None,
    ) -> None:
        """
        Recharge toutes les données (régénération seed).
        Vide les tables puis réinsère en batch.
        """
        with get_session() as s:
            # Vider dans l'ordre FK
            s.execute(DBUnifiedRiskCache.__table__.delete())
            s.execute(DBAuditLog.__table__.delete())
            s.execute(DBPMEProfile.__table__.delete())
            s.execute(DBAlert.__table__.delete())
            s.execute(DBTransaction.__table__.delete())
            s.execute(DBClient.__table__.delete())
            s.execute(DBBranch.__table__.delete())

            # Insertion en batch
            s.bulk_save_objects([DBClient.from_entity(c) for c in clients])
            s.bulk_save_objects([DBTransaction.from_entity(t) for t in transactions])
            s.bulk_save_objects([DBAlert.from_entity(a) for a in alerts])
            s.bulk_save_objects([DBBranch.from_entity(b) for b in branches])
            if pme_profiles is not None:
                s.bulk_save_objects([DBPMEProfile.from_entity(p) for p in pme_profiles])

    def is_empty(self) -> bool:
        """Retourne True si la base est vide (premier démarrage)."""
        with get_session() as s:
            count = s.execute(
                select(func.count()).select_from(DBTransaction)
            ).scalar_one()
        return count == 0

    # ── Audit logs ───────────────────────────────────────────────────────────

    @property
    def audit_logs(self) -> list[AuditLog]:
        """Propriété pour compatibilité avec audit.py : repo.audit_logs"""
        with get_session() as s:
            rows = s.execute(
                select(DBAuditLog).order_by(DBAuditLog.created_at.desc()).limit(500)
            ).scalars().all()
        return [r.to_entity() for r in rows]

    def add_audit_log(self, log: AuditLog) -> None:
        with get_session() as s:
            s.add(DBAuditLog.from_entity(log))

    # ── Transactions ─────────────────────────────────────────────────────────

    def list_transactions(
        self,
        limit:            int = 100,
        offset:           int = 0,
        city:             str | None = None,
        transaction_type: str | None = None,
        min_amount:       float | None = None,
    ) -> tuple[int, list[Transaction]]:
        with get_session() as s:
            q = select(DBTransaction)
            if city:             q = q.where(func.lower(DBTransaction.city) == city.lower())
            if transaction_type: q = q.where(DBTransaction.transaction_type == transaction_type)
            if min_amount:       q = q.where(DBTransaction.amount >= min_amount)

            total = s.execute(
                select(func.count()).select_from(q.subquery())
            ).scalar_one()

            rows = s.execute(
                q.order_by(DBTransaction.transaction_datetime.desc())
                 .limit(limit).offset(offset)
            ).scalars().all()

        return total, [r.to_entity() for r in rows]

    # ── Alerts ───────────────────────────────────────────────────────────────

    def list_alerts(
        self,
        limit:      int = 100,
        offset:     int = 0,
        risk_level: RiskLevel | None = None,
        status:     AlertStatus | None = None,
        city:       str | None = None,
        alert_type: str | None = None,
    ) -> tuple[int, list[FraudAlert]]:
        with get_session() as s:
            q = select(DBAlert)
            if risk_level:  q = q.where(DBAlert.risk_level == risk_level.value)
            if status:      q = q.where(DBAlert.status == status.value)
            if alert_type:  q = q.where(DBAlert.alert_type == alert_type)

            if city:
                # Jointure avec transactions pour filtrer par ville
                city_subq = (
                    select(DBTransaction.transaction_uid)
                    .where(func.lower(DBTransaction.city) == city.lower())
                    .scalar_subquery()
                )
                q = q.where(DBAlert.transaction_uid.in_(city_subq))

            total = s.execute(
                select(func.count()).select_from(q.subquery())
            ).scalar_one()

            rows = s.execute(
                q.order_by(DBAlert.risk_score.desc(), DBAlert.created_at.desc())
                 .limit(limit).offset(offset)
            ).scalars().all()

        return total, [r.to_entity() for r in rows]

    def update_alert(self, alert: FraudAlert) -> None:
        """Persiste les modifications d'une alerte (statut, assigned_to)."""
        with get_session() as s:
            s.execute(
                update(DBAlert)
                .where(DBAlert.alert_uid == alert.alert_uid)
                .values(
                    status=alert.status.value,
                    assigned_to=alert.assigned_to,
                    updated_at=alert.updated_at,
                )
            )

    # ── Dashboard ─────────────────────────────────────────────────────────────

    def dashboard_summary(self) -> dict:
        with get_session() as s:
            tx_count = s.execute(
                select(func.count()).select_from(DBTransaction)
            ).scalar_one()

            alert_rows = s.execute(select(DBAlert)).scalars().all()
            alerts = [r.to_entity() for r in alert_rows]

            # Récupère les montants des transactions correspondantes
            tx_uids = [a.transaction_uid for a in alerts
                       if a.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}]

            amount_at_risk = 0.0
            if tx_uids:
                tx_amounts = s.execute(
                    select(DBTransaction.amount)
                    .where(DBTransaction.transaction_uid.in_(tx_uids))
                ).scalars().all()
                amount_at_risk = sum(tx_amounts)

            # Top villes (via jointure)
            city_counts = s.execute(
                select(DBTransaction.city, func.count(DBAlert.id).label("n"))
                .join(DBAlert, DBAlert.transaction_uid == DBTransaction.transaction_uid)
                .group_by(DBTransaction.city)
                .order_by(func.count(DBAlert.id).desc())
                .limit(8)
            ).all()

            type_counts = s.execute(
                select(DBAlert.alert_type, func.count(DBAlert.id).label("n"))
                .group_by(DBAlert.alert_type)
                .order_by(func.count(DBAlert.id).desc())
                .limit(8)
            ).all()

        scores = [a.risk_score for a in alerts]
        return {
            "transactions_analyzed": tx_count,
            "alerts_total":          len(alerts),
            "alerts_critical":       sum(1 for a in alerts if a.risk_level == RiskLevel.CRITICAL),
            "alerts_high":           sum(1 for a in alerts if a.risk_level == RiskLevel.HIGH),
            "alerts_medium":         sum(1 for a in alerts if a.risk_level == RiskLevel.MEDIUM),
            "amount_at_risk":        round(amount_at_risk, 2),
            "average_risk_score":    round(mean(scores), 2) if scores else 0.0,
            "top_cities":            [{"city": c, "alerts": n} for c, n in city_counts],
            "top_alert_types":       [{"alert_type": t, "alerts": n} for t, n in type_counts],
            "generated_at":          datetime.utcnow(),
        }

    # ── GeoRisk ───────────────────────────────────────────────────────────────

    def city_risk_summary(self) -> list[dict]:
        with get_session() as s:
            # Agrégation ville-alertes en une requête
            city_stats = s.execute(
                select(
                    DBTransaction.city,
                    DBTransaction.province,
                    func.avg(DBTransaction.latitude).label("lat"),
                    func.avg(DBTransaction.longitude).label("lon"),
                    func.count(DBTransaction.id).label("tx_count"),
                    func.count(DBAlert.id).label("alert_count"),
                    func.sum(
                        DBTransaction.amount *
                        (DBAlert.id.isnot(None)).cast(type_=__import__('sqlalchemy').Integer)
                    ).label("amount_at_risk"),
                    func.avg(
                        DBAlert.risk_score
                    ).label("avg_score"),
                )
                .outerjoin(DBAlert, DBAlert.transaction_uid == DBTransaction.transaction_uid)
                .group_by(DBTransaction.city, DBTransaction.province)
                .order_by(func.count(DBAlert.id).desc())
            ).all()

            critical_by_city = dict(s.execute(
                select(
                    DBTransaction.city,
                    func.count(DBAlert.id).label("n")
                )
                .join(DBAlert, DBAlert.transaction_uid == DBTransaction.transaction_uid)
                .where(DBAlert.risk_level == "CRITICAL")
                .group_by(DBTransaction.city)
            ).all())

        rows = []
        for row in city_stats:
            tx_count    = row.tx_count or 0
            alert_count = row.alert_count or 0
            avg_score   = float(row.avg_score or 0)
            freq  = (alert_count / tx_count * 50) if tx_count else 0
            sev   = (avg_score / 100 * 50) if avg_score else 0
            risk_index = min(100.0, freq + sev)
            rows.append({
                "city":                  row.city,
                "province":              row.province,
                "latitude":              round(float(row.lat or 0), 7),
                "longitude":             round(float(row.lon or 0), 7),
                "transactions_count":    tx_count,
                "alerts_count":          alert_count,
                "critical_alerts_count": critical_by_city.get(row.city, 0),
                "amount_at_risk":        round(float(row.amount_at_risk or 0), 2),
                "average_risk_score":    round(avg_score, 2),
                "risk_index":            round(risk_index, 2),
            })
        rows.sort(key=lambda r: r["risk_index"], reverse=True)
        return rows

    # ── PME ───────────────────────────────────────────────────────────────────

    def get_pme_profile(self, client_uid: str) -> PMEProfile | None:
        return self.pme_profiles.get(client_uid)

    def list_pme_profiles(
        self,
        sector:       str | None = None,
        health_level: str | None = None,
        city:         str | None = None,
        limit:        int = 100,
        offset:       int = 0,
    ) -> tuple[int, list[PMEProfile]]:
        with get_session() as s:
            q = select(DBPMEProfile)
            if sector:       q = q.where(func.lower(DBPMEProfile.sector) == sector.lower())
            if health_level: q = q.where(DBPMEProfile.health_level == health_level)
            if city:         q = q.where(func.lower(DBPMEProfile.city) == city.lower())

            total = s.execute(
                select(func.count()).select_from(q.subquery())
            ).scalar_one()

            rows = s.execute(
                q.order_by(DBPMEProfile.health_score.asc())
                 .limit(limit).offset(offset)
            ).scalars().all()

        return total, [r.to_entity() for r in rows]

    def pme_dashboard_summary(self) -> dict:
        with get_session() as s:
            total = s.execute(
                select(func.count()).select_from(DBPMEProfile)
            ).scalar_one()

            if total == 0:
                return {
                    "total_pme": 0, "critical_count": 0, "at_risk_count": 0,
                    "watch_count": 0, "healthy_count": 0,
                    "total_amount_at_risk": 0.0, "average_health_score": 0.0,
                    "top_sectors_at_risk": [], "pme_with_deficit_imminent": 0,
                }

            counts = dict(s.execute(
                select(DBPMEProfile.health_level, func.count().label("n"))
                .group_by(DBPMEProfile.health_level)
            ).all())

            avg_score = s.execute(
                select(func.avg(DBPMEProfile.health_score))
            ).scalar_one() or 0.0

            deficit_imminent = s.execute(
                select(func.count()).select_from(DBPMEProfile)
                .where(DBPMEProfile.days_until_projected_zero.isnot(None))
                .where(DBPMEProfile.days_until_projected_zero <= 30)
            ).scalar_one()

            top_sectors = s.execute(
                select(DBPMEProfile.sector, func.count().label("n"))
                .where(DBPMEProfile.health_level.in_(["CRITICAL", "AT_RISK"]))
                .group_by(DBPMEProfile.sector)
                .order_by(func.count().desc())
                .limit(5)
            ).all()

        return {
            "total_pme":                total,
            "critical_count":           counts.get("CRITICAL", 0),
            "at_risk_count":            counts.get("AT_RISK", 0),
            "watch_count":              counts.get("WATCH", 0),
            "healthy_count":            counts.get("HEALTHY", 0),
            "total_amount_at_risk":     0.0,
            "average_health_score":     round(float(avg_score), 2),
            "top_sectors_at_risk":      [{"sector": s, "count": n} for s, n in top_sectors],
            "pme_with_deficit_imminent": deficit_imminent,
        }

    # ── Cache Unified Risk ────────────────────────────────────────────────────

    def cache_unified_score(self, alert_uid: str, score: UnifiedRiskScore) -> None:
        """Persiste le score unifié dans la table cache (upsert)."""
        data = json.dumps(asdict(score), default=str, ensure_ascii=False)
        with get_session() as s:
            existing = s.execute(
                select(DBUnifiedRiskCache)
                .where(DBUnifiedRiskCache.alert_uid == alert_uid)
            ).scalar_one_or_none()

            if existing:
                existing.data_json = data
                existing.scored_at = datetime.utcnow()
            else:
                s.add(DBUnifiedRiskCache(
                    alert_uid=alert_uid,
                    data_json=data,
                ))

    def get_unified_score(self, alert_uid: str) -> UnifiedRiskScore | None:
        """Récupère le score unifié depuis le cache SQLite."""
        with get_session() as s:
            row = s.execute(
                select(DBUnifiedRiskCache)
                .where(DBUnifiedRiskCache.alert_uid == alert_uid)
            ).scalar_one_or_none()

        if not row:
            return None

        try:
            data = json.loads(row.data_json)
            # Reconstruire les enums depuis leurs valeurs string
            from app.models.entities import (
                CashFlowSignal, CashFlowTrend, PMEHealthLevel, RiskLevel
            )
            data["fraud_level"]        = RiskLevel(data["fraud_level"])
            data["unified_level"]      = RiskLevel(data["unified_level"])
            data["pme_health_level"]   = PMEHealthLevel(data["pme_health_level"]) if data.get("pme_health_level") else None
            data["pme_cashflow_trend"] = CashFlowTrend(data["pme_cashflow_trend"]) if data.get("pme_cashflow_trend") else None
            data["scored_at"]          = datetime.fromisoformat(data["scored_at"]) if isinstance(data.get("scored_at"), str) else data["scored_at"]
            data["pme_cashflow_signals"] = [
                CashFlowSignal(**sig) for sig in data.get("pme_cashflow_signals", [])
            ]
            return UnifiedRiskScore(**data)
        except Exception:
            return None   # Cache corrompu → recalcul


# ── Instance singleton ───────────────────────────────────────────────────────
repo = SQLiteRepository()
