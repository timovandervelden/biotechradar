"""Het proxygeheim: VPS-hulpscript, oorzaakcodes van de handtekeningcontrole en de foutreden van de ingang.

python -m unittest tests.test_proxy_secret -v
"""
import contextlib
import importlib.util
import io
import json
import os
import stat
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path

from src.radar_app.public_gateway import create_public_gateway
from src.radar_app.server import _proxy_signature_problem, _valid_proxy_signature

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("proxy_secret", ROOT / "scripts" / "proxy_secret.py")
proxy_secret = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proxy_secret)


class SignatureProblemTest(unittest.TestCase):
    def test_script_and_server_agree_on_the_token(self):
        self.assertIsNone(_proxy_signature_problem(proxy_secret.sign("geheim"), "geheim"))
        self.assertTrue(_valid_proxy_signature(proxy_secret.sign("geheim"), "geheim"))

    def test_every_cause_has_its_own_code(self):
        now = int(time.time())
        token = proxy_secret.sign("geheim", now)
        self.assertEqual(_proxy_signature_problem(token, "ander"), "geheim_wijkt_af")
        self.assertEqual(_proxy_signature_problem(None, "geheim"), "handtekening_ontbreekt")
        self.assertEqual(_proxy_signature_problem("onzin", "geheim"), "handtekening_onleesbaar")
        self.assertEqual(_proxy_signature_problem(token, None), "geen_geheim_op_server")
        self.assertEqual(_proxy_signature_problem(token, "geheim", now=now + 61), "verlopen_klok_wijkt_af")
        self.assertEqual(_proxy_signature_problem(token, "geheim", now=now - 400), "te_lang_geldig")


class EnvFileTest(unittest.TestCase):
    def test_parse_reads_like_systemd(self):
        values = proxy_secret.parse_env('# opmerking\n\nA=1\nB = "twee"\nC=\'drie\'\nD=x=y\nkapot\n')
        self.assertEqual(values, {"A": "1", "B": "twee", "C": "drie", "D": "x=y"})

    def test_new_name_wins_over_old_name_like_the_server(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "radar.env"
            path.write_text("RADAR_NETLIFY_PROXY_SECRET=oud\nRADAR_PUBLIC_PROXY_SECRET=nieuw\n", encoding="utf-8")
            self.assertEqual(proxy_secret.read_secret(path), ("RADAR_PUBLIC_PROXY_SECRET", "nieuw"))
            path.write_text("RADAR_NETLIFY_PROXY_SECRET=oud\n", encoding="utf-8")
            self.assertEqual(proxy_secret.read_secret(path), ("RADAR_NETLIFY_PROXY_SECRET", "oud"))
            path.write_text("ANDERS=1\n", encoding="utf-8")
            self.assertEqual(proxy_secret.read_secret(path), (None, None))

    def test_rotate_keeps_other_settings_removes_old_names_and_locks_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "radar.env"
            path.write_text("KEEP=1\nRADAR_NETLIFY_PROXY_SECRET=oud\nRADAR_PUBLIC_PROXY_SECRET=ook-oud\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(proxy_secret.main(["rotate", "--env-file", str(path), "--no-restart"]), 0)
            name, secret = proxy_secret.read_secret(path)
            self.assertEqual(name, "RADAR_PUBLIC_PROXY_SECRET")
            self.assertGreaterEqual(len(secret), 40)
            self.assertNotIn("oud", path.read_text(encoding="utf-8").replace("KEEP", ""))
            self.assertIn("KEEP=1", path.read_text(encoding="utf-8"))
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertIn(secret, out.getvalue())  # eenmalig getoond, om in Cloudflare te plakken


class GatewayReasonTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = Path(self.folder.name) / "radar.env"

    def gateway(self, secret):
        server = create_public_gateway(
            address=("127.0.0.1", 0), upstream=("127.0.0.1", 9), secret=secret, state_path=Path(self.folder.name) / "state.sqlite3",
            signature_validator=_valid_proxy_signature, signature_problem=_proxy_signature_problem, revision="abc1234def")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def get(self, port, token=None):
        connection = HTTPConnection("127.0.0.1", port, timeout=10)
        connection.request("GET", "/api/public-info", headers={"X-Radar-Proxy-Sign": token} if token else {})
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    def test_403_names_the_cause_without_changing_the_message(self):
        port = self.gateway("vps-geheim")
        status, body = self.get(port)
        self.assertEqual((status, body["error"], body["reden"]), (403, "De beveiligde koppeling met de onderzoeksserver werkt nu niet. Probeer het later opnieuw.", "handtekening_ontbreekt"))
        status, body = self.get(port, proxy_secret.sign("cloudflare-geheim"))
        self.assertEqual((status, body["reden"]), (403, "geheim_wijkt_af"))
        self.assertNotIn("vps-geheim", json.dumps(body))
        self.assertNotIn("cloudflare-geheim", json.dumps(body))
        status, body = self.get(port, proxy_secret.sign("vps-geheim"))
        self.assertEqual((status, body["revision"]), (200, "abc1234def"))

    def test_check_passes_when_file_and_service_share_the_secret(self):
        self.env.write_text("RADAR_NETLIFY_PROXY_SECRET=vps-geheim\n", encoding="utf-8")
        port = self.gateway("vps-geheim")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(proxy_secret.main(["check", "--env-file", str(self.env), "--port", str(port)]), 0)
        self.assertIn("ondertekend verzoek wordt geaccepteerd", out.getvalue())
        self.assertIn("zonder handtekening wordt geweigerd", out.getvalue())

    def test_check_fails_and_names_the_cause_when_the_service_runs_another_secret(self):
        self.env.write_text("RADAR_PUBLIC_PROXY_SECRET=bestand\n", encoding="utf-8")
        port = self.gateway("service")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(proxy_secret.main(["check", "--env-file", str(self.env), "--port", str(port)]), 1)
        self.assertIn("geheim_wijkt_af", out.getvalue())


if __name__ == "__main__":
    unittest.main()
