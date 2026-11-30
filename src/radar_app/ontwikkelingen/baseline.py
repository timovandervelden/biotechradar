"""Baseline-ontwikkelingen, tijdlijn en vereistentoets.

Een baseline-ontwikkeling bundelt een of meer kandidaatontwikkelingen onder
één hoog-over verandering. Een baseline is een menselijk oordeel zodra iemand
haar accepteert; een AI-voorstel of demo-baseline blijft gelabeld als zodanig.

De vereistentoets is deterministisch. Zij toetst aan de architectuurregel:
één duurzame, verifieerbare statusverandering kan een ontwikkeling dragen; een
herhaalde waarneming vraagt vergelijkbare signalen uit meer bronnen over tijd, in één richting.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from ..regio import regio


HERHAALD_MIN_SIGNALS = 3
HERHAALD_MIN_SOURCES = 2
HERHAALD_MIN_SPAN_DAYS = 30
REALIZED_STATUSES = {"realized", "gerealiseerd", "completed", "operational", "launched", "approved"}


# Voorbeeldbaselines, duidelijk gemarkeerd als demo. Zij tonen de werking van de pagina
# totdat echte baselines zijn vastgesteld.
DEMO_BASELINES = [
    {"slug": "precisiefermentatie-zuivel", "title": "Precisiefermentatie van zuiveleiwitten schaalt op",
     "change_sentence": "Bedrijven bouwen productiecapaciteit voor zuiveleiwitten via precisiefermentatie en zoeken toelating in Europa.",
     "kind": "trend"},
    {"slug": "microbieel-eiwit", "title": "Microbieel en biomassa-eiwit komt richting markt",
     "change_sentence": "Producenten van biomassa- en microbieel eiwit verplaatsen zich van onderzoek naar eerste productie en verkoop.",
     "kind": "trend"},
    {"slug": "kweekvlees-toelating", "title": "Kweekvlees wacht op toelating en opschaling",
     "change_sentence": "Kweekvleesbedrijven dienen toelatingsaanvragen in en bouwen pilotcapaciteit, terwijl toelating en schaal onzeker blijven.",
     "kind": "ontwikkeling"},
    {"slug": "financiering-alternatief-eiwit", "title": "Financiering van alternatief eiwit verschuift",
     "change_sentence": "Investeringen in alternatieve eiwitten concentreren zich op minder, grotere rondes en op fermentatie.",
     "kind": "trend"},
    {"slug": "reststromen-upcycling", "title": "Reststromen worden grondstof voor voedsel",
     "change_sentence": "Bedrijven zetten reststromen uit de voedselindustrie om in ingrediënten via fermentatie of upcycling.",
     "kind": "ontwikkeling"},
    {"slug": "regelgeving-novel-food", "title": "Toelatingsroute voor nieuwe voedingsmiddelen wordt knelpunt",
     "change_sentence": "Toelating als nieuw voedingsmiddel bepaalt het tempo waarin biotechproducten de Europese markt bereiken.",
     "kind": "ontwikkeling"},
    {"slug": "plantaardig-prijspariteit", "title": "Plantaardige alternatieven naderen prijspariteit",
     "change_sentence": "Retailers en producenten verlagen prijzen van plantaardige alternatieven tot het niveau van dierlijke producten.",
     "kind": "trend"},
]


def _date(value: Any) -> date | None:
    if isinstance(value, dict):
        value = value.get("value")
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _host(url: Any) -> str:
    if not isinstance(url, str) or "//" not in url:
        return "onbekend"
    return re.sub(r"^www\.", "", url.split("/")[2])


def _text(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("value")
    return value.strip() if isinstance(value, str) and value.strip().upper() != "UNKNOWN" else ""


def card_summary(card_id: str, card: dict[str, Any]) -> dict[str, Any]:
    """Titel, datum, bron, regio en eventkenmerken van één signaalkaart."""
    source = card.get("source") if isinstance(card.get("source"), dict) else {}
    events = [e for e in card.get("event_mentions", []) or [] if isinstance(e, dict)]
    published = _date(source.get("published_at"))
    return {
        "title": _text(card.get("title")) or _text(source.get("title")) or card_id,
        "published_at": published.isoformat() if published else None,
        "url": source.get("url") if isinstance(source.get("url"), str) else None,
        "publisher": _host(source.get("url")),
        "regio": regio(card)["scope"],
        "statuses": sorted({_text(e.get("statement_status")) for e in events} - {""}),
        "directions": sorted({_text(e.get("direction")) for e in events} - {""}),
    }


def requirement_check(points: list[dict[str, Any]], content: dict[str, Any] | None = None) -> dict[str, Any]:
    """Toets of de onderbouwing een ontwikkeling draagt: een gerealiseerde of blijvende verandering, of een herhaalde waarneming."""
    content = content or {}
    supporting = [p for p in points if p.get("role") in {None, "supporting", "nuancing"}]
    contradicting = [p for p in points if p.get("role") == "contradicting"]
    dated = sorted(date.fromisoformat(p["published_at"]) for p in supporting if p.get("published_at"))
    publishers = {p["publisher"] for p in supporting if p.get("publisher") != "onbekend"}
    span = (dated[-1] - dated[0]).days if len(dated) >= 2 else 0
    realized = [p for p in supporting if set(s.lower() for s in p.get("statuses", [])) & REALIZED_STATUSES]
    directions = {d.lower() for p in supporting for d in p.get("directions", [])}
    lasting = _text(content.get("lasting_status_change"))
    checks = [
        {"id": "signalen", "label": f"Minstens {HERHAALD_MIN_SIGNALS} steunende signalen", "value": len(supporting), "passed": len(supporting) >= HERHAALD_MIN_SIGNALS},
        {"id": "bronnen", "label": f"Minstens {HERHAALD_MIN_SOURCES} verschillende bronnen", "value": len(publishers), "passed": len(publishers) >= HERHAALD_MIN_SOURCES},
        {"id": "tijdspanne", "label": f"Waarnemingen over minstens {HERHAALD_MIN_SPAN_DAYS} dagen", "value": span, "passed": span >= HERHAALD_MIN_SPAN_DAYS},
        {"id": "richting", "label": "Eén richting in de steunende signalen", "value": sorted(directions) or ["onbekend"], "passed": len(directions) == 1},
        {"id": "gerealiseerd", "label": "Minstens één gerealiseerde verandering", "value": len(realized), "passed": bool(realized)},
        {"id": "blijvend", "label": "Blijvende statusverandering benoemd", "value": lasting or "UNKNOWN", "passed": bool(lasting)},
    ]
    passed = {c["id"]: c["passed"] for c in checks}
    if passed["gerealiseerd"] or passed["blijvend"]:
        verdict, reason = "ontwikkeling", "Minstens één verifieerbare, gerealiseerde of blijvende verandering."
    elif passed["signalen"] and passed["bronnen"] and passed["tijdspanne"] and passed["richting"]:
        verdict, reason = "ontwikkeling", "Vergelijkbare waarnemingen uit meer bronnen over tijd, in één richting."
    else:
        verdict, reason = "onvoldoende_dekking", "Nog geen gerealiseerde verandering en te weinig herhaalde waarnemingen."
    return {
        "verdict": verdict,
        "reason": reason,
        "checks": checks,
        "contradicting_signals": len(contradicting),
        "first_published": dated[0].isoformat() if dated else None,
        "last_published": dated[-1].isoformat() if dated else None,
        "rule": "Deterministische toets. Geen modeloordeel. Aankondiging bewijst geen realisatie; meerdere publicaties bewijzen geen onafhankelijke herhaling.",
    }


def period_summary(points: list[dict[str, Any]], since: date | None) -> dict[str, Any]:
    """Tel wat binnen een periode is bijgekomen, per maand en sinds een datum."""
    by_month: dict[str, dict[str, int]] = {}
    for point in points:
        if not point.get("published_at"):
            continue
        month = point["published_at"][:7]
        bucket = by_month.setdefault(month, {"total": 0, "supporting": 0, "contradicting": 0, "nuancing": 0, "other": 0})
        bucket["total"] += 1
        role = point.get("role")
        bucket[role if role in {"supporting", "contradicting", "nuancing"} else "other"] += 1
    new = [p for p in points if since and p.get("published_at") and date.fromisoformat(p["published_at"]) >= since]
    return {
        "by_month": [{"month": month, **counts} for month, counts in sorted(by_month.items())],
        "since": since.isoformat() if since else None,
        "new_since": len(new),
        "new_signal_ids": [p["signal_card_id"] for p in new],
        "new_contradicting": sum(1 for p in new if p.get("role") == "contradicting"),
    }


def demo_baselines() -> list[dict[str, Any]]:
    """De demo-baselines, zonder signalen."""
    return [{
        "baseline_id": f"baseline:demo:{spec['slug']}",
        "content": {
            "title": spec["title"], "change_sentence": spec["change_sentence"], "kind": spec["kind"],
            "member_development_keys": [],
            "rationale": "Demo-baseline voor de werking van de pagina.",
            "demo": True,
        },
    } for spec in DEMO_BASELINES]


def seed_demo(store: Any) -> dict[str, Any]:
    existing = {b["baseline_id"] for b in store.list_baselines()}
    created = []
    for item in demo_baselines():
        if item["baseline_id"] in existing:
            continue
        created.append(store.save_baseline(item["baseline_id"], item["content"], status="accepted", origin="demo",
                                           changed_by="demo-seed", reason="Demo-baseline; vervang door echte baseline."))
    return {"status": "stored", "created": created, "model_calls": 0}
