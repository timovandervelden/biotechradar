"""Contracttests voor de inname en de overgenomen V3-scoperegels."""

from __future__ import annotations

import hashlib
import json
import tempfile
import os
import threading
import time
import unittest
import zipfile
from io import BytesIO
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app import own_intake, scope_engine
from src.radar_app.content_extraction import ContentExtractor
from src.radar_app.own_intake import (
    FetchResult,
    OwnIntake,
    OwnIntakeError,
    article_key,
    europepmc_url,
    own_inventory,
    record_key_for,
    merge_into_inventory,
    parse_europepmc,
    parse_rss,
    parse_tweedekamer,
    extract_document_text,
    tweedekamer_urls,
    url_key,
)
from src.radar_app.source_inventory import inventory_from_rows


FIXTURES = Path(__file__).parent / "fixtures"
ARTICLE_URL = "https://www.greenqueen.com.hk/meatable-pilot-plant/"
LONG_ARTICLE = (
    "<html><body><nav>Menu</nav><article><p>The Dutch company Meatable opens a pilot plant for cultivated meat in Leiden.</p>"
    + "<p>The plant scales cell-cultivated pork production and raises capacity for food retail partners in the Netherlands.</p>" * 4
    + "</article><footer>Cookies</footer></body></html>"
)

RSS = f"""<?xml version="1.0"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Green Queen</title>
<item><title>Meatable opens cultivated meat pilot plant</title><link>{ARTICLE_URL}</link>
<guid>gq-1</guid><pubDate>Mon, 28 Sep 2026 08:00:00 +0000</pubDate>
<description><![CDATA[<p>Cultivated meat company Meatable opens a pilot plant.</p>]]></description></item>
<item><title>Five recipes for autumn soup</title><link>https://www.greenqueen.com.hk/soup/</link>
<guid>gq-2</guid><pubDate>Sun, 27 Sep 2026 08:00:00 +0000</pubDate><description>Warm soup for cold days.</description></item>
</channel></rss>""".encode("utf-8")

ATOM = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Atom</title>
<entry><title>Precision fermentation start-up raises seed round</title><id>tag:atom,1</id>
<link rel="alternate" href="https://example.test/atom-1"/><updated>2026-09-20T10:00:00Z</updated>
<summary type="html">&lt;b&gt;Precision fermentation&lt;/b&gt; for dairy protein.</summary></entry></feed>"""

EUROPEPMC = json.dumps({
    "hitCount": 250,
    "resultList": {"result": [
        {"id": "40000001", "source": "MED", "pmid": "40000001", "title": "Mycoprotein from side streams for meat analogues",
         "abstractText": "<h4>Aim</h4>Mycoprotein produced by biomass fermentation is evaluated as a food protein.",
         "firstPublicationDate": "2026-09-15"},
        {"id": "PPR123", "source": "PPR", "title": "Microbial protein yield in Wageningen pilot",
         "abstractText": "Single-cell protein for food at Wageningen University.", "firstPublicationDate": "2026-09-18"},
    ]},
}).encode("utf-8")

TWEEDEKAMER = json.dumps({"value": [
    {"Id": "a1b2c3d4-0000-0000-0000-000000000001", "Soort": "Brief regering", "DocumentNummer": "2026D40001",
     "Titel": "Eiwitstrategie", "Onderwerp": "Kamerbrief over de voortgang van de eiwittransitie en de Biotech Booster",
     "Datum": "2026-09-22T00:00:00+02:00"},
]}).encode("utf-8")


def make_pdf(lines: list[str]) -> bytes:
    """Kleine, geldige PDF met één pagina tekst (Helvetica)."""
    escaped = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
    stream = "BT /F1 11 Tf 14 TL 72 760 Td " + " ".join(f"({line}) Tj T*" for line in escaped) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out.encode("latin-1")))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out.encode("latin-1"))
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def make_docx(paragraphs: list[str]) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    return buffer.getvalue()


KAMERBRIEF_LINES = [
    "Geachte voorzitter,",
    "Met deze brief informeer ik uw Kamer over de voortgang van de Nationale Eiwitstrategie.",
    "Het kabinet steunt de opschaling van precisiefermentatie en biomassafermentatie in Nederland. Via de",
    "Biotech Booster en het Groeifonds investeert het kabinet in proeffabrieken voor nieuwe eiwitten.",
    "Bedrijven melden dat de toelating als novel food bij EFSA lang duurt. Dat remt investeringen.",
    "De minister van Landbouw, Visserij, Voedselzekerheid en Natuur",
]
KAMERBRIEF_PDF = make_pdf(KAMERBRIEF_LINES)


JINA_TEXT = ("The Dutch company Meatable opens a pilot plant for cultivated meat in Leiden. "
             + "The plant scales cell-cultivated pork production for food retail partners in the Netherlands. " * 4)
PAGES = {ARTICLE_URL: LONG_ARTICLE}
JINA_PAGES = {ARTICLE_URL: JINA_TEXT}
EXTRACT_CALLS: list[str] = []
JINA_DOWN: set[str] = set()


class FakeResponse:
    def __init__(self, body: bytes, url: str, content_type: str):
        self._body, self.url, self.status, self.encoding = body, url, 200, "utf-8"
        self.headers = {"content-type": content_type}

    def read(self, size: int = -1) -> bytes:
        return self._body if size is None or size < 0 else self._body[:size]


def fake_opener(request, timeout=None):
    """Nep-internet voor de V3-extractor: Jina Reader en gewone webpagina's."""
    url = request.full_url
    EXTRACT_CALLS.append(url)
    if url.startswith("https://r.jina.ai/"):
        target = url[len("https://r.jina.ai/"):]
        if target in JINA_PAGES and target not in JINA_DOWN:
            return FakeResponse(json.dumps({"data": {"content": JINA_PAGES[target], "url": target}}).encode("utf-8"), url, "application/json")
        raise HTTPError(url, 503, "niet beschikbaar", {}, None)
    if url in PAGES:
        return FakeResponse(PAGES[url].encode("utf-8"), url, "text/html; charset=utf-8")
    raise HTTPError(url, 404, "niet gevonden", {}, None)


def fake_extractor(environ=None) -> ContentExtractor:
    return ContentExtractor(provider="jina", opener=fake_opener, resolve_host=lambda host, port: [(2, 1, 6, "", ("93.184.216.34", port))],
                            min_rss_chars=own_intake.MIN_RSS_CHARS, min_extracted_chars=own_intake.MIN_EXTRACTED_CHARS)


REAL_DEFAULT_EXTRACTOR = own_intake.default_extractor
_EXTRACTOR_PATCH = patch.object(own_intake, "default_extractor", fake_extractor)


def setUpModule():
    _EXTRACTOR_PATCH.start()


