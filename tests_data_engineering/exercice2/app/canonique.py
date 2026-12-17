import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

TYPES_V1 = {
    "PAIEMENT_INITIE": "INITIE",
    "PAIEMENT_REUSSI": "REUSSI",
    "PAIEMENT_ECHOUE": "ECHOUE",
    "PAIEMENT_REMBOURSE": "REMBOURSE",
}
TYPES_V2 = {
    "payment.initiated": "INITIE",
    "payment.succeeded": "REUSSI",
    "payment.failed": "ECHOUE",
    "payment.refunded": "REMBOURSE",
}
CANAUX_V1 = {"TMONEY": "TMONEY", "FLOOZ": "FLOOZ", "CARTE": "CARTE"}
FOURNISSEURS = {"tmoney": "TMONEY", "flooz": "FLOOZ", "visa": "CARTE"}


def parser_ligne(payload: str) -> tuple[dict | None, str | None]:
    if payload is None or not str(payload).strip():
        return None, "ligne_vide"
    try:
        objet = json.loads(payload)
    except json.JSONDecodeError:
        return None, "json_invalide"
    if not isinstance(objet, dict):
        return None, "json_non_objet"
    version = objet.get("schema_version")
    if version is None and "eventId" not in objet:
        return _depuis_v1(objet)
    if version == 2 or (version is None and "eventId" in objet):
        return _depuis_v2(objet)
    return None, "schema_inconnu"


def _depuis_v1(objet: dict) -> tuple[dict | None, str | None]:
    type_brut = objet.get("type")
    type_canon = TYPES_V1.get(type_brut) if isinstance(type_brut, str) else None
    if type_brut is None:
        return None, "champ_manquant"
    if type_canon is None:
        return None, "type_inconnu"
    event_id = _texte(objet.get("event_id"))
    transaction_id = _texte(objet.get("transaction_id"))
    service = _texte(objet.get("service_code"))
    canal = CANAUX_V1.get(str(objet.get("canal") or "").strip().upper())
    horodatage = _horodatage(objet.get("ts"))
    montant = _montant(objet.get("montant"))
    if not all([event_id, transaction_id, service, canal, horodatage, montant]):
        if horodatage is None and objet.get("ts") not in (None, ""):
            return None, "horodatage_invalide"
        if montant is None and objet.get("montant") not in (None, ""):
            return None, "montant_invalide"
        if objet.get("canal") not in (None, "") and canal is None:
            return None, "canal_inconnu"
        devise = objet.get("devise")
        if devise not in (None, "", "XOF"):
            return None, "devise_non_xof"
        return None, "champ_manquant"
    devise = objet.get("devise") or "XOF"
    if devise != "XOF":
        return None, "devise_non_xof"
    return {
        "event_id": event_id,
        "transaction_id": transaction_id,
        "type": type_canon,
        "horodatage": horodatage,
        "montant_xof": montant,
        "service_code": service,
        "canal": canal,
        "region": _texte(objet.get("region")),
        "motif_echec": _texte(objet.get("motif_echec")),
        "schema_version": 1,
    }, None


def _depuis_v2(objet: dict) -> tuple[dict | None, str | None]:
    type_brut = objet.get("eventType")
    type_canon = TYPES_V2.get(type_brut) if isinstance(type_brut, str) else None
    if type_brut is None:
        return None, "champ_manquant"
    if type_canon is None:
        return None, "type_inconnu"
    tx = objet.get("tx") if isinstance(objet.get("tx"), dict) else {}
    service = objet.get("service") if isinstance(objet.get("service"), dict) else {}
    paiement = objet.get("payment") if isinstance(objet.get("payment"), dict) else {}
    geo = objet.get("geo") if isinstance(objet.get("geo"), dict) else {}
    echec = objet.get("failure") if isinstance(objet.get("failure"), dict) else {}
    event_id = _texte(objet.get("eventId"))
    transaction_id = _texte(tx.get("id"))
    service_code = _texte(service.get("code"))
    fournisseur = str(paiement.get("provider") or "").strip().lower()
    canal = FOURNISSEURS.get(fournisseur)
    horodatage = _horodatage(objet.get("occurredAt"))
    montant = _montant(tx.get("amount"))
    if not all([event_id, transaction_id, service_code, canal, horodatage, montant]):
        if horodatage is None and objet.get("occurredAt") not in (None, ""):
            return None, "horodatage_invalide"
        if montant is None and tx.get("amount") not in (None, ""):
            return None, "montant_invalide"
        if fournisseur and canal is None:
            return None, "canal_inconnu"
        devise = tx.get("currency")
        if devise not in (None, "", "XOF"):
            return None, "devise_non_xof"
        return None, "champ_manquant"
    if tx.get("currency") not in (None, "", "XOF"):
        return None, "devise_non_xof"
    return {
        "event_id": event_id,
        "transaction_id": transaction_id,
        "type": type_canon,
        "horodatage": horodatage,
        "montant_xof": montant,
        "service_code": service_code,
        "canal": canal,
        "region": _texte(geo.get("region")),
        "motif_echec": _texte(echec.get("code")),
        "schema_version": 2,
    }, None


def _texte(valeur) -> str | None:
    if valeur is None:
        return None
    texte = str(valeur).strip()
    return texte or None


def _montant(valeur) -> int | None:
    if isinstance(valeur, bool) or valeur is None:
        return None
    if isinstance(valeur, int):
        return valeur if valeur > 0 else None
    if isinstance(valeur, float):
        if valeur <= 0 or valeur != int(valeur):
            return None
        return int(valeur)
    texte = str(valeur).strip().replace(" ", "").replace("\u00a0", "")
    if not texte:
        return None
    try:
        nombre = Decimal(texte)
    except InvalidOperation:
        return None
    if nombre != nombre.to_integral_value() or nombre <= 0:
        return None
    return int(nombre)


def _horodatage(valeur) -> datetime | None:
    if isinstance(valeur, bool) or valeur is None or valeur == "":
        return None
    if isinstance(valeur, (int, float)):
        secondes = float(valeur)
        if secondes > 10_000_000_000:
            secondes = secondes / 1000.0
        try:
            return datetime.fromtimestamp(secondes, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    texte = str(valeur).strip()
    if texte.endswith("Z"):
        texte = texte[:-1] + "+00:00"
    try:
        instant = datetime.fromisoformat(texte)
    except ValueError:
        return None
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(timezone.utc)
