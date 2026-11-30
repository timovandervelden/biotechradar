"""Jev toetst welke deelopgaven een ontwikkeling raakt, en in welke richting. AI-hypothese met kans; de mens beslist.

- Code kiest de kandidaten: iedere deelopgave die de triage bij minstens `MIN_SIGNALEN` geplaatste signalen (voorstel en
  akkoord) vond. Een deelopgave waarover een mens besliste (bevestigd of weggehaald), vraagt Jev niet opnieuw.
- Eén Jev-aanroep per ontwikkeling: per kandidaat een Noul "raakt deze ontwikkeling deelopgave X?" met de betekenis,
  `ja_als` en `nee_als` van die deelopgave en de betekenis van haar opgave en transitie, en een keuze voor de richting uit `begrippen.richting.waarden`. De tekst
  staat in de kaart (`toets.opgaven`).
- Code beslist: een kandidaat met een kans van minstens `DREMPEL` is geraakt. De opgaven van een mens blijven staan;
  de opgaven van Jev uit een eerdere toets vervallen.
- Opnieuw toetsen loont pas als het aantal geplaatste signalen sinds de vorige toets met `GROEI` is vermenigvuldigd.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from .herkomst import door_mens
from ..signal_triage import _probability
from .jev import read_choice, vraag_jev
from .kern import afgewezen_of, kaart, opgave, opgaven_of, orden

MIN_SIGNALEN = 2
DREMPEL = 0.5
GROEI = 1.5
MAX_SIGNALEN = 12


def kandidaten(per_deelopgave: dict[str, int], besloten: set[str]) -> list[str]:
    """De deelopgaven met genoeg signalen waarover nog geen mens besliste. Meeste signalen eerst, dan de kaartvolgorde."""
    volgorde = list(kaart()["deelopgaven"])
    gekozen = [d for d in volgorde if per_deelopgave.get(d, 0) >= MIN_SIGNALEN and d not in besloten]
    return sorted(gekozen, key=lambda d: (-per_deelopgave[d], volgorde.index(d)))


def besloten_door_mens(view: dict[str, Any]) -> set[str]:
    return {o["deelopgave"] for o in view.get("opgaven") or [] if door_mens(o)} | set(view.get("opgaven_afgewezen") or [])


def toets_nodig(view: dict[str, Any]) -> bool:
    """Nog nooit getoetst, of sindsdien met `GROEI` meer geplaatste signalen; en er is minstens één kandidaat."""
    if view.get("demo") or not kandidaten(view.get("per_deelopgave") or {}, besloten_door_mens(view)):
        return False
    vorige = view.get("opgaven_jev")
    return not vorige or len(view.get("signals") or []) >= GROEI * max(1, vorige.get("signalen") or 0)


def opgaven_questions(kandidaat_ids: list[str], kaartdata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Per kandidaat een Noul (raakt de ontwikkeling haar?) en een keuze voor de richting. Tekst uit de kaart (`toets.opgaven`)."""
    k = kaartdata or kaart()
    tekst = k["toets"]["opgaven"]
    richtingen = {w["id"]: w["tekst"] for w in k["richtingen"]}
    questions: dict[str, Any] = {}
    for deel_id in kandidaat_ids:
        deel = k["deelopgaven"][deel_id]
        velden = {"naam": deel["naam"], "betekenis": deel.get("betekenis") or "", "ja_als": deel["ja_als"], "nee_als": deel["nee_als"],
                  "opgave_betekenis": deel.get("opgave_betekenis") or "UNKNOWN", "transitie_betekenis": deel.get("transitie_betekenis") or "UNKNOWN"}
        questions[f"raakt_{deel_id}"] = {"type": "noul", "instructions": f"{tekst['vraag'].format(**velden)} {tekst['data_noot']}",
                                         "criteria": {"true": tekst["ja_als"].format(**velden), "false": tekst["nee_als"].format(**velden)}}
        questions[f"richting_{deel_id}"] = {"type": "choice", "instructions": f"{tekst['richting'].format(**velden)} {tekst['data_noot']}",
                                            "criteria": richtingen}
    return questions


