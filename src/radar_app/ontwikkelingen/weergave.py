"""De weergave van een ontwikkeling: wat het overzicht, het dossier, de Jev-stappen en de schermen van één ontwikkeling lezen.

`bouw_weergave` maakt haar uit de opgeslagen versie en uit de signalen eronder. `OntwikkelingWeergave` omschrijft ieder veld.
De weergave gaat als JSON naar de schermen. Een nieuw veld hoort in de omschrijving; een test vergelijkt de omschrijving met wat de code bouwt.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, TypedDict

from ..ontdubbelen import group_signals
from ..regio import STANDEN, stand
from ..triage_regel import POORT_LEEG
from . import innovatie
from .baseline import card_summary, period_summary, requirement_check
from .definitie import definition_of
from .fase_voorstel import plek_voorstel
from .feiten import feiten
from .herkomst import door_mens
from .kern import (afgewezen_of, deelopgave_telling, fase_of, kern_of, kern_proposal, kern_view, knelpunt_of, mens_plek,
                   met_pad, onderdeel_of, onderdeel_voorstel, opgaven_of, pad_van)
from .plaatsing import BASELINE_ORIGIN, CANDIDATE_ORIGIN, PATTERN_MIN_SIGNALS, PATTERN_MIN_SOURCES, baseline_signal_points, candidate_block_reason
from .richting import richting_per_periode

# Eis voor een baseline-ontwikkeling over twaalf maanden, na de toets over alle signalen.
BASELINE_MIN_SIGNALS = 4
BASELINE_MIN_SOURCES = 2
# Herkomst van een voorstel: uit de baseline over de hele periode, of uit een patroon in de bak. Drempel per herkomst.
HERKOMST = {BASELINE_ORIGIN: "baseline", CANDIDATE_ORIGIN: "patroon"}
DREMPEL = {BASELINE_ORIGIN: (BASELINE_MIN_SIGNALS, BASELINE_MIN_SOURCES), CANDIDATE_ORIGIN: (PATTERN_MIN_SIGNALS, PATTERN_MIN_SOURCES)}


def drempel_voor(baseline: dict[str, Any]) -> tuple[int, int]:
    return DREMPEL.get(baseline.get("origin") or "", (BASELINE_MIN_SIGNALS, BASELINE_MIN_SOURCES))


def stappen_van(view: dict[str, Any]) -> list[dict[str, Any]]:
    """Statuschips per stap van het beoordelingsscherm: titel, definitie, kern, signalen. Alleen uit de gegevens, geen oordeel."""
    definitie, kern = view.get("definitie"), view.get("kern")
    open_ = view["counts"]["voorstel"]
    titel = ("done", "titel bevestigd") if (view.get("version_number") or 1) > 1 else ("check", "titel: AI-voorstel")
    stap_def = ("todo", "definitie ontbreekt") if not definitie else ("done", "definitie gecontroleerd") if door_mens(definitie) else ("check", "definitie: AI-voorstel")
    stap_kern = (("done", "kern bevestigd") if door_mens(kern) else ("check", "kern: voorstel van Jev")) if kern else \
        ("check", "kern: voorstel uit triage") if view.get("kern_voorstel") else ("todo", "kern ontbreekt")
    stap_sig = ("todo", f"{open_} {'signaal' if open_ == 1 else 'signalen'} te controleren") if open_ else ("done", "signalen gecontroleerd") if view["signals"] else ("todo", "geen signalen")
    return [{"stap": naam, "status": status, "label": label} for naam, (status, label) in
            (("titel", titel), ("definitie", stap_def), ("kern", stap_kern), ("signalen", stap_sig))]


@dataclass(frozen=True)
class Signaalbeeld:
    """Wat het overzicht één keer uit de opslag leest. Iedere weergave rekent met hetzelfde beeld."""

    placements: dict[str, dict[str, Any]]  # de actuele plaatsing per signaal
    cards: dict[str, dict[str, Any]]  # de signaalkaart per geplaatst signaal
    rows: dict[str, dict[str, Any]]  # de rij uit de signalenlijst per signaal: titel, uitgever, datum
    relaties: dict[frozenset, str]  # per paar signalen de grond om ze als één nieuwsfeit te tellen (`ontdubbelen`)
    triage: dict[str, dict[str, Any]]  # de triage per geplaatst signaal: deelopgaven, fase en poort
    eerder: date  # de peildatum voor `plek_eerder`
    geschiedenis: dict[str, list[dict[str, Any]]]  # per ontwikkeling wat er gebeurde, nieuwste eerst
    gegroepeerd: Callable[[list[str], dict[str, dict[str, Any]]], list[dict[str, Any]]]  # signalen per publicatie of gebeurtenis


class Tellingen(TypedDict):
    akkoord: int
    voorstel: int


class Drempel(TypedDict):
    signalen: int
    bronnen: int


class _Weergave(TypedDict):
    # De opgeslagen versie.
    baseline_id: str
    status: str  # een waarde van `OntwikkelingStatus`
    origin: str | None
    herkomst: str  # baseline, patroon, mens of anders
    version_number: int | None
    created_at: Any
    updated_at: Any
    title: str | None
    change_sentence: str | None
    rationale: str | None
    unknowns: list[Any]
    demo: bool
    toets_bestaand: Any
    definitie: dict[str, Any] | None
    knelpunt: dict[str, Any] | None
    innovatie: Any
    beschrijving: Any
    duiding: Any
    bakscore: Any
    opgaven_afgewezen: list[str]  # deelopgaven waarvan een mens zei: deze ontwikkeling raakt haar niet
    opgaven_jev: Any  # de laatste uitkomst van de Jev-stap opgaven
    beleid_jev: Any  # de laatste uitkomst van de Jev-stap beleid
    briefing_jev: Any  # de laatste uitkomst van de Jev-stap briefing

    # Kern en plek op de X-curve.
    kern: dict[str, Any] | None  # de opgeslagen kern, met de namen uit de kaart
    kern_voorstel: dict[str, Any] | None  # zonder opgeslagen kern: het voorstel uit de triage van de signalen
    opgaven: list[dict[str, Any]]  # de geraakte deelopgaven, hoofdopgave eerst, ieder met `plek`, `plek_eerder` en `plek_internationaal`
    fase: dict[str, Any] | None  # de plek van de hoofdopgave, alleen als een mens haar bevestigde
    fase_voorstel: dict[str, Any] | None  # de plek van de hoofdopgave uit de Nederlandse signalen, zolang geen mens bevestigde
    fase_internationaal: dict[str, Any] | None  # dezelfde telling over de internationale signalen; telt niet mee voor de plek
    innovatie_voorstel: Any  # zonder opgeslagen innovatie: het voorstel uit de triage
    per_deelopgave: dict[str, int]  # het aantal signalen per deelopgave volgens de triage

    # De signalen eronder.
    signals: list[dict[str, Any]]  # de signalen met plaatsing voorstel of akkoord
    nieuwsfeiten: list[list[str]]  # per nieuwsfeit de signalen, het hoofdsignaal eerst
    counts: Tellingen
    standen: dict[str, int]  # het aantal signalen per stand: nederland en internationaal
    feiten: dict[str, Any]  # de feiten uit de signalen met akkoord
    richting: dict[str, Any]  # de richting van de Nederlandse signalen in de periode `since`
    richting_alles: dict[str, Any]  # dezelfde telling over alle Nederlandse signalen
    richting_internationaal: dict[str, Any]  # dezelfde telling over alle internationale signalen
    period: dict[str, Any]  # wat in de periode is bijgekomen, per maand en sinds `since`
    requirement_check: dict[str, Any]  # de toets of de signalen met akkoord de ontwikkeling dragen
    blocked_reason: str | None  # waarom dit voorstel nog niet gevolgd kan worden
    drempel: Drempel  # de eis voor `blocked_reason`

    # Voor het scherm.
    history: list[dict[str, Any]]  # de laatste 40 gebeurtenissen
    stappen: list[dict[str, Any]]  # de status per stap van het beoordelingsscherm


class OntwikkelingWeergave(_Weergave, total=False):
    dossier: dict[str, Any]  # alleen bij een gevolgde ontwikkeling; het overzicht voegt het toe


def bouw_weergave(baseline: dict[str, Any], beeld: Signaalbeeld, since: date | None) -> OntwikkelingWeergave:
    """De weergave van één ontwikkeling: haar opgeslagen versie, aangevuld met wat uit haar signalen volgt. Geen modelaanroep."""
    points = baseline_signal_points(baseline["baseline_id"], beeld.placements, beeld.cards, card_summary)
    for point in points:
        row = beeld.rows.get(point["signal_card_id"]) or {}
        point["publisher"] = row.get("publisher") or point.get("publisher")
        point["title"] = row.get("title") or point.get("title")
        poort = (beeld.triage.get(point["signal_card_id"]) or {}).get("poort") or POORT_LEEG
        point["stand"] = stand(beeld.cards.get(point["signal_card_id"]) or {}, poort["soort"])
    carried = [p for p in points if p["placement_status"] == "akkoord"]
    # Eén nieuwsfeit per bundel: het signaal met akkoord voorop, anders de eerste publicatie.
    bundels = group_signals(points, beeld.relaties, hoofd=lambda p: (p["placement_status"] != "akkoord", p["published_at"] or "9999"))
    hoofden = {b["signal_card_id"] for b in bundels}
    # Alleen de Nederlandse stand bepaalt plek en richting; de internationale staat ernaast als vergelijking (regio.stand).
    stemmen = {s: [p for p in points if p["signal_card_id"] in hoofden and p["stand"] == s] for s in STANDEN}
    punten = {s: [p for p in points if p["stand"] == s] for s in STANDEN}
    content = baseline.get("content") or {}
    kern = kern_of(baseline)
    matched = [list((beeld.triage.get(p["signal_card_id"]) or {}).get("matched_ids") or []) for p in points]
    soorten = [[e.get("event_type") for e in (beeld.cards.get(p["signal_card_id"]) or {}).get("event_mentions") or [] if isinstance(e, dict)]
               for p in points]
    anker = innovatie.van(baseline)
    voorstel = None if kern else kern_proposal(baseline, matched, soorten)
    # Het onderdeel van de kern: bevestigd door de mens, anders uit de gebeurtenissen (of de bak) als voorstel.
    onderdeel = onderdeel_of(kern or voorstel) or onderdeel_voorstel(soorten, (kern or voorstel or {}).get("deelopgave"))[0]
    if kern and not kern.get("onderdeel"):
        kern = {**kern, "onderdeel": onderdeel}
    # Per geraakte deelopgave een plek op de X-curve: van de mens, anders de meerderheid van de fasen die Jev per Nederlands signaal koos.
    # `plek_internationaal` is dezelfde telling over de internationale signalen; zij telt niet mee voor de plek.
    # `plek_eerder` is het voorstel uit de signalen tot EERDER_DAGEN geleden: zo ziet de lezer de beweging.
    # Een fase die vroeger op de ontwikkeling zelf werd bevestigd, geldt als plek van de hoofdopgave zonder eigen plek.
    # De fase van de ontwikkeling is de plek van de hoofdopgave. Het pad van iedere plek volgt uit haar kant en het onderdeel van de kern.
    hoofd = (kern or voorstel or {}).get("deelopgave")
    oude_fase = fase_of(baseline)

    def plek(deel: str, opgeslagen: dict[str, Any] | None) -> dict[str, Any]:
        gevonden = opgeslagen or (mens_plek(deel, oude_fase, onderdeel) if oude_fase and deel == hoofd else None) \
            or plek_voorstel(deel, stemmen["nederland"], beeld.triage, onderdeel=onderdeel)
        return {**gevonden, "pad": pad_van(onderdeel, gevonden.get("kant"))}

    opgaven = [{**o, "plek": plek(o["deelopgave"], o.get("plek")),
                "plek_eerder": plek_voorstel(o["deelopgave"], stemmen["nederland"], beeld.triage, beeld.eerder, onderdeel=onderdeel),
                "plek_internationaal": plek_voorstel(o["deelopgave"], stemmen["internationaal"], beeld.triage, onderdeel=onderdeel)}
               for o in opgaven_of(baseline)]
    hoofd_plek = next((o["plek"] for o in opgaven if o["deelopgave"] == hoofd), None) or (plek(hoofd, None) if hoofd else None)
    hoofd_internationaal = next((o["plek_internationaal"] for o in opgaven if o["deelopgave"] == hoofd), None) \
        or (plek_voorstel(hoofd, stemmen["internationaal"], beeld.triage, onderdeel=onderdeel) if hoofd else None)
    fase = hoofd_plek if door_mens(hoofd_plek) else None
    fase_voorgesteld = hoofd_plek if not fase and hoofd_plek and hoofd_plek["fase"] else None
    kant_plek = (hoofd_plek or {}).get("kant")
    kern, voorstel = met_pad(kern, kant_plek), met_pad(voorstel, kant_plek)
    min_signals, min_sources = drempel_voor(baseline)
    kern_getoond, voorstel_getoond = kern_view(kern), kern_view(voorstel)
    # De kant van het pad bepaalt of een stop remt of juist versterkt (begrippen.richting.uit_gebeurtenis).
    kant = (kern_getoond or voorstel_getoond or {}).get("pad_kant")
    uit = {
        "kern": kern_getoond, "kern_voorstel": voorstel_getoond, "knelpunt": knelpunt_of(baseline),
        "opgaven": opgaven, "opgaven_afgewezen": afgewezen_of(baseline), "opgaven_jev": content.get("opgaven_jev"),
        "beleid_jev": content.get("beleid_jev"), "briefing_jev": content.get("briefing_jev"),
        "per_deelopgave": dict(deelopgave_telling(matched)),
        "fase": fase, "fase_voorstel": fase_voorgesteld,
        "fase_internationaal": hoofd_internationaal if hoofd_internationaal and hoofd_internationaal["fase"] else None,
        "standen": {s: len(punten[s]) for s in STANDEN},
        "innovatie": anker,
        "innovatie_voorstel": None if anker else innovatie.voorstel(
            [(beeld.triage.get(p["signal_card_id"]) or {}).get("poort") or POORT_LEEG for p in points]),
        "beschrijving": content.get("beschrijving"), "duiding": content.get("duiding"), "bakscore": content.get("bakscore"),
        "feiten": feiten(points, beeld.cards),
        # Richting van de Nederlandse stand in de periode (Nieuw sinds) voor het bord en de summary; over alle signalen met akkoord voor het dossier.
        "richting": richting_per_periode(punten["nederland"], beeld.cards, since, kant),
        "richting_alles": richting_per_periode(punten["nederland"], beeld.cards, None, kant),
        "richting_internationaal": richting_per_periode(punten["internationaal"], beeld.cards, None, kant),
        "baseline_id": baseline["baseline_id"], "status": baseline["status"], "origin": baseline.get("origin"),
        "herkomst": HERKOMST.get(baseline.get("origin") or "", "mens" if baseline.get("origin") == "mens" else "anders"),
        "title": content.get("title"), "change_sentence": content.get("change_sentence"),
        "rationale": content.get("rationale"), "unknowns": content.get("unknowns") or [], "demo": bool(content.get("demo")),
        "toets_bestaand": content.get("toets_bestaand"),
        "definitie": definition_of(baseline),
        "version_number": baseline.get("version_number"), "created_at": baseline.get("created_at"), "updated_at": baseline.get("updated_at"),
        "signals": points,
        "nieuwsfeiten": [[b["signal_card_id"], *(r["signal_card_id"] for r in b["related"])] for b in bundels],
        "counts": {"akkoord": len(carried), "voorstel": len(points) - len(carried)},
        "requirement_check": requirement_check(carried, {}),
        "period": period_summary(points, since),
        "blocked_reason": candidate_block_reason(beeld.gegroepeerd([p["signal_card_id"] for p in points], beeld.rows),
                                                 min_signals, min_sources),
        "drempel": {"signalen": min_signals, "bronnen": min_sources},
        "history": beeld.geschiedenis.get(baseline["baseline_id"], [])[:40],
    }
    uit["stappen"] = stappen_van(uit)
    return uit
