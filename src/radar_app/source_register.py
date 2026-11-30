"""Bronregister: de feeds die de inname ophaalt, met broncategorie, plus geplande bronnen.

Het register bepaalt geen scope. Het maakt bronvariatie zichtbaar: welke soort
bron levert welke artikelen, en welke soort bron ontbreekt.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .kaartenset import pad

REGISTER_PATH = pad("bronnen")
UNKNOWN_CATEGORY = "onbekend"


@lru_cache(maxsize=1)
def load_register(path: str | None = None) -> dict[str, Any]:
    try:
        data = json.loads(Path(path or REGISTER_PATH).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": "UNKNOWN", "provenance": "Bronregister niet leesbaar.", "categories": {}, "feeds": []}
    if not isinstance(data, dict) or not isinstance(data.get("feeds"), list):
        return {"version": "UNKNOWN", "provenance": "Bronregister ongeldig.", "categories": {}, "feeds": []}
    return data


@lru_cache(maxsize=1)
def _feeds_by_id() -> dict[str, dict[str, Any]]:
    feeds: dict[str, dict[str, Any]] = {}
    for item in load_register().get("feeds", []):
        if isinstance(item, dict):
            feeds.setdefault(item.get("id"), item)
    return feeds


def feed(source_id: str) -> dict[str, Any] | None:
    return _feeds_by_id().get(source_id)


def category(source_id: str) -> str:
    item = feed(source_id)
    return str(item.get("category")) if item and item.get("category") else UNKNOWN_CATEGORY


def category_labels() -> dict[str, str]:
    labels = dict(load_register().get("categories") or {})
    labels[UNKNOWN_CATEGORY] = "Onbekende categorie"
    return labels
