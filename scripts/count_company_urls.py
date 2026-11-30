"""Tel hoeveel artikelen een bedrijfs-URL bevatten. Alleen lezen.

Vraag: kan een bedrijfsprofiel de website uit het bronartikel halen, zonder zoekdienst?
Zie docs/research/2026-09-29-beoordeling-bedrijfsduiding.md.

Gebruik op de VPS (met de gewone Radar-omgeving geladen):
    python3 scripts/count_company_urls.py [--voorbeelden 10]
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.radar_app.regio import nederlandse_betrokkenheid
from src.radar_app.configuration import ConfigurationError, RadarConfig

URL_PATTERN = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"')\]]+")
DOMAIN_PATTERN = re.compile(r"(?i)\b(?:[a-z0-9-]+\.)+(?:com|nl|eu|bio|io|org|net|health|ai|co|be|de)\b")
# Van slechtst naar best: per uniek bedrijf telt de beste uitkomst over alle artikelen.
RANK = ["geen URL in artikel", "wel URL's, geen van dit bedrijf", "URL van bedrijf in artikeltekst", "artikel staat op eigen site"]
NAME_NOISE = {"b.v.", "bv", "n.v.", "nv", "holding", "holdings", "group", "the", "de", "het", "inc", "ltd", "gmbh"}


def domain(value: str) -> str:
    """Domeinnaam zonder www., in kleine letters."""
    value = value.strip().rstrip(".,;:")
    if not re.match(r"(?i)^https?://", value):
        value = "http://" + value
    host = (urlparse(value).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def domains_in_text(text: str) -> set[str]:
    found = {domain(match) for match in URL_PATTERN.findall(text)}
    found |= {domain(match) for match in DOMAIN_PATTERN.findall(text)}
    return {item for item in found if "." in item}


def name_tokens(name: str) -> list[str]:
    """Kenmerkende woorden van een bedrijfsnaam: minstens vier tekens, zonder rechtsvorm."""
    words = [re.sub(r"[^a-z0-9]", "", word) for word in name.lower().split() if word not in NAME_NOISE]
    return [word for word in words if len(word) >= 4]


def matches(name: str, host: str) -> bool:
    label = re.sub(r"[^a-z0-9]", "", host.rsplit(".", 1)[0])
    tokens = name_tokens(name)
    joined = "".join(tokens)
    return bool(tokens) and (joined in label or tokens[0] in label)


def org_name(org: dict) -> str:
    for key in ("name", "original_name"):
        value = org.get(key)
        if isinstance(value, dict):
            value = value.get("value")
        if isinstance(value, str) and value.strip() and value.strip().upper() != "UNKNOWN":
            return value.strip()
    return ""


def classify(name: str, article_url: str, text: str) -> tuple[str, str]:
    """Geef categorie en gevonden domein voor één Nederlands bedrijf in één artikel."""
    publisher = domain(article_url) if article_url else ""
    if publisher and matches(name, publisher):
        return "artikel staat op eigen site", publisher
    hosts = domains_in_text(text) - {publisher}
    hit = next((host for host in sorted(hosts) if matches(name, host)), "")
    if hit:
        return "URL van bedrijf in artikeltekst", hit
    if hosts:
        return "wel URL's, geen van dit bedrijf", ", ".join(sorted(hosts)[:3])
    return "geen URL in artikel", ""


QUERY_ARTICLES = """
SELECT v.payload->>'url', COALESCE(v.payload->>'content', '')
FROM source_records r JOIN source_record_versions v ON v.version_id = r.current_version_id
"""

QUERY_CARDS = """
SELECT DISTINCT ON (c.source_version_id) c.source_version_id, c.payload, v.payload->>'url',
       COALESCE(v.payload->>'content', '')
FROM signal_card_versions c JOIN source_record_versions v ON v.version_id = c.source_version_id
ORDER BY c.source_version_id, c.version_number DESC
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voorbeelden", type=int, default=5, help="aantal voorbeelden per categorie")
    args = parser.parse_args()
    try:
        config = RadarConfig.from_environment()
    except ConfigurationError as error:
        print(f"Configuratie ontbreekt: {error}")
        return 2
    import psycopg

    with psycopg.connect(config.research_database_url, connect_timeout=5) as db:
        db.execute("SET TRANSACTION READ ONLY")
        articles = db.execute(QUERY_ARTICLES).fetchall()
        cards = db.execute(QUERY_CARDS).fetchall()

    with_url = sum(1 for url, text in articles if domains_in_text(text) - {domain(url or "")})
    print("## Alle artikelen (huidige versie)")
    print(f"- totaal: {len(articles)}")
    print(f"- met minstens één URL of domein in de tekst (niet de uitgever): {with_url}")

    counts: Counter[str] = Counter()
    examples: dict[str, list[str]] = {}
    companies: dict[str, str] = {}
    cards_with_nl = 0
    for _, card, url, text in cards:
        orgs = [org for event in card.get("event_mentions") or [] for org in event.get("organizations") or []
                if isinstance(org, dict) and nederlandse_betrokkenheid(org)]
        names = {org_name(org) for org in orgs} - {""}
        cards_with_nl += bool(names)
        for name in sorted(names):
            category, found = classify(name, url or "", text)
            counts[category] += 1
            examples.setdefault(category, []).append(f"{name} → {found or '-'} ({url})")
            companies[name.lower()] = max(companies.get(name.lower(), RANK[0]), category, key=RANK.index)

    total = sum(counts.values())
    print("\n## Nederlandse bedrijven op signaalkaarten")
    print(f"- signaalkaarten: {len(cards)}, waarvan met Nederlands bedrijf: {cards_with_nl}")
    print(f"- vermeldingen (bedrijf × kaart): {total}")
    for category, count in counts.most_common():
        print(f"  - {category}: {count} ({count / total:.0%})" if total else f"  - {category}: {count}")
    unique = Counter(companies.values())
    found = unique["URL van bedrijf in artikeltekst"] + unique["artikel staat op eigen site"]
    print(f"- unieke bedrijven: {len(companies)}; met eigen URL in minstens één artikel: {found}"
          + (f" ({found / len(companies):.0%})" if companies else ""))
    for category, lines in examples.items():
        print(f"\n### Voorbeelden: {category}")
        for line in lines[: args.voorbeelden]:
            print(f"- {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
