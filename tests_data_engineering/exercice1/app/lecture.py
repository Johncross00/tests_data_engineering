import csv
import hashlib
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from app.normalisation import code_marche

COLONNES_RELEVE = [
    "releve_id",
    "date_releve",
    "code_marche",
    "produit",
    "unite",
    "prix",
    "devise",
    "enqueteur",
    "date_saisie",
]


@dataclass(frozen=True)
class Ligne:
    numero: int
    brute: str
    champs: dict[str, str]


@dataclass(frozen=True)
class FichierCsv:
    chemin: Path
    empreinte: str
    encodage: str
    separateur: str
    lignes: list[Ligne]


@dataclass(frozen=True)
class MarcheRef:
    code: str
    nom: str
    prefecture: str
    region: str
    code_normalise: str


@dataclass(frozen=True)
class UniteRef:
    produit: str
    unite: str
    quantite: Decimal
    reference: str


def decoder(contenu: bytes) -> tuple[str, str]:
    if contenu.startswith(b"\xef\xbb\xbf"):
        return contenu.decode("utf-8-sig"), "utf-8-sig"
    try:
        return contenu.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return contenu.decode("cp1252"), "cp1252"


def detecter_separateur(entete: str) -> str:
    candidats = [",", ";", "\t", "|"]
    meilleur = max(candidats, key=entete.count)
    if entete.count(meilleur) == 0:
        raise ValueError("Aucun séparateur reconnu dans la ligne d'en-tête")
    return meilleur


def lire_csv(chemin: Path, colonnes_requises: set[str]) -> FichierCsv:
    contenu = chemin.read_bytes()
    if not contenu.strip():
        raise ValueError(f"{chemin.name} est vide")
    texte, encodage = decoder(contenu)
    lignes_texte = texte.splitlines()
    separateur = detecter_separateur(lignes_texte[0])
    entetes = [cellule.strip().lstrip("\ufeff") for cellule in next(csv.reader([lignes_texte[0]], delimiter=separateur))]
    manquantes = sorted(colonnes_requises - set(entetes))
    if manquantes:
        raise ValueError(f"{chemin.name} : colonnes manquantes {manquantes}")

    lignes: list[Ligne] = []
    for numero, brute in enumerate(lignes_texte[1:], start=2):
        if not brute.strip():
            continue
        valeurs = next(csv.reader([brute], delimiter=separateur))
        if len(valeurs) != len(entetes):
            raise ValueError(
                f"{chemin.name} ligne {numero} : {len(valeurs)} colonnes pour {len(entetes)} en-têtes"
            )
        champs = {entetes[i]: valeurs[i] for i in range(len(entetes))}
        lignes.append(Ligne(numero=numero, brute=brute, champs=champs))

    return FichierCsv(
        chemin=chemin,
        empreinte=hashlib.sha256(contenu).hexdigest(),
        encodage=encodage,
        separateur=separateur,
        lignes=lignes,
    )


def lire_releves(chemin: Path) -> FichierCsv:
    return lire_csv(chemin, set(COLONNES_RELEVE))


def charger_referentiels(dossier: Path) -> tuple[dict[str, MarcheRef], list[UniteRef]]:
    marches_csv = lire_csv(
        dossier / "marches_ref.csv",
        {"code_marche", "nom_marche", "prefecture", "region"},
    )
    marches: dict[str, MarcheRef] = {}
    for ligne in marches_csv.lignes:
        code = ligne.champs["code_marche"].strip()
        normalise = code_marche(code)
        if not normalise:
            raise ValueError(f"Code marché vide dans {marches_csv.chemin.name}")
        marches[normalise] = MarcheRef(
            code=code,
            nom=ligne.champs["nom_marche"].strip(),
            prefecture=ligne.champs["prefecture"].strip(),
            region=ligne.champs["region"].strip(),
            code_normalise=normalise,
        )

    unites_csv = lire_csv(
        dossier / "unites_conversion.csv",
        {"produit", "unite", "quantite_equivalente", "unite_reference"},
    )
    unites: list[UniteRef] = []
    for ligne in unites_csv.lignes:
        reference = ligne.champs["unite_reference"].strip()
        if reference not in {"kg", "l"}:
            raise ValueError(f"Unité de référence inconnue : {reference}")
        quantite = Decimal(ligne.champs["quantite_equivalente"].strip())
        if quantite <= 0:
            raise ValueError(f"Facteur de conversion non positif : {ligne.brute}")
        unites.append(
            UniteRef(
                produit=ligne.champs["produit"].strip(),
                unite=ligne.champs["unite"].strip(),
                quantite=quantite,
                reference=reference,
            )
        )
    return marches, unites
