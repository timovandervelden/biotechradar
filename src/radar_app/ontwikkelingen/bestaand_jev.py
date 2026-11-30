"""Jev toetst een voorgestelde ontwikkeling tegen de bestaande ontwikkelingen, voordat zij wordt opgeslagen.

Eén keuzevraag per voorstel: welke bestaande ontwikkeling beschrijft dezelfde verandering, of `nieuw`. Vraag en
opties komen uit de kaart (`toets.bestaand`). De code beslist op de kans op `nieuw`: is die lager dan `MIN_KANS`, dan
komt er geen voorstel en gaan de signalen onder de bestaande ontwikkeling met de hoogste kans. Zo telt ook twijfel tussen
twee bestaande ontwikkelingen als "bestaand" (besluit productontwerper, 3 november 2026). Iedere uitkomst is een AI-hypothese.
"""

from __future__ import annotations

from typing import Any

from ..jev_client import JEV_MODEL_ID
from .jev import read_choice
from .kern import clip, kaart

PROCEDURE = "development-existing-check-jev-v1"
NIEUW = "nieuw"
MIN_KANS = 0.5
MAX_VOORBEELDEN = 5
MAX_KANSEN = 3


def bestaand_question(targets: list[dict[str, Any]], kaartdata: dict[str, Any] | None = None) -> dict[str, Any]:
    """De vraag aan Jev: is dit voorstel een bestaande ontwikkeling? Vraag en opties uit de kaart (`toets.bestaand`)."""
    vragen = (kaartdata or kaart())["toets"]["bestaand"]
    criteria = {}
    for target in targets:
        content = target.get("content") or {}
        criteria[target["baseline_id"]] = vragen["optie"].format(
            titel=clip(content.get("title"), 160), veranderingszin=clip(content.get("change_sentence"), 300),
            object=clip((content.get("definitie") or {}).get("object"), 160) or "UNKNOWN")
    criteria[NIEUW] = vragen["nieuw"]
    return {"bestaand": {"type": "choice", "instructions": f"{vragen['vraag']} {vragen['data_noot']}", "criteria": criteria}}


def bestaand_state(definition: dict[str, Any], seed_titles: list[str], targets: list[dict[str, Any]]) -> dict[str, Any]:
    """Het voorstel (definitie en voorbeeldsignalen) en de bestaande ontwikkelingen met hun ankers."""
    d = definition["definitie"]

    def bestaande(target: dict[str, Any]) -> dict[str, Any]:
        content = target.get("content") or {}
        item = {"titel": content.get("title"), "veranderingszin": content.get("change_sentence"),
                "object": (content.get("definitie") or {}).get("object"),
                "ankers": [a["tekst"] for a in (content.get("definitie") or {}).get("ankers") or []]}
        return {k: v for k, v in item.items() if v}

    return {
        "voorstel": {"titel": definition["title"], "veranderingszin": definition["change_sentence"], "object": d["object"],
                     "verandering": d["verandering"], "ankers": [a["tekst"] for a in d["ankers"]],
                     "voorbeeldsignalen": [clip(t, 160) for t in seed_titles[:MAX_VOORBEELDEN]]},
        "ontwikkelingen": {t["baseline_id"]: bestaande(t) for t in targets},
    }


def lees_bestaand(answers: dict[str, Any], targets: list[dict[str, Any]]) -> dict[str, Any] | None:
    """De uitkomst: de bestaande ontwikkeling met de hoogste kans als de kans op nieuw onder de drempel blijft, anders nieuw.
    None bij een onleesbaar antwoord.

    `dichtstbij` is de bestaande ontwikkeling met de hoogste kans. Ontbreekt de kans op nieuw, dan is zij 1 min de som
    van de kansen op bestaande ontwikkelingen.
    """
    titles = {t["baseline_id"]: (t.get("content") or {}).get("title") for t in targets}
    gelezen = read_choice(answers.get("bestaand"), set(titles) | {NIEUW})
    if gelezen["label"] is None:
        return None
    kansen = sorted(((label, p) for label, p in gelezen["kansen"].items() if label != NIEUW), key=lambda x: -x[1])[:MAX_KANSEN]
    dichtstbij = {"baseline_id": kansen[0][0], "title": titles[kansen[0][0]], "kans": round(kansen[0][1], 3)} if kansen else None
    bestaande = [p for label, p in gelezen["kansen"].items() if label != NIEUW]
    kans_nieuw = gelezen["kansen"].get(NIEUW, 1 - sum(bestaande) if bestaande else None)
    bekend = dichtstbij is not None and kans_nieuw is not None and kans_nieuw < MIN_KANS
    keuze = dichtstbij["baseline_id"] if bekend else None
    kans = gelezen["kansen"].get(keuze or gelezen["label"])
    return {"uitkomst": "bestaand" if bekend else NIEUW, "baseline_id": keuze,
            "title": titles.get(keuze) if keuze else None, "kans": round(kans, 3) if kans is not None else None,
            "kans_nieuw": round(kans_nieuw, 3) if kans_nieuw is not None else None,
            "kansen": {label: round(p, 3) for label, p in kansen}, "dichtstbij": dichtstbij}


def frozen_voor_run(state: dict[str, Any], questions: dict[str, Any]) -> dict[str, Any]:
    """De bevroren invoer van één toets, in de vorm van de andere plaatsingsruns."""
    return {"schema_version": PROCEDURE, "model": {"model_id": JEV_MODEL_ID, "provider_route": "alpha_decisions"},
            "procedure": {"procedure_key": PROCEDURE, "fixed_instructions": questions["bestaand"]["instructions"], "editable_text": ""},
            "model_input": {"state": state, "questions": questions, "drempel": MIN_KANS}}
