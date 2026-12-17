import logging
import sys


def configurer(niveau: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("paiements")
    logger.setLevel(getattr(logging, niveau.upper(), logging.INFO))
    logger.propagate = False
    if logger.handlers:
        return logger
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        "%Y-%m-%d %H:%M:%S",
    ))
    logger.addHandler(handler)
    return logger


def ligne(logger: logging.Logger, niveau: str, message: str, **champs) -> None:
    if champs:
        message = message + " | " + " ".join(f"{cle}={valeur}" for cle, valeur in champs.items())
    getattr(logger, niveau.lower())(message)
