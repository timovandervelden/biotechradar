"""Beschrijving en duiding van een gevolgde ontwikkeling: de AI schrijft ze zelf, zonder knop.
- Bij een nieuwe gevolgde ontwikkeling (na Valideer en volg), en in de dagelijkse run.
- Opnieuw als sinds de vorige beschrijving `NIEUW_VOOR_HERSCHRIJVEN` of meer signalen akkoord kregen, of als de opdracht
  in de kaart (kaarten/beschrijving.yaml) een nieuwe procedure heeft.
- Een beschrijving van een medewerker overschrijft de AI niet. Iedere tekst is een nieuwe versie; de vorige blijft bewaard.
- De duiding (voor de opgave, voor RVO) volgt de beschrijving en de antwoorden van Jev (`duiding_tekst.duiding_nodig`).
"""
from __future__ import annotations

from typing import Any, Callable

from .herkomst import door_mens
from ..storage_core import StorageBudgetError
from .beschrijving import BESCHRIJVING_PROCEDURE
from .duiding_tekst import duiding_nodig

NIEUW_VOOR_HERSCHRIJVEN = 5
MIN_AKKOORD = 2   # minder signalen met akkoord: de beschrijving weigert (beschrijving.MIN_ZINNEN)


def akkoord_ids(view: dict[str, Any]) -> set[str]:
    return {p["signal_card_id"] for p in view.get("signals") or [] if p.get("placement_status") == "akkoord"}


def beschrijving_nodig(view: dict[str, Any]) -> bool:
    """Wel als er nog geen beschrijving is, als de AI-tekst een oudere procedure heeft, of als er genoeg nieuwe signalen met akkoord zijn.
    Nooit over tekst van een medewerker."""
    ids = akkoord_ids(view)
    if len(ids) < MIN_AKKOORD:
        return False
    b = view.get("beschrijving")
    if not b:
        return True
    if door_mens(b):
        return False
    if b.get("procedure") != BESCHRIJVING_PROCEDURE:
        return True
    return len(ids - set(b.get("bronnen") or [])) >= NIEUW_VOOR_HERSCHRIJVEN


def werk_bij(followed: Any, baseline_ids: list[str] | None = None, progress: Callable[..., None] | None = None) -> dict[str, Any]:
    """Schrijf beschrijving en duiding waar dat nodig is. Een fout bij één ontwikkeling stopt de rest niet; een leeg budget wel.
    Na een nieuwe beschrijving leest de duiding de ontwikkeling opnieuw, zodat zij de nieuwe stand verwerkt."""
    if followed.transport is None:
        return {"status": "succeeded", "beschreven": [], "geduid": [], "fouten": [], "model_calls": 0}
    views = [d for d in followed.overview()["followed"] if not d.get("demo") and (baseline_ids is None or d["baseline_id"] in baseline_ids)]
    uit: dict[str, Any] = {"status": "succeeded", "beschreven": [], "geduid": [], "fouten": [], "model_calls": 0}
    for n, view in enumerate(views):
        if progress:
            progress(n, len(views), uit["model_calls"])
        try:
            if beschrijving_nodig(view):
                followed.beschrijf(view["baseline_id"])
                uit["model_calls"] += 1
                uit["beschreven"].append(view["baseline_id"])
                view = followed._view(view["baseline_id"])
            if duiding_nodig(view):
                followed.duid(view["baseline_id"])
                uit["model_calls"] += 1
                uit["geduid"].append(view["baseline_id"])
        except StorageBudgetError:
            raise
        except (RuntimeError, ValueError) as error:
            uit["fouten"].append({"baseline_id": view["baseline_id"], "title": view["title"], "fout": str(error)[:200]})
    return uit
