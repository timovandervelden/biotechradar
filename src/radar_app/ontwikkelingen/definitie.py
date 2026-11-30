"""Ontwikkelingscodeboek: eerst de ontwikkeling definiëren, dan signalen indelen op ankers.

Opdracht productontwerper, 29 september 2026: de stap van een bak signalen naar ontwikkelingen is de kern van de radar.
De AI werkt daarom in een vaste volgorde (skill `ontwikkelingen-codeboek`, zie
`docs/contracts/nieuwe-pipeline/04b-ontwikkelingscodeboek.md`):

1. Ontdekken. Een model leest signalen die onder geen ontwikkeling passen (of, voor de baseline, alle
   relevante signalen). Het schrijft per mogelijke ontwikkeling een definitie: object, verandering,
   ankers en grenzen. Het deelt in deze stap nog geen signalen in.
2. Samenvoegen. Definities uit verschillende blokken die dezelfde verandering beschrijven, worden één.
3. Indelen. Ieder signaal wordt getoetst tegen het hele codeboek: de bestaande en de nieuwe definities.
   Een signaal hoort alleen bij een ontwikkeling als het een anker van die definitie laat zien, met een
   letterlijke bronpassage. De toets staat in `plaatsing.py`.
4. Drempel. Een nieuwe ontwikkeling blijft alleen staan als genoeg afzonderlijke meldingen uit genoeg
   bronnen de toets doorstaan.
5. Een mens valideert. Wat een mens weghaalt, gaat als tegenvoorbeeld mee in de volgende toets.

Een definitie is data, geen modelinstelling. Wie een ontwikkeling bijstelt, past de definitie aan. Er is
geen nieuw model en geen training nodig.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from ..taalmodel import InputTooLarge, TaalmodelFout
from ..storage_core import StorageBudgetError
from .kern import clip, kaart
from . import innovatie

CODEBOOK_VERSION = "ontwikkelingen-codeboek-v1"
DISCOVERY_PROCEDURE = "development-codebook-discovery-v1"
MERGE_PROCEDURE = "development-codebook-merge-v1"
DEFINE_PROCEDURE = "development-codebook-define-v1"

MAX_ANCHORS = 5
MAX_BOUNDARIES = 4
DISCOVERY_MAX_PER_CALL = 5
# Zoveel afgewezen voorstellen gaan mee naar de ontdekstap, de nieuwste eerst.
REJECTED_MAX = 20
# Eerst leest het model de hele periode in één aanroep, met de rijkste invoer die binnen de invoergrens past
# (besluit 29 september: verbanden over de maanden heen). Pas als niets past, volgen groepen.
DISCOVERY_WHOLE_MAX_SIGNALS = 600
DETAIL_LEVELS = ("volledig", "kort", "kern", "titel")
# Ruime schatting van de uitvoer per definitie; bepaalt hoeveel definities één aanroep mag geven.
OUTPUT_TOKENS_PER_DEFINITION = 320
# Groepen: zo groot als de invoergrens toelaat, met een bovengrens voor een beheersbare uitvoer.
DISCOVERY_MAX_SIGNALS_PER_CALL = 150
DISCOVERY_DEFAULT_SIGNALS_PER_CALL = 40
DISCOVERY_MIN_SIGNALS_PER_CALL = 10
# Zoveel nieuwe definities gaan hoogstens de toets in (de meest gedragen eerst).
MAX_NEW_DEFINITIONS = 24
DEFINE_BATCH = 3
DEFINE_MAX_SIGNALS = 8

# Relevante signalen die toch niet onder een ontwikkeling horen (G2 en G3 in archief/root/product-goals.md, CONTEXT.md).
# Zij gaan niet in de bak: de AI toetst ze niet steeds opnieuw en zoekt er geen patroon in. Een mens kan ze terugzetten.
NO_DEVELOPMENT_KINDS = {
    "geen_verandering": "Meldt geen concrete stap: een mening, analyse, vooruitblik, oproep, algemeen onderzoek of bedrijfsnieuws zonder verandering.",
    "toestand_of_knelpunt": "Beschrijft een toestand of knelpunt, geen verandering. Knelpunten horen in de knelpuntenlaag, niet onder een ontwikkeling.",
}
NO_DEVELOPMENT_LABELS = {"geen_verandering": "geen concrete stap", "toestand_of_knelpunt": "toestand of knelpunt"}


def _texts(values: Any, limit: int, maximum: int) -> list[str]:
    """Unieke, niet-lege teksten; een lijst of één tekst met een regel per waarde."""
    if isinstance(values, str):
        values = values.splitlines()
    result: list[str] = []
    for value in values if isinstance(values, list) else []:
        text = clip(value.get("tekst") if isinstance(value, dict) else value, limit).strip(" -•*")
        if text and text.casefold() not in {r.casefold() for r in result}:
            result.append(text)
        if len(result) == maximum:
            break
    return result


# ---------------------------------------------------------------------- de definitie
def normalise_definition(raw: Any, *, origin: str = "ai") -> dict[str, Any] | None:
    """Een bruikbare definitie heeft een object, een verandering en minstens één anker.

    De code nummert de ankers (A1, A2, ...). Het model kan zo geen anker verzinnen dat niet in de definitie staat.
    `herkomst` houdt een AI-voorstel en een menselijke aanpassing uit elkaar.
    """
    if not isinstance(raw, dict):
        return None
    subject, change = clip(raw.get("object"), 160), clip(raw.get("verandering"), 300)
    anchors = _texts(raw.get("ankers"), 160, MAX_ANCHORS)
    if not subject or not change or not anchors:
        return None
    return {
        "object": subject,
        "verandering": change,
        "ankers": [{"id": f"A{n}", "tekst": text} for n, text in enumerate(anchors, 1)],
        "grenzen": _texts(raw.get("grenzen"), 200, MAX_BOUNDARIES),
        "herkomst": "mens" if origin == "mens" else "ai",
        "versie": CODEBOOK_VERSION,
    }


def definition_of(baseline: dict[str, Any]) -> dict[str, Any] | None:
    definition = (baseline.get("content") or {}).get("definitie")
    return definition if isinstance(definition, dict) and definition.get("ankers") else None


def zelfde_definitie(oud: dict[str, Any] | None, nieuw: dict[str, Any]) -> bool:
    """Zegt de nieuwe definitie hetzelfde als de oude? De oude gaat eerst door de normalisatie, zodat alleen de velden
    van een definitie tellen; de herkomst telt niet mee."""
    oud = normalise_definition(oud) or {}
    return {k: v for k, v in nieuw.items() if k != "herkomst"} == {k: v for k, v in oud.items() if k != "herkomst"}


def compact_rejected(baselines: list[dict[str, Any]], limit: int = REJECTED_MAX) -> list[dict[str, Any]]:
    """De nieuwste voorstellen die een mens afwees, met zijn reden: de ontdekstap stelt ze niet opnieuw voor."""
    afgewezen = sorted((b for b in baselines if b.get("status") == "rejected"), key=lambda b: str(b.get("updated_at") or ""), reverse=True)
    return [{**compact_definition(b), "reden": clip(b.get("reason"), 300)} for b in afgewezen[:limit]]


def compact_definition(baseline: dict[str, Any]) -> dict[str, Any]:
    """Een bestaande ontwikkeling zoals de ontdekstap haar ziet: zij mag die niet herhalen."""
    content = baseline.get("content") or {}
    definition = definition_of(baseline) or {}
    item = {"titel": clip(content.get("title"), 160), "verandering": clip(content.get("change_sentence"), 300)}
    if definition:
        item["object"] = definition.get("object")
        item["ankers"] = [a["tekst"] for a in definition.get("ankers") or []]
        item["grenzen"] = definition.get("grenzen") or []
    waarde = innovatie.van(baseline)
    if waarde and waarde["ids"]:
        item["innovatie"] = innovatie.namen(waarde["ids"])
    return item


# ---------------------------------------------------------------------- ontdekken
DEFINITION_FIELDS = {
    "object": "wat verandert: het product, de technologie in een toepassing, de grondstof, de markt of de regel",
    "verandering": "welke stap of beweging in welke richting, bijvoorbeeld 'van proeffabriek naar productie op fabrieksschaal'",
    "ankers": "twee tot vijf kenmerken die een bron letterlijk kan laten zien. Ieder anker noemt het object én de stap, "
              "bijvoorbeeld 'nieuwe of grotere fabriek voor precisiefermentatie van zuiveleiwit'",
    "grenzen": "een tot vier gevallen die er niet onder vallen, ook als ze erop lijken. Noem een naburige ontwikkeling als die bestaat",
}

def discovery_schema(max_items: int = DISCOVERY_MAX_PER_CALL) -> dict[str, Any]:
    return {
        "schema_version": DISCOVERY_PROCEDURE,
        "type": "object",
        "required": ["ontwikkelingen"],
        "ontwikkeling_fields": {
            "titel": "korte titel, hoogstens 10 woorden",
            "veranderingszin": "één zin: wat verandert er, bij wie, in welke richting",
            **DEFINITION_FIELDS,
            "kern_signaal_ids": "twee of meer id's uit de invoer (korte aliassen zoals s12), uit minstens twee bronnen, die deze ontwikkeling het duidelijkst laten zien",
            "reden": "waarom deze signalen samen op dezelfde verandering wijzen",
            "onbekenden": "hoogstens twee korte punten die nog onbekend zijn",
        },
        "limits": {"max_ontwikkelingen": max_items},
    }


def discovery_instructions(max_items: int = DISCOVERY_MAX_PER_CALL) -> str:
    return (
        "Stel ontwikkelingen voor uit deze signalen. Een ontwikkeling is een verandering die over tijd doorgaat: in capaciteit, productie, "
        "gebruik, markt, toegang, regels of samenwerking. Een onderwerp, een losse gebeurtenis of een bedrijf is geen ontwikkeling. "
        "Je ziet de signalen met maand en bron. Zoek juist verbanden tussen signalen uit verschillende maanden. "
        "Schrijf per ontwikkeling eerst de definitie: object, verandering, ankers en grenzen. "
        "Een anker is een kenmerk dat een bron letterlijk kan laten zien, met het object én de stap. "
        "Een ander signaal moet aan de ankers te toetsen zijn zonder de kernsignalen te kennen. "
        "Een anker is niet te breed: 'fermentatie' of 'investering' alleen is geen anker. Een anker is ook niet zo smal dat het maar op één bericht past. "
        "Een ontwikkeling vraagt minstens twee kernsignalen uit twee verschillende bronnen, met hetzelfde object en dezelfde verandering. "
        f"{kaart()['identiteit']} {kaart()['innovatie_regel']} "
        "Twee artikelen over hetzelfde bericht tellen als één. Gebruik de id's precies zoals ze in de invoer staan. "
        "Deel verder geen signalen in. Dat doet een aparte toets met jouw definities. "
        "Herhaal geen bestaande ontwikkeling uit de invoer. Stel ook geen afgewezen voorstel opnieuw voor: de mens gaf de reden erbij. Laat signalen weg die nergens bij passen; dat is een geldige uitkomst. "
        "Een knelpunt of toestand is geen ontwikkeling. Een aankondiging is geen realisatie. "
        f"Geef hoogstens {max_items} ontwikkelingen, de belangrijkste eerst. Schrijf kort, in normaal Nederlands. Geef geen beleidsadvies."
    )


DISCOVERY_SCHEMA = discovery_schema()
DISCOVERY_INSTRUCTIONS = discovery_instructions()


def compact_brief(brief: dict[str, Any], alias: str, level: str) -> dict[str, Any]:
    """Het signaal voor de ontdekstap, met een kort alias als id. Hoe lager het niveau, hoe minder tekst."""
    item: dict[str, Any] = {"id": alias, "maand": str(brief.get("datum") or "")[:7] or None, "bron": brief.get("bron"),
                            "titel": clip(brief.get("titel"), 140)}
    if level == "volledig":
        item.update(samenvatting=brief.get("samenvatting"), gebeurtenissen=brief.get("gebeurtenissen"),
                    onderwerpen=brief.get("onderwerpen"), innovatie=brief.get("innovatie"),
                    opgaven_en_mechanismen=brief.get("opgaven_en_mechanismen"))
    elif level == "kort":
        item.update(samenvatting=clip(brief.get("samenvatting"), 200), gebeurtenissen=[clip(e, 120) for e in (brief.get("gebeurtenissen") or [])[:1]],
                    onderwerpen=(brief.get("onderwerpen") or [])[:2], innovatie=brief.get("innovatie"))
    elif level == "kern":
        item["samenvatting"] = clip(brief.get("samenvatting"), 100)
    return {k: v for k, v in item.items() if v not in (None, "", [])}


def translate_seeds(output: Any, aliases: dict[str, str]) -> Any:
    """Zet de korte aliassen in de kernsignalen terug naar signaal-id's. Een onbekend alias valt weg."""
    if not isinstance(output, dict) or not isinstance(output.get("ontwikkelingen"), list):
        return output
    items = []
    for item in output["ontwikkelingen"]:
        if isinstance(item, dict):
            item = {**item, "kern_signaal_ids": [aliases[str(a)] for a in item.get("kern_signaal_ids") or [] if str(a) in aliases]}
        items.append(item)
    return {**output, "ontwikkelingen": items}


