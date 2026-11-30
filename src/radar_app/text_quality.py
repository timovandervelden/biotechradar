"""Genoeg tekst: mag een artikel een signaalkaart krijgen?

Een signaalkaart steunt op de tekst van het artikel. Deze module legt die regel op
één plek vast. De bronvoorraad, de dagelijkse verwerking en het tabblad Database
gebruiken dezelfde uitkomst.

Er is genoeg tekst in vier gevallen:
- De artikeltekst is van de webpagina gehaald (``text_status`` = ``available``).
- De feed bevatte zelf de volledige tekst (``content_fetch_status`` = ``rss_sufficient``).
- De bron is een wetenschappelijke samenvatting uit Europe PMC van minstens ``MIN_TEXT_CHARS`` tekens.
- Er is een samenvatting van minstens ``MIN_TEXT_CHARS`` tekens, en de inname heeft al
  geprobeerd de volledige tekst op te halen (Jina Reader, daarna de gewone webpagina).

Te weinig tekst, of nog geen tekstpoging: geen signaalkaart.

Dit is vaste code, geen AI.
"""

from __future__ import annotations

from typing import Any

from . import source_register


# Zelfde ondergrens als een geslaagde tekstpoging in de inname (own_intake.MIN_EXTRACTED_CHARS).
MIN_TEXT_CHARS = 280
# Bronsoorten waarvan de opgehaalde tekst al de volledige openbare tekst is.
ABSTRACT_SOURCE_TYPES = {"europepmc"}
# De inname heeft de volledige tekst nog niet geprobeerd (grens per run). De volgende run probeert opnieuw.
NO_TEXT_ATTEMPT = {"feed_only"}


def full_text_reason(record: dict[str, Any], content_chars: int | None = None) -> str | None:
    """Geef de reden waarom het artikel genoeg tekst heeft, of None als die ontbreekt.

    ``content_chars`` is de lengte van de opgeslagen tekst. Zonder dit getal telt de module
    zelf de tekens van ``record["content"]``."""
    if not isinstance(record, dict):
        return None
    if record.get("text_status") == "available":
        return "artikeltekst van de webpagina"
    if record.get("content_fetch_status") == "rss_sufficient":
        return "volledige tekst in de feed"
    chars = content_chars if content_chars is not None else len(str(record.get("content") or ""))
    if chars < MIN_TEXT_CHARS:
        return None
    feed = source_register.feed(str(record.get("source_id") or "")) or {}
    if feed.get("type") in ABSTRACT_SOURCE_TYPES:
        return "wetenschappelijke samenvatting"
    if record.get("content_fetch_status") not in NO_TEXT_ATTEMPT:
        return "samenvatting"
    return None


def has_full_text(record: dict[str, Any], content_chars: int | None = None) -> bool:
    return full_text_reason(record, content_chars) is not None
