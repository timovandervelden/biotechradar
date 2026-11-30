"""Jev beantwoordt per ontwikkeling de gesloten vragen die de briefing nodig heeft. AI-hypothese met kans; code telt en kiest.

- V1 bijdrage: per bewijspunt van iedere geraakte deelopgave een Noul. Vraag, `ja_als` en `nee_als` staan bij het bewijspunt.
- V2 wat nodig is: per signaal één keuze uit de soorten knelpunt (`knelpunt.soorten`) plus `niets_genoemd`. Op een
  tegenslagsignaal is dezelfde keuze de reden waarom iets stopt of vertraagt (V5); dat leest de briefing.
- V3 regeling: per instrument uit de instrumentenkaart een Noul, alleen als een signaal een Nederlandse partij noemt, en
  alleen voor de instrumenten die passen bij de technologie en de fase van de ontwikkeling (`voorfilter`).
- Nieuw: per signaal een Noul: toont het iets wat de oudere signalen nog niet tonen?
- Kant (O-KANT): één keuze per ontwikkeling: opbouw, afbouw of optimalisatie, met de criteria uit `paden_criteria`.
- Doelen (O-DOEL): per kandidaat-doel (de doelen van de geraakte deelopgaven en van hun transitie) een keuze: dichterbij, verder
  weg of niets. Beide vragen staan in de kaart (`toets.ontwikkeling.vragen`); `vragen.py` voert ze uit.
- Eén Jev-aanroep per ontwikkeling. De tekst staat in de kaart (`toets.briefing`). De ruwe kansen blijven bewaard;
  de briefing beslist met haar eigen drempels.
- Opnieuw vragen loont als de kaarten een andere versie hebben, de geraakte deelopgaven veranderen, er een soort vraag
  bij komt (`VRAGEN`), of het aantal signalen met `GROEI` is vermenigvuldigd.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable

from ..kaart_context import deelopgaven, huidige_kaartenset
from ..kaartenset import Kaartenset
from ..regio import nederlands
from ..signal_triage import _probability
from .beleid_jev import GROEI, beleid_state
from . import innovatie
from .jev import read_choice, vraag_jev
from .kern import kaart
from .vragen import definitie, keuze, lees_keuze, opties

NIETS = "niets_genoemd"
VRAGEN = ["bijdrage", "nodig", "regeling", "nieuw", "kant", "doelen"]
KANT, DOEL = "O-KANT", "O-DOEL"
_NIET_IN_ID = re.compile(r"[^A-Za-z0-9_-]+")


def geraakte_deelopgaven(view: dict[str, Any]) -> list[str]:
    """De deelopgaven die de ontwikkeling raakt: haar opgaven, anders de deelopgave van de kern."""
    ids = [o["deelopgave"] for o in view.get("opgaven") or []]
    kern = (view.get("kern") or view.get("kern_voorstel") or {}).get("deelopgave")
    return ids or ([kern] if kern else [])


def kandidaat_doelen(view: dict[str, Any], k: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """De doelen waar de ontwikkeling aan kan raken: de doelen van haar geraakte deelopgaven en de doelen op transitieniveau van
    hun transities, in kaartvolgorde."""
    k = k or kaart()
    geraakt = set(geraakte_deelopgaven(view))
    transities = {k["deelopgaven"][d]["transitie"] for d in geraakt if d in k["deelopgaven"]}
    return [d for d in k["doelen"].values() if d.get("deelopgave") in geraakt or (d.get("niveau") == "transitie" and d.get("transitie") in transities)]


def versie(view: dict[str, Any]) -> dict[str, Any]:
    """Waartegen gevraagd is: de transitiekaart, de instrumentenkaart, de geraakte deelopgaven en de soorten vragen."""
    return {"kaartversie": kaart()["kaartversie"], "instrumentversie": huidige_kaartenset().instrumentenkaart.get("kaartversie"),
            "deelopgaven": geraakte_deelopgaven(view), "vragen": VRAGEN}


def toets_nodig(view: dict[str, Any]) -> bool:
    """Nog nooit gevraagd, gevraagd tegen een andere `versie`, of sindsdien met `GROEI` meer signalen."""
    if view.get("demo") or not view.get("signals") or not geraakte_deelopgaven(view):
        return False
    vorige = view.get("briefing_jev")
    return (not vorige or any(vorige.get(sleutel) != waarde for sleutel, waarde in versie(view).items())
            or len(view["signals"]) >= GROEI * max(1, vorige.get("signalen") or 0))


def voorfilter(view: dict[str, Any], ks: Kaartenset) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """De instrumenten van de instrumentenkaart die passen bij de technologie en de fase van de ontwikkeling, volgens de
    instrumentindex, en per afgevallen instrument de reden. Een onbekende technologie of fase filtert niet."""
    idx = ks.instrumentindex
    index = {i["id"]: i for i in idx.get("instrumenten") or []}
    technologie = set(innovatie.technologieen((innovatie.van_view(view) or {}).get("ids") or []))
    fase = (view.get("fase") or view.get("fase_voorstel") or {}).get("fase")
    fasen = set((idx.get("xcurvefase_naar_instrumentfase") or {}).get(fase) or [])
    reden = idx.get("voorfilter_reden") or {}
    passend, afgevallen = [], {}
    for instrument in ks.instrumentenkaart.get("instrumenten") or []:
        item = index.get(instrument["id"]) or {}
        eigen = item.get("technologie")
        if technologie and isinstance(eigen, list) and not technologie & set(eigen):
            afgevallen[instrument["id"]] = reden.get("technologie")
        elif fasen and not fasen & set(item.get("fase") or []):
            afgevallen[instrument["id"]] = reden.get("fase")
        else:
            passend.append(instrument)
    return passend, afgevallen


def nodig_opties(k: dict[str, Any] | None = None) -> dict[str, str]:
    k = k or kaart()
    return {**{s["id"]: s["naam"] for s in k["knelpuntsoorten"].values()}, NIETS: k["toets"]["briefing"]["nodig"]["niets_genoemd"]}


def briefing_questions(view: dict[str, Any], state: dict[str, Any], met_regelingen: bool,
                       k: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, tuple[str, ...]]]:
    """De vragen V1, V2, nieuw en (met een Nederlandse partij, na het voorfilter) V3 voor één Jev-aanroep, en per vraag-id waar het antwoord
    hoort: (bijdrage, deelopgave, bewijspunt), (nodig, signaal), (nieuw, signaal) of (regeling, instrument). Alle tekst uit de kaarten."""
    k = k or kaart()
    tekst, noot = k["toets"]["briefing"], k["toets"]["briefing"]["data_noot"]
    ks = huidige_kaartenset()
    per_id = {d["id"]: d for d in deelopgaven(ks)}
    questions: dict[str, Any] = {}
    plek: dict[str, tuple[str, ...]] = {}

    def vraag(sleutel: tuple[str, ...], inhoud: dict[str, Any]) -> None:
        qid = "_".join(_NIET_IN_ID.sub("-", deel) for deel in sleutel)
        questions[qid], plek[qid] = inhoud, sleutel

    for deel_id in geraakte_deelopgaven(view):
        for punt in (per_id.get(deel_id) or {}).get("bewijspunten") or []:
            vraag(("bijdrage", deel_id, punt["id"]), {"type": "noul", "instructions": f"{tekst['bijdrage'].format(vraag=punt['vraag'])} {noot}",
                                                      "criteria": {"true": punt["ja_als"], "false": punt["nee_als"]}})
    vraag(("kant",), keuze(k, definitie(k, KANT)))
    doelvraag = definitie(k, DOEL)
    for doel in kandidaat_doelen(view, k):
        vraag(("doel", doel["id"]), keuze(k, doelvraag, tekst=doel.get("tekst") or doel["id"], jaar=doel.get("jaar") or "zonder jaartal"))
    soorten = nodig_opties(k)
    for signaal in state["signalen"]:
        titel = signaal["titel"] or signaal["id"]
        vraag(("nodig", signaal["id"]), {"type": "choice", "criteria": soorten,
                                         "instructions": f"{tekst['nodig']['vraag'].format(titel=titel)} {noot}"})
        vraag(("nieuw", signaal["id"]), {"type": "noul", "instructions": f"{tekst['nieuw']['vraag'].format(titel=titel)} {noot}",
                                         "criteria": {"true": tekst["nieuw"]["ja_als"], "false": tekst["nieuw"]["nee_als"]}})
    if met_regelingen:
        for instrument in voorfilter(view, ks)[0]:
            vraag(("regeling", instrument["id"]), {
                "type": "noul", "instructions": f"{tekst['regeling']['vraag'].format(naam=instrument['naam'], doel=instrument['doel'])} {noot}",
                "criteria": {"true": tekst["regeling"]["ja_als"], "false": tekst["regeling"]["nee_als"]}})
    return questions, plek


def _kans(answer: Any) -> float | None:
    kans = _probability(answer)
    return round(kans, 3) if kans is not None else None


def lees_antwoorden(answers: dict[str, Any], plek: dict[str, tuple[str, ...]], soorten: list[str],
                    k: dict[str, Any] | None = None) -> dict[str, Any]:
    """De ruwe antwoorden, terug op hun deelopgave, signaal, instrument of doel. Een onleesbaar antwoord is None; een kant of
    een doel waar niet naar is gevraagd, ontbreekt."""
    k = k or kaart()
    kanten, doelopties = set(opties(k, definitie(k, KANT))), set(opties(k, definitie(k, DOEL)))
    bijdrage: dict[str, dict[str, float | None]] = {}
    nodig: dict[str, dict[str, Any]] = {}
    nieuw: dict[str, float | None] = {}
    regelingen: dict[str, float | None] = {}
    doelen: dict[str, dict[str, Any]] = {}
    kant = None
    for qid, (soort, *sleutel) in plek.items():
        if soort == "bijdrage":
            bijdrage.setdefault(sleutel[0], {})[sleutel[1]] = _kans(answers.get(qid))
        elif soort == "nodig":
            gelezen = read_choice(answers.get(qid), set(soorten))
            label = gelezen["label"]
            nodig[sleutel[0]] = {"soort": label, "kans": round(gelezen["kansen"].get(label, 0), 3) if label else None}
        elif soort == "nieuw":
            nieuw[sleutel[0]] = _kans(answers.get(qid))
        elif soort == "kant":
            kant = lees_keuze(answers.get(qid), kanten)
        elif soort == "doel":
            doelen[sleutel[0]] = lees_keuze(answers.get(qid), doelopties)
        else:
            regelingen[sleutel[0]] = _kans(answers.get(qid))
    return {"bijdrage": bijdrage, "nodig": nodig, "nieuw": nieuw, "regelingen": regelingen, "kant": kant, "doelen": doelen}


def bepaal_briefing(transport: Callable[[dict[str, Any]], Any] | None, budget: Any, ontwikkeling: dict[str, Any],
                    cards: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Eén Jev-aanroep. Geeft de inhoud voor een nieuwe versie: de antwoorden op V1, V2, nieuw en V3, met het verslag."""
    if transport is None:
        raise ValueError("Jev is niet ingesteld; de vragen voor de briefing kunnen niet worden beantwoord.")
    k = kaart()
    state = beleid_state(ontwikkeling, cards)
    met_nl = any(nederlands(cards[s["id"]]) for s in state["signalen"] if s["id"] in cards)
    questions, plek = briefing_questions(ontwikkeling, state, met_nl, k)
    answers, record = vraag_jev(transport, budget, state, questions)
    return {"briefing_jev": {**lees_antwoorden(answers, plek, list(nodig_opties(k)), k), "nederlands": met_nl,
                             "signalen": len(ontwikkeling.get("signals") or []), "gevraagd": len(state["signalen"]), **versie(ontwikkeling),
                             "model": record.get("model"), "kosten_usd": record.get("kosten_usd"),
                             "bepaald_op": datetime.now(timezone.utc).isoformat(timespec="seconds")}}