def normalise_discovery(output: Any, signal_ids: set[str], sources: dict[str, str] | None = None,
                        min_seeds: int = 2, min_sources: int = 2, max_items: int = DISCOVERY_MAX_PER_CALL) -> list[dict[str, Any]]:
    """Een voorstel telt alleen met een bruikbare definitie en kernsignalen uit de invoer, uit genoeg bronnen.

    Kernsignalen zijn een aanwijzing, geen indeling. Een signaal mag kernsignaal zijn van meer voorstellen.
    """
    sources = sources or {}
    if not isinstance(output, dict) or not isinstance(output.get("ontwikkelingen"), list):
        raise TaalmodelFout("Het model gaf geen lijst met ontwikkelingen terug.")
    found = []
    for item in output["ontwikkelingen"][:max_items]:
        if not isinstance(item, dict):
            continue
        definition = normalise_definition(item)
        title, sentence = clip(item.get("titel"), 160), clip(item.get("veranderingszin"), 600)
        seeds = [s for s in dict.fromkeys(str(x) for x in item.get("kern_signaal_ids") or []) if s in signal_ids]
        distinct = {str(sources.get(s) or "").strip().lower() for s in seeds} - {"", "onbekend"}
        if not definition or not title or not sentence or len(seeds) < min_seeds or (sources and len(distinct) < min_sources):
            continue
        found.append({
            "title": title, "change_sentence": sentence,
            "definitie": definition, "seed_ids": seeds, "rationale": clip(item.get("reden"), 800),
            "unknowns": _texts(item.get("onbekenden"), 300, 6),
        })
    return found


