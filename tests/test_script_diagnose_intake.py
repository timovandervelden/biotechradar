"""Tests voor scripts/diagnose_intake.py: alleen-lezen diagnose via de openbare route, zonder netwerk."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "diagnose_intake.py"
spec = importlib.util.spec_from_file_location("diagnose_intake_under_test", SCRIPT)
diagnose = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnose)


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class GetTests(unittest.TestCase):
    def test_returns_status_and_parsed_json(self):
        seen = {}

        def fake_urlopen(request, timeout):
            seen["url"] = request.full_url
            seen["accept"] = request.get_header("Accept")
            seen["timeout"] = timeout
            return FakeResponse(json.dumps({"ok": True}).encode())

        with mock.patch.object(diagnose.urllib.request, "urlopen", fake_urlopen):
            status, body = diagnose.get("https://site.example/", "/api/x")
        self.assertEqual((status, body), (200, {"ok": True}))
        self.assertEqual(seen["url"], "https://site.example/api/x")  # dubbele slash wordt voorkomen
        self.assertEqual(seen["accept"], "application/json")
        self.assertEqual(seen["timeout"], 60)

    def test_http_error_returns_code_and_truncated_body(self):
        error = urllib.error.HTTPError("u", 502, "bad", {}, io.BytesIO(("x" * 900).encode()))
        with mock.patch.object(diagnose.urllib.request, "urlopen", side_effect=error):
            status, body = diagnose.get("https://site.example", "/api/x")
        self.assertEqual(status, 502)
        self.assertEqual(len(body["error"]), 500)

    def test_network_error_returns_zero_with_error_type(self):
        with mock.patch.object(diagnose.urllib.request, "urlopen", side_effect=TimeoutError("traag")):
            status, body = diagnose.get("https://site.example", "/api/x")
        self.assertEqual(status, 0)
        self.assertEqual(body, {"error": "TimeoutError: traag"})

    def test_invalid_json_is_reported_as_error_not_raised(self):
        with mock.patch.object(diagnose.urllib.request, "urlopen", return_value=FakeResponse(b"<html>")):
            status, body = diagnose.get("https://site.example", "/api/x")
        self.assertEqual(status, 0)
        self.assertIn("JSONDecodeError", body["error"])


class ShortListTests(unittest.TestCase):
    def test_limits_lists_and_passes_other_values(self):
        self.assertEqual(diagnose.short_list(list(range(10)), 3), [0, 1, 2])
        self.assertEqual(diagnose.short_list([], 3), [])
        self.assertIsNone(diagnose.short_list(None))
        self.assertEqual(diagnose.short_list("abc", 1), "abc")


def router(routes: dict):
    """Nep voor get(): kies de eerste route waarvan het pad begint met de sleutel."""

    def fake_get(site, path):
        for prefix, answer in routes.items():
            if path.startswith(prefix):
                return answer
        return 404, {"error": "niet gevonden"}

    return fake_get


class DescribeRunTests(unittest.TestCase):
    def describe(self, status, run):
        with mock.patch.object(diagnose, "get", return_value=(status, run)):
            return diagnose.describe_run("https://site.example", "run-1")

    def test_http_failure_returns_only_id_and_status(self):
        self.assertEqual(self.describe(500, {"error": "kapot"}), {"run_id": "run-1", "status": 500})

    def test_non_dict_body_returns_only_id_and_status(self):
        self.assertEqual(self.describe(200, ["niet", "een", "dict"]), {"run_id": "run-1", "status": 200})

    def test_chunked_raw_response_reads_model_output(self):
        run = {"status": "failed", "error": "mislukt", "attempts": [{"error": f"e{i}"} for i in range(6)],
               "frozen_input": {"schema_version": "v1", "chunked_execution": {"x": 1}, "passages": [{"id": f"p{i}"} for i in range(6)] + ["geen dict"],
                                "model": {"id": "m", "model_id": "mm", "extra": "negeren"}, "configuration": {"max_retries": 2, "overig": 1}},
               "raw_response": {"_format": "bounded-source-chunk-v1", "model_output": {"source_assessment": {"document_type": "nieuws"}, "coverage": "volledig"}}}
        described = self.describe(200, run)
        self.assertEqual(described["attempt_errors"], ["e2", "e3", "e4", "e5"])
        self.assertTrue(described["chunked"])
        self.assertEqual(described["passages"], {"count": 6, "first": ["p0", "p1", "p2", "p3"], "last": ["p4", "p5"]})
        self.assertEqual(described["model"], {"id": "m", "model_id": "mm", "provider": None, "max_output_tokens": None, "reasoning_effort": None})
        self.assertEqual(described["configuration"]["max_retries"], 2)
        self.assertEqual(described["document_type"], "nieuws")
        self.assertEqual(described["coverage"], "volledig")
        self.assertEqual(described["output_keys"], ["coverage", "source_assessment"])

    def test_raw_content_dict_is_used_directly(self):
        described = self.describe(200, {"raw_response": {"content": {"source_assessment": "tekst"}}})
        self.assertEqual(described["document_type"], "tekst")
        self.assertEqual(described["raw_keys"], ["content"])

    def test_raw_text_with_valid_json_is_parsed(self):
        described = self.describe(200, {"raw_response": {"content": json.dumps({"coverage": "deels"})}})
        self.assertEqual(described["coverage"], "deels")
        self.assertNotIn("text_start", described)

    def test_raw_text_that_is_not_json_shows_start_and_end(self):
        text = "A" * 400 + "B" * 400
        described = self.describe(200, {"raw_response": text})
        self.assertEqual(described["raw_type"], "str")
        self.assertIsNone(described["raw_keys"])
        self.assertEqual(len(described["text_start"]), 300)
        self.assertTrue(described["text_end"].endswith("B"))
        self.assertEqual(len(described["text_end"]), 200)

    def test_missing_everything_does_not_crash(self):
        described = self.describe(200, {})
        self.assertEqual(described["passages"]["count"], 0)
        self.assertEqual(described["raw_type"], "NoneType")
        self.assertFalse(described["chunked"])
        self.assertEqual(described["attempt_errors"], [])

    def test_non_dict_model_is_passed_through(self):
        described = self.describe(200, {"frozen_input": {"model": "naam-als-tekst"}})
        self.assertEqual(described["model"], "naam-als-tekst")


DAILY = {
    "today": "2026-10-01", "auto": True, "limit": 10, "used_today": 3, "remaining_today": 7, "pending": 4, "fresh_pending": 2,
    "max_age_days": 14, "skipped": 0, "running": False, "triage_configured": True,
    "progress": {"failed_run_ids": ["r1", "r2", "r3", "r4"]},
    "runs": [
        {"started_at": "s", "finished_at": "f", "status": "done", "trigger": "auto", "intake_date": "2026-10-01",
         "selected": [1, 2], "carded": [1], "triaged": [], "failed": [
             {"step": "extract", "reason": "timeout na 30 s"}, {"step": "extract", "reason": "timeout na 45 s"},
             {"step": "triage", "error": "kapot"}, {"step": "triage"}], "note": "n", "error": None},
        {"intake_date": "2026-09-30"},
    ],
}
OVERVIEW = {
    "last_sync": "2026-10-01T05:00:00Z",
    "daily": [{"day": f"2026-09-{i:02d}", "total": i, "in_scope": 1, "extra": "negeren"} for i in range(1, 10)],
    "totals": {"articles": 100, "last_24h": 5, "last_24h_in_scope": 2, "overig": 1},
}


class MainTests(unittest.TestCase):
    def run_main(self, routes, argv=None):
        out = io.StringIO()
        with mock.patch.object(diagnose, "get", router(routes)), mock.patch("sys.argv", ["diagnose_intake.py", *(argv or [])]), \
                contextlib.redirect_stdout(out):
            code = diagnose.main()
        return code, json.loads(out.getvalue())

    def full_routes(self):
        feed = {"total": 2, "items": [{"published_at": "p", "arrived_at": "a", "title": "T", "extra": 1}]}
        return {
            "/api/public-info": (200, {"revision": "abc123"}),
            "/api/research/daily-intake": (200, DAILY),
            "/api/research/intake-overview": (200, OVERVIEW),
            "/api/research/signal-feed?basis=published": (200, feed),
            "/api/research/signal-feed?basis=arrival": (200, feed),
            "/api/ai-overview": (200, {"steps": [{"step": "extract", "status": "ok", "model_id": "m", "secret": "negeren"}]}),
            "/api/research/signal-card-runs/": (200, {"status": "failed"}),
        }

    def test_full_report(self):
        code, report = self.run_main(self.full_routes())
        self.assertEqual(code, 0)
        self.assertEqual(report["vps_revision"], "abc123")
        self.assertEqual(report["daily_intake"]["limit"], 10)
        self.assertEqual(report["daily_runs"][0]["selected"], 2)
        self.assertEqual(report["daily_runs"][0]["failed"], 4)
        self.assertEqual(len(report["daily_runs"]), 2)
        # getallen in foutteksten worden samengevoegd
        self.assertEqual(report["failure_reasons"][0]["reasons"]["extract: timeout na N s"], 2)
        self.assertIn("triage: onbekend", report["failure_reasons"][0]["reasons"])
        self.assertEqual(report["failure_reasons"][1]["reasons"], {})
        self.assertEqual(report["failed_example_full"], {"step": "extract", "reason": "timeout na 30 s"})
        self.assertEqual(len(report["arrivals_last_days"]), 7)  # alleen de laatste zeven dagen
        self.assertNotIn("extra", report["arrivals_last_days"][0])
        self.assertEqual(report["totals"], {"articles": 100, "last_24h": 5, "last_24h_in_scope": 2})
        self.assertEqual(report["signal_feed_published"]["newest"], [{"published_at": "p", "arrived_at": "a", "title": "T"}])
        self.assertEqual(report["ai_steps"][0]["step"], "extract")
        self.assertNotIn("secret", report["ai_steps"][0])
        self.assertEqual(len(report["failed_run_structure"]), 3)  # hoogstens drie mislukte runs

    def test_everything_unreachable_still_gives_a_report(self):
        routes = {"/api": (0, {"error": "ConnectionError: weg"})}
        code, report = self.run_main(routes, ["--site", "https://x.example"])
        self.assertEqual(code, 0)
        self.assertIsNone(report["vps_revision"])
        self.assertEqual(report["daily_intake_error"], {"status": 0, "error": "ConnectionError: weg"})
        self.assertEqual(report["overview_error"]["status"], 0)
        self.assertEqual(report["signal_feed_published"]["error"], "ConnectionError: weg")
        self.assertEqual(report["signal_feed_published"]["newest"], [])
        self.assertEqual(report["ai_steps"], [])
        self.assertEqual(report["failed_run_structure"], [])

    def test_site_argument_is_used(self):
        sites = []

        def fake_get(site, path):
            sites.append(site)
            return 0, {"error": "x"}

        with mock.patch.object(diagnose, "get", fake_get), mock.patch("sys.argv", ["d", "--site", "https://eigen.example"]), \
                contextlib.redirect_stdout(io.StringIO()):
            diagnose.main()
        self.assertEqual(set(sites), {"https://eigen.example"})

    def test_default_site_is_public_pages(self):
        sites = []

        def fake_get(site, path):
            sites.append(site)
            return 0, {}

        with mock.patch.object(diagnose, "get", fake_get), mock.patch("sys.argv", ["d"]), contextlib.redirect_stdout(io.StringIO()):
            diagnose.main()
        self.assertEqual(set(sites), {"https://biotechradar.pages.dev"})

    def test_script_only_uses_get_requests(self):
        """Alleen-lezen: het script bouwt geen verzoek met data of een andere methode."""
        methods = []

        def fake_urlopen(request, timeout):
            methods.append((request.get_method(), request.data))
            return FakeResponse(b"{}")

        with mock.patch.object(diagnose.urllib.request, "urlopen", fake_urlopen), mock.patch("sys.argv", ["d"]), \
                contextlib.redirect_stdout(io.StringIO()):
            diagnose.main()
        self.assertTrue(methods)
        self.assertEqual({m for m, _ in methods}, {"GET"})
        self.assertEqual({d for _, d in methods}, {None})

    def test_help_exits_zero_and_bad_option_exits_two(self):
        with mock.patch("sys.argv", ["d", "--onbekend"]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                diagnose.main()
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
