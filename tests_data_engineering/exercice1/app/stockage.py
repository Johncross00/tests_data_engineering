import sys
import time
from decimal import Decimal

import psycopg2
from psycopg2.extras import RealDictCursor, execute_values

from app.config import Config
from app.journal import ligne
from app.lecture import MarcheRef, UniteRef
from app.moteur import EtatReleve, Resultat

logger = None


def _log():
    global logger
    if logger is None:
        from app.journal import configurer

        logger = configurer()
    return logger


def connecter():
    derniere = None
    for essai in range(1, 16):
        try:
            connexion = psycopg2.connect(
                host=Config.POSTGRES_HOST,
                port=Config.POSTGRES_PORT,
                user=Config.POSTGRES_USER,
                password=Config.POSTGRES_PASSWORD,
                dbname=Config.POSTGRES_DB,
            )
            connexion.autocommit = False
            return connexion
        except psycopg2.OperationalError as exc:
            derniere = exc
            print(
                f"PostgreSQL pas encore joignable (tentative {essai}/15) : {exc}",
                file=sys.stderr,
            )
            time.sleep(2)
    print(f"PostgreSQL injoignable : {derniere}", file=sys.stderr)
    raise SystemExit(1)


def verifier_schema(connexion) -> None:
    with connexion.cursor() as cur:
        cur.execute(
            """
            SELECT to_regclass('core.releves') AS releves,
                   to_regclass('core.marches') AS marches,
                   to_regclass('core.unites_conversion') AS unites,
                   to_regclass('staging.ingestion_fichiers') AS journal,
                   to_regclass('staging.releves_bruts') AS bruts,
                   to_regclass('quarantaine.rejets') AS rejets
            """
        )
        ligne_schema = cur.fetchone()
    if any(valeur is None for valeur in ligne_schema):
        print(
            "Schéma incomplet. Supprimez le volume (docker compose down -v) puis relancez.",
            file=sys.stderr,
        )
        raise SystemExit(1)


def enregistrer_referentiels(connexion, marches: dict[str, MarcheRef], unites: list[UniteRef]) -> None:
    try:
        with connexion.cursor() as cur:
            execute_values(
                cur,
                """
                INSERT INTO core.marches (code_marche, nom_marche, prefecture, region)
                VALUES %s
                ON CONFLICT (code_marche) DO UPDATE SET
                    nom_marche = EXCLUDED.nom_marche,
                    prefecture = EXCLUDED.prefecture,
                    region = EXCLUDED.region
                """,
                [(m.code, m.nom, m.prefecture, m.region) for m in marches.values()],
            )
            execute_values(
                cur,
                """
                INSERT INTO core.unites_conversion
                    (produit, unite, quantite_equivalente, unite_reference)
                VALUES %s
                ON CONFLICT (produit, unite) DO UPDATE SET
                    quantite_equivalente = EXCLUDED.quantite_equivalente,
                    unite_reference = EXCLUDED.unite_reference
                """,
                [(u.produit, u.unite, u.quantite, u.reference) for u in unites],
            )
        connexion.commit()
    except Exception:
        connexion.rollback()
        raise


def fichier_deja_traite(connexion, empreinte: str) -> str | None:
    with connexion.cursor() as cur:
        cur.execute(
            """
            SELECT nom, horodatage
            FROM staging.ingestion_fichiers
            WHERE empreinte = %s AND statut = 'SUCCES'
            """,
            (empreinte,),
        )
        trouve = cur.fetchone()
    if trouve is None:
        return None
    return f"{trouve[0]} à {trouve[1]}"


def charger_etat(connexion) -> dict[str, EtatReleve]:
    with connexion.cursor() as cur:
        cur.execute(
            """
            SELECT releve_id, date_saisie, produit, annee, mois, prix_reference
            FROM core.releves
            """
        )
        etat = {}
        for identifiant, saisie, produit, annee, mois, prix in cur.fetchall():
            etat[identifiant] = EtatReleve(
                date_saisie=saisie,
                produit=produit,
                annee=annee,
                mois=mois,
                prix_reference=prix if isinstance(prix, Decimal) else Decimal(str(prix)),
            )
        return etat


