"""Bronfragmenten: letterlijke tekst uit de bron bij één signaalkaart.

Een lange passage wordt opgeknipt in regels en zinnen; navigatie en menu's vallen weg. Fragment `p3.2`
is het tweede stuk van passage `p3`. Een korte passage houdt haar eigen ID.
"""

from __future__ import annotations

import re
from typing import Any


MAX_FRAGMENTS = 8
MAX_FRAGMENT_CHARS = 600
LONG_PASSAGE_CHARS = 700
MERGE_BELOW_CHARS = 200

_LINK = re.compile(r"\]\(|!\[")
_BOILERPLATE = re.compile(
    r"\b(skip to (main )?content|sign in|log in|register|subscribe|newsletter|cookies?|privacy policy|terms of use|"
    r"all rights reserved|follow us|share this|read more|advertisement|menu|inloggen|abonneer|nieuwsbrief)\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ][0-9A-Za-zÀ-ÖØ-öø-ÿ'’\-]*")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_UNKNOWN_VALUES = {"", "UNKNOWN", "NOT_APPLICABLE", "NONE", "NULL"}
# Woorden die in vrijwel iedere tekst staan; zij zeggen niets over het verband tussen kaart en passage.
_STOP_STEMS = {
    "about", "after", "their", "there", "these", "those", "which", "would", "could", "other", "where", "while",
    "being", "first", "years", "compa", "said ", "with ", "from ", "that ", "this ", "have ", "will ",
    "zijn ", "worde", "omdat", "onder", "tusse", "wordt", "hebbe", "kunne", "deze ", "door ", "voor ",
    "naar ", "maar ", "meer ", "heeft", "volge", "niet ", "hun  ", "zich ",
}


def value_text(value: Any) -> str:
    """De tekst van een brongebonden waarde; leeg bij onbekend."""
    if isinstance(value, dict):
        value = value.get("value", value.get("text"))
    if value is None or isinstance(value, (dict, list)):
        return ""
    text = re.sub(r"\s+", " ", str(value)).strip()
    return "" if text.upper() in _UNKNOWN_VALUES else text


def _refs(value: Any) -> list[str]:
    if isinstance(value, dict):
        refs = value.get("evidence_refs")
        return [str(ref) for ref in refs] if isinstance(refs, list) else []
    return []


def is_navigation(text: str) -> bool:
    """Herken menu's, linklijsten en andere websitetekst zonder inhoud."""
    words = _WORD.findall(text)
    if not words:
        return True
    links = len(_LINK.findall(text))
    if links >= 2 and len(words) < 15 * links:
        return True
    if _BOILERPLATE.search(text) and len(words) < 30:
        return True
    return not re.search(r"[.!?]", text) and len(words) < 8


def _spans(text: str) -> list[tuple[int, int]]:
    """Regels, en lange regels in zinnen, als (begin, eind) in de oorspronkelijke tekst."""
    spans: list[tuple[int, int]] = []
    offset = 0
    for line in text.split("\n"):
        start, end = offset, offset + len(line)
        offset = end + 1
        if not line.strip():
            continue
        if len(line) <= MAX_FRAGMENT_CHARS:
            spans.append((start, end))
            continue
        piece_start = start
        for match in _SENTENCE_END.finditer(line):
            piece_end = start + match.start()
            if piece_end > piece_start:
                spans.append((piece_start, piece_end))
            piece_start = start + match.end()
        if piece_start < end:
            spans.append((piece_start, end))
    return spans


def split_passage(passage_id: str, text: str) -> list[dict[str, Any]]:
    """Knip een passage in fragmenten van hoogstens MAX_FRAGMENT_CHARS tekens. De tekst blijft letterlijk."""
    if not isinstance(text, str) or not text.strip():
        return []
    spans = _spans(text)
    mixed = len(spans) > 1 and any(is_navigation(text[start:end]) for start, end in spans)
    if len(text) <= LONG_PASSAGE_CHARS and not mixed:
        return [{"id": passage_id, "passage_id": passage_id, "tekst": text.strip(), "navigatie": is_navigation(text)}]
    groups: list[tuple[int, int]] = []
    for start, end in spans:
        # Korte, afgebroken regels horen bij elkaar; een regel van 200 tekens of meer is meestal een alinea.
        if groups and groups[-1][1] - groups[-1][0] < MERGE_BELOW_CHARS and end - groups[-1][0] <= MAX_FRAGMENT_CHARS \
                and not is_navigation(text[start:end]) and not is_navigation(text[groups[-1][0]:groups[-1][1]]):
            groups[-1] = (groups[-1][0], end)
        else:
            groups.append((start, end))
    fragments = []
    for number, (start, end) in enumerate(groups, start=1):
        piece = text[start:end].strip()
        if len(piece) > MAX_FRAGMENT_CHARS:
            piece = piece[: MAX_FRAGMENT_CHARS - 1].rstrip() + "…"
        fragments.append({"id": f"{passage_id}.{number}", "passage_id": passage_id, "tekst": piece, "navigatie": is_navigation(piece)})
    return fragments


