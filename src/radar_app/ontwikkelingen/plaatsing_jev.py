"""Plaatsing met Jev (backbone-stap B4).

De soort uit de poort (triage_regel.Poort) kiest de route (plaatsing.py; kaart: toets.plaatsing.route_per_soort):
- **Toestand.** Het signaal blijft in de bak. Jev doet één aanroep: een Choice voor de soort knelpunt uit de kaart, of `geen`.
- **Kiezen.** Het signaal ziet de ontwikkelingen met dezelfde innovatie, en die zonder innovatie (innovatie.py): wat een
  ontwikkeling is, volgt uit de inhoud van de signalen. Jev doet hoogstens twee aanroepen per signaal:
  - Kiezen: één Choice welke ontwikkeling, of `past_nergens` of `onvoldoende_info`. Jev ziet per ontwikkeling ook de
    innovatie en de grenzen.
  - Toetsen: alleen voor de gekozen ontwikkeling: een Noul per anker, een Choice voor de bronpassage die het anker draagt,
    een Choice voor de rol. Met grenzen een Noul: valt het signaal onder een grens? Heeft de ontwikkeling een knelpunt (van de
    specialist), dan een Choice: vergroot, verkleint, omzeilt of zegt niets.

De code beslist met vaste drempels. Een plaatsing telt alleen met een anker boven de drempel, geen grens boven de
drempel en een letterlijke bronpassage die Jev koos. Een toestand- of knelpuntsignaal blijft in de bak (status bak), niet in
`geen_ontwikkeling`. Noemt het een soort knelpunt boven de drempel, dan krijgt de plaatsing die soort mee: zo vormt
dezelfde soort bij meer organisaties een terugkerend knelpunt (groepen.py). De ruwe kansen blijven in de run bewaard. Iedere uitkomst is een AI-hypothese.
"""

from __future__ import annotations

from typing import Any, Callable
from uuid import uuid4

from .kern import clip, kaart, knelpunt_of, signal_deelopgaven
from ..jev_client import JEV_MODEL_ID
from ..kaart_context import huidige_kaartenset, toetsvragen, woordenlijst
from .jev import read_choice
from ..taalmodel import budgeted_call
from ..signal_triage import JEV_RESERVATION_EUR, _probability, jev_cost
from ..triage_regel import Poort

PLACEMENT_JEV_PROCEDURE = "signal-placement-jev-v3"
THRESHOLDS = {"version": "plaatsing-jev-drempels-v2-voorlopig", "anker": 0.6, "grens": 0.6, "knelpunt": 0.5, "knelpuntsoort": 0.5}
# Vragen, opties en criteria voor Jev komen uit `toets.plaatsing` van de transitiekaart; de code houdt drempels en regels.
VRAGEN = toetsvragen(huidige_kaartenset(), "plaatsing")
KNELPUNT_EFFECTEN = woordenlijst(huidige_kaartenset(), "knelpunt_effect")


def _opties(woorden: list[dict[str, str]]) -> dict[str, str]:
    return {woord["id"]: woord["tekst"] for woord in woorden}


ROLLEN = _opties(VRAGEN["rol"]["opties"])
KNELPUNTSOORT = _opties(VRAGEN["knelpuntsoort"]["opties"])
KNELPUNT_TOETS = _opties(KNELPUNT_EFFECTEN)
NO_MATCH = _opties(VRAGEN["ontwikkeling"]["geen_keuze"])
MAX_PASSAGES = 3


class JevPlacementError(RuntimeError):
    """Jev gaf geen bruikbaar antwoord; het signaal blijft ongetoetst."""


# ---------------------------------------------------------------------- aanvragen
def _vraag(vragen: dict[str, Any], stap: str, **waarden: Any) -> str:
    return f"{vragen[stap]['vraag'].format(**waarden)} {vragen['data_noot']}"


