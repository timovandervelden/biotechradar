"""De regel van de relevantietriage: de begrippen uit de transitiekaart en de weg van de antwoorden van Jev naar een uitkomst.

Zuivere regels zonder opslag of model. Vraag, opties en criteria staan in de transitiekaart onder `toets.triage`;
deze module houdt alleen de regel en de drempels. De code beslist met de regel uit de kaart (`toets.triage.regel`), zonder score:

- de ruisoptie → geen aansluiting aangetoond;
- een opgave vanaf de drempel ja → haakt aan; alle opgaven vanaf die drempel, sterkste eerst;
- iedere opgave onder de drempel nee → geen aansluiting aangetoond;
- anders, en bij een vraag zonder geldig antwoord → onvoldoende informatie.

Hoogstens `MAX_DEELOPGAVEN` deelopgaven boven de drempel tellen als geraakt, sterkste eerst; alle kansen blijven bewaard.
De aanroep van Jev staat in `signal_triage.py`.
"""

from __future__ import annotations

from typing import Any, Collection, Mapping, TypedDict

from .kaart_context import (TECHNOLOGIE_TYPE, huidige_kaartenset, innovaties, innovatietypen, opgavecatalogus, opgavefilter, oude_codes, toetsvragen,
                            triage_catalogus)

_KAARTEN = huidige_kaartenset()
# De catalogusversie noemt de kaartversie: een nieuwe kaartversie stelt de vragen opnieuw.
TRIAGE_CATALOG_VERSION = f"triage-catalog-v6-kaart-{_KAARTEN.transitiekaart['kaartversie']}"
TRIAGE_OUTCOMES = ("haakt_aan", "geen_aansluiting_aangetoond", "onvoldoende_informatie")
# Voorlopige drempels, gekozen op de betekenis van een Noul-kans en niet gemeten.
# `match`: vanaf deze kans telt een antwoord als ja. `no_match`: onder deze kans
# telt het als nee. Daartussen is twijfel. Een gemist relevant signaal weegt
# zwaarder dan een extra kaart; daarom ligt `match` op 0,5. Een gelabelde proef
# stelt de definitieve waarden vast (`evaluate_trial`).
DEFAULT_THRESHOLDS = {"version": "triage-drempels-v3-voorlopig", "match": 0.5, "no_match": 0.2}
# Versie van de beslisregel in `decide`. Verhoog deze bij iedere wijziging van
# de regel. Een nieuwe regel- of drempelversie herberekent de uitkomst uit de
# opgeslagen Jev-kansen, zonder nieuwe Jev-aanroep, zolang de vragen (catalogus
# en procedure) en de kaartversie gelijk zijn.
TRIAGE_RULE_VERSION = "triage-regel-v6"

# Vragen, opties en criteria komen uit de kaart; de code houdt alleen de regel en de drempels.
TRIAGE_VRAGEN = toetsvragen(_KAARTEN, "triage")
# De opgaven aan de poort en de deelopgaven van de tweede aanroep. `include` is het ja-criterium, `exclude` het nee-criterium.
OPGAVE_CATALOG: list[dict[str, Any]] = opgavecatalogus(_KAARTEN)
OPGAVE_IDS = tuple(item["id"] for item in OPGAVE_CATALOG)
TRIAGE_CATALOG: list[dict[str, Any]] = triage_catalogus(_KAARTEN)
TRIAGE_CATALOG_IDS = tuple(item["id"] for item in TRIAGE_CATALOG)
OPGAVEFILTER: list[dict[str, Any]] = opgavefilter(_KAARTEN)
INNOVATIES: list[dict[str, Any]] = innovaties(_KAARTEN)
INNOVATIETYPEN: list[dict[str, Any]] = innovatietypen(_KAARTEN)
SOORTEN = {optie["id"]: optie["naam"] for optie in TRIAGE_VRAGEN["soortvraag"]["opties"]}
RUIS = TRIAGE_VRAGEN["soortvraag"]["ruis"]
MAX_DEELOPGAVEN = int(TRIAGE_VRAGEN["deelopgavevraag"]["max_deelopgaven"])
INNOVATIE_DREMPEL = float(TRIAGE_VRAGEN["innovatievraag"]["naam"]["drempel"])
MAX_INNOVATIES = int(TRIAGE_VRAGEN["innovatievraag"]["naam"]["max_innovaties"])
# De twee antwoorden op de innovatievraag die geen innovatie uit de lijst zijn (kaart: `innovatievraag.naam.nieuw` en `.geen`).
NIEUWE_INNOVATIE = "nieuw"
GEEN_INNOVATIE = "geen"
# Een ondersteunende technologie, zoals opschalingscapaciteit, komt na een inhoudelijke innovatie die ook boven de drempel ligt.
ONDERSTEUNEND = {item["id"] for item in INNOVATIES if item["ondersteunend"]}
INNOVATIE_IDS = {item["id"] for item in INNOVATIES}
INNOVATIETYPE_IDS = {item["id"] for item in INNOVATIETYPEN}
FASE_IDS = {optie["id"] for optie in TRIAGE_VRAGEN["fasevraag"]["opties"]}


