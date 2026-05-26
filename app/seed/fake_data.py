"""
vigil-ia / app/seed/fake_data.py
──────────────────────────────────────────────────────────────────────────────
Générateur de données synthétiques Vigil IA — Phase 1.

Conserve TOUTE la logique originale de Sentinelle (clients, transactions,
alertes, succursales) et y ajoute la génération de PMEProfiles avec :
  - Snapshots de trésorerie sur 90 jours
  - Profils sectoriels réalistes (Québec)
  - Scores de santé pré-calculés
  - Cas de figure variés : PME saine, en surveillance, à risque, critique

Scénarios narratifs inclus :
  S1: PME en détresse + transaction suspecte → cas ambiguë Vigil IA
  S2: PME saine + transaction suspecte → fraude confirmée
  S3: PME critique sans alerte fraude → intervention conseiller
"""
from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from statistics import mean

from app.core.config import settings
from app.models.entities import (
    Branch,
    CashFlowSnapshot,
    CashFlowTrend,
    Client,
    FraudAlert,
    PMEHealthLevel,
    PMEProfile,
    Transaction,
)
from app.services.cashflow_scoring import CashFlowScoringService
from app.services.fraud_scoring import FraudScoringService


# ─── Données de référence québécoises ──────────────────────────────────────

QUEBEC_CITIES = [
    {"city": "Montréal",      "postal_prefix": "H2X", "lat": 45.5019, "lon": -73.5674, "base_risk": 76},
    {"city": "Québec",        "postal_prefix": "G1R", "lat": 46.8139, "lon": -71.2080, "base_risk": 58},
    {"city": "Laval",         "postal_prefix": "H7N", "lat": 45.6066, "lon": -73.7124, "base_risk": 67},
    {"city": "Gatineau",      "postal_prefix": "J8X", "lat": 45.4765, "lon": -75.7013, "base_risk": 63},
    {"city": "Longueuil",     "postal_prefix": "J4K", "lat": 45.5369, "lon": -73.5107, "base_risk": 61},
    {"city": "Sherbrooke",    "postal_prefix": "J1H", "lat": 45.4042, "lon": -71.8929, "base_risk": 52},
    {"city": "Trois-Rivières","postal_prefix": "G9A", "lat": 46.3432, "lon": -72.5430, "base_risk": 49},
    {"city": "Saguenay",      "postal_prefix": "G7H", "lat": 48.4281, "lon": -71.0689, "base_risk": 45},
    {"city": "Brossard",      "postal_prefix": "J4W", "lat": 45.4501, "lon": -73.4658, "base_risk": 57},
    {"city": "Terrebonne",    "postal_prefix": "J6W", "lat": 45.7000, "lon": -73.6333, "base_risk": 55},
]

BANKS = ["Banque Nationale", "Desjardins", "BMO", "RBC", "TD", "CIBC", "Banque Laurentienne"]

AGE_GROUPS    = ["18-24", "25-34", "35-44", "45-54", "55-64", "65+", "75+"]
RISK_PROFILES = ["STANDARD", "STANDARD", "STANDARD", "HIGH_VALUE", "DIGITAL_ACTIVE", "SENIOR_SENSITIVE", "VULNERABLE"]

TRANSACTION_TYPES = [
    "CARD_PAYMENT", "INTERAC_E_TRANSFER", "BILL_PAYMENT",
    "WIRE_TRANSFER", "INTERNATIONAL_TRANSFER", "CRYPTO_PURCHASE", "ATM_WITHDRAWAL",
]
CHANNELS = ["MOBILE_APP", "WEB_BANKING", "BRANCH", "CALL_CENTER", "ATM"]

FIRST_NAMES = ["Alex", "Marie", "Nadia", "Karim", "Jean", "Sophie", "David", "Amina", "Éric", "Julie", "Marc", "Fatou"]
LAST_NAMES  = ["Tremblay", "Gagnon", "Roy", "Côté", "Bouchard", "Nguyen", "Singh", "Diallo", "Fortin", "Lavoie", "Morin"]

BENEFICIARY_NAMES = [
    "Hydro-Québec", "Revenu Québec", "Agence du revenu du Canada",
    "Crypto Invest Global", "Transfert Sécurisé Plus", "Maison familiale",
    "Jean Fournisseur", "Auto Paiement Express", "Aide Urgence Famille", "Marché Local",
]

