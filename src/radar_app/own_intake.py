"""Inname: de radar haalt alle actieve feeds uit het bronregister zelf op.

Het bronregister is ``bronnen`` uit de kaartenset. Ieder artikel krijgt de scope
van de vaste regels (``scope_engine``). De artikelen gaan daarna, ontdubbeld,
naar de bronvoorraad.

Ophalen is geen AI-stap en start geen modelaanroep. Een nieuwe bron start ook
geen signaalkaart; dat blijft de bestaande dagelijkse verwerking.
"""

from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import os
import re
import socket
import xml.etree.ElementTree as ElementTree
import zipfile
from dataclasses import dataclass
from io import BytesIO
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from . import content_cleaning, scope_engine, source_register
from .content_extraction import ContentExtractor
from .kaartenset import ROOT


SUPPORTED_TYPES = {"rss", "europepmc", "tweedekamer"}
USER_AGENT = "RVO-Biotech-Radar/5 (onderzoeksprototype; +https://github.com/example/radar)"
MAX_RESPONSE_BYTES = 5_000_000
TIMEOUT_SECONDS = 20
DEFAULT_LOOKBACK_DAYS = 30
MAX_ITEMS_PER_FEED = 100
# Zoals V3 (`run_pipeline._drain_content`): alle nieuwe RSS-artikelen krijgen een tekstpoging.
# Deze grens is alleen een vangnet; artikelen erboven komen in de volgende run aan de beurt.
MAX_RSS_EXTRACTIONS_PER_RUN = 500
# V3 `enrich_content.RETRYABLE_STATUSES`: na een van deze uitkomsten volgt later een nieuwe poging.
RETRYABLE_STATUSES = ("provider_error", "fetch_failed", "too_thin", "not_html")
RESCORE_STATUSES = ("borderline", "needs_enrichment")  # twijfel: alleen deze artikelen worden opnieuw beoordeeld
RSS_ACCEPT = "application/rss+xml, application/atom+xml, application/xml, text/xml"
# V3 liet feedparser zelf ophalen, met deze User-Agent. Zelfde kop: sites die V3 toelieten, laten V5 ook toe.
FEED_USER_AGENT = "feedparser/6.0.12 +https://github.com/kurtmckee/feedparser/"
# Volledige tekst van Kamerstukken (PDF of Word). Eigen limiet, zodat RSS-verrijking er niet onder lijdt.
MAX_DOCUMENT_TEXTS_PER_RUN = 40
MAX_DOCUMENT_PAGES = 40
MAX_DOCUMENT_CHARS = 40_000
# Zelfde grenzen als de V3-verrijking: korte RSS-tekst is een aanloop, geen artikel.
MIN_RSS_CHARS = 800
MIN_EXTRACTED_CHARS = 280


class OwnIntakeError(RuntimeError):
    """Een feed kon niet worden opgehaald of gelezen."""


def enabled(environ: dict[str, str] | None = None) -> bool:
    """Standaard aan; zet RADAR_OWN_INTAKE_ENABLED=0 om de eigen inname uit te zetten."""
    values = os.environ if environ is None else environ
    return str(values.get("RADAR_OWN_INTAKE_ENABLED", "1")).strip().lower() not in {"0", "false", "nee", "uit", "off"}


# ---------------------------------------------------------------- register

def own_feeds(register: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Feeds die de inname ophaalt: aan, niet alleen gepland, een bekend type en een id."""
    data = register if register is not None else source_register.load_register()
    feeds = []
    for item in data.get("feeds", []):
        if not isinstance(item, dict) or not item.get("enabled") or item.get("status") == "gepland":
            continue
        if item.get("type") not in SUPPORTED_TYPES or not item.get("id"):
            continue
        feeds.append(item)
    return feeds


# ---------------------------------------------------------------- ophalen

@dataclass(frozen=True)
class FetchResult:
    body: bytes
    final_url: str
    http_status: int


Fetcher = Callable[[str, str], FetchResult]


def _public_host(url: str) -> bool:
    """Alleen http(s) naar een publiek adres. Beschermt tegen verzoeken naar het interne netwerk."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return False
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or None)}
    except (OSError, UnicodeError):
        return False
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global:
            return False
    return bool(addresses)


