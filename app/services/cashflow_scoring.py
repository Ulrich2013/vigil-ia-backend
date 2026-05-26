"""
vigil-ia / app/services/cashflow_scoring.py
──────────────────────────────────────────────────────────────────────────────
CashFlowScoringService — Moteur de scoring de santé financière PME.

Logique hybride : règles métier pondérées + analyse de tendance sur 90 jours.
Conçu comme miroir du FraudScoringService de Sentinelle : même structure,
même philosophie (explicable, défendable, sans boîte noire).

Score de santé : 0-100
  75-100 → HEALTHY   (vert)
  50-74  → WATCH     (jaune)
  25-49  → AT_RISK   (orange)
  0-24   → CRITICAL  (rouge)

Le score commence à 100 et décroît selon les signaux négatifs détectés.
"""
from __future__ import annotations

from statistics import mean, stdev
from typing import Any

from app.models.entities import (
    CashFlowResult,
    CashFlowSignal,
    CashFlowTrend,
    PMEHealthLevel,
    PMEProfile,
)


class CashFlowScoringService:
    """
    Analyse la santé financière d'une PME à partir de son PMEProfile.
    Produit un score 0-100, un niveau, une tendance, et des signaux explicables.
    """

    # ── Seuils configurables ────────────────────────────────────────────────
    CRITICAL_DAYS_TO_ZERO   = 30   # sous 30j → signal critique
    WARNING_DAYS_TO_ZERO    = 60   # sous 60j → signal d'avertissement
    HIGH_CREDIT_UTIL_PCT    = 80   # utilisation credit > 80% → pénalité
    LOW_BALANCE_RATIO       = 0.5  # solde actuel < 50% de la moyenne → pénalité
    DECLINE_THRESHOLD_PCT   = 15   # baisse > 15% sur 90j → signal de déclin
    STAGNATION_MONTHS       = 2    # pas de variation > 5% sur 2 mois → stagnation

    @staticmethod
    def _health_level(score: int) -> PMEHealthLevel:
        if score >= 75:
            return PMEHealthLevel.HEALTHY
        if score >= 50:
            return PMEHealthLevel.WATCH
        if score >= 25:
            return PMEHealthLevel.AT_RISK
        return PMEHealthLevel.CRITICAL

    @staticmethod
    def _cashflow_trend(snapshots: list) -> CashFlowTrend:
        """Calcule la tendance à partir des 90 derniers jours de snapshots."""
        if len(snapshots) < 4:
            return CashFlowTrend.STABLE

        # Compare les 30 premiers jours (ancien) vs les 30 derniers (récent)
        sorted_snaps = sorted(snapshots, key=lambda s: s.date)
        early_balances = [s.balance for s in sorted_snaps[:len(sorted_snaps)//2]]
        recent_balances = [s.balance for s in sorted_snaps[len(sorted_snaps)//2:]]

        early_avg  = mean(early_balances)
        recent_avg = mean(recent_balances)

        if early_avg == 0:
            return CashFlowTrend.STABLE

        change_pct = (recent_avg - early_avg) / abs(early_avg) * 100

        # Vérifie si trajectoire vers déficit
        if recent_avg < 0 or (change_pct < -CashFlowScoringService.DECLINE_THRESHOLD_PCT and recent_avg < early_avg * 0.4):
            return CashFlowTrend.CRITICAL
        if change_pct < -CashFlowScoringService.DECLINE_THRESHOLD_PCT:
            return CashFlowTrend.DECLINING
        if change_pct > 5:
            return CashFlowTrend.IMPROVING
        return CashFlowTrend.STABLE

    @staticmethod
    def score(profile: PMEProfile) -> CashFlowResult:
        """
        Point d'entrée principal.
        Prend un PMEProfile et retourne un CashFlowResult complet.
        """
        signals:  list[CashFlowSignal] = []
        score = 100  # Score santé démarre à 100, diminue avec les signaux

        def penalize(code: str, label: str, penalty: int, detail: str) -> None:
            nonlocal score
            score = max(0, score - penalty)
            signals.append(CashFlowSignal(
                code=code,
                label=label,
                penalty=penalty,
                detail=detail,
            ))

        # ── Signal 1 : Jours avant solde nul ───────────────────────────────
        dtz = profile.days_until_projected_zero
        if dtz is not None:
            if dtz <= CashFlowScoringService.CRITICAL_DAYS_TO_ZERO:
                penalize(
                    "days_to_zero_critical",
                    "Déficit imminent",
                    45,
                    f"Le solde projeté atteint zéro dans {dtz} jour(s). "
                    "Intervention prioritaire requise.",
                )
            elif dtz <= CashFlowScoringService.WARNING_DAYS_TO_ZERO:
                penalize(
                    "days_to_zero_warning",
                    "Déficit dans moins de 60 jours",
                    25,
                    f"Le solde projeté atteint zéro dans {dtz} jour(s). "
                    "Surveillance renforcée recommandée.",
                )

        # ── Signal 2 : Utilisation du crédit ───────────────────────────────
        if profile.credit_utilization_pct >= CashFlowScoringService.HIGH_CREDIT_UTIL_PCT:
            extra = profile.credit_utilization_pct - CashFlowScoringService.HIGH_CREDIT_UTIL_PCT
            penalty = min(30, int(10 + extra * 0.5))
            penalize(
                "high_credit_utilization",
                "Utilisation du crédit élevée",
                penalty,
                f"La ligne de crédit est utilisée à {profile.credit_utilization_pct:.0f}% "
                f"(limite: ${profile.credit_limit:,.0f}). "
                "Risque de dépassement si les encaissements tardent.",
            )

        # ── Signal 3 : Solde actuel vs moyenne 90j ─────────────────────────
        if profile.average_monthly_balance > 0:
            ratio = profile.current_balance / profile.average_monthly_balance
            if ratio < CashFlowScoringService.LOW_BALANCE_RATIO:
                penalize(
                    "low_balance_vs_average",
                    "Solde bien inférieur à la moyenne",
                    20,
                    f"Le solde actuel (${profile.current_balance:,.0f}) représente "
                    f"seulement {ratio*100:.0f}% de la moyenne des 90 derniers jours "
                    f"(${profile.average_monthly_balance:,.0f}). "
                    "Possible sortie de trésorerie inhabituelle.",
                )

        # ── Signal 4 : Tendance de la trésorerie ───────────────────────────
        trend = CashFlowScoringService._cashflow_trend(profile.snapshots_90d)
        if trend == CashFlowTrend.CRITICAL:
            penalize(
                "cashflow_trend_critical",
                "Trajectoire de trésorerie critique",
                35,
                "L'analyse des 90 derniers jours montre une trajectoire nettement "
                "négative orientée vers un déficit. La PME brûle ses réserves.",
            )
        elif trend == CashFlowTrend.DECLINING:
            penalize(
                "cashflow_trend_declining",
                "Tendance de trésorerie à la baisse",
                18,
                f"Le solde moyen récent a décliné de plus de "
                f"{CashFlowScoringService.DECLINE_THRESHOLD_PCT}% "
                "par rapport au début de la période de 90 jours.",
            )

        # ── Signal 5 : Volatilité anormale des flux ─────────────────────────
        if len(profile.snapshots_90d) >= 4:
            nets = [s.net for s in profile.snapshots_90d]
            if len(nets) >= 2 and stdev(nets) > 0:
                cv = stdev(nets) / abs(mean(nets)) if mean(nets) != 0 else 0
                if cv > 2.0:
                    penalize(
                        "high_cashflow_volatility",
                        "Volatilité des flux inhabituellement élevée",
                        12,
                        f"Le coefficient de variation des flux mensuels est de "
                        f"{cv:.1f} (seuil: 2.0). "
                        "Les encaissements et décaissements sont très irréguliers.",
                    )

        # ── Signal 6 : Secteur à risque conjoncturel ───────────────────────
        HIGH_RISK_SECTORS = {"Restauration", "Commerce de détail", "Construction", "Transport"}
        if profile.sector in HIGH_RISK_SECTORS:
            penalize(
                "high_risk_sector",
                f"Secteur à sensibilité conjoncturelle ({profile.sector})",
                8,
                f"Le secteur '{profile.sector}' présente une sensibilité cyclique "
                "supérieure à la moyenne selon les données historiques québécoises.",
            )

        # ── Signal 7 : Faible ancienneté du compte ──────────────────────────
        from datetime import datetime
        age_months = (datetime.utcnow() - profile.account_open_since).days // 30
        if age_months < 12:
            penalize(
                "young_account",
                "Compte bancaire récent (< 12 mois)",
                10,
                f"Le compte est ouvert depuis {age_months} mois. "
                "L'historique financier est insuffisant pour une évaluation fiable.",
            )

        # ── Signal 8 : Revenus faibles vs effectif ──────────────────────────
        if profile.employee_count > 0:
            revenue_per_employee = profile.annual_revenue_estimate / profile.employee_count
            if revenue_per_employee < 40_000:
                penalize(
                    "low_revenue_per_employee",
                    "Revenus par employé faibles",
                    10,
                    f"Le ratio revenus/employé est de ${revenue_per_employee:,.0f}, "
                    "inférieur au seuil de viabilité de $40 000. "
                    "Possible pression sur la masse salariale.",
                )

        # ── Score final et métadonnées ──────────────────────────────────────
        health_level  = CashFlowScoringService._health_level(score)
        explanation   = CashFlowScoringService._build_explanation(score, health_level, signals, profile, trend)
        recommended   = CashFlowScoringService._recommended_action(health_level, signals, dtz)

        return CashFlowResult(
            pme_uid=profile.pme_uid,
            health_score=score,
            health_level=health_level,
            cashflow_trend=trend,
            days_to_zero=dtz,
            signals=signals,
            explanation=explanation,
            recommended_action=recommended,
        )

    @staticmethod
    def _build_explanation(
        score: int,
        level: PMEHealthLevel,
        signals: list[CashFlowSignal],
        profile: PMEProfile,
        trend: CashFlowTrend,
    ) -> str:
        if not signals:
            return (
                f"Santé financière SAINE avec un score de {score}/100. "
                f"{profile.company_name} présente une trésorerie stable "
                f"(solde: ${profile.current_balance:,.0f})."
            )
        top = sorted(signals, key=lambda s: s.penalty, reverse=True)[:3]
        reasons = " · ".join(f"{s.label} (−{s.penalty}pts)" for s in top)
        trend_fr = {
            CashFlowTrend.IMPROVING:  "en amélioration",
            CashFlowTrend.STABLE:     "stable",
            CashFlowTrend.DECLINING:  "en déclin",
            CashFlowTrend.CRITICAL:   "CRITIQUE — trajectoire vers déficit",
        }.get(trend, "indéterminée")
        return (
            f"Santé {level.value} · Score {score}/100. "
            f"Trésorerie {trend_fr}. "
            f"Solde actuel: ${profile.current_balance:,.0f} · "
            f"Utilisation crédit: {profile.credit_utilization_pct:.0f}%. "
            f"Signaux principaux : {reasons}."
        )

    @staticmethod
    def _recommended_action(
        level: PMEHealthLevel,
        signals: list[CashFlowSignal],
        days_to_zero: int | None,
    ) -> str:
        codes = {s.code for s in signals}
        if level == PMEHealthLevel.CRITICAL or "days_to_zero_critical" in codes:
            return (
                "URGENT — Contacter le directeur de compte dans les 24h. "
                "Proposer une marge de crédit d'urgence ou une facilité de caisse. "
                "Évaluer l'admissibilité aux programmes BDC / Investissement Québec."
            )
        if level == PMEHealthLevel.AT_RISK or "days_to_zero_warning" in codes:
            return (
                "Planifier une rencontre avec le dirigeant dans les 7 jours. "
                "Analyser les options de refinancement et la structure des paiements. "
                "Envisager une ligne de crédit ou un report d'échéances."
            )
        if "high_credit_utilization" in codes:
            return (
                "Surveiller l'utilisation du crédit et les flux entrants. "
                "Proposer une révision de la limite de crédit si les garanties le permettent."
            )
        if level == PMEHealthLevel.WATCH:
            return (
                "Surveillance trimestrielle recommandée. "
                "Documenter le dossier et mettre à jour le profil de risque."
            )
        return "Aucune action immédiate. Conserver dans le suivi analytique standard."