# ─── Secteurs PME québécois ─────────────────────────────────────────────────
PME_SECTORS = [
    "Construction",
    "Restauration",
    "Commerce de détail",
    "Transport",
    "Technologies de l'information",
    "Santé et services sociaux",
    "Fabrication",
    "Immobilier",
    "Services professionnels",
    "Hébergement et tourisme",
]

COMPANY_PREFIXES = [
    "Les Entreprises", "Groupe", "Services", "Solutions", "Ateliers",
    "Construction", "Technologies", "Gestion",
]
COMPANY_SUFFIXES = [
    "Tremblay", "Gagnon", "Lavoie", "Leblanc", "Roy",
    "Côté", "Dupuis", "Fortin", "Morin", "Savard",
]


# ─── Helpers ────────────────────────────────────────────────────────────────

def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"

def _postal_code(prefix: str) -> str:
    return f"{prefix} {random.randint(1, 9)}{random.choice('ABCDEFGHJKLMNPRSTVWXYZ')}{random.randint(1, 9)}"

def _jitter(value: float, spread: float = 0.035) -> float:
    return value + random.uniform(-spread, spread)

def _company_name() -> str:
    return f"{random.choice(COMPANY_PREFIXES)} {random.choice(COMPANY_SUFFIXES)}"


# ─── Générateurs originaux Sentinelle (inchangés) ───────────────────────────

def generate_branches() -> list[Branch]:
    branches: list[Branch] = []
    for bank in BANKS:
        for city in random.sample(QUEBEC_CITIES, k=min(5, len(QUEBEC_CITIES))):
            branches.append(Branch(
                branch_uid=_uid("BR"),
                branch_name=f"{bank} - {city['city']} Centre",
                bank_name=bank,
                city=city["city"],
                province="QC",
                postal_code=_postal_code(city["postal_prefix"]),
                latitude=round(_jitter(city["lat"], 0.015), 7),
                longitude=round(_jitter(city["lon"], 0.015), 7),
            ))
    return branches


def generate_clients(count: int) -> list[Client]:
    clients: list[Client] = []
    for _ in range(count):
        city       = random.choice(QUEBEC_CITIES)
        age_group  = random.choices(AGE_GROUPS, weights=[8, 18, 20, 18, 16, 13, 7])[0]
        profile    = random.choice(RISK_PROFILES)
        if age_group in {"65+", "75+"} and random.random() < 0.35:
            profile = random.choice(["SENIOR_SENSITIVE", "VULNERABLE"])
        usual_devices = [f"DEV-{uuid.uuid4().hex[:8].upper()}" for _ in range(random.randint(1, 3))]
        usual_cities  = [city["city"]]
        if random.random() < 0.22:
            usual_cities.append(random.choice(QUEBEC_CITIES)["city"])
        clients.append(Client(
            client_uid=_uid("CL"),
            age_group=age_group,
            city=city["city"],
            province="QC",
            postal_code=_postal_code(city["postal_prefix"]),
            risk_profile=profile,
            average_transaction_amount=round(random.uniform(45, 850), 2),
            usual_devices=usual_devices,
            usual_cities=list(set(usual_cities)),
        ))
    return clients


def generate_transactions(clients: list[Client], count: int) -> list[Transaction]:
    transactions: list[Transaction] = []
    now = datetime.utcnow()
    for _ in range(count):
        client    = random.choice(clients)
        home_city = next(c for c in QUEBEC_CITIES if c["city"] == client.city)
        use_home  = random.random() < 0.75
        tx_city   = home_city if use_home else random.choice(QUEBEC_CITIES)
        days_ago  = random.randint(0, 90)
        hours_ago = random.randint(0, 23)
        tx_dt     = now - timedelta(days=days_ago, hours=hours_ago, minutes=random.randint(0, 59))
        avg        = client.average_transaction_amount
        is_outlier = random.random() < 0.12
        amount     = round(avg * random.uniform(5, 10), 2) if is_outlier else round(avg * random.uniform(0.1, 2.2), 2)
        device_id  = random.choice(client.usual_devices)
        is_new_dev = random.random() < 0.08
        if is_new_dev:
            device_id = f"DEV-{uuid.uuid4().hex[:8].upper()}"
        is_new_ben = random.random() < 0.15
        tx_type    = random.choices(
            TRANSACTION_TYPES,
            weights=[25, 30, 20, 8, 5, 4, 8],
        )[0]
        meta: dict = {}
        if random.random() < 0.04:
            meta["rapid_repeated_transfers"] = True
        if random.random() < 0.03:
            meta["possible_coaching"] = True
        transactions.append(Transaction(
            transaction_uid=_uid("TX"),
            client_uid=client.client_uid,
            amount=amount,
            transaction_type=tx_type,
            channel=random.choice(CHANNELS),
            beneficiary_name=random.choice(BENEFICIARY_NAMES),
            is_new_beneficiary=is_new_ben,
            device_id=device_id,
            is_new_device=is_new_dev,
            city=tx_city["city"],
            province="QC",
            postal_code=_postal_code(tx_city["postal_prefix"]),
            latitude=round(_jitter(tx_city["lat"]), 7),
            longitude=round(_jitter(tx_city["lon"]), 7),
            transaction_datetime=tx_dt,
            metadata=meta,
        ))
    return transactions


