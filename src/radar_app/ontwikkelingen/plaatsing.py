"""Plaatsing van relevante signalen onder te volgen ontwikkelingen (baselines).

Werkwijze (besluit productontwerper, 26 september 2026):

- Ieder signaal dat volgens de triage aanhaakt, wordt getoetst tegen de te
  volgen ontwikkelingen en de open kandidaten. De AI stelt één ontwikkeling
  voor, met rol, reden en een letterlijke bronpassage, of zegt "past nergens".
- Een voorstel wacht op een mens: akkoord, verplaatsen, weghalen of niet relevant.
- Een signaal dat nergens past, gaat in de bak. De bak wordt opnieuw getoetst
  zodra er een ontwikkeling bijkomt of verandert. Daarnaast zoekt de AI in de
  bak naar een nieuw patroon; dat wordt een kandidaat-ontwikkeling.
- Een opgavespecialist zet een vinkje bij een kandidaat. Die wordt dan een te
  volgen ontwikkeling, met de signalen die hij heeft laten staan.

Codeboek (29 september 2026, zie `definitie.py`): iedere ontwikkeling heeft een
definitie met object, verandering, ankers en grenzen. De toets deelt een signaal alleen in als
het een anker van die definitie laat zien, met een letterlijke bronpassage. Een relevant signaal
zonder concrete stap, of een toestand of knelpunt, hoort niet onder een ontwikkeling. Het gaat
niet in de bak. Nieuwe ontwikkelingen ontstaan in een vaste volgorde: eerst definiëren, dan alle
signalen uit de bak opnieuw indelen, dan de drempel.

De AI accepteert nooit zelf. Een menselijk oordeel wordt niet overschreven.
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal
from enum import StrEnum
from typing import Any, Callable, Collection, Mapping
from uuid import uuid4

from .definitie import (DEFINE_BATCH, DEFINE_INSTRUCTIONS, DEFINE_MAX_SIGNALS, DEFINE_PROCEDURE, DEFINE_SCHEMA,
                                   DISCOVERY_PROCEDURE, MERGE_PROCEDURE, NO_DEVELOPMENT_KINDS, NO_DEVELOPMENT_LABELS,
                                   compact_definition, compact_rejected, definition_of, discover, normalise_defined)
from ..ontdubbelen import group_signals, signal_relations
from ..openrouter_transport import OpenRouterTransportError
from .bestaand_jev import bestaand_question, bestaand_state, frozen_voor_run, lees_bestaand
from .jev import JevVraagError, vraag_jev
from .kern import clip, signal_deelopgaven
from . import innovatie
from .plaatsing_jev import JevPlacement, JevPlacementError, frozen_for_run, new_run_id, toestand_uitkomst
from ..kaart_context import huidige_kaartenset, toetsvragen
from ..triage_regel import POORT_LEEG, Poort
from ..taalmodel import InputTooLarge, TaalmodelFout, build_frozen, estimated_input_tokens, resolve_profile, run_recorded
from ..statussen import AiRunStatus
from ..storage_core import StorageBudgetError


PLACEMENT_PROCEDURE = "signal-placement-v2"
PLACEMENT_BATCH_SIZE = 8
PLACEMENT_MAX_PER_RUN = 80
# De bak kan groot worden. De ontdekstap leest hoogstens zoveel signalen, de nieuwste eerst.
PATTERN_MAX_SIGNALS = 200
PATTERN_MIN_NEW = 3
PATTERN_MAX = 5
ROLES = ("supporting", "contradicting", "nuancing")
ROLE_LABELS = {"supporting": "versterkt", "contradicting": "spreekt tegen", "nuancing": "nuanceert"}
OUTCOMES = ("past", "past_nergens", "geen_ontwikkeling", "onvoldoende_info", "toestand")
# B4: een toestand- of knelpuntsignaal blijft in de bak (status bak), zodat het meetelt bij een latere
# ontwikkeling of in de knelpuntenlaag.
TOESTAND_REASON = "Toestand of knelpunt, geen stap. Blijft in de bak."
NO_DEVELOPMENT_REASON = "Hoort niet onder een ontwikkeling: {label}."
RELEVANT_OUTCOME = "haakt_aan"
PATTERN_TASK = ("Deze signalen passen onder geen bestaande ontwikkeling. Zoek of groepen signalen samen op een nieuwe verandering wijzen. "
                "Na de toets houdt een nieuwe ontwikkeling alleen stand met minstens 2 afzonderlijke meldingen uit 2 bronnen.")
TARGET_STATUSES = {"accepted", "proposed"}

# De soort uit de poort kiest de route bij de plaatsing. De tabel staat in de kaart (toets.plaatsing.route_per_soort);
# de code kent alleen deze twee routes.
TOESTAND, KIEZEN = "toestand", "kiezen"
ROUTES = (TOESTAND, KIEZEN)
ZONDER_SOORT = "onbekend"


def _routetabel(tabel: Mapping[str, str]) -> dict[str | None, str]:
    """De route per soort. Een route die de code niet kent, stopt de import met een duidelijke fout."""
    onbekend = {soort: route for soort, route in tabel.items() if route not in ROUTES}
    if onbekend:
        raise ValueError(f"toets.plaatsing.route_per_soort noemt een route die de code niet kent: {onbekend}. Kies uit {', '.join(ROUTES)}.")
    return {(None if soort == ZONDER_SOORT else soort): route for soort, route in tabel.items()}


ROUTE_PER_SOORT = _routetabel(toetsvragen(huidige_kaartenset(), "plaatsing")["route_per_soort"]["tabel"])


def route_van(poort: Poort) -> str:
    """De route van een signaal bij de plaatsing. De kaartcontrole eist een regel per soort plus onbekend."""
    return ROUTE_PER_SOORT[poort["soort"]]


def toestand_signaal(poort: Poort, placement: dict[str, Any] | None) -> bool:
    """Een toestand- of knelpuntsignaal: volgens de poort, of volgens zijn plaatsing."""
    return route_van(poort) == TOESTAND or is_toestand(placement)


def blijft_staan(placement: dict[str, Any] | None) -> bool:
    """Een plaatsing die de toets niet opnieuw bevraagt: al een toestand, of een besluit van een mens."""
    return is_toestand(placement) or (placement or {}).get("origin") == "mens"

# Randvoorwaarden (besluit productontwerper, 27 september 2026):
# - Een plaatsing vraagt een letterlijke bronpassage, een benoemde overeenkomst met de
#   veranderingszin en een zekerheid van minstens PLACEMENT_MIN_CONFIDENCE.
# - Een nieuwe ontwikkeling ontstaat alleen uit signalen: minstens PATTERN_MIN_SIGNALS
#   signalen uit minstens PATTERN_MIN_SOURCES verschillende bronnen.
# - Alleen patronen uit signalen (herkomst ai_pattern) zijn kandidaat op Te beoordelen.
PLACEMENT_MIN_CONFIDENCE = 0.6
PATTERN_MIN_SIGNALS = 2
PATTERN_MIN_SOURCES = 2
CANDIDATE_ORIGIN = "ai_pattern"
# Een baseline die AI uit alle relevante signalen voorstelt. Een mens valideert haar op Ontwikkelingen.
BASELINE_ORIGIN = "ai_baseline"


def is_target(baseline: dict[str, Any]) -> bool:
    """Gevolgde ontwikkelingen en nieuwe ontwikkelingen die uit signalen zijn ontstaan."""
    return baseline.get("status") == "accepted" or (
        baseline.get("status") == "proposed" and baseline.get("origin") in {CANDIDATE_ORIGIN, BASELINE_ORIGIN})


def candidate_block_reason(signals: list[dict[str, Any]], min_signals: int = PATTERN_MIN_SIGNALS,
                           min_sources: int = PATTERN_MIN_SOURCES) -> str | None:
    """Waarom een nieuwe ontwikkeling (nog) niet gevolgd kan worden.

    `signals` zijn gegroepeerde regels (zie `group_signals`): signalen over dezelfde
    publicatie of gebeurtenis tellen samen als één melding. De baseline vraagt meer
    meldingen dan een nieuwe ontwikkeling (zie `ontwikkeling.py`).
    """
    members = [m for s in signals for m in (s, *(s.get("related") or []))]
    sources = {str(m.get("publisher") or "").strip().lower() for m in members} - {"", "onbekend"}
    if len(signals) < min_signals:
        return (f"Te weinig signalen: deze ontwikkeling vraagt minstens {min_signals} afzonderlijke meldingen. "
                "Signalen over dezelfde publicatie of gebeurtenis tellen als één.")
    if len(sources) < min_sources:
        return f"Te weinig bronnen: deze ontwikkeling vraagt signalen uit minstens {min_sources} verschillende bronnen."
    return None


# ---------------------------------------------------------------------- invoer


def signal_brief(row: dict[str, Any], passages: list[dict[str, str]]) -> dict[str, Any]:
    """Compacte weergave van één signaal voor het model.

    De ankers van een ontwikkeling worden getoetst aan deze velden: gebeurtenissen (soort, stap, status),
    onderwerpen (technologie en toepassing uit de kaart), de innovatie die de poort koos en de letterlijke passages.
    """
    triage = row.get("triage") or {}
    poort = triage.get("poort") or POORT_LEEG
    return {
        "id": row["signal_card_id"],
        "titel": clip(row.get("title"), 160),
        "datum": row.get("published_at"),
        "bron": row.get("publisher"),
        "samenvatting": clip(row.get("summary"), 400),
        "gebeurtenissen": [clip(" · ".join(filter(None, (e.get("type"), e.get("change"), e.get("status")))), 200)
                           for e in (row.get("events") or [])[:3] if isinstance(e, dict)],
        "onderwerpen": [clip(topic, 80) for topic in (row.get("topics") or [])[:4]],
        "innovatie": innovatie.namen(poort["innovaties"]),
        "opgaven_en_mechanismen": list(triage.get("matched_ids") or [])[:8],
        "passages": passages[:3],
    }


def discovery_brief(row: dict[str, Any]) -> dict[str, Any]:
    """Het signaal voor de ontdekstap: zonder passages, zodat meer signalen in één aanroep passen."""
    return {k: v for k, v in signal_brief(row, []).items() if k != "passages"}


def target_brief(baseline: dict[str, Any], examples: list[str], removed: list[dict[str, str]] | None = None,
                 innovatie_ids: list[str] | None = None) -> dict[str, Any]:
    """Eén ontwikkeling uit het codeboek, zoals de toets haar ziet.

    Met definitie: object, ankers en grenzen. Zonder definitie toetst het model op de veranderingszin.
    Signalen die een mens bij deze ontwikkeling weghaalde, gaan mee als tegenvoorbeeld.
    """
    content = baseline.get("content") or {}
    definition = definition_of(baseline)
    brief = {
        "id": baseline["baseline_id"],
        "titel": clip(content.get("title"), 160),
        "verandering": clip(content.get("change_sentence"), 300),
        "status": "te volgen" if baseline.get("status") == "accepted" else "kandidaat",
    }
    if definition:
        brief.update(object=definition.get("object"), ankers=[{"id": a["id"], "tekst": a["tekst"]} for a in definition["ankers"]],
                     grenzen=[clip(text, 160) for text in definition.get("grenzen") or []])
    else:
        brief["ankers"] = []
    if innovatie_ids:
        brief["innovatie"] = innovatie.namen(innovatie_ids)
    brief["voorbeeldsignalen"] = [clip(title, 100) for title in examples[:2]]
    if removed:
        brief["weggehaald_door_mens"] = [{"titel": clip(r.get("titel"), 100), "reden": clip(r.get("reden"), 120)} for r in removed[:2]]
    return brief


PLACEMENT_SCHEMA = {
    "schema_version": PLACEMENT_PROCEDURE,
    "type": "object",
    "required": ["plaatsingen"],
    "plaatsing_fields": {
        "signaal_id": "exacte id uit de invoer; ieder signaal precies één keer",
        "uitkomst": "past | past_nergens | geen_ontwikkeling | onvoldoende_info",
        "ontwikkeling_id": "exacte id van één ontwikkeling uit de invoer; alleen bij past",
        "anker_id": "id van het anker van die ontwikkeling dat het signaal laat zien, bijvoorbeeld A2; alleen bij past; leeg als de ontwikkeling geen ankers heeft",
        "rol": "supporting | contradicting | nuancing; alleen bij past",
        "overeenkomst": "alleen bij past: het object en de stap die het signaal meldt, in eigen woorden",
        "soort": f"alleen bij geen_ontwikkeling: {' | '.join(NO_DEVELOPMENT_KINDS)}",
        "reden": "één of twee korte zinnen: waarom deze uitkomst",
        "bronpassage": "letterlijke zin of zinsdeel uit de passages van dit signaal die de plaatsing draagt; alleen bij past",
        "zekerheid": "getal tussen 0 en 1",
    },
}

PLACEMENT_TASK = "Deel ieder signaal in bij één ontwikkeling uit het codeboek, of zeg waarom het nergens past."

PLACEMENT_INSTRUCTIONS = (
    "Je deelt signalen in bij ontwikkelingen uit een codeboek. Een ontwikkeling heeft een object, een verandering, ankers en grenzen. "
    "Werk per signaal in deze volgorde. "
    "1) Meldt het signaal een concrete stap? Een stap is een investering, productie, fabriek, toelating, wet of regel, verkoop, lancering, "
    "samenwerking met een concreet doel, stopzetting of een cijfer. Is er geen stap, kies dan 'geen_ontwikkeling' met soort 'geen_verandering'. "
    "Beschrijft het signaal alleen een toestand of knelpunt, kies dan 'geen_ontwikkeling' met soort 'toestand_of_knelpunt'. "
    "2) Zoek de ontwikkeling met hetzelfde object: hetzelfde product, dezelfde technologie in dezelfde toepassing, dezelfde grondstof of regel. "
    "Hetzelfde woord (zoals 'fermentatie'), hetzelfde bedrijf of dezelfde technologie in een andere toepassing is niet genoeg. "
    "3) Kies het anker van die ontwikkeling dat het signaal laat zien. Geef de letterlijke zin uit de passages die dat anker draagt. Verzin geen tekst. "
    "Valt het signaal onder een grens van de ontwikkeling of lijkt het op een voorbeeld onder 'weggehaald_door_mens', dan past het daar niet. "
    "Heeft een ontwikkeling geen ankers, toets dan op de veranderingszin en laat anker_id leeg. "
    "4) Kies 'past' alleen als stap 2 en 3 lukken. Kies anders 'past_nergens' als het signaal wel een stap meldt, "
    "of 'onvoldoende_info' als het signaal te weinig zegt. "
    "Geef bij 'past' de rol: supporting (versterkt), contradicting (spreekt tegen) of nuancing (nuanceert). "
    "Een aankondiging is geen realisatie; zeg dat in de reden. "
    "Kies bij twijfel tussen twee ontwikkelingen de ontwikkeling waarvan een anker het meest direct wordt geraakt. "
    "Plaats een signaal nooit bij een ontwikkeling waar een mens het eerder weghaalde. "
    "Schrijf kort, in normaal Nederlands en actief. Geef geen beleidsadvies."
)


# ---------------------------------------------------------------------- uitvoer
def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().casefold()


def passage_found(passage: str, sources: list[dict[str, str]]) -> bool:
    needle = _norm(passage).strip(" .\"'“”‘’")
    return len(needle) >= 12 and any(needle in _norm(p.get("tekst", "")) for p in sources)


def normalise_placements(output: Any, signals: list[dict[str, Any]], targets: dict[str, dict[str, str]] | set[str],
                         excluded: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Controleer het modelantwoord. Onbekende of dubbele ID's vallen weg; een ontbrekend signaal blijft ongetoetst.

    `targets` koppelt iedere ontwikkeling aan haar ankers (id → tekst). Heeft een ontwikkeling ankers, dan telt
    een plaatsing alleen met een anker van die ontwikkeling.
    """
    if not isinstance(output, dict) or not isinstance(output.get("plaatsingen"), list):
        raise TaalmodelFout("Het model gaf geen lijst met plaatsingen terug.")
    anchors = targets if isinstance(targets, dict) else {t: {} for t in targets}
    by_id = {s["id"]: s for s in signals}
    result: dict[str, dict[str, Any]] = {}
    for item in output["plaatsingen"]:
        if not isinstance(item, dict):
            continue
        card_id = str(item.get("signaal_id") or "")
        if card_id not in by_id or card_id in result:
            continue
        outcome = "past_nergens" if item.get("uitkomst") == "past_niet" else item.get("uitkomst")
        outcome = outcome if outcome in OUTCOMES else "onvoldoende_info"
        target = str(item.get("ontwikkeling_id") or "")
        anchor_id = str(item.get("anker_id") or "").strip().upper()
        role = item.get("rol") if item.get("rol") in ROLES else None
        reason = clip(item.get("reden"), 600)
        passage = clip(item.get("bronpassage"), 600)
        confidence = item.get("zekerheid")
        confidence = float(confidence) if isinstance(confidence, (int, float)) and not isinstance(confidence, bool) else None
        match = clip(item.get("overeenkomst"), 300)
        kind = item.get("soort") if item.get("soort") in NO_DEVELOPMENT_KINDS else None
        notes = []
        found = bool(passage) and passage_found(passage, by_id[card_id].get("passages") or [])
        if outcome == "past":
            if target not in anchors:
                outcome, notes = "onvoldoende_info", ["Het model koos een ontwikkeling die niet in de invoer stond."]
            elif target in excluded.get(card_id, []):
                outcome, notes = "past_nergens", ["Een mens haalde dit signaal eerder onder deze ontwikkeling weg."]
            elif anchors[target] and anchor_id not in anchors[target]:
                outcome, notes = "onvoldoende_info", ["Het model noemde geen anker van deze ontwikkeling. Niet geplaatst."]
            elif not reason or not match:
                outcome, notes = "onvoldoende_info", ["Het model noemde niet welk deel van de ontwikkeling het signaal laat zien. Niet geplaatst."]
            elif not found:
                outcome, notes = "onvoldoende_info", ["Geen letterlijke bronpassage die de plaatsing draagt. Niet geplaatst."]
            elif confidence is None or confidence < PLACEMENT_MIN_CONFIDENCE:
                outcome, notes = "onvoldoende_info", [f"Zekerheid onder {round(PLACEMENT_MIN_CONFIDENCE * 100)}%. Niet geplaatst."]
        elif outcome == "geen_ontwikkeling" and kind is None:
            # Zonder soort is 'hoort niet onder een ontwikkeling' niet uitgelegd. Dan blijft het signaal in de bak.
            outcome, notes = "past_nergens", ["Het model noemde niet waarom dit signaal niet onder een ontwikkeling hoort."]
        anchor = anchors.get(target, {}).get(anchor_id) if outcome == "past" else None
        if outcome == "past":
            reason = f"{f'Anker: {anchor}. ' if anchor else ''}Raakt: {match}. {reason}"
        result[card_id] = {
            "signal_card_id": card_id,
            "outcome": outcome,
            "baseline_id": target if outcome == "past" else None,
            "anchor_id": anchor_id if anchor else None,
            "anchor": anchor,
            "kind": kind if outcome == "geen_ontwikkeling" else None,
            "role": (role or "supporting") if outcome == "past" else None,
            "rationale": reason or None,
            "passage": passage if found and outcome == "past" else None,
            "confidence": confidence,
            "notes": notes,
        }
    return list(result.values())