def tearDownModule():
    _EXTRACTOR_PATCH.stop()


def fake_fetcher(calls: list[str], fail: set[str] | None = None):
    def fetch(url: str, accept: str) -> FetchResult:
        calls.append(url)
        if url.startswith("https://www.ebi.ac.uk/"):
            return FetchResult(EUROPEPMC, url, 200)
        if url.startswith("https://gegevensmagazijn.tweedekamer.nl/") and url.endswith("/resource"):
            return FetchResult(KAMERBRIEF_PDF, url, 200)
        if url.startswith("https://gegevensmagazijn.tweedekamer.nl/"):
            return FetchResult(TWEEDEKAMER, url, 200)
        if url == "https://www.greenqueen.com.hk/feed/":
            return FetchResult(RSS, url, 200)
        if url == ARTICLE_URL:
            return FetchResult(LONG_ARTICLE.encode("utf-8"), url, 200)
        if fail is None or url in fail:
            raise OwnIntakeError("HTTP 404")
        return FetchResult(b"<rss><channel></channel></rss>", url, 200)
    return fetch


class MemoryStore:
    """Minimale opslag voor de uitvoering zonder PostgreSQL."""

    def __init__(self):
        self.articles: dict[str, dict] = {}
        self.runs: list[dict] = []

    def start_own_intake_run(self, trigger):
        self.runs.append({"run_id": f"run-{len(self.runs) + 1}", "trigger": trigger, "status": "running"})
        return self.runs[-1]["run_id"]

    def finish_own_intake_run(self, run_id, status, feeds, totals, error):
        self.runs[-1].update(status=status, feeds=feeds, totals=totals, error=error)

    def own_intake_hashes(self, keys):
        return {key: self.articles[key]["text_hash"] for key in keys if key in self.articles}

    def save_own_intake_articles(self, run_id, source_id, articles):
        counts = {"new": 0, "updated": 0}
        for article in articles:
            counts["updated" if article["article_key"] in self.articles else "new"] += 1
            self.articles[article["article_key"]] = {**article, "source_id": source_id, "first_fetched_at": "2026-09-29T06:00:00+00:00"}
        return counts


REGISTER = {"feeds": [
    {"id": "v5_green_queen", "name": "Green Queen", "category": "vakmedia", "type": "rss", "url": "https://www.greenqueen.com.hk/feed/",
     "status": "test", "enabled": True},
    {"id": "v5_europepmc_food_biotech", "name": "Europe PMC", "category": "wetenschap", "type": "europepmc", "query": "mycoprotein",
     "status": "test", "enabled": True},
    {"id": "v5_tweedekamer_eiwit_biotech", "name": "Tweede Kamer", "category": "beleid", "type": "tweedekamer", "terms": ["eiwit"],
     "status": "test", "enabled": True},
    {"id": "v5_broken", "name": "Kapot", "category": "vakmedia", "type": "rss", "url": "https://broken.test/feed", "status": "test",
     "enabled": True},
    {"id": "foodnavigator", "name": "Gepauzeerd", "type": "rss", "url": "https://paused.test/feed", "status": "paused", "enabled": False},
    {"id": "v5_planned", "name": "Gepland", "type": "rss", "url": "https://planned.test", "status": "gepland", "enabled": False},
]}


def stock_inventory(extra_rows: list[dict] | None = None) -> dict:
    """Bronvoorraad met één artikel dat er al stond voordat de eigen inname het ophaalde."""
    rows = [{
        "id": 1, "source_id": "pubmed_precision_fermentation", "url": "https://pubmed.ncbi.nlm.nih.gov/40000001/?utm_source=rss",
        "title": "Mycoprotein from side streams for meat analogues", "content": "Abstract.", "clean_content": None,
        "published_at": "2026-09-15T00:00:00+00:00", "fetched_at": "2026-09-16T00:00:00+00:00", "item_id": 1,
        "source_family": "pubmed", "item_status": "scored", "scope_status": "in_scope", "scope_reason": "in_scope via route",
        "scope_details": None, "scope_routes_hit": "[]", "scope_domain": "biotech_food",
    }, *(extra_rows or [])]
    return inventory_from_rows(rows, observed_at="2026-09-29T06:00:00+00:00")


V5_CATEGORIES = {"biotech_regulation", "groen_wit_tech", "groen_anker", "verwerking", "markt_acceptatie", "biosecurity"}
V5_ROUTES = {"nl_tech_plus_anchor", "tech_plus_verwerking", "groen_wit_tech_plus_verwerking", "markt_acceptatie_kernterm",
             "markt_acceptatie_tech", "markt_acceptatie_groen_wit_tech", "biosecurity_tech"}