def choice_questions(targets: list[dict[str, Any]], vragen: dict[str, Any] = VRAGEN) -> dict[str, Any]:
    """Aanroep 1 van de route kiezen: welke ontwikkeling, of geen."""
    options = {t["id"]: clip(f"{t['titel']}: {t.get('verandering') or ''}" + (f" (object: {t['object']})" if t.get("object") else ""), 260) for t in targets}
    return {"ontwikkeling": {"type": "choice", "instructions": _vraag(vragen, "ontwikkeling"),
                             "criteria": {**options, **_opties(vragen["ontwikkeling"]["geen_keuze"])}}}


def toestand_questions(vragen: dict[str, Any] = VRAGEN) -> dict[str, Any]:
    """De ene aanroep van de route toestand: de soort knelpunt uit de kaart, of geen."""
    return {"knelpuntsoort": {"type": "choice", "instructions": _vraag(vragen, "knelpuntsoort"), "criteria": _opties(vragen["knelpuntsoort"]["opties"])}}


def toets_questions(target: dict[str, Any], passages: list[dict[str, str]], knelpunt: dict[str, Any] | None,
                    vragen: dict[str, Any] = VRAGEN, effecten: list[dict[str, Any]] = KNELPUNT_EFFECTEN) -> dict[str, Any]:
    """Aanroep 2: per anker een Noul, de dragende passage, de rol en (met knelpunt) de knelpunttoets."""
    questions: dict[str, Any] = {}
    anchors = target.get("ankers") or []
    for anchor in anchors:
        questions[f"anker_{anchor['id']}"] = {
            "type": "noul",
            "instructions": _vraag(vragen, "anker", anker=anchor["tekst"]),
            "criteria": {"true": vragen["anker"]["ja_als"].format(anker=anchor["tekst"]), "false": vragen["anker"]["nee_als"]},
        }
    if not anchors:
        questions["verandering"] = {
            "type": "noul",
            "instructions": _vraag(vragen, "verandering", verandering=target.get("verandering") or target.get("titel")),
            "criteria": {"true": vragen["verandering"]["ja_als"], "false": vragen["verandering"]["nee_als"]},
        }
    if target.get("grenzen"):
        questions["grens"] = {
            "type": "noul",
            "instructions": _vraag(vragen, "grens"),
            "criteria": {"true": vragen["grens"]["ja_als"], "false": vragen["grens"]["nee_als"]},
        }
    if passages:
        questions["passage"] = {
            "type": "choice",
            "instructions": _vraag(vragen, "passage"),
            "criteria": {**{p["id"]: clip(p["tekst"], 300) for p in passages[:MAX_PASSAGES]}, "geen": vragen["passage"]["geen"]},
        }
    questions["rol"] = {"type": "choice", "instructions": _vraag(vragen, "rol"), "criteria": _opties(vragen["rol"]["opties"])}
    if knelpunt:
        questions["knelpunt"] = {
            "type": "choice",
            "instructions": _vraag(vragen, "knelpunt", knelpunt=knelpunt["naam"]),
            "criteria": _opties(effecten),
        }
    return questions


def _state(signal: dict[str, Any], targets: list[dict[str, Any]] | None = None, target: dict[str, Any] | None = None,
           knelpunt: dict[str, Any] | None = None) -> dict[str, Any]:
    state: dict[str, Any] = {"signaal": {k: signal.get(k) for k in ("titel", "samenvatting", "gebeurtenissen", "onderwerpen", "innovatie", "passages")
                                         if signal.get(k)}}
    if targets is not None:
        state["ontwikkelingen"] = {t["id"]: {k: t[k] for k in ("titel", "verandering", "object", "innovatie", "ankers", "grenzen") if t.get(k)}
                                   for t in targets}
    if target is not None:
        state["ontwikkeling"] = {k: target[k] for k in ("titel", "verandering", "object", "innovatie", "ankers", "grenzen") if target.get(k)}
    if knelpunt:
        state["knelpunt"] = {"naam": knelpunt["naam"], "toelichting": knelpunt.get("toelichting")}
    return state


