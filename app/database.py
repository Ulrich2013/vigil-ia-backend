"""
vigil-ia / app/database.py
──────────────────────────────────────────────────────────────────────────────
Configuration SQLAlchemy — SQLite local.

Pourquoi SQLite et pas PostgreSQL ?
  • Zéro installation — intégré à Python depuis 2.5
  • Un seul fichier vigil_ia.db dans le dossier projet
  • Migration vers PostgreSQL (ou MySQL) : changer DATABASE_URL seule
  • Suffisant pour le MVP : 350 clients × 5 000 transactions < 50 Mo

Migration future vers PostgreSQL/PostGIS :
  export DATABASE_URL="postgresql+psycopg2://user:pass@localhost/vigil_ia"
  pip install psycopg2-binary
  → Toutes les requêtes fonctionnent sans modification.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# ── URL de connexion ────────────────────────────────────────────────────────
# SQLite par défaut ; substituable via variable d'environnement.
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./vigil_ia.db")

# ── Moteur SQLAlchemy ───────────────────────────────────────────────────────
_sqlite_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=_sqlite_args,
    echo=False,          # Mettre True pour voir le SQL généré dans les logs
    pool_pre_ping=True,  # Vérifie la connexion avant chaque utilisation
)

# Activer les clés étrangères pour SQLite (désactivées par défaut)
if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")   # Meilleures performances
        cursor.execute("PRAGMA synchronous=NORMAL")  # Bon compromis perf/sécurité
        cursor.close()

# ── Session factory ─────────────────────────────────────────────────────────
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,  # Les objets restent accessibles après commit
)

# ── Base déclarative ────────────────────────────────────────────────────────
class Base(DeclarativeBase):
    pass

# ── Context manager ─────────────────────────────────────────────────────────
@contextmanager
def get_session() -> Generator[Session, None, None]:
    """
    Utilisé partout dans le repository :
        with get_session() as session:
            session.add(obj)
    Commit automatique en sortie, rollback sur exception.
    """
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