# ---------------------------------------------------------------------- samenvoegen
MERGE_SCHEMA = {
    "schema_version": MERGE_PROCEDURE,
    "type": "object",
    "required": ["groepen"],
    "groep_fields": {
        "ids": "exacte id's van definities uit de invoer die dezelfde verandering beschrijven; een id in hoogstens één groep",
        "titel": "korte titel voor de samengevoegde ontwikkeling, hoogstens 10 woorden",
        "veranderingszin": "één zin: wat verandert er, bij wie, in welke richting",
    },
}

MERGE_INSTRUCTIONS = (
    "Deze definities komen uit verschillende groepen signalen. Voeg definities samen die dezelfde verandering beschrijven: "
    f"hetzelfde object en dezelfde verandering. {kaart()['identiteit']} {kaart()['innovatie_regel']} "
    "Voeg niet samen als alleen het onderwerp, de technologie of het bedrijf gelijk is. "
    "Definities die je niet noemt, blijven los staan. Schrijf kort, in normaal Nederlands."
)


def normalise_groups(output: Any, known: set[str]) -> list[dict[str, Any]]:
    if not isinstance(output, dict) or not isinstance(output.get("groepen"), list):
        raise TaalmodelFout("Het model gaf geen lijst met groepen terug.")
    used: set[str] = set()
    groups = []
    for item in output["groepen"]:
        if not isinstance(item, dict):
            continue
        ids = [i for i in dict.fromkeys(str(x) for x in item.get("ids") or []) if i in known and i not in used]
        if len(ids) < 2:
            continue
        used.update(ids)
        groups.append({"ids": ids, "title": clip(item.get("titel"), 160), "change_sentence": clip(item.get("veranderingszin"), 600)})
    return groups


