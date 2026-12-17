import os
import sys


def _obligatoire(nom: str) -> str:
    valeur = os.environ.get(nom, "").strip()
    if not valeur:
        print(f"Variable d'environnement manquante : {nom}", file=sys.stderr)
        raise SystemExit(1)
    return valeur


class Config:
    POSTGRES_USER = _obligatoire("POSTGRES_USER")
    POSTGRES_PASSWORD = _obligatoire("POSTGRES_PASSWORD")
    POSTGRES_DB = _obligatoire("POSTGRES_DB")
    POSTGRES_HOST = _obligatoire("POSTGRES_HOST")
    POSTGRES_PORT = int(_obligatoire("POSTGRES_PORT"))

    FICHIER_EVENEMENTS = os.environ.get(
        "FICHIER_EVENEMENTS",
        "/data/paiements_eservices_2026-11.jsonl",
    )
    DEBIT = int(os.environ.get("DEBIT", "5000"))
    TAILLE_LOT = int(os.environ.get("TAILLE_LOT", "500"))
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
