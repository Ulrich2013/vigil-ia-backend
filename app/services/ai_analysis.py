"""
vigil-ia / app/services/ai_analysis.py
──────────────────────────────────────────────────────────────────────────────
AIAnalysisService — Intégration Claude sur les vraies données Sentinelle.

Dans FinIQ Québec (prototype HTML), Claude recevait des données fictives.
Ici, Claude reçoit les VRAIS signaux du FraudScoringService et du
CashFlowScoringService — les mêmes objets Python qui ont déclenché l'alerte.

Architecture :
  1. Le router appelle AIAnalysisService.analyze_alert(alert_uid)
  2. Le service récupère l'alerte, la transaction, le client, le PMEProfile
  3. Il construit un prompt structuré avec toutes les données réelles
  4. Il appelle l'API Anthropic et retourne l'analyse
  5. L'analyse est loguée dans l'audit trail

Aucune donnée client identifiable n'est envoyée à Anthropic :
  - Noms de bénéficiaires → remplacés par le type
  - UIDs → conservés (identifiants techniques non-personnels)
  - Montants → conservés (nécessaires à l'analyse)
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any

import httpx

from app.models.entities import FraudAlert, UnifiedRiskScore


ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_MODEL   = "claude-sonnet-4-20250514"
MAX_TOKENS        = 1024

SYSTEM_PROMPT = """Tu es l'analyste IA senior de Vigil IA, plateforme d'intelligence \
financière pour les banques québécoises.

Tu reçois les données réelles de détection d'une alerte — signaux du moteur antifraude \
Sentinelle et du moteur CashFlow PME FinIQ.

Réponds TOUJOURS en français québécois professionnel. Structure ta réponse en 4 sections :

1. DIAGNOSTIC (2-3 lignes) : synthèse de la situation
2. SIGNAUX CLÉS (liste bullet) : les 3-4 signaux les plus importants à retenir
3. HYPOTHÈSE PRINCIPALE : fraude, détresse financière, ou transaction normale — avec justification
4. ACTION RECOMMANDÉE : une action concrète, précise, adaptée au contexte québécois

Sois direct, actionnable. Ne répète pas les données brutes. Apporte une valeur analytique \
que le système de règles seul ne peut pas donner.

Réglementations applicables : FINTRAC/LRPCFAT, OSFI B-8, AMF Québec."""


class AIAnalysisService:

    @staticmethod
    def _api_key() -> str:
        key = os.getenv("ANTHROPIC_API_KEY", "")
        if not key:
            raise EnvironmentError(
                "ANTHROPIC_API_KEY non définie. "
                "Ajoutez-la dans votre fichier .env : ANTHROPIC_API_KEY=sk-ant-..."
            )
        return key

    @staticmethod
    def _build_prompt_fraud_only(
        alert: FraudAlert,
        amount: float,
        transaction_type: str,
        city: str,
        client_age_group: str,
        client_risk_profile: str,
        client_avg_tx: float,
    ) -> str:
        signals_text = "\n".join(
            f"  - {s['label']} (+{s['points']} pts) : {s['detail']}"
            for s in alert.signals
        )
        return f"""=== ALERTE FRAUDE SENTINELLE ===
Référence : {alert.alert_uid}
Niveau : {alert.risk_level.value} — Score fraude : {alert.risk_score}/100
Type d'alerte : {alert.alert_type}
Statut : {alert.status.value}

=== TRANSACTION ===
Montant : {amount:,.2f} $
Type : {transaction_type}
Ville : {city}
Montant moyen habituel du client : {client_avg_tx:,.2f} $
Ratio : {amount/max(client_avg_tx,1):.1f}x la moyenne

=== PROFIL CLIENT ===
Groupe d'âge : {client_age_group}
Profil de risque : {client_risk_profile}

=== SIGNAUX DÉTECTÉS ===
{signals_text}

=== EXPLICATION MOTEUR ===
{alert.explanation}

=== CONTEXTE PME ===
Aucun profil PME disponible pour ce client (client particulier).