def placement_item(result: dict[str, Any], run_id: str | None) -> dict[str, Any]:
    """Zet een getoetst signaal om in een plaatsingsversie: voorstel, bak of geen ontwikkeling."""
    note = " ".join(result.get("notes") or []) or None
    base = {"signal_card_id": result["signal_card_id"], "rationale": result.get("rationale"), "confidence": result.get("confidence"),
            "origin": "ai", "run_id": run_id}
    if result["outcome"] == "past":
        return {**base, "status": "voorstel", "baseline_id": result["baseline_id"], "role": result["role"],
                "passage": result.get("passage"), "reason": note, "uitkomst": "past"}
    if result["outcome"] == "geen_ontwikkeling":
        label = NO_DEVELOPMENT_LABELS.get(result.get("kind"), "geen verandering")
        return {**base, "status": "geen_ontwikkeling", "reason": " ".join(filter(None, (NO_DEVELOPMENT_REASON.format(label=label), note))),
                "uitkomst": "toestand" if result.get("kind") == "toestand_of_knelpunt" else "geen_verandering"}
    if result["outcome"] == "toestand":
        return {**base, "status": "bak", "reason": " ".join(filter(None, (TOESTAND_REASON, note))), "uitkomst": "toestand",
                "knelpuntsoort": (result.get("knelpuntsoort") or {}).get("id")}
    reason = {"past_nergens": "Past onder geen bestaande ontwikkeling.", "onvoldoende_info": "Het signaal zegt te weinig voor een plaatsing."}[result["outcome"]]
    return {**base, "status": "bak", "reason": " ".join(filter(None, (reason, note))), "uitkomst": result["outcome"]}


