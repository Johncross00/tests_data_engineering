import logging
import sys

from app.config import Config


def configurer() -> logging.Logger:
    Config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ingestion")
    logger.setLevel(getattr(logging, Config.LOG_LEVEL, logging.INFO))
    logger.propagate = False
    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    fichier = logging.FileHandler(Config.LOGS_DIR / "ingestion.log", encoding="utf-8")
    fichier.setFormatter(formatter)
    logger.addHandler(console)
    logger.addHandler(fichier)
    return logger


def ligne(logger: logging.Logger, niveau: str, message: str, **champs) -> None:
    texte = message
    if champs:
        details = " ".join(f"{cle}={valeur}" for cle, valeur in champs.items())
        texte = f"{message} | {details}"
    getattr(logger, niveau.lower())(texte)
