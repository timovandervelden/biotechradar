"""Gedeelde nepmodellen voor de kern: één plek voor het nepcodeboek, de nep-Jev en het nepbudget.

Een modeltransport is een aanroepbaar object dat een bevroren invoer krijgt en het modelantwoord teruggeeft;
een Jev-transport krijgt {"model", "state", "questions"} en geeft antwoorden per vraag-id. De nepmodellen hier
antwoorden op trefwoord, zodat tests zonder netwerk en zonder kosten door de hele keten lopen.
"""

from __future__ import annotations

import json

from src.radar_app.ontwikkelingen import beschrijving, duiding_tekst
from src.radar_app.ontwikkelingen import definitie as codebook
from src.radar_app.triage_regel import POORT_LEEG


PROFILE = {"model_id": "deepseek/deepseek-v4-flash-0731", "max_output_tokens": 4000, "max_input_tokens": 16000, "max_reasoning_tokens": 0,
           "input_price_eur_per_million": "0.1", "output_price_eur_per_million": "0.2", "reasoning_price_eur_per_million": "0",
           "currency_rate_eur": "1", "surcharge_ratio": "0"}



def choice(label, labels):
    return {"type": "choice", "choice": label, "confidence": 0.9, "probabilities": {l: (0.9 if l == label else 0.1 / max(1, len(labels) - 1)) for l in labels}}


def noul(p):
    return {"type": "noul", "noul": p}


def fake_model(frozen):
    """Nepmodel voor het codeboek.

    - Ontdekken: één definitie voor insectenmeel, met als kernsignalen alleen de eerste twee insectensignalen.
    - Indelen: fermentatie en insecten op trefwoord in titel of object, met het eerste anker; een mening hoort niet onder een ontwikkeling.
    - Definitie maken: een vaste definitie voor iedere ontwikkeling in de invoer.
    """
    model_input = frozen["model_input"]
    key = frozen["procedure"]["procedure_key"]
    if key == beschrijving.BESCHRIJVING_PROCEDURE:
        ids = [s["id"] for s in model_input["signalen"]]
        content = {"wat": [{"zin": f"Signaal {s['id']} meldt: {s.get('titel') or 'een stap'}.", "signaal_ids": [s["id"]]} for s in model_input["signalen"][:2]]
                   + [{"zin": "Deze zin heeft geen bekende bron en valt weg.", "signaal_ids": ["onbekend"]}],
                   "in_nederland": [{"zin": f"Partijen volgens de feiten: {', '.join(model_input.get('feiten', {}).get('partijen') or ['onbekend'])}.", "signaal_ids": [ids[0]]}] if ids else [],
                   "hoe_ver": [], "cijfers": [],
                   "tegenbewijs": [{"zin": "Eén signaal noemt alleen een plan.", "signaal_ids": ids[:1]}],
                   "onbekend": ["Volumes en tijdpad zijn onbekend."]}
    elif key == duiding_tekst.DUIDING_PROCEDURE:
        verwijzingen = model_input["verwijzingen"]
        kaart_ref = next(iter(verwijzingen["kaart"]), None)
        nummer = next(iter(verwijzingen["signalen"]), None)
        content = {"doelen": [{"zin": "Brengt volgens het voorstel het eiwitdoel dichterbij.", "refs": [r for r in (kaart_ref, nummer) if r is not None]},
                              {"zin": "Zonder bekende verwijzing, valt weg.", "refs": ["X-99"]}],
                   "rvo": [{"zin": "Mogelijk vraagt dit om ruimte voor experimenten.", "refs": [kaart_ref] if kaart_ref else [nummer]}]}
    elif key == codebook.DISCOVERY_PROCEDURE:
        insects = [s["id"] for s in model_input["signalen"] if "insect" in s["samenvatting"].lower()]
        content = {"ontwikkelingen": [{"titel": "Insectenmeel gaat naar veevoer", "veranderingszin": "Veevoerbedrijven kopen meer insectenmeel.",
                                       "soort": "ontwikkeling", "object": "insectenmeel als veevoer", "verandering": "meer verkoop aan veehouders",
                                       "ankers": ["verkoop of levering van insectenmeel aan veehouders"],
                                       "grenzen": ["insecten als voedsel voor mensen"], "kern_signaal_ids": insects[:2],
                                       "reden": "Beide signalen melden verkoop van insectenmeel.", "onbekenden": ["Volumes onbekend."]}] if len(insects) >= 2 else []}
    elif key == codebook.MERGE_PROCEDURE:
        content = {"groepen": []}
    elif key == codebook.DEFINE_PROCEDURE:
        content = {"definities": [{"id": d["id"], "object": "fermentatiecapaciteit voor eiwit", "verandering": "meer fabrieken",
                                   "ankers": ["nieuwe of grotere fermentatiefabriek"],
                                   "grenzen": ["fermentatie voor medicijnen"]} for d in model_input["ontwikkelingen"]]}
    else:
        items = []
        for signal in model_input["signalen"]:
            text = signal["samenvatting"].lower()
            word = "fermentatie" if "fermentatie" in text else "insect" if "insect" in text else None
            target = next((t for t in model_input["ontwikkelingen"] if word and word in f"{t['titel']} {t.get('object') or ''}".lower()), None)
            if target:
                items.append({"signaal_id": signal["id"], "uitkomst": "past", "ontwikkeling_id": target["id"],
                              "anker_id": target["ankers"][0]["id"] if target["ankers"] else "", "rol": "supporting",
                              "reden": "Het signaal meldt deze verandering.", "overeenkomst": "dezelfde verandering",
                              "bronpassage": signal["passages"][0]["tekst"][:40], "zekerheid": 0.9})
            elif "mening" in text:
                items.append({"signaal_id": signal["id"], "uitkomst": "geen_ontwikkeling", "soort": "geen_verandering", "reden": "Alleen een mening."})
            else:
                items.append({"signaal_id": signal["id"], "uitkomst": "past_nergens", "reden": "Ander onderwerp."})
        content = {"plaatsingen": items}
    return {"content": json.dumps(content), "usage": {"prompt_tokens": 900, "completion_tokens": 200}}