def _lege_stats() -> dict[str, Any]:
    return {"status": "succeeded", "not_checked": 0, "run_ids": [], "model_calls": 0, "cost": 0.0}


_STATUS_RANG = ("succeeded", "partial", "budget_stop")


def _tel_op(een: dict[str, Any], twee: dict[str, Any]) -> dict[str, Any]:
    """Voeg de telling van twee routes samen; de zwaarste status wint."""
    samen = {**_lege_stats(), "status": max((een["status"], twee["status"]), key=_STATUS_RANG.index),
             "not_checked": een["not_checked"] + twee["not_checked"], "run_ids": een["run_ids"] + twee["run_ids"],
             "model_calls": een["model_calls"] + twee["model_calls"], "cost": een["cost"] + twee["cost"]}
    errors = (een.get("errors") or []) + (twee.get("errors") or [])
    if errors:
        samen["errors"] = errors
    return samen


class SignaalPlek(StrEnum):
    """Waar een signaal na zijn laatste plaatsing echt staat. Wees: geplaatst onder een ontwikkeling die niet meer telt."""

    ONDER_ONTWIKKELING = "onder_ontwikkeling"
    WEES = "wees"
    BAK = "bak"
    GEEN_ONTWIKKELING = "geen_ontwikkeling"
    NIET_RELEVANT = "niet_relevant"


# Een wees gaat terug in de bak: de AI toetst hem opnieuw.
IN_DE_BAK = frozenset({SignaalPlek.BAK, SignaalPlek.WEES})
WEES_REDEN = "De ontwikkeling waaronder dit signaal stond, volgen we niet (meer). AI toetst het signaal opnieuw."


def signaal_plek(placement: dict[str, Any] | None, live: Collection[str]) -> SignaalPlek | None:
    """De plek van een signaal. `live` zijn de ontwikkelingen die tellen; zonder plaatsing is er geen plek."""
    if not placement:
        return None
    if placement["status"] in {"voorstel", "akkoord"}:
        return SignaalPlek.ONDER_ONTWIKKELING if placement.get("baseline_id") in live else SignaalPlek.WEES
    return SignaalPlek(placement["status"])


def is_toestand(placement: dict[str, Any] | None) -> bool:
    """Een toestand- of knelpuntsignaal: met een soort knelpunt, of de AI-toets zei toestand."""
    return bool(placement) and (bool(placement.get("knelpuntsoort")) or placement.get("uitkomst") == "toestand")


# ---------------------------------------------------------------------- overzicht
def _signal_view(row: dict[str, Any]) -> dict[str, Any]:
    triage = row.get("triage") or {}
    return {key: row.get(key) for key in ("signal_card_id", "title", "summary", "publisher", "url", "published_at", "arrived_at")} | {
        "triage_ids": list(triage.get("matched_ids") or []), "triage_source": triage.get("source")}


def _total(groups: list[dict[str, Any]]) -> int:
    return sum(1 + len(item.get("related") or []) for item in groups)


def build_overview(rows: list[dict[str, Any]], placements: dict[str, dict[str, Any]], baselines: list[dict[str, Any]],
                   checks: dict[str, dict[str, Any]], stored_relations: list[tuple[str, str, str]] | None = None) -> dict[str, Any]:
    """Stel de pagina Te beoordelen samen. Geen modelaanroep.

    `rows` zijn de signalen die volgens de triage aanhaken; een geplaatst signaal
    blijft zichtbaar, ook als de triage later verandert. Signalen over dezelfde
    publicatie of gebeurtenis staan samen onder één regel (`related`); de tellingen
    blijven per signaal.
    """
    by_id = {row["signal_card_id"]: row for row in rows}
    live = {b["baseline_id"]: b for b in baselines if is_target(b)}
    counts = {b_id: {"akkoord": 0, "voorstel": 0} for b_id in live}
    proposals, bin_items, not_relevant, unchecked, no_development = [], [], [], [], []
    candidate_signals: dict[str, list[dict[str, Any]]] = {b_id: [] for b_id, b in live.items()
                                                         if b["status"] == "proposed" and b.get("origin") == CANDIDATE_ORIGIN}
    # Signalen onder een voorgestelde baseline worden op Ontwikkelingen gevalideerd, niet hier.
    baseline_proposals = {b_id for b_id, b in live.items() if b["status"] == "proposed" and b.get("origin") == BASELINE_ORIGIN}
    for card_id in sorted(set(by_id) | set(placements)):
        placement = placements.get(card_id)
        row = by_id.get(card_id) or {"signal_card_id": card_id, "title": card_id}
        view = {**_signal_view(row), **(checks.get(card_id) or {"ai_checks": 0, "last_ai_check_at": None, "removed_from": []})}
        if placement is None:
            unchecked.append(view)
            continue
        view["placement"] = placement
        status, target = placement["status"], placement.get("baseline_id")
        plek = signaal_plek(placement, live)
        if plek is SignaalPlek.ONDER_ONTWIKKELING:
            if target in baseline_proposals:
                continue
            counts[target][status] += 1
            if target in candidate_signals:
                candidate_signals[target].append(view)
            elif status == "voorstel":
                proposals.append(view)
        elif plek is SignaalPlek.WEES:
            bin_items.append({**view, "bin_reason": WEES_REDEN})
        elif plek is SignaalPlek.BAK:
            bin_items.append({**view, "bin_reason": placement.get("reason") or placement.get("rationale") or "Past nog onder geen ontwikkeling."})
        elif plek is SignaalPlek.GEEN_ONTWIKKELING:
            no_development.append({**view, "bin_reason": placement.get("reason") or "Hoort niet onder een ontwikkeling."})
        else:
            not_relevant.append(view)
    date_key = lambda item: str(item.get("published_at") or item.get("arrived_at") or "")
    for items in (proposals, bin_items, not_relevant, unchecked, no_development):
        items.sort(key=date_key, reverse=True)
    relations = signal_relations([{**_signal_view(r)} for r in by_id.values()], stored_relations or [])
    same_target = lambda a, b: a["placement"].get("baseline_id") == b["placement"].get("baseline_id")
    signal_count = len(proposals)
    proposals = group_signals(proposals, relations, same_target)
    bin_items, not_relevant, unchecked, no_development = (group_signals(items, relations) for items in (bin_items, not_relevant, unchecked, no_development))
    targets = [{"baseline_id": b_id, "title": (b.get("content") or {}).get("title"), "change_sentence": (b.get("content") or {}).get("change_sentence"),
                "status": b["status"], "origin": b.get("origin"),
                "demo": bool((b.get("content") or {}).get("demo")), "counts": counts[b_id], "definitie": definition_of(b)}
               for b_id, b in live.items()]
    candidates = [{**next(t for t in targets if t["baseline_id"] == b_id), "rationale": (live[b_id].get("content") or {}).get("rationale"),
                   "unknowns": (live[b_id].get("content") or {}).get("unknowns") or [],
                   "signal_count": len(signals), "signals": group_signals(sorted(signals, key=date_key, reverse=True), relations)}
                  for b_id, signals in candidate_signals.items()]
    for candidate in candidates:
        candidate["blocked_reason"] = candidate_block_reason(candidate["signals"])
    return {
        "status": "ready",
        "targets": [t for t in targets if t["status"] == "accepted"],
        "candidates": candidates,
        "proposals": proposals,
        "bin": bin_items,
        "unchecked": unchecked,
        "not_relevant": not_relevant,
        "no_development": no_development,
        "counts": {"proposals": signal_count, "bin": _total(bin_items), "unchecked": _total(unchecked),
                   "candidates": len(candidates), "not_relevant": _total(not_relevant), "no_development": _total(no_development),
                   "accepted": sum(c["akkoord"] for c in counts.values())},
        "model_calls": 0,
    }