def _interleave(lists: list[list[Any]], maximum: int, key: Callable[[Any], str]) -> list[Any]:
    """Neem om beurten uit iedere lijst, zonder dubbelen. Zo blijven ankers van alle delen vertegenwoordigd."""
    result: list[Any] = []
    for position in range(max((len(items) for items in lists), default=0)):
        for items in lists:
            if position < len(items) and key(items[position]).casefold() not in {key(r).casefold() for r in result}:
                result.append(items[position])
            if len(result) == maximum:
                return result
    return result


def merge_definitions(found: list[dict[str, Any]], groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Voeg voorstellen per groep samen; ankers, grenzen en kernsignalen worden verenigd."""
    by_id = {f["id"]: f for f in found}
    merged, used = [], set()
    for group in groups:
        members = [by_id[i] for i in group["ids"]]
        used.update(group["ids"])
        first = members[0]
        definitions = [m["definitie"] for m in members]
        anchors = _interleave([[a["tekst"] for a in d["ankers"]] for d in definitions], MAX_ANCHORS, str)
        merged.append({
            "title": group["title"] or first["title"], "change_sentence": group["change_sentence"] or first["change_sentence"],
            "definitie": {**first["definitie"],
                          "ankers": [{"id": f"A{n}", "tekst": text} for n, text in enumerate(anchors, 1)],
                          "grenzen": _interleave([d.get("grenzen") or [] for d in definitions], MAX_BOUNDARIES, str)},
            "seed_ids": list(dict.fromkeys(s for m in members for s in m["seed_ids"])),
            "rationale": " ".join(dict.fromkeys(m["rationale"] for m in members if m.get("rationale")))[:800],
            "unknowns": list(dict.fromkeys(u for m in members for u in m.get("unknowns") or []))[:6],
        })
    merged.extend(f for f in found if f["id"] not in used)
    return merged


# ---------------------------------------------------------------------- blokken
def discovery_order(pool: list[str], briefs: dict[str, dict[str, Any]]) -> list[str]:
    """Zet verwante signalen naast elkaar (zelfde innovatie, zelfde opgave- of mechanismecodes, zelfde onderwerp).

    Past niet alles in één aanroep, dan komen verwante signalen zo vaker in hetzelfde blok. Dat voorkomt
    dat één ontwikkeling over blokken wordt verdeeld en per blok te weinig signalen heeft.
    """
    def key(card_id: str) -> tuple[str, str, str, str]:
        brief = briefs[card_id]
        anker = ",".join(sorted(brief.get("innovatie") or []))
        codes = ",".join(sorted(brief.get("opgaven_en_mechanismen") or []))
        topic = str((brief.get("onderwerpen") or [""])[0]).casefold()
        return anker, codes, topic, str(brief.get("datum") or "")
    return sorted(pool, key=key)


def discovery_chunks(pool: list[str], briefs: dict[str, dict[str, Any]], *, max_input_tokens: int | None,
                     overhead_tokens: int) -> list[list[str]]:
    """Verdeel de signalen in zo groot mogelijke blokken die binnen de invoergrens van het model passen."""
    if not isinstance(max_input_tokens, int) or max_input_tokens <= 0:
        size = DISCOVERY_DEFAULT_SIGNALS_PER_CALL
        return [pool[i:i + size] for i in range(0, len(pool), size)]
    room = int((max_input_tokens - overhead_tokens) * 0.85)
    chunks: list[list[str]] = []
    current: list[str] = []
    used = 0
    for card_id in pool:
        cost = len(json.dumps(briefs[card_id], ensure_ascii=False).encode("utf-8")) // 4 + 2
        full = len(current) >= DISCOVERY_MAX_SIGNALS_PER_CALL or (used + cost > room and len(current) >= DISCOVERY_MIN_SIGNALS_PER_CALL)
        if current and full:
            chunks.append(current)
            current, used = [], 0
        current.append(card_id)
        used += cost
    if current:
        chunks.append(current)
    return chunks


Runner = Callable[..., tuple[Any, str, Any]]


def discover(run: Runner, pool: list[str], briefs: dict[str, dict[str, Any]], existing: list[dict[str, Any]], *,
             rejected: list[dict[str, Any]] | None = None, task: str, sources: dict[str, str], max_input_tokens: int | None, max_output_tokens: int | None = None,
             max_definitions: int = DISCOVERY_MAX_PER_CALL, progress: Callable[[int, int], None] | None = None) -> dict[str, Any]:
    """Stap 1 en 2: ontdek definities en voeg dubbele definities samen.

    - Eerst de hele periode in één aanroep, met de rijkste invoer die past: volledig, kort, kern, alleen titel.
      Zo vindt het model verbanden over de maanden heen. Een te grote invoer kost niets: de code weigert haar vóór de aanroep.
    - Past niets, of mislukt die aanroep, dan groepen: zo groot als de invoergrens toelaat, verwante signalen bij elkaar.
      Daarna voegt het model dubbele definities samen.
    - De signalen krijgen korte aliassen (s1, s2, ...); dat houdt invoer en uitvoer klein.

    `run(procedure, instructions, task, schema, model_input, normalise, step=...)` voert één modelaanroep uit
    en geeft (inhoud, run-ID, kosten) terug. Ontdekken en samenvoegen gebruiken het modelprofiel van de stap
    "Ontwikkeling vormen" als dat is ingesteld; anders het contextprofiel.
    """
    progress = progress or (lambda done, total: None)
    ordered = discovery_order(pool, briefs)
    aliases = {f"s{number}": card_id for number, card_id in enumerate(ordered, 1)}
    alias_of = {card_id: alias for alias, card_id in aliases.items()}
    found: list[dict[str, Any]] = []
    result: dict[str, Any] = {"definitions": [], "run_ids": [], "model_calls": 0, "cost": 0.0, "stopped": None, "budget_stop": False,
                              "chunks": 0, "route": None, "detail": None, "notice": None}

    def call(signal_briefs: list[dict[str, Any]], ids: list[str], max_items: int) -> None:
        items, run_id, cost = run(DISCOVERY_PROCEDURE, discovery_instructions(max_items), task, discovery_schema(max_items),
                                  {"signalen": signal_briefs, "bestaande_ontwikkelingen": existing, "afgewezen_voorstellen": rejected or []},
                                  lambda parsed: normalise_discovery(translate_seeds(parsed, aliases), set(ids), sources, max_items=max_items),
                                  step="development")
        result["model_calls"] += 1
        result["run_ids"].append(run_id)
        result["cost"] += float(cost or 0)
        found.extend({**item, "id": f"d{len(found) + i + 1}"} for i, item in enumerate(items))

    # 1. De hele periode in één aanroep.
    whole_max = max(DISCOVERY_MAX_PER_CALL, min(max_definitions, (max_output_tokens or 0) // OUTPUT_TOKENS_PER_DEFINITION))
    if len(ordered) <= DISCOVERY_WHOLE_MAX_SIGNALS:
        for level in DETAIL_LEVELS:
            try:
                call([compact_brief(briefs[c], alias_of[c], level) for c in ordered], ordered, whole_max)
            except InputTooLarge:
                continue
            except StorageBudgetError as error:
                result.update(stopped=str(error)[:300], budget_stop=True)
                return result
            except TaalmodelFout as error:
                result["notice"] = f"Eén aanroep over de hele periode lukte niet ({str(error)[:160]})."
                break
            result.update(route="hele_periode", detail=level, chunks=1)
            progress(1, 1)
            break
        else:
            result["notice"] = "De hele periode paste niet in één aanroep, ook niet ingekort."
    # 2. Groepen, als de hele periode niet lukte.
    if result["route"] is None:
        full = {c: compact_brief(briefs[c], alias_of[c], "volledig") for c in ordered}
        overhead = (len(discovery_instructions()) + len(json.dumps(DISCOVERY_SCHEMA, ensure_ascii=False))
                    + len(json.dumps(existing, ensure_ascii=False))) // 3 + 2500
        queue = discovery_chunks(ordered, full, max_input_tokens=max_input_tokens, overhead_tokens=overhead)
        result.update(route="groepen", detail="volledig", chunks=len(queue))
        result["notice"] = f"{result['notice'] or ''} Gelezen in groepen; dubbele definities zijn samengevoegd.".strip()
        done = 0
        while queue:
            chunk = queue.pop(0)
            try:
                call([full[c] for c in chunk], chunk, DISCOVERY_MAX_PER_CALL)
            except InputTooLarge as error:
                # De schatting van de blokgrootte was te ruim: splits het blok. Er is niets verstuurd.
                if len(chunk) >= 2 * DISCOVERY_MIN_SIGNALS_PER_CALL:
                    half = len(chunk) // 2
                    queue[:0] = [chunk[:half], chunk[half:]]
                    result["chunks"] += 1
                else:
                    result["stopped"] = str(error)[:300]
                continue
            except StorageBudgetError as error:
                result.update(stopped=str(error)[:300], budget_stop=True)
                break
            except TaalmodelFout as error:
                result["stopped"] = str(error)[:300]
                continue
            done += 1
            progress(done, result["chunks"])
        if result["chunks"] > 1 and len(found) > 1 and not result["budget_stop"]:
            try:
                briefs_for_merge = [{"id": f["id"], "titel": f["title"], "verandering": f["change_sentence"], "object": f["definitie"]["object"],
                                     "ankers": [a["tekst"] for a in f["definitie"]["ankers"]]} for f in found]
                groups, run_id, cost = run(MERGE_PROCEDURE, MERGE_INSTRUCTIONS, "Voeg dubbele definities samen.", MERGE_SCHEMA,
                                           {"definities": briefs_for_merge}, lambda parsed: normalise_groups(parsed, {f["id"] for f in found}),
                                           step="development")
                result["model_calls"] += 1
                result["run_ids"].append(run_id)
                result["cost"] += float(cost or 0)
                merged = merge_definitions(found, groups)
                found.clear()
                found.extend(merged)
            except (StorageBudgetError, TaalmodelFout) as error:
                # Zonder samenvoegen gaan de losse definities de toets in; de toets en de drempel vangen dubbelen deels op.
                result["stopped"] = result["stopped"] or f"Samenvoegen niet gelukt: {str(error)[:200]}"
                result["budget_stop"] = result["budget_stop"] or isinstance(error, StorageBudgetError)
    found.sort(key=lambda f: len(f["seed_ids"]), reverse=True)
    result["definitions"] = found[:MAX_NEW_DEFINITIONS]
    return result


# ---------------------------------------------------------------------- definitie voor een bestaande ontwikkeling
DEFINE_SCHEMA = {
    "schema_version": DEFINE_PROCEDURE,
    "type": "object",
    "required": ["definities"],
    "definitie_fields": {"id": "exacte id van de ontwikkeling uit de invoer", **DEFINITION_FIELDS},
}

DEFINE_INSTRUCTIONS = (
    "Schrijf voor iedere ontwikkeling in de invoer de definitie waarmee een toets nieuwe signalen kan indelen: object, verandering, "
    "ankers en grenzen. Blijf bij de titel en de veranderingszin: verbreed of versmal de ontwikkeling niet. "
    "Gebruik de signalen eronder om de ankers concreet te maken. Een anker is een kenmerk dat een bron letterlijk kan laten zien, "
    "met het object én de stap. 'Fermentatie' of 'investering' alleen is geen anker. "
    "Noem bij de grenzen wat er op lijkt maar er niet onder valt, zoals een signaal dat een mens eerder weghaalde. "
    "Schrijf kort, in normaal Nederlands. Geef geen beleidsadvies."
)


def normalise_defined(output: Any, known: set[str]) -> dict[str, dict[str, Any]]:
    if not isinstance(output, dict) or not isinstance(output.get("definities"), list):
        raise TaalmodelFout("Het model gaf geen lijst met definities terug.")
    result: dict[str, dict[str, Any]] = {}
    for item in output["definities"]:
        if isinstance(item, dict) and str(item.get("id") or "") in known and str(item["id"]) not in result:
            definition = normalise_definition(item)
            if definition:
                result[str(item["id"])] = definition
    return result


DEFINITION_EDIT_KEYS = ("object", "verandering", "ankers", "grenzen")


def edited_definition(current: dict[str, Any] | None, payload: dict[str, Any], *, default_change: str = "") -> dict[str, Any] | None:
    """Een menselijke aanpassing van object, ankers of grenzen.

    Ankers en grenzen komen als lijst of als tekst met een regel per waarde. Zonder eerdere definitie is de
    veranderingszin de standaard voor 'verandering'. Geeft None als de aanvraag de definitie niet raakt.
    """
    if not any(key in payload for key in DEFINITION_EDIT_KEYS):
        return None
    current = current or {}
    merged = {
        "object": payload.get("object", current.get("object")),
        "verandering": payload.get("verandering") or current.get("verandering") or default_change,
        "ankers": payload.get("ankers", [a.get("tekst") for a in current.get("ankers") or [] if isinstance(a, dict)]),
        "grenzen": payload.get("grenzen", current.get("grenzen") or []),
    }
    definition = normalise_definition(merged, origin="mens")
    if definition is None:
        raise ValueError("Een definitie heeft een object, een verandering en minstens één anker nodig.")
    return definition
