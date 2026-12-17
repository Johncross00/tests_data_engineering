import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# Libellés observés dans les exports, rattachés aux 10 produits du périmètre.
# La clé est sans accent, en minuscules, espaces simples.
ALIAS_PRODUITS = {
    "mais": "Maïs",
    "mais blanc": "Maïs",
    "riz importe": "Riz importé",
    "riz local": "Riz local",
    "sorgho": "Sorgho",
    "mil": "Mil",
    "petit mil": "Mil",
    "haricot (niebe)": "Haricot (niébé)",
    "haricot niebe": "Haricot (niébé)",
    "niebe": "Haricot (niébé)",
    "haricot": "Haricot (niébé)",
    "gari": "Gari",
    "gari blanc": "Gari",
    "igname": "Igname",
    "ignames": "Igname",
    "huile de palme": "Huile de palme",
    "huile palme": "Huile de palme",
    "tomate fraiche": "Tomate fraîche",
    "tomate": "Tomate fraîche",
}

_NON_NUMERIQUES = {"NA", "N/A", "NULL", "NONE", "NAN", "-", "."}
_MOIS = {
    "jan": 1,
    "fev": 2,
    "mar": 3,
    "avr": 4,
    "mai": 5,
    "jun": 6,
    "jul": 7,
    "aou": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}


def sans_accent(valeur: str) -> str:
    decompose = unicodedata.normalize("NFKD", valeur)
    return "".join(car for car in decompose if not unicodedata.combining(car))


def produit_canonique(brut: str | None) -> str | None:
    if brut is None or not str(brut).strip():
        return None
    cle = re.sub(r"\s+", " ", sans_accent(str(brut)).lower().strip())
    return ALIAS_PRODUITS.get(cle)


def unite_canonique(brut: str | None) -> str | None:
    if brut is None or not str(brut).strip():
        return None
    texte = re.sub(r"\s+", " ", sans_accent(str(brut)).lower().strip())
    texte = re.sub(r"([a-z])(\d)", r"\1 \2", texte)
    texte = re.sub(r"(\d)([a-z])", r"\1 \2", texte)
    return re.sub(r"\s+", " ", texte).strip() or None


def code_marche(brut: str | None) -> str | None:
    if brut is None or not str(brut).strip():
        return None
    code = re.sub(r"[^A-Z0-9]", "", str(brut).upper())
    return code or None


def devise(brut: str | None) -> str | None:
    if brut is None or not str(brut).strip():
        return "XOF"
    lettres = re.sub(r"[^A-Z]", "", sans_accent(str(brut)).upper())
    if lettres in {"", "XOF", "FCFA"}:
        return "XOF"
    if lettres in {"EUR", "EURO"}:
        return "EUR"
    return None


def parser_prix(brut: str | None) -> tuple[str | None, Decimal | None]:
    if brut is None or not str(brut).strip():
        return "prix_absent", None
    brut_texte = str(brut).strip()
    if brut_texte.upper() in _NON_NUMERIQUES:
        return "prix_non_numerique", None

    sans_devise = re.sub(r"[A-Za-zÀ-ÿ]+", "", brut_texte)
    compact = "".join(car for car in sans_devise if not car.isspace())
    if compact in {"", "-", ".", ",", "-."}:
        return "prix_non_numerique", None

    if "," in compact and "." in compact:
        if compact.rfind(",") > compact.rfind("."):
            compact = compact.replace(".", "").replace(",", ".")
        else:
            compact = compact.replace(",", "")
    elif "," in compact:
        compact = compact.replace(",", ".")

    try:
        montant = Decimal(compact)
    except InvalidOperation:
        return "prix_non_numerique", None
    if montant == 0:
        return "prix_nul", None
    if montant < 0:
        return "prix_negatif", None
    return None, montant


def _mois_francais(token: str) -> int | None:
    mot = sans_accent(token).lower().strip(".")
    if mot.startswith("juil"):
        return 7
    if mot.startswith("juin"):
        return 6
    for prefixe, numero in _MOIS.items():
        if mot.startswith(prefixe):
            return numero
    return None


def parser_date(brut: str | None) -> tuple[str | None, date | None]:
    if brut is None or not str(brut).strip():
        return "date_absente", None
    texte = str(brut).strip()

    iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", texte)
    if iso:
        return _construire_date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))

    slash = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", texte)
    if slash:
        return _construire_date(int(slash.group(3)), int(slash.group(2)), int(slash.group(1)))

    litteral = re.fullmatch(r"(\d{1,2})\s+([A-Za-zÀ-ÿ.]+)\s+(\d{4})", texte)
    if litteral:
        mois = _mois_francais(litteral.group(2))
        if mois is None:
            return "date_invalide", None
        return _construire_date(int(litteral.group(3)), mois, int(litteral.group(1)))

    return "date_invalide", None


def _construire_date(annee: int, mois: int, jour: int) -> tuple[str | None, date | None]:
    try:
        return None, date(annee, mois, jour)
    except ValueError:
        return "date_invalide", None


def parser_date_saisie(brut: str | None) -> datetime | None:
    if brut is None or not str(brut).strip():
        return None
    trouve = re.fullmatch(
        r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})",
        str(brut).strip(),
    )
    if not trouve:
        return None
    try:
        return datetime(*(int(groupe) for groupe in trouve.groups()))
    except ValueError:
        return None
