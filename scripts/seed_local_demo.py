"""Vul een LOKALE testdatabase met demodata voor het prototype.

Alleen voor ontwikkelen en browsercontrole. Het script weigert een database
die niet op localhost staat. Het gebruikt de 31 echte kaartsamenvattingen uit
`tests/fixtures/briefing_signals_2026-09-24.json` en voegt synthetische
buiten-scope-artikelen toe.

Gebruik:
    RADAR_RESEARCH_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/radar_demo \
        python scripts/seed_local_demo.py --local-demo
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.radar_app.configuration import RadarConfig  # noqa: E402
from src.radar_app.source_inventory import inventory_from_rows  # noqa: E402
from src.radar_app.storage import ResearchStore  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "briefing_signals_2026-09-24.json"

# Synthetische technologie voor de demo. De fixture heeft geen technologievelden; de tab Technologie heeft ze nodig.
DEMO_TECHNOLOGIES = [
    (("precisiefermentatie", "precision-fermented", "ekoscope"), "precisiefermentatie", "TRL 7"),
    (("fermentatieplatform", "fermentatie trekt", "proteot"), "fermentatie", "TRL 5"),
    (("microbial protein", "microbieel"), "microbieel eiwit", "TRL 4"),
    (("hybride", "plantaardig", "eiwitsector"), "plantaardig eiwit", "UNKNOWN"),
    (("by-products", "vezelingrediënten", "wei onder druk"), "reststroomverwerking", "TRL 6"),
    (("food startups", "financiering verkregen"), "voedselinnovatie", "UNKNOWN"),
]


def demo_technologies(title: str) -> list[dict]:
    lowered = title.lower()
    return [{"term": term, "trl": trl} for words, term, trl in DEMO_TECHNOLOGIES if any(word in lowered for word in words)]


DEMO_CONTENT_TYPES = [
    ("policy_regulation", ("kabinet", "eu-", " eu ", "actieplan", "beleid", "strategie", "biotech act", "health claim", "coalitie", "overhandigt", "maatregelen")),
    ("company_news", ("funding", "bags", "financiering", "ontwikkelt", "revives", "bieding", "startups", "investeerders", "sector bouwt", "opschaling", "wei onder druk")),
    ("research_statistics", ("research", "review", "correctie", "correction", "onderzoeksproject", "framework", "sciencedaily")),
    ("analysis_opinion", ("narratief", "visie", "column", "leiderschap", "een blik")),
]


def demo_source_assessment(title: str) -> dict:
    """Demo: soort nieuws op trefwoord in de titel. Op de VPS komt dit uit de extractie."""
    text = f" {str(title).lower()} "
    types = [kind for kind, terms in DEMO_CONTENT_TYPES if any(term in text for term in terms)] or ["other"]
    document = "policy_document" if types[0] == "policy_regulation" else "news_article"
    return {"document_type": {"value": document, "evidence_refs": ["p1"]}, "content_types": [{"type": t, "evidence_refs": ["p1"]} for t in types],
            "original_sources": [], "demo": True}


def main() -> int:
    if "--local-demo" not in sys.argv:
        print("Gebruik --local-demo om te bevestigen dat dit een lokale testdatabase is.")
        return 2
    config = RadarConfig.from_environment()
    host = urlsplit(config.research_database_url).hostname
    if host not in {"127.0.0.1", "localhost"}:
        print(f"Geweigerd: database-host {host!r} is niet lokaal.")
        return 2
    store = ResearchStore(config)
    store.initialize()
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))

    rows = []
    for index, item in enumerate(fixture):
        card = item["card"]
        source = card.get("source", {})
        source_id, raw_id, item_id = (source.get("record_key") or f"demo:{index}:x").split(":")[:3]
        rows.append({
            "source_id": source_id, "raw_id": raw_id, "item_id": item_id, "url": source.get("url"), "title": card.get("title"),
            "published_at": source.get("published_at"), "clean_content": card.get("title") + ". " + " ".join(
                e.get("change", "") for e in card.get("event_mentions", [])),
            "scope_status": "in_scope" if index % 4 else "borderline", "scope_reason": "demo: scope",
        })
    feeds = [("foodnavigator_demo", "https://www.foodnavigator.com/demo/"), ("greenqueen_demo", "https://www.greenqueen.com.hk/demo/"),
             ("agfundernews_demo", "https://agfundernews.com/demo/")]
    for index in range(45):
        feed, base = feeds[index % 3]
        rows.append({
            "source_id": feed, "raw_id": str(9000 + index), "item_id": str(index), "url": f"{base}artikel-{index}",
            "title": f"Demo-artikel {index} buiten de afbakening", "published_at": f"2026-0{7 + index % 3}-{10 + index % 18:02d}T09:00:00+00:00",
            "clean_content": "Algemeen nieuws zonder biotechrelatie." if index % 5 else None,
            "scope_status": "out_of_scope" if index % 4 else "unknown", "scope_reason": "demo: buiten biotech",
        })
    inventory = inventory_from_rows(rows)
    saved = store.save_source_inventory(inventory)
    print("Inventaris:", {k: saved.get(k) for k in ("run_id", "new_versions", "unchanged_versions") if k in saved})

    latest = store.get_latest_source_inventory()
    versions = {item["record_key"]: item["version_id"] for item in latest["records"]}
    with store._connect() as connection, connection.cursor() as cursor:
        for item in fixture:
            card = dict(item["card"])
            technologies = demo_technologies(card.get("title", ""))
            card["event_mentions"] = [{**event, "technologies": event.get("technologies") or technologies}
                                      for event in card.get("event_mentions", [])]
            key = card.get("source", {}).get("record_key")
            version_id = versions.get(key)
            if not version_id:
                continue
            card.setdefault("summary", {"value": " ".join(e.get("change", "") for e in card.get("event_mentions", [])) or card["title"]})
            card.setdefault("source_version_id", version_id)
            card.setdefault("passages", [{"id": "p1", "text": card["title"], "source_version_id": version_id}])
            card.setdefault("claims", [{"claim_id": "claim-1", "text": card["title"], "claim_type": "source_fact", "evidence_refs": ["p1"]}])
            card.setdefault("source_assessment", demo_source_assessment(card["title"]))
            cursor.execute("SELECT 1 FROM signal_card_versions WHERE signal_card_id = %s", (card["signal_card_id"],))
            if cursor.fetchone():
                continue
            run_id = str(uuid4())
            fingerprint = f"demo-{card['signal_card_id']}"
            cursor.execute(
                """INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload)
                   VALUES (%s, %s, %s, 'succeeded', '{"demo": true}'::jsonb, %s::jsonb)""",
                (run_id, version_id, fingerprint, json.dumps(card, ensure_ascii=False)),
            )
            cursor.execute(
                """INSERT INTO signal_card_versions(signal_card_id, run_id, source_version_id, extraction_fingerprint, version_number, payload)
                   VALUES (%s, %s, %s, %s, 1, %s::jsonb)""",
                (card["signal_card_id"], run_id, version_id, fingerprint, json.dumps(card, ensure_ascii=False)),
            )
            # Zoals de echte kaartopslag: eventvermeldingen en canonieke events. "Zelfde gebeurtenis als..." heeft ze nodig.
            store._persist_entity_projection_cursor(cursor, card)
    print("Signaalkaarten:", len(fixture))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