def http_fetch(url: str, accept: str) -> FetchResult:
    if not _public_host(url):
        raise OwnIntakeError("Adres is geen publiek http(s)-adres.")
    request = Request(url, headers={"User-Agent": FEED_USER_AGENT if accept == RSS_ACCEPT else USER_AGENT, "Accept": accept})
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            final_url = response.geturl()
            status = response.status
    except HTTPError as error:
        try:
            detail = " ".join(error.read(400).decode("utf-8", "replace").split())
        except Exception:  # noqa: BLE001 - de statuscode is genoeg als de foutpagina niet leesbaar is
            detail = ""
        raise OwnIntakeError(f"HTTP {error.code}" + (f": {detail[:200]}" if detail else "")) from error
    except (URLError, TimeoutError, OSError) as error:
        raise OwnIntakeError(f"Niet bereikbaar: {getattr(error, 'reason', error)}") from error
    if len(body) > MAX_RESPONSE_BYTES:
        raise OwnIntakeError("Antwoord is groter dan 5 MB.")
    if final_url != url and not _public_host(final_url):
        raise OwnIntakeError("Doorverwijzing naar een niet-publiek adres.")
    return FetchResult(body, final_url, status)


# ---------------------------------------------------------------- tekst

_SCRIPT_STYLE = re.compile(r"<(script|style|nav|footer|header|aside|form|svg|noscript)\b[^>]*>.*?</\1>", re.I | re.S)
_BOILERPLATE = re.compile(r"appeared first on|read more at|continue reading at|source:\s|originally published at", re.I)


