from datetime import date, datetime
from decimal import Decimal

from app.normalisation import (
    code_marche,
    devise,
    parser_date,
    parser_date_saisie,
    parser_prix,
    produit_canonique,
    unite_canonique,
)


def test_produits_du_perimetre_et_hors_perimetre():
    assert produit_canonique("Maïs blanc") == "Maïs"
    assert produit_canonique("MAÏS") == "Maïs"
    assert produit_canonique("Mais") == "Maïs"
    assert produit_canonique("Petit mil") == "Mil"
    assert produit_canonique("RIZ IMPORTE") == "Riz importé"
    assert produit_canonique("Riz importe") == "Riz importé"
    assert produit_canonique("Niebe") == "Haricot (niébé)"
    assert produit_canonique("haricot niébé") == "Haricot (niébé)"
    assert produit_canonique("Haricot") == "Haricot (niébé)"
    assert produit_canonique("Gari blanc") == "Gari"
    assert produit_canonique("Ignames") == "Igname"
    assert produit_canonique("Huile palme") == "Huile de palme"
    assert produit_canonique("tomate fraiche") == "Tomate fraîche"
    assert produit_canonique("Tomate") == "Tomate fraîche"
    assert produit_canonique("Soja") is None
    assert produit_canonique("Arachide") is None
    assert produit_canonique("Manioc frais") is None
    assert produit_canonique("  ") is None


def test_unites_et_marches():
    assert unite_canonique("SAC50KG") == "sac 50 kg"
    assert unite_canonique("sac100kg") == "sac 100 kg"
    assert unite_canonique(" BIDON 20 L ") == "bidon 20 l"
    assert unite_canonique("KG") == "kg"
    assert unite_canonique("panier") == "panier"
    assert code_marche(" lom-03 ") == "LOM03"
    assert code_marche("LOM-03") == code_marche("LOM03")
    assert code_marche("sav-04") == "SAV04"
    assert code_marche("   ") is None


def test_devises_et_prix():
    assert devise("") == "XOF"
    assert devise(None) == "XOF"
    assert devise("FCFA") == "XOF"
    assert devise("F CFA") == "XOF"
    assert devise("EUR") == "EUR"
    assert devise("euro") == "EUR"
    assert parser_prix("1 065") == (None, Decimal("1065"))
    assert parser_prix("39 275") == (None, Decimal("39275"))
    assert parser_prix("600,0") == (None, Decimal("600.0"))
    assert parser_prix("610 FCFA") == (None, Decimal("610"))
    assert parser_prix("29,79") == (None, Decimal("29.79"))
    assert parser_prix("")[0] == "prix_absent"
    assert parser_prix("NA")[0] == "prix_non_numerique"
    assert parser_prix("0")[0] == "prix_nul"
    assert parser_prix("-1480")[0] == "prix_negatif"


def test_dates_strictes():
    assert parser_date("2026-10-02") == (None, date(2026, 10, 2))
    assert parser_date("03/11/2026") == (None, date(2026, 11, 3))
    assert parser_date("6 nov. 2026") == (None, date(2026, 11, 6))
    assert parser_date("06 nov. 2026") == (None, date(2026, 11, 6))
    assert parser_date("")[0] == "date_absente"
    assert parser_date("N/A")[0] == "date_invalide"
    assert parser_date("31/11/2026")[0] == "date_invalide"
    assert parser_date("2026-13-02")[0] == "date_invalide"
    assert parser_date("00/00/0000")[0] == "date_invalide"
    assert parser_date("2027-10-27") == (None, date(2027, 10, 27))
    assert parser_date_saisie("2026-11-03 15:52:00") == datetime(2026, 11, 3, 15, 52, 0)