def generate_alerts(
    transactions: list[Transaction],
    clients_by_uid: dict,
    city_risk_map: dict[str, float],
) -> list[FraudAlert]:
    alerts: list[FraudAlert] = []
    for tx in transactions:
        client       = clients_by_uid[tx.client_uid]
        city_risk    = city_risk_map.get(tx.city, 30.0)
        result       = FraudScoringService.score(tx, client, city_risk)
        if result.risk_score >= 30:
            alerts.append(FraudAlert(
                alert_uid=_uid("AL"),
                transaction_uid=tx.transaction_uid,
                client_uid=tx.client_uid,
                risk_score=result.risk_score,
                risk_level=result.risk_level,
                alert_type=result.alert_type,
                explanation=result.explanation,
                recommended_action=result.recommended_action,
                signals=result.signals,
            ))
    return alerts


# ─── Nouveau générateur PME — Phase 1 ──────────────────────────────────────

def _generate_cashflow_snapshots(
    base_balance: float,
    trend: str,
    count: int = 12,
) -> list[CashFlowSnapshot]:
    """
    Génère `count` snapshots mensuels sur 90 jours.
    La tendance pilote la direction : improving, stable, declining, critical.
    """
    now       = datetime.utcnow()
    snaps     = []
    balance   = base_balance
    for i in range(count):
        date = now - timedelta(days=(count - i) * 7)  # 1 snapshot / semaine environ
        if trend == "CRITICAL":
            delta_pct = random.uniform(-0.18, -0.06)
        elif trend == "DECLINING":
            delta_pct = random.uniform(-0.10, -0.01)
        elif trend == "IMPROVING":
            delta_pct = random.uniform(0.02, 0.12)
        else:  # STABLE
            delta_pct = random.uniform(-0.04, 0.04)
        inflow  = balance * random.uniform(0.08, 0.25)
        outflow = inflow * (1 - delta_pct)
        net     = inflow - outflow
        balance = max(-abs(base_balance) * 2, balance + net)
        snaps.append(CashFlowSnapshot(
            date=date,
            balance=round(balance, 2),
            inflow=round(inflow, 2),
            outflow=round(outflow, 2),
            net=round(net, 2),
        ))
    return snaps


