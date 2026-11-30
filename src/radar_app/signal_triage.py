"""Relevantietriage van signaalkaarten met Jev (TypeSafe System One): de aanroepen, de vastlegging en de proef.

Jev krijgt aan de poort vier vragen over de signaalkaart, in één aanroep. Vraag, opties
en criteria staan in de transitiekaart onder `toets.triage`:

- de soortvraag (Choice): wat de bron meldt; één optie is ruis;
- één opgavevraag (Noul) per opgave van de transitiekaart met een ja- en een nee-criterium;
- de innovatievraag (Choice): het type innovatie en de innovatie uit de lens van het
  domein, of nieuw of geen;
- de fasevraag (Choice): de fase op de X-curve.

De code beslist met de regel in `triage_regel.py`, zonder score.

Alleen een relevant signaal krijgt een tweede aanroep: één Noul per deelopgave onder de
ja-opgaven, plus de deelopgaven van elders in die transities.

Alle vragen lopen parallel en zien elkaars antwoord niet. Jev geeft per Noul alleen de kans
op "ja" en per Choice een label met de kans per optie. Jev schrijft geen uitleg; de
bronpassages blijven de controleerbare onderbouwing.

Datavorm van de antwoorden, voor beide aanroepen gelijk:

    Keuze = {"label": str | None, "kansen": {optie: kans}}
    Antwoorden = {"kansen": {vraag-id: kans | None}, "keuzes": {vraag-id: Keuze}}

De uitkomst is een modelvoorstel voor de werkvoorraad. Het is geen bewezen impact, geen
beleidsadvies en geen instrumentfit. Een mens kan de uitkomst apart en versieerbaar corrigeren.
"""

from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal
from typing import Any, Callable
from uuid import uuid4

from .taalmodel import budgeted_call
from .step_errors import StepError, StepValidationError
from .storage_core import StorageBudgetError
from .jev_client import JEV_MODEL_ID
from .inhoud_op_kaart import bewijsalineas
from .triage_regel import (DEFAULT_THRESHOLDS, GEEN_INNOVATIE, INNOVATIES, INNOVATIETYPEN, NIEUWE_INNOVATIE, OPGAVE_CATALOG,
                           OPGAVE_IDS, SOORTEN, TRIAGE_CATALOG, TRIAGE_CATALOG_IDS, TRIAGE_CATALOG_VERSION, TRIAGE_OUTCOMES,
                           TRIAGE_RULE_VERSION, TRIAGE_VRAGEN, decide, kandidaat_deelopgaven, recomputable, uitkomst)


# Verhoog bij iedere wijziging van de vragen in de Jev-aanvraag. v8: vier vragen aan de poort, de deelopgaven in een tweede aanroep.
TRIAGE_PROCEDURE_VERSION = "signal-triage-jev-v8"
JEV_INPUT_PRICE_USD_PER_MILLION = Decimal("0.042")
# Conservatieve reservering per Jev-aanvraag in het gezamenlijke budget. Ruim
# boven de verwachte kosten (hoogstens circa 8.000 invoertokens).
JEV_RESERVATION_EUR = Decimal("0.001")
# Korte, gerichte invoer: samenvatting en kern van de kaart, niet het hele artikel.
MAX_STATE_CHARS = 12_000
MAX_PASSAGE_CHARS = 700
MAX_PASSAGES = 6


# Alleen gebruikt om een gevarieerde proefset voor te stellen. Een trefwoord is
# nooit een relevantieoordeel (architectuur §3.0).
STRATIFICATION_TERMS = (
    "eiwit", "protein", "fermentat", "kweekvlees", "cultivated", "plant-based", "plantaardig", "dairy", "zuivel",
    "prijs", "price", "cost", "kost", "verspilling", "waste", "reststroom", "side stream", "upcycl", "houdbaar",
    "shelf", "gezond", "health", "nutrition", "consument", "consumer", "acceptat", "regulat", "approval", "toelating",
)


class SignalTriageError(StepError):
    """De triage kon niet veilig worden uitgevoerd."""


class SignalTriageValidationError(StepValidationError):
    """De invoer of het modelantwoord voldoet niet aan het contract."""