# ---------------------------------------------------------------------- beslissen (code)
def _leeg(signal_id: str, outcome: str) -> dict[str, Any]:
    return {"signal_card_id": signal_id, "outcome": outcome, "baseline_id": None, "anchor_id": None, "anchor": None, "kind": None,
            "role": None, "rationale": None, "passage": None, "confidence": None, "notes": []}


def toestand_uitkomst(signal_id: str, poort: Poort, deelopgaven: set[str], knelpuntsoort: dict[str, Any] | None = None) -> dict[str, Any]:
    """De uitkomst van de route toestand, in de vorm van `decide`. De zekerheid is de kans op de soort uit de poort.

    `knelpuntsoort` is het antwoord van Jev; zonder Jev (taalmodelroute) blijft het weg. Boven de drempel gaat de soort knelpunt mee.
    `placement_item` zet de vaste reden TOESTAND_REASON.
    """
    kern = f" bij deelopgave {', '.join(sorted(deelopgaven))}" if deelopgaven else ""
    result = {**_leeg(signal_id, "toestand"), "rationale": f"Toestand of knelpunt volgens de poort{kern}.", "confidence": poort["soort_kans"]}
    if knelpuntsoort is None:
        return result
    knel = read_choice(knelpuntsoort, set(KNELPUNTSOORT))
    result["jev"] = {"knelpuntsoort": knel}
    kans = knel["kansen"].get(knel["label"] or "")
    soorten = kaart()["knelpuntsoorten"]
    if knel["label"] in soorten and kans is not None and kans >= THRESHOLDS["knelpuntsoort"]:
        result["knelpuntsoort"] = {"id": knel["label"], "kans": kans}
        result["rationale"] += f" Soort knelpunt: {soorten[knel['label']]['naam']} ({kans:.2f})."
    return result


