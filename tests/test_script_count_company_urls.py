"""Tests voor scripts/count_company_urls.py: URL-herkenning, classificatie en de alleen-lezen telling."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "count_company_urls.py"
spec = importlib.util.spec_from_file_location("count_company_urls_under_test", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class DomainTests(unittest.TestCase):
    def test_strips_scheme_www_path_and_case(self):
        self.assertEqual(tool.domain("https://WWW.Acme.NL/pad?x=1"), "acme.nl")
        self.assertEqual(tool.domain("www.acme.nl"), "acme.nl")
        self.assertEqual(tool.domain("acme.nl."), "acme.nl")
        self.assertEqual(tool.domain("  http://sub.acme.nl:8080/  "), "sub.acme.nl")

    def test_empty_or_garbage_gives_empty_string(self):
        self.assertEqual(tool.domain(""), "")
        self.assertEqual(tool.domain("   "), "")

    def test_only_leading_www_is_removed(self):
        self.assertEqual(tool.domain("https://awww.acme.nl"), "awww.acme.nl")


class DomainsInTextTests(unittest.TestCase):
    def test_finds_urls_and_bare_domains(self):
        text = "Zie https://www.acme.nl/nieuws, www.beta.com en gamma.bio. Ook (https://delta.io/x)."
        self.assertEqual(tool.domains_in_text(text), {"acme.nl", "beta.com", "gamma.bio", "delta.io"})

    def test_empty_text_has_no_domains(self):
        self.assertEqual(tool.domains_in_text(""), set())

    def test_unknown_tld_without_scheme_is_ignored(self):
        self.assertEqual(tool.domains_in_text("bestand.xyz en lang.woord"), set())

    def test_email_domain_counts_as_domain(self):
        # Huidig gedrag: ook het domein van een e-mailadres wordt gevonden.
        self.assertEqual(tool.domains_in_text("mail info@acme.nl"), {"acme.nl"})

    def test_host_without_dot_is_dropped(self):
        self.assertEqual(tool.domains_in_text("http://localhost/pad"), set())


class NameTests(unittest.TestCase):
    def test_name_tokens_drop_legal_forms_and_short_words(self):
        self.assertEqual(tool.name_tokens("Acme Therapeutics B.V."), ["acme", "therapeutics"])
        self.assertEqual(tool.name_tokens("The Bio Group"), [])
        self.assertEqual(tool.name_tokens(""), [])

    def test_name_tokens_strip_punctuation(self):
        self.assertEqual(tool.name_tokens("Acme-Pharma, Inc"), ["acmepharma"])

    def test_matches_on_first_token_or_joined_tokens(self):
        self.assertTrue(tool.matches("Acme Therapeutics", "acme.nl"))
        self.assertTrue(tool.matches("Acme Therapeutics", "acmetherapeutics.com"))
        self.assertTrue(tool.matches("Acme Therapeutics", "www.acme-therapeutics.com".replace("www.", "")))
        self.assertFalse(tool.matches("Acme Therapeutics", "beta.com"))

    def test_matches_false_without_tokens(self):
        self.assertFalse(tool.matches("BV", "bv.nl"))
        self.assertFalse(tool.matches("", "acme.nl"))

    def test_matches_uses_only_label_before_tld(self):
        self.assertFalse(tool.matches("Nederland Bio", "andere.nederland"))  # tld 'nederland' telt niet mee
        self.assertTrue(tool.matches("Acme", "acme.co.uk"))


class OrgNameTests(unittest.TestCase):
    def test_plain_and_wrapped_values(self):
        self.assertEqual(tool.org_name({"name": " Acme "}), "Acme")
        self.assertEqual(tool.org_name({"name": {"value": "Acme"}}), "Acme")

    def test_falls_back_to_original_name(self):
        self.assertEqual(tool.org_name({"name": "UNKNOWN", "original_name": "Beta"}), "Beta")
        self.assertEqual(tool.org_name({"name": "  ", "original_name": {"value": "Beta"}}), "Beta")

    def test_unknown_missing_or_wrong_type_gives_empty(self):
        self.assertEqual(tool.org_name({}), "")
        self.assertEqual(tool.org_name({"name": "unknown"}), "")
        self.assertEqual(tool.org_name({"name": 5, "original_name": None}), "")
        self.assertEqual(tool.org_name({"name": {"value": None}}), "")


class ClassifyTests(unittest.TestCase):
    def test_article_on_company_site(self):
        self.assertEqual(tool.classify("Acme", "https://www.acme.nl/nieuws", "geen links"), ("artikel staat op eigen site", "acme.nl"))

    def test_company_url_in_text(self):
        self.assertEqual(tool.classify("Acme", "https://krant.nl/a", "Zie www.acme.nl"), ("URL van bedrijf in artikeltekst", "acme.nl"))

    def test_only_other_urls(self):
        category, found = tool.classify("Acme", "https://krant.nl/a", "Zie b.com, c.com, d.com en e.com")
        self.assertEqual(category, "wel URL's, geen van dit bedrijf")
        self.assertEqual(found, "b.com, c.com, d.com")  # hoogstens drie

    def test_no_url_at_all(self):
        self.assertEqual(tool.classify("Acme", "https://krant.nl/a", "tekst"), ("geen URL in artikel", ""))

    def test_publisher_domain_is_not_counted_as_text_url(self):
        self.assertEqual(tool.classify("Acme", "https://krant.nl/a", "Via krant.nl"), ("geen URL in artikel", ""))

    def test_empty_article_url(self):
        self.assertEqual(tool.classify("Acme", "", "www.acme.nl")[0], "URL van bedrijf in artikeltekst")


def org(name, involvement="ja"):
    return {"name": {"value": name}, "dutch_involvement": involvement}


def card(*orgs):
    return {"event_mentions": [{"organizations": list(orgs)}]}


class FakeDb:
    def __init__(self, articles, cards):
        self.articles, self.cards, self.executed = articles, cards, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        self.executed.append(sql)
        result = mock.Mock()
        if sql == tool.QUERY_ARTICLES:
            result.fetchall.return_value = self.articles
        elif sql == tool.QUERY_CARDS:
            result.fetchall.return_value = self.cards
        return result


class MainTests(unittest.TestCase):
    def run_main(self, db, argv=None, env=None):
        fake_psycopg = types.SimpleNamespace(connect=mock.Mock(return_value=db))
        env = {"RADAR_RESEARCH_DATABASE_URL": "postgresql://u:p@127.0.0.1:5432/radar"} if env is None else env
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"psycopg": fake_psycopg}), mock.patch.dict("os.environ", env, clear=True), \
                mock.patch("sys.argv", ["count_company_urls.py", *(argv or [])]), contextlib.redirect_stdout(out):
            code = tool.main()
        return code, out.getvalue(), fake_psycopg

    def test_missing_configuration_returns_two_without_database(self):
        code, output, fake = self.run_main(FakeDb([], []), env={})
        self.assertEqual(code, 2)
        self.assertIn("Configuratie ontbreekt", output)
        fake.connect.assert_not_called()

    def test_report_counts_categories_and_uses_read_only_transaction(self):
        articles = [("https://acme.nl/a", "tekst"), ("https://krant.nl/b", "zie x.com"), (None, "")]
        cards = [
            ("v1", card(org("Acme BV"), org("Buitenlands", "nee")), "https://acme.nl/a", "tekst"),
            ("v2", card(org("Beta Bio")), "https://krant.nl/b", "Lees www.betabio.com"),
            ("v3", card(org("Gamma Pharma")), "https://krant.nl/c", "Zie other.org"),
            ("v4", card(org("Delta Labs")), "https://krant.nl/d", ""),
            ("v5", card(org("Acme BV")), "https://krant.nl/e", ""),  # zelfde bedrijf, slechtere categorie
            ("v6", {"event_mentions": []}, None, ""),
        ]
        db = FakeDb(articles, cards)
        code, output, fake = self.run_main(db, ["--voorbeelden", "1"])
        self.assertEqual(code, 0)
        self.assertEqual(db.executed[0], "SET TRANSACTION READ ONLY")
        self.assertTrue(all(not s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "DROP", "ALTER")) for s in db.executed))
        self.assertIn("- totaal: 3", output)
        self.assertIn("met minstens één URL of domein in de tekst (niet de uitgever): 1", output)
        self.assertIn("signaalkaarten: 6, waarvan met Nederlands bedrijf: 5", output)
        self.assertIn("vermeldingen (bedrijf × kaart): 5", output)
        self.assertIn("artikel staat op eigen site: 1 (20%)", output)
        self.assertIn("geen URL in artikel: 2 (40%)", output)
        # vier unieke bedrijven; Acme telt met zijn beste categorie, plus Beta met URL in tekst
        self.assertIn("unieke bedrijven: 4; met eigen URL in minstens één artikel: 2 (50%)", output)
        self.assertEqual(output.count("### Voorbeelden:"), 4)
        self.assertIn("Beta Bio → betabio.com", output)
        fake.connect.assert_called_once_with("postgresql://u:p@127.0.0.1:5432/radar", connect_timeout=5)

    def test_example_limit_is_respected(self):
        cards = [(f"v{i}", card(org(f"Firma{i}x")), "https://krant.nl/a", "") for i in range(4)]
        _, output, _ = self.run_main(FakeDb([], cards), ["--voorbeelden", "2"])
        self.assertEqual(output.count("- Firma"), 2)

    def test_empty_database_does_not_divide_by_zero(self):
        code, output, _ = self.run_main(FakeDb([], []))
        self.assertEqual(code, 0)
        self.assertIn("- totaal: 0", output)
        self.assertIn("vermeldingen (bedrijf × kaart): 0", output)
        self.assertIn("unieke bedrijven: 0; met eigen URL in minstens één artikel: 0", output)
        self.assertNotIn("%", output)

    def test_organizations_that_are_not_dicts_or_unnamed_are_skipped(self):
        cards = [("v1", {"event_mentions": [{"organizations": ["tekst", None, {"dutch_involvement": "ja"}]}]}, "https://k.nl/a", "")]
        code, output, _ = self.run_main(FakeDb([], cards))
        self.assertEqual(code, 0)
        self.assertIn("waarvan met Nederlands bedrijf: 0", output)

    def test_negative_dutch_involvement_is_not_counted(self):
        cards = [("v1", card(org("Acme BV", "geen Nederlandse betrokkenheid")), "https://k.nl/a", "")]
        _, output, _ = self.run_main(FakeDb([], cards))
        self.assertIn("waarvan met Nederlands bedrijf: 0", output)

    def test_invalid_voorbeelden_argument_exits_two(self):
        with mock.patch("sys.argv", ["c", "--voorbeelden", "veel"]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                tool.main()
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