def jev_cost(response: Any) -> Decimal | None:
    """Kosten van een Jev-antwoord uit de invoertokens.

    Het register telt in euro; het dollarbedrag is hoger en dus voorzichtig.
    """
    usage = _usage(response)
    input_tokens = usage.get("input_tokens") if isinstance(usage.get("input_tokens"), int) else None
    return Decimal(input_tokens) * JEV_INPUT_PRICE_USD_PER_MILLION / Decimal(1_000_000) if input_tokens is not None else None


def _usage(response: Any) -> dict[str, Any]:
    return response.get("usage") if isinstance(response, dict) and isinstance(response.get("usage"), dict) else {}


def _usage_totaal(usages: list[dict[str, Any]]) -> dict[str, Any]:
    """De tokens van alle aanroepen opgeteld, met het aantal aanroepen."""
    totaal: dict[str, Any] = {}
    for usage in usages:
        for key, value in usage.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                totaal[key] = totaal.get(key, 0) + value
    return {**totaal, "model_calls": len(usages)}


def _kosten_totaal(kosten: list[Decimal | None]) -> Decimal | None:
    bekend = [k for k in kosten if k is not None]
    return sum(bekend, Decimal("0")) if bekend else None


def _text(value: Any, limit: int = 600) -> str:
    if isinstance(value, dict):
        value = value.get("value", value.get("text"))
    if not isinstance(value, str):
        return ""
    value = value.strip()
    return "" if value.upper() == "UNKNOWN" else value[:limit]


