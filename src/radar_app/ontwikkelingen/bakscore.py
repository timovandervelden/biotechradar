"""De score per bak: helpt of remt de ontwikkeling de transitie, op de schaal uit de transitiekaart (2, 1, 0, -1).

Jev beantwoordt per bak één keuzevraag met de uitgangspunten van die bak als criteria. De uitkomst is een
AI-hypothese met een kans; de mens bevestigt of past aan. Geen instrumentfit, geen RVO-conclusie.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from .jev import read_choice, vraag_jev
from .kern import kaart

SCHAAL = {"plus2": 2, "plus1": 1, "nul": 0, "min1": -1}
MAX_SIGNALEN = 12


def bak_questions(kaartdata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Per bak één keuzevraag met de uitgangspunten van die bak als toelichting. Vraag en criteria uit de kaart (`toets.bakscore`)."""
    k = kaartdata or kaart()
    schaal = k["bijdrage_schaal"]
    tekst = k["toets"]["bakscore"]
    questions: dict[str, Any] = {}
    for bak_id, bak in k["bakken"].items():
        punten = [u for u in k.get("uitgangspunten") or [] if u.get("bak") == bak_id]
        vragen = " ".join(f"{u['naam']}: {u.get('vraag') or ''}" for u in punten)
        questions[f"bak_{bak_id}"] = {
            "type": "choice",
            "instructions": f"{tekst['vraag'].format(bak=bak['naam'], uitgangspunten=vragen)} {tekst['data_noot']}",
            "criteria": {label: tekst["criteria"][str(score)].format(schaal=schaal[str(score)], bak=bak["naam"]) for label, score in SCHAAL.items()},
        }
    return questions


def bak_state(ontwikkeling: dict[str, Any]) -> dict[str, Any]:
    definitie = ontwikkeling.get("definitie") or {}
    beschrijving = ontwikkeling.get("beschrijving") or {}
    signalen = [s for s in ontwikkeling.get("signals") or [] if s.get("placement_status") == "akkoord"]
    signalen.sort(key=lambda s: str(s.get("published_at") or ""), reverse=True)
    return {
        "ontwikkeling": {"titel": ontwikkeling.get("title"), "veranderingszin": ontwikkeling.get("change_sentence"),
                         "object": definitie.get("object"), "verandering": definitie.get("verandering"),
                         "beschrijving": [z["zin"] for z in beschrijving.get("zinnen") or []]},
        "signalen": [{"id": s["signal_card_id"], "titel": s.get("title"), "rol": s.get("role"), "passage": s.get("passage")} for s in signalen[:MAX_SIGNALEN]],
    }


def decide(answers: dict[str, Any], kaartdata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Lees per bak de score en de kans. Een onleesbaar antwoord wordt nul met kans None, niet een oordeel."""
    k = kaartdata or kaart()
    scores: dict[str, dict[str, Any]] = {}
    for bak_id, bak in k["bakken"].items():
        gelezen = read_choice(answers.get(f"bak_{bak_id}"), set(SCHAAL))
        label = gelezen["label"]
        scores[bak_id] = {"naam": bak["naam"], "score": SCHAAL[label] if label else 0, "label": label,
                          "kans": round(gelezen["kansen"].get(label, 0.0), 3) if label else None,
                          "kansen": {SCHAAL[lab]: round(p, 3) for lab, p in gelezen["kansen"].items() if lab in SCHAAL}}
    return scores


def bepaal_bakscore(transport: Callable[[dict[str, Any]], Any] | None, budget: Any, ontwikkeling: dict[str, Any]) -> dict[str, Any]:
    """Eén Jev-aanroep met drie vragen. Geeft de inhoud voor een nieuwe versie."""
    if transport is None:
        raise ValueError("Jev is niet geconfigureerd; de score per bak kan niet worden bepaald.")
    if not any(s.get("placement_status") == "akkoord" for s in ontwikkeling.get("signals") or []):
        raise ValueError("Geen signalen met akkoord; eerst signalen bevestigen.")
    k = kaart()
    answers, record = vraag_jev(transport, budget, bak_state(ontwikkeling), bak_questions(k))
    return {"scores": decide(answers, k), "herkomst": "ai", "model": record.get("model"), "kosten_usd": record.get("kosten_usd"),
            "vragen": record.get("vragen") or [],
            "bepaald_op": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kaartversie": k["kaartversie"]}


def menselijke_bakscore(raw: Any, kaartdata: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Een bevestigde of aangepaste score per bak: {"ecologisch": 2, "sociaal": 1, "economisch": 0}. None haalt haar weg."""
    if raw is None or raw == "":
        return None
    if not isinstance(raw, dict):
        raise ValueError("Stuur per bak een score: 2, 1, 0 of -1.")
    k = kaartdata or kaart()
    scores: dict[str, dict[str, Any]] = {}
    for bak_id, bak in k["bakken"].items():
        waarde = raw.get(bak_id, raw.get("scores", {}).get(bak_id, {}).get("score") if isinstance(raw.get("scores"), dict) else None)
        try:
            score = int(waarde)
        except (TypeError, ValueError):
            raise ValueError(f"Geef voor {bak['naam']} een score 2, 1, 0 of -1.") from None
        if score not in SCHAAL.values():
            raise ValueError(f"Geef voor {bak['naam']} een score 2, 1, 0 of -1.")
        scores[bak_id] = {"naam": bak["naam"], "score": score, "label": next(l for l, v in SCHAAL.items() if v == score), "kans": None, "kansen": {}}
    return {"scores": scores, "herkomst": "mens", "bepaald_op": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kaartversie": k["kaartversie"]}
