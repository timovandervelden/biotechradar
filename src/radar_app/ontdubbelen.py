"""Welke signalen over dezelfde publicatie, gebeurtenis of hetzelfde nieuws gaan. Geen modelaanroep.

De grenzen voor hetzelfde nieuws staan in de kaart `ontdubbelen`; deze module past de regel toe. Samen tonen verandert
geen plaatsing en geen event. Signalen over hetzelfde staan onder één hoofdsignaal (`related`) en tellen als één.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Callable

import yaml

from .kaartenset import pad

KAART = yaml.safe_load(pad("ontdubbelen").read_text(encoding="utf-8"))
STOPWOORDEN = frozenset(KAART["stopwoorden"])
_WOORD = re.compile(rf"\w{{{KAART['min_woordlengte']},}}")
_SCHEIDER = re.compile("|".join(re.escape(s) for s in KAART["organisatie_scheiders"]))

# Gronden om signalen samen te tonen, sterkste eerst.
RELATION_LABELS = {
    "zelfde_publicatie": "Zelfde publicatie (technisch duplicaat).",
    "zelfde_event": "Zelfde gebeurtenis (canoniek event).",
    "mogelijk_zelfde_event": "Mogelijk zelfde gebeurtenis. De vaste regels twijfelen; nog niet bevestigd.",
    "zelfde_bron_en_titel": "Mogelijk dubbel: zelfde bron, zelfde dag en bijna gelijke titel of samenvatting.",
    "zelfde_nieuws": "Zelfde nieuws uit een andere bron: zelfde dagen, grotendeels dezelfde woorden.",
}
RELATION_ORDER = tuple(RELATION_LABELS)
TITLE_OVERLAP_MIN = 0.6


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().casefold()


def _words(text: Any) -> set[str]:
    return set(re.findall(r"\w{2,}", str(text or "").casefold()))


def likely_same_publication(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """Zelfde uitgever, zelfde publicatiedag en (bijna) dezelfde titel of samenvatting."""
    publisher = _norm(left.get("publisher") or "")
    day = str(left.get("published_at") or "")[:10]
    if not publisher or not day or publisher != _norm(right.get("publisher") or "") or day != str(right.get("published_at") or "")[:10]:
        return False
    summary = _norm(left.get("summary") or "")
    if summary and summary == _norm(right.get("summary") or ""):
        return True
    a, b = _words(left.get("title")), _words(right.get("title"))
    return bool(a and b) and len(a & b) / len(a | b) >= TITLE_OVERLAP_MIN


def _dag(row: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(row.get("published_at") or "")[:10])
    except ValueError:
        return None


def _inhoud(row: dict[str, Any]) -> frozenset[str]:
    tekst = f"{row.get('title') or ''} {row.get('summary') or ''}".casefold()
    return frozenset(w for w in _WOORD.findall(tekst) if w not in STOPWOORDEN)


def _organisaties(row: dict[str, Any]) -> frozenset[str]:
    """De organisaties vóór de dubbele punt van de titel ("Oobli en Cosun Ingredients: ..."), anders geen."""
    titel = str(row.get("title") or "")
    kop, punt, _ = titel.partition(":")
    if not punt or len(kop) > KAART["organisatie_max_tekens"]:
        return frozenset()
    return frozenset(o for deel in _SCHEIDER.split(kop) if (o := _norm(deel)))


def zelfde_nieuws_paren(rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Paren signalen over hetzelfde nieuws volgens de kaart: binnen `dagen` gepubliceerd en genoeg woordoverlap."""
    kenmerk = sorted(((d, r["signal_card_id"], _inhoud(r), _organisaties(r)) for r in rows if (d := _dag(r))), key=lambda k: k[0])
    paren = []
    for i, (dag, a, woorden, orgs) in enumerate(kenmerk):
        for ander_dag, b, andere_woorden, andere_orgs in kenmerk[i + 1:]:
            if (ander_dag - dag).days > KAART["dagen"]:
                break
            alle = woorden | andere_woorden
            overlap = len(woorden & andere_woorden) / len(alle) if alle else 0.0
            if overlap >= KAART["overlap"] or (orgs & andere_orgs and overlap >= KAART["overlap_met_organisatie"]):
                paren.append((a, b))
    return paren


def signal_relations(rows: list[dict[str, Any]], stored_pairs: list[tuple[str, str, str]]) -> dict[frozenset, str]:
    """Per paar signalen de sterkste grond om ze samen te tonen."""
    relations: dict[frozenset, str] = {}

    def add(a: str, b: str, basis: str) -> None:
        key = frozenset((a, b))
        if a != b and (key not in relations or RELATION_ORDER.index(basis) < RELATION_ORDER.index(relations[key])):
            relations[key] = basis

    for a, b, basis in stored_pairs:
        if basis in RELATION_LABELS:
            add(str(a), str(b), basis)
    for a, b in zelfde_nieuws_paren(rows):
        add(a, b, "zelfde_nieuws")
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        buckets.setdefault((_norm(row.get("publisher") or ""), str(row.get("published_at") or "")[:10]), []).append(row)
    for bucket in buckets.values():
        for i, left in enumerate(bucket):
            for right in bucket[i + 1:]:
                if likely_same_publication(left, right):
                    add(left["signal_card_id"], right["signal_card_id"], "zelfde_bron_en_titel")
    return relations


def group_signals(views: list[dict[str, Any]], relations: dict[frozenset, str],
                  same_group: Callable[[dict[str, Any], dict[str, Any]], bool] = lambda a, b: True,
                  hoofd: Callable[[dict[str, Any]], Any] | None = None) -> list[dict[str, Any]]:
    """Voeg signalen over dezelfde publicatie of gebeurtenis samen onder één hoofdregel, op de plek van het eerste lid.

    Het hoofdsignaal is het eerste signaal in de lijst, of met `hoofd` het laagste volgens die sleutel.
    De andere staan onder `related` met hun grond.
    """
    parent = list(range(len(views)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    plek: dict[str, list[int]] = {}
    for i, view in enumerate(views):
        plek.setdefault(view["signal_card_id"], []).append(i)
    for key in relations:
        a, b = tuple(key)
        for i in plek.get(a, []):
            for j in plek.get(b, []):
                i, j = min(i, j), max(i, j)
                if same_group(views[i], views[j]):
                    parent[root(j)] = root(i)
    clusters: dict[int, list[dict[str, Any]]] = {}
    for i, view in enumerate(views):
        clusters.setdefault(root(i), []).append(view)
    result = []
    for members in clusters.values():
        lead = min(members, key=hoofd) if hoofd else members[0]
        related = []
        for other in members:
            if other is lead:
                continue
            bases = [relations[key] for m in members if m is not other
                     and (key := frozenset((m["signal_card_id"], other["signal_card_id"]))) in relations]
            basis = min(bases, key=RELATION_ORDER.index) if bases else "zelfde_bron_en_titel"
            related.append({**other, "relation": basis, "relation_label": RELATION_LABELS[basis]})
        result.append({**lead, "related": related})
    return result