class Poort(TypedDict):
    """Wat de poort over één signaal zei, zoals de keten het leest. Eén vorm voor iedere run en voor kaarten zonder run.
    Een gewone dict: hij gaat ongewijzigd mee in JSON-uitvoer en in nepmodellen.

    - `soort`: id uit toets.triage.soortvraag.opties, of None (run zonder soortvraag, geen run, of onbekend label).
    - `innovatietype`: id uit innovatietypen, GEEN_INNOVATIE, of None. `innovatie_label`: de keuze van de naamvraag
      (id uit de lijst, NIEUWE_INNOVATIE, GEEN_INNOVATIE) of None. `innovaties`: de gekozen ids uit de lijst, sterkste eerst.
    - `fase`: id uit toets.triage.fasevraag.opties, of None. De kansen van soort en fase gaan mee voor zekerheid en drempel.
    Een menselijk triagelabel raakt de poort niet: de mens beslist uitkomst en deelopgaven, de poort de rest.
    """
    soort: str | None
    soort_kans: float | None
    innovatietype: str | None
    innovatie_label: str | None
    innovaties: list[str]
    fase: str | None
    fase_kans: float | None


POORT_LEEG: Poort = {"soort": None, "soort_kans": None, "innovatietype": None, "innovatie_label": None, "innovaties": [], "fase": None, "fase_kans": None}
# Oude runs en labels noemen CON-01 tot en met CON-06. Weg na de hertriage van alle kaarten.
OUDE_CODES = oude_codes(_KAARTEN)


def kandidaat_deelopgaven(opgaven: list[str]) -> list[str]:
    """De deelopgaven voor de tweede aanroep: die onder de ja-opgaven, plus de deelopgaven van elders in die transities."""
    transities = {item["transitie"] for item in OPGAVE_CATALOG if item["id"] in opgaven}
    return [d["id"] for d in TRIAGE_CATALOG if d["opgave"] in opgaven or (d["elders"] and d["transitie"] in transities)]


