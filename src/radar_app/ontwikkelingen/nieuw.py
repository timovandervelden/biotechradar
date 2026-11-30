"""Wat nieuw is in een ontwikkeling: per signaal wat er voor het eerst voorkomt, ten opzichte van de oudere signalen.

Code, geen model. Een kenmerk is nieuw als geen ouder signaal van de ontwikkeling het heeft:
- partij: een organisatie die nog niet genoemd is;
- gebeurtenis: een soort gebeurtenis (fabriek, toelating, stop) die nog niet voorkwam;
- trl: een hogere TRL dan het hoogste tot nu toe;
- knelpunt: een soort knelpunt (V2 van Jev) die nog niet genoemd is;
- nederland: de eerste Nederlandse partij.
Het eerste signaal van een ontwikkeling heeft geen oudere signalen en dus geen nieuwe kenmerken.
"""

from __future__ import annotations

from typing import Any

from ..regio import nederlands
from .feiten import _plain, _trl

KENMERKEN = ("partij", "gebeurtenis", "trl", "knelpunt", "nederland")


def _kenmerken(card: dict[str, Any]) -> tuple[dict[str, str], set[str], int | None]:
    """Partijen (sleutel in kleine letters, naam zoals de bron hem noemt), soorten gebeurtenis en de hoogste TRL."""
    partijen: dict[str, str] = {}
    soorten: set[str] = set()
    trl = None
    for event in card.get("event_mentions") or []:
        if not isinstance(event, dict):
            continue
        for org in event.get("organizations") or []:
            naam = _plain(org.get("original_name") or org.get("name"), 160) if isinstance(org, dict) else ""
            if naam:
                partijen.setdefault(naam.lower(), naam)
        if soort := _plain(event.get("event_type"), 40):
            soorten.add(soort)
        for tech in event.get("technologies") or []:
            waarde = _trl(tech.get("trl")) if isinstance(tech, dict) else None
            if waarde and (trl is None or waarde > trl):
                trl = waarde
    return partijen, soorten, trl


def eerste_keer(signalen: list[dict[str, Any]], cards: dict[str, dict[str, Any]], knelpunt: dict[str, str]) -> dict[str, list[dict[str, Any]]]:
    """Per signaal de kenmerken die het als eerste heeft, op volgorde van publicatie. `knelpunt` is de soort per signaal.
    Signalen op dezelfde dag tellen in de volgorde van hun id."""
    gezien_partijen: set[str] = set()
    gezien_soorten: set[str] = set()
    gezien_knelpunten: set[str] = set()
    hoogste_trl: int | None = None
    nederland = False
    uit: dict[str, list[dict[str, Any]]] = {}
    for n, s in enumerate(sorted(signalen, key=lambda s: (str(s.get("published_at") or ""), s["signal_card_id"]))):
        card = cards.get(s["signal_card_id"]) or {}
        partijen, soorten, trl = _kenmerken(card)
        soort_knelpunt = knelpunt.get(s["signal_card_id"])
        nl = nederlands(card)
        if n:
            nieuw = [*({"kenmerk": "partij", "waarde": naam} for sleutel, naam in partijen.items() if sleutel not in gezien_partijen),
                     *({"kenmerk": "gebeurtenis", "waarde": soort} for soort in sorted(soorten - gezien_soorten)),
                     *([{"kenmerk": "trl", "waarde": trl}] if trl and (hoogste_trl is None or trl > hoogste_trl) else []),
                     *([{"kenmerk": "knelpunt", "waarde": soort_knelpunt}] if soort_knelpunt and soort_knelpunt not in gezien_knelpunten else []),
                     *([{"kenmerk": "nederland", "waarde": None}] if nl and not nederland else [])]
            if nieuw:
                uit[s["signal_card_id"]] = nieuw
        gezien_partijen |= set(partijen)
        gezien_soorten |= soorten
        if soort_knelpunt:
            gezien_knelpunten.add(soort_knelpunt)
        if trl and (hoogste_trl is None or trl > hoogste_trl):
            hoogste_trl = trl
        nederland = nederland or bool(nl)
    return uit
