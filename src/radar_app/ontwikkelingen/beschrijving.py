"""De beschrijving van een ontwikkeling: enkele zinnen uit de signalen met akkoord, met noten naar de signalen.

Dit is een AI-hypothese, geen bronfeit. Iedere zin noemt de signalen waarop zij steunt; een zin zonder bekende
bron valt weg. Tegenbewijs en wat onbekend blijft staan apart. De uitkomst wordt als nieuwe versie van de
ontwikkeling bewaard; de mens kan de tekst aanpassen (herkomst mens) en die versie gaat niet verloren.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable
from uuid import uuid4

import yaml

from ..kaartenset import pad
from ..regio import FOCUS
from ..taalmodel import InputTooLarge, TaalmodelFout, build_frozen, estimated_input_tokens, run_recorded

KAART = yaml.safe_load(pad("beschrijving").read_text(encoding="utf-8"))
BESCHRIJVING_PROCEDURE: str = KAART["procedure"]
# Secties van de beschrijving, in leesvolgorde, uit de kaart. Iedere zin wijst naar de signalen waarop zij steunt.
SECTIES = tuple((sec["id"], sec["kop"]) for sec in KAART["secties"])
MAX_PER_SECTIE = {sec["id"]: int(sec["max_zinnen"]) for sec in KAART["secties"]}
RUN_TABLE = "baseline_synthesis_runs"
MIN_ZINNEN = 2
MAX_ZINNEN = 8
MAX_SIGNALEN = 40
ZIN_MAX = 320

_ZIN = {"zin": "één zin in normaal Nederlands", "signaal_ids": ["ids van de signalen uit de invoer die deze zin dragen"]}
BESCHRIJVING_SCHEMA = {
    "schema_version": BESCHRIJVING_PROCEDURE,
    "type": "object",
    "required": [SECTIES[0][0]],
    **{sleutel: [_ZIN] for sleutel, _kop in SECTIES},
    "tegenbewijs": [{"zin": "één zin over wat de verandering tegenspreekt of nuanceert", "signaal_ids": ["ids"]}],
    "onbekend": ["wat de signalen niet zeggen en voor de lezer wel telt"],
}

BESCHRIJVING_TASK: str = KAART["taak"]
BESCHRIJVING_INSTRUCTIES = " ".join([KAART["inleiding"]] + [f"{sec['id']}: {sec['opdracht']}" for sec in KAART["secties"]] + KAART["regels"])


def _zinnen(items: Any, bekend: set[str], *, limiet: int) -> list[dict[str, Any]]:
    uit: list[dict[str, Any]] = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        zin = str(item.get("zin") or "").strip()
        ids = [str(i) for i in (item.get("signaal_ids") or []) if str(i) in bekend]
        if zin and ids:
            uit.append({"zin": zin[:ZIN_MAX], "signaal_ids": sorted(set(ids))})
        if len(uit) >= limiet:
            break
    return uit


def normalise_beschrijving(output: Any, bekend: set[str]) -> dict[str, Any]:
    """Houd alleen zinnen met een bekende bron, per sectie. Te weinig zinnen in totaal is een ongeldig antwoord.

    `zinnen` blijft de platte lijst (alle secties achter elkaar) voor oudere lezers; `secties` draagt de indeling.
    """
    if not isinstance(output, dict):
        raise TaalmodelFout("Het model gaf geen beschrijving terug.")
    secties = []
    for sleutel, kop in SECTIES:
        items = _zinnen(output.get(sleutel), bekend, limiet=MAX_PER_SECTIE[sleutel])
        if items:
            secties.append({"id": sleutel, "kop": kop, "zinnen": items})
    if not secties and output.get("beschrijving"):
        items = _zinnen(output.get("beschrijving"), bekend, limiet=MAX_ZINNEN)
        if items:
            secties.append({"id": "wat", "kop": SECTIES[0][1], "zinnen": items})
    zinnen = [z for s in secties for z in s["zinnen"]]
    if len(zinnen) < MIN_ZINNEN:
        raise TaalmodelFout(f"De beschrijving heeft minder dan {MIN_ZINNEN} zinnen met een bekende bron.")
    tegen = _zinnen(output.get("tegenbewijs"), bekend, limiet=MAX_ZINNEN)
    onbekend = [str(x).strip()[:ZIN_MAX] for x in (output.get("onbekend") or []) if isinstance(x, str) and str(x).strip()][:6]
    return {"secties": secties, "zinnen": zinnen, "tegenbewijs": tegen, "onbekend": onbekend}


def model_input_voor(ontwikkeling: dict[str, Any], samenvattingen: dict[str, str], feiten: dict[str, Any] | None = None) -> dict[str, Any]:
    """De bevroren invoer: de ontwikkeling, de getelde feiten en haar signalen met akkoord.

    De signalen staan op regio (Nederland, Europa, wereld, onbekend; zie kaarten/regio.yaml), daarbinnen nieuwste eerst.
    Zo vallen bij meer dan `MAX_SIGNALEN` eerst de signalen van buiten Europa weg.
    """
    signalen = [s for s in ontwikkeling.get("signals") or [] if s.get("placement_status") == "akkoord"]
    signalen.sort(key=lambda s: str(s.get("published_at") or ""), reverse=True)
    signalen.sort(key=lambda s: FOCUS.index(s["regio"]) if s.get("regio") in FOCUS else len(FOCUS))
    definitie = ontwikkeling.get("definitie") or {}
    kern = ontwikkeling.get("kern") or {}
    return {
        "ontwikkeling": {"titel": ontwikkeling.get("title"), "veranderingszin": ontwikkeling.get("change_sentence"),
                         "object": definitie.get("object"), "verandering": definitie.get("verandering"),
                         "deelopgave": kern.get("deelopgave_naam") or kern.get("deelopgave"), "onderwerp": kern.get("onderwerp")},
        "feiten": feiten or {},
        "signalen": [{"id": s["signal_card_id"], "titel": s.get("title"), "bron": s.get("publisher"), "datum": s.get("published_at"),
                      "regio": s.get("regio") or "onbekend", "rol": s.get("role"), "passage": s.get("passage"), "samenvatting": samenvattingen.get(s["signal_card_id"])}
                     for s in signalen[:MAX_SIGNALEN]],
    }


def schrijf_beschrijving(store: Any, transport: Callable[[dict[str, Any]], Any] | None, profile: dict[str, Any],
                         ontwikkeling: dict[str, Any], samenvattingen: dict[str, str], feiten: dict[str, Any] | None = None) -> dict[str, Any]:
    """Eén vastgelegde modelaanroep. Geeft de beschrijving als inhoud voor een nieuwe versie."""
    if transport is None:
        raise TaalmodelFout("Het taalmodel is niet ingesteld; de beschrijving kan niet worden geschreven.")
    model_input = model_input_voor(ontwikkeling, samenvattingen, feiten)
    bekend = {s["id"] for s in model_input["signalen"]}
    if len(bekend) < MIN_ZINNEN:
        raise TaalmodelFout("Te weinig signalen met akkoord voor een beschrijving.")
    frozen = build_frozen(profile, procedure_key=BESCHRIJVING_PROCEDURE, instructions=BESCHRIJVING_INSTRUCTIES, task=BESCHRIJVING_TASK,
                          schema=BESCHRIJVING_SCHEMA, model_input=model_input)
    limit = profile.get("max_input_tokens")
    if isinstance(limit, int) and estimated_input_tokens(transport, frozen) > limit:
        raise InputTooLarge(f"De modelinvoer past niet binnen {limit} tokens.")
    run_id = str(uuid4())
    store.start_ai_run(RUN_TABLE, run_id, frozen)
    content, _usage, cost = run_recorded(store, RUN_TABLE, run_id, transport, frozen, lambda parsed: normalise_beschrijving(parsed, bekend),
                                         stored=lambda inhoud: {"beschrijving": inhoud})
    return {**content, "herkomst": "ai", "run_id": run_id, "procedure": BESCHRIJVING_PROCEDURE, "bronnen": sorted(bekend),
            "geschreven_op": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kosten_eur": str(cost) if cost is not None else None}


def menselijke_beschrijving(raw: Any, bekend: set[str]) -> dict[str, Any] | None:
    """Een door de mens aangepaste beschrijving: zinnen met optionele noten. None haalt de beschrijving weg."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, str):
        zinnen = [{"zin": z.strip()[:ZIN_MAX], "signaal_ids": []} for z in raw.split("\n") if z.strip()]
    elif isinstance(raw, dict):
        zinnen = []
        for item in raw.get("zinnen") or []:
            if isinstance(item, dict) and str(item.get("zin") or "").strip():
                zinnen.append({"zin": str(item["zin"]).strip()[:ZIN_MAX], "signaal_ids": sorted({str(i) for i in (item.get("signaal_ids") or []) if str(i) in bekend})})
    else:
        raise ValueError("Stuur de beschrijving als tekst (één zin per regel) of als lijst van zinnen.")
    if not zinnen:
        raise ValueError("De beschrijving mag niet leeg zijn.")
    return {"secties": [{"id": "wat", "kop": SECTIES[0][1], "zinnen": zinnen[:MAX_ZINNEN]}], "zinnen": zinnen[:MAX_ZINNEN], "tegenbewijs": [], "onbekend": [], "herkomst": "mens",
            "geschreven_op": datetime.now(timezone.utc).isoformat(timespec="seconds")}
