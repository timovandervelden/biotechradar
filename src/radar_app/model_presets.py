"""Kant-en-klare modelprofielen voor de duiding, gelezen uit `kaarten/modelprofielen.yaml`.

De code bevat geen profielen. Ieder profiel gaat door dezelfde controle als een handmatig bewaard profiel.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from .kaartenset import KAARTENSET_PATH, pad
from .model_profiles import MODEL_STEP_DEFINITIONS, normalise_model_profile


def load_presets(path: Path = KAARTENSET_PATH) -> dict[str, Any]:
    kaart = yaml.safe_load(pad("modelprofielen", path).read_text(encoding="utf-8"))
    if kaart["stap"] not in MODEL_STEP_DEFINITIONS:
        raise ValueError(f"Modelprofielen: onbekende AI-stap {kaart['stap']!r}.")
    ids = [profiel["id"] for profiel in kaart["profielen"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Modelprofielen: ieder profiel heeft een uniek id.")
    for profiel in kaart["profielen"]:
        normalise_model_profile(profiel["velden"], configuration_version="controle")
    return kaart


def overview(store: Any, path: Path = KAARTENSET_PATH) -> dict[str, Any]:
    """De profielen uit de kaart, met de gemeten tijd per model en provider uit eerdere duidingsruns."""
    kaart = load_presets(path)
    timings = store.duiding_model_timings()
    measured = {(row["model_id"], row["provider_slug"]): row for row in timings}
    tokens = store.duiding_token_usage()
    profiles = []
    for profiel in kaart["profielen"]:
        velden = profiel["velden"]
        profiles.append({
            "id": profiel["id"], "label": profiel["label"], "toelichting": profiel["toelichting"], "ongetest": profiel["ongetest"],
            "model_id": velden["model_id"], "provider_slug": velden["provider_slug"], "payload": velden,
            "gemeten": measured.get((velden["model_id"], velden["provider_slug"])),
            "kosten": costs(velden, tokens),
        })
    return {"status": "ready", "step": kaart["stap"], "uitleg": kaart["uitleg"], "tijd_uitleg": kaart["tijd_uitleg"],
            "kosten_uitleg": kaart["kosten_uitleg"], "tokens": tokens, "profielen": profiles, "model_calls": 0}


def costs(velden: dict[str, Any], tokens: dict[str, Any]) -> dict[str, Any]:
    """Prijs per miljoen tokens en de geschatte kosten per duiding bij het mediane tokengebruik."""
    prices = {"invoer_eur_per_miljoen": velden["input_price_eur_per_million"], "uitvoer_eur_per_miljoen": velden["output_price_eur_per_million"]}
    if not tokens.get("runs"):
        return {**prices, "per_duiding_eur": None}
    eur = (Decimal(tokens["mediaan_invoer"]) * Decimal(velden["input_price_eur_per_million"])
           + Decimal(tokens["mediaan_uitvoer"]) * Decimal(velden["output_price_eur_per_million"])) / Decimal(1_000_000)
    return {**prices, "per_duiding_eur": str(eur.quantize(Decimal("0.000001")))}
