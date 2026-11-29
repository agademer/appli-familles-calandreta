"""Connexion à la base SQLite (un seul fichier : donnees/chivalet.db)."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import reglages


class Base(DeclarativeBase):
    pass


_moteur: Engine | None = None
_fabrique: sessionmaker[Session] | None = None


def moteur() -> Engine:
    global _moteur, _fabrique
    if _moteur is None:
        _moteur = create_engine(reglages().url_base, connect_args={"check_same_thread": False, "timeout": 15})

        @event.listens_for(_moteur, "connect")
        def _pragmas(conn, _):  # pragma: no cover - réglages SQLite
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

        _fabrique = sessionmaker(bind=_moteur, expire_on_commit=False)
    return _moteur


def nouvelle_session() -> Session:
    moteur()
    assert _fabrique is not None
    return _fabrique()


def get_db() -> Iterator[Session]:
    db = nouvelle_session()
    try:
        yield db
    except Exception:
        db.rollback()  # action refusée ou erreur : rien de ce qui n'est pas enregistré ne reste
        raise
    finally:
        db.close()


def reinitialiser_moteur() -> None:
    """Pour les tests : oublie la connexion (après un changement de dossier de données)."""
    global _moteur, _fabrique
    if _moteur is not None:
        _moteur.dispose()
    _moteur = None
    _fabrique = None
