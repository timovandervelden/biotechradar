"""Cloudflare Pages Function → publieke ingang met de echte handtekeningcontrole.

python -m unittest tests.test_cloudflare_pages -v
"""
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from src.radar_app.pages import LOSSE_PAGINAS, SCRIPTS
from src.radar_app.public_gateway import create_public_gateway
from src.radar_app.server import _valid_proxy_signature

ROOT = Path(__file__).parents[1]
FUNCTION = ROOT / "functions" / "api" / "[[path]].js"
DRIVER = """
const {onRequest, signProxyRequest} = await import(process.argv[1]);
const [origin, secret] = [process.argv[2], process.argv[3]];
const call = async (path, init = {}, env = {RADAR_PUBLIC_PROXY_SECRET: secret, RADAR_ORIGIN: origin}) => {
  const response = await onRequest({request: new Request('https://biotechradar.pages.dev' + path, init), env});
  return {status: response.status, body: await response.text(), cache: response.headers.get('Cache-Control')};
};
console.log(JSON.stringify({
  read: await call('/api/research/signal-cards?limit=5', {headers: {Cookie: 'private'}}),
  write: await call('/api/research/reviews', {method: 'POST', body: '{}', headers: {'Content-Type': 'application/json', 'X-Radar-Request-Id': '0f0e7c1e-7b8a-4a52-9f53-2a1c4f7d0e11'}}),
  admin: await call('/api/admin/execution/versions'),
  wrongSecret: await call('/api/research/signal-cards', {}, {RADAR_PUBLIC_PROXY_SECRET: 'wrong', RADAR_ORIGIN: origin}),
  noSecret: await call('/api/research/signal-cards', {}, {RADAR_ORIGIN: origin}),
  oldSecretName: await call('/api/research/signal-cards', {}, {RADAR_NETLIFY_PROXY_SECRET: secret, RADAR_ORIGIN: origin}),
  newNameWins: await call('/api/research/signal-cards', {}, {RADAR_PUBLIC_PROXY_SECRET: secret, RADAR_NETLIFY_PROXY_SECRET: 'oud', RADAR_ORIGIN: origin}),
  put: await call('/api/research/reviews', {method: 'PUT', body: '{}'}),
  token: await signProxyRequest(secret),
}));
"""


class CloudflarePagesFunctionTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        owner = self

        class Backend(BaseHTTPRequestHandler):
            def do_GET(self):
                self.do_POST()

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                owner.calls.append((self.command, self.path, dict(self.headers), body))
                data = b'{"ok": true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for server in (backend := ThreadingHTTPServer(("127.0.0.1", 0), Backend),
                       gateway := create_public_gateway(
                           address=("127.0.0.1", 0), upstream=backend.server_address, secret="shared-secret",
                           state_path=Path(temp.name) / "requests.sqlite3",
                           signature_validator=_valid_proxy_signature, revision="test")):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        self.origin = "http://127.0.0.1:%d" % gateway.server_address[1]

    def test_signed_requests_pass_the_real_gateway_check(self):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", DRIVER, FUNCTION.as_uri(), self.origin, "shared-secret"],
            capture_output=True, text=True, timeout=60, check=True)
        out = json.loads(result.stdout)
        self.assertEqual((out["read"]["status"], out["read"]["cache"]), (200, "no-store"))
        self.assertEqual(json.loads(out["read"]["body"]), {"ok": True})
        self.assertEqual(out["write"]["status"], 202)
        self.assertEqual(json.loads(out["write"]["body"])["public_job_id"], "0f0e7c1e-7b8a-4a52-9f53-2a1c4f7d0e11")
        self.assertEqual(out["admin"]["status"], 401)
        self.assertEqual(out["wrongSecret"]["status"], 403)
        self.assertEqual(out["noSecret"]["status"], 503)
        # Een Cloudflare-project met alleen de oude geheimnaam blijft verbonden; de nieuwe naam gaat voor.
        self.assertEqual(out["oldSecretName"]["status"], 200)
        self.assertEqual(out["newNameWins"]["status"], 200)
        self.assertEqual(out["put"]["status"], 405)
        self.assertTrue(_valid_proxy_signature(out["token"], "shared-secret"))
        self.assertFalse(_valid_proxy_signature(out["token"], "other-secret"))
        read = next(call for call in self.calls if call[0] == "GET")
        self.assertEqual(read[1], "/api/research/signal-cards?limit=5")
        self.assertNotIn("Cookie", read[2])
        self.assertNotIn("X-Radar-Proxy-Sign", read[2])

    def test_token_lifetime_and_old_netlify_format_are_rejected(self):
        import base64, hashlib, hmac, time

        def token(payload):
            encode = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
            message = encode({"alg": "HS256", "typ": "JWT"}) + "." + encode(payload)
            digest = hmac.new(b"s", message.encode(), hashlib.sha256).digest()
            return message + "." + base64.urlsafe_b64encode(digest).decode().rstrip("=")

        now = int(time.time())
        self.assertTrue(_valid_proxy_signature(token({"iss": "radar-public-proxy", "exp": now + 60}), "s"))
        self.assertFalse(_valid_proxy_signature(token({"iss": "radar-public-proxy", "exp": now + 3600}), "s"))
        self.assertFalse(_valid_proxy_signature(token({"iss": "radar-public-proxy", "exp": now - 1}), "s"))
        self.assertFalse(_valid_proxy_signature(token({"iss": "netlify", "site_url": "https://biotechradar.netlify.app",
                                                       "deploy_context": "production", "exp": now + 60}), "s"))

    def test_de_bouw_publiceert_de_scripts_en_paginas_van_de_server(self):
        bouw = (ROOT / "scripts" / "build_pages.mjs").read_text(encoding="utf-8")
        lijst = bouw[bouw.index("const files = ["):bouw.index("];")]
        gepubliceerd = dict(__import__("re").findall(r"\['([^']+)', '([^']+)'\]", lijst))
        verwacht = {"index.html": "index.html", **{bestand: adres[1:] for adres, bestand in SCRIPTS.items()},
                    **{bestand: f"{adres[1:]}.html" for adres, bestand in LOSSE_PAGINAS.items()}}
        self.assertEqual(gepubliceerd, verwacht, "Zet het script of de pagina in pages.py en in scripts/build_pages.mjs.")

    def test_build_marks_public_copy_and_publishes_every_script(self):
        subprocess.run(["node", "scripts/build_pages.mjs"], cwd=ROOT, env={"PATH": __import__("os").environ["PATH"], "GITHUB_SHA": "test-sha"},
                       capture_output=True, text=True, timeout=60, check=True)
        site = ROOT / "public-site"
        html = (site / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("window.RADAR_PUBLIC_ENTRY = true;"), 1)
        for name in __import__("re").findall(r'<script src="/([^"]+)"', html):
            self.assertTrue((site / name).is_file(), name)
        # De briefing staat in een frame op /briefing (Cloudflare serveert briefing.html), ook in de publieke stand.
        self.assertIn('<iframe id="briefing-frame" class="briefing-frame" title="Summary" src="/briefing"', html)
        briefing = (site / "briefing.html").read_text(encoding="utf-8")
        self.assertEqual(briefing.count("window.RADAR_PUBLIC_ENTRY = true;"), 1)
        for name in __import__("re").findall(r'<script src="/([^"]+)"', briefing):
            self.assertTrue((site / name).is_file(), name)
        # De graaf staat in een frame op /graph-lab (Cloudflare serveert graph-lab.html), ook in de publieke stand.
        self.assertIn('data-src="/graph-lab"', html)
        graaf = (site / "graph-lab.html").read_text(encoding="utf-8")
        self.assertEqual(graaf.count("window.RADAR_PUBLIC_ENTRY = true;"), 1)
        for name in __import__("re").findall(r'<script src="/([^"]+)"', graaf):
            self.assertTrue((site / name).is_file(), name)
        self.assertEqual(json.loads((site / "release.json").read_text()), {"revision": "test-sha"})
        self.assertIn("Cache-Control: no-store", (site / "_headers").read_text())


if __name__ == "__main__":
    unittest.main()
