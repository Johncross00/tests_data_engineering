from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from app.lecture import charger_referentiels, lire_releves
from app.moteur import indexer_unites, traiter

ROOT = Path(__file__).resolve().parents[1]
DATE_REFERENCE = date(2026, 12, 31)
TAUX = Decimal("655.957")
FICHIERS = [
    "releves_prix_2026-10.csv",
    "releves_prix_2026-11.csv",
    "releves_prix_2026-12.csv",
]


def _mediane(valeurs):
    ordre = sorted(valeurs)
    milieu = len(ordre) // 2
    if len(ordre) % 2 == 1:
        return ordre[milieu]
    return (ordre[milieu - 1] + ordre[milieu]) / 2


def _enchainer():
    marches, unites = charger_referentiels(ROOT / "data")
    table, volumes = indexer_unites(unites)
    etat = {}
    resultats = []
    lectures = []
    for nom in FICHIERS:
        fichier = lire_releves(ROOT / "inbox" / nom)
        lectures.append(fichier)
        resultat = traiter(
            nom_fichier=nom,
            lignes=fichier.lignes,
            marches=marches,
            table_unites=table,
            produits_volume=volumes,
            etat=etat,
            date_reference=DATE_REFERENCE,
            taux_eur=TAUX,
            seuil=Decimal("3"),
            min_observations=5,
        )
        etat.update(resultat.nouvel_etat)
        resultats.append(resultat)
    return lectures, resultats, etat, len(marches), len(unites)


def test_lecture_heterogene():
    lectures, _, _, nb_marches, nb_unites = _enchainer()
    assert nb_marches == 30
    assert nb_unites == 12
    assert [(f.encodage, f.separateur, len(f.lignes)) for f in lectures] == [
        ("utf-8", ",", 1284),
        ("utf-8-sig", ",", 1230),
        ("cp1252", ";", 694),
    ]
    assert lectures[0].empreinte == lire_releves(ROOT / "inbox" / FICHIERS[0]).empreinte


def test_chiffres_de_controle(capsys):
    _, resultats, etat, _, _ = _enchainer()
    attendu = [
        (1284, 18, 15, 1222, 29, 1222, 0),
        (1230, 18, 0, 1172, 40, 1172, 0),
        (694, 9, 60, 666, 19, 606, 60),
    ]
    for resultat, (lues, doublons, versions, acceptees, rejetees, inserees, maj) in zip(resultats, attendu):
        assert resultat.doublons_exacts == doublons
        assert resultat.versions_corrigees == versions
        assert resultat.lignes_acceptees == acceptees
        assert resultat.lignes_rejetees == rejetees
        assert resultat.lignes_inserees == inserees
        assert resultat.lignes_mises_a_jour == maj
        assert resultat.ignorees == 0
        assert (
            lues
            == resultat.doublons_exacts
            + resultat.versions_intra
            + resultat.ignorees
            + resultat.lignes_acceptees
            + resultat.lignes_rejetees
        )
        print(resultat.rejets_par_motif)

    assert sum(r.lignes_mises_a_jour for r in resultats) == 60
    assert sum(r.doublons_exacts for r in resultats) == 45
    assert sum(r.versions_corrigees for r in resultats) == 75
    assert len(etat) == 3000

    motifs = {}
    for resultat in resultats:
        for motif, nb in resultat.rejets_par_motif.items():
            motifs[motif] = motifs.get(motif, 0) + nb
    print("GLOBAL", motifs)
    assert motifs == {
        "date_invalide": 17,
        "date_absente": 1,
        "date_future": 7,
        "marche_absent": 17,
        "produit_hors_perimetre": 8,
        "unite_non_convertible": 4,
        "prix_absent": 5,
        "prix_non_numerique": 6,
        "prix_nul": 7,
        "prix_negatif": 2,
        "prix_aberrant": 14,
    }
    assert sum(motifs.values()) == 88

    par_mois = {10: [], 11: [], 12: []}
    for connu in etat.values():
        if connu.produit == "Maïs":
            par_mois[connu.mois].append(connu.prix_reference)
    medians = {}
    for mois, valeurs in par_mois.items():
        medians[mois] = _mediane(valeurs).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert medians == {
        10: Decimal("238.00"),
        11: Decimal("222.05"),
        12: Decimal("216.00"),
    }


def test_second_passage_ne_cree_pas_de_nouvelles_lignes():
    _, premiers, etat, _, _ = _enchainer()
    marches, unites = charger_referentiels(ROOT / "data")
    table, volumes = indexer_unites(unites)
    for nom, premier in zip(FICHIERS, premiers):
        fichier = lire_releves(ROOT / "inbox" / nom)
        second = traiter(
            nom_fichier=nom,
            lignes=fichier.lignes,
            marches=marches,
            table_unites=table,
            produits_volume=volumes,
            etat=etat,
            date_reference=DATE_REFERENCE,
            taux_eur=TAUX,
            seuil=Decimal("3"),
            min_observations=5,
        )
        assert second.lignes_acceptees == 0
        assert second.lignes_inserees == 0
        assert second.lignes_mises_a_jour == 0
        assert second.ignorees == premier.lignes_acceptees
        assert second.lignes_rejetees == premier.lignes_rejetees
