"""
vigil-ia / app/services/risk_membrane.py
──────────────────────────────────────────────────────────────────────────────
RiskMembraneService — La Membrane de Risque Unifiée.

C'est le cœur innovateur de Vigil IA.

Fusionne trois dimensions de risque indépendantes en un score unifié et
produit une interprétation contextuelle qui n'existe dans aucun des deux
systèmes parents pris séparément.

Cas typique :
  FraudScoringService → score 74 (HIGH)    [virement atypique]
  CashFlowScoringService → score 21 (CRITICAL) [déficit dans 18j]
  GeoRisk → index 67 (zone à risque modéré)

  → Interprétation classique (Sentinelle seule) : "Fraude probable → gel du compte"
  → Interprétation Vigil IA : "Dirigeant en détresse financière qui vide son compte
    avant faillite. Probabilité fraude sociale: 22%. Probabilité insolvabilité: 71%.
    Action : appel de protection immédiat, PAS gel — le gel aggraverait la situation."

Cette nuance évite une intervention erronée qui pénaliserait un client vulnérable.
"""
from __future__ import annotations

from app.models.entities import (
    CashFlowResult,
    CashFlowTrend,
    PMEHealthLevel,
    RiskLevel,
    UnifiedRiskScore,
)
from app.services.fraud_scoring import ScoreResult


