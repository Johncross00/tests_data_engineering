import signal
import time
from datetime import datetime, timezone

import psycopg2
from psycopg2.extras import execute_values

from app.canonique import parser_ligne
from app.config import Config
from app.connexion import connecter
from app.journal import configurer, ligne

_CHAMPS = (
    "transaction_id",
    "type",
    "horodatage",
    "montant_xof",
    "service_code",
    "canal",
    "region",
    "motif_echec",
    "schema_version",
)


def main() -> None:
    logger = configurer(Config.LOG_LEVEL)
    arret = False

    def demander_arret(signum, frame):
        nonlocal arret
        arret = True

    signal.signal(signal.SIGTERM, demander_arret)
    signal.signal(signal.SIGINT, demander_arret)

    conn = connecter(Config)
    taille = max(1, Config.TAILLE_LOT)
    en_attente = False
    ligne(logger, "info", "traitement demarre", taille_lot=taille)
    try:
        while not arret:
            try:
                compte = _traiter_lot(conn, logger, taille)
            except psycopg2.Error:
                conn.rollback()
                logger.exception("lot annule")
                raise SystemExit(1)
            if compte == 0:
                if not en_attente:
                    ligne(logger, "info", "file vide, en attente")
                    en_attente = True
                for _ in range(4):
                    if arret:
                        break
                    time.sleep(0.25)
            else:
                en_attente = False
    finally:
        conn.close()
    ligne(logger, "info", "traitement arrete")


def _traiter_lot(conn, logger, taille: int) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, payload
            FROM brut.messages
            WHERE traite_le IS NULL
            ORDER BY id
            LIMIT %s
            FOR UPDATE SKIP LOCKED
            """,
            (taille,),
        )
        messages = cur.fetchall()
        if not messages:
            conn.rollback()
            return 0

        parses = []
        rejets = []
        for message_id, payload in messages:
            evenement, motif = parser_ligne(payload)
            if motif:
                rejets.append((message_id, motif))
            else:
                parses.append((message_id, evenement))

        identifiants = list({ev["event_id"] for _, ev in parses})
        connus: dict[str, tuple] = {}
        if identifiants:
            cur.execute(
                """
                SELECT event_id, transaction_id, type, horodatage, montant_xof,
                       service_code, canal, region, motif_echec, schema_version
                FROM core.evenements
                WHERE event_id = ANY(%s)
                """,
                (identifiants,),
            )
            for row in cur.fetchall():
                connus[row[0]] = _cle_base(row)

        nouveaux = []
        doublons = []
        vus: dict[str, tuple] = {}
        for message_id, evenement in parses:
            cle = _cle(evenement)
            deja = vus.get(evenement["event_id"])
            if deja is None:
                deja = connus.get(evenement["event_id"])
            if deja is not None:
                doublons.append((message_id, evenement["event_id"], deja == cle))
                continue
            vus[evenement["event_id"]] = cle
            nouveaux.append((
                evenement["event_id"],
                evenement["transaction_id"],
                evenement["type"],
                evenement["horodatage"],
                evenement["montant_xof"],
                evenement["service_code"],
                evenement["canal"],
                evenement["region"],
                evenement["motif_echec"],
                evenement["schema_version"],
                message_id,
            ))

        if nouveaux:
            execute_values(
                cur,
                """
                INSERT INTO core.evenements (
                    event_id, transaction_id, type, horodatage, montant_xof,
                    service_code, canal, region, motif_echec, schema_version,
                    message_id
                ) VALUES %s
                """,
                nouveaux,
                page_size=len(nouveaux),
            )
        if rejets:
            execute_values(
                cur,
                "INSERT INTO rejets.messages (message_id, motif) VALUES %s",
                rejets,
                page_size=len(rejets),
            )
        if doublons:
            execute_values(
                cur,
                "INSERT INTO core.doublons (message_id, event_id, identique) VALUES %s",
                doublons,
                page_size=len(doublons),
            )
        cur.execute(
            "UPDATE brut.messages SET traite_le = now() WHERE id = ANY(%s)",
            ([message_id for message_id, _ in messages],),
        )
    conn.commit()
    ligne(
        logger,
        "info",
        "lot traite",
        messages=len(messages),
        acceptes=len(nouveaux),
        rejets=len(rejets),
        doublons=len(doublons),
    )
    return len(messages)


def _cle(evenement: dict) -> tuple:
    return tuple(
        _normaliser(nom, evenement[nom])
        for nom in _CHAMPS
    )


def _cle_base(row: tuple) -> tuple:
    valeurs = {
        "transaction_id": row[1],
        "type": row[2],
        "horodatage": row[3],
        "montant_xof": int(row[4]),
        "service_code": row[5],
        "canal": row[6],
        "region": row[7],
        "motif_echec": row[8],
        "schema_version": int(row[9]),
    }
    return tuple(_normaliser(nom, valeurs[nom]) for nom in _CHAMPS)


def _normaliser(nom: str, valeur):
    if nom == "horodatage" and isinstance(valeur, datetime):
        if valeur.tzinfo is None:
            return valeur.replace(tzinfo=timezone.utc)
        return valeur.astimezone(timezone.utc)
    return valeur


if __name__ == "__main__":
    main()
