import sys
from pathlib import Path

from app.config import Config
from app.journal import configurer, ligne
from app.lecture import charger_referentiels, lire_releves
from app.moteur import indexer_unites, traiter
from app.stockage import (
    afficher_controles,
    charger_etat,
    connecter,
    enregistrer_referentiels,
    fichier_deja_traite,
    persister,
    verifier_schema,
)


def lister_inbox(dossier: Path) -> list[Path]:
    if not dossier.exists():
        print(f"Dossier inbox introuvable : {dossier}", file=sys.stderr)
        raise SystemExit(1)
    return sorted(chemin for chemin in dossier.glob("*.csv") if chemin.is_file())


def main() -> None:
    log = configurer()
    ligne(log, "info", "demarrage", inbox=Config.INBOX_DIR, date_reference=Config.DATE_REFERENCE)

    connexion = connecter()
    try:
        verifier_schema(connexion)
        marches, unites = charger_referentiels(Config.DATA_DIR)
        table_unites, produits_volume = indexer_unites(unites)
        enregistrer_referentiels(connexion, marches, unites)
        ligne(log, "info", "referentiels", marches=len(marches), unites=len(unites))

        etat = charger_etat(connexion)
        fichiers = lister_inbox(Config.INBOX_DIR)
        if not fichiers:
            ligne(log, "warning", "inbox vide, rien à charger")
            return

        for chemin in fichiers:
            fichier = lire_releves(chemin)
            deja = fichier_deja_traite(connexion, fichier.empreinte)
            if deja:
                ligne(
                    log, "info", "fichier ignore, empreinte deja chargee",
                    fichier=chemin.name, empreinte=fichier.empreinte, connu=deja,
                )
                continue

            ligne(
                log, "info", "lecture",
                fichier=chemin.name, encodage=fichier.encodage,
                separateur=repr(fichier.separateur), lignes=len(fichier.lignes),
                empreinte=fichier.empreinte,
            )
            resultat = traiter(
                nom_fichier=chemin.name,
                lignes=fichier.lignes,
                marches=marches,
                table_unites=table_unites,
                produits_volume=produits_volume,
                etat=etat,
                date_reference=Config.DATE_REFERENCE,
                taux_eur=Config.TAUX_EUR_XOF,
                seuil=Config.SEUIL_ABERRANT,
                min_observations=Config.MIN_OBSERVATIONS_ABERRANT,
            )
            persister(connexion, chemin.name, fichier.empreinte, resultat, len(fichier.lignes))
            etat.update(resultat.nouvel_etat)
            ligne(
                log, "info", "fichier charge",
                fichier=chemin.name,
                lignes_lues=len(fichier.lignes),
                doublons_ecartes=resultat.doublons_exacts,
                versions_corrigees=resultat.versions_corrigees,
                lignes_acceptees=resultat.lignes_acceptees,
                lignes_rejetees=resultat.lignes_rejetees,
                lignes_inserees=resultat.lignes_inserees,
                lignes_mises_a_jour=resultat.lignes_mises_a_jour,
                rejets=resultat.rejets_par_motif,
            )
            afficher_controles(connexion)

        ligne(log, "info", "pipeline termine")
    except SystemExit:
        raise
    except Exception as exc:
        log.exception("Echec du pipeline : %s", exc)
        raise SystemExit(1)
    finally:
        connexion.close()


if __name__ == "__main__":
    main()
