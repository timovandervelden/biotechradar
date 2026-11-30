"""Start de Radar lokaal met afgevangen modellen, voor browsercontrole.

Jev en DeepSeek worden vervangen door deterministische nepantwoorden. Er gaat
niets naar een provider. Alleen voor een lokale demodatabase.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.radar_app.configuration import RadarConfig  # noqa: E402
from src.radar_app.ontwikkelingen import beschrijving, duiding_tekst  # noqa: E402
from src.radar_app.server import RadarApplication  # noqa: E402
from src.radar_app.signal_extraction import ExtractionSettings  # noqa: E402
from src.radar_app.triage_regel import OPGAVE_IDS, RUIS, TRIAGE_CATALOG, TRIAGE_CATALOG_IDS  # noqa: E402


def fake_scope_jev(state: str):
    red = any(term in state for term in ("vaccin", "therap", "clinical", "insulin", "pharma", "patiënt", "patient"))
    green = any(term in state for term in ("ferment", "kweekvlees", "cultivated", "protein", "eiwit", "zuivel", "dairy", "biobased", "ngt", "schimmel", "microb"))
    label = "rood_medisch" if red else "groen_wit_voedsel_biobased" if green else "geen_biotech"
    digest = int(hashlib.sha256(state.encode()).hexdigest()[:4], 16) / 0xFFFF
    probability = round(0.55 + digest * 0.4, 3)
    rest = round((1 - probability) / 4, 3)
    probabilities = {key: (probability if key == label else rest) for key in ("groen_wit_voedsel_biobased", "rood_medisch", "biotech_overig", "geen_biotech", "onvoldoende_informatie")}
    nl = any(term in state for term in ("dutch", "nederland", "leiden", "amsterdam", "wageningen", "corbion"))
    return {"model": "typesafe/jev-1.13", "answers": {
        "domein": {"type": "choice", "choice": label, "probabilities": probabilities, "confidence": 0.6},
        "rood_aandeel": {"type": "noul", "noul": 0.8 if red else 0.05},
        "nl_relevantie": {"type": "noul", "noul": 0.9 if nl else 0.1},
    }, "usage": {"input_tokens": 700, "output_tokens": 0}}


# Nep-Jev voor de triage: trefwoorden per opgave. Alleen voor lokale controle.
FAKE_TRIAGE_TERMS = {
    "VT-GEZOND": ("gezond", "health", "nutrition", "vezel", "fiber", "voedselomgeving", "campus"),
    "VT-EIWIT": ("ferment", "protein", "eiwit", "dairy", "zuivel", "whey", "wei", "kweekvlees", "cultivated", "plantaardig", "plant-based"),
    "VT-TOEGANG": ("price", "prijs", "betaalbaar", "cost"),
    "VT-ZEKERHEID": ("zekerheid", "security", "supply", "aanbod", "resilience", "weerbaar"),
    "VT-VERSPILLING": ("waste", "verspilling", "reststro", "by-product", "upcycl", "houdbaar"),
    "PAD-04": ("afbouw", "minder vlees", "meer plantaardig", "plantaardig eten", "replace"),
    "BIO-M01": ("ferment", "kweekvlees", "cultivated", "whey", "zuiveleiwit", "dairy protein", "microbial protein"),
    "BIO-M02": ("gezond", "health", "nutrition", "vezel"),
    "BIO-M03": ("opschaling", "scale", "funding", "financiering", "bags"),
    "BIO-M04": ("reststro", "by-product", "upcycl", "houdbaar", "vezelingrediënten"),
    "BIO-M06": ("supply", "aanbod", "weerbaar", "resilience"),
    "BIO-M08": ("consument", "consumer", "acceptat", "campus"),
    "BIO-M09": ("coalitie", "incubator", "keten"),
}

FAKE_INNOVATIE_TERMS = ("ferment", "kweekvlees", "cultivated", "microb", "enzym", "cel")
FAKE_TOESTAND_TERMS = ("zorg", "onder druk")
FAKE_BELEID_TERMS = ("kabinet", "actieplan", "wet ", "regel", "verordening", "approv", "efsa", "health claim", "eu-eiwit")
FAKE_KNELPUNTSOORT_TERMS = {"KS-FINANCIERING": ("financ", "kapitaal"), "KS-REGELS": ("regel", "toelating", "vergunning"),
                            "KS-KETEN": ("aanbod", "vraag", "prijs", "afnemer")}


def _fake_choice(label: str, labels: list[str]) -> dict:
    return {"type": "choice", "choice": label, "confidence": 0.8,
            "probabilities": {k: (0.8 if k == label else round(0.2 / max(1, len(labels) - 1), 3)) for k in labels}}


def _fake_noul(item_id: str, state: str, hit: bool) -> dict:
    digest = int(hashlib.sha256((item_id + state).encode()).hexdigest()[:4], 16) / 0xFFFF
    return {"type": "noul", "noul": round(0.7 + digest * 0.25 if hit else digest * 0.3, 3)}


def _deelopgave_hit(item_id: str, state: str) -> bool:
    return any(term in state for term in FAKE_TRIAGE_TERMS.get(item_id, ()))


def fake_triage_jev(state: str, questions: dict) -> dict:
    """Nep-Jev voor de triage op trefwoorden. Alleen voor lokale controle, zegt niets over echte kwaliteit.

    - Poort: soort, een kans per opgave (geraakt als een deelopgave van die opgave een trefwoord heeft), innovatietype, innovatie en fase.
    - Tweede aanroep: een kans per deelopgave.
    """
    answers = {}
    for question_id, question in questions.items():
        if question["type"] == "noul":
            if question_id in OPGAVE_IDS:
                hit = any(_deelopgave_hit(item["id"], state) for item in TRIAGE_CATALOG if item["opgave"] == question_id)
            else:
                hit = _deelopgave_hit(question_id, state)
            answers[question_id] = _fake_noul(question_id, state, hit)
            continue
        labels = list(question["criteria"])
        if question_id == "soort":
            label = RUIS if "mening" in state else "knelpunt_of_toestand" if any(term in state for term in FAKE_TOESTAND_TERMS) \
                else "beleid_of_regel" if any(term in state for term in FAKE_BELEID_TERMS) else next(label for label in labels if label != RUIS)
        elif question_id == "innovatie":
            label = next((label for label in labels if any(term in state for term in FAKE_INNOVATIE_TERMS) and label.startswith("TF-")), labels[-1])
        elif question_id == "fase":
            label = "versnellen" if "versnellen" in labels else labels[0]
        else:
            label = labels[0]
        answers[question_id] = _fake_choice(label, labels)
    return {"model": "typesafe/jev-1.13", "answers": answers, "usage": {"input_tokens": 2100, "output_tokens": 0}}


def fake_placement_jev(request):
    """Nep-Jev voor de plaatsing (B4). Alleen voor lokale controle.

    - Kiezen: de ontwikkeling met de meeste woordovereenkomst (minstens één woord); een nepdefinitie uit fake_discovery via een vaste hash; anders past_nergens.
    - Toetsen: het eerste anker scoort hoog, de eerste passage draagt de plaatsing, rol versterkt, knelpunt zegt niets.
    - Toestand: de soort knelpunt op trefwoord, anders de eerste soort uit de kaart.
    """
    questions, state = request.get("questions", {}), request.get("state", {})
    choice = lambda label, labels: {"type": "choice", "choice": label, "confidence": 0.8,
                                    "probabilities": {k: (0.8 if k == label else round(0.2 / max(1, len(labels) - 1), 3)) for k in labels}}
    answers = {}
    if "ontwikkeling" in questions:
        signaal = state.get("signaal") or {}
        words = _words(" ".join([signaal.get("titel") or "", signaal.get("samenvatting") or "", *(str(g) for g in signaal.get("gebeurtenissen") or [])]))
        targets = state.get("ontwikkelingen") or {}
        # Volgorde en gelijke stand gaan op titel, niet op het id. Een baseline-id is een uuid4; anders verschilt de uitslag per run.
        scored = sorted(((len(words & _words(" ".join(str(t.get(k) or "") for k in ("titel", "verandering", "object")))), str(t.get("titel") or ""), tid)
                         for tid, t in targets.items()), reverse=True)
        chosen = scored[0][2] if scored and scored[0][0] >= 1 else "past_nergens"
        if chosen == "past_nergens":
            # Nepdefinities uit fake_discovery hebben geen woorden van het signaal. Een vaste hash plaatst ongeveer drie van de vier
            # signalen eronder, zodat de drempel (2 meldingen, 2 bronnen) haalbaar blijft en er losse signalen overblijven.
            for tid, t in sorted(targets.items(), key=lambda item: str(item[1].get("titel") or "")):
                if str(t.get("titel") or "").startswith("Nepontwikkeling rond") and int(hashlib.sha256((str(t.get("titel") or "") + (signaal.get("titel") or "")).encode()).hexdigest()[:4], 16) / 0xFFFF < 0.75:
                    chosen = tid
                    break
        answers["ontwikkeling"] = choice(chosen, list(questions["ontwikkeling"]["criteria"]))
        return {"model": "typesafe/jev-1.13", "answers": answers, "usage": {"input_tokens": 1900, "output_tokens": 0}}
    first = True
    for question_id, question in questions.items():
        if question_id.startswith("anker_") or question_id == "verandering":
            answers[question_id] = {"type": "noul", "noul": 0.85 if first else 0.3}
            first = False
        elif question_id == "passage":
            labels = list(question["criteria"])
            answers[question_id] = choice(next((k for k in labels if k != "geen"), "geen"), labels)
        elif question_id == "rol":
            answers[question_id] = choice("supporting", list(question["criteria"]))
        elif question_id == "knelpunt":
            answers[question_id] = choice("zegt_niets", list(question["criteria"]))
        elif question_id == "knelpuntsoort":
            labels = list(question["criteria"])
            tekst = json.dumps(state.get("signaal") or {}, ensure_ascii=False).lower()
            label = next((k for k in labels if k != "geen" and any(term in tekst for term in FAKE_KNELPUNTSOORT_TERMS.get(k, ()))), None)
            answers[question_id] = choice(label or next((k for k in labels if k != "geen"), "geen"), labels)
    return {"model": "typesafe/jev-1.13", "answers": answers, "usage": {"input_tokens": 1600, "output_tokens": 0}}


def fake_bakscore_jev(questions: dict) -> dict:
    """Nepscore per bak: ecologisch 2, sociaal 0, economisch 1. Alleen voor lokale controle."""
    vast = {"bak_ecologisch": "plus2", "bak_sociaal": "nul", "bak_economisch": "plus1"}
    choice = lambda label, labels: {"type": "choice", "choice": label, "confidence": 0.8,
                                    "probabilities": {k: (0.8 if k == label else round(0.2 / max(1, len(labels) - 1), 3)) for k in labels}}
    answers = {question_id: choice(vast.get(question_id, "nul"), list(question["criteria"])) for question_id, question in questions.items()}
    return {"model": "typesafe/jev-1.13", "answers": answers, "usage": {"input_tokens": 1200, "output_tokens": 0}}


def fake_opgaven_jev(state: str, questions: dict) -> dict:
    """Nepopgaven op trefwoord in de ontwikkeling: geraakt en versterkt als een woord past. Alleen voor lokale controle."""
    woorden = {"VT-EIWIT": ("eiwit", "ferment", "insect", "plantaardig", "kweekvlees"), "VT-GEZOND": ("gezond", "voeding"),
               "VT-VERSPILLING": ("verspilling", "reststro"), "VT-TOEGANG": ("betaalbaar", "toegang")}
    answers = {}
    for question_id, question in questions.items():
        deel = question_id.split("_", 1)[1]
        past = any(w in state for w in woorden.get(deel, ()))
        if question_id.startswith("raakt_"):
            answers[question_id] = {"type": "noul", "noul": 0.8 if past else 0.2}
        else:
            labels = list(question["criteria"])
            label = "versterkt" if past else "onbekend"
            answers[question_id] = {"type": "choice", "choice": label, "confidence": 0.8,
                                    "probabilities": {k: (0.8 if k == label else round(0.2 / max(1, len(labels) - 1), 3)) for k in labels}}
    return {"model": "typesafe/jev-1.13", "answers": answers, "usage": {"input_tokens": 1500, "output_tokens": 0}}


# Nep-Jev voor de pagina Beleid: de eerste lijn waarvan een trefwoord in de vraag staat. Alleen voor lokale controle.
FAKE_BELEIDSLIJNEN = {"ngt": ("ngt", "veredel"), "toelating": ("novel food", "efsa", "proeverij"), "ggo": ("ggo", "gmm", "micro-organism"),
                      "geld": ("ipcei", "groeifonds", "invest-nl", "financier", "staatssteun"), "markt": ("biobased", "eiwitactieplan", "vlees"),
                      "teelt": ("biocontrol", "teelt", "bodem"), "weerbaar": ("vitamine", "afhankelijk", "china")}


def fake_beleid_lijn_jev(questions: dict) -> dict:
    answers = {}
    for question_id, question in questions.items():
        tekst, lijnen = question["instructions"].lower(), list(question["criteria"])
        keuze = next((lijn for lijn, woorden in FAKE_BELEIDSLIJNEN.items() if lijn in lijnen and any(w in tekst for w in woorden)), None)
        kansen = {lijn: (0.8 if lijn == keuze else round((0.2 if keuze else 1) / len(lijnen), 3)) for lijn in lijnen}
        answers[question_id] = {"type": "choice", "choice": keuze or lijnen[0], "probabilities": kansen}
    return {"model": "typesafe/jev-1.13", "answers": answers, "usage": {"input_tokens": 3000, "output_tokens": 0}}


def fake_jev(frozen):
    state = json.dumps(frozen["request"]["state"], ensure_ascii=False).lower()
    questions = frozen["request"].get("questions", {})
    if questions and all(question_id.startswith("lijn_") for question_id in questions):
        return fake_beleid_lijn_jev(questions)
    if questions and all(question_id.startswith("bak_") for question_id in questions):
        return fake_bakscore_jev(questions)
    if any(question_id.startswith("raakt_") for question_id in questions):
        return fake_opgaven_jev(state, questions)
    if "bestaand" in questions:
        # Nep-toets tegen bestaande ontwikkelingen: ieder voorstel is nieuw. Alleen voor lokale controle.
        labels = list(questions["bestaand"]["criteria"])
        kansen = {k: (0.8 if k == "nieuw" else round(0.2 / max(1, len(labels) - 1), 3)) for k in labels}
        return {"model": "typesafe/jev-1.13", "answers": {"bestaand": {"type": "choice", "choice": "nieuw", "confidence": 0.8, "probabilities": kansen}},
                "usage": {"input_tokens": 1500, "output_tokens": 0}}
    if questions and all(question_id.startswith("beleid_") for question_id in questions):
        # Nep-toets van het beleid in de periode: iedere kandidaat is beleid. Alleen voor lokale controle.
        return {"model": "typesafe/jev-1.13", "answers": {question_id: {"type": "noul", "noul": 0.8} for question_id in questions},
                "usage": {"input_tokens": 1200, "output_tokens": 0}}
    if "domein" in questions:
        return fake_scope_jev(state)
    if "ontwikkeling" in questions or "rol" in questions or set(questions) == {"knelpuntsoort"}:
        return fake_placement_jev(frozen["request"])
    return fake_triage_jev(state, questions)


def _words(text: str) -> set[str]:
    return {w for w in "".join(c.lower() if c.isalnum() else " " for c in text).split() if len(w) > 5}


def fake_placement(model_input):
    """Nepindeling tegen het codeboek. Alleen voor lokale controle.

    - Ontwikkeling met ankers: past als de opgavecode van het signaal in het object staat (anker A1).
    - Ontwikkeling zonder ankers (demo): woordovereenkomst met titel en veranderingszin.
    - Geen opgavecode en geen gebeurtenis: hoort niet onder een ontwikkeling.
    """
    items = []
    targets = model_input.get("ontwikkelingen", [])
    for signal in model_input.get("signalen", []):
        removed = model_input.get("eerder_door_mens_weggehaald", {}).get(signal["id"], [])
        passage = (signal.get("passages") or [{}])[0].get("tekst", "")[:80]
        codes = {str(c) for c in signal.get("opgaven_en_mechanismen", []) if c in TRIAGE_CATALOG_IDS}
        choice = next(((t["id"], t["ankers"][0]["id"], 0.8) for t in sorted(targets, key=lambda t: t["titel"])
                       if t.get("ankers") and t["id"] not in removed and any(code in (t.get("object") or "") for code in codes)), None)
        if choice is None:
            words = _words(" ".join([signal.get("titel", ""), signal.get("samenvatting", ""), *signal.get("gebeurtenissen", [])]))
            scored = sorted(((len(words & _words(t["titel"] + " " + t["verandering"])), t["titel"], t["id"]) for t in targets
                             if not t.get("ankers") and t["id"] not in removed), reverse=True)
            if scored and scored[0][0] >= 1:
                choice = (scored[0][2], "", min(0.95, 0.5 + 0.15 * scored[0][0]))
        if choice and len(passage) >= 12:
            items.append({"signaal_id": signal["id"], "uitkomst": "past", "ontwikkeling_id": choice[0], "anker_id": choice[1], "rol": "supporting",
                          "reden": "Het signaal laat dezelfde stap zien (nepantwoord).",
                          "overeenkomst": "hetzelfde object en dezelfde stap (nepantwoord)", "bronpassage": passage, "zekerheid": choice[2]})
        elif not codes and not signal.get("gebeurtenissen"):
            items.append({"signaal_id": signal["id"], "uitkomst": "geen_ontwikkeling", "soort": "geen_verandering",
                          "reden": "Het signaal meldt geen concrete stap (nepantwoord)."})
        else:
            items.append({"signaal_id": signal["id"], "uitkomst": "past_nergens", "reden": "Geen ontwikkeling met dezelfde verandering (nepantwoord)."})
    return {"plaatsingen": items}


def fake_discovery(model_input):
    """Nepdefinities: één per opgavecode met minstens twee signalen. Alleen voor lokale controle."""
    groups = {}
    for signal in model_input.get("signalen", []):
        codes = [c for c in signal.get("opgaven_en_mechanismen", []) if c in TRIAGE_CATALOG_IDS]
        if codes:
            groups.setdefault(codes[0], []).append(signal["id"])
    return {"ontwikkelingen": [{"titel": f"Nepontwikkeling rond {code}", "veranderingszin": f"Meerdere signalen rond {code} wijzen op dezelfde verandering (nepinhoud).",
                                "object": f"activiteit rond opgave {code} (nepinhoud)",
                                "verandering": "meer concrete stappen van bedrijven (nepinhoud)",
                                "ankers": [f"een bedrijf zet een concrete stap rond {code} (nepanker)", f"productie of verkoop rond {code} (nepanker)"],
                                "grenzen": ["Alleen een mening of oproep (nepgrens)."], "kern_signaal_ids": ids[:8],
                                "reden": "Nepantwoord: zelfde opgavecode.", "onbekenden": ["Nepdata."]}
                               for code, ids in sorted(groups.items()) if len(ids) >= 2][:5]}


def fake_definitions(model_input):
    return {"definities": [{"id": item["id"], "object": item.get("titel") or "onbekend object", "verandering": item.get("veranderingszin") or "onbekende verandering",
                            "ankers": [f"concrete stap bij {item.get('titel') or 'deze ontwikkeling'} (nepanker)"],
                            "grenzen": ["Alleen een mening of oproep (nepgrens)."]} for item in model_input.get("ontwikkelingen", [])]}


def fake_briefing_lab(frozen):
    """Neptekst voor het briefing-lab: per sectie uit het schema één zin met een verwijzing naar signaal 1 van het dossier."""
    secties = [key for key in frozen["schema"]["required"] if key != "kop"]
    return {"kop": "Nepkop voor het briefing-lab.", **{key: [{"text": f"Nepzin voor {key}.", "refs": [1]}] for key in secties}}


def fake_briefing_lab_briefing(model_input):
    """Neptekst voor de briefing: een samenvatting in alinea's, één zin in het kort, en per ontwikkeling en per item
    nieuw op de radar één zin met een verwijzing naar het eerste signaal."""
    ontwikkelingen, nieuw = model_input.get("ontwikkelingen", []), model_input.get("onder_de_radar", [])
    refs = [f"{o['ref']}-1" for o in ontwikkelingen[:2]]
    samenvatting = [{"text": " ".join(f"Nepzin {k + 1} van alinea {n + 1} over de ontwikkelingen samen." for k in range(5)), "refs": refs} for n in range(5)]
    return {"kop": "Nepkop voor de briefing.", "samenvatting": samenvatting, "kort_beweging": [{"text": "Nepzin over alles samen.", "refs": refs}],
            "ontwikkelingen": [{"ref": o["ref"], "kop": "Nepkop.", "wat_er_gebeurt": [{"text": "Nepzin.", "refs": [f"{o['ref']}-1"]}]}
                               for o in ontwikkelingen],
            "onder_de_radar": [{"ref": v["ref"], "kop": "Nepbedrijf opent een eerste fabriek.",
                                "waarom_het_opvalt": [{"text": "Nepzin over een concreet feit.", "refs": [f"{v['ref']}-1"]}]} for v in nieuw if v.get("signalen")],
            "samenhang": [], "wat_we_niet_zien": [{"text": "Nepdata.", "refs": []}]}


def fake_llm(frozen):
    model_input = frozen.get("model_input") or {}
    if frozen.get("schema_version") == "briefing-lab-v1":
        return {"content": json.dumps(fake_briefing_lab(frozen), ensure_ascii=False), "usage": {"input_tokens": 2000, "output_tokens": 300}}
    if frozen.get("schema_version") == "briefing-lab-briefing-v2":
        return {"content": json.dumps(fake_briefing_lab_briefing(model_input), ensure_ascii=False), "usage": {"input_tokens": 9000, "output_tokens": 900}}
    if frozen.get("schema_version") == "development-codebook-discovery-v1":
        return {"content": json.dumps(fake_discovery(model_input), ensure_ascii=False), "usage": {"input_tokens": 2500, "output_tokens": 500}}
    if frozen.get("schema_version") == "development-codebook-merge-v1":
        return {"content": json.dumps({"groepen": []}), "usage": {"input_tokens": 500, "output_tokens": 50}}
    if frozen.get("schema_version") == "development-codebook-define-v1":
        return {"content": json.dumps(fake_definitions(model_input), ensure_ascii=False), "usage": {"input_tokens": 1500, "output_tokens": 300}}
    if frozen.get("schema_version") == "signal-placement-v2":
        return {"content": json.dumps(fake_placement(model_input), ensure_ascii=False), "usage": {"input_tokens": 1500, "output_tokens": 400}}
    if frozen.get("schema_version") == beschrijving.BESCHRIJVING_PROCEDURE:
        signalen = model_input.get("signalen", [])
        feiten = model_input.get("feiten") or {}
        output = {"wat": [{"zin": f"{s.get('titel') or 'Een signaal'} meldt een stap in deze ontwikkeling (nepzin).", "signaal_ids": [s["id"]]} for s in signalen[:3]],
                  "in_nederland": [{"zin": f"{s.get('titel') or 'Een signaal'} gebeurt in Nederland (nepzin).", "signaal_ids": [s["id"]]} for s in signalen if s.get("regio") == "nl"][:2],
                  "in_europa": [{"zin": f"{s.get('titel') or 'Een signaal'} gebeurt elders in Europa (nepzin).", "signaal_ids": [s["id"]]} for s in signalen if s.get("regio") == "europa"][:2],
                  "elders": [{"zin": f"Partijen in de signalen: {', '.join((feiten.get('partijen') or ['onbekend'])[:4])} (nepzin).", "signaal_ids": [signalen[0]["id"]]}] if signalen else [],
                  "hoe_ver": [{"zin": f"Stand volgens de feiten: {', '.join(f'{k} {v}' for k, v in (feiten.get('statussen') or {}).items()) or 'onbekend'} (nepzin).", "signaal_ids": [signalen[0]["id"]]}] if signalen else [],
                  "cijfers": [],
                  "tegenbewijs": [{"zin": "Eén melding is alleen een aankondiging (nepzin).", "signaal_ids": [signalen[-1]["id"]]}] if signalen else [],
                  "onbekend": ["Volumes en tijdpad staan niet in de signalen (nepdata)."]}
        return {"content": json.dumps(output, ensure_ascii=False), "usage": {"input_tokens": 1800, "output_tokens": 300}}
    if frozen.get("schema_version") == duiding_tekst.DUIDING_PROCEDURE:
        verwijzingen = model_input.get("verwijzingen") or {}
        kaart_ref = next(iter(verwijzingen.get("kaart") or {}), None)
        nummers = list(verwijzingen.get("signalen") or {})[:2]
        refs = [r for r in (kaart_ref, *nummers) if r is not None]
        output = {"opgave": [{"zin": "De signalen wijzen op een stap richting de eiwittransitie (nepzin).", "refs": refs}],
                  "rvo": [{"zin": "Mogelijk vraagt dit om ruimte voor experimenten bij opschaling (nepzin).", "refs": refs}]}
        return {"content": json.dumps(output, ensure_ascii=False), "usage": {"input_tokens": 1500, "output_tokens": 120}}
    if frozen.get("schema_version") == "baseline-synthesis-v1":
        ids = [item["id"] for item in model_input.get("kandidaten", [])]
        output = {"baselines": [
            {"title": "Fermentatie-eiwit schaalt op", "change_sentence": "Fermentatiebedrijven gaan van pilot naar eerste productie.",
             "kind": "trend", "member_development_ids": ids[:3], "rationale": "Nepantwoord voor lokale controle.", "counterevidence": [], "unknowns": ["Nepdata."]},
            {"title": "Toelating bepaalt tempo", "change_sentence": "Toelating als nieuw voedingsmiddel bepaalt het tempo.",
             "kind": "ontwikkeling", "member_development_ids": ids[3:5], "rationale": "Nepantwoord.", "counterevidence": [], "unknowns": []},
        ]}
    elif frozen.get("schema_version") == "briefing-kern-v2":
        numbers = [part["nr"] for part in model_input.get("signalen", []) + model_input.get("ontwikkelingen", [])]
        opgaven = list(model_input.get("telling", {}).get("per_opgave", {}))
        output = {"conclusie": "Eiwit uit fermentatie en planten schuift op naar de markt, maar toelating en prijs bepalen het tempo (nepinhoud).",
                  "bevindingen": [{"text": "Meerdere bedrijven melden productie of verkoop van alternatief eiwit. Samen wijst dit mogelijk op een stap van pilot naar markt.", "refs": numbers[:3]},
                                  {"text": "Plannen van coalities en overheid staan naast bedrijfsnieuws. De plannen zijn aangekondigd, niet gerealiseerd.", "refs": numbers[3:5]}],
                  "per_opgave": [{"opgave": code, "text": f"Nepzin: wat deze periode laat zien voor {code}.", "refs": numbers[:2]} for code in opgaven[:2]],
                  "onzeker": ["De signalen zeggen niets over de prijs voor de consument."],
                  "open_questions": ["Welke aangekondigde productie is echt gestart?", "Daalt de consumentenprijs van de alternatieven?"]}
    else:
        refs = [s["id"] for s in model_input.get("signalen", [])] + [d["id"] for d in model_input.get("ontwikkelingen", [])] + [b["id"] for b in model_input.get("baselines", [])]
        output = {"headline": "Fermentatie-eiwit groeit, toelating blijft de rem.",
                  "sections": [{"title": "Productie", "text": "Meerdere bedrijven melden nieuwe productiecapaciteit. Dit is nepinhoud voor lokale controle.", "refs": refs[:2]},
                               {"title": "Toelating", "text": "Toelating blijft onzeker.", "refs": refs[2:3]}],
                  "open_questions": ["Welke productie is echt gerealiseerd?"]}
    return {"content": json.dumps(output, ensure_ascii=False), "usage": {"input_tokens": 1200, "output_tokens": 300}}


def main() -> int:
    config = RadarConfig.from_environment()
    if urlsplit(config.research_database_url).hostname not in {"127.0.0.1", "localhost"}:
        print("Geweigerd: alleen voor een lokale demodatabase.")
        return 2
    settings = ExtractionSettings(
        model_id="deepseek/deepseek-v4-flash-0731", input_price_eur_per_million=Decimal("0.1"), output_price_eur_per_million=Decimal("0.2"),
        reasoning_price_eur_per_million=Decimal("0"), max_input_tokens=16000, max_output_tokens=4000, max_reasoning_tokens=0,
        currency_rate_eur=Decimal("1"), surcharge_ratio=Decimal("0"), configuration_version="local-demo", max_retries=0,
    )
    application = RadarApplication(config, model_transport=fake_llm, extraction_settings=settings, jev_transport=fake_jev)
    application.initialize()
    server = application.create_server()
    print(f"Lokale demo: http://{config.host}:{server.server_address[1]}/")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