class RiskMembraneService:
    """
    Fusionne FraudScoreResult + CashFlowResult + GeoRisk → UnifiedRiskScore.

    Pondération du score unifié (total 100) :
      50% fraude      (signal immédiat, prioritaire)
      35% santé PME   (contexte financier)
      15% géo-risque  (contexte territorial)

    Les probabilités (fraud/distress/normal) sont estimées par des fonctions
    logistiques simples calibrées sur les deux scores. Pour le MVP, elles donnent
    une indication directionnelle défendable — pas une probabilité statistique certifiée.
    """

    # Pondérations de la fusion
    WEIGHT_FRAUD  = 0.50
    WEIGHT_PME    = 0.35
    WEIGHT_GEO    = 0.15

    @staticmethod
    def fuse(
        client_uid:      str,
        city:            str,
        fraud_result:    ScoreResult,
        cashflow_result: CashFlowResult | None,   # None si client particulier
        city_risk_index: float,
    ) -> UnifiedRiskScore:
        """
        Point d'entrée principal.

        Parameters
        ----------
        client_uid      : identifiant du client
        city            : ville de la transaction
        fraud_result    : résultat du FraudScoringService (Sentinelle)
        cashflow_result : résultat du CashFlowScoringService (None si particulier)
        city_risk_index : indice GeoRisk 0-100 depuis repository.city_risk_summary()
        """
        # ── Normalisation des composantes (toutes en 0-100, plus = pire) ──

        fraud_danger  = fraud_result.risk_score          # 0-100 fraude
        geo_danger    = min(100, city_risk_index)        # 0-100 géo

        # Pour le PME : on inverse le score santé (100=sain → 0 danger, 0=critique → 100 danger)
        if cashflow_result is not None:
            pme_danger = max(0, 100 - cashflow_result.health_score)
            has_pme    = True
        else:
            pme_danger = 0
            has_pme    = False

        # ── Score unifié pondéré ────────────────────────────────────────────
        if has_pme:
            unified_danger = (
                fraud_danger  * RiskMembraneService.WEIGHT_FRAUD +
                pme_danger    * RiskMembraneService.WEIGHT_PME   +
                geo_danger    * RiskMembraneService.WEIGHT_GEO
            )
        else:
            # Sans profil PME : redistribue le poids PME sur la fraude
            unified_danger = (
                fraud_danger  * (RiskMembraneService.WEIGHT_FRAUD + RiskMembraneService.WEIGHT_PME) +
                geo_danger    * RiskMembraneService.WEIGHT_GEO
            )

        unified_score = round(unified_danger)
        unified_level = RiskMembraneService._risk_level(unified_score)

        # ── Interprétation contextuelle ─────────────────────────────────────
        primary, secondary = RiskMembraneService._hypotheses(
            fraud_result, cashflow_result, has_pme
        )
        prob_fraud, prob_distress, prob_normal = RiskMembraneService._probabilities(
            fraud_danger, pme_danger if has_pme else None
        )
        explanation = RiskMembraneService._build_explanation(
            unified_score, unified_level,
            fraud_result, cashflow_result,
            city_risk_index, city,
            primary, secondary,
            prob_fraud, prob_distress, prob_normal,
        )
        recommended = RiskMembraneService._recommended_action(
            unified_level, primary, secondary,
            fraud_result, cashflow_result,
        )

        return UnifiedRiskScore(
            client_uid=client_uid,
            # Fraude
            fraud_score=fraud_result.risk_score,
            fraud_level=fraud_result.risk_level,
            fraud_alert_type=fraud_result.alert_type,
            fraud_signals=fraud_result.signals,
            # PME
            has_pme_profile=has_pme,
            pme_health_score=cashflow_result.health_score if cashflow_result else None,
            pme_health_level=cashflow_result.health_level if cashflow_result else None,
            pme_cashflow_trend=cashflow_result.cashflow_trend if cashflow_result else None,
            pme_days_to_zero=cashflow_result.days_to_zero if cashflow_result else None,
            pme_cashflow_signals=cashflow_result.signals if cashflow_result else [],
            # Géo
            city_risk_index=city_risk_index,
            city=city,
            # Unifié
            unified_score=unified_score,
            unified_level=unified_level,
            primary_hypothesis=primary,
            secondary_hypothesis=secondary,
            context_explanation=explanation,
            recommended_action=recommended,
            probability_fraud=round(prob_fraud, 3),
            probability_distress=round(prob_distress, 3),
            probability_normal=round(prob_normal, 3),
        )

    @staticmethod
    def _risk_level(score: int) -> RiskLevel:
        if score >= 80: return RiskLevel.CRITICAL
        if score >= 60: return RiskLevel.HIGH
        if score >= 30: return RiskLevel.MEDIUM
        return RiskLevel.LOW

    @staticmethod
    def _hypotheses(
        fraud: ScoreResult,
        cashflow: CashFlowResult | None,
        has_pme: bool,
    ) -> tuple[str, str]:
        """Identifie l'hypothèse principale et secondaire à partir des deux scores."""

        if not has_pme or cashflow is None:
            return fraud.alert_type, "TRANSACTION_STANDARD"

        fraud_high    = fraud.risk_score >= 60
        cashflow_crit = cashflow.health_level in {PMEHealthLevel.CRITICAL, PMEHealthLevel.AT_RISK}
        days_urgent   = cashflow.days_to_zero is not None and cashflow.days_to_zero <= 30

        # Cas 1 : les deux signaux sont élevés — ambiguïté maximale
        if fraud_high and cashflow_crit:
            if days_urgent:
                return "DETRESSE_FINANCIERE_PROBABLE", "FRAUDE_SOCIALE_POSSIBLE"
            return "FRAUDE_SOCIALE_POSSIBLE", "DETRESSE_FINANCIERE_PME"

        # Cas 2 : fraude dominante, PME saine
        if fraud_high and not cashflow_crit:
            return fraud.alert_type, "PME_SAINE_CONTEXTE"

        # Cas 3 : PME en détresse, fraude faible
        if cashflow_crit and not fraud_high:
            return "DETRESSE_FINANCIERE_PME", "COMPORTEMENT_PRECAUTIONNAIRE"

        # Cas 4 : aucun signal dominant
        return "ANOMALIE_TRANSACTIONNELLE", "SURVEILLANCE_STANDARD"

    @staticmethod
    def _probabilities(
        fraud_danger: float,
        pme_danger: float | None,
    ) -> tuple[float, float, float]:
        """
        Estimation directionnelle des probabilités via fonctions logistiques simples.
        Calibration MVP — à affiner avec des données historiques réelles en Phase 3.
        """
        import math

        def sigmoid(x: float) -> float:
            return 1.0 / (1.0 + math.exp(-x))

        # P(fraude) → dominé par le score fraude, atténué par la détresse PME
        attenuation = 0.4 if (pme_danger is not None and pme_danger > 60) else 1.0
        p_fraud_raw = sigmoid((fraud_danger - 50) / 15) * attenuation

        # P(détresse) → dominé par la santé PME, amplifié si fraud_score est ambigu
        if pme_danger is not None:
            ambiguity_boost = 1.2 if 40 <= fraud_danger <= 75 else 1.0
            p_distress_raw = sigmoid((pme_danger - 45) / 15) * ambiguity_boost
        else:
            p_distress_raw = 0.05

        # P(normale) = complément
        total = p_fraud_raw + p_distress_raw
        if total > 1:
            scale = 1 / total
            p_fraud_raw   *= scale
            p_distress_raw *= scale
            p_normal = 0.0
        else:
            p_normal = max(0.0, 1.0 - total)

        return (
            max(0.0, min(1.0, p_fraud_raw)),
            max(0.0, min(1.0, p_distress_raw)),
            max(0.0, min(1.0, p_normal)),
        )

    @staticmethod
    def _build_explanation(
        unified_score: int,
        unified_level: RiskLevel,
        fraud: ScoreResult,
        cashflow: CashFlowResult | None,
        geo_index: float,
        city: str,
        primary: str,
        secondary: str,
        p_fraud: float,
        p_distress: float,
        p_normal: float,
    ) -> str:
        parts: list[str] = [
            f"Score unifié Vigil IA : {unified_score}/100 — niveau {unified_level.value}.",
            f"Hypothèse principale : {primary} | Secondaire : {secondary}.",
        ]
        parts.append(
            f"Score fraude (Sentinelle) : {fraud.risk_score}/100 — {fraud.alert_type}."
        )
        if cashflow:
            parts.append(
                f"Santé PME (FinIQ CashFlow) : {cashflow.health_score}/100 — "
                f"{cashflow.health_level.value}"
                + (f" — déficit dans {cashflow.days_to_zero}j." if cashflow.days_to_zero else ".")
            )
        parts.append(f"Indice GeoRisk {city} : {geo_index:.0f}/100.")
        parts.append(
            f"Probabilités estimées → Fraude : {p_fraud*100:.0f}% | "
            f"Détresse financière : {p_distress*100:.0f}% | "
            f"Normal : {p_normal*100:.0f}%."
        )
        return " ".join(parts)

    @staticmethod
    def _recommended_action(
        level: RiskLevel,
        primary: str,
        secondary: str,
        fraud: ScoreResult,
        cashflow: CashFlowResult | None,
    ) -> str:
        """
        Action recommandée contextuelle — C'est ici que Vigil IA diffère radicalement
        d'un système fraude seul : le même score fraude peut mener à des actions
        opposées selon le contexte PME.
        """
        if primary == "DETRESSE_FINANCIERE_PROBABLE" and secondary == "FRAUDE_SOCIALE_POSSIBLE":
            return (
                "PRIORITÉ PROTECTION CLIENT — Ne pas geler le compte sans vérification. "
                "Contacter le dirigeant par canal sûr dans les 2h pour évaluer la situation. "
                "Si détresse confirmée : orienter vers BDC / Investissement Québec. "
                "Si fraude confirmée : escalader au service fraude senior + FINTRAC si requis."
            )
        if primary == "FRAUDE_SOCIALE_POSSIBLE" and cashflow and cashflow.health_level == PMEHealthLevel.HEALTHY:
            return (
                f"{fraud.recommended_action} "
                "Note contextuelle Vigil : la PME est financièrement saine — "
                "le comportement atypique n'est pas expliqué par une détresse. "
                "L'hypothèse fraude est renforcée."
            )
        if primary == "DETRESSE_FINANCIERE_PME":
            cf_action = cashflow.recommended_action if cashflow else ""
            return (
                "Le comportement transactionnel s'explique probablement par la détresse financière. "
                f"{cf_action} Surveillance fraude maintenue mais action prioritaire : "
                "rendez-vous conseiller PME dans les 48h."
            )
        if level == RiskLevel.CRITICAL:
            return (
                "Score unifié critique. Combiner l'action fraude et l'action PME : "
                f"({fraud.recommended_action}) ET "
                f"({cashflow.recommended_action if cashflow else 'surveillance standard'})"
            )
        return fraud.recommended_action
