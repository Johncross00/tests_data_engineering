from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from app.lecture import COLONNES_RELEVE, Ligne, MarcheRef, UniteRef
from app.normalisation import (
    code_marche,
    devise,
    parser_date,
    parser_date_saisie,
    parser_prix,
    produit_canonique,
    unite_canonique,
)

_QUATRE = Decimal("0.0001")


@dataclass(frozen=True)
class EtatReleve:
    date_saisie: datetime | None
    produit: str
    annee: int
    mois: int
    prix_reference: Decimal


@dataclass
class Resultat:
    doublons_exacts: int = 0
    versions_intra: int = 0
    ignorees: int = 0
    lignes_acceptees: int = 0
    lignes_rejetees: int = 0
    lignes_inserees: int = 0
    lignes_mises_a_jour: int = 0
    versions_corrigees: int = 0
    rejets_par_motif: dict[str, int] = field(default_factory=dict)
    lignes_core: list[dict] = field(default_factory=list)
    rejets: list[dict] = field(default_factory=list)
    staging: list[dict] = field(default_factory=list)
    nouvel_etat: dict[str, EtatReleve] = field(default_factory=dict)


def indexer_unites(unites: list[UniteRef]) -> tuple[dict[tuple[str, str], tuple[Decimal, str]], set[str]]:
    table = {
        (unite.produit, unite_canonique(unite.unite)): (unite.quantite, unite.reference)
        for unite in unites
    }
    volumes = {unite.produit for unite in unites if unite.produit != "*" and unite.reference == "l"}
    return table, volumes


def _arrondi(montant: Decimal) -> Decimal:
    return montant.quantize(_QUATRE, rounding=ROUND_HALF_UP)


def _mediane(valeurs: list[Decimal]) -> Decimal | None:
    if not valeurs:
        return None
    ordre = sorted(valeurs)
    milieu = len(ordre) // 2
    if len(ordre) % 2 == 1:
        return ordre[milieu]
    return (ordre[milieu - 1] + ordre[milieu]) / 2


def _plus_recente(nouvelle: datetime | None, ancienne: datetime | None) -> bool:
    if ancienne is None:
        return True
    if nouvelle is None:
        return False
    return nouvelle > ancienne


def _payload(ligne: Ligne) -> tuple[str, ...]:
    return tuple(ligne.champs.get(colonne) or "" for colonne in COLONNES_RELEVE)


def _retenir(lignes: list[Ligne]) -> tuple[list[Ligne], int, int]:
    groupes: dict[str, list[Ligne]] = defaultdict(list)
    sans_identifiant: list[Ligne] = []
    for ligne in lignes:
        identifiant = (ligne.champs.get("releve_id") or "").strip()
        if not identifiant:
            sans_identifiant.append(ligne)
        else:
            groupes[identifiant].append(ligne)

    exacts = 0
    intra = 0
    retenues = list(sans_identifiant)
    for groupe in groupes.values():
        uniques: list[Ligne] = []
        vus: set[tuple[str, ...]] = set()
        for ligne in groupe:
            signature = _payload(ligne)
            if signature in vus:
                exacts += 1
            else:
                vus.add(signature)
                uniques.append(ligne)
        uniques.sort(
            key=lambda ligne: (
                parser_date_saisie(ligne.champs.get("date_saisie")) or datetime.min,
                ligne.numero,
            )
        )
        retenues.append(uniques[-1])
        intra += len(uniques) - 1
    return retenues, exacts, intra


def _facteur(
    produit: str,
    unite: str | None,
    table: dict[tuple[str, str], tuple[Decimal, str]],
    produits_volume: set[str],
) -> tuple[Decimal, str] | None:
    if unite is None:
        return None
    direct = table.get((produit, unite))
    if direct is not None:
        return direct
    if produit not in produits_volume:
        return table.get(("*", unite))
    return None


def _staging(nom_fichier: str, ligne: Ligne) -> dict:
    return {
        "fichier_source": nom_fichier,
        "numero_ligne": ligne.numero,
        "releve_id": ligne.champs.get("releve_id") or "",
        "date_releve": ligne.champs.get("date_releve") or "",
        "code_marche": ligne.champs.get("code_marche") or "",
        "produit": ligne.champs.get("produit") or "",
        "unite": ligne.champs.get("unite") or "",
        "prix": ligne.champs.get("prix") or "",
        "devise": ligne.champs.get("devise") or "",
        "enqueteur": ligne.champs.get("enqueteur") or "",
        "date_saisie": ligne.champs.get("date_saisie") or "",
    }


def _rejet(nom_fichier: str, ligne: Ligne, motif: str) -> dict:
    identifiant = (ligne.champs.get("releve_id") or "").strip()
    return {
        "fichier_source": nom_fichier,
        "numero_ligne": ligne.numero,
        "ligne_brute": ligne.brute,
        "releve_id": identifiant or None,
        "motif": motif,
    }