def card_state(card: dict[str, Any], card_version_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Maak een korte modeltoestand van één kaartversie.

    Jev krijgt de kern van de kaart: titel, samenvatting, onderwerpen, events,
    uitspraken, de inhoudsvelden en de bronpassages. Met inhoud zijn dat de alinea's
    waar het bewijs staat, anders de eerste passages. Geen ID's, bronnaam of datum: die
    helpen het oordeel niet. Geeft de toestand en een dekkingsoverzicht terug.
    Zonder samenvatting en zonder passages is de invoer onvolledig; de uitkomst
    is dan altijd `onvoldoende_informatie`.
    """
    if not isinstance(card, dict):
        raise SignalTriageValidationError("De signaalkaart ontbreekt.")
    events = []
    for event in card.get("event_mentions", []) or []:
        if not isinstance(event, dict):
            continue
        item = {
            "verandering": _text(event.get("change"), 300),
            "soort": _text(event.get("event_type"), 60),
            "status": _text(event.get("statement_status"), 40),
            "richting": _text(event.get("direction"), 40),
            "toepassing": _text(event.get("application"), 160),
        }
        if any(item.values()):
            events.append({key: value for key, value in item.items() if value})
    claims = [
        _text(claim.get("text"), 300)
        for claim in card.get("claims", []) or [] if isinstance(claim, dict) and _text(claim.get("text"))
    ][:8]
    subjects = [
        _text(item.get("value"), 120)
        for item in card.get("subjects", []) or [] if isinstance(item, dict) and _text(item.get("value"))
    ][:10]
    # Met inhoud: de alinea's waar het bewijs van samenvatting en inhoud staat. Anders de eerste bronpassages.
    passages_all = bewijsalineas(card) or [
        {"id": str(item.get("id")), "tekst": item["text"]}
        for item in card.get("passages", []) or [] if isinstance(item, dict) and isinstance(item.get("text"), str) and _text(item.get("text"))
    ]
    passages = [{"id": item["id"], "tekst": item["tekst"][:MAX_PASSAGE_CHARS]} for item in passages_all[:MAX_PASSAGES]]
    state = {
        "titel": _text(card.get("title"), 300),
        "samenvatting": _text(card.get("summary"), 1200),
        "onderwerpen": subjects,
        "gebeurtenissen": events[:6],
        "uitspraken": claims,
        **({"inhoud": inhoud} if (inhoud := _inhoud_kort(card)) else {}),
        "bronpassages": passages,
    }
    while len(json.dumps(state, ensure_ascii=False)) > MAX_STATE_CHARS and state["bronpassages"]:
        state["bronpassages"].pop()
    has_content = bool(state["samenvatting"] or state["bronpassages"])
    coverage = {
        "passages_total": len(passages_all),
        "passages_sent": len(state["bronpassages"]),
        "passage_ids_sent": [item["id"] for item in state["bronpassages"]],
        "passages_truncated": len(state["bronpassages"]) < len(passages_all),
        "complete": has_content,
        "reason": None if has_content else "De kaart heeft geen samenvatting en geen bronpassages.",
    }
    return state, coverage


def _inhoud_kort(card: dict[str, Any]) -> dict[str, Any]:
    """De inhoudsvelden van de kaart zonder bewijs-ids, alleen de gevulde."""
    inhoud = card.get("inhoud") if isinstance(card.get("inhoud"), dict) else {}
    kort: dict[str, Any] = {}
    for veld, waarde in inhoud.items():
        if veld in {"samenvatting", "alineas", "niet_genoemd", "kaartversie"}:
            continue
        if isinstance(waarde, dict) and (tekst := _text(waarde.get("tekst") or waarde.get("keuze"), 600)):
            kort[veld] = tekst
        elif isinstance(waarde, list) and (items := [" · ".join(filter(None, (_text(i.get("keuze"), 40), _text(i.get("tekst"), 200))))
                                                      for i in waarde if isinstance(i, dict)]):
            kort[veld] = items
    return kort


# --- Vragenregister: iedere vraag staat direct in de vorm die Jev krijgt. De aanvraag en de lezer lopen over dit register.

def _noul(vraag: str, ja: str, nee: str, noot: str) -> dict[str, Any]:
    return {"type": "noul", "instructions": f"{vraag} {noot}", "criteria": {"true": ja, "false": nee}}


def _choice(vraag: str, opties: dict[str, str], noot: str) -> dict[str, Any]:
    return {"type": "choice", "instructions": f"{vraag} {noot}", "criteria": opties}


def poort_vragen(vragen: dict[str, Any] = TRIAGE_VRAGEN, opgaven: list[dict[str, Any]] = OPGAVE_CATALOG,
                 lijst: list[dict[str, Any]] = INNOVATIES, typen: list[dict[str, Any]] = INNOVATIETYPEN) -> dict[str, dict[str, Any]]:
    """De vragen van de eerste aanroep, per vraag-id. Ze lopen parallel en zien elkaars antwoord niet."""
    noot, soort, opgave, innovatie, fase = (vragen[key] for key in ("data_noot", "soortvraag", "opgavevraag", "innovatievraag", "fasevraag"))
    questions = {"soort": _choice(soort["vraag"], {o["id"]: o["tekst"] for o in soort["opties"]}, noot)}
    for item in opgaven:
        questions[item["id"]] = _noul(opgave["vraag"].format(naam=item["name"], omschrijving=item["omschrijving"]),
                                      opgave["ja_als"].format(ja_als=item["include"]),
                                      opgave["nee_als"].format(nee_als=item["exclude"], nee_altijd=opgave["nee_altijd"]), noot)
    questions["innovatie_type"] = _choice(innovatie["type"]["vraag"],
                                          {**{t["id"]: t["tekst"] for t in typen}, GEEN_INNOVATIE: innovatie["type"]["geen"]["tekst"]}, noot)
    naam = innovatie["naam"]
    questions["innovatie"] = _choice(naam["vraag"], {
        **{i["id"]: naam["optie"].format(naam=i["naam"], trefwoorden=", ".join(i["trefwoorden"])) for i in lijst},
        NIEUWE_INNOVATIE: naam["nieuw"]["tekst"], GEEN_INNOVATIE: naam["geen"]["tekst"]}, noot)
    questions["fase"] = _choice(fase["vraag"], {o["id"]: o["tekst"] for o in fase["opties"]}, noot)
    return questions


POORT_VRAGEN = poort_vragen()


def deelopgave_vragen(deelopgaven: list[str], vragen: dict[str, Any] = TRIAGE_VRAGEN) -> dict[str, dict[str, Any]]:
    """De vragen van de tweede aanroep: één Noul per deelopgave, met het doel en de criteria uit de kaart."""
    catalogus = {item["id"]: item for item in TRIAGE_CATALOG}
    return {i: _noul(vragen["deelopgavevraag"]["vraag"].format(naam=catalogus[i]["name"], doel=catalogus[i]["doel"]),
                     catalogus[i]["include"], catalogus[i]["exclude"], vragen["data_noot"]) for i in deelopgaven}


TRIAGE_ANSWER_IDS = tuple(POORT_VRAGEN) + TRIAGE_CATALOG_IDS


def jev_request(state: dict[str, Any], questions: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {"model": JEV_MODEL_ID, "state": {"signaalkaart": state}, "questions": questions}


# --- Antwoorden lezen.

def _probability(answer: Any) -> float | None:
    """Lees de ja-kans uit een Noul-antwoord.

    Het officiële antwoord is `{"type": "noul", "noul": 0.83}` (TypeSafe SDK 0.7.2).
    Andere vormen blijven toegestaan voor oudere tests en de lokale nepserver.
    """
    if isinstance(answer, bool):
        return None
    if isinstance(answer, (int, float)):
        value = float(answer)
    elif isinstance(answer, dict):
        value = None
        for key in ("noul", "probability", "p_true", "true_probability", "value", "score", "answer", "result"):
            candidate = answer.get(key)
            if isinstance(candidate, (int, float)) and not isinstance(candidate, bool):
                value = float(candidate)
                break
        if value is None and isinstance(answer.get("probabilities"), dict):
            candidate = answer["probabilities"].get("true", answer["probabilities"].get("yes"))
            if isinstance(candidate, (int, float)) and not isinstance(candidate, bool):
                value = float(candidate)
    else:
        return None
    return value if value is not None and 0.0 <= value <= 1.0 else None


def lees_keuze(answer: Any, opties: dict[str, str]) -> dict[str, Any]:
    """Eén Choice-antwoord als `Keuze`: het gekozen label en de kans per optie. Een onbekend label of een onbekende optie telt niet."""
    if not isinstance(answer, dict):
        return {"label": None, "kansen": {}}
    kansen = {key: float(value) for key, value in (answer.get("probabilities") or {}).items()
              if key in opties and isinstance(value, (int, float)) and not isinstance(value, bool)}
    label = answer.get("choice", answer.get("answer"))
    return {"label": label if label in opties else None, "kansen": kansen}


def lees_antwoorden(response: Any, questions: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """De antwoorden op een vragenset als `Antwoorden`: per Noul de ja-kans (None als die ontbreekt), per Choice een `Keuze`."""
    if not isinstance(response, dict) or not isinstance(response.get("answers"), dict):
        raise SignalTriageValidationError("Jev gaf geen herkenbaar Decisions-antwoord terug.")
    answers = response["answers"]
    return {"kansen": {qid: _probability(answers.get(qid)) for qid, q in questions.items() if q["type"] == "noul"},
            "keuzes": {qid: lees_keuze(answers.get(qid), q["criteria"]) for qid, q in questions.items() if q["type"] == "choice"}}


# --- Hergebruik van een run, en de proef met menselijke labels.


def fingerprint(card_version_id: str, state: dict[str, Any], thresholds: dict[str, Any]) -> str:
    material = json.dumps({
        "card_version_id": card_version_id, "state": state, "catalog": TRIAGE_CATALOG_VERSION,
        "procedure": TRIAGE_PROCEDURE_VERSION, "model": JEV_MODEL_ID, "thresholds": thresholds, "rule": TRIAGE_RULE_VERSION,
    }, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def stratification_terms(card: dict[str, Any]) -> list[str]:
    blob = json.dumps(card, ensure_ascii=False).lower()
    return [term for term in STRATIFICATION_TERMS if term in blob]


def propose_trial_cards(cards: list[dict[str, Any]], size: int = 20) -> dict[str, Any]:
    """Stel een gevarieerde proefset voor.

    Spreid over bron, eventtype, uitspraakstatus en trefwoordtreffers. Neem ook
    kaarten zonder treffers op, zodat de proef vals-negatieven kan vinden.
    """
    def key(item: dict[str, Any]) -> tuple:
        card = item.get("current_input") or item.get("card") or {}
        source = card.get("source") if isinstance(card.get("source"), dict) else {}
        url = source.get("url") if isinstance(source.get("url"), str) else ""
        host = re.sub(r"^www\.", "", url.split("/")[2]) if url.count("/") >= 2 else "onbekend"
        events = card.get("event_mentions") or []
        first = events[0] if events and isinstance(events[0], dict) else {}
        published = _text(source.get("published_at"), 10)
        quarter = f"{published[:4]}-K{(int(published[5:7]) - 1) // 3 + 1}" if re.fullmatch(r"\d{4}-\d{2}.*", published) else "onbekend"
        return (host, _text(first.get("event_type"), 40) or "geen_event", _text(first.get("statement_status"), 40) or "onbekend",
                bool(stratification_terms(card)), quarter)

    buckets: dict[tuple, list[dict[str, Any]]] = {}
    for item in cards:
        buckets.setdefault(key(item), []).append(item)
    chosen: list[dict[str, Any]] = []
    # Ronde-robin over de strata, eerst kaarten zonder trefwoord zodat beide soorten erin zitten.
    ordered = sorted(buckets.items(), key=lambda pair: (pair[0][3], pair[0][4], pair[0][0], pair[0][1]))
    while len(chosen) < size and any(items for _, items in ordered):
        for _, items in ordered:
            if items and len(chosen) < size:
                chosen.append(items.pop(0))
    selection = []
    for item in chosen:
        card = item.get("current_input") or item.get("card") or {}
        stratum = key(item)
        selection.append({
            "signal_card_id": card.get("signal_card_id"),
            "title": _text(card.get("title"), 200),
            "source_host": stratum[0], "event_type": stratum[1], "statement_status": stratum[2], "quarter": stratum[4],
            "keyword_hits": stratification_terms(card),
        })
    return {
        "size": len(selection),
        "cards": selection,
        "basis": {
            "method": "gespreid over bron, eventtype, uitspraakstatus, kwartaal van publicatie en trefwoordtreffer",
            "keyword_role": "Trefwoorden dienen alleen voor spreiding in de proefset, niet als relevantieoordeel.",
            "protocol": [
                "Label iedere kaart blind: bekijk de Jev-uitkomst pas na het eigen label.",
                "Kies een uitkomst: haakt_aan, geen_aansluiting_aangetoond of onvoldoende_informatie.",
                "Noteer bij haakt_aan de geraakte opgaven of deelopgaven.",
                "Noteer kort waarom, met de passage die het oordeel draagt.",
                "Laat bij twijfel een tweede persoon meekijken; forceer geen label.",
            ],
        },
    }


def evaluate_trial(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Vergelijk Jev met blinde referentielabels en toets drempels.

    Iedere entry heeft `reference` (label) en `probabilities`, `soort` (het gekozen label) en `coverage` uit de laatste Jev-run.
    Alleen runs met een kans per opgave tellen mee. Stel drempels af op een ontwikkelset en meet daarna één keer op een aparte testset.
    """
    complete = [e for e in entries if e.get("reference") and isinstance(e.get("probabilities"), dict)
                and any(e["probabilities"].get(i) is not None for i in OPGAVE_IDS)]
    label_ids = set(OPGAVE_IDS) | set(TRIAGE_CATALOG_IDS)

    def score(thresholds: dict[str, Any]) -> dict[str, Any]:
        agree = 0
        confusion: dict[str, dict[str, int]] = {a: {b: 0 for b in TRIAGE_OUTCOMES} for a in TRIAGE_OUTCOMES}
        tp = fp = fn = 0
        missed_relevant = filtered = 0
        for entry in complete:
            coverage = entry.get("coverage") or {"complete": True}
            decided = decide(entry["probabilities"], entry.get("soort"), coverage, thresholds)
            outcome, model_ids = decided["outcome"], set(decided["opgaven"]) | set(decided["matched_ids"])
            ref = entry["reference"]
            confusion[ref["outcome"]][outcome] += 1
            agree += ref["outcome"] == outcome
            filtered += outcome == "geen_aansluiting_aangetoond"
            if ref["outcome"] == "haakt_aan" and outcome == "geen_aansluiting_aangetoond":
                missed_relevant += 1
            ref_ids = {i for i in ref.get("context_ids") or [] if i in label_ids}
            tp += len(ref_ids & model_ids)
            fp += len(model_ids - ref_ids)
            fn += len(ref_ids - model_ids)
        n = len(complete)
        return {
            "thresholds": thresholds,
            "cards": n,
            "outcome_agreement": round(agree / n, 3) if n else None,
            "missed_relevant": missed_relevant,
            "filtered_share": round(filtered / n, 3) if n else None,
            "id_precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "id_recall": round(tp / (tp + fn), 3) if tp + fn else None,
            "confusion": confusion,
        }

    current = score(DEFAULT_THRESHOLDS)
    disagreements = []
    for entry in complete:
        decided = decide(entry["probabilities"], entry.get("soort"), entry.get("coverage") or {"complete": True})
        ref = entry["reference"]["outcome"]
        if ref == decided["outcome"]:
            continue
        disagreements.append({"signal_card_id": entry.get("signal_card_id"), "title": entry.get("title"), "reference": ref,
                              "model": decided["outcome"], "reason": decided["reason"], "soort": SOORTEN.get(entry.get("soort")),
                              "opgaven": decided["opgaven"], "uncertain_ids": decided["uncertain_ids"]})
    sweep = []
    for match in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        for no_match in (0.05, 0.1, 0.15, 0.2, 0.25, 0.3):
            if no_match < match:
                sweep.append(score({"version": "sweep", "match": match, "no_match": no_match}))
    # Voorkeur: zo min mogelijk gemiste relevante signalen, dan zoveel mogelijk
    # terecht gefilterd, dan hoogste overeenstemming.
    best = min(sweep, key=lambda item: (item["missed_relevant"], -(item["filtered_share"] or 0),
                                        -(item["outcome_agreement"] or 0))) if complete else None
    return {
        "labelled_cards": len([e for e in entries if e.get("reference")]),
        "cards_with_both": len(complete),
        "current": current,
        "disagreements": disagreements,
        "suggested": best,
        "note": "Een drempelvoorstel geldt alleen voor deze proefset. Meet de gekozen drempel op een aparte testset en leg hem vast als nieuwe versie.",
    }


class SignalTriage:
    """Voer triage uit per kaart, met hergebruik van exact gelijke runs."""

    procedure_version = TRIAGE_PROCEDURE_VERSION

    def __init__(self, store: Any, transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None):
        self.store = store
        self.transport = transport

    def run(self, signal_card_id: str, *, trial_id: str | None = None, force: bool = False, allow_model: bool = True) -> dict[str, Any]:
        """Triage één kaart.

        Volgorde: exact gelijke run hergebruiken; anders de uitkomst herberekenen uit
        de opgeslagen Jev-kansen van dezelfde kaartversie en dezelfde vragen; pas
        daarna Jev aanroepen. `force` vraagt altijd Jev. Met `allow_model=False`
        gebeurt geen modelaanroep; de kaart krijgt dan status `needs_model`.

        Een relevant signaal krijgt een tweede aanroep over de deelopgaven. De bevroren invoer
        bewaart beide aanvragen (`request`, `request_deelopgaven`); het ruwe antwoord beide antwoorden.
        """
        record = self.store.get_signal_card_for_triage(signal_card_id)
        if record is None:
            raise SignalTriageValidationError("Signaalkaart niet gevonden.")
        state, coverage = card_state(record["card"], record["card_version_id"])
        thresholds = dict(DEFAULT_THRESHOLDS)
        reuse = fingerprint(record["card_version_id"], state, thresholds)
        if not force:
            existing = self.store.find_signal_triage_run(reuse)
            if existing:
                return {**existing, "reused": True, "model_calls": 0}
            earlier = self.store.latest_triage_run_for_version(signal_card_id, record["card_version_id"], TRIAGE_CATALOG_VERSION, TRIAGE_PROCEDURE_VERSION)
            if earlier and recomputable(earlier.get("result")):
                return self._recompute(earlier, signal_card_id, record["card_version_id"], reuse, coverage, thresholds, trial_id)
        if not allow_model:
            return {"signal_card_id": signal_card_id, "status": "needs_model", "reused": False, "model_calls": 0,
                    "reason": "Geen opgeslagen Jev-antwoord voor deze kaartversie en deze vragen. Herberekenen kan niet; een nieuwe Jev-aanroep is nodig."}
        if self.transport is None:
            raise SignalTriageError("Jev is niet geconfigureerd: OPENROUTER_API_KEY ontbreekt op de server.")
        frozen = {
            "model": {"model_id": JEV_MODEL_ID, "provider_route": "alpha_decisions"},
            "request": jev_request(state, POORT_VRAGEN),
            "catalog_version": TRIAGE_CATALOG_VERSION,
            "procedure_version": TRIAGE_PROCEDURE_VERSION,
            "thresholds": thresholds,
            "coverage": coverage,
        }
        run_id = str(uuid4())
        self.store.start_signal_triage_run(run_id, signal_card_id, record["card_version_id"], reuse, frozen, trial_id)
        aanroep = _Aanroepen(self, run_id)
        antwoorden = aanroep.doe("poort", frozen, POORT_VRAGEN)
        result = uitkomst(antwoorden, coverage, thresholds)
        if result["outcome"] == "haakt_aan":
            vragen = deelopgave_vragen(kandidaat_deelopgaven(result["opgaven"]))
            frozen["request_deelopgaven"] = jev_request(state, vragen)
            antwoorden["kansen"].update(aanroep.doe("deelopgaven", {**frozen, "request": frozen["request_deelopgaven"]}, vragen)["kansen"])
            result = uitkomst(antwoorden, coverage, thresholds)
        saved = self.store.finish_signal_triage_run(run_id, "succeeded", result=result, raw_response=aanroep.raw, usage=aanroep.usage(),
                                                    cost_usd=aanroep.kosten(), frozen=frozen)
        return {**saved, "reused": False, "model_calls": len(aanroep.usages)}

    def _recompute(self, earlier: dict[str, Any], signal_card_id: str, card_version_id: str, reuse: str,
                   coverage: dict[str, Any], thresholds: dict[str, Any], trial_id: str | None) -> dict[str, Any]:
        """Nieuwe run met de huidige regel en drempels op de opgeslagen Jev-antwoorden. Geen modelaanroep."""
        frozen = {
            "model": {"model_id": JEV_MODEL_ID, "provider_route": "herberekend_zonder_aanroep"},
            "recomputed_from_run_id": earlier["run_id"],
            "catalog_version": TRIAGE_CATALOG_VERSION,
            "procedure_version": TRIAGE_PROCEDURE_VERSION,
            "rule_version": TRIAGE_RULE_VERSION,
            "thresholds": thresholds,
            "coverage": coverage,
        }
        run_id = str(uuid4())
        self.store.start_signal_triage_run(run_id, signal_card_id, card_version_id, reuse, frozen, trial_id)
        eerder = earlier["result"]
        result = {**decide(eerder["probabilities"], eerder["soort"].get("label"), coverage, thresholds),
                  **{key: eerder.get(key) for key in ("soort", "innovatie", "fase")},
                  "recomputed_from_run_id": earlier["run_id"]}
        saved = self.store.finish_signal_triage_run(run_id, "succeeded", result=result, usage={}, cost_usd=Decimal("0"))
        return {**saved, "reused": False, "recomputed": True, "model_calls": 0}


class _Aanroepen:
    """De Jev-aanroepen van één run: de ruwe antwoorden per aanroep, de tokens en de kosten bij elkaar."""

    def __init__(self, triage: SignalTriage, run_id: str):
        self.triage, self.run_id = triage, run_id
        self.raw: dict[str, Any] = {"poort": None, "deelopgaven": None}
        self.usages: list[dict[str, Any]] = []
        self._kosten: list[Decimal | None] = []

    def doe(self, slot: str, frozen: dict[str, Any], questions: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """Eén aanroep binnen het gezamenlijke budget, gelezen tegen de vragen. Een fout sluit de run af en stopt de triage."""
        store = self.triage.store
        try:
            response, cost = budgeted_call(store, JEV_RESERVATION_EUR, lambda: self.triage.transport(frozen), jev_cost)
        except StorageBudgetError as error:
            store.finish_signal_triage_run(self.run_id, "blocked", raw_response=self.raw, error=str(error))
            raise
        except Exception as error:  # transport- en providerfouten: uitkomst onzeker
            store.finish_signal_triage_run(self.run_id, "uncertain", raw_response=self.raw, error=str(error)[:500])
            raise SignalTriageError(f"Jev gaf geen bruikbaar antwoord: {error}") from error
        self.raw[slot] = response
        self.usages.append(_usage(response))
        self._kosten.append(cost)
        try:
            return lees_antwoorden(response, questions)
        except SignalTriageValidationError as error:
            store.finish_signal_triage_run(self.run_id, "invalid", raw_response=self.raw, usage=self.usage(), cost_usd=self.kosten(), error=str(error))
            raise

    def usage(self) -> dict[str, Any]:
        return _usage_totaal(self.usages)

    def kosten(self) -> Decimal | None:
        return _kosten_totaal(self._kosten)