def decide(signal_id: str, choice: dict[str, Any], toets: dict[str, Any] | None, target: dict[str, Any] | None,
           passages: list[dict[str, str]], excluded: list[str], knelpunt: dict[str, Any] | None,
           deelopgaven: set[str] | None = None) -> dict[str, Any]:
    """Zet de antwoorden van de route kiezen om in één uitkomst, in dezelfde vorm als `normalise_placements`."""
    keuze = read_choice(choice.get("ontwikkeling"), set(choice.get("_opties") or []) | set(NO_MATCH))
    result = {**_leeg(signal_id, "onvoldoende_info"), "jev": {"ontwikkeling": keuze}}
    notes = result["notes"]
    label = keuze["label"]
    if label in NO_MATCH or label is None:
        outcome = label or "onvoldoende_info"
        result.update(outcome=outcome, rationale=f"{'Past onder geen ontwikkeling' if outcome == 'past_nergens' else 'Te weinig informatie'}. "
                                                 f"Jev: {keuze['kansen'].get(outcome, 0):.2f}.", confidence=keuze["kansen"].get(outcome))
        return result
    if target is None or label != target["id"]:
        result.update(outcome="onvoldoende_info")
        notes.append("Jev koos een ontwikkeling die niet in de invoer stond.")
        return result
    if target["id"] in excluded:
        result.update(outcome="past_nergens")
        notes.append("Een mens haalde dit signaal eerder onder deze ontwikkeling weg.")
        return result
    if toets is None:
        notes.append("De toets per anker ontbreekt. Niet geplaatst.")
        return result
    anchors = {a["id"]: a["tekst"] for a in target.get("ankers") or []}
    scores = {a_id: _probability(toets.get(f"anker_{a_id}")) for a_id in anchors} if anchors else {"": _probability(toets.get("verandering"))}
    best_id, best = max(scores.items(), key=lambda kv: (kv[1] if kv[1] is not None else -1))
    result["jev"]["ankers"] = scores
    if best is None or best < THRESHOLDS["anker"]:
        notes.append(f"Geen anker boven {round(THRESHOLDS['anker'] * 100)}% volgens Jev. Niet geplaatst.")
        return result
    grens = _probability(toets.get("grens")) if target.get("grenzen") else None
    result["jev"]["grens"] = grens
    if grens is not None and grens >= THRESHOLDS["grens"]:
        result.update(outcome="past_nergens")
        notes.append(f"Valt onder een grens van deze ontwikkeling volgens Jev ({grens:.2f}). Niet geplaatst.")
        return result
    passage_choice = read_choice(toets.get("passage"), {p["id"] for p in passages[:MAX_PASSAGES]} | {"geen"}) if passages else {"label": None, "kansen": {}}
    passage = next((p["tekst"] for p in passages if p["id"] == passage_choice["label"]), None)
    result["jev"]["passage"] = passage_choice
    if not passage:
        notes.append("Jev wees geen bronpassage aan die de plaatsing draagt. Niet geplaatst.")
        return result
    role = read_choice(toets.get("rol"), set(ROLLEN))
    result["jev"]["rol"] = role
    anchor = anchors.get(best_id)
    parts = [f"Anker: {anchor}. " if anchor else f"Veranderingszin: {target.get('verandering')}. ", f"Jev: {best:.2f}."]
    if knelpunt:
        toets_knel = read_choice(toets.get("knelpunt"), set(KNELPUNT_TOETS))
        result["jev"]["knelpunt"] = toets_knel
        kans = toets_knel["kansen"].get(toets_knel["label"] or "", None)
        if toets_knel["label"] and toets_knel["label"] != "zegt_niets" and (kans is None or kans >= THRESHOLDS["knelpunt"]):
            parts.append(f" Knelpunt '{clip(knelpunt['naam'], 80)}': {toets_knel['label']}" + (f" ({kans:.2f})." if kans is not None else "."))
            result["knelpunt_toets"] = {"id": knelpunt.get("id"), "uitkomst": toets_knel["label"], "kans": kans}
        else:
            parts.append(f" Knelpunt '{clip(knelpunt['naam'], 80)}': de bron zegt er niets over.")
            result["knelpunt_toets"] = {"id": knelpunt.get("id"), "uitkomst": "zegt_niets", "kans": kans}
    result.update(outcome="past", baseline_id=target["id"], anchor_id=best_id or None, anchor=anchor, role=role["label"] or "supporting",
                  rationale="".join(parts), passage=passage, confidence=best)
    return result