def baseline_signal_points(baseline_id: str, placements: dict[str, dict[str, Any]], cards: dict[str, dict[str, Any]],
                           card_summary: Callable[[str, dict[str, Any]], dict[str, Any]]) -> list[dict[str, Any]]:
    """Tijdlijnpunten van de signalen die onder deze ontwikkeling zijn geplaatst."""
    points = []
    for card_id, placement in placements.items():
        if placement.get("baseline_id") != baseline_id or placement["status"] not in {"voorstel", "akkoord"}:
            continue
        role = placement.get("role") or "supporting"
        points.append({"signal_card_id": card_id, "roles": [role], "role": role, "via": ["plaatsing"],
                       "rationales": [placement["rationale"]] if placement.get("rationale") else [], "event_ids": [],
                       "placement_status": placement["status"], "placement_id": placement["placement_id"],
                       "passage": placement.get("passage"), "confidence": placement.get("confidence"),
                       **card_summary(card_id, cards.get(card_id) or {})})
    return sorted(points, key=lambda p: (p["published_at"] or "9999", p["signal_card_id"]))


# ---------------------------------------------------------------------- dienst
class SignalPlacementService:
    """Toets signalen, onderhoud de bak en verwerk menselijke besluiten."""

    def __init__(self, store: Any, transport: Any = None, fallback_profile: Any = None, *, require_managed: bool = False, jev_transport: Any = None):
        self.store = store
        self.transport = transport
        self.fallback_profile = fallback_profile
        self.require_managed = require_managed
        # B4: met Jev kiest en toetst Jev per signaal. Zonder Jev doet het taalmodel de toets.
        self.jev = JevPlacement(jev_transport, store) if jev_transport is not None else None

    # ------------------------------------------------------------ lezen
    def _relevant_rows(self) -> list[dict[str, Any]]:
        rows = self.store.all_signal_feed_rows()
        states = self.store.triage_state_for_cards([r["signal_card_id"] for r in rows]) if rows else {}
        result = []
        for row in rows:
            state = states.get(row["signal_card_id"]) or {}
            result.append({**row, "triage": {"outcome": state.get("outcome") or "niet_getrieerd",
                                            "matched_ids": state.get("matched_ids") or [], "source": state.get("source"),
                                            "poort": state.get("poort") or dict(POORT_LEEG)}})
        return result

    def overview(self) -> dict[str, Any]:
        rows = self._relevant_rows()
        placements = self.store.current_placements()
        relevant = [r for r in rows if r["triage"]["outcome"] == RELEVANT_OUTCOME or r["signal_card_id"] in placements]
        relations = self.store.signal_card_relations([r["signal_card_id"] for r in relevant] + list(placements))["pairs"]
        data = build_overview(relevant, placements, self.store.list_baselines(), self.store.placement_checks(), relations)
        data["runs"] = self.store.list_placement_runs(10)
        data["configured"] = self.transport is not None
        return data

    def _grouped(self, card_ids: list[str], rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        """Signalen gegroepeerd per publicatie of gebeurtenis, voor de randvoorwaarden van een nieuwe ontwikkeling."""
        views = [{"signal_card_id": c, **{k: (rows.get(c) or {}).get(k) for k in ("title", "summary", "publisher", "published_at")}} for c in card_ids]
        relations = signal_relations(views, self.store.signal_card_relations(card_ids)["pairs"]) if card_ids else {}
        return group_signals(views, relations)

    def _targets(self) -> list[dict[str, Any]]:
        return [b for b in self.store.list_baselines() if is_target(b)]

    # ------------------------------------------------------------ modelaanroep
    def _profile(self, step: str = "context") -> dict[str, Any]:
        """Ontdekken gebruikt het profiel van "Ontwikkeling vormen" als dat is ingesteld; anders het contextprofiel.

        Alleen een ontbrekend profiel valt terug op context. Een ingesteld maar ongeldig profiel blokkeert de aanroep
        (architectuur: geen stille fallback bij ongeldige modelconfiguratie).
        """
        stored = self.store.get_current_model_profile(step) if step != "context" else None
        if isinstance(stored, dict) and stored.get("model_id"):
            return resolve_profile(self.store, self.fallback_profile, require_managed=self.require_managed, step=step)
        return resolve_profile(self.store, self.fallback_profile, require_managed=self.require_managed)

    def _run(self, procedure: str, instructions: str, task: str, schema: dict[str, Any], model_input: dict[str, Any],
             normalise: Callable[[Any], Any], *, step: str = "context") -> tuple[Any, str, Any]:
        """Eén vastgelegde modelaanroep. Past de invoer niet, dan volgt InputTooLarge zonder aanroep en zonder run."""
        profile = self._profile(step)
        frozen = build_frozen(profile, procedure_key=procedure, instructions=instructions, task=task, schema=schema, model_input=model_input)
        limit = profile.get("max_input_tokens")
        if isinstance(limit, int) and estimated_input_tokens(self.transport, frozen) > limit:
            raise InputTooLarge(f"De modelinvoer past niet binnen {limit} tokens.")
        run_id = str(uuid4())
        self.store.start_ai_run("signal_placement_runs", run_id, frozen)
        key = {PLACEMENT_PROCEDURE: "plaatsingen", DISCOVERY_PROCEDURE: "ontwikkelingen", MERGE_PROCEDURE: "groepen",
               DEFINE_PROCEDURE: "definities"}.get(procedure, "uitkomst")
        content, _usage, cost = run_recorded(self.store, "signal_placement_runs", run_id, self.transport, frozen, normalise,
                                             stored=lambda items: {key: items})
        return content, run_id, cost

    # ------------------------------------------------------------ AI-toets tegen het codeboek
    def _removed_examples(self, rows: dict[str, dict[str, Any]], placements: dict[str, dict[str, Any]]) -> dict[str, list[dict[str, str]]]:
        """Per ontwikkeling de signalen die een mens er weghaalde, nieuwste eerst: tegenvoorbeelden voor de toets.

        Staat het signaal inmiddels weer onder die ontwikkeling, dan is het geen tegenvoorbeeld meer.
        """
        removed: dict[str, list[dict[str, str]]] = {}
        seen: set[tuple[str, str]] = set()
        for event in reversed(self.store.placement_events()):
            card_id, before = event["signal_card_id"], event.get("previous_baseline_id")
            if event.get("origin") != "mens" or not before or event.get("baseline_id") == before or (before, card_id) in seen:
                continue
            seen.add((before, card_id))
            current = placements.get(card_id) or {}
            if current.get("baseline_id") == before and current.get("status") in {"voorstel", "akkoord"}:
                continue
            title = (rows.get(card_id) or {}).get("title") or card_id
            removed.setdefault(before, []).append({"titel": title, "reden": event.get("reason") or ""})
        return removed

    def _toets(self, pool: list[str], rows: dict[str, dict[str, Any]], targets: list[dict[str, Any]],
               placements: dict[str, dict[str, Any]], *, progress: Callable[..., None] | None = None,
               on_batch: Callable[[list[dict[str, Any]]], None] | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        """Toets signalen tegen het codeboek. De soort uit de poort kiest eerst de route (kaart: toets.plaatsing.route_per_soort).

        - toestand: het signaal blijft in de bak. Met Jev één aanroep voor de soort knelpunt; zonder Jev geen aanroep.
          Een signaal dat al een toestand is, of waarover een mens besliste, wordt niet opnieuw bevraagd.
        - kiezen: Jev (of zonder Jev het taalmodel) kiest de ontwikkeling en toetst haar. Zonder ontwikkelingen gebeurt er niets.
        """
        poort = lambda c: rows[c]["triage"]["poort"]
        toestand = [c for c in pool if route_van(poort(c)) == TOESTAND and not blijft_staan(placements.get(c))]
        kiezen = [c for c in pool if route_van(poort(c)) == KIEZEN]
        results, stats = self._toestanden(toestand, rows, progress=progress, on_batch=on_batch)
        if kiezen and targets:
            kies = self._kies_jev if self.jev is not None else self._kies_taalmodel
            meer, verder = kies(kiezen, rows, targets, placements, progress=progress, on_batch=on_batch)
            results.update(meer)
            stats = _tel_op(stats, verder)
        return results, stats

    def _toestanden(self, pool: list[str], rows: dict[str, dict[str, Any]], *, progress: Callable[..., None] | None = None,
                    on_batch: Callable[[list[dict[str, Any]]], None] | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        """Route toestand: met Jev één run per signaal (de soort knelpunt); zonder Jev de uitkomst zonder aanroep en zonder run."""
        progress = progress or (lambda *args, **kwargs: None)
        stats = _lege_stats()
        results: dict[str, dict[str, Any]] = {}
        for n, card_id in enumerate(pool, 1):
            triage = rows[card_id]["triage"]
            matched, poort = list(triage.get("matched_ids") or []), triage["poort"]
            if self.jev is None:
                result = {**toestand_uitkomst(card_id, poort, signal_deelopgaven(matched)), "run_id": None}
            else:
                run_id = new_run_id()
                self.store.start_ai_run("signal_placement_runs", run_id, frozen_for_run(card_id, [], matched, poort))
                vraag = lambda: self.jev.toestand(signal_brief(rows[card_id], []), poort, matched)
                result = self._jev_run(run_id, vraag, stats, resterend=len(pool) - n + 1)
                if result is None:
                    if stats["status"] == "budget_stop":
                        break
                    progress(n, len(pool), stats["not_checked"])
                    continue
            results[card_id] = result
            if on_batch:
                on_batch([result])
            progress(n, len(pool), stats["not_checked"])
        return results, stats

    def _jev_run(self, run_id: str, vraag: Callable[[], tuple[dict[str, Any], dict[str, Any]]], stats: dict[str, Any], *,
                 resterend: int) -> dict[str, Any] | None:
        """Eén Jev-run: sluit de run af met kansen en kosten en telt mee in `stats`. Geeft None als de aanroep mislukte."""
        try:
            result, verslag = vraag()
        except StorageBudgetError as error:
            self.store.finish_ai_run("signal_placement_runs", run_id, AiRunStatus.BLOCKED, error=str(error)[:500])
            stats["status"] = "budget_stop"
            stats["not_checked"] += resterend
            return None
        except (JevPlacementError, OpenRouterTransportError, ValueError) as error:
            self.store.finish_ai_run("signal_placement_runs", run_id, AiRunStatus.UNCERTAIN, error=str(error)[:500])
            stats["status"] = "partial"
            stats["not_checked"] += 1
            stats.setdefault("errors", []).append(str(error)[:300])
            return None
        cost = verslag.get("kosten")
        self.store.finish_ai_run("signal_placement_runs", run_id, AiRunStatus.SUCCEEDED, result={"plaatsingen": [result]}, raw_response=verslag,
                                 usage={"model_calls": verslag["model_calls"]}, cost=Decimal(str(cost)) if cost is not None else None)
        stats["model_calls"] += verslag["model_calls"]
        stats["run_ids"].append(run_id)
        stats["cost"] += float(cost or 0)
        return {**result, "run_id": run_id}

    def _kies_taalmodel(self, pool: list[str], rows: dict[str, dict[str, Any]], targets: list[dict[str, Any]],
                        placements: dict[str, dict[str, Any]], *, progress: Callable[..., None] | None = None,
                        on_batch: Callable[[list[dict[str, Any]]], None] | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        """Route kiezen zonder Jev: het taalmodel toetst in blokken. Past een blok niet in de invoergrens, dan wordt het gesplitst."""
        progress = progress or (lambda *args, **kwargs: None)
        checks = self.store.placement_checks()
        examples = self._target_examples(targets, placements, rows)
        removed = self._removed_examples(rows, placements)
        target_input = [target_brief(b, examples.get(b["baseline_id"], []), removed.get(b["baseline_id"])) for b in targets]
        anchors = {t["id"]: {a["id"]: a["tekst"] for a in t.get("ankers") or []} for t in target_input}
        stats = _lege_stats()
        results: dict[str, dict[str, Any]] = {}
        queue = [pool[i:i + PLACEMENT_BATCH_SIZE] for i in range(0, len(pool), PLACEMENT_BATCH_SIZE)]
        done = 0
        while queue:
            batch = queue.pop(0)
            passages = self.store.placement_card_passages(batch)
            signals = [signal_brief(rows[c], passages.get(c, [])) for c in batch]
            excluded = {c: (checks.get(c) or {}).get("removed_from", []) for c in batch}
            model_input = {"ontwikkelingen": target_input, "signalen": signals,
                           "eerder_door_mens_weggehaald": {c: ids for c, ids in excluded.items() if ids}}
            try:
                items, run_id, cost = self._run(PLACEMENT_PROCEDURE, PLACEMENT_INSTRUCTIONS, PLACEMENT_TASK, PLACEMENT_SCHEMA, model_input,
                                                lambda parsed, signals=signals, excluded=excluded: normalise_placements(parsed, signals, anchors, excluded))
            except InputTooLarge as error:
                if len(batch) > 1:
                    half = len(batch) // 2
                    queue[:0] = [batch[:half], batch[half:]]
                    continue
                stats.update(status="partial")
                stats["not_checked"] += 1
                stats.setdefault("errors", []).append(f"{error} Het codeboek is te groot voor dit model. Kies in Beheer een model met een grotere invoergrens.")
                continue
            except StorageBudgetError:
                stats["status"] = "budget_stop"
                stats["not_checked"] += len(batch) + sum(len(b) for b in queue)
                break
            except TaalmodelFout as error:
                stats["not_checked"] += len(batch)
                stats["status"] = "partial"
                stats.setdefault("errors", []).append(str(error)[:300])
                continue
            stats["model_calls"] += 1
            stats["run_ids"].append(run_id)
            stats["cost"] += float(cost or 0)
            batch_results = [{**item, "run_id": run_id} for item in items]
            results.update({item["signal_card_id"]: item for item in batch_results})
            stats["not_checked"] += len(batch) - len(items)
            if on_batch:
                on_batch(batch_results)
            done += len(batch)
            progress(min(done, len(pool)), len(pool), stats["not_checked"])
        return results, stats

    def _kies_jev(self, pool: list[str], rows: dict[str, dict[str, Any]], targets: list[dict[str, Any]],
                  placements: dict[str, dict[str, Any]], *, progress: Callable[..., None] | None = None,
                  on_batch: Callable[[list[dict[str, Any]]], None] | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        """Route kiezen met Jev: Jev kiest per signaal uit de ontwikkelingen met dezelfde innovatie en toetst de gekozen per anker, grens en
        knelpunt. Eén run per signaal. Is er geen ontwikkeling met die innovatie, dan gaat het signaal zonder aanroep naar de bak."""
        progress = progress or (lambda *args, **kwargs: None)
        checks = self.store.placement_checks()
        examples = self._target_examples(targets, placements, rows)
        removed = self._removed_examples(rows, placements)
        per_ontwikkeling = self._innovatie_per_ontwikkeling(targets, placements, rows)
        briefs = [target_brief(b, examples.get(b["baseline_id"], []), removed.get(b["baseline_id"]), per_ontwikkeling[b["baseline_id"]])
                  for b in targets]
        by_id = {b["baseline_id"]: b for b in targets}
        stats = _lege_stats()
        results: dict[str, dict[str, Any]] = {}
        for n, card_id in enumerate(pool, 1):
            triage = rows[card_id]["triage"]
            matched, poort = list(triage.get("matched_ids") or []), triage["poort"]
            toegestaan = set(innovatie.kandidaten(poort["innovaties"], per_ontwikkeling))
            eigen = [b for b in briefs if b["id"] in toegestaan]
            if not eigen:
                namen = ", ".join(innovatie.namen(poort["innovaties"]))
                result = {"signal_card_id": card_id, "outcome": "past_nergens", "baseline_id": None, "run_id": None,
                          "rationale": f"Geen ontwikkeling over {namen}. Geen aanroep.", "notes": []}
            else:
                excluded = list((checks.get(card_id) or {}).get("removed_from", []))
                signal = signal_brief(rows[card_id], self.store.placement_card_passages([card_id]).get(card_id, []))
                run_id = new_run_id()
                self.store.start_ai_run("signal_placement_runs", run_id, frozen_for_run(card_id, eigen, matched, poort))
                vraag = lambda: self.jev.toets(signal, eigen, by_id, excluded, matched)
                result = self._jev_run(run_id, vraag, stats, resterend=len(pool) - n + 1)
                if result is None:
                    if stats["status"] == "budget_stop":
                        break
                    progress(n, len(pool), stats["not_checked"])
                    continue
            results[card_id] = result
            if on_batch:
                on_batch([result])
            progress(n, len(pool), stats["not_checked"])
        return results, stats

    def check(self, card_ids: list[str] | None = None, *, scope: str = "nieuw", limit: int = PLACEMENT_MAX_PER_RUN,
              progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Toets signalen tegen de ontwikkelingen.

        - scope "nieuw": relevante signalen zonder plaatsing.
        - scope "bak": signalen in de bak.
        - Met `card_ids` alleen die signalen (binnen de scope).
        """
        rows = {r["signal_card_id"]: r for r in self._relevant_rows()}
        placements = self.store.current_placements()
        live = {b["baseline_id"] for b in self._targets()}

        if scope == "nieuw":
            pool = [c for c, r in rows.items() if r["triage"]["outcome"] == RELEVANT_OUTCOME and c not in placements]
        elif scope == "bak":
            pool = [c for c in rows if signaal_plek(placements.get(c), live) in IN_DE_BAK]
        else:
            raise ValueError("Kies de scope nieuw of bak.")
        if card_ids is not None:
            wanted = set(card_ids)
            pool = [c for c in pool if c in wanted]
        pool.sort(key=lambda c: str(rows[c].get("published_at") or ""), reverse=True)
        pool = pool[:max(0, limit)]
        summary = {"status": "succeeded", "scope": scope, "checked": 0, "placed": 0, "bin": 0, "no_development": 0, "not_checked": 0,
                   "run_ids": [], "model_calls": 0, "cost_eur": "0"}
        if not pool:
            summary["status"] = "nothing_to_do"
            return summary
        targets = self._targets()
        expected = {c: (placements[c]["placement_id"] if c in placements else None) for c in pool}
        if not targets:
            # Zonder ontwikkeling valt er niets te kiezen; een toestand gaat wel door de toets.
            zonder = {c for c in pool if route_van(rows[c]["triage"]["poort"]) == KIEZEN}
            saved = self.store.save_placements([
                {"signal_card_id": c, "status": "bak", "origin": "ai", "reason": "Er is nog geen te volgen ontwikkeling om tegen te toetsen.",
                 "uitkomst": "past_nergens"}
                for c in pool if c in zonder and scope == "nieuw"], only_if_current=expected)
            summary["bin"] += len(saved)
            pool = [c for c in pool if c not in zonder]
            if not pool:
                summary["status"] = "no_targets"
                return summary

        def save(batch_results: list[dict[str, Any]]) -> None:
            saved = self.store.save_placements([placement_item(r, r["run_id"]) for r in batch_results], only_if_current=expected)
            summary["checked"] += len(saved)
            summary["placed"] += sum(1 for s in saved if s["status"] == "voorstel")
            summary["bin"] += sum(1 for s in saved if s["status"] == "bak")
            summary["no_development"] += sum(1 for s in saved if s["status"] == "geen_ontwikkeling")

        _results, stats = self._toets(pool, rows, targets, placements, progress=progress, on_batch=save)
        summary.update(status=stats["status"], not_checked=stats["not_checked"], run_ids=stats["run_ids"],
                       model_calls=stats["model_calls"], cost_eur=f"{stats['cost']:.6f}")
        if stats.get("errors"):
            summary["errors"] = stats["errors"]
        return summary

    @staticmethod
    def _innovatie_per_ontwikkeling(targets: list[dict[str, Any]], placements: dict[str, dict[str, Any]],
                                    rows: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
        """Per ontwikkeling de geldende innovatie: het oordeel van de mens, anders het voorstel uit haar signalen, anders leeg."""
        poorten: dict[str, list[Poort]] = {}
        for card_id, placement in placements.items():
            if placement["status"] in {"voorstel", "akkoord"} and card_id in rows:
                poorten.setdefault(placement.get("baseline_id"), []).append((rows[card_id].get("triage") or {}).get("poort") or POORT_LEEG)
        return {b["baseline_id"]: innovatie.geldend(b, poorten.get(b["baseline_id"], [])) for b in targets}

    def akkoord_bij_volgen(self, baseline_id: str, *, wie: str, reden: str) -> int:
        """Geef de voorstellen onder de ontwikkeling akkoord die `innovatie.akkoord` aanwijst: alleen signalen met de geldende
        innovatie. De rest blijft een voorstel; de mens beslist per signaal."""
        signalen = {c: p for c, p in self.store.current_placements().items() if p.get("baseline_id") == baseline_id and p["status"] in {"voorstel", "akkoord"}}
        voorstellen = {c: p for c, p in signalen.items() if p["status"] == "voorstel"}
        if not voorstellen:
            return 0
        baseline = next(b for b in self.store.list_baselines() if b["baseline_id"] == baseline_id)
        triage = self.store.triage_state_for_cards(sorted(signalen))
        per_signaal = {c: (triage.get(c) or {}).get("poort") or POORT_LEEG for c in signalen}
        akkoord = innovatie.akkoord(baseline, per_signaal, set(voorstellen))
        items = [{"signal_card_id": c, "status": "akkoord", "baseline_id": baseline_id, "role": voorstellen[c].get("role") or "supporting",
                  "rationale": voorstellen[c].get("rationale"), "passage": voorstellen[c].get("passage"), "confidence": voorstellen[c].get("confidence"),
                  "origin": "mens", "changed_by": wie, "reason": reden} for c in akkoord]
        return len(self.store.save_placements(items)) if items else 0

    @staticmethod
    def _target_examples(targets, placements, rows) -> dict[str, list[str]]:
        examples: dict[str, list[str]] = {}
        for card_id, placement in sorted(placements.items(), key=lambda kv: kv[1].get("status") != "akkoord"):
            if placement["status"] in {"akkoord", "voorstel"} and card_id in rows:
                examples.setdefault(placement["baseline_id"], []).append(rows[card_id].get("title") or "")
        return examples

    # ------------------------------------------------------------ toets tegen bestaande ontwikkelingen
    @staticmethod
    def _kern_poorten(definition: dict[str, Any], rows: dict[str, dict[str, Any]]) -> list[Poort]:
        """De poort van ieder kernsignaal van een nieuwe definitie."""
        return [(rows[c].get("triage") or {}).get("poort") or POORT_LEEG for c in definition["seed_ids"] if c in rows]

    def _toets_bestaand(self, definitions: list[dict[str, Any]], targets: list[dict[str, Any]],
                        rows: dict[str, dict[str, Any]], per_ontwikkeling: dict[str, list[str]]) -> dict[str, Any]:
        """Jev toetst iedere nieuwe definitie tegen de bestaande ontwikkelingen. Eén vastgelegde run per definitie.

        Jev ziet alleen de bestaande ontwikkelingen met de innovatie van de kernsignalen, en die zonder innovatie
        (`innovatie.kandidaten`). Blijft er geen over, dan is de definitie nieuw zonder aanroep.

        - `nieuw`: de definities die nieuw blijven, met de uitkomst onder `toets_bestaand`. Een definitie die Jev niet kon
          toetsen, blijft ook staan, zonder `toets_bestaand`.
        - `bekend`: de definities waarvoor Jev een bestaande ontwikkeling koos boven de drempel, met die keuze onder `bestaand`.
        - Zonder Jev of zonder bestaande ontwikkelingen blijven alle definities staan.
        """
        uit: dict[str, Any] = {"nieuw": [], "bekend": [], "notice": None, "errors": [], "budget_stop": False,
                               "model_calls": 0, "run_ids": [], "cost": 0.0}
        if not definitions or not targets:
            uit["nieuw"] = list(definitions)
            return uit
        if self.jev is None:
            uit.update(nieuw=list(definitions), notice="De toets tegen bekende ontwikkelingen liep niet: Jev is niet ingesteld.")
            return uit
        for n, definition in enumerate(definitions):
            voorstel = innovatie.voorstel(self._kern_poorten(definition, rows))
            toegestaan = set(innovatie.kandidaten((voorstel or {}).get("ids"), per_ontwikkeling))
            eigen = [t for t in targets if t["baseline_id"] in toegestaan]
            if not eigen:
                uit["nieuw"].append(definition)
                continue
            questions = bestaand_question(eigen)
            state = bestaand_state(definition, [rows[c].get("title") or "" for c in definition["seed_ids"] if c in rows], eigen)
            run_id = new_run_id()
            self.store.start_ai_run("signal_placement_runs", run_id, frozen_voor_run(state, questions))
            try:
                answers, record = vraag_jev(self.jev.transport, self.jev.budget, state, questions)
                keuze = lees_bestaand(answers, eigen)
                if keuze is None:
                    raise JevVraagError("Jev koos geen bestaande ontwikkeling en ook niet nieuw.")
            except StorageBudgetError as error:
                self.store.finish_ai_run("signal_placement_runs", run_id, AiRunStatus.BLOCKED, error=str(error)[:500])
                uit.update(budget_stop=True, notice=f"Budget op tijdens de toets tegen bekende ontwikkelingen: {str(error)[:200]}")
                uit["nieuw"].extend(definitions[n:])
                return uit
            except (JevVraagError, OpenRouterTransportError, ValueError) as error:
                self.store.finish_ai_run("signal_placement_runs", run_id, AiRunStatus.UNCERTAIN, error=str(error)[:500])
                uit["errors"].append(f"Toets tegen bekende ontwikkelingen voor '{definition['title']}': {str(error)[:200]}")
                uit["nieuw"].append(definition)
                continue
            cost = record.get("kosten_usd")
            self.store.finish_ai_run("signal_placement_runs", run_id, AiRunStatus.SUCCEEDED, result={"uitkomst": keuze}, raw_response=record,
                                     usage={"model_calls": 1}, cost=Decimal(cost) if cost is not None else None)
            uit["model_calls"] += 1
            uit["run_ids"].append(run_id)
            uit["cost"] += float(cost or 0)
            if keuze["uitkomst"] == "bestaand":
                uit["bekend"].append({**definition, "bestaand": {**keuze, "run_id": run_id}})
            else:
                uit["nieuw"].append({**definition, "toets_bestaand": {"uitkomst": keuze["uitkomst"], "kansen": keuze["kansen"], "kans_nieuw": keuze["kans_nieuw"],
                                                                       "dichtstbij": keuze["dichtstbij"], "model": record.get("model"),
                                                                       "kosten_usd": cost, "run_id": run_id}})
        return uit

    # ------------------------------------------------------------ codeboek: eerst definiëren, dan indelen
    def codebook_round(self, pool: list[str], rows: dict[str, dict[str, Any]], placements: dict[str, dict[str, Any]], *,
                       targets: list[dict[str, Any]], task: str, min_signals: int, min_sources: int, limit: int, origin: str,
                       toets_without_new: bool = False, toets_existing: bool = True, protect: set[str] | None = None,
                       progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Ontdek nieuwe definities, toets ze tegen de bestaande ontwikkelingen, deel daarna alle signalen uit `pool` in
        tegen het codeboek en pas de drempel toe.

        - Wijzen de kernsignalen van een nieuwe definitie op verschillende technologieën, dan vervalt zij zonder modelaanroep
          (`gemengd` in de samenvatting). Beleid en regels zijn uitgezonderd.
        - Kiest Jev voor een nieuwe definitie een bestaande ontwikkeling, dan komt er geen voorstel. Die ontwikkeling gaat
          mee in de toets, zodat de signalen er als voorstel onder kunnen komen (`al_bekend` in de samenvatting).
        - Alleen de toets plaatst een signaal: ieder signaal onder een nieuwe ontwikkeling heeft een anker en een bronpassage.
        - Een nieuwe definitie blijft alleen staan met minstens `min_signals` meldingen uit `min_sources` bronnen.
        - `toets_existing=False`: toets alleen tegen de nieuwe definities. Zo doet de dagelijkse stap geen dubbel werk voor
          bak-signalen die al tegen de bestaande ontwikkelingen zijn getoetst.
        - Signalen in `protect` (bijvoorbeeld onder een demo-ontwikkeling) gaan alleen naar een nieuw voorstel, niet naar de bak.
        """
        progress = progress or (lambda *args, **kwargs: None)
        protect = protect or set()
        summary: dict[str, Any] = {"status": "succeeded", "message": None, "definitions_found": 0, "proposals": [], "checked": 0, "placed": 0,
                                   "bin": 0, "no_development": 0, "not_checked": 0, "run_ids": [], "model_calls": 0, "discovery_calls": 0,
                                   "cost_eur": "0"}
        briefs = {c: discovery_brief(rows[c]) for c in pool}
        sources = {c: rows[c].get("publisher") for c in pool}
        progress(0, len(pool), 0)
        profile = self._profile("development")
        found = discover(self._run, pool, briefs, [compact_definition(b) for b in targets],
                         rejected=compact_rejected(self.store.list_baselines()), task=task, sources=sources,
                         max_input_tokens=profile.get("max_input_tokens"), max_output_tokens=profile.get("max_output_tokens"),
                         max_definitions=limit)
        definitions = found["definitions"]
        summary.update(definitions_found=len(definitions), run_ids=list(found["run_ids"]), model_calls=found["model_calls"],
                       discovery_calls=found["model_calls"], route=found["route"], detail=found["detail"],
                       message=" ".join(filter(None, (found["notice"], found["stopped"]))) or None,
                       status="budget_stop" if found["budget_stop"] else "partial" if found["stopped"] else "succeeded")
        cost = found["cost"]
        if found["budget_stop"]:
            summary["cost_eur"] = f"{cost:.6f}"
            return summary

        kern = lambda d: self._kern_poorten(d, rows)
        # Beleid en regels raken vaak meer innovaties (besluit productontwerper); daar is een mix geen familievoorstel.
        mixed = [d for d in definitions if innovatie.gemengd(kern(d))]
        definitions = [d for d in definitions if d not in mixed]
        summary["gemengd"] = [{"title": d["title"], "stemmen": dict(Counter(i for p in kern(d) for i in innovatie.inhoudelijk(p["innovaties"])))}
                              for d in mixed]
        if mixed:
            titels = ", ".join(f"'{d['title']}'" for d in mixed)
            summary["message"] = " ".join(filter(None, (summary["message"], f"Vervallen omdat de kernsignalen over verschillende technologieën gaan: {titels}.")))
        gate = self._toets_bestaand(definitions, targets, rows, self._innovatie_per_ontwikkeling(targets, placements, rows))
        cost += gate["cost"]
        definitions = gate["nieuw"]
        bekend = {d["bestaand"]["baseline_id"] for d in gate["bekend"]}
        summary.update(model_calls=summary["model_calls"] + gate["model_calls"], run_ids=summary["run_ids"] + gate["run_ids"],
                       al_bekend=[{"title": d["title"], "baseline_id": d["bestaand"]["baseline_id"], "baseline_title": d["bestaand"]["title"],
                                   "kans": d["bestaand"]["kans"]} for d in gate["bekend"]],
                       message=" ".join(filter(None, (summary["message"], gate["notice"]))) or None)
        if gate["errors"]:
            summary["errors"] = gate["errors"]
            summary["status"] = "partial"
        if gate["budget_stop"]:
            summary.update(status="budget_stop", cost_eur=f"{cost:.6f}")
            return summary
        codebook = targets if toets_existing else [t for t in targets if t["baseline_id"] in bekend]
        if not definitions and not bekend and not (toets_without_new and codebook):
            if summary["status"] == "succeeded":
                summary["status"] = "nothing_found"
            summary["cost_eur"] = f"{cost:.6f}"
            return summary
        # De innovatie van de kernsignalen filtert de toets, zodat een vers voorstel niet elk signaal aantrekt. Zij gaat niet mee
        # naar save_baseline: daar betekent een innovatie dat een mens haar bevestigde.
        new_targets = [{"baseline_id": f"nieuw:{n}", "status": "proposed", "origin": origin,
                        "content": {"title": d["title"], "change_sentence": d["change_sentence"], "definitie": d["definitie"],
                                    "innovatie": innovatie.voorstel(kern(d))}}
                       for n, d in enumerate(definitions, 1)]
        by_temp = {t["baseline_id"]: d for t, d in zip(new_targets, definitions)}
        results, stats = self._toets(pool, rows, codebook + new_targets, placements, progress=progress)
        cost += stats["cost"]
        summary.update(not_checked=stats["not_checked"], model_calls=summary["model_calls"] + stats["model_calls"],
                       run_ids=summary["run_ids"] + stats["run_ids"], status=stats["status"] if stats["status"] != "succeeded" else summary["status"])
        if stats.get("errors"):
            summary["errors"] = summary.get("errors", []) + stats["errors"]
        expected = {c: (placements.get(c) or {}).get("placement_id") for c in pool}
        now = self.store.current_placements(pool)
        unchanged = {c for c in pool if (now.get(c) or {}).get("placement_id") == expected[c]}
        members = {t: [c for c, r in results.items() if r["outcome"] == "past" and r["baseline_id"] == t and c in unchanged] for t in by_temp}
        kept: dict[str, str] = {}
        for temp in sorted(by_temp, key=lambda t: len(members[t]), reverse=True):
            if len(kept) >= limit or candidate_block_reason(self._grouped(members[temp], rows), min_signals, min_sources):
                continue
            definition = by_temp[temp]
            baseline = self.store.save_baseline(None, {
                "title": definition["title"], "change_sentence": definition["change_sentence"],
                "definitie": definition["definitie"], "member_development_keys": [], "rationale": definition.get("rationale") or "",
                "unknowns": definition.get("unknowns") or [], "demo": False, "placement_run_id": (found["run_ids"] or [None])[-1],
                "toets_bestaand": definition.get("toets_bestaand"),
            }, status="proposed", origin=origin, changed_by="model",
                reason=f"AI-voorstel uit het codeboek: {len(members[temp])} signalen deelden zich in op de ankers.")
            kept[temp] = baseline["baseline_id"]
            summary["proposals"].append({"baseline_id": baseline["baseline_id"], "title": definition["title"], "signals": len(members[temp])})
        via_toets = {(c, d["bestaand"]["baseline_id"]): d for d in gate["bekend"] for c in d["seed_ids"]}
        items = []
        for card_id, result in results.items():
            if card_id not in unchanged:
                continue
            target = result.get("baseline_id") or ""
            if result["outcome"] == "past" and (card_id, target) in via_toets:
                matched = via_toets[(card_id, target)]
                result = {**result, "notes": [*(result.get("notes") or []),
                                              f"De toets tegen bekende ontwikkelingen koppelde het voorstel '{matched['title']}' aan deze ontwikkeling "
                                              f"(Jev: {matched['bestaand']['kans']:.2f})."]}
            elif result["outcome"] == "past" and target in kept:
                result = {**result, "baseline_id": kept[target]}
            elif result["outcome"] == "past" and target.startswith("nieuw:"):
                result = {**result, "outcome": "past_nergens", "baseline_id": None, "role": None, "passage": None,
                          "notes": ["Paste bij een mogelijke nieuwe ontwikkeling die te weinig meldingen of bronnen had."]}
            item = placement_item(result, result.get("run_id"))
            if card_id in protect and item["status"] != "voorstel":
                continue
            items.append(item)
        saved = self.store.save_placements(items, only_if_current={i["signal_card_id"]: expected[i["signal_card_id"]] for i in items})
        summary.update(checked=len(saved), placed=sum(1 for s in saved if s["status"] == "voorstel"),
                       bin=sum(1 for s in saved if s["status"] == "bak"),
                       no_development=sum(1 for s in saved if s["status"] == "geen_ontwikkeling"), cost_eur=f"{cost:.6f}")
        return summary

    def _bin_pool(self, rows: dict[str, dict[str, Any]], placements: dict[str, dict[str, Any]]) -> list[str]:
        live = {b["baseline_id"] for b in self._targets()}
        pool = [c for c, p in placements.items() if c in rows and signaal_plek(p, live) in IN_DE_BAK]
        pool.sort(key=lambda c: str(rows[c].get("published_at") or ""), reverse=True)
        return pool[:PATTERN_MAX_SIGNALS]

    def find_patterns(self, *, only_new: bool = False, toets_without_new: bool = False,
                      progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Zoek nieuwe ontwikkelingen in de hele bak, in één ronde: eerst definities, dan de hele bak opnieuw indelen.

        Signalen over één verandering komen zo samen, ook als de triage ze onder verschillende deelopgaven zet.
        """
        rows = {r["signal_card_id"]: r for r in self._relevant_rows()}
        placements = self.store.current_placements()
        pool = self._bin_pool(rows, placements)
        if only_new:
            seen = self.store.placement_pattern_seen()
            if len([c for c in pool if c not in seen]) < PATTERN_MIN_NEW:
                return {"status": "nothing_to_do", "patterns": [], "model_calls": 0,
                        "message": f"Minder dan {PATTERN_MIN_NEW} nieuwe signalen in de bak."}
        if len(pool) < 2:
            return {"status": "nothing_to_do", "patterns": [], "model_calls": 0, "message": "Te weinig signalen in de bak voor een patroon."}
        result = self.codebook_round(pool, rows, placements, targets=self._targets(), task=PATTERN_TASK, min_signals=PATTERN_MIN_SIGNALS,
                                     min_sources=PATTERN_MIN_SOURCES, limit=PATTERN_MAX, origin=CANDIDATE_ORIGIN,
                                     toets_without_new=toets_without_new, toets_existing=not only_new, progress=progress)
        return {**result, "patterns": result["proposals"]}

    def recheck_bin(self, progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Knop "Toets opnieuw en zoek patronen": nieuwe definities uit de bak, daarna de hele bak opnieuw indelen."""
        try:
            round_result = self.find_patterns(toets_without_new=True, progress=progress)
        except StorageBudgetError as error:
            return {"placement": {"status": "budget_stop", "checked": 0, "placed": 0, "bin": 0, "not_checked": 0},
                    "patterns": {"status": "budget_stop", "message": str(error)[:300], "patterns": [], "model_calls": 0}, "model_calls": 0}
        placement = {k: round_result.get(k, 0) for k in ("checked", "placed", "bin", "no_development", "not_checked")}
        placement["status"] = round_result.get("status")
        return {"placement": placement, "patterns": {"status": round_result.get("status"), "patterns": round_result.get("patterns", []),
                                                     "al_bekend": round_result.get("al_bekend", []),
                                                     "message": round_result.get("message"), "model_calls": round_result.get("discovery_calls", 0)},
                "model_calls": round_result.get("model_calls", 0), "cost_eur": round_result.get("cost_eur")}

    def daily(self, progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Dagelijkse stap na de triage: nieuwe signalen toetsen; de bak alleen als er iets veranderde."""
        new = self.check(scope="nieuw", progress=progress)
        result = {"new": new, "model_calls": new["model_calls"]}
        if new.get("status") in {"budget_stop"}:
            return result
        last_change = max((str(b.get("updated_at") or "") for b in self._targets()), default="")
        checks = self.store.placement_checks()
        placements = self.store.current_placements()
        stale = [c for c, p in placements.items() if p["status"] == "bak" and str((checks.get(c) or {}).get("last_ai_check_at") or "") < last_change]
        if stale:
            result["bin"] = self.check(stale, scope="bak", progress=progress)
            result["model_calls"] += result["bin"]["model_calls"]
            if result["bin"].get("status") == "budget_stop":
                return result
        try:
            result["patterns"] = self.find_patterns(only_new=True)
        except (StorageBudgetError, TaalmodelFout) as error:
            result["patterns"] = {"status": "failed", "message": str(error)[:300], "model_calls": 0}
        result["model_calls"] += result["patterns"].get("model_calls", 0)
        return result

    # ------------------------------------------------------------ definities voor bestaande ontwikkelingen
    def define_missing(self, progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Schrijf een definitie (object, ankers, grenzen) voor gevolgde en voorgestelde ontwikkelingen zonder definitie.

        Titel, veranderingszin en status blijven gelijk. De definitie is een AI-voorstel en een nieuwe versie;
        een medewerker kan haar aanpassen op de pagina Ontwikkelingen.
        """
        progress = progress or (lambda *args, **kwargs: None)
        todo = [b for b in self._targets() if not definition_of(b) and not (b.get("content") or {}).get("demo")]
        summary: dict[str, Any] = {"status": "succeeded", "defined": 0, "not_defined": 0, "run_ids": [], "model_calls": 0, "cost_eur": "0"}
        if not todo:
            summary["status"] = "nothing_to_do"
            return summary
        rows = {r["signal_card_id"]: r for r in self._relevant_rows()}
        placements = self.store.current_placements()
        removed = self._removed_examples(rows, placements)
        cost = 0.0
        for start in range(0, len(todo), DEFINE_BATCH):
            batch = todo[start:start + DEFINE_BATCH]
            items = []
            for baseline in batch:
                content = baseline.get("content") or {}
                placed = sorted((c for c, p in placements.items() if p.get("baseline_id") == baseline["baseline_id"]
                                 and p["status"] in {"voorstel", "akkoord"} and c in rows),
                                key=lambda c: placements[c]["status"] != "akkoord")[:DEFINE_MAX_SIGNALS]
                items.append({"id": baseline["baseline_id"], "titel": clip(content.get("title"), 160),
                              "veranderingszin": clip(content.get("change_sentence"), 400),
                              "signalen": [discovery_brief(rows[c]) for c in placed],
                              "weggehaald_door_mens": removed.get(baseline["baseline_id"], [])[:3]})
            try:
                defined, run_id, run_cost = self._run(DEFINE_PROCEDURE, DEFINE_INSTRUCTIONS, "Schrijf per ontwikkeling de definitie voor het codeboek.",
                                                      DEFINE_SCHEMA, {"ontwikkelingen": items},
                                                      lambda parsed, ids={i["id"] for i in items}: normalise_defined(parsed, ids), step="development")
            except StorageBudgetError:
                summary["status"] = "budget_stop"
                summary["not_defined"] += len(todo) - start
                break
            except TaalmodelFout as error:
                summary["status"] = "partial"
                summary["not_defined"] += len(batch)
                summary.setdefault("errors", []).append(str(error)[:300])
                continue
            summary["model_calls"] += 1
            summary["run_ids"].append(run_id)
            cost += float(run_cost or 0)
            for baseline in batch:
                definition = defined.get(baseline["baseline_id"])
                if not definition:
                    summary["not_defined"] += 1
                    continue
                self.store.save_baseline(baseline["baseline_id"], {**(baseline.get("content") or {}), "definitie": definition},
                                         status=baseline["status"], origin=baseline.get("origin") or "manual",
                                         synthesis_run_id=baseline.get("synthesis_run_id"), changed_by="model",
                                         reason="AI-definitie toegevoegd: object, ankers en grenzen. Controleer en pas zo nodig aan.")
                summary["defined"] += 1
            progress(min(start + len(batch), len(todo)), len(todo), summary["not_defined"])
        summary["cost_eur"] = f"{cost:.6f}"
        return summary

    def decide_many(self, payload: Any) -> dict[str, Any]:
        """Sla een reeks besluiten op in één transactie: alles of niets. Een ongeldig item houdt de hele reeks tegen."""
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list) or len(payload["items"]) > 200:
            raise ValueError("Stuur een lijst items met signal_card_id en actie (hoogstens 200).")
        if any(not isinstance(item, dict) or not item.get("signal_card_id") for item in payload["items"]):
            raise ValueError("Ieder item heeft een signal_card_id.")
        ids = [str(item["signal_card_id"]) for item in payload["items"]]
        current = self.store.current_placements(ids) if ids else {}
        live = {b["baseline_id"]: b for b in self._targets()}
        items = [self._decision(card_id, {k: v for k, v in item.items() if k != "signal_card_id"}, current.get(card_id), live)
                 for card_id, item in zip(ids, payload["items"])]
        return {"status": "stored", "placements": self.store.save_placements(items) if items else [], "model_calls": 0}

    @staticmethod
    def _decision(signal_card_id: str, payload: dict[str, Any], current: dict[str, Any] | None, live: dict[str, Any]) -> dict[str, Any]:
        """Eén menselijk besluit als nieuwe plaatsingsversie. Schrijft niets."""
        if set(payload) - {"action", "baseline_id", "role", "reason", "changed_by", "placement_id"}:
            raise ValueError("Stuur actie, en bij verplaatsen de ontwikkeling en rol.")
        action = payload.get("action")
        if payload.get("placement_id") and (current or {}).get("placement_id") != payload["placement_id"]:
            raise ValueError("Deze plaatsing is intussen gewijzigd. Ververs de pagina.")
        who = str(payload.get("changed_by") or "medewerker")[:120]
        reason = str(payload.get("reason") or "").strip()[:800] or None
        if action == "akkoord":
            if signaal_plek(current, live) is not SignaalPlek.ONDER_ONTWIKKELING:
                raise ValueError("Er is geen plaatsing om te accorderen.")
            role = payload.get("role") if payload.get("role") in ROLES else current.get("role") or "supporting"
            item = {"status": "akkoord", "baseline_id": current["baseline_id"], "role": role, "rationale": current.get("rationale"),
                    "passage": current.get("passage"), "confidence": current.get("confidence"), "reason": reason or "Akkoord gegeven."}
        elif action == "verplaats":
            target = str(payload.get("baseline_id") or "")
            if target not in live:
                raise ValueError("Kies een bestaande te volgen ontwikkeling of kandidaat.")
            role = payload.get("role") if payload.get("role") in ROLES else "supporting"
            item = {"status": "akkoord", "baseline_id": target, "role": role,
                    "rationale": reason or (current or {}).get("rationale"), "reason": reason or "Door medewerker geplaatst."}
        elif action == "weghalen":
            item = {"status": "bak", "reason": reason or "Hoort niet onder deze ontwikkeling; terug in de bak."}
        elif action == "niet_relevant":
            item = {"status": "niet_relevant", "reason": reason or "Niet relevant voor de te volgen ontwikkelingen."}
        elif action == "terug_naar_bak":
            item = {"status": "bak", "reason": reason or "Opnieuw in de bak gezet."}
        else:
            raise ValueError("Kies akkoord, verplaats, weghalen, niet_relevant of terug_naar_bak.")
        return {**item, "signal_card_id": signal_card_id, "origin": "mens", "changed_by": who}

    def mark_same_event(self, payload: Any) -> dict[str, Any]:
        """Menselijk oordeel: twee signalen beschrijven dezelfde gebeurtenis.

        Voegt de canonieke events van beide signalen samen via de bestaande, versieerbare
        mergecorrectie. Splitsen blijft mogelijk op de eventpagina. Geen modelaanroep.
        """
        if not isinstance(payload, dict) or set(payload) - {"signal_card_id", "other_signal_card_id", "reason", "changed_by"}:
            raise ValueError("Stuur signal_card_id, other_signal_card_id en eventueel een reden.")
        card_id, other_id = str(payload.get("signal_card_id") or ""), str(payload.get("other_signal_card_id") or "")
        if not card_id or not other_id or card_id == other_id:
            raise ValueError("Kies twee verschillende signalen.")
        events = self.store.signal_card_relations([card_id, other_id])["events_by_card"]
        source, target = events.get(card_id, []), events.get(other_id, [])
        for found in (source, target):
            if not found:
                raise ValueError("Een van de signalen heeft geen gekoppeld event. Samenvoegen kan dan niet.")
            if len(found) > 1:
                raise ValueError("Een van de signalen meldt meer dan één event. Voeg de events samen op de eventpagina.")
        if source[0] == target[0]:
            return {"status": "already_linked", "canonical_event_id": target[0], "model_calls": 0}
        who = str(payload.get("changed_by") or "medewerker")[:120]
        reason = str(payload.get("reason") or "").strip()[:800] or "Zelfde gebeurtenis volgens medewerker."
        merged = self.store.merge_canonical_events(source[0], target[0], f"{reason} (door {who}, vanuit Te beoordelen)")
        return {**merged, "model_calls": 0}
