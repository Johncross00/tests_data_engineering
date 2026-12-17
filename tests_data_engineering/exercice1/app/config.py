import os
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path


def _obligatoire(nom: str) -> str:
    valeur = os.environ.get(nom, "").strip()
    if not valeur:
        print(f"Variable d'environnement manquante : {nom}", file=sys.stderr)
        raise SystemExit(1)
    return valeur


def _decimal(nom: str, defaut: str) -> Decimal:
    brut = os.environ.get(nom, defaut).strip()
    try:
        return Decimal(brut)
    except Exception:
        print(f"Variable {nom} invalide : {brut}", file=sys.stderr)
        raise SystemExit(1)


def date_reference() -> date:
    brut = os.environ.get("DATE_REFERENCE", "").strip()
    if not brut:
        return date.today()
    try:
        return date.fromisoformat(brut)
    except ValueError:
        print(f"DATE_REFERENCE invalide : {brut} (attendu YYYY-MM-DD)", file=sys.stderr)
        raise SystemExit(1)


class Config:
    POSTGRES_USER = _obligatoire("POSTGRES_USER")
    POSTGRES_PASSWORD = _obligatoire("POSTGRES_PASSWORD")
    POSTGRES_DB = _obligatoire("POSTGRES_DB")
    POSTGRES_HOST = _obligatoire("POSTGRES_HOST")
    POSTGRES_PORT = int(_obligatoire("POSTGRES_PORT"))

    INBOX_DIR = Path(os.environ.get("INBOX_DIR", "/app/inbox"))
    DATA_DIR = Path(os.environ.get("DATA_DIR", "/app/data"))
    LOGS_DIR = Path(os.environ.get("LOGS_DIR", "/app/logs"))
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()

    TAUX_EUR_XOF = _decimal("EUR_TO_XOF_RATE", "655.957")
    SEUIL_ABERRANT = _decimal("SEUIL_PRIX_ABERRANT", "3")
    MIN_OBSERVATIONS_ABERRANT = int(os.environ.get("MIN_OBSERVATIONS_ABERRANT", "5"))
    DATE_REFERENCE = date_reference()
