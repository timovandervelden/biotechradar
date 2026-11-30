"""Jev-vragen per ontwikkeling uit de transitiekaart (`toets.ontwikkeling.vragen`): de kaart geeft de vraag en de opties, de code
heeft één uitvoerder voor een keuze. Geen modelaanroep; de ronde die de vraag stelt, bundelt haar met de andere vragen.

- `opties` in de kaart is een lijst (de teksten komen uit de sectie `opties_uit`, zoals paden_criteria) of een tabel optie → tekst.
- Een antwoord is een label met de kans van dat label; onleesbaar is None.
"""

from __future__ import annotations

from typing import Any

from .jev import read_choice


def definitie(k: dict[str, Any], vraag_id: str) -> dict[str, Any]:
    """De vraag met dit id uit de kaart. Ontbreekt zij, dan is dat een fout in de kaart, geen lege uitkomst."""
    vragen = k["toets"]["ontwikkeling"].get("vragen") or []
    gevonden = next((v for v in vragen if isinstance(v, dict) and v.get("id") == vraag_id), None)
    if gevonden is None:
        raise KeyError(f"De transitiekaart heeft geen vraag {vraag_id} onder toets.ontwikkeling.")
    return gevonden


def opties(k: dict[str, Any], vraag: dict[str, Any]) -> dict[str, str]:
    """De opties met hun tekst: uit de vraag zelf, of uit de sectie van de kaart die `opties_uit` noemt."""
    ruw = vraag.get("opties")
    if isinstance(ruw, dict):
        return {str(o): str(t) for o, t in ruw.items()}
    bron = k["optiebronnen"].get(vraag.get("opties_uit")) or {}
    return {str(o): str(bron.get(o) or o) for o in (ruw if isinstance(ruw, list) else [])}


def keuze(k: dict[str, Any], vraag: dict[str, Any], **velden: Any) -> dict[str, Any]:
    """Eén keuzevraag voor Jev: de vraagtekst met de velden ingevuld, de opties als criteria en de datanoot van de kaart."""
    noot = k["toets"]["ontwikkeling"].get("data_noot") or ""
    return {"type": "choice", "criteria": opties(k, vraag), "instructions": f"{vraag['vraag'].format(**velden)} {noot}".strip()}


def lees_keuze(answer: Any, labels: set[str]) -> dict[str, Any]:
    """Het gekozen label met zijn kans; onleesbaar is None."""
    gelezen = read_choice(answer, labels)
    label = gelezen["label"]
    return {"label": label, "kans": round(gelezen["kansen"].get(label, 0), 3) if label else None}