def _stems(text: str) -> set[str]:
    stems = set()
    for word in _WORD.findall(text.lower()):
        if len(word) >= 4 and not word.isdigit():
            stem = word[:5].ljust(5)
            if stem not in _STOP_STEMS:
                stems.add(stem)
    return stems


def _anchors(card: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Namen en getallen (sterk) en woordstammen (zwak) uit de kaart, om passende fragmenten te vinden."""
    strong: set[str] = set()
    texts: list[str] = [value_text(card.get("title")), value_text(card.get("summary"))]
    texts += [value_text(item.get("text")) for item in card.get("summary_sentences") or [] if isinstance(item, dict)]
    texts += [value_text(item.get("text")) for item in card.get("claims") or [] if isinstance(item, dict)]
    for event in card.get("event_mentions") or []:
        if not isinstance(event, dict):
            continue
        texts.append(value_text(event.get("change")))
        for org in event.get("organizations") or []:
            if isinstance(org, dict):
                name = org.get("original_name") or value_text(org.get("name"))
                if name:
                    strong.add(str(name).lower())
        for key, field in (("products", "name"), ("technologies", "term")):
            for item in event.get(key) or []:
                if isinstance(item, dict) and value_text(item.get(field)):
                    strong.add(value_text(item.get(field)).lower())
    for text in texts:
        strong.update(re.findall(r"\d[\d.,]*", text))
    return {item for item in strong if len(item) >= 2}, set().union(*(_stems(text) for text in texts if text))


def _referenced_passages(card: dict[str, Any]) -> list[str]:
    refs: list[str] = []
    for item in (card.get("summary_sentences") or []) + (card.get("claims") or []):
        if isinstance(item, dict):
            refs += [str(ref) for ref in item.get("evidence_refs") or []]
    for event in card.get("event_mentions") or []:
        if isinstance(event, dict):
            for key in ("change", "statement_status", "direction"):
                refs += _refs(event.get(key))
    return list(dict.fromkeys(refs))


def select_fragments(card: dict[str, Any], limit: int = MAX_FRAGMENTS) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Kies de bronfragmenten die het best bij de kaart passen, in de volgorde van de bron."""
    passages = [item for item in card.get("passages") or [] if isinstance(item, dict) and isinstance(item.get("text"), str)]
    referenced = _referenced_passages(card)
    all_fragments = [fragment for passage in passages for fragment in split_passage(str(passage.get("id")), passage["text"])]
    usable = [fragment for fragment in all_fragments if not fragment["navigatie"]]
    strong, weak = _anchors(card)

    def score(fragment: dict[str, Any]) -> float:
        lowered = fragment["tekst"].lower()
        names = sum(1 for anchor in strong if anchor in lowered)
        overlap = len(weak & _stems(fragment["tekst"]))
        return names * 3 + overlap + (2 if fragment["passage_id"] in referenced else 0)

    order = {fragment["id"]: index for index, fragment in enumerate(all_fragments)}
    ranked = sorted(usable, key=lambda fragment: (-score(fragment), order[fragment["id"]]))
    chosen = sorted(ranked[:limit], key=lambda fragment: order[fragment["id"]])
    coverage = {
        "passages_total": len(passages),
        "fragments_total": len(all_fragments),
        "navigation_removed": len(all_fragments) - len(usable),
        "fragments_sent": len(chosen),
        "fragment_ids_sent": [fragment["id"] for fragment in chosen],
        "fragments_left_out": max(0, len(usable) - len(chosen)),
    }
    return [{"id": fragment["id"], "tekst": fragment["tekst"]} for fragment in chosen], coverage