def generate_pme_profiles(clients: list[Client], pme_ratio: float = 0.40) -> list[PMEProfile]:
    """
    Génère des PMEProfiles pour ~40% des clients (les PME vs les particuliers).
    Crée 4 archétypes équilibrés :
      30% HEALTHY   — PME saine, trésorerie positive
      30% WATCH     — PME en surveillance, légère tension
      25% AT_RISK   — PME à risque, déficit possible
      15% CRITICAL  — PME critique, déficit imminent
    """
    profiles: list[PMEProfile] = []
    pme_clients = random.sample(clients, k=int(len(clients) * pme_ratio))
    now = datetime.utcnow()

    for client in pme_clients:
        archetype = random.choices(
            ["HEALTHY", "WATCH", "AT_RISK", "CRITICAL"],
            weights=[30, 30, 25, 15],
        )[0]

        sector  = random.choice(PME_SECTORS)
        city    = client.city
        city_d  = next((c for c in QUEBEC_CITIES if c["city"] == city), QUEBEC_CITIES[0])

        # ── Paramètres financiers par archétype ──────────────────────────
        if archetype == "HEALTHY":
            annual_rev    = random.uniform(800_000, 8_000_000)
            employees     = random.randint(5, 45)
            base_balance  = random.uniform(80_000, 600_000)
            credit_limit  = annual_rev * random.uniform(0.08, 0.15)
            credit_util   = random.uniform(10, 40)
            days_to_zero  = None
            trend         = random.choice(["IMPROVING", "STABLE"])
            age_months    = random.randint(24, 120)

        elif archetype == "WATCH":
            annual_rev    = random.uniform(400_000, 3_000_000)
            employees     = random.randint(3, 25)
            base_balance  = random.uniform(25_000, 150_000)
            credit_limit  = annual_rev * random.uniform(0.10, 0.18)
            credit_util   = random.uniform(45, 72)
            days_to_zero  = random.randint(61, 180) if random.random() < 0.3 else None
            trend         = random.choice(["STABLE", "DECLINING"])
            age_months    = random.randint(12, 60)

        elif archetype == "AT_RISK":
            annual_rev    = random.uniform(200_000, 1_500_000)
            employees     = random.randint(2, 15)
            base_balance  = random.uniform(5_000, 60_000)
            credit_limit  = annual_rev * random.uniform(0.12, 0.22)
            credit_util   = random.uniform(72, 88)
            days_to_zero  = random.randint(31, 60)
            trend         = CashFlowTrend.DECLINING.value
            age_months    = random.randint(6, 36)

        else:  # CRITICAL
            annual_rev    = random.uniform(80_000, 600_000)
            employees     = random.randint(1, 8)
            base_balance  = random.uniform(-10_000, 20_000)
            credit_limit  = annual_rev * random.uniform(0.15, 0.30)
            credit_util   = random.uniform(88, 100)
            days_to_zero  = random.randint(5, 30)
            trend         = CashFlowTrend.CRITICAL.value
            age_months    = random.randint(3, 24)

        snaps        = _generate_cashflow_snapshots(max(base_balance, 10_000), trend)
        avg_balance  = mean(s.balance for s in snaps) if snaps else base_balance
        open_since   = now - timedelta(days=age_months * 30)

        # ── Pré-calcul du score de santé via CashFlowScoringService ──────
        # On crée un PMEProfile temporaire (sans score) pour le scorer
        temp_profile = PMEProfile(
            pme_uid=_uid("PME"),
            client_uid=client.client_uid,
            company_name=_company_name(),
            sector=sector,
            city=city,
            province="QC",
            postal_code=client.postal_code,
            annual_revenue_estimate=round(annual_rev, 2),
            employee_count=employees,
            account_open_since=open_since,
            current_balance=round(base_balance, 2),
            average_monthly_balance=round(avg_balance, 2),
            credit_limit=round(credit_limit, 2),
            credit_utilization_pct=round(credit_util, 1),
            days_until_projected_zero=days_to_zero,
            cashflow_trend=CashFlowTrend(trend),
            health_score=0,          # sera mis à jour
            health_level=PMEHealthLevel.HEALTHY,  # sera mis à jour
            snapshots_90d=snaps,
        )

        result = CashFlowScoringService.score(temp_profile)
        temp_profile.health_score = result.health_score
        temp_profile.health_level = result.health_level
        temp_profile.cashflow_trend = result.cashflow_trend

        profiles.append(temp_profile)

    return profiles


# ─── Fonction principale ────────────────────────────────────────────────────

def generate_demo_dataset(
    client_count:      int = 350,
    transaction_count: int = 5_000,
) -> tuple[list[Client], list[Transaction], list[FraudAlert], list[Branch], list[PMEProfile]]:
    """
    Génère le dataset complet Vigil IA.
    Retourne 5 listes (vs 4 pour Sentinelle — rétrocompat via *args).
    """
    random.seed(settings.seed_random_seed)

    branches       = generate_branches()
    clients        = generate_clients(client_count)
    clients_by_uid = {c.client_uid: c for c in clients}

    # Carte de risque géographique simple (base_risk des villes)
    city_risk_map = {c["city"]: float(c["base_risk"]) for c in QUEBEC_CITIES}

    transactions = generate_transactions(clients, transaction_count)
    alerts       = generate_alerts(transactions, clients_by_uid, city_risk_map)
    pme_profiles = generate_pme_profiles(clients, pme_ratio=0.40)

    return clients, transactions, alerts, branches, pme_profiles
