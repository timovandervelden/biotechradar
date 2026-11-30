"""De inhoud van een signaal op de signaalkaart.

De stap `signaal_inhoud` legt per kaart de inhoud van het artikel vast: alinea's, een lopende samenvatting en de
inhoudsvelden, ieder met bewijs uit een alinea. Deze module zet die uitkomst op de kaart, op één manier voor iedere lezer
(triage, plaatsing, signaalkaart, signalenlijst). De opgeslagen kaart zelf verandert niet.

- De samenvatting van de inhoud vervangt de samenvatting uit de extractie. Een kaart die een mens heeft gecorrigeerd,
  houdt haar eigen samenvatting: menselijke review gaat voor.
- Het feitenblad (`feitenblad.py`) voegt inhoud en extractie samen tot één regel per vraag. `met_feitenblad` zet het op
  de kaart voor het scherm; een andere lezer roept `feitenblad(card)` zelf aan als hij het nodig heeft.
- De alinea's staan naast de bronpassages. Een bewijsverwijzing naar een alinea (a1, a2, ...) is dus net zo te volgen
  als een verwijzing naar een passage (p1, p2, ...).
"""

from __future__ import annotations

from typing import Any

import yaml

from .feitenblad import feitenblad
from .kaartenset import pad

# De inhoudsvelden in de volgorde van de kaart `inhoud`.
VELD_IDS = [veld["id"] for veld in yaml.safe_load(pad("inhoud").read_text(encoding="utf-8"))["velden"]]


def met_inhoud(card: dict[str, Any], uitkomst: dict[str, Any] | None, *, gecorrigeerd: bool = False) -> dict[str, Any]:
    """De kaart met het inhoudsblok erop. Zonder uitkomst blijft de kaart zoals zij is."""
    if not isinstance(card, dict) or not isinstance(uitkomst, dict) or not isinstance(uitkomst.get("inhoud"), dict):
        return card
    inhoud = uitkomst["inhoud"]
    kaart = {**card, "inhoud": {**inhoud, "alineas": uitkomst.get("alineas") or [], "kaartversie": uitkomst.get("kaartversie")}}
    zinnen = [z for z in inhoud.get("samenvatting") or [] if isinstance(z, dict) and z.get("zin")]
    if zinnen and not gecorrigeerd:
        kaart["summary_sentences"] = [{"text": z["zin"], "evidence_refs": list(z.get("bewijs") or [])} for z in zinnen]
        kaart["summary"] = {"value": " ".join(z["zin"] for z in zinnen),
                            "evidence_refs": list(dict.fromkeys(ref for z in zinnen for ref in z.get("bewijs") or [])),
                            "derived_from": "inhoud"}
    return kaart


def met_feitenblad(card: Any) -> Any:
    """De kaart voor het scherm: met het feitenblad uit inhoud en extractie (`feitenblad.py`)."""
    return {**card, "feitenblad": feitenblad(card)} if isinstance(card, dict) else card


def bewijsteksten(card: dict[str, Any]) -> dict[str, str]:
    """Tekst per bewijs-id: de bronpassages en, als de kaart inhoud heeft, de alinea's."""
    teksten = {str(p["id"]): p["text"] for p in card.get("passages") or []
               if isinstance(p, dict) and p.get("id") and isinstance(p.get("text"), str)}
    for alinea in ((card.get("inhoud") or {}).get("alineas") or []):
        if isinstance(alinea, dict) and alinea.get("id") and isinstance(alinea.get("tekst"), str):
            teksten[str(alinea["id"])] = alinea["tekst"]
    return teksten


def bewijsalineas(card: dict[str, Any]) -> list[dict[str, str]]:
    """De alinea's waar het bewijs van de inhoud staat, in de volgorde van het artikel. Leeg zonder inhoud."""
    inhoud = card.get("inhoud") if isinstance(card.get("inhoud"), dict) else {}
    gebruikt: set[str] = set()
    for waarde in (inhoud.get(veld_id) for veld_id in VELD_IDS):
        for item in waarde if isinstance(waarde, list) else [waarde]:
            if isinstance(item, dict):
                gebruikt.update(str(ref) for ref in item.get("bewijs") or [])
    return [{"id": str(a["id"]), "tekst": a["tekst"]} for a in inhoud.get("alineas") or []
            if isinstance(a, dict) and str(a.get("id")) in gebruikt and isinstance(a.get("tekst"), str)]
