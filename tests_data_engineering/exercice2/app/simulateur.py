import time
from pathlib import Path

from psycopg2.extras import execute_values

from app.config import Config
from app.connexion import connecter
from app.journal import configurer, ligne


def main() -> None:
    logger = configurer(Config.LOG_LEVEL)
    chemin = Path(Config.FICHIER_EVENEMENTS)
    if not chemin.is_file():
        ligne(logger, "error", "fichier introuvable", chemin=chemin)
        raise SystemExit(1)

    lignes = chemin.read_text(encoding="utf-8").splitlines()
    debit = max(0, Config.DEBIT)
    taille = max(1, Config.TAILLE_LOT)
    source = str(chemin)
    conn = connecter(Config)
    try:
        _emettre(conn, logger, source, lignes, debit, taille)
    except Exception:
        conn.rollback()
        logger.exception("emission interrompue")
        raise SystemExit(1)
    finally:
        conn.close()


def _emettre(conn, logger, source: str, lignes: list[str], debit: int, taille: int) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT derniere_ligne FROM brut.progression WHERE source = %s",
            (source,),
        )
        row = cur.fetchone()
    conn.rollback()
    index = row[0] if row else 0
    total = len(lignes)
    if index >= total:
        ligne(logger, "info", "fichier deja emis", source=source, lignes=total)
        return
    if index:
        ligne(logger, "info", "reprise", source=source, depuis=index, restantes=total - index)

    debut = time.perf_counter()
    emis = 0
    while index < total:
        lot = lignes[index:index + taille]
        with conn.cursor() as cur:
            execute_values(
                cur,
                "INSERT INTO brut.messages (payload) VALUES %s",
                [(ligne_brute,) for ligne_brute in lot],
                page_size=len(lot),
            )
            index += len(lot)
            cur.execute(
                """
                INSERT INTO brut.progression (source, derniere_ligne)
                VALUES (%s, %s)
                ON CONFLICT (source) DO UPDATE
                    SET derniere_ligne = EXCLUDED.derniere_ligne
                """,
                (source, index),
            )
        conn.commit()
        emis += len(lot)
        if debit:
            reste = emis / debit - (time.perf_counter() - debut)
            if reste > 0:
                time.sleep(reste)
        ligne(logger, "info", "emission", lignes=index, total=total)

    with conn.cursor() as cur:
        cur.execute(
            "UPDATE brut.progression SET terminee_le = now() WHERE source = %s",
            (source,),
        )
    conn.commit()
    ligne(logger, "info", "emission terminee", lignes=total, debit=debit)


if __name__ == "__main__":
    main()
