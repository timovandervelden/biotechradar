"""Repeatable HTTP E2E evidence: python -m unittest tests.test_public_gateway -v."""
import concurrent.futures
import http.client
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from radar_app.public_gateway import create_public_gateway


class GatewayHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / "transport.sqlite"
        self.calls = []
        self.release = threading.Event()
        self.release.set()
        self.entered = threading.Event()
        self.backend_status, self.backend_body = 201, b'{ "saved": true }'
        self.disconnect = False
        owner = self

        class Backend(BaseHTTPRequestHandler):
            def do_GET(self):
                self.do_POST()

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                owner.calls.append((self.command, self.path, dict(self.headers), body))
                owner.entered.set()
                owner.release.wait(getattr(owner, "backend_wait", 10))
                if owner.disconnect:
                    self.close_connection = True
                    return
                try:
                    self.send_response(owner.backend_status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(owner.backend_body)))
                    self.end_headers()
                    self.wfile.write(owner.backend_body)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

            def log_message(self, *args):
                pass

        self.backend = ThreadingHTTPServer(("127.0.0.1", 0), Backend)
        threading.Thread(target=self.backend.serve_forever, daemon=True).start()
        self.addCleanup(self.backend.server_close)
        self.addCleanup(self.backend.shutdown)
        self.addCleanup(self.release.set)
        self.gateway = self.start_gateway()
        self.address = self.gateway.server_address

    def start_gateway(self):
        server = create_public_gateway(
            address=("127.0.0.1", 0), upstream=self.backend.server_address,
            secret="internal-secret", state_path=self.state,
            signature_validator=lambda token, secret: token == "signed" and secret == "internal-secret",
            revision="test-revision")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def request(self, method="GET", path="/api/research/signal-cards", body=None, headers=None):
        conn = http.client.HTTPConnection(*self.address, timeout=5)
        try:
            conn.request(method, path, body, {"X-Radar-Proxy-Sign": "signed", **(headers or {})})
            response = conn.getresponse()
            result = response.status, response.read(), dict(response.getheaders())
            self.assertEqual(result[2].get("Cache-Control"), "no-store")
            self.assertTrue(result[2].get("Content-Type", "").startswith("application/json"))
            return result
        finally:
            conn.close()

    def post(self, key=None, body=b"{}", path="/api/research/placements/check"):
        return self.request("POST", path, body, {"X-Radar-Request-Id": key or str(uuid4())})

    def finish(self, key):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = self.request(path="/api/public-jobs/" + key)
            if json.loads(result[1]).get("public_job_id") != key or result[0] != 202:
                return result
            time.sleep(.01)
        self.fail("Public job did not complete")

    def test_signature_metadata_and_trusted_headers(self):
        for token in ("", "invalid"):
            self.assertEqual(self.request(headers={"X-Radar-Proxy-Sign": token})[0], 403)
            self.assertEqual(self.request(path="/api/health", headers={"X-Radar-Proxy-Sign": token})[0], 403)
        self.assertEqual(self.calls, [])
        info = self.request(path="/api/public-info", headers={"X-Radar-Proxy-Sign": ""})
        self.assertEqual(info[0], 403)
        info = self.request(path="/api/public-info")
        self.assertEqual(info[0], 200)
        self.assertEqual(json.loads(info[1])["revision"], "test-revision")
        self.assertNotIn(b"internal-secret", info[1])
        self.backend_status = 200
        result = self.request(path="/api/research/signal-cards?limit=20", headers={
            "Authorization": "attacker", "Cookie": "private", "Origin": "https://evil.example",
            "X-Radar-Public-Request": "forged"})
        self.assertEqual(result[:2], (200, self.backend_body))
        _, path, headers, _ = self.calls[0]
        self.assertEqual(path, "/api/research/signal-cards?limit=20")
        self.assertEqual(headers["X-Radar-Public-Request"], "internal-secret")
        self.assertEqual(headers["Origin"], "https://biotechradar.pages.dev")
        for name in ("Authorization", "Cookie", "X-Radar-Proxy-Sign"):
            self.assertNotIn(name, headers)

    def test_denied_routes_and_traversal_never_reach_backend(self):
        routes = ["/api/admin", "/api/admin/context/cards/x", "/api/research/source-inventory",
                  "/api/research/source-records/x", "/api/research/source-versions/x/raw",
                  "/api/research/full-corpus", "/api/research/test-content", "/api/research/development-batches",
                  "/api/research/development-cycles", "/api/research/developments/x/timeline",
                  "/api/research/developments", "/api/research/development-overview", "/api/research/cross-sections",
                  "/api/research/inspections/development_proposal/x", "/api/research/inspections/context_result/x",
                  "/api/research/article-batches", "/api/research/signal-card-runs",
                  "/api/research/signal-triage/batch", "/api/research/baselines/demo",
                  "/api/research/signal-cards/../source-inventory",
                  "/api/research/signals/%252e%252e/context-research/transition",
                  "/api/research/signals/a%2fb/context-research/transition",
                  "/api/research/signals/../context-research/transition",
                  "/api/research/signal-cards;admin", "/api/public-jobs",
                  "/api/context-library", "/api/research/context-batches",
                  "/api/research/signals/x/context-research/transition",
                  "/api/research/temporary-open-questions/abandon",
                  "/api/research/unknown"]
        for method in ("GET", "POST"):
            for path in routes:
                with self.subTest(method=method, path=path):
                    self.assertEqual(self.request(method, path, b"{}")[0], 403)
        for path in ("identities", "identities/merge", "canonical-events/x/merge", "baselines", "baselines/x/decision"):
            self.assertEqual(self.post(path="/api/research/" + path)[0], 403)
        self.assertEqual(self.request("DELETE")[0], 405)
        self.assertEqual(self.calls, [])

    def test_explicit_read_and_write_routes(self):
        reads = ["/api/health", "/api/ai-overview", "/api/transitiekaart"] + [
            "/api/research/" + path for path in (
                "source-overview", "source-articles",
                "signal-card-runs/run-1", "signal-triage/catalog",
                "signal-cards", "objects/card-1",
                "reviews",
                "inspections/signal_card/card-1", "inspections/event_mention/event-1",
                "jobs/job-1", "briefing-lab/overzicht", "briefing-lab/briefing")]
        for path in reads:
            self.assertEqual(self.request(path=path)[0], 201, path)
        writes = ["reviews", "signal-triage/labels",
                  "briefing-lab/briefing", "briefing-lab/briefing/schatting"]
        for path in writes:
            key = str(uuid4())
            body = b"{}"
            self.assertEqual(self.post(key, body, path="/api/research/" + path)[0], 202, path)
            self.assertEqual(self.finish(key)[0], 201, path)

    def test_invalid_signature_callback_and_ambiguous_framing_fail_closed(self):
        for headers in ({"Transfer-Encoding": "chunked"}, {"Content-Length": "-1"}):
            self.assertEqual(self.request("POST", "/api/research/reviews", b"", headers)[0], 400)
        self.assertEqual(self.calls, [])

    def test_creates_state_parent_and_uses_keyed_fingerprint(self):
        self.state = Path(self.temp.name) / "absent" / "transport" / "jobs.sqlite"
        self.gateway = self.start_gateway()
        self.address = self.gateway.server_address
        key = str(uuid4())
        self.post(key)
        self.finish(key)
        unkeyed = hashlib.sha256(b"/api/research/placements/check\0{}").hexdigest().encode()
        self.assertNotIn(unkeyed, self.state.read_bytes())

    def test_response_expires_after_24h_but_idempotency_tombstone_remains(self):
        key = str(uuid4())
        self.backend_body = b'{"value":"expire-private-response-marker"}'
        self.post(key)
        self.finish(key)
        with patch("radar_app.public_gateway.time.time", return_value=time.time() + 86401):
            self.assertEqual(self.request(path="/api/public-jobs/" + key)[0], 503)
            self.assertEqual(self.post(key)[0], 503)
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn(b"expire-private-response-marker", self.state.read_bytes())

    def test_get_concurrency_is_capped_at_16(self):
        self.release.clear()
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            jobs = [pool.submit(self.request) for _ in range(16)]
            try:
                deadline = time.monotonic() + 4
                while len(self.calls) < 16 and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertEqual(len(self.calls), 16)
                self.assertEqual(self.request()[0], 429)
                self.assertEqual(len(self.calls), 16)
            finally:
                self.release.set()
            self.assertTrue(all(job.result()[0] == 201 for job in jobs))

    def test_get_timeout_is_15_seconds(self):
        self.release.clear()
        self.backend_wait = 20
        connection = http.client.HTTPConnection(*self.address, timeout=18)
        try:
            started = time.monotonic()
            connection.request("GET", "/api/health", headers={"X-Radar-Proxy-Sign": "signed"})
            response = connection.getresponse()
            self.assertEqual(response.status, 503)
            self.assertLess(time.monotonic() - started, 18)
            response.read()
        finally:
            connection.close()
            self.release.set()

    def test_async_original_status_bytes_including_backend_202_and_errors(self):
        for status, body in [(201, b'{ "saved": true }'), (202, b'{"job_id":"backend-id"}'),
                             (422, b'{"error": "ongeldig"}')]:
            self.backend_status, self.backend_body = status, body
            self.release.clear()
            key = str(uuid4())
            initial = self.post(key)
            self.assertEqual(initial[0], 202)
            self.assertEqual(json.loads(initial[1]), {"public_job_id": key, "status": "running"})
            self.assertEqual(self.request(path="/api/public-jobs/" + key)[0], 202)
            self.release.set()
            self.assertEqual(self.finish(key)[:2], (status, body))

    def test_idempotency_concurrent_duplicates_conflicts_and_completed_restart(self):
        self.release.clear()
        key = str(uuid4())
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.post(key), range(8)))
        self.assertTrue(all(result[0] == 202 for result in results))
        self.assertTrue(self.entered.wait(2))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.post(key, b'{"different":true}')[0], 409)
        self.assertEqual(self.post(key, path="/api/research/reviews")[0], 409)
        self.release.set()
        expected = self.finish(key)[:2]
        self.gateway.shutdown()
        self.gateway.server_close()
        self.gateway = self.start_gateway()
        self.address = self.gateway.server_address
        self.assertEqual(self.post(key)[:2], expected)
        self.assertEqual(len(self.calls), 1)

    def test_restart_running_is_uncertain_and_never_replayed(self):
        self.gateway.shutdown()
        self.gateway.server_close()
        script = ("from radar_app.public_gateway import create_public_gateway; "
                  "import sys; s=create_public_gateway(address=('127.0.0.1',0), "
                  "upstream=('127.0.0.1',int(sys.argv[2])), secret='internal-secret', "
                  "state_path=sys.argv[1],signature_validator=lambda t,s:t=='signed'); "
                  "print(s.server_address[1],flush=True); s.serve_forever()")
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
        process = subprocess.Popen([sys.executable, "-u", "-c", script, str(self.state),
                                    str(self.backend.server_port)], stdout=subprocess.PIPE, env=env, text=True)
        try:
            self.address = ("127.0.0.1", int(process.stdout.readline()))
            self.release.clear()
            key = str(uuid4())
            self.assertEqual(self.post(key, b'{"private_request_marker":true}')[0], 202)
            self.assertTrue(self.entered.wait(2))
        finally:
            process.kill()
            process.wait(timeout=5)
            process.stdout.close()
        self.gateway = self.start_gateway()
        self.address = self.gateway.server_address
        self.assertEqual(self.finish(key)[0], 503)
        self.assertEqual(json.loads(self.finish(key)[1])["status"], "uncertain")
        self.assertEqual(self.post(key, b'{"private_request_marker":true}')[0], 503)
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn(b"private_request_marker", self.state.read_bytes())
        self.assertNotIn(b"internal-secret", self.state.read_bytes())

    def test_pending_body_response_limits_and_transport_failure(self):
        self.release.clear()
        keys = [str(uuid4()), str(uuid4())]
        for key in keys:
            self.assertEqual(self.post(key)[0], 202)
        self.assertEqual(self.post()[0], 429)
        self.release.set()
        for key in keys:
            self.finish(key)
        self.assertEqual(self.request("POST", "/api/research/reviews", b"",
                                      {"Content-Length": str(1024 * 1024 + 1)})[0], 413)
        self.assertEqual(self.post(body=b"not-json")[0], 400)
        self.backend_body = b'"' + b"x" * (8 * 1024 * 1024) + b'"'
        key = str(uuid4())
        self.post(key)
        self.assertEqual(self.finish(key)[0], 503)
        before = len(self.calls)
        self.assertEqual(self.post(key)[0], 503)
        self.assertEqual(len(self.calls), before)
        self.disconnect = True
        key = str(uuid4())
        self.post(key)
        self.assertEqual(self.finish(key)[0], 503)
        self.assertEqual(self.request()[0], 503)

    def test_human_decisions_do_not_wait_for_model_runs(self):
        self.release.clear()
        keys = [str(uuid4()), str(uuid4())]
        for key in keys:
            self.assertEqual(self.post(key)[0], 202)
        self.assertEqual(self.post()[0], 429)
        review = str(uuid4())
        self.assertEqual(self.post(review, path="/api/research/reviews")[0], 202)
        self.release.set()
        for key in [*keys, review]:
            self.assertEqual(self.finish(key)[0], 201)

    def test_hourly_rate_persists_and_duplicates_do_not_consume_slots(self):
        for _ in range(30):
            key = str(uuid4())
            self.assertEqual(self.post(key)[0], 202)
            self.finish(key)
        self.assertEqual(self.post(key)[0], 201)
        self.assertEqual(self.post()[0], 429)
        self.gateway.shutdown()
        self.gateway.server_close()
        self.gateway = self.start_gateway()
        self.address = self.gateway.server_address
        self.assertEqual(self.post()[0], 429)
        self.assertEqual(len(self.calls), 30)

    def test_generated_and_invalid_ids_missing_job_and_configuration(self):
        initial = self.request("POST", "/api/research/reviews", b"{}")
        self.assertEqual(initial[0], 202)
        key = json.loads(initial[1])["public_job_id"]
        self.assertEqual(self.finish(key)[0], 201)
        self.assertEqual(self.post("invalid")[0], 400)
        self.assertEqual(self.request(path="/api/public-jobs/" + str(uuid4()))[0], 404)
        with self.assertRaises(ValueError):
            create_public_gateway(address=("0.0.0.0", 0), upstream=self.backend.server_address,
                                  secret="x", state_path=self.state, signature_validator=lambda *_: True)


