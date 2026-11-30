"""Haakjes: lijsten uit de transitiekaart die de duiding mag gebruiken, opgezocht op de sleutels van een ontwikkeling.

- De kaart verklaart per haak (`haakjes`) welke lijst meedoet, op welke sleutels zij koppelt (`koppel_op`) en via welk veld van
  een item (`veld`). Een item past als dat veld een waarde van zo'n sleutel bevat. Zonder `koppel_op` geldt de hele lijst.
- De sleutels van een ontwikkeling zijn wat de kaart en de kern al weten: fase, kant, onderdeel, pad, deelopgave, bak en
  technologie. De code kent geen lijst, kant of onderdeel bij naam; een andere transitiekaart verklaart haar eigen haakjes.
- `velden` zegt welke velden van een item meegaan; de naam of tekst van een item is zijn kaartverwijzing.
"""

from __future__ import annotations

from typing import Any

from . import innovatie
from .kern import kaart

SLEUTELS = ("fase", "kant", "onderdeel", "pad", "deelopgave", "bak", "technologie")


def sleutels(view: dict[str, Any], k: dict[str, Any] | None = None) -> dict[str, set[str]]:
    """De waarden per sleutel van een ontwikkeling: de fase (bevestigd, anders het voorstel) met haar kant, de kern (bevestigd,
    anders het voorstel) met onderdeel, pad en deelopgave, de bak van die deelopgave en de technologie. Onbekend is leeg."""
    k = k or kaart()
    fase = view.get("fase") or view.get("fase_voorstel") or {}
    kern = view.get("kern") or view.get("kern_voorstel") or {}
    pad = k["paden"].get(kern.get("pad")) or {}
    deelopgave = k["deelopgaven"].get(kern.get("deelopgave")) or {}
    technologie = innovatie.technologieen((innovatie.van_view(view) or {}).get("ids") or [])
    waarden = {"fase": [fase.get("fase")], "kant": [fase.get("kant") or pad.get("kant")], "onderdeel": [kern.get("onderdeel") or pad.get("onderdeel")],
               "pad": [kern.get("pad")], "deelopgave": [kern.get("deelopgave")], "bak": [deelopgave.get("bak")], "technologie": technologie}
    return {sleutel: {w for w in lijst if isinstance(w, str) and w} for sleutel, lijst in waarden.items()}


def _waarden(item: dict[str, Any], veld: str | None) -> set[str]:
    waarde = item.get(veld) if veld else None
    return {w for w in (waarde if isinstance(waarde, list) else [waarde]) if isinstance(w, str)}


def haak(definitie: dict[str, Any], transitiekaart: dict[str, Any], sleutels_van: dict[str, set[str]]) -> list[dict[str, Any]] | None:
    """De items van deze haak die bij de ontwikkeling passen, beperkt tot `velden`. None als de sleutels waarop de haak koppelt
    onbekend zijn: dan is er niets om op te zoeken. Een haak zonder koppel_op geeft de hele lijst."""
    koppel_op = [s for s in definitie.get("koppel_op") or [] if isinstance(s, str)]
    gezocht = set().union(*(sleutels_van.get(s) or set() for s in koppel_op)) if koppel_op else set()
    if koppel_op and not gezocht:
        return None
    velden = [v for v in definitie.get("velden") or [] if isinstance(v, str)]
    items = [i for i in transitiekaart.get(definitie["lijst"]) or [] if isinstance(i, dict) and i.get("id")]
    passend = [i for i in items if not koppel_op or _waarden(i, definitie.get("veld")) & gezocht]
    return [{v: i.get(v) for v in velden} if velden else dict(i) for i in passend]


def verwijzing(item: dict[str, Any]) -> str:
    """De tekst van een kaartverwijzing naar dit item: zijn naam, anders zijn tekst, anders zijn id."""
    return str(item.get("naam") or item.get("tekst") or item["id"])
