"""Richting van een ontwikkeling en de optelling per deelopgave. Alleen tellen; geen model.

- De richting per periode telt de gebeurtenissen op de signaalkaarten met akkoord in de periode. Iedere gebeurtenis
  heeft een richting (groei, stop, uitstel ...). De tabel `begrippen.richting.uit_gebeurtenis` van de transitiekaart
  zet die richting, per kant van het pad, om naar versterkt of remt; de rest telt als onbekend.
  Dit is een benadering tot Jev-aanroep 2 (V2-RICHTING) er is. De plaatsingsrol telt niet: die zegt of een signaal
  bij de ontwikkeling past, niet of de beweging groeit of stopt.
- Het label is een woord uit `begrippen.richting.waarden`, of `stil` als er geen gebeurtenis is.
- De optelling per deelopgave telt de gevolgde ontwikkelingen onder iedere deelopgave die zij raken (hun opgaven), met
  dezelfde richting over al hun gebeurtenissen in de periode. Zo ziet iedere opgavemanager waar iets gebeurt en waar niet.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Collection

from .kern import kaart

TELLINGEN = ("versterkt", "remt", "onbekend")
ZONDER_KERN = "zonder_kern"


def _waarde(veld: Any) -> str:
    """Een brongebonden veld ({"value": ...}) of een losse tekst als kleine letters; leeg als onbekend."""
    if isinstance(veld, dict):
        veld = veld.get("value")
    return str(veld or "").strip().lower() if veld not in (None, "UNKNOWN") else ""


def _in_periode(point: dict[str, Any], since: date | None) -> bool:
    if since is None:
        return True
    published = point.get("published_at")
    try:
        return bool(published) and date.fromisoformat(str(published)[:10]) >= since
    except ValueError:
        return False


def richting_label(versterkt: int, remt: int, meerderheid: float) -> str:
    """Versterkt of remt als dat aandeel van (versterkt + remt) de meerderheid haalt, anders gemengd; onbekend zonder beide."""
    beslist = versterkt + remt
    if not beslist:
        return "onbekend"
    if versterkt / beslist >= meerderheid:
        return "versterkt"
    if remt / beslist >= meerderheid:
        return "remt"
    return "gemengd"


def _label(telling: dict[str, int], meerderheid: float) -> str:
    if not sum(telling[s] for s in TELLINGEN):
        return "stil"
    return richting_label(telling["versterkt"], telling["remt"], meerderheid)


def richting_per_periode(points: list[dict[str, Any]], cards: dict[str, dict[str, Any]], since: date | None,
                         kant: str | None, plaatsing: Collection[str] = ("akkoord",)) -> dict[str, Any]:
    """Tel per gebeurtenis op de signalen met een plaatsing uit `plaatsing` in de periode. Standaard telt alleen akkoord."""
    tabel = kaart()["richting"]
    omzetting = tabel.get(kant) if isinstance(tabel.get(kant), dict) else tabel[tabel["zonder_kant"]]
    telling = dict.fromkeys(TELLINGEN, 0)
    for point in points:
        if point.get("placement_status") not in plaatsing or not _in_periode(point, since):
            continue
        for event in (cards.get(point.get("signal_card_id")) or {}).get("event_mentions") or []:
            if isinstance(event, dict):
                telling[omzetting.get(_waarde(event.get("direction")), "onbekend")] += 1
    return {**telling, "totaal": sum(telling.values()), "since": since.isoformat() if since else None,
            "label": _label(telling, tabel["meerderheid"]), "kant": kant, "herkomst": "gebeurtenis"}


def deelopgaven_van(ontwikkeling: dict[str, Any]) -> list[str]:
    """De deelopgaven waaronder een ontwikkeling staat: haar opgaven, anders de deelopgave van het kernvoorstel uit de triage."""
    opgaven = [o["deelopgave"] for o in ontwikkeling.get("opgaven") or []]
    voorstel = (ontwikkeling.get("kern_voorstel") or {}).get("deelopgave")
    return opgaven or ([voorstel] if voorstel else [])


def deelopgave_overzicht(ontwikkelingen: list[dict[str, Any]], deelopgaven: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per deelopgave uit de kaart: aantal gevolgde ontwikkelingen, signalen met akkoord en de richting in de periode.

    Een ontwikkeling telt mee onder iedere deelopgave uit haar opgaven; zonder opgaven onder de deelopgave van het
    kernvoorstel uit de triage. Ontwikkelingen zonder beide tellen mee onder `zonder_kern`, zodat niets uit beeld valt.
    De volgorde is die van de kaart.
    """
    leeg = {"ontwikkelingen": 0, "signalen": 0, **dict.fromkeys(TELLINGEN, 0), "label": "stil"}
    rijen: dict[str, dict[str, Any]] = {}
    for deel in deelopgaven:
        rijen[deel["id"]] = {"id": deel["id"], "naam": deel.get("naam"), "bak": deel.get("bak"), **leeg, "ontwikkeling_ids": []}
    rijen[ZONDER_KERN] = {"id": ZONDER_KERN, "naam": "Zonder kern", "bak": None, **leeg, "ontwikkeling_ids": []}
    for d in ontwikkelingen:
        richting = d.get("richting") or {}
        for rij in [rijen[deel] for deel in deelopgaven_van(d) if deel in rijen] or [rijen[ZONDER_KERN]]:
            rij["ontwikkelingen"] += 1
            rij["signalen"] += int((d.get("counts") or {}).get("akkoord") or 0)
            for sleutel in TELLINGEN:
                rij[sleutel] += int(richting.get(sleutel) or 0)
            rij["ontwikkeling_ids"].append(d.get("baseline_id"))
    meerderheid = kaart()["richting"]["meerderheid"]
    for rij in rijen.values():
        rij["label"] = _label(rij, meerderheid)
    uitkomst = [rij for rij in rijen.values() if rij["id"] != ZONDER_KERN]
    if rijen[ZONDER_KERN]["ontwikkelingen"]:
        uitkomst.append(rijen[ZONDER_KERN])
    return uitkomst