def clean_text(value: str | None) -> str:
    """HTML naar platte tekst. Volgt de V3-schoonmaak (content_cleaning/content_extraction)."""
    text = html.unescape(value or "")
    text = _SCRIPT_STYLE.sub(" ", text)
    text = re.sub(r"<figure\b[^>]*>.*?</figure>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<img\b[^>]*>", " ", text, flags=re.I)
    text = re.sub(r"<(?:br|/p|/div|/li|/h\d)\b[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    lines = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if line and not _BOILERPLATE.search(line):
            lines.append(line)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def _decode(body: bytes) -> str:
    return body.decode("utf-8", errors="replace")


def _iso(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        parsed = None
    if parsed is None:
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


# ---------------------------------------------------------------- adapters

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _child_text(node, *names: str) -> str:
    for child in node:
        if _local(child.tag) in names:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def entry_content(entry: dict[str, Any]) -> str:
    """V3 `ingest.entry_content`: eerst de samenvatting, dan de inhoud."""
    if entry.get("summary"):
        return entry["summary"]
    content = entry.get("content") or []
    if content and isinstance(content, list):
        first = content[0] or {}
        return first.get("value", "")
    return ""


def parse_rss(body: bytes) -> list[dict[str, Any]]:
    """RSS en Atom via feedparser, zoals V3 (`ingest.ingest_source`). Een artikel is bron plus URL."""
    try:
        import feedparser
    except ImportError as error:
        raise OwnIntakeError("feedparser ontbreekt: installeer requirements-new-pipeline.txt.") from error
    parsed = feedparser.parse(body)
    entries = list(parsed.get("entries") or [])
    if not entries and parsed.get("bozo"):
        raise OwnIntakeError(f"Feed niet leesbaar: {type(parsed.get('bozo_exception')).__name__}")
    articles = []
    for entry in entries:
        url = entry.get("link") or entry.get("id") or ""
        title = (entry.get("title") or "").strip()
        if not url or not title:
            continue
        raw = entry_content(entry)
        articles.append({
            "external_id": url,
            "url": url,
            "title": title,
            # Zoals V3: raw_items.content is de ruwe feedtekst, clean_content de opgeschoonde versie (normalize).
            "content": raw,
            "clean_content": content_cleaning.clean_content(raw) or None,
            "published_at": _iso(entry.get("published") or entry.get("updated")),
            "extraction_method": "rss_feed",
            "enrichable": True,
        })
    return articles


def europepmc_url(feed: dict[str, Any], since: date, today: date) -> str:
    query = f"({feed['query']}) AND FIRST_PDATE:[{since.isoformat()} TO {today.isoformat()}]"
    return ("https://www.ebi.ac.uk/europepmc/webservices/rest/search?format=json&resultType=core"
            f"&pageSize={MAX_ITEMS_PER_FEED}&query={quote(query)}")


def parse_europepmc(body: bytes) -> tuple[list[dict[str, Any]], int]:
    try:
        payload = json.loads(_decode(body))
        results = payload["resultList"]["result"]
        hits = int(payload.get("hitCount") or len(results))
    except (ValueError, KeyError, TypeError) as error:
        raise OwnIntakeError("Europe PMC gaf geen leesbaar antwoord.") from error
    articles = []
    for item in results:
        if not isinstance(item, dict) or not item.get("title") or not item.get("id"):
            continue
        source, identifier = str(item.get("source") or "MED"), str(item["id"])
        if source == "MED" and item.get("pmid"):
            # Zelfde adres als de V3-feeds van PubMed, zodat de ontdubbeling hetzelfde artikel herkent.
            url = f"https://pubmed.ncbi.nlm.nih.gov/{item['pmid']}/"
        else:
            url = f"https://europepmc.org/article/{source}/{identifier}"
        abstract = clean_text(item.get("abstractText"))
        articles.append({
            "external_id": f"{source}:{identifier}",
            "url": url,
            "title": clean_text(item["title"]),
            "content": abstract or None,
            "clean_content": abstract or None,
            "published_at": _iso(item.get("firstPublicationDate")),
            "extraction_method": "europepmc_abstract",
            "enrichable": False,
        })
    return articles, hits


def tweedekamer_urls(feed: dict[str, Any], since: date) -> list[str]:
    """Eén vraag per zoekterm. Een filter met alle termen tegelijk kan de knooppuntlimiet van OData overschrijden."""
    terms = [str(term).replace("'", "''").lower() for term in feed.get("terms", []) if str(term).strip()]
    if not terms:
        raise OwnIntakeError("Feed heeft geen zoektermen.")
    urls = []
    for term in terms:
        odata_filter = (f"Verwijderd eq false and Datum ge {since.isoformat()}T00:00:00Z and "
                        f"(contains(tolower(Onderwerp),'{term}') or contains(tolower(Titel),'{term}'))")
        urls.append("https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0/Document"
                    f"?$filter={quote(odata_filter)}&$orderby=Datum%20desc&$top={MAX_ITEMS_PER_FEED}")
    return urls


def parse_tweedekamer(body: bytes) -> list[dict[str, Any]]:
    try:
        results = json.loads(_decode(body))["value"]
    except (ValueError, KeyError, TypeError) as error:
        raise OwnIntakeError("De Tweede Kamer gaf geen leesbaar antwoord.") from error
    articles = []
    for item in results:
        if not isinstance(item, dict) or not item.get("Id"):
            continue
        # Titel is meestal de naam van het dossier (bijvoorbeeld "Eiwittransitie"); Onderwerp beschrijft dit document.
        subject = clean_text(item.get("Onderwerp"))
        dossier = clean_text(item.get("Titel"))
        title = subject or dossier
        if not title:
            continue
        number = str(item.get("DocumentNummer") or "").strip()
        url = (f"https://www.tweedekamer.nl/kamerstukken/detail?id={quote(number)}&did={quote(number)}" if number
               else f"https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0/Document({item['Id']})/resource")
        parts = [part for part in (clean_text(item.get("Soort")), f"Dossier: {dossier}" if dossier and dossier != title else "") if part]
        articles.append({
            "external_id": str(item["Id"]),
            "url": url,
            "title": title,
            # Alleen de metadata van het document; de volledige tekst staat in een los bestand.
            "content": ". ".join(parts) or None,
            "clean_content": None,
            "published_at": _iso(item.get("Datum")),
            "extraction_method": "tweedekamer_odata_metadata",
            # De volledige tekst staat in een los bestand (meestal PDF); de inname haalt die op bij een relevant document.
            "resource_url": f"https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0/Document({item['Id']})/resource",
            "enrichable": True,
        })
    return articles


# ---------------------------------------------------------------- documenttekst (Tweede Kamer)

def _paragraphs_from_lines(text: str) -> str:
    """PDF-tekst komt per regel. Voeg regels samen tot alinea's, gescheiden door een lege regel."""
    paragraphs, current = [], []
    for raw in text.replace("\r", "\n").split("\n"):
        line = " ".join(raw.split())
        if not line:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        if current and re.search(r"[.!?:;]$", current[-1]) and re.match(r"[A-Z0-9\u2022\-–(]", line):
            paragraphs.append(" ".join(current))
            current = []
        if current and current[-1].endswith("-") and re.match(r"[a-z]", line):
            current[-1] = current[-1][:-1] + line  # afgebroken woord
        else:
            current.append(line)
    if current:
        paragraphs.append(" ".join(current))
    return "\n\n".join(paragraphs)


def _limit_text(text: str) -> tuple[str, bool]:
    if len(text) <= MAX_DOCUMENT_CHARS:
        return text, False
    cut = text.rfind("\n\n", 0, MAX_DOCUMENT_CHARS)
    return text[:cut if cut > MAX_DOCUMENT_CHARS // 2 else MAX_DOCUMENT_CHARS].rstrip(), True


def _pdf_text(body: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise OwnIntakeError("PDF-lezer ontbreekt: installeer requirements-new-pipeline.txt (pypdf).") from error
    except BaseException as error:  # noqa: BLE001 - een kapotte optionele afhankelijkheid mag de inname niet stoppen
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        raise OwnIntakeError(f"PDF-lezer kon niet starten: {type(error).__name__}") from error
    try:
        reader = PdfReader(BytesIO(body))
        if reader.is_encrypted:
            reader.decrypt("")
        pages = [page.extract_text() or "" for page in reader.pages[:MAX_DOCUMENT_PAGES]]
    except Exception as error:  # noqa: BLE001 - pypdf kent veel fouttypes
        raise OwnIntakeError(f"PDF niet leesbaar: {type(error).__name__}") from error
    return _paragraphs_from_lines("\n\n".join(pages))


def _docx_text(body: bytes) -> str:
    try:
        with zipfile.ZipFile(BytesIO(body)) as archive:
            xml_text = archive.read("word/document.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError) as error:
        raise OwnIntakeError("Word-bestand niet leesbaar.") from error
    xml_text = re.sub(r"</w:p>", "\n\n", xml_text)
    xml_text = re.sub(r"<w:(?:br|tab)\b[^>]*/>", " ", xml_text)
    text = html.unescape(re.sub(r"<[^>]+>", "", xml_text))
    return "\n\n".join(" ".join(part.split()) for part in text.split("\n\n") if part.strip())


def extract_document_text(body: bytes) -> tuple[str, str, bool]:
    """Tekst uit een Kamerstuk. Geeft tekst, methode en of de tekst is ingekort."""
    if body[:5] == b"%PDF-":
        text, method = _pdf_text(body), "tweedekamer_pdf_pypdf"
    elif body[:2] == b"PK":
        text, method = _docx_text(body), "tweedekamer_docx_xml"
    else:
        raise OwnIntakeError("Onbekend bestandstype: alleen PDF en Word (docx) worden gelezen.")
    text, truncated = _limit_text(text)
    return text, method, truncated


# ---------------------------------------------------------------- scope en record

def article_key(feed_id: str, external_id: str) -> str:
    return f"{feed_id}:{hashlib.sha256(external_id.encode('utf-8')).hexdigest()[:24]}"


def text_hash(article: dict[str, Any]) -> str:
    """Feedtekst plus de herbeoordelingssleutel van de scope: alleen als die verandert, wordt een ongewijzigd artikel
    opnieuw beoordeeld. Een nieuwe regelversie zonder nieuwe sleutel geldt alleen voor nieuwe en gewijzigde artikelen."""
    material = json.dumps([article.get("title"), article.get("content"), article.get("url"), scope_engine.rescore_key()], ensure_ascii=False)
    return "sha256:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def score(article: dict[str, Any], feed: dict[str, Any], *, enriched: bool) -> dict[str, Any]:
    row = {
        "title": article.get("title"), "content": article.get("content"), "clean_content": article.get("clean_content"),
        "source_id": feed["id"], "source_name": feed.get("name"), "url": article.get("url"),
    }
    return scope_engine.evaluate_document(row, enriched=enriched)


def inventory_row(article: dict[str, Any]) -> dict[str, Any]:
    """Zet een opgeslagen artikel om naar de rijvorm van `source_inventory._normalise_row`."""
    scope = article["scope"]
    extraction = article.get("extraction") or {}
    return {
        "id": "v5-" + article["article_key"].split(":", 1)[1],
        "source_id": article["source_id"],
        "url": article.get("url"),
        "title": article.get("title"),
        "content": article.get("content"),
        "clean_content": article.get("clean_content"),
        "published_at": article.get("published_at"),
        "fetched_at": article.get("first_fetched_at"),
        "item_id": None,
        "source_family": article["source_id"],
        "item_status": "v5_intake",
        "scope_status": scope.get("scope_status"),
        "scope_reason": scope.get("reason"),
        "scope_details": json.dumps(scope, ensure_ascii=False),
        "scope_routes_hit": json.dumps(scope.get("scope_routes_hit") or []),
        "scope_domain": scope.get("domain"),
        "scope_config_version": scope.get("config_version"),
        "content_fetch_status": extraction.get("status") or "UNKNOWN",
        "content_fetched_at": article.get("last_fetched_at"),
        "content_extraction_method": extraction.get("method") or "UNKNOWN",
        "content_extraction_provider": "v5_own_intake",
        "content_extraction_final_url": extraction.get("final_url"),
        "content_extraction_http_status": extraction.get("http_status"),
        "content_extraction_error": extraction.get("error"),
    }


# ---------------------------------------------------------------- samenvoegen in de bronvoorraad

_TRACKING_PARAMS = re.compile(r"^(utm_\w+|fbclid|gclid|mc_cid|mc_eid|ref|source)$", re.IGNORECASE)


def url_key(url: str | None) -> str | None:
    """Vergelijkingssleutel voor een URL. De query blijft staan (zonder trackingparameters):
    bij de Tweede Kamer bepaalt ?id= welk document het is."""
    parts = urlsplit(str(url or "").strip())
    if not parts.hostname:
        return None
    host = parts.hostname.lower().removeprefix("www.")
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING_PARAMS.match(k)))
    return f"{host}{parts.path.rstrip('/')}".lower() + (f"?{query}" if query else "")


def title_key(host: str | None, title: str | None) -> str | None:
    words = re.sub(r"[^\w]+", " ", str(title or "").lower()).strip()
    return f"{host}|{words}" if words and host else None


def record_key_for(article: dict[str, Any]) -> str:
    """Sleutel van een V5-artikel in de bronvoorraad (zelfde vorm als `_normalise_row`)."""
    return f"{article['source_id']}:v5-{article['article_key'].split(':', 1)[1]}:no-item"


def own_inventory(observed_at: str | None = None) -> dict[str, Any]:
    """Lege inventaris van de eigen inname; `merge_into_inventory` vult hem met de artikelen."""
    return {
        "observed_at": observed_at or datetime.now(timezone.utc).isoformat(),
        "source": {"kind": "postgresql_own_intake", "source_kind": "v5_own_intake", "database_id": "v5-own-intake",
                   "database_path": "PostgreSQL own_intake_articles", "read_only": True, "schema": "own_intake_articles"},
        "population_count": 0,
        "scope_counts": {"in_scope": 0, "out_of_scope": 0, "borderline": 0, "unknown": 0},
        "text_counts": {"available": 0, "limited": 0, "missing": 0},
        "processing_counts": {"not_started": 0},
        "scope_config": {"status": "known", "version": scope_engine.config_version(), "provenance": f"{scope_engine.CONFIG_PATH.relative_to(ROOT).as_posix()} (kopie van V3)"},
        "records": [],
    }


def merge_into_inventory(inventory: dict[str, Any], articles: list[dict[str, Any]],
                         existing: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Voeg V5-artikelen toe aan een inventaris. Bij een dubbel artikel blijft de eerdere versie staan.

    `existing` zijn artikelen die al in de bronvoorraad (PostgreSQL) staan.
    Eigen eerdere versies van dezelfde V5-artikelen tellen niet als dubbel."""
    from .source_inventory import _normalise_row

    if not articles:
        return inventory
    records = list(inventory.get("records") or [])
    own_keys = {record_key_for(article) for article in articles}
    known = records + [item for item in (existing or []) if item.get("record_key") not in own_keys]
    seen_urls = {key for key in (url_key(r.get("url")) for r in known) if key}
    # Titel en host: alleen dubbel als het eerdere artikel uit een andere bron komt. Binnen één bron is de eigen id leidend.
    seen_titles = {key: r.get("source_id") for key, r in ((title_key((url_key(r.get("url")) or "").split("/")[0], r.get("title")), r)
                                                          for r in known) if key}
    added, duplicates = [], 0
    for article in sorted(articles, key=lambda a: (str(a.get("first_fetched_at") or ""), a["article_key"])):
        u_key = url_key(article.get("url"))
        t_key = title_key((u_key or "").split("/")[0], article.get("title"))
        if (u_key and u_key in seen_urls) or (t_key and t_key in seen_titles and seen_titles[t_key] != article["source_id"]):
            duplicates += 1
            continue
        seen_urls.update({u_key} if u_key else set())
        if t_key:
            seen_titles.setdefault(t_key, article["source_id"])
        added.append(_normalise_row(inventory_row(article)))
    counts = {"in_scope": 0, "out_of_scope": 0, "borderline": 0, "unknown": 0}
    text_counts = {"available": 0, "limited": 0, "missing": 0}
    merged = records + added
    for record in merged:
        counts[record["scope_status"]] = counts.get(record["scope_status"], 0) + 1
        text_counts[record["text_status"]] = text_counts.get(record["text_status"], 0) + 1
    return {
        **inventory,
        "records": merged,
        "population_count": len(merged),
        "scope_counts": counts,
        "text_counts": text_counts,
        "processing_counts": {"not_started": len(merged)},
        "own_intake": {
            "articles": len(articles),
            "added": len(added),
            "duplicates_skipped": duplicates,
            "scope_config_version": scope_engine.config_version(),
        },
    }


# ---------------------------------------------------------------- uitvoering

def default_extractor(environ: dict[str, str] | None = None) -> ContentExtractor:
    """Zelfde instellingen als V3 `enrich_content._extractor`: Jina Reader tenzij anders ingesteld."""
    values = os.environ if environ is None else environ

    def number(name: str, default: int) -> int:
        try:
            return int(values.get(name, str(default)))
        except ValueError:
            return default

    return ContentExtractor(
        provider=str(values.get("CONTENT_EXTRACTOR_PROVIDER", "jina")).strip().lower(),
        api_key=values.get("JINA_API_KEY") or None,
        min_rss_chars=MIN_RSS_CHARS,
        min_extracted_chars=MIN_EXTRACTED_CHARS,
        timeout=number("CONTENT_EXTRACTOR_TIMEOUT_SECONDS", 20),
        max_response_bytes=number("CONTENT_EXTRACTOR_MAX_RESPONSE_BYTES", 4_000_000),
    )

class OwnIntake:
    """Haal de actieve feeds op, bepaal de scope en sla de artikelen op. Geen modelaanroep."""

    def __init__(self, store: Any, fetcher: Fetcher | None = None, *, register_loader=None, today=None,
                 lookback_days: int = DEFAULT_LOOKBACK_DAYS,
                 max_document_texts: int = MAX_DOCUMENT_TEXTS_PER_RUN, max_rss_extractions: int = MAX_RSS_EXTRACTIONS_PER_RUN,
                 extractor: ContentExtractor | None = None):
        self.store = store
        self.fetcher = fetcher or http_fetch
        self.register_loader = register_loader or source_register.load_register
        self.today = today or (lambda: datetime.now(timezone.utc).date())
        self.lookback_days = lookback_days
        self.max_document_texts = max_document_texts
        self.max_rss_extractions = max_rss_extractions
        self.extractor = extractor or default_extractor()

    def feeds(self) -> list[dict[str, Any]]:
        return own_feeds(self.register_loader())

    def status(self) -> dict[str, Any]:
        runs = self.store.list_own_intake_runs(10)
        return {
            "feeds": [{key: feed.get(key) for key in ("id", "name", "category", "type", "status", "language", "geo")} for feed in self.feeds()],
            "runs": runs,
            "articles": self.store.count_own_intake_articles(),
            "scope_config_version": scope_engine.config_version(),
            "model_calls": 0,
        }

    def rescore(self, days: int, *, apply: bool) -> dict[str, Any]:
        """Pas de huidige scoperegels toe op opgeslagen twijfel-artikelen van de laatste `days` dagen (publicatiedatum).
        Alleen artikelen die nu binnen scope vallen, krijgen bij `apply` hun nieuwe scope. Twee keer draaien vindt niets meer."""
        if not 1 <= int(days) <= 366:
            raise ValueError("Kies 1 tot 366 dagen.")
        cutoff = (self.today() - timedelta(days=int(days))).isoformat()
        feeds = {feed["id"]: feed for feed in self.feeds()}
        found = []
        for article in self.store.list_own_intake_articles():
            published = str(article.get("published_at") or "")[:10]
            if not published or published < cutoff or (article.get("scope") or {}).get("scope_status") not in RESCORE_STATUSES:
                continue
            scope = score(article, feeds.get(article["source_id"], {"id": article["source_id"]}), enriched=True)
            if scope["scope_status"] == "in_scope":
                found.append({"article_key": article["article_key"], "source_id": article["source_id"], "title": article.get("title"),
                              "published_at": published, "from": article["scope"]["scope_status"], "route": scope.get("winning_route"),
                              "scope": scope})
        if apply and found:
            self.store.update_own_intake_scopes({item["article_key"]: item["scope"] for item in found})
        return {"status": "applied" if apply else "counted", "days": int(days), "scope_config_version": scope_engine.config_version(),
                "count": len(found), "articles": [{k: v for k, v in item.items() if k != "scope"} for item in found], "model_calls": 0}

    def _fetch_feed(self, feed: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        today = self.today()
        since = today - timedelta(days=self.lookback_days)
        kind = feed["type"]
        errors: list[str] = []
        if kind == "rss":
            result = self.fetcher(feed["url"], RSS_ACCEPT)
            articles, hits = parse_rss(result.body), None
        elif kind == "europepmc":
            result = self.fetcher(europepmc_url(feed, since, today), "application/json")
            articles, hits = parse_europepmc(result.body)
        else:
            result, articles, seen = None, [], set()
            for url in tweedekamer_urls(feed, since):
                try:
                    answer = self.fetcher(url, "application/json")
                    found = parse_tweedekamer(answer.body)
                except OwnIntakeError as error:
                    errors.append(str(error))
                    continue
                result = answer
                for article in found:
                    if article["external_id"] not in seen:
                        seen.add(article["external_id"])
                        articles.append(article)
            if result is None:
                raise OwnIntakeError(errors[0] if errors else "De Tweede Kamer gaf geen antwoord.")
            articles.sort(key=lambda a: a.get("published_at") or "", reverse=True)
            hits = None
        articles = articles[:MAX_ITEMS_PER_FEED]
        meta = {"http_status": result.http_status, "items": len(articles)}
        if errors:
            meta["warning"] = f"{len(errors)} zoekvragen mislukt: {errors[0][:150]}"
        if hits is not None and hits > len(articles):
            meta["truncated"] = f"{hits} treffers, {len(articles)} opgehaald"
        return articles, meta

    def _document_text(self, article: dict[str, Any]) -> dict[str, Any]:
        """Volledige tekst van een Kamerstuk uit het bronbestand (PDF of Word)."""
        try:
            result = self.fetcher(article["resource_url"],
                                  "application/pdf, application/vnd.openxmlformats-officedocument.wordprocessingml.document;q=0.9, */*;q=0.1")
            text, method, truncated = extract_document_text(result.body)
        except OwnIntakeError as error:
            return {"status": "failed", "method": "tweedekamer_resource", "error": str(error)[:300]}
        info = {"method": method, "final_url": result.final_url, "http_status": result.http_status}
        if len(text) < MIN_EXTRACTED_CHARS:
            return {"status": "too_short", **info, "error": "Geen leesbare tekst (mogelijk een gescande PDF)."}
        article["clean_content"] = text
        return {"status": "extracted", **info, **({"truncated": f"ingekort tot {MAX_DOCUMENT_CHARS} tekens"} if truncated else {})}

    def _extract_rss(self, article: dict[str, Any]) -> dict[str, Any]:
        """V3 `enrich_content.run_pending`: Jina Reader, daarna de gewone webpagina. Alleen bij korte of afgekapte tekst."""
        existing = content_cleaning.clean_content(article.get("clean_content") or article.get("content") or "")
        result = self.extractor.extract(str(article["url"]), rss_text=existing)
        if result.text and len(result.text) > len(existing):
            article["clean_content"] = result.text
        return {"status": result.status, "method": result.method, "provider": result.provider, "fetched_at": result.fetched_at,
                "final_url": result.final_url, "http_status": result.http_status, "error": result.error}

    def _rss_step(self, article: dict[str, Any], feed: dict[str, Any], budget: dict[str, int], entry: dict[str, Any], *,
                  retry: bool) -> dict[str, Any]:
        """V3-volgorde: tekstpoging vóór de scope, dan scope. Tweede poging alleen bij 'verrijking nodig' en een tijdelijke fout."""
        if budget["rss"] <= 0:
            article["scope"] = score(article, feed, enriched=False)
            article["text_hash"] += ":wacht"  # nog geen tekstpoging: volgende run opnieuw, als nieuw artikel
            return {"status": "feed_only", "method": "rss_feed", "error": "Tekstpoging uitgesteld: grens per run bereikt."}
        budget["rss"] -= 1
        extraction = self._extract_rss(article)
        entry["enriched"] += extraction["status"] == "extracted"
        article["scope"] = score(article, feed, enriched=retry)
        if not retry and article["scope"]["scope_status"] == "needs_enrichment" and extraction["status"] in RETRYABLE_STATUSES:
            article["text_hash"] += ":opnieuw"
        return extraction

    def _document_step(self, article: dict[str, Any], feed: dict[str, Any], budget: dict[str, int], entry: dict[str, Any]) -> dict[str, Any]:
        """Europe PMC (alleen samenvatting) en Kamerstukken (tekst uit het bronbestand)."""
        extraction = {"status": "feed_only", "method": article["extraction_method"]}
        first = score(article, feed, enriched=not article["enrichable"])
        short = len(article.get("content") or "") < MIN_RSS_CHARS
        wants_text = article["enrichable"] and article.get("url") and (
            first["scope_status"] == "needs_enrichment" or (short and first["scope_status"] in {"in_scope", "borderline"}))
        if wants_text and budget["document"] > 0:
            budget["document"] -= 1
            extraction = self._document_text(article)
            entry["enriched"] += extraction["status"] == "extracted"
        elif wants_text:
            extraction = {**extraction, "error": "Verrijking overgeslagen: limiet per run bereikt."}
        # Tekst nog niet binnen (limiet, of documentbestand tijdelijk niet op te halen): volgende run opnieuw.
        if wants_text and extraction["status"] in {"feed_only", "failed"}:
            article["text_hash"] += ":opnieuw"
        # Tweede ronde zoals in V3: na verrijking is 'verrijking nodig' twijfel.
        article["scope"] = score(article, feed, enriched=True) if article["enrichable"] else first
        return extraction

    def run(self, trigger: str = "manual", progress: Callable[..., None] | None = None) -> dict[str, Any]:
        feeds = self.feeds()
        run_id = self.store.start_own_intake_run(trigger)
        feed_results, totals = [], {"fetched": 0, "new": 0, "updated": 0, "unchanged": 0, "enriched": 0, "in_scope": 0}
        budget = {"rss": self.max_rss_extractions, "document": self.max_document_texts}
        try:
            for index, feed in enumerate(feeds):
                entry = {"source_id": feed["id"], "name": feed.get("name"), "type": feed["type"], "status": "succeeded",
                         "fetched": 0, "new": 0, "updated": 0, "unchanged": 0, "enriched": 0, "in_scope": 0}
                try:
                    articles, meta = self._fetch_feed(feed)
                    entry.update(meta)
                    keys = [article_key(feed["id"], a["external_id"]) for a in articles]
                    known = self.store.own_intake_hashes(keys)
                    to_store = []
                    for key, article in zip(keys, articles):
                        article["article_key"] = key
                        article["text_hash"] = text_hash(article)
                        if known.get(key) == article["text_hash"]:
                            entry["unchanged"] += 1
                            continue
                        if article.get("resource_url") or not article["enrichable"]:
                            extraction = self._document_step(article, feed, budget, entry)
                        else:
                            extraction = self._rss_step(article, feed, budget, entry, retry=str(known.get(key) or "").endswith(":opnieuw"))
                        article["extraction"] = extraction
                        entry["in_scope"] += article["scope"]["scope_status"] == "in_scope"
                        to_store.append(article)
                    saved = self.store.save_own_intake_articles(run_id, feed["id"], to_store)
                    entry["new"] += saved["new"]
                    entry["updated"] += saved["updated"]
                    entry["fetched"] = len(articles)
                except OwnIntakeError as error:
                    entry.update(status="failed", error=str(error)[:300])
                feed_results.append(entry)
                for key in totals:
                    totals[key] += entry.get(key, 0)
                if progress:
                    progress(index + 1, len(feeds), sum(1 for f in feed_results if f["status"] == "failed"))
        except Exception as error:
            self.store.finish_own_intake_run(run_id, "failed", feed_results, totals, str(error)[:500])
            raise
        failed = sum(1 for f in feed_results if f["status"] == "failed")
        status = "succeeded" if not failed else ("failed" if failed == len(feed_results) else "partial")
        if not feeds:
            status = "nothing_to_do"
        self.store.finish_own_intake_run(run_id, status, feed_results, totals, None)
        return {"run_id": run_id, "status": status, "feeds": feed_results, "totals": totals, "model_calls": 0}