# ---------------------------------------------------------------------- dienst
class JevPlacement:
    """Toets één signaal tegen de ontwikkelingen met Jev. Legt iedere aanroep vast in de run."""

    def __init__(self, transport: Callable[[dict[str, Any]], dict[str, Any]], budget: Any):
        self.transport = transport
        self.budget = budget

    def _ask(self, state: dict[str, Any], questions: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        request = {"model": JEV_MODEL_ID, "state": state, "questions": questions}
        frozen = {"model": {"model_id": JEV_MODEL_ID, "provider_route": "alpha_decisions"}, "request": request}
        response, cost = budgeted_call(self.budget, JEV_RESERVATION_EUR, lambda: self.transport(frozen), jev_cost)
        answers = response.get("answers") if isinstance(response, dict) else None
        if not isinstance(answers, dict):
            raise JevPlacementError("Jev gaf geen herkenbaar antwoord.")
        record = {"vragen": sorted(questions), "antwoorden": answers, "gebruik": response.get("usage") if isinstance(response.get("usage"), dict) else {},
                  "kosten_usd": str(cost) if cost is not None else None, "model": response.get("model")}
        return answers, record

    def toets(self, signal: dict[str, Any], targets: list[dict[str, Any]], baselines: dict[str, dict[str, Any]],
              excluded: list[str], matched_ids: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        """Route kiezen: geeft de uitkomst en het runverslag (beide aanroepen, kansen, kosten).

        `targets` zijn de `target_brief`s van de ontwikkelingen die het signaal ziet; `baselines` de bijbehorende ontwikkelingen (voor het knelpunt).
        """
        if not targets:
            raise ValueError("Geen ontwikkelingen om tegen te toetsen.")
        answers, record = self._ask(_state(signal, targets=targets), choice_questions(targets))
        calls = [{"stap": "kiezen", **record}]
        choice = {"ontwikkeling": answers.get("ontwikkeling"), "_opties": [t["id"] for t in targets]}
        label = read_choice(answers.get("ontwikkeling"), {t["id"] for t in targets} | set(NO_MATCH))["label"]
        target = next((t for t in targets if t["id"] == label), None)
        knelpunt = knelpunt_of(baselines.get(label) or {}) if target else None
        toets_answers = None
        passages = signal.get("passages") or []
        if target is not None and target["id"] not in excluded:
            toets_answers, record = self._ask(_state(signal, target=target, knelpunt=knelpunt), toets_questions(target, passages, knelpunt))
            calls.append({"stap": "toetsen", "ontwikkeling": target["id"], **record})
        result = decide(signal["id"], choice, toets_answers, target, passages, excluded, knelpunt, signal_deelopgaven(matched_ids))
        return result, _verslag(signal["id"], [t["id"] for t in targets], calls)

    def toestand(self, signal: dict[str, Any], poort: Poort, matched_ids: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        """Route toestand: één aanroep voor de soort knelpunt. Het signaal blijft in de bak."""
        answers, record = self._ask(_state(signal), toestand_questions())
        result = toestand_uitkomst(signal["id"], poort, signal_deelopgaven(matched_ids), answers.get("knelpuntsoort"))
        return result, _verslag(signal["id"], [], [{"stap": "toestand", **record}])


def _verslag(signal_id: str, kandidaten: list[str], calls: list[dict[str, Any]]) -> dict[str, Any]:
    return {"procedure": PLACEMENT_JEV_PROCEDURE, "drempels": THRESHOLDS, "signaal": signal_id, "kandidaten": kandidaten,
            "aanroepen": calls, "model_calls": len(calls),
            "kosten": sum(float(c["kosten_usd"]) for c in calls if c.get("kosten_usd")) if any(c.get("kosten_usd") for c in calls) else None}


def frozen_for_run(signal_id: str, targets: list[dict[str, Any]], matched_ids: Any, poort: Poort) -> dict[str, Any]:
    """De bevroren invoer van één Jev-run, in de vorm van de andere plaatsingsruns. Zonder ontwikkelingen is het de route toestand."""
    return {"schema_version": PLACEMENT_JEV_PROCEDURE, "model": {"model_id": JEV_MODEL_ID, "provider_route": "alpha_decisions"},
            "procedure": {"procedure_key": PLACEMENT_JEV_PROCEDURE,
                          "fixed_instructions": "Route uit de poort. Toestand: soort knelpunt (Choice). Kiezen: ontwikkeling (Choice) en toets per anker (Noul), "
                                                "zie ontwikkelingen/plaatsing_jev.py.",
                          "editable_text": ""},
            "model_input": {"signaal": signal_id, "route": "toestand" if not targets else "kiezen", "poort": dict(poort),
                            "ontwikkelingen": [t["id"] for t in targets], "triage": list(matched_ids or []),
                            "deelopgaven": sorted(signal_deelopgaven(matched_ids)), "drempels": THRESHOLDS}}


def new_run_id() -> str:
    return str(uuid4())


__all__ = ["JevPlacement", "JevPlacementError", "PLACEMENT_JEV_PROCEDURE", "THRESHOLDS", "choice_questions", "toestand_questions", "toets_questions",
           "decide", "toestand_uitkomst", "frozen_for_run", "new_run_id"]