class FakeJev:
    """Nep-Jev: kiest de ontwikkeling op trefwoord in de titel; 'zorg' is een toestand; 'financiering' is die soort knelpunt; ankers 0.8;
    passage p1; knelpunt vergroot. Triage: 'mening' is ruis, anders een stap; eiwit, fermentatie en insecten raken LV-01 en VT-EIWIT;
    de innovatie met dat trefwoord in haar optie; fase versnellen."""

    def __init__(self):
        self.requests = []

    def __call__(self, frozen):
        request = frozen["request"]
        self.requests.append(request)
        state, answers = request["state"], {}
        signaal = state.get("signaal") or state.get("signaalkaart") or {}
        text = f"{signaal.get('titel', '')} {signaal.get('samenvatting', '')}".lower()
        eiwit = any(w in text for w in ("fermentatie", "insect", "eiwit"))
        for question_id, question in request["questions"].items():
            labels = list(question.get("criteria") or {})
            if question_id.startswith(("LV-", "VT-")):
                answers[question_id] = noul(0.8 if eiwit and question_id in ("LV-01", "VT-EIWIT") else 0.1)
            elif question_id == "soort":
                answers[question_id] = choice("knelpunt_of_toestand" if "zorg" in text else "geen" if "mening" in text else "stap", labels)
            elif question_id == "innovatie_type":
                answers[question_id] = choice("technologisch" if "technologisch" in labels else labels[0], labels)
            elif question_id == "innovatie":
                word = "fermentatie" if "fermentatie" in text else "insect" if "insect" in text else None
                target = next((label for label in labels if word and word in question["criteria"][label].lower()), None)
                answers[question_id] = choice(target or "geen", labels)
            elif question_id == "fase":
                answers[question_id] = choice("versnellen", labels)
            elif question_id.startswith(("raakt_", "richting_")):
                # Opgaven: eiwit raakt de ontwikkeling bij fermentatie of insecten (versterkt); andere deelopgaven niet.
                tekst_o = json.dumps(state.get("ontwikkeling") or {}, ensure_ascii=False).lower()
                eiwit = question_id.endswith("VT-EIWIT") and any(w in tekst_o for w in ("fermentatie", "insect", "eiwit"))
                answers[question_id] = noul(0.8 if eiwit else 0.3) if question_id.startswith("raakt_") else choice("versterkt" if eiwit else "onbekend", labels)
            elif question_id == "bestaand":
                # Toets tegen bestaande ontwikkelingen: de optie met hetzelfde trefwoord als het voorstel, anders nieuw.
                voorstel = json.dumps(state.get("voorstel") or {}, ensure_ascii=False).lower()
                word = next((w for w in ("fermentatie", "insect") if w in voorstel), None)
                target = next((label for label in labels if label != "nieuw" and word and word in question["criteria"][label].lower()), None)
                answers[question_id] = choice(target or "nieuw", labels)
            elif question_id.startswith("bak_"):
                # Score per bak: ecologisch plus2, sociaal nul, economisch plus1.
                answers[question_id] = choice({"bak_ecologisch": "plus2", "bak_sociaal": "nul"}.get(question_id, "plus1"), labels)
            elif question_id.startswith("beleid_"):
                # Beleid: het eerste kernpunt van ieder anker is in lijn, de rest raakt niet.
                answers[question_id] = choice("in_lijn" if question_id.endswith("-1") else "raakt_niet", labels)
            elif question_id.startswith("bijdrage_"):
                # Briefing: het eerste bewijspunt van iedere deelopgave draagt bij, de rest niet.
                answers[question_id] = noul(0.8 if question_id.endswith("B1") else 0.2)
            elif question_id.startswith("nieuw_"):
                answers[question_id] = noul(0.7)
            elif question_id.startswith("nodig_"):
                answers[question_id] = choice("KS-FINANCIERING" if "financiering" in question["instructions"].lower() else "niets_genoemd", labels)
            elif question["type"] == "noul":
                answers[question_id] = noul(0.8 if question_id.startswith("anker") or question_id == "verandering" else 0.1)
            elif question_id == "ontwikkeling":
                word = "fermentatie" if "fermentatie" in text else "insect" if "insect" in text else None
                target = next((t for t, brief in state["ontwikkelingen"].items() if word and word in f"{brief['titel']} {brief.get('object', '')}".lower()), None)
                answers[question_id] = choice(target or "past_nergens", labels)
            elif question_id == "passage":
                answers[question_id] = choice(labels[0], labels)
            elif question_id == "knelpunt":
                answers[question_id] = choice("vergroot", labels)
            elif question_id == "knelpuntsoort":
                answers[question_id] = choice("KS-FINANCIERING" if "financiering" in text else "geen", labels)
            else:
                answers[question_id] = choice(labels[0], labels)
        return {"id": "gen", "model": "typesafe/jev-1.13", "usage": {"input_tokens": 1000, "output_tokens": 20}, "answers": answers}