def innovatie_uit(keuzes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """De innovatie uit de poort: het type, het label, de kansen en de innovaties vanaf de drempel, een ondersteunende laatst.

    `gekozen` is leeg als Jev geen kiest. Bij nieuw blijven innovaties uit de lijst boven de drempel staan.
    """
    naam = keuzes["innovatie"]
    kansen, label = naam["kansen"], naam["label"]
    boven = [key for key, kans in kansen.items() if key not in (NIEUWE_INNOVATIE, GEEN_INNOVATIE) and kans >= INNOVATIE_DREMPEL]
    if label and label not in (NIEUWE_INNOVATIE, GEEN_INNOVATIE) and label not in boven:
        boven.append(label)
    gekozen = sorted(boven, key=lambda key: (key in ONDERSTEUNEND, -kansen.get(key, 0.0)))[:MAX_INNOVATIES]
    return {"type": keuzes["innovatie_type"], "label": label, "kansen": kansen, "gekozen": [] if label == GEEN_INNOVATIE else gekozen}


def strongest_first(ids: list[str], probabilities: Any) -> list[str]:
    """Opgaven op volgorde van de Jev-kans, hoogste eerst. Bij gelijke kans blijft de volgorde van `ids`.

    Een ontbrekende of niet-numerieke kans telt als laagste.
    """
    kansen = probabilities if isinstance(probabilities, dict) else {}

    def kans(item_id: str) -> float:
        value = kansen.get(item_id)
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else float("-inf")

    return sorted(ids, key=kans, reverse=True)


def nieuwe_ids(ids: Any) -> Any:
    """ID's van een oude run of een oud label (CON-01 tot en met CON-06) als ID's van de kaart. Nieuwe ID's blijven gelijk."""
    return list(dict.fromkeys(OUDE_CODES.get(i, i) for i in ids)) if isinstance(ids, list) else ids


def met_nieuwe_ids(result: Any) -> Any:
    """Een opgeslagen uitkomst met de ID's van de kaart. De enige vertaling van oude CON-codes."""
    if not isinstance(result, dict):
        return result
    uit = {**result, **{key: nieuwe_ids(result[key]) for key in ("matched_ids", "uncertain_ids") if key in result}}
    if isinstance(result.get("probabilities"), dict):
        uit["probabilities"] = {OUDE_CODES.get(key, key): value for key, value in result["probabilities"].items()}
    if isinstance(result.get("matches"), list):
        uit["matches"] = [{**m, "id": OUDE_CODES.get(m.get("id"), m.get("id"))} if isinstance(m, dict) else m for m in result["matches"]]
    return uit


def decide(kansen: dict[str, float | None], soort: str | None, coverage: dict[str, Any], thresholds: dict[str, Any] | None = None) -> dict[str, Any]:
    """Bepaal de uitkomst in code met de regel uit de kaart (`toets.triage.regel`). Het model beslist de eindstatus niet zelf.

    `kansen` is de ja-kans per opgave en, na de tweede aanroep, per deelopgave. `soort` is het gekozen label van de soortvraag.

    - Onvolledige invoer, of een vraag zonder geldig antwoord → `onvoldoende_informatie` met de ontbrekende vraag-id's.
    - De ruisoptie → `geen_aansluiting_aangetoond`.
    - Een opgave vanaf `match` → `haakt_aan`; `opgaven` zijn alle opgaven vanaf `match`, sterkste eerst.
    - Iedere opgave onder `no_match` → `geen_aansluiting_aangetoond`.
    - Anders → `onvoldoende_informatie` met de opgaven in de twijfelband.

    De deelopgaven bepalen alleen `matched_ids`: hoogstens `MAX_DEELOPGAVEN` vanaf `match`, sterkste eerst. Haalt geen deelopgave
    de drempel, dan de sterkste (`tag_basis` hoogste_kans). `probabilities` bewaart alle kansen.
    """
    limits = thresholds or DEFAULT_THRESHOLDS
    match_at, no_match_below = float(limits["match"]), float(limits["no_match"])
    redenen = TRIAGE_VRAGEN["redenen"]
    opgaven = {item_id: kansen.get(item_id) for item_id in OPGAVE_IDS}
    deelopgaven = {item_id: kansen[item_id] for item_id in TRIAGE_CATALOG_IDS if kansen.get(item_id) is not None}
    missing = (["soort"] if soort not in SOORTEN else []) + [item_id for item_id, value in opgaven.items() if value is None]
    ja = strongest_first([i for i, v in opgaven.items() if v is not None and v >= match_at], opgaven)
    twijfel = strongest_first([i for i, v in opgaven.items() if v is not None and no_match_below <= v < match_at], opgaven)
    namen = {item["id"]: item["name"] for item in OPGAVE_CATALOG}
    woorden = {"soort": SOORTEN.get(soort), "opgaven": ", ".join(namen[i] for i in ja or twijfel)}
    tagged: list[str] = []
    tag_basis = None
    uncertain: list[str] = []
    if not coverage.get("complete", False):
        outcome, reason = "onvoldoende_informatie", coverage.get("reason") or redenen["onvolledig"]
    elif missing:
        outcome, reason = "onvoldoende_informatie", redenen["onvolledig"]
    elif soort == RUIS:
        outcome, reason = "geen_aansluiting_aangetoond", redenen["ruis"].format(**woorden)
    elif ja:
        outcome, reason = "haakt_aan", redenen["haakt_aan"].format(**woorden)
        boven = strongest_first([i for i, v in deelopgaven.items() if v >= match_at], deelopgaven)[:MAX_DEELOPGAVEN]
        if boven:
            tagged, tag_basis = boven, "drempel"
        elif deelopgaven:
            tagged, tag_basis = strongest_first(list(deelopgaven), deelopgaven)[:1], "hoogste_kans"
    elif not twijfel:
        outcome, reason = "geen_aansluiting_aangetoond", redenen["geen_opgave"].format(**woorden)
    else:
        outcome, reason, uncertain = "onvoldoende_informatie", redenen["twijfel_opgave"].format(**woorden), twijfel
    catalog = {item["id"]: item for item in TRIAGE_CATALOG}
    return {
        "outcome": outcome,
        "reason": reason,
        "opgaven": ja if outcome == "haakt_aan" else [],
        "matched_ids": tagged,
        "tag_basis": tag_basis,
        "uncertain_ids": uncertain,
        "missing_ids": missing if outcome == "onvoldoende_informatie" else [],
        "matches": [{"id": i, "name": catalog[i]["name"], "kind": catalog[i]["kind"], "probability": deelopgaven[i]} for i in tagged],
        "probabilities": kansen,
        "thresholds": {"version": limits.get("version"), "match": match_at, "no_match": no_match_below},
        "rule_version": TRIAGE_RULE_VERSION,
        "coverage": coverage,
        "label": "Modelvoorstel van Jev. Geen bewezen impact, geen beleidsadvies en geen instrumentfit.",
    }


def uitkomst(antwoorden: dict[str, Any], coverage: dict[str, Any], thresholds: dict[str, Any] | None = None) -> dict[str, Any]:
    """De volledige uitkomst van een run: de regel op de kansen, plus soort, innovatie en fase uit de keuzes. De keten leest
    haar via `poort_uit`."""
    keuzes = antwoorden["keuzes"]
    return {**decide(antwoorden["kansen"], keuzes["soort"]["label"], coverage, thresholds),
            "soort": keuzes["soort"], "innovatie": innovatie_uit(keuzes), "fase": keuzes["fase"]}


def poort_uit(result: Mapping[str, Any] | None) -> Poort:
    """De enige lezer van een opgeslagen uitkomst voor de keten, naast de schrijver `uitkomst`.

    - Geen resultaat: POORT_LEEG.
    - Zonder `innovatie` (run met alleen een technologievraag): de ids onder `technologie.gekozen` zijn de innovaties, type TECHNOLOGIE_TYPE.
    - Zonder `soort`: soort None. Een label dat de kaart niet kent, telt ook als None. Ids die de lijst niet kent, vallen weg.
    """
    if not isinstance(result, Mapping):
        return dict(POORT_LEEG)
    soort, soort_kans = _gekozen(result.get("soort"), SOORTEN)
    fase, fase_kans = _gekozen(result.get("fase"), FASE_IDS)
    raw = result.get("innovatie")
    if isinstance(raw, Mapping):
        innovatietype, _ = _gekozen(raw.get("type"), INNOVATIETYPE_IDS | {GEEN_INNOVATIE})
        label = raw.get("label") if isinstance(raw.get("label"), str) else None
        ids = [i for i in raw.get("gekozen") or [] if i in INNOVATIE_IDS]
    else:
        ids = [i for i in ((result.get("technologie") or {}).get("gekozen") or []) if i in INNOVATIE_IDS]
        innovatietype, label = (TECHNOLOGIE_TYPE if ids else None), None
    return {"soort": soort, "soort_kans": soort_kans, "innovatietype": innovatietype, "innovatie_label": label, "innovaties": ids,
            "fase": fase, "fase_kans": fase_kans}


def _gekozen(keuze: Any, bekend: Collection[str]) -> tuple[str | None, float | None]:
    """Label en kans van een opgeslagen Choice {label, kansen}; (None, None) als het label onbekend is."""
    if not isinstance(keuze, Mapping) or keuze.get("label") not in bekend:
        return None, None
    label = keuze["label"]
    kans = (keuze.get("kansen") or {}).get(label)
    return label, (float(kans) if isinstance(kans, (int, float)) and not isinstance(kans, bool) else None)


def nieuwe_innovatie(poort: Poort) -> bool:
    """Venster Nieuwe innovatie: Jev koos een innovatietype maar als naam `nieuw`."""
    return poort["innovatie_label"] == NIEUWE_INNOVATIE and poort["innovatietype"] not in (None, GEEN_INNOVATIE)


def recomputable(result: Any) -> bool:
    """Bevat een opgeslagen uitkomst alle Jev-antwoorden die de huidige regel nodig heeft: de kans per opgave en de soort?"""
    probabilities = result.get("probabilities") if isinstance(result, dict) else None
    return (isinstance(probabilities, dict) and all(item_id in probabilities for item_id in OPGAVE_IDS)
            and isinstance(result.get("soort"), dict) and "label" in result["soort"])