class ScopeEngineParityTest(unittest.TestCase):
    def test_same_outcome_as_v3_engine_for_all_recorded_cases(self):
        fixture = json.loads((FIXTURES / "scope_parity_v3.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(fixture["cases"]), 30)
        for case in fixture["cases"]:
            given = case["input"]
            result = scope_engine.evaluate_document({**given, "clean_content": ""}, enriched=given["enriched"])
            for key in ("category_hits", "category_term_hits"):  # V5-categorieën (versie 1.1 en 1.2) bestaan niet in V3
                for name in V5_CATEGORIES:
                    result[key].pop(name, None)
            result["scope_routes_hit"] = [route for route in result["scope_routes_hit"] if route not in V5_ROUTES]  # V5-regels (versie 1.3)
            with self.subTest(title=given["title"], enriched=given["enriched"]):
                for key, expected in case["expected"].items():
                    self.assertEqual(result[key], expected, key)

    def test_rules_are_v3_plus_policy_route_with_provenance(self):
        config = scope_engine.load_scope_config()
        self.assertEqual(config["provenance"]["commit"], "fb786e1")
        self.assertEqual(len(config["routes"]), 21)
        self.assertEqual(scope_engine.thresholds(), {"scope_in": 0.5, "enrich_floor": 0.4, "borderline_floor": 0.3})
        self.assertEqual(scope_engine.config_version(), "biotech_food-1.3@v3-fb786e1")

    def test_policy_source_about_biotech_is_in_scope(self):
        row = {"title": "Biotechnologies: Commission publishes call for evidence on genetically modified organisms", "content": "",
               "source_id": "v5_dg_sante_food"}
        result = scope_engine.evaluate_document(row)
        self.assertEqual(result["scope_status"], "in_scope")
        self.assertEqual(result["winning_route"], "policy_source_biotech")

    def test_same_text_from_non_policy_source_keeps_v3_outcome(self):
        row = {"title": "Biotechnologies: Commission publishes call for evidence on genetically modified organisms", "content": "",
               "source_id": "foodnavigator"}
        self.assertNotEqual(scope_engine.evaluate_document(row)["winning_route"], "policy_source_biotech")

    def test_text_hash_stays_equal_after_new_scope_rules(self):
        """Een ongewijzigd artikel krijgt geen nieuwe versie (en geen nieuwe signaalkaart) door nieuwe scoperegels."""
        article = {"title": "Titel", "content": "Tekst", "url": "https://example.org/a"}
        material = json.dumps(["Titel", "Tekst", "https://example.org/a", "biotech_food-1.0@v3-fb786e1"], ensure_ascii=False)
        self.assertEqual(own_intake.text_hash(article), "sha256:" + hashlib.sha256(material.encode("utf-8")).hexdigest())

    def test_policy_source_without_biotech_stays_out(self):
        row = {"title": "Multi-country outbreak of Salmonella linked to noodle products", "content": "", "source_id": "v5_efsa_press"}
        self.assertNotEqual(scope_engine.evaluate_document(row)["scope_status"], "in_scope")

    def test_second_pass_after_enrichment_turns_needs_enrichment_into_borderline(self):
        row = {"title": "New biomanufacturing platform", "content": "A company expands biomanufacturing.", "clean_content": ""}
        self.assertEqual(scope_engine.evaluate_document(row)["scope_status"], "needs_enrichment")
        self.assertEqual(scope_engine.evaluate_document(row, enriched=True)["scope_status"], "borderline")

    def test_source_exclusion_reads_source_metadata(self):
        row = {"title": "Precision fermentation company opens food ingredient plant", "content": "", "source_id": "rvo"}
        result = scope_engine.evaluate_document(row)
        self.assertEqual(result["scope_status"], "out_of_scope")
        self.assertTrue(result["source_exclusion_override"])


class AdapterTest(unittest.TestCase):
    def test_rss_and_atom_give_title_link_text_and_date(self):
        items = parse_rss(RSS)
        self.assertEqual([i["title"] for i in items], ["Meatable opens cultivated meat pilot plant", "Five recipes for autumn soup"])
        self.assertEqual(items[0]["url"], ARTICLE_URL)
        # Zoals V3: ruwe feedtekst in content, opgeschoonde tekst in clean_content, artikel = bron plus URL.
        self.assertEqual(items[0]["content"], "<p>Cultivated meat company Meatable opens a pilot plant.</p>")
        self.assertEqual(items[0]["clean_content"], "Cultivated meat company Meatable opens a pilot plant.")
        self.assertEqual(items[0]["external_id"], ARTICLE_URL)
        self.assertEqual(items[0]["published_at"], "2026-09-28T08:00:00+00:00")
        atom = parse_rss(ATOM)
        self.assertEqual((atom[0]["url"], atom[0]["external_id"]), ("https://example.test/atom-1", "https://example.test/atom-1"))
        self.assertEqual(atom[0]["clean_content"], "Precision fermentation for dairy protein.")
        with self.assertRaises(OwnIntakeError):
            parse_rss(b"geen xml")

    def test_rss_reads_broken_xml_like_feedparser_in_v3(self):
        broken = RSS.replace(b"</channel></rss>", b"<item><title>Losse & kapotte regel</title></item>")
        items = parse_rss(broken)  # ongeldige XML: ElementTree faalt, feedparser leest de artikelen toch
        self.assertEqual(items[0]["title"], "Meatable opens cultivated meat pilot plant")

    def test_summary_comes_before_full_content_as_in_v3(self):
        feed = b"""<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
        <item><title>T</title><link>https://example.test/a</link><description>Korte samenvatting.</description>
        <content:encoded><![CDATA[<p>Volledige tekst.</p>]]></content:encoded></item></channel></rss>"""
        self.assertEqual(parse_rss(feed)[0]["clean_content"], "Korte samenvatting.")

    def test_europepmc_uses_pubmed_address_for_medline_and_reports_truncation(self):
        items, hits = parse_europepmc(EUROPEPMC)
        self.assertEqual(hits, 250)
        self.assertEqual(items[0]["url"], "https://pubmed.ncbi.nlm.nih.gov/40000001/")
        self.assertEqual(items[1]["url"], "https://europepmc.org/article/PPR/PPR123")
        self.assertEqual(items[0]["clean_content"], "Aim Mycoprotein produced by biomass fermentation is evaluated as a food protein.")
        self.assertEqual(items[0]["published_at"], "2026-09-15T00:00:00+00:00")
        url = unquote(europepmc_url({"query": "mycoprotein"}, date(2026, 8, 30), date(2026, 9, 29)))
        self.assertIn("(mycoprotein) AND FIRST_PDATE:[2026-08-30 TO 2026-09-29]", url)
        self.assertIn("resultType=core", url)

    def test_tweedekamer_keeps_metadata_only_and_escapes_terms(self):
        items = parse_tweedekamer(TWEEDEKAMER)
        self.assertEqual(items[0]["title"], "Kamerbrief over de voortgang van de eiwittransitie en de Biotech Booster")
        self.assertEqual(items[0]["content"], "Brief regering. Dossier: Eiwitstrategie")
        self.assertEqual(items[0]["url"], "https://www.tweedekamer.nl/kamerstukken/detail?id=2026D40001&did=2026D40001")
        urls = [unquote(url) for url in tweedekamer_urls({"terms": ["Eiwit", "boer's"]}, date(2026, 8, 30))]
        self.assertEqual(len(urls), 2)  # één vraag per term: kleine filter, binnen de OData-limiet
        self.assertIn("contains(tolower(Onderwerp),'eiwit')", urls[0])
        self.assertNotIn("boer", urls[0])
        self.assertIn("'boer''s'", urls[1])
        self.assertIn("Datum ge 2026-08-30T00:00:00Z", urls[1])
        with self.assertRaises(OwnIntakeError):
            tweedekamer_urls({"terms": []}, date(2026, 8, 30))

    def test_tweedekamer_merges_terms_and_survives_one_failed_query(self):
        second = json.dumps({"value": [
            {"Id": "a1b2c3d4-0000-0000-0000-000000000001", "Soort": "Brief regering", "DocumentNummer": "2026D40001",
             "Titel": "Eiwitstrategie", "Onderwerp": "Kamerbrief over de voortgang van de eiwittransitie en de Biotech Booster",
             "Datum": "2026-09-22T00:00:00+02:00"},
            {"Id": "a1b2c3d4-0000-0000-0000-000000000002", "Soort": "Motie", "DocumentNummer": "2026D40002",
             "Titel": "Eiwitstrategie", "Onderwerp": "Motie over toelating van kweekvlees", "Datum": "2026-09-24T00:00:00+02:00"},
        ]}).encode("utf-8")
        answers = [FetchResult(TWEEDEKAMER, "u1", 200), OwnIntakeError("HTTP 400: node count limit"), FetchResult(second, "u3", 200)]

        def fetch(url, accept):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        feed = {"id": "v5_tweedekamer_eiwit_biotech", "type": "tweedekamer", "terms": ["eiwit", "kweekvlees", "motie"]}
        articles, meta = OwnIntake(MemoryStore(), fetch, register_loader=lambda: REGISTER, today=lambda: date(2026, 9, 29))._fetch_feed(feed)
        self.assertEqual([a["external_id"][-1] for a in articles], ["2", "1"])  # nieuwste eerst, geen dubbele
        self.assertIn("1 zoekvragen mislukt: HTTP 400", meta["warning"])

    def test_url_key_keeps_document_query_but_drops_tracking(self):
        self.assertNotEqual(url_key("https://www.tweedekamer.nl/kamerstukken/detail?id=2026D1&did=2026D1"),
                            url_key("https://www.tweedekamer.nl/kamerstukken/detail?id=2026D2&did=2026D2"))
        self.assertEqual(url_key("https://example.com/a/?utm_source=x&utm_medium=rss"), url_key("https://www.example.com/a"))

    def test_document_text_from_pdf_docx_and_unknown_files(self):
        text, method, truncated = extract_document_text(KAMERBRIEF_PDF)
        self.assertEqual((method, truncated), ("tweedekamer_pdf_pypdf", False))
        paragraphs = text.split("\n\n")
        self.assertTrue(paragraphs[0].startswith("Geachte voorzitter, Met deze brief"))
        self.assertTrue(paragraphs[1].startswith("Het kabinet steunt"))
        self.assertTrue(paragraphs[1].endswith("proeffabrieken voor nieuwe eiwitten."))  # regels samengevoegd tot één alinea
        self.assertEqual(paragraphs[2], "Bedrijven melden dat de toelating als novel food bij EFSA lang duurt. Dat remt investeringen.")
        text, method, _ = extract_document_text(make_docx(["Eerste alinea over kweekvlees.", "Tweede &amp; laatste alinea."]))
        self.assertEqual((text, method), ("Eerste alinea over kweekvlees.\n\nTweede & laatste alinea.", "tweedekamer_docx_xml"))
        with self.assertRaises(OwnIntakeError):
            extract_document_text(b"<html>geen document</html>")
        with self.assertRaises(OwnIntakeError):
            extract_document_text(b"%PDF-1.4 kapot")

    def test_long_documents_are_cut_at_a_paragraph(self):
        long_text = "\n\n".join(f"Alinea {n} " + "tekst " * 40 for n in range(400))
        cut, truncated = own_intake._limit_text(long_text)
        self.assertTrue(truncated)
        self.assertLessEqual(len(cut), own_intake.MAX_DOCUMENT_CHARS)
        self.assertTrue(cut.endswith("tekst"))

    def test_jina_leaves_out_menus_and_footers(self):
        sent = []

        def opener(request, timeout=None):
            sent.append(request)
            return fake_opener(request, timeout)

        extractor = ContentExtractor(provider="jina", opener=opener, resolve_host=lambda host, port: [(2, 1, 6, "", ("93.184.216.34", port))],
                                     min_rss_chars=own_intake.MIN_RSS_CHARS, min_extracted_chars=own_intake.MIN_EXTRACTED_CHARS)
        extractor.extract(ARTICLE_URL, rss_text="Kort.")
        self.assertEqual(sent[0].get_header("X-remove-selector"), "header, nav, footer")

    def test_v3_extractor_uses_jina_then_direct_html(self):
        EXTRACT_CALLS.clear()
        result = fake_extractor().extract(ARTICLE_URL, rss_text="Kort.")
        self.assertEqual((result.status, result.method, result.provider), ("extracted", "content_api", "jina_reader"))
        self.assertEqual(EXTRACT_CALLS, ["https://r.jina.ai/" + ARTICLE_URL])
        JINA_DOWN.add(ARTICLE_URL)
        self.addCleanup(JINA_DOWN.discard, ARTICLE_URL)
        fallback = fake_extractor().extract(ARTICLE_URL, rss_text="Kort.")
        self.assertEqual((fallback.status, fallback.method), ("extracted", "direct_html_fallback"))
        self.assertTrue(fallback.text.startswith("The Dutch company Meatable"))
        self.assertNotIn("Cookies", fallback.text)
        long_rss = "Lange tekst. " * 80
        self.assertEqual(fake_extractor().extract(ARTICLE_URL, rss_text=long_rss).status, "rss_sufficient")
        self.assertNotEqual(fake_extractor().extract(ARTICLE_URL, rss_text=long_rss + " Read more").status, "rss_sufficient")

    def test_default_extractor_reads_v3_settings(self):
        real = REAL_DEFAULT_EXTRACTOR({"CONTENT_EXTRACTOR_PROVIDER": "jina", "JINA_API_KEY": "sleutel", "CONTENT_EXTRACTOR_TIMEOUT_SECONDS": "7"})
        self.assertEqual((real.provider, real.api_key, real.timeout, real.min_rss_chars), ("jina", "sleutel", 7, 800))
        self.assertEqual(REAL_DEFAULT_EXTRACTOR({}).provider, "jina")  # standaard Jina Reader, zoals V3

    def test_register_selects_only_active_feeds(self):
        self.assertEqual([f["id"] for f in own_intake.own_feeds(REGISTER)],
                         ["v5_green_queen", "v5_europepmc_food_biotech", "v5_tweedekamer_eiwit_biotech", "v5_broken"])

    def test_real_register_fetches_every_active_feed(self):
        register = own_intake.source_register.load_register()
        active = [f for f in register["feeds"] if f.get("enabled") and f.get("status") != "gepland"]
        self.assertEqual(len(own_intake.own_feeds()), len(active))
        self.assertEqual(len(active), 85)  # gepauzeerd: o.a. PubMed (2), EP Think Tank, Bio Based Press, eLife Recent
        self.assertFalse([f["id"] for f in register["feeds"] if "intake" in f])

    def test_real_register_has_v5_feeds_of_each_type(self):
        types = {f["type"] for f in own_intake.own_feeds()}
        self.assertEqual(types, {"rss", "europepmc", "tweedekamer"})

    def test_can_be_switched_off(self):
        self.assertTrue(own_intake.enabled({}))
        self.assertFalse(own_intake.enabled({"RADAR_OWN_INTAKE_ENABLED": "0"}))


class RunTest(unittest.TestCase):
    def setUp(self):
        self.calls: list[str] = []
        EXTRACT_CALLS.clear()
        self.store = MemoryStore()
        self.intake = OwnIntake(self.store, fake_fetcher(self.calls), register_loader=lambda: REGISTER, today=lambda: date(2026, 9, 29))

    def test_run_scores_enriches_and_reports_per_feed(self):
        result = self.intake.run("manual")
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(result["status"], "partial")
        feeds = {f["source_id"]: f for f in result["feeds"]}
        self.assertEqual(feeds["v5_broken"]["status"], "failed")
        self.assertEqual(feeds["v5_europepmc_food_biotech"]["truncated"], "250 treffers, 2 opgehaald")
        self.assertEqual(feeds["v5_green_queen"]["enriched"], 1)
        gq = self.store.articles[article_key("v5_green_queen", ARTICLE_URL)]
        self.assertEqual((gq["extraction"]["status"], gq["extraction"]["provider"]), ("extracted", "jina_reader"))
        self.assertTrue(gq["clean_content"].startswith("The Dutch company Meatable"))
        self.assertEqual(gq["scope"]["scope_status"], "in_scope")
        self.assertEqual(gq["scope"]["config_version"], "biotech_food-1.3@v3-fb786e1")
        soup = self.store.articles[article_key("v5_green_queen", "https://www.greenqueen.com.hk/soup/")]
        self.assertEqual(soup["scope"]["scope_status"], "out_of_scope")
        # Zoals V3: elk nieuw kort artikel krijgt een tekstpoging vóór de scope; hier mislukt die.
        self.assertEqual(soup["extraction"]["status"], "fetch_failed")
        self.assertIn("https://r.jina.ai/" + ARTICLE_URL, EXTRACT_CALLS)
        self.assertFalse(soup["text_hash"].endswith(":opnieuw"))  # buiten scope: geen tweede poging
        policy = self.store.articles[article_key("v5_tweedekamer_eiwit_biotech", "a1b2c3d4-0000-0000-0000-000000000001")]
        self.assertEqual(policy["scope"]["scope_status"], "in_scope")
        self.assertEqual((policy["extraction"]["status"], policy["extraction"]["method"]), ("extracted", "tweedekamer_pdf_pypdf"))
        self.assertIn("precisiefermentatie en biomassafermentatie in Nederland. Via de Biotech Booster", policy["clean_content"])
        self.assertIn("a1b2c3d4-0000-0000-0000-000000000001)/resource", " ".join(self.calls))
        self.assertEqual(result["totals"]["new"], 5)

    def test_unchanged_feed_text_is_not_fetched_or_scored_again(self):
        self.intake.run("manual")
        self.calls.clear()
        EXTRACT_CALLS.clear()
        again = self.intake.run("manual")
        self.assertEqual(again["totals"]["new"] + again["totals"]["updated"], 0)
        self.assertEqual(again["totals"]["unchanged"], 5)
        self.assertNotIn("https://r.jina.ai/" + ARTICLE_URL, EXTRACT_CALLS)

    def test_document_text_is_retried_when_the_file_fails(self):
        def failing(url, accept):
            if url.endswith("/resource"):
                raise OwnIntakeError("HTTP 503")
            return fake_fetcher(self.calls)(url, accept)

        OwnIntake(self.store, failing, register_loader=lambda: REGISTER, today=lambda: date(2026, 9, 29)).run("manual")
        key = article_key("v5_tweedekamer_eiwit_biotech", "a1b2c3d4-0000-0000-0000-000000000001")
        self.assertEqual(self.store.articles[key]["extraction"]["status"], "failed")
        self.assertIsNone(self.store.articles[key]["clean_content"])
        again = self.intake.run("manual")  # bestand nu wel beschikbaar
        self.assertEqual(self.store.articles[key]["extraction"]["status"], "extracted")
        self.assertEqual(again["totals"]["updated"], 1)

    def test_document_limit_is_separate_from_page_enrichment(self):
        intake = OwnIntake(self.store, fake_fetcher(self.calls), register_loader=lambda: REGISTER, today=lambda: date(2026, 9, 29),
                           max_document_texts=0)
        intake.run("manual")
        policy = self.store.articles[article_key("v5_tweedekamer_eiwit_biotech", "a1b2c3d4-0000-0000-0000-000000000001")]
        self.assertIn("limiet", policy["extraction"]["error"])
        self.assertEqual(self.store.articles[article_key("v5_green_queen", ARTICLE_URL)]["extraction"]["status"], "extracted")

    def test_extraction_cap_postpones_to_the_next_run(self):
        intake = OwnIntake(self.store, fake_fetcher(self.calls), register_loader=lambda: REGISTER, today=lambda: date(2026, 9, 29),
                           max_rss_extractions=0)
        intake.run("manual")
        key = article_key("v5_green_queen", ARTICLE_URL)
        self.assertIn("uitgesteld", self.store.articles[key]["extraction"]["error"])
        self.assertEqual(self.store.articles[key]["clean_content"], "Cultivated meat company Meatable opens a pilot plant.")
        self.assertEqual(EXTRACT_CALLS, [])
        self.intake.run("manual")  # volgende run zonder grens
        self.assertEqual(self.store.articles[key]["extraction"]["status"], "extracted")

    def test_second_attempt_only_for_needs_enrichment_after_a_temporary_error(self):
        feed_url = "https://ngt.test/feed"
        article_url = "https://ngt.test/new-genomic-techniques"
        ngt = f"""<?xml version="1.0"?><rss version="2.0"><channel><item><title>Metabolic engineering: strain engineering tools updated</title>
        <link>{article_url}</link><description>Metabolic engineering and strain engineering methods.</description></item></channel></rss>""".encode("utf-8")
        register = {"feeds": [{"id": "ngt_feed", "name": "NGT", "type": "rss", "url": feed_url, "enabled": True, "status": "active"}]}
        fetch = lambda url, accept: FetchResult(ngt, url, 200)
        intake = OwnIntake(self.store, fetch, register_loader=lambda: register, today=lambda: date(2026, 9, 29))
        key = article_key("ngt_feed", article_url)
        intake.run("manual")
        first = self.store.articles[key]
        self.assertEqual((first["scope"]["scope_status"], first["extraction"]["status"]), ("needs_enrichment", "fetch_failed"))
        self.assertTrue(first["text_hash"].endswith(":opnieuw"))
        intake.run("manual")  # tweede poging; tekst nog steeds niet op te halen: scope als 'na verrijking' (V3)
        second = self.store.articles[key]
        self.assertEqual(second["scope"]["scope_status"], "borderline")
        self.assertFalse(second["text_hash"].endswith(":opnieuw"))
        self.assertEqual(intake.run("manual")["totals"]["unchanged"], 1)


class MergeTest(unittest.TestCase):
    def setUp(self):
        store = MemoryStore()
        OwnIntake(store, fake_fetcher([]), register_loader=lambda: REGISTER, today=lambda: date(2026, 9, 29)).run("manual")
        self.articles = sorted(store.articles.values(), key=lambda a: a["article_key"])

    def test_article_in_stock_wins_and_new_articles_follow_the_source_contract(self):
        merged = merge_into_inventory(stock_inventory(), self.articles)
        self.assertEqual(merged["own_intake"]["duplicates_skipped"], 1)  # PubMed-artikel staat al in de voorraad
        self.assertEqual(merged["population_count"], 1 + len(self.articles) - 1)
        v5 = [r for r in merged["records"] if r["source_id"].startswith("v5_")]
        self.assertEqual(len(v5), len(self.articles) - 1)
        record = next(r for r in v5 if r["title"] == "Meatable opens cultivated meat pilot plant")
        self.assertEqual(record["scope_status"], "in_scope")
        self.assertEqual(record["text_status"], "available")
        self.assertEqual(record["scope_config_version"], "biotech_food-1.3@v3-fb786e1")
        self.assertIn(record["scope_observation"]["winning_route"], record["scope"]["routes_hit"])
        self.assertTrue(record["scope_observation"]["details_available"])
        self.assertTrue(record["record_key"].startswith("v5_green_queen:v5-"))
        policy = next(r for r in v5 if r["source_id"] == "v5_tweedekamer_eiwit_biotech")
        self.assertEqual(policy["text_status"], "available")  # volledige tekst uit het PDF-bestand
        self.assertEqual(sum(merged["scope_counts"].values()), merged["population_count"])

    def test_same_article_twice_in_v5_counts_once_and_merge_is_stable(self):
        doubled = self.articles + [{**self.articles[0], "article_key": "v5_other:ffff", "source_id": "v5_other"}]
        first = merge_into_inventory(stock_inventory(), doubled)
        second = merge_into_inventory(stock_inventory(), doubled)
        self.assertEqual(first["own_intake"]["duplicates_skipped"], 2)
        self.assertEqual([(r["record_key"], r["source_version"]) for r in first["records"]],
                         [(r["record_key"], r["source_version"]) for r in second["records"]])

    def test_tweedekamer_documents_in_one_dossier_are_all_kept(self):
        """Regressie: alle Kamerstukken werden als dubbel weggegooid (zelfde pad, zelfde dossiertitel)."""
        documents = [{"Id": f"id-{n}", "Soort": "Brief regering", "DocumentNummer": f"2026D4000{n}", "Titel": "Eiwittransitie",
                      "Onderwerp": f"Onderwerp {n}" if n != 3 else "Eiwittransitie", "Datum": "2026-09-22T00:00:00+02:00"} for n in range(5)]
        articles = [{**item, "article_key": f"v5_tweedekamer_eiwit_biotech:{item['external_id']}", "source_id": "v5_tweedekamer_eiwit_biotech",
                     "first_fetched_at": "2026-09-29", "last_fetched_at": "2026-09-29", "scope": {"scope_status": "in_scope"}, "extraction": {}}
                    for item in parse_tweedekamer(json.dumps({"value": documents}).encode("utf-8"))]
        merged = merge_into_inventory(stock_inventory(), articles)
        self.assertEqual((merged["own_intake"]["added"], merged["own_intake"]["duplicates_skipped"]), (5, 0))

    def test_the_stock_dedupes_against_postgresql(self):
        existing = [{"record_key": "pubmed_precision_fermentation:1:1", "source_id": "pubmed_precision_fermentation",
                     "url": "https://pubmed.ncbi.nlm.nih.gov/40000001/", "title": "Mycoprotein from side streams for meat analogues"}]
        merged = merge_into_inventory(own_inventory(), self.articles, existing)
        self.assertEqual(merged["source"]["source_kind"], "v5_own_intake")
        self.assertEqual(merged["own_intake"]["duplicates_skipped"], 1)  # PubMed-artikel staat al in de bronvoorraad
        self.assertEqual(merged["population_count"], len(self.articles) - 1)

    def test_own_earlier_versions_do_not_count_as_duplicates(self):
        earlier = [{"record_key": record_key_for(a), "source_id": a["source_id"], "url": a["url"], "title": a["title"]} for a in self.articles]
        merged = merge_into_inventory(own_inventory(), self.articles, earlier)
        self.assertEqual((merged["own_intake"]["added"], merged["own_intake"]["duplicates_skipped"]), (len(self.articles), 0))
        keys = {r["record_key"] for r in merged["records"]}
        self.assertEqual(keys, {record_key_for(a) for a in self.articles})

    def test_without_new_articles_the_inventory_is_unchanged(self):
        inventory = stock_inventory()
        self.assertIs(merge_into_inventory(inventory, []), inventory)


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class OwnIntakePostgreSQLTest(unittest.TestCase):
    def setUp(self):
        from src.radar_app.configuration import RadarConfig
        from src.radar_app.storage import ResearchStore
        import psycopg
        from psycopg import sql

        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        name = "radar_own_intake_test_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        self.addCleanup(self._drop, name)
        config = RadarConfig(urlunsplit(parts._replace(path="/" + name)), None, "127.0.0.1", 0,
                             Path(__file__).parents[1] / "src/radar_app/schema.sql", Path(tempfile.gettempdir()))
        self.store = ResearchStore(config)
        self.store.initialize()

    def _drop(self, name):
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))

    def _app(self, calls, fetcher=None):
        from src.radar_app.server import RadarApplication
        self.store.save_source_inventory(stock_inventory())
        config = SimpleNamespace(host="127.0.0.1", port=0, public_proxy_secret=None)
        return RadarApplication(config, store=self.store, own_intake_fetcher=fetcher or fake_fetcher(calls, fail=set()))

    def test_store_run_articles_and_upsert(self):
        intake = OwnIntake(self.store, fake_fetcher([]), register_loader=lambda: REGISTER, today=lambda: date(2026, 9, 29))
        first = intake.run("manual")
        self.assertEqual(first["totals"]["new"], 5)
        runs = self.store.list_own_intake_runs()
        self.assertEqual((runs[0]["status"], runs[0]["totals"]["new"]), ("partial", 5))
        stored = self.store.list_own_intake_articles()
        self.assertEqual(len(stored), 5)
        self.assertEqual(self.store.count_own_intake_articles()["per_feed"]["v5_green_queen"]["in_scope"], 1)
        again = intake.run("manual")
        self.assertEqual((again["totals"]["new"], again["totals"]["unchanged"]), (0, 5))
        with self.assertRaises(Exception):
            self.store.finish_own_intake_run(runs[0]["run_id"], "onbekend", [], {}, None)

    def test_rescore_puts_recent_doubt_articles_in_scope_once(self):
        def article(key, title, published, status):
            return {"article_key": key, "external_id": key, "url": f"https://example.test/{key}", "title": title, "content": "",
                    "clean_content": None, "published_at": published, "text_hash": "sha256:oud", "extraction": {},
                    "scope": {"scope_status": status}}
        self.store.save_own_intake_articles(self.store.start_own_intake_run("manual"), "v5_green_queen", [
            article("recent", "Precision fermentation startup opens pilot plant for dairy protein", "2026-09-01", "borderline"),
            article("oud", "Precision fermentation startup opens pilot plant for dairy protein", "2026-05-01", "borderline"),
            article("blijft", "Food manufacturers face new labelling rules", "2026-09-01", "borderline"),
            article("buiten", "Precision fermentation startup opens pilot plant for dairy protein", "2026-09-01", "out_of_scope"),
        ])
        intake = OwnIntake(self.store, fake_fetcher([]), register_loader=lambda: REGISTER, today=lambda: date(2026, 9, 29))
        counted = intake.rescore(90, apply=False)
        self.assertEqual([a["article_key"] for a in counted["articles"]], ["recent"])
        scopes = lambda: {a["article_key"]: a["scope"]["scope_status"] for a in self.store.list_own_intake_articles()}
        self.assertEqual(scopes()["recent"], "borderline")
        self.assertEqual(intake.rescore(90, apply=True)["count"], 1)
        self.assertEqual(scopes(), {"recent": "in_scope", "oud": "borderline", "blijft": "borderline", "buiten": "out_of_scope"})
        self.assertEqual(intake.rescore(90, apply=True)["count"], 0)

    def test_only_one_run_at_a_time(self):
        from src.radar_app.storage import StorageValidationError
        self.store.start_own_intake_run("manual")
        with self.assertRaises(StorageValidationError):
            self.store.start_own_intake_run("auto")

    def test_sync_merges_v5_articles_into_the_source_stock_without_model_calls(self):
        calls: list[str] = []
        app = self._app(calls)
        OwnIntake(self.store, fake_fetcher(calls, fail=set())).run("manual")
        result = app.import_source_inventory()
        self.assertEqual(result["daily_intake"], {"status": "disabled"})
        stock = self.store.get_source_stock()
        titles = {item.get("title") for item in stock["items"]}
        self.assertIn("Meatable opens cultivated meat pilot plant", titles)
        self.assertIn("Kamerbrief over de voortgang van de eiwittransitie en de Biotech Booster", titles)
        stored = self.store.stock_dedupe_keys()
        self.assertEqual(sum(1 for item in stored if item["title"] == "Mycoprotein from side streams for meat analogues"), 1)
        again = app.import_source_inventory()
        self.assertEqual(again["summary"]["new_versions"], 0)
        overview = self.store.get_intake_overview()
        feeds = {f["source_id"]: f for f in overview["feeds"]}
        self.assertEqual(feeds["v5_green_queen"]["in_scope"], 1)
        categories = {c["category"]: c for c in overview["categories"]}
        self.assertGreaterEqual(categories["beleid"]["articles"], 1)
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM signal_card_runs")
            self.assertEqual(cursor.fetchone()[0], 0)

    def test_sync_adds_articles_of_every_feed_and_skips_urls_already_in_stock(self):
        from datetime import datetime, timezone
        from src.radar_app.server import RadarApplication

        fn_feed = "https://www.foodnavigator.com/arc/outboundfeeds/rss/"
        shared, extra = "https://www.foodnavigator.com/Article/2026/10/06/fermentation-plant", "https://www.foodnavigator.com/Article/2026/10/06/only-v5"
        fn_rss = f"""<?xml version="1.0"?><rss version="2.0"><channel>
        <item><title>Precision fermentation plant opens in the Netherlands</title><link>{shared}</link><description>Dutch dairy protein.</description></item>
        <item><title>Only in V5</title><link>{extra}</link><description>Food.</description></item></channel></rss>""".encode("utf-8")
        calls: list[str] = []
        base = fake_fetcher(calls, fail=set())
        fetch = lambda url, accept: FetchResult(fn_rss, url, 200) if url == fn_feed else base(url, accept)
        OwnIntake(self.store, fetch).run("manual")
        # Het foodnavigator-artikel stond al in de bronvoorraad.
        stock_row = {"id": 7, "source_id": "foodnavigator", "url": shared, "title": "Precision fermentation plant opens in the Netherlands",
                  "content": "Dutch dairy protein.", "clean_content": "Dutch dairy protein.", "published_at": "2026-10-06T08:00:00+00:00",
                  "fetched_at": datetime.now(timezone.utc).isoformat(), "item_id": 7, "source_family": "foodnavigator", "item_status": "scored",
                  "scope_status": "in_scope", "scope_reason": "route", "scope_details": None, "scope_routes_hit": "[]", "scope_domain": "biotech_food"}
        self.store.save_source_inventory(stock_inventory([stock_row]))
        app = RadarApplication(SimpleNamespace(host="127.0.0.1", port=0, public_proxy_secret=None), store=self.store, own_intake_fetcher=fetch)
        app.import_source_inventory()
        result = app.import_source_inventory()
        self.assertEqual(result["summary"]["new_versions"], 0)  # tweede synchronisatie: niets nieuws, niets dubbel
        self.assertEqual(self.store.get_latest_source_inventory()["source"]["source_kind"], "v5_own_intake")
        records = self.store.stock_dedupe_keys()
        urls = [item["url"] for item in records]
        self.assertEqual(urls.count(shared), 1)  # het artikel uit de voorraad; de nieuwe kopie is overgeslagen
        self.assertIn(extra, urls)
        self.assertIn("Meatable opens cultivated meat pilot plant", {item["title"] for item in records})

    def test_overview_shows_arrivals_per_day_last_24h_and_last_sync(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from src.radar_app.storage import StorageValidationError

        calls: list[str] = []
        app = self._app(calls)
        OwnIntake(self.store, fake_fetcher(calls, fail=set())).run("manual")
        app.import_source_inventory()
        overview = self.store.get_intake_overview()
        today = datetime.now(ZoneInfo("Europe/Amsterdam")).date().isoformat()
        self.assertEqual(len(overview["daily"]), 14)
        self.assertEqual(overview["daily"][-1]["day"], today)
        last = overview["daily"][-1]
        self.assertEqual(last["total"], last["in_scope"] + last["borderline"] + last["out_of_scope"] + last["unknown"])
        self.assertGreaterEqual(last["in_scope"], 1)
        self.assertEqual(overview["totals"]["last_24h"], last["total"])
        self.assertEqual(overview["totals"]["last_24h_in_scope"], last["in_scope"])
        feeds = {f["source_id"]: f for f in overview["feeds"]}
        self.assertEqual(feeds["v5_green_queen"]["last_24h"], 2)
        self.assertIsNotNone(feeds["v5_green_queen"]["last_arrived"])
        self.assertEqual(feeds["pubmed_precision_fermentation"]["last_24h"], 0)
        self.assertEqual(overview["last_sync"]["status"], "succeeded")
        listing = self.store.list_intake_articles({"arrived_on": today, "limit": "200"})
        self.assertEqual(listing["total"], last["total"])
        self.assertTrue(all(a["arrived_on"] == today for a in listing["articles"]))
        older = self.store.list_intake_articles({"arrived_on": "2026-09-16"})
        self.assertEqual([a["source_id"] for a in older["articles"]], ["pubmed_precision_fermentation"])
        newest_first = self.store.list_intake_articles({"sort": "received"})["articles"]
        self.assertEqual(newest_first[-1]["source_id"], "pubmed_precision_fermentation")
        with self.assertRaises(StorageValidationError):
            self.store.list_intake_articles({"arrived_on": "gisteren"})

    def test_sources_rank_on_relevant_signals_and_article_list_counts_per_source_and_scope(self):
        from src.radar_app.triage_regel import TRIAGE_CATALOG_IDS
        from test_prototype_pages import card

        calls: list[str] = []
        app = self._app(calls)
        OwnIntake(self.store, fake_fetcher(calls, fail=set())).run("manual")
        app.import_source_inventory()
        before = self.store.list_intake_articles({"source_id": "v5_green_queen"})
        self.assertEqual(before["facets"]["sources"][0], {"source_id": "v5_green_queen", "count": 2})
        article = before["articles"][0]
        self.assertIsNone(article["triage_outcome"])
        # Een kaart en een menselijk oordeel 'haakt aan': de buffer van de artikellijst ziet de nieuwe kaart meteen.
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload) "
                           "VALUES (%s, %s, 'fp-gq', 'succeeded', '{}'::jsonb, %s::jsonb)", (str(uuid4()), article["version_id"], json.dumps(card("card-gq"))))
        self.store.save_triage_label({"signal_card_id": "card-gq", "label_kind": "review", "outcome": "haakt_aan", "context_ids": [sorted(TRIAGE_CATALOG_IDS)[0]]})
        overview = self.store.get_intake_overview()
        feeds = {f["source_id"]: f for f in overview["feeds"]}
        self.assertEqual((feeds["v5_green_queen"]["with_card"], feeds["v5_green_queen"]["relevant"]), (1, 1))
        self.assertEqual(overview["totals"]["relevant"], 1)
        self.assertEqual(sum(c["relevant"] for c in overview["categories"]), 1)
        after = self.store.list_intake_articles({"source_id": "v5_green_queen"})
        self.assertEqual({a["record_key"]: a["triage_outcome"] for a in after["articles"]}[article["record_key"]], "haakt_aan")
        # De scopetelling negeert het scopefilter, de brontelling negeert het bronfilter.
        out = self.store.list_intake_articles({"scope": "out_of_scope", "source_id": "v5_green_queen"})
        everything = self.store.list_intake_articles({})
        self.assertEqual(out["facets"]["scopes"], after["facets"]["scopes"])
        self.assertEqual(sum(out["facets"]["scopes"].values()), 2)
        self.assertEqual(sum(x["count"] for x in out["facets"]["sources"]), everything["facets"]["scopes"].get("out_of_scope", 0))

    def test_http_route_fetches_then_syncs_and_is_not_public(self):
        import re
        from src.radar_app.public_gateway import GET_ROUTES, POST_ROUTES
        from tests.test_intake_scope import request

        calls: list[str] = []
        app = self._app(calls)
        server = app.create_server()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        status, before = request(server, "GET", "/api/research/own-intake")
        self.assertEqual((status, before["runs"], before["model_calls"]), (200, [], 0))
        self.assertEqual(len(before["feeds"]), len(own_intake.own_feeds()))
        self.assertEqual(request(server, "POST", "/api/research/own-intake", {"onbekend": 1})[0], 400)
        status, started = request(server, "POST", "/api/research/own-intake", {})
        self.assertEqual((status, started["status"]), (202, "queued"))
        for _ in range(100):
            status, job = request(server, "GET", f"/api/research/jobs/{started['job_id']}")
            if job["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.1)
        self.assertEqual(job["status"], "succeeded", job.get("error"))
        self.assertEqual(job["result"]["sync"]["status"], "stored")
        self.assertGreater(job["result"]["sync"]["population_count"], 2)
        self.assertEqual(job["result"]["model_calls"], 0)
        status, after = request(server, "GET", "/api/research/own-intake")
        self.assertEqual(after["runs"][0]["status"], "succeeded")
        self.assertGreater(after["articles"]["total"], 0)
        self.assertEqual(request(server, "POST", "/api/research/own-intake/rescore", {"days": "90"})[0], 400)
        status, counted = request(server, "POST", "/api/research/own-intake/rescore", {"days": 90})
        self.assertEqual((status, counted["status"], counted["model_calls"]), (200, "counted", 0))
        status, started = request(server, "POST", "/api/research/own-intake/rescore", {"days": 90, "apply": True})
        self.assertEqual((status, started["status"]), (202, "queued"))
        for _ in range(100):
            status, job = request(server, "GET", f"/api/research/jobs/{started['job_id']}")
            if job["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.1)
        self.assertEqual(job["status"], "succeeded", job.get("error"))
        self.assertEqual((job["result"]["rescore"]["status"], job["result"]["sync"]["status"]), ("applied", "stored"))
        allowed = lambda routes, path: any(re.fullmatch(route, path) for route in routes)
        for path in ("/api/research/own-intake", "/api/research/own-intake/rescore"):
            self.assertFalse(allowed(POST_ROUTES, path))
        self.assertFalse(allowed(GET_ROUTES, "/api/research/own-intake"))

    def test_backup_and_restore_keep_own_intake(self):
        from src.radar_app.configuration import RadarConfig
        from src.radar_app.storage import ResearchStore
        import psycopg
        from psycopg import sql

        OwnIntake(self.store, fake_fetcher([]), register_loader=lambda: REGISTER, today=lambda: date(2026, 9, 29)).run("manual")
        backup = Path(tempfile.gettempdir()) / f"own-intake-{uuid4().hex}.json"
        self.addCleanup(backup.unlink, missing_ok=True)
        self.store.backup(backup)
        name = "radar_own_intake_restore_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        self.addCleanup(self._drop, name)
        config = RadarConfig(urlunsplit(urlsplit(self.database_url)._replace(path="/" + name)), None, "127.0.0.1", 0,
                             Path(__file__).parents[1] / "src/radar_app/schema.sql", Path(tempfile.gettempdir()))
        restored = ResearchStore(config)
        restored.initialize()
        restored.restore(backup)
        self.assertEqual(restored.list_own_intake_articles(), self.store.list_own_intake_articles())
        self.assertEqual(restored.list_own_intake_runs(), self.store.list_own_intake_runs())


if __name__ == "__main__":
    unittest.main()