def opgaven_state(ontwikkeling: dict[str, Any]) -> dict[str, Any]:
    definitie = ontwikkeling.get("definitie") or {}
    beschrijving = ontwikkeling.get("beschrijving") or {}
    signalen = [s for s in ontwikkeling.get("signals") or [] if s.get("placement_status") in {"akkoord", "voorstel"}]
    signalen.sort(key=lambda s: (s.get("placement_status") != "akkoord", str(s.get("published_at") or "")))
    return {
        "ontwikkeling": {"titel": ontwikkeling.get("title"), "veranderingszin": ontwikkeling.get("change_sentence"),
                         "object": definitie.get("object"), "verandering": definitie.get("verandering"),
                         "beschrijving": [z["zin"] for z in beschrijving.get("zinnen") or []]},
        "signalen": [{"id": s["signal_card_id"], "titel": s.get("title"), "passage": s.get("passage")} for s in signalen[:MAX_SIGNALEN]],
    }


def lees_opgaven(answers: dict[str, Any], kandidaat_ids: list[str], per_deelopgave: dict[str, int]) -> dict[str, dict[str, Any]]:
    """Per kandidaat de kans, de richting en of zij geraakt is (kans minstens `DREMPEL`). Een onleesbaar antwoord is niet geraakt."""
    richtingen = {w["id"] for w in kaart()["richtingen"]}
    uit = {}
    for deel_id in kandidaat_ids:
        kans = _probability(answers.get(f"raakt_{deel_id}"))
        richting = read_choice(answers.get(f"richting_{deel_id}"), richtingen)["label"] or "onbekend"
        uit[deel_id] = {"kans": round(kans, 3) if kans is not None else None, "richting": richting,
                        "geraakt": kans is not None and kans >= DREMPEL, "signalen": per_deelopgave.get(deel_id, 0)}
    return uit


def bepaal_opgaven(transport: Callable[[dict[str, Any]], Any] | None, budget: Any, ontwikkeling: dict[str, Any]) -> dict[str, Any] | None:
    """Eén Jev-aanroep. Geeft het voorstel (de opgaven die Jev geraakt vindt) en het verslag van Jev, of None zonder kandidaten."""
    if transport is None:
        raise ValueError("Jev is niet ingesteld; de opgaven kunnen niet worden bepaald.")
    per_deelopgave = ontwikkeling.get("per_deelopgave") or {}
    ids = kandidaten(per_deelopgave, besloten_door_mens(ontwikkeling))
    if not ids:
        return None
    k = kaart()
    answers, record = vraag_jev(transport, budget, opgaven_state(ontwikkeling), opgaven_questions(ids, k))
    gelezen = lees_opgaven(answers, ids, per_deelopgave)
    return {"voorstel": [opgave(d, g["richting"], "ai", g["kans"], g["signalen"]) for d, g in gelezen.items() if g["geraakt"]],
            "opgaven_jev": {"kandidaten": gelezen, "drempel": DREMPEL, "signalen": len(ontwikkeling.get("signals") or []),
                            "model": record.get("model"), "kosten_usd": record.get("kosten_usd"), "kaartversie": k["kaartversie"],
                            "bepaald_op": datetime.now(timezone.utc).isoformat(timespec="seconds")}}


def met_voorstel(inhoud: dict[str, Any], uitkomst: dict[str, Any]) -> dict[str, Any]:
    """De velden voor een nieuwe versie: het voorstel van Jev naast de opgaven van de mens uit `inhoud`.

    `inhoud` is de opgeslagen inhoud op het moment van schrijven. Een deelopgave waarover de mens tijdens de Jev-aanroep
    besliste, neemt het voorstel niet over.
    """
    baseline = {"content": inhoud}
    mens = [o for o in opgaven_of(baseline) if door_mens(o)]
    besloten = {o["deelopgave"] for o in mens} | set(afgewezen_of(baseline))
    return {"opgaven": orden(mens + [o for o in uitkomst["voorstel"] if o["deelopgave"] not in besloten]), "opgaven_jev": uitkomst["opgaven_jev"]}