class Budget:
    def __init__(self):
        self.events = []

    def reserve_model_budget(self, reservation):
        self.events.append(("reserve", reservation))

    def settle_model_budget(self, reservation, **values):
        self.events.append(("settle", values["status"]))


def poort(innovaties=("TF-07",), soort="stap", innovatietype="technologisch", **velden):
    """Een poort zoals Jev die vult: soort, innovatie en fase. `velden` overschrijft losse velden."""
    ids = list(innovaties)
    return {**POORT_LEEG, "soort": soort, "soort_kans": 0.9 if soort else None, "innovatietype": innovatietype,
            "innovatie_label": ids[0] if ids else None, "innovaties": ids, **velden}


def met_poort(store, per_kaart=None, standaard=None):
    """Geef de signalen in de triage de soort en de innovatie van een poort, zoals Jev die vult; de fase blijft die van de echte run.
    Bij volgen of valideren krijgen alleen signalen met de innovatie van de ontwikkeling akkoord. `per_kaart` geeft per kaart haar
    poort; andere kaarten krijgen `standaard` (soort stap, TF-07)."""
    standaard = standaard or poort()
    lees = store.triage_state_for_cards

    def samen(state, nieuw):
        fase = {k: (state.get("poort") or POORT_LEEG)[k] for k in ("fase", "fase_kans")}
        return {**state, "poort": {**nieuw, **fase}}
    store.triage_state_for_cards = lambda ids: {c: samen(t, (per_kaart or {}).get(c, standaard)) for c, t in lees(ids).items()}