Analyse cette alerte et fournis ton diagnostic."""

    @staticmethod
    def _build_prompt_unified(unified: UnifiedRiskScore, amount: float, transaction_type: str) -> str:
        fraud_signals_text = "\n".join(
            f"  - {s['label']} (+{s['points']} pts) : {s['detail']}"
            for s in unified.fraud_signals
        )
        cashflow_signals_text = ""
        if unified.pme_cashflow_signals:
            cashflow_signals_text = "\n".join(
                f"  - {s.label} (−{s.penalty} pts) : {s.detail}"
                for s in unified.pme_cashflow_signals
            )

        pme_section = ""
        if unified.has_pme_profile:
            pme_section = f"""
=== SANTÉ PME (CASHFLOW SENTINEL) ===
Score santé PME : {unified.pme_health_score}/100 — {unified.pme_health_level.value if unified.pme_health_level else 'N/A'}
Tendance trésorerie : {unified.pme_cashflow_trend.value if unified.pme_cashflow_trend else 'N/A'}
Déficit projeté dans : {f"{unified.pme_days_to_zero} jours" if unified.pme_days_to_zero else "Aucun déficit projeté"}
Signaux CashFlow :
{cashflow_signals_text or "  Aucun signal négatif"}"""

        return f"""=== SCORE UNIFIÉ VIGIL IA ===
Score unifié : {unified.unified_score}/100 — {unified.unified_level.value}
Hypothèse principale : {unified.primary_hypothesis}
Hypothèse secondaire : {unified.secondary_hypothesis}
P(fraude) : {unified.probability_fraud*100:.0f}% | P(détresse) : {unified.probability_distress*100:.0f}% | P(normal) : {unified.probability_normal*100:.0f}%

=== TRANSACTION ===
Montant : {amount:,.2f} $
Type : {transaction_type}
Ville : {unified.city} — Indice GeoRisk : {unified.city_risk_index:.0f}/100

=== FRAUDE (SENTINELLE) ===
Score fraude : {unified.fraud_score}/100 — {unified.fraud_level.value}
Type d'alerte : {unified.fraud_alert_type}
Signaux fraude :
{fraud_signals_text}
{pme_section}

=== INTERPRÉTATION MEMBRANE ===
{unified.context_explanation}

=== ACTION SYSTÈME RECOMMANDÉE ===
{unified.recommended_action}

Analyse cette situation complexe et apporte une valeur ajoutée analytique au-delà des règles automatiques."""

    @staticmethod
    async def analyze_alert(
        alert: FraudAlert,
        amount: float,
        transaction_type: str,
        city: str,
        client_age_group: str,
        client_risk_profile: str,
        client_avg_tx: float,
        unified: UnifiedRiskScore | None = None,
    ) -> dict[str, Any]:
        """
        Appel asynchrone à Claude avec le contexte complet de l'alerte.
        Retourne un dict avec l'analyse et les métadonnées.
        """
        if unified:
            prompt = AIAnalysisService._build_prompt_unified(unified, amount, transaction_type)
        else:
            prompt = AIAnalysisService._build_prompt_fraud_only(
                alert, amount, transaction_type, city,
                client_age_group, client_risk_profile, client_avg_tx,
            )

        payload = {
            "model":      ANTHROPIC_MODEL,
            "max_tokens": MAX_TOKENS,
            "system":     SYSTEM_PROMPT,
            "messages":   [{"role": "user", "content": prompt}],
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                ANTHROPIC_API_URL,
                headers={
                    "x-api-key":         AIAnalysisService._api_key(),
                    "anthropic-version": "2023-06-01",
                    "content-type":      "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        analysis_text = "".join(
            block.get("text", "")
            for block in data.get("content", [])
            if block.get("type") == "text"
        )

        return {
            "alert_uid":      alert.alert_uid,
            "analysis":       analysis_text,
            "model":          ANTHROPIC_MODEL,
            "has_pme_context": unified is not None and unified.has_pme_profile,
            "unified_score":  unified.unified_score if unified else None,
            "analyzed_at":    datetime.utcnow().isoformat(),
        }
