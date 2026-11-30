"""Herkomst van een veld van een ontwikkeling: bevestigd door een mens, of een voorstel.

Voorstellen dragen in opgeslagen versies verschillende woorden (ai, voorstel, jev). Alleen "mens" telt als bevestigd.
"""

from __future__ import annotations

from typing import Any, Mapping

MENS = "mens"


def door_mens(veld: Mapping[str, Any] | None) -> bool:
    return bool(veld) and veld.get("herkomst") == MENS
