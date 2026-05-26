from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.models.entities import Client, RiskLevel, Transaction


@dataclass(slots=True)
class ScoreResult:
    risk_score: int
    risk_level: RiskLevel
    alert_type: str
    explanation: str
    recommended_action: str
    signals: list[dict[str, Any]]


HIGH_RISK_TRANSACTION_TYPES = {
    "CRYPTO_PURCHASE",
    "INTERNATIONAL_TRANSFER",
    "WIRE_TRANSFER",
}

SOCIAL_FRAUD_HINTS = {
    "new_beneficiary",
    "amount_outlier",
    "new_device",
    "night_transaction",
    "high_risk_type",
    "vulnerable_profile",
}


class FraudScoringService:
    """Hybrid fraud scoring engine for the MVP.

    This first version intentionally uses explainable business rules instead of
    an opaque ML model. The goal is to produce a defensible decision-support
    score for a banking demo.
    """

    @staticmethod
    def _risk_level(score: int) -> RiskLevel:
        if score >= 80:
            return RiskLevel.CRITICAL
        if score >= 60:
            return RiskLevel.HIGH
        if score >= 30:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW

    @staticmethod
    def score(transaction: Transaction, client: Client, city_risk_index: float = 0.0) -> ScoreResult:
        signals: list[dict[str, Any]] = []
        score = 0

        def add_signal(code: str, label: str, points: int, detail: str) -> None:
            nonlocal score
            score += points
            signals.append({
                "code": code,
                "label": label,
                "points": points,
                "detail": detail,
            })

        if transaction.is_new_beneficiary:
            add_signal(
                "new_beneficiary",
                "Nouveau bénéficiaire",
                20,
                "Le bénéficiaire n’apparaît pas dans l’historique connu du client.",
            )

        avg = max(client.average_transaction_amount, 1)
        ratio = transaction.amount / avg
        if ratio >= 5:
            add_signal(
                "amount_outlier",
                "Montant très inhabituel",
                25,
                f"Le montant est {ratio:.1f} fois supérieur à la moyenne habituelle du client.",
            )
        elif ratio >= 3:
            add_signal(
                "amount_outlier_moderate",
                "Montant inhabituel",
                15,
                f"Le montant est {ratio:.1f} fois supérieur à la moyenne habituelle du client.",
            )

        if transaction.is_new_device:
            add_signal(
                "new_device",
                "Nouvel appareil",
                15,
                "La transaction provient d’un appareil qui n’est pas dans les appareils habituels du client.",
            )

        if transaction.city not in client.usual_cities:
            add_signal(
                "unusual_location",
                "Localisation inhabituelle",
                10,
                f"La transaction est associée à {transaction.city}, hors des villes habituelles du client.",
            )

        if transaction.province != "QC":
            add_signal(
                "outside_quebec",
                "Transaction hors Québec",
                15,
                "La transaction est associée à une province différente du Québec.",
            )

        if transaction.transaction_datetime.hour >= 23 or transaction.transaction_datetime.hour < 5:
            add_signal(
                "night_transaction",
                "Transaction de nuit",
                10,
                "La transaction a été réalisée entre 23 h et 5 h.",
            )

        if client.age_group in {"65+", "75+"} or client.risk_profile in {"SENIOR_SENSITIVE", "VULNERABLE"}:
            add_signal(
                "vulnerable_profile",
                "Profil à vigilance renforcée",
                10,
                "Le profil du client nécessite une vigilance accrue sans conclure automatiquement à une fraude.",
            )

        if transaction.transaction_type in HIGH_RISK_TRANSACTION_TYPES:
            add_signal(
                "high_risk_type",
                "Type de transfert à risque",
                20,
                f"Le type {transaction.transaction_type} est priorisé dans le MVP comme canal à risque.",
            )
        elif transaction.transaction_type == "INTERAC_E_TRANSFER":
            add_signal(
                "interac_transfer",
                "Virement Interac",
                10,
                "Les virements rapides vers de nouveaux bénéficiaires sont priorisés dans la surveillance.",
            )

        if transaction.metadata.get("rapid_repeated_transfers") is True:
            add_signal(
                "rapid_repeated_transfers",
                "Transferts répétés rapides",
                15,
                "Plusieurs transferts rapprochés sont détectés dans le comportement simulé.",
            )

        if transaction.metadata.get("possible_coaching") is True:
            add_signal(
                "possible_coaching",
                "Possible manipulation sociale",
                20,
                "Le scénario simulé indique une pression externe ou un accompagnement suspect.",
            )

        if city_risk_index >= 75:
            add_signal(
                "high_georisk_city",
                "Zone GeoRisk élevée",
                10,
                f"La ville présente un indice GeoRisk simulé élevé ({city_risk_index:.0f}/100).",
            )
        elif city_risk_index >= 55:
            add_signal(
                "medium_georisk_city",
                "Zone GeoRisk moyenne",
                5,
                f"La ville présente un indice GeoRisk simulé moyen ({city_risk_index:.0f}/100).",
            )

        score = min(score, 100)
        risk_level = FraudScoringService._risk_level(score)
        alert_type = FraudScoringService._alert_type(signals, transaction)
        explanation = FraudScoringService._build_explanation(score, risk_level, signals, transaction, client)
        recommended_action = FraudScoringService._recommended_action(risk_level, signals)

        return ScoreResult(
            risk_score=score,
            risk_level=risk_level,
            alert_type=alert_type,
            explanation=explanation,
            recommended_action=recommended_action,
            signals=signals,
        )

    @staticmethod
    def _alert_type(signals: list[dict[str, Any]], transaction: Transaction) -> str:
        codes = {s["code"] for s in signals}
        if "possible_coaching" in codes or len(codes.intersection(SOCIAL_FRAUD_HINTS)) >= 4:
            return "FRAUDE_SOCIALE_PROBABLE"
        if "high_risk_type" in codes and transaction.transaction_type == "CRYPTO_PURCHASE":
            return "FRAUDE_INVESTISSEMENT_CRYPTO"
        if "rapid_repeated_transfers" in codes:
            return "COMPORTEMENT_COMPTE_MULE"
        if "interac_transfer" in codes and "new_beneficiary" in codes:
            return "VIREMENT_INTERAC_SUSPECT"
        return "ANOMALIE_TRANSACTIONNELLE"

    @staticmethod
    def _build_explanation(
        score: int,
        risk_level: RiskLevel,
        signals: list[dict[str, Any]],
        transaction: Transaction,
        client: Client,
    ) -> str:
        if not signals:
            return "Aucune alerte significative détectée par les règles du MVP."

        primary = sorted(signals, key=lambda s: s["points"], reverse=True)[:4]
        reasons = "; ".join(f"{s['label']} ({s['points']} pts)" for s in primary)
        return (
            f"Niveau {risk_level.value} avec un score de {score}/100. "
            f"Transaction de {transaction.amount:,.2f} $ pour le client {client.client_uid}. "
            f"Principaux signaux : {reasons}."
        )

    @staticmethod
    def _recommended_action(risk_level: RiskLevel, signals: list[dict[str, Any]]) -> str:
        codes = {s["code"] for s in signals}
        if risk_level == RiskLevel.CRITICAL:
            return "Mettre la transaction en pause, contacter le client par canal sûr et escalader au niveau fraude senior."
        if risk_level == RiskLevel.HIGH:
            return "Demander une validation renforcée et ouvrir un dossier d’analyse fraude."
        if "vulnerable_profile" in codes or "possible_coaching" in codes:
            return "Effectuer une vérification humaine avec approche de protection du client vulnérable."
        if risk_level == RiskLevel.MEDIUM:
            return "Surveiller la transaction, vérifier le bénéficiaire et documenter le dossier."
        return "Aucune action immédiate; conserver la transaction dans le journal analytique."