class DirectGatewayTests(unittest.TestCase):
    """Direct mode: Funnel or tunnel in front, no proxy. Same route list, UI from the checkout."""
    setUp, request, post, finish = GatewayHTTPTests.setUp, GatewayHTTPTests.request, GatewayHTTPTests.post, GatewayHTTPTests.finish

    def start_gateway(self):
        server = create_public_gateway(
            address=("127.0.0.1", 0), upstream=self.backend.server_address,
            secret="internal-secret", state_path=self.state, signature_validator=None,
            revision="test-revision", direct=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def page(self, path):
        conn = http.client.HTTPConnection(*self.address, timeout=5)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            return response.status, response.read(), dict(response.getheaders())
        finally:
            conn.close()

    def test_serves_public_ui_from_checkout_with_flag(self):
        status, body, headers = self.page("/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertIn(b"window.RADAR_PUBLIC_ENTRY = true;", body)
        self.assertLess(body.index(b"RADAR_PUBLIC_ENTRY"), body.index(b'src="/radar.js"'))
        scripts = re.findall(r'<script src="([^"]+)"', body.decode())
        self.assertIn("/followed.js", scripts)
        for path in scripts:
            with self.subTest(path=path):
                status, body, headers = self.page(path)
                self.assertEqual((status, headers["Content-Type"]), (200, "text/javascript; charset=utf-8"))
                self.assertTrue(body)
        # De briefing is een eigen pagina; in het frame van de radar en los draait zij ook in de publieke stand.
        status, body, headers = self.page("/briefing")
        self.assertEqual((status, body.count(b"window.RADAR_PUBLIC_ENTRY = true;")), (200, 1))
        self.assertEqual(self.page("/briefing.js")[0], 200)
        # De graaf staat in een frame op Database → Graaf; ook die pagina draait in de publieke stand.
        status, body, headers = self.page("/graph-lab")
        self.assertEqual((status, body.count(b"window.RADAR_PUBLIC_ENTRY = true;")), (200, 1))
        self.assertEqual(self.page("/graph-lab.js")[0], 200)
        release = self.page("/release.json")
        self.assertEqual(json.loads(release[1]), {"revision": "test-revision"})
        self.assertEqual(self.calls, [])

    def test_page_paths_serve_the_radar_in_public_mode(self):
        for path in ("/signalen", "/signalen/signal-1", "/ontwikkelingen/onder-de-radar", "/summary",
                     "/summary/3-9-november-2026-duurzame-consumptie-a1b2c3", "/data/bronnen", "/data/graaf", "/beheer"):
            with self.subTest(path=path):
                status, body, _ = self.page(path)
                self.assertEqual((status, body.count(b"window.RADAR_PUBLIC_ENTRY = true;")), (200, 1))
                self.assertIn(b'src="/radar.js"', body)
        self.assertEqual(self.page("/onbekend")[0], 403)
        self.assertEqual(self.calls, [])

    def test_unsigned_api_follows_route_list_and_admin_stays_closed(self):
        self.backend_status = 200
        result = self.request(path="/api/research/signal-cards?limit=5", headers={"X-Radar-Proxy-Sign": ""})
        self.assertEqual(result[:2], (200, self.backend_body))
        self.assertEqual(self.calls[0][2]["X-Radar-Public-Request"], "internal-secret")
        self.assertEqual(json.loads(self.request(path="/api/public-info", headers={"X-Radar-Proxy-Sign": ""})[1])["revision"], "test-revision")
        for path in ("/api/admin", "/api/admin/execution/versions", "/api/research/source-inventory",
                     "/index.html", "/server.py", "/schema.sql", "/../server.py", "/radar.js/..", "/favicon.ico"):
            with self.subTest(path=path):
                self.assertEqual(self.page(path)[0], 403)
        self.assertEqual(self.page("/")[0], 200)
        conn = http.client.HTTPConnection(*self.address, timeout=5)
        conn.request("POST", "/", b"{}")
        self.assertEqual(conn.getresponse().status, 403)
        conn.close()
        self.assertEqual(len(self.calls), 1)

    def test_writes_keep_public_job_limits(self):
        key = str(uuid4())
        self.assertEqual(self.post(key)[0], 202)
        self.assertEqual(self.finish(key)[0], 201)


if __name__ == "__main__":
    unittest.main()
