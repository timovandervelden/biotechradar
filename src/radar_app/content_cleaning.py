"""Letterlijke kopie van V3 `src/content_cleaning.py` (biotech-radarv3, commit fb786e1).

De inname schoont hiermee artikeltekst op met dezelfde uitkomst als V3.
"""

# Oorspronkelijke V3-toelichting:
# Content cleaning helpers for evidence extraction.

from __future__ import annotations

import html
import re

SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", flags=re.IGNORECASE | re.DOTALL)
TAG_RE = re.compile(r"<[^>]+>")
URL_RE = re.compile(r"https?://\S+|www\.\S+")
IMAGE_META_RE = re.compile(r"\b[\w/-]+\.(?:jpg|jpeg|png|gif|webp)(?:\?\S+)?\b", flags=re.IGNORECASE)
CAPTION_RE = re.compile(r"(photo by|image credit|caption:|wp-caption-text)", flags=re.IGNORECASE)
RSS_BOILERPLATE_RE = re.compile(
    r"(appeared first on|read more at|continue reading at|source:\s|originally published at)",
    flags=re.IGNORECASE,
)
HTML_ENTITY_SPACE_RE = re.compile(r"\s+")


def clean_content(raw_content: str | None) -> str:
    text = raw_content or ""
    text = html.unescape(text)
    text = SCRIPT_STYLE_RE.sub(" ", text)
    text = re.sub(r"<img\b[^>]*>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<figure\b[^>]*>.*?</figure>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = TAG_RE.sub(" ", text)
    text = URL_RE.sub(" ", text)
    text = IMAGE_META_RE.sub(" ", text)
    text = re.sub(r"\b(?:width|height)=['\"]?\d+['\"]?", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:class|style|src|srcset|alt)=['\"].*?['\"]", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"&[a-z]+;", " ", text, flags=re.IGNORECASE)

    lines = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = re.sub(r"^©\s+[A-Za-z0-9 .&'()-]{1,80}?\s+(?=[A-Z][a-z])", "", line).strip()
        lowered = line.lower()
        if RSS_BOILERPLATE_RE.search(lowered):
            continue
        if CAPTION_RE.search(lowered):
            continue
        if lowered.startswith("de/media/") or lowered.startswith("com/"):
            continue
        lines.append(line)

    cleaned = " ".join(lines)
    cleaned = re.sub(r"\b(?:rss|feedburner|newsletter)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(?:click here|read more)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = HTML_ENTITY_SPACE_RE.sub(" ", cleaned)
    return cleaned.strip()