def persister(connexion, nom: str, empreinte: str, resultat: Resultat, lignes_lues: int) -> None:
    try:
        with connexion.cursor() as cur:
            if resultat.staging:
                execute_values(
                    cur,
                    """
                    INSERT INTO staging.releves_bruts (
                        fichier_source, numero_ligne, releve_id, date_releve,
                        code_marche, produit, unite, prix, devise, enqueteur, date_saisie
                    ) VALUES %s
                    """,
                    [
                        (
                            row["fichier_source"], row["numero_ligne"], row["releve_id"],
                            row["date_releve"], row["code_marche"], row["produit"],
                            row["unite"], row["prix"], row["devise"], row["enqueteur"],
                            row["date_saisie"],
                        )
                        for row in resultat.staging
                    ],
                    page_size=500,
                )
            if resultat.lignes_core:
                execute_values(
                    cur,
                    """
                    INSERT INTO core.releves (
                        releve_id, date_releve, date_saisie, code_marche, produit,
                        unite_origine, prix_original, devise_originale, prix_xof,
                        prix_reference, enqueteur, annee, mois, semaine_iso, region,
                        fichier_source
                    ) VALUES %s
                    ON CONFLICT (releve_id) DO UPDATE SET
                        date_releve = EXCLUDED.date_releve,
                        date_saisie = EXCLUDED.date_saisie,
                        code_marche = EXCLUDED.code_marche,
                        produit = EXCLUDED.produit,
                        unite_origine = EXCLUDED.unite_origine,
                        prix_original = EXCLUDED.prix_original,
                        devise_originale = EXCLUDED.devise_originale,
                        prix_xof = EXCLUDED.prix_xof,
                        prix_reference = EXCLUDED.prix_reference,
                        enqueteur = EXCLUDED.enqueteur,
                        annee = EXCLUDED.annee,
                        mois = EXCLUDED.mois,
                        semaine_iso = EXCLUDED.semaine_iso,
                        region = EXCLUDED.region,
                        fichier_source = EXCLUDED.fichier_source,
                        date_chargement = NOW()
                    WHERE core.releves.date_saisie IS NULL
                       OR (
                            EXCLUDED.date_saisie IS NOT NULL
                            AND EXCLUDED.date_saisie > core.releves.date_saisie
                       )
                    """,
                    [
                        (
                            row["releve_id"], row["date_releve"], row["date_saisie"],
                            row["code_marche"], row["produit"], row["unite_origine"],
                            row["prix_original"], row["devise_originale"], row["prix_xof"],
                            row["prix_reference"], row["enqueteur"], row["annee"],
                            row["mois"], row["semaine_iso"], row["region"],
                            row["fichier_source"],
                        )
                        for row in resultat.lignes_core
                    ],
                    page_size=500,
                )
            if resultat.rejets:
                execute_values(
                    cur,
                    """
                    INSERT INTO quarantaine.rejets (
                        fichier_source, numero_ligne, ligne_brute, releve_id, motif
                    ) VALUES %s
                    """,
                    [
                        (
                            row["fichier_source"], row["numero_ligne"], row["ligne_brute"],
                            row["releve_id"], row["motif"],
                        )
                        for row in resultat.rejets
                    ],
                    page_size=500,
                )
            cur.execute(
                """
                INSERT INTO staging.ingestion_fichiers (
                    nom, empreinte, lignes_lues, lignes_acceptees, lignes_rejetees,
                    doublons_ecartes, versions_corrigees, lignes_inserees,
                    lignes_mises_a_jour, statut
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'SUCCES')
                """,
                (
                    nom, empreinte, lignes_lues, resultat.lignes_acceptees,
                    resultat.lignes_rejetees, resultat.doublons_exacts,
                    resultat.versions_corrigees, resultat.lignes_inserees,
                    resultat.lignes_mises_a_jour,
                ),
            )
        connexion.commit()
    except Exception:
        connexion.rollback()
        raise


def afficher_controles(connexion) -> None:
    log = _log()
    with connexion.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT nom, lignes_lues, doublons_ecartes, versions_corrigees,
                   lignes_acceptees, lignes_rejetees, lignes_inserees,
                   lignes_mises_a_jour, statut
            FROM staging.ingestion_fichiers
            ORDER BY horodatage, nom
            """
        )
        for row in cur.fetchall():
            ligne(log, "info", "journal", **{cle: row[cle] for cle in row})

        cur.execute(
            """
            SELECT fichier_source, motif, COUNT(*) AS nb
            FROM quarantaine.rejets
            GROUP BY fichier_source, motif
            ORDER BY fichier_source, motif
            """
        )
        for row in cur.fetchall():
            ligne(log, "info", "rejets", **row)

        cur.execute("SELECT COUNT(*) AS nb FROM core.releves")
        ligne(log, "info", "releves_valides", nb=cur.fetchone()["nb"])

        cur.execute(
            """
            SELECT mois,
                   ROUND(
                       (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY prix_reference))::numeric,
                       2
                   ) AS prix_median,
                   COUNT(*) AS nb
            FROM core.releves
            WHERE produit = 'Maïs'
            GROUP BY mois
            ORDER BY mois
            """
        )
        for row in cur.fetchall():
            ligne(log, "info", "mais_median_national", **row)