def traiter(
    nom_fichier: str,
    lignes: list[Ligne],
    marches: dict[str, MarcheRef],
    table_unites: dict[tuple[str, str], tuple[Decimal, str]],
    produits_volume: set[str],
    etat: dict[str, EtatReleve],
    date_reference: date,
    taux_eur: Decimal,
    seuil: Decimal,
    min_observations: int,
) -> Resultat:
    resultat = Resultat(staging=[_staging(nom_fichier, ligne) for ligne in lignes])
    retenues, exacts, intra = _retenir(lignes)
    resultat.doublons_exacts = exacts
    resultat.versions_intra = intra

    prets: list[dict] = []
    motifs: Counter[str] = Counter()

    for ligne in retenues:
        identifiant = (ligne.champs.get("releve_id") or "").strip()
        saisie = parser_date_saisie(ligne.champs.get("date_saisie"))
        motif, prepare = _controler_ligne(
            ligne, identifiant, saisie, marches, table_unites, produits_volume, date_reference, taux_eur, nom_fichier
        )
        if motif:
            deja = etat.get(identifiant) if identifiant else None
            if deja is not None and not _plus_recente(saisie, deja.date_saisie):
                resultat.ignorees += 1
            else:
                motifs[motif] += 1
                resultat.rejets.append(_rejet(nom_fichier, ligne, motif))
            continue

        deja = etat.get(identifiant)
        if deja is not None and not _plus_recente(saisie, deja.date_saisie):
            resultat.ignorees += 1
            continue
        prets.append(prepare)

    pool: dict[tuple[str, int, int], list[Decimal]] = defaultdict(list)
    soumis = {ligne["releve_id"] for ligne in prets}
    for identifiant, connu in etat.items():
        if identifiant in soumis:
            continue
        pool[(connu.produit, connu.annee, connu.mois)].append(connu.prix_reference)
    for ligne in prets:
        pool[(ligne["produit"], ligne["annee"], ligne["mois"])].append(ligne["prix_reference"])
    medianes = {cle: _mediane(valeurs) for cle, valeurs in pool.items()}

    for ligne in prets:
        cle = (ligne["produit"], ligne["annee"], ligne["mois"])
        reference = medianes[cle]
        effectif = len(pool[cle])
        if _aberrant(ligne["prix_reference"], reference, effectif, seuil, min_observations):
            motifs["prix_aberrant"] += 1
            resultat.rejets.append(_rejet(nom_fichier, ligne["_ligne"], "prix_aberrant"))
            continue

        ancien = etat.get(ligne["releve_id"])
        if ancien is None:
            resultat.lignes_inserees += 1
        else:
            resultat.lignes_mises_a_jour += 1
        propre = {cle: valeur for cle, valeur in ligne.items() if cle != "_ligne"}
        resultat.lignes_core.append(propre)
        resultat.nouvel_etat[ligne["releve_id"]] = EtatReleve(
            date_saisie=ligne["date_saisie"],
            produit=ligne["produit"],
            annee=ligne["annee"],
            mois=ligne["mois"],
            prix_reference=ligne["prix_reference"],
        )

    resultat.lignes_acceptees = len(resultat.lignes_core)
    resultat.lignes_rejetees = len(resultat.rejets)
    resultat.versions_corrigees = resultat.versions_intra + resultat.lignes_mises_a_jour
    resultat.rejets_par_motif = dict(motifs)
    return resultat


def _aberrant(
    prix: Decimal,
    reference: Decimal | None,
    effectif: int,
    seuil: Decimal,
    min_observations: int,
) -> bool:
    if reference is None or effectif < min_observations or reference <= 0:
        return False
    return prix > seuil * reference or prix * seuil < reference


def _controler_ligne(
    ligne: Ligne,
    identifiant: str,
    saisie: datetime | None,
    marches: dict[str, MarcheRef],
    table_unites: dict[tuple[str, str], tuple[Decimal, str]],
    produits_volume: set[str],
    date_reference: date,
    taux_eur: Decimal,
    nom_fichier: str,
) -> tuple[str | None, dict | None]:
    if not identifiant:
        return "releve_id_absent", None

    motif_date, jour = parser_date(ligne.champs.get("date_releve"))
    if motif_date:
        return motif_date, None
    if jour > date_reference:
        return "date_future", None

    code = code_marche(ligne.champs.get("code_marche"))
    marche = marches.get(code) if code else None
    if marche is None:
        return "marche_absent", None

    produit = produit_canonique(ligne.champs.get("produit"))
    if produit is None:
        return "produit_hors_perimetre", None

    unite = unite_canonique(ligne.champs.get("unite"))
    conversion = _facteur(produit, unite, table_unites, produits_volume)
    if conversion is None:
        return "unite_non_convertible", None

    monnaie = devise(ligne.champs.get("devise"))
    if monnaie is None:
        return "devise_inconnue", None

    motif_prix, montant = parser_prix(ligne.champs.get("prix"))
    if motif_prix:
        return motif_prix, None

    quantite, _unite_ref = conversion
    prix_xof = montant * taux_eur if monnaie == "EUR" else montant
    return None, {
        "_ligne": ligne,
        "releve_id": identifiant,
        "date_releve": jour,
        "date_saisie": saisie,
        "code_marche": marche.code,
        "produit": produit,
        "unite_origine": unite,
        "prix_original": _arrondi(montant),
        "devise_originale": monnaie,
        "prix_xof": _arrondi(prix_xof),
        "prix_reference": _arrondi(prix_xof / quantite),
        "enqueteur": (ligne.champs.get("enqueteur") or "").strip() or None,
        "annee": jour.year,
        "mois": jour.month,
        "semaine_iso": jour.isocalendar().week,
        "region": marche.region,
        "fichier_source": nom_fichier,
    }
