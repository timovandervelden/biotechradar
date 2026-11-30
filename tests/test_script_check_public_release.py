"""Basistests voor scripts/check_public_release.py (controle van de openbare route; zonder netwerk)."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_public_release.py"
SITE = "https://biotechradar.pages.dev"
ORIGIN = "https://radar-vps.voorbeeld.ts.net/api/health"


def laad_script():
    spec = importlib.util.spec_from_file_location("script_check_public_release", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, status=200, body=b"", headers=None):
        self.status = status
        self._body = body
        self.headers = headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def meting(ms=10, kb=1.0, server_timing=None):
    return {"ms": ms, "kb": kb, "server_timing": server_timing}


def json_antwoord(data, status=200):
    return status, json.dumps(data).encode("utf-8"), "application/json", meting()


def gezonde_site(site=SITE, overschrijf=None):
    """Een nep-`get` die een gezonde openbare route nabootst. `overschrijf` mapt een pad of URL op (status, body, type, meting)."""
    overschrijf = overschrijf or {}
    standaard = {
        "/": (200, b"<script src='public-access.js'></script> RADAR_PUBLIC_ENTRY = true", "text/html", meting()),
        "/data/bronnen": (200, b"<script src='public-access.js'></script> RADAR_PUBLIC_ENTRY = true", "text/html", meting()),
        "/release.json": json_antwoord({"revision": "abc123"}),
        "/api/public-info": json_antwoord({"revision": "abc123"}),
        "/api/research/signal-cards?limit=100": json_antwoord({"cards": [{"id": 1}, {"id": 2}]}),
        "/api/research/signal-triage/catalog": json_antwoord({}),
        "/api/research/signal-feed?basis=published&sort=nl_first&limit=50&offset=0": json_antwoord({"items": [1, 2, 3]}),
        "/api/admin": (403, b"{}", "application/json", meting()),
        "/api/admin/execution/versions": (401, b"{}", "application/json", meting()),
    }

    def get(url):
        if url == ORIGIN:
            return overschrijf.get(url, (403, b"", "", meting()))
        pad = url[len(site):]
        if pad in overschrijf:
            return overschrijf[pad]
        return standaard[pad]
    return get


class HulpfunctiesTest(unittest.TestCase):
    def setUp(self):
        self.m = laad_script()

    # --- measure / timing_ms ---

    def test_measure_met_headers(self):
        m = self.m.measure(self.m.time.monotonic(), {"Server-Timing": "app;dur=5"}, b"x" * 2048)
        self.assertEqual(m["kb"], 2.0)
        self.assertEqual(m["server_timing"], "app;dur=5")
        self.assertGreaterEqual(m["ms"], 0)

    def test_measure_zonder_headers(self):
        m = self.m.measure(self.m.time.monotonic(), {}, b"")
        self.assertIsNone(m["server_timing"])
        self.assertEqual(m["kb"], 0.0)
        self.assertIsNone(self.m.measure(self.m.time.monotonic(), None, b"")["server_timing"])

    def test_timing_ms_leest_waarden(self):
        header = "app;dur=125, vps;dur=300"
        self.assertEqual(self.m.timing_ms(header, "app"), 125)
        self.assertEqual(self.m.timing_ms(header, "vps"), 300)

    def test_timing_ms_ontbrekend_of_leeg(self):
        self.assertIsNone(self.m.timing_ms("app;dur=1", "vps"))
        self.assertIsNone(self.m.timing_ms(None, "app"))
        self.assertIsNone(self.m.timing_ms("", "app"))

    def test_timing_ms_vindt_geen_deelnaam(self):
        """`myapp;dur=9` hoort niet bij `app`."""
        self.assertIsNone(self.m.timing_ms("myapp;dur=9", "app"))

    def test_timing_ms_negeert_decimalen_niet_stil(self):
        """Huidig gedrag: bij `app;dur=12.5` wordt het gehele deel gelezen."""
        self.assertEqual(self.m.timing_ms("app;dur=12.5", "app"), 12)

    # --- proxy_diagnosis ---

    def test_proxy_diagnosis_200_is_goed(self):
        self.assertIsNone(self.m.proxy_diagnosis(200, b"{}"))

    def test_proxy_diagnosis_503_geen_geheim(self):
        body = json.dumps({"error": "Proxygeheim niet ingesteld"}).encode()
        self.assertEqual(self.m.proxy_diagnosis(503, body)["cause"], "geen_geheim_in_cloudflare")

    def test_proxy_diagnosis_503_andere_fout(self):
        self.assertEqual(self.m.proxy_diagnosis(503, b"{}")["cause"], "http_503")

    def test_proxy_diagnosis_403_met_bekende_reden(self):
        for reden, hint in self.m.PROXY_HINTS.items():
            with self.subTest(reden=reden):
                diagnose = self.m.proxy_diagnosis(403, json.dumps({"reden": reden}).encode())
                self.assertEqual(diagnose, {"cause": reden, "hint": hint})

    def test_proxy_diagnosis_403_met_onbekende_reden(self):
        diagnose = self.m.proxy_diagnosis(403, b'{"reden": "nieuw"}')
        self.assertEqual(diagnose["cause"], "nieuw")
        self.assertEqual(diagnose["hint"], "Onbekende reden van de VPS.")

    def test_proxy_diagnosis_403_zonder_reden(self):
        self.assertEqual(self.m.proxy_diagnosis(403, b"{}")["cause"], "handtekening_geweigerd")

    def test_proxy_diagnosis_502(self):
        self.assertEqual(self.m.proxy_diagnosis(502, b"")["cause"], "vps_onbereikbaar")

    def test_proxy_diagnosis_onleesbare_body(self):
        self.assertEqual(self.m.proxy_diagnosis(403, b"<html>")["cause"], "handtekening_geweigerd")
        self.assertEqual(self.m.proxy_diagnosis(500, b"\xff\xfe")["cause"], "http_500")

    def test_proxy_diagnosis_json_zonder_dict_geeft_attributeerror(self):
        """Huidig gedrag: geldige JSON die geen object is (bijv. een lijst) laat het script crashen
        in plaats van een diagnose te geven."""
        with self.assertRaises(AttributeError):
            self.m.proxy_diagnosis(403, b"[1, 2]")

    # --- get ---

    def test_get_succes(self):
        antwoord = FakeResponse(200, b"hallo", {"Content-Type": "text/plain", "Server-Timing": "app;dur=3"})
        with mock.patch.object(self.m, "urlopen", return_value=antwoord) as urlopen:
            status, body, ctype, m = self.m.get("https://x.nl/")
        self.assertEqual((status, body, ctype), (200, b"hallo", "text/plain"))
        self.assertEqual(m["server_timing"], "app;dur=3")
        verzoek = urlopen.call_args.args[0]
        self.assertEqual(verzoek.get_header("User-agent"), self.m.USER_AGENT)
        self.assertEqual(verzoek.get_header("Cache-control"), "no-cache")

    def test_get_httperror_geeft_status_en_body(self):
        fout = HTTPError("https://x.nl/", 403, "Forbidden", {"Content-Type": "application/json"}, io.BytesIO(b'{"a":1}'))
        with mock.patch.object(self.m, "urlopen", side_effect=fout):
            status, body, ctype, _ = self.m.get("https://x.nl/")
        self.assertEqual((status, body, ctype), (403, b'{"a":1}', "application/json"))

    def test_get_netwerkfout_geeft_status_nul(self):
        for fout in (URLError("geen dns"), OSError("reset"), TimeoutError("traag")):
            with self.subTest(fout=type(fout).__name__):
                with mock.patch.object(self.m, "urlopen", side_effect=fout):
                    status, body, ctype, m = self.m.get("https://x.nl/")
                self.assertEqual((status, body, ctype), (0, b"", ""))
                self.assertIsNone(m["server_timing"])

    # --- render_markdown ---

    def resultaat(self, **extra):
        basis = {
            "passed": True, "site": SITE, "checked_at": "2026-01-01T00:00:00+00:00", "checks": [],
            "timings": {"/api/public-info": meting(12, 0.5, "app;dur=4, vps;dur=8"),
                        "/api/admin": meting(1, 0.1), "/api/x?limit=1": meting(3, 2.0)},
        }
        basis.update(extra)
        return basis

    def test_render_markdown_in_orde(self):
        tekst = self.m.render_markdown(self.resultaat())
        self.assertIn("## Openbare route: in orde", tekst)
        self.assertNotIn("Wat niet klopt", tekst)
        self.assertIn("| `/api/public-info` | 12 | 8 | 4 | 0.5 |", tekst)
        self.assertIn("| `/api/x` | 3 | - | - | 2.0 |", tekst)  # query weggehaald, ontbrekende timing als '-'
        self.assertNotIn("/api/admin", tekst)
        self.assertTrue(tekst.endswith("\n"))

    def test_render_markdown_storing_met_advies(self):
        checks = [
            {"name": "ok", "passed": True},
            {"name": "proxy_signature_accepted", "passed": False, "cause": "geheim_wijkt_af", "hint": "Zet het geheim."},
            {"name": "zonder_details", "passed": False},
        ]
        tekst = self.m.render_markdown(self.resultaat(passed=False, checks=checks))
        self.assertIn("## Openbare route: STORING", tekst)
        self.assertIn("- **proxy_signature_accepted** (geheim_wijkt_af): Zet het geheim.", tekst)
        self.assertIn("- **zonder_details**\n", tekst)
        self.assertNotIn("**ok**", tekst)

    def test_render_markdown_zonder_timings(self):
        tekst = self.m.render_markdown({"passed": True, "site": SITE, "checked_at": "x", "checks": []})
        self.assertIn("### Laadtijd", tekst)

    def test_render_markdown_is_deterministisch(self):
        self.assertEqual(self.m.render_markdown(self.resultaat()), self.m.render_markdown(self.resultaat()))


class MainTest(unittest.TestCase):
    def setUp(self):
        self.m = laad_script()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.map = Path(self._tmp.name)

    def draai(self, get, argv=()):
        uit = io.StringIO()
        with mock.patch.object(self.m, "get", side_effect=get), \
                mock.patch.object(sys, "argv", ["check_public_release.py", *argv]), \
                contextlib.redirect_stdout(uit):
            code = self.m.main()
        return code, json.loads(uit.getvalue())

    def check(self, resultaat, naam):
        gevonden = [c for c in resultaat["checks"] if c["name"] == naam]
        self.assertEqual(len(gevonden), 1, f"{naam}: {[c['name'] for c in resultaat['checks']]}")
        return gevonden[0]

    def test_gezonde_site_geeft_nul(self):
        code, res = self.draai(gezonde_site())
        self.assertEqual(code, 0, [c for c in res["checks"] if not c["passed"]])
        self.assertTrue(res["passed"])
        self.assertEqual(res["site"], SITE)
        self.assertTrue(self.check(res, "database_cards_present")["passed"])
        self.assertEqual(self.check(res, "database_cards_present")["count"], 2)
        self.assertEqual(self.check(res, "signal_feed_fast_enough")["items"], 3)
        self.assertTrue(self.check(res, "frontend_backend_same_commit")["passed"])
        self.assertTrue(self.check(res, "unsigned_origin_denied")["passed"])
        self.assertIn("/api/public-info", res["timings"])

    def test_oude_statische_pagina_faalt(self):
        code, res = self.draai(gezonde_site(overschrijf={"/": (200, b"<html>oud</html>", "text/html", meting())}))
        self.assertEqual(code, 1)
        self.assertFalse(self.check(res, "current_interactive_frontend")["passed"])

    def test_paginapad_zonder_radar_faalt(self):
        code, res = self.draai(gezonde_site(overschrijf={"/data/bronnen": (404, b"Not found", "text/html", meting())}))
        self.assertEqual(code, 1)
        self.assertFalse(self.check(res, "page_path_serves_frontend")["passed"])

    def test_site_onbereikbaar_faalt_netjes(self):
        def get(url):
            return 0, b"", "", meting()
        code, res = self.draai(get)
        self.assertEqual(code, 1)
        self.assertFalse(res["passed"])
        self.assertFalse(self.check(res, "current_interactive_frontend")["passed"])
        self.assertFalse(self.check(res, "frontend_backend_same_commit")["passed"])
        # Onbereikbaar admin telt niet als 'geweigerd'.
        self.assertFalse(self.check(res, "admin_denied_/api/admin")["passed"])
        hint = self.check(res, "unsigned_origin_denied")["hint"]
        self.assertIn("niet bereikbaar", hint)

    def test_openbare_admin_faalt(self):
        code, res = self.draai(gezonde_site(overschrijf={"/api/admin": (200, b"{}", "application/json", meting())}))
        self.assertEqual(code, 1)
        self.assertFalse(self.check(res, "admin_denied_/api/admin")["passed"])
        self.assertTrue(self.check(res, "admin_denied_/api/admin/execution/versions")["passed"])

    def test_afwijkende_versies_falen(self):
        code, res = self.draai(gezonde_site(overschrijf={"/api/public-info": json_antwoord({"revision": "andere"})}))
        self.assertEqual(code, 1)
        check = self.check(res, "frontend_backend_same_commit")
        self.assertFalse(check["passed"])
        self.assertEqual(check["revisions"], {"/release.json": "abc123", "/api/public-info": "andere"})

    def test_ontbrekende_revisie_faalt(self):
        code, res = self.draai(gezonde_site(overschrijf={
            "/release.json": json_antwoord({}), "/api/public-info": json_antwoord({})}))
        self.assertEqual(code, 1)
        self.assertFalse(self.check(res, "frontend_backend_same_commit")["passed"])

    def test_geen_kaarten_faalt(self):
        code, res = self.draai(gezonde_site(overschrijf={"/api/research/signal-cards?limit=100": json_antwoord({"cards": []})}))
        self.assertEqual(code, 1)
        self.assertFalse(self.check(res, "database_cards_present")["passed"])

    def test_cards_null_geeft_crash_niet(self):
        """`cards: null` mag niet crashen: de controle faalt en meldt 0 kaarten (productfix: `or []`)."""
        code, res = self.draai(gezonde_site(overschrijf={"/api/research/signal-cards?limit=100": json_antwoord({"cards": None})}))
        self.assertEqual(code, 1)
        check = self.check(res, "database_cards_present")
        self.assertFalse(check["passed"])
        self.assertEqual(check["count"], 0)

    def test_feed_items_null_geeft_geen_crash(self):
        pad = "/api/research/signal-feed?basis=published&sort=nl_first&limit=50&offset=0"
        code, res = self.draai(gezonde_site(overschrijf={pad: json_antwoord({"items": None})}))
        self.assertEqual(self.check(res, "signal_feed_fast_enough")["items"], 0)

    def test_json_lijst_in_plaats_van_object_geeft_attributeerror(self):
        """Huidig gedrag: geldige JSON die geen object is breekt het script (data.get op een lijst)."""
        with self.assertRaises(AttributeError):
            self.draai(gezonde_site(overschrijf={"/release.json": json_antwoord([1, 2])}))

    def test_trage_feed_faalt(self):
        pad = "/api/research/signal-feed?basis=published&sort=nl_first&limit=50&offset=0"
        traag = (200, b'{"items": []}', "application/json", meting(ms=self.m.SLOW_MS + 1))
        code, res = self.draai(gezonde_site(overschrijf={pad: traag}))
        self.assertEqual(code, 1)
        check = self.check(res, "signal_feed_fast_enough")
        self.assertFalse(check["passed"])
        self.assertEqual(check["limit_ms"], self.m.SLOW_MS)

    def test_feed_op_precies_de_limiet_is_goed(self):
        pad = "/api/research/signal-feed?basis=published&sort=nl_first&limit=50&offset=0"
        code, res = self.draai(gezonde_site(overschrijf={pad: (200, b'{"items": []}', "application/json", meting(ms=self.m.SLOW_MS))}))
        self.assertEqual(code, 0)

    def test_json_antwoord_met_verkeerd_type_faalt(self):
        code, res = self.draai(gezonde_site(overschrijf={"/release.json": (200, b'{"revision": "abc123"}', "text/html", meting())}))
        self.assertEqual(code, 1)
        self.assertFalse(self.check(res, "json_/release.json")["passed"])

    def test_geen_json_in_body_geeft_geen_crash(self):
        code, res = self.draai(gezonde_site(overschrijf={"/api/research/signal-triage/catalog": (200, b"<html>", "application/json", meting())}))
        self.assertEqual(code, 0)

    def test_proxy_geheim_mist_geeft_diagnose_in_check(self):
        body = json.dumps({"reden": "geheim_wijkt_af"}).encode()
        code, res = self.draai(gezonde_site(overschrijf={"/api/public-info": (403, body, "application/json", meting())}))
        self.assertEqual(code, 1)
        check = self.check(res, "proxy_signature_accepted")
        self.assertFalse(check["passed"])
        self.assertEqual(check["cause"], "geheim_wijkt_af")
        self.assertIn("RADAR_PUBLIC_PROXY_SECRET", check["hint"])

    def test_expect_vergelijkt_met_sha(self):
        code, res = self.draai(gezonde_site(), ["--expect", "abc123"])
        self.assertEqual(code, 0)
        self.assertTrue(self.check(res, "expected_commit")["passed"])
        code, res = self.draai(gezonde_site(), ["--expect", "andere"])
        self.assertEqual(code, 1)
        self.assertFalse(self.check(res, "expected_commit")["passed"])

    def test_zonder_expect_geen_expected_commit_check(self):
        _, res = self.draai(gezonde_site())
        self.assertNotIn("expected_commit", [c["name"] for c in res["checks"]])

    def test_ongetekende_vps_toegang_faalt_met_hint(self):
        code, res = self.draai(gezonde_site(overschrijf={ORIGIN: (200, b"ok", "", meting())}))
        self.assertEqual(code, 1)
        check = self.check(res, "unsigned_origin_denied")
        self.assertFalse(check["passed"])
        self.assertIn("zonder handtekening", check["hint"])

    def test_ts_net_site_slaat_ongetekende_controle_over(self):
        site = "https://radar-vps.voorbeeld.ts.net:10000"
        code, res = self.draai(gezonde_site(site=site), ["--site", site])
        self.assertEqual(code, 0)
        self.assertNotIn("unsigned_origin_denied", [c["name"] for c in res["checks"]])

    def test_markdown_wordt_toegevoegd_en_niet_overschreven(self):
        pad = self.map / "samenvatting.md"
        pad.write_text("bestaand\n", encoding="utf-8")
        self.draai(gezonde_site(), ["--markdown", str(pad)])
        self.draai(gezonde_site(), ["--markdown", str(pad)])
        tekst = pad.read_text(encoding="utf-8")
        self.assertTrue(tekst.startswith("bestaand\n"))
        self.assertEqual(tekst.count("## Openbare route: in orde"), 2)

    def test_artifact_wordt_geschreven_met_aanmaak_van_mappen(self):
        pad = self.map / "diep" / "map" / "resultaat.json"
        code, res = self.draai(gezonde_site(), ["--artifact", str(pad)])
        opgeslagen = json.loads(pad.read_text(encoding="utf-8"))
        self.assertEqual(opgeslagen, res)
        self.assertEqual(code, 0)

    def test_resultaat_bevat_tijdstip_en_is_json(self):
        _, res = self.draai(gezonde_site())
        self.assertIn("checked_at", res)
        self.assertTrue(res["checked_at"].endswith("+00:00"))

    def test_main_doet_geen_echte_netwerkaanroep_met_mock(self):
        """Veiligheidsnet: urlopen mag niet worden aangeroepen wanneer get is vervangen."""
        with mock.patch.object(self.m, "urlopen", side_effect=AssertionError("netwerk!")):
            code, _ = self.draai(gezonde_site())
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
