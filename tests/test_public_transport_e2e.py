"""HTTP-grensproef met echte handtekeningen, zonder database of betaalde calls.

Foutgevallen: ongetekende/vervalste aanvragen, openbaar beheer, verloren
PUBLIC_REQUEST in de achtergrondthread en een tweede call na budgetuitputting.
Herhaal: python -B -m unittest tests.test_public_transport_e2e -v
Het JSON-rapport op stdout is het controleerbare testartefact. PostgreSQL en
tijdelijke vragen vallen buiten deze proef en hebben afzonderlijke controles.
"""
import base64
from contextlib import closing
from decimal import Decimal
import hashlib
import hmac
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Event, Thread
import time
import unittest
from uuid import uuid4

from tests._job_store_fake import MemoryJobStore
from src.radar_app.configuration import RadarConfig
from src.radar_app.public_gateway import create_public_gateway
from src.radar_app.public_model_budget import PUBLIC_REQUEST, PublicModelBudget
from src.radar_app.server import RadarApplication, _valid_proxy_signature


PROFILE = {
    "max_input_tokens": 1000, "max_output_tokens": 1000,
    "max_reasoning_tokens": 0, "input_price_eur_per_million": "10",
    "output_price_eur_per_million": "10", "reasoning_price_eur_per_million": "0",
    "currency_rate_eur": "1", "surcharge_ratio": "0",
}
SECRET = "public-transport-e2e-only-secret"
START_PATH = "/api/research/followed-developments/propose"


class Store(MemoryJobStore):
    def initialize(self):
        pass

    def ping(self):
        pass


class PublicTransportE2ETest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.budget_path = Path(temp.name) / "budget.sqlite3"
        self.provider_calls = []
        self.start_contexts = []
        self.entered, self.release = Event(), Event()

        def provider(frozen):
            self.provider_calls.append({"public": PUBLIC_REQUEST.get(), "model": frozen["model"]})
            self.entered.set()
            if not self.release.wait(5):
                raise TimeoutError("De test heeft de nepmodelcall niet vrijgegeven.")
            return {"content": "{}", "usage": {}}

        transport = PublicModelBudget(provider, self.budget_path, Decimal("0.02"))
        config = RadarConfig(
            research_database_url="postgresql://unused@127.0.0.1/unused",
            source_database_url=None, host="127.0.0.1", port=0,
            schema_path=Path(temp.name) / "unused.sql", backup_dir=Path(temp.name),
            public_proxy_secret=SECRET, require_proxy_signature=False,
        )
        app = RadarApplication(config, store=Store(), model_transport=transport)

        def propose(progress):
            self.start_contexts.append(PUBLIC_REQUEST.get())
            app.model_transport({"model": dict(PROFILE)})
            return {"status": "succeeded", "model_calls": 1}

        app.followed.propose = propose
        backend = app.create_server()
        self.serve(backend)
        gateway = create_public_gateway(
            address=("127.0.0.1", 0), upstream=backend.server_address,
            secret=SECRET, state_path=Path(temp.name) / "gateway.sqlite3",
            signature_validator=_valid_proxy_signature,
            revision="public-transport-e2e",
        )
        self.serve(gateway)
        self.address = gateway.server_address
        # Release blocked work before shutting down either HTTP server.
        self.addCleanup(self.release.set)

    def serve(self, server):
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

        self.addCleanup(stop)

    @staticmethod
    def signature(secret=SECRET, lifetime=120):
        def encode(value):
            return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

        message = encode({"alg": "HS256", "typ": "JWT"}) + "." + encode({
            "iss": "radar-public-proxy", "exp": int(time.time()) + lifetime,
        })
        digest = hmac.new(secret.encode(), message.encode("ascii"), hashlib.sha256).digest()
        return message + "." + base64.urlsafe_b64encode(digest).decode().rstrip("=")

    def request(self, method, path, payload=None, *, token=None, signed=True):
        headers = {"Content-Type": "application/json"}
        if signed:
            headers["X-Radar-Proxy-Sign"] = token if token is not None else self.signature()
        if method == "POST":
            headers["X-Radar-Request-Id"] = str(uuid4())
        body = json.dumps(payload).encode() if payload is not None else None
        with closing(HTTPConnection(*self.address, timeout=3)) as connection:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            data = json.loads(response.read())
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, data

    def poll(self, path, complete):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            status, data = self.request("GET", path)
            if complete(status, data):
                return status, data
            time.sleep(0.02)
        self.fail(f"Geen eindstatus voor {path}: HTTP {status}, {data}")

    def start_through_gateway(self):
        status, public_job = self.request("POST", START_PATH, {})
        self.assertEqual(status, 202, public_job)
        self.assertEqual(public_job["status"], "running")
        self.assertIn("public_job_id", public_job)
        status, backend_job = self.poll(
            "/api/public-jobs/" + public_job["public_job_id"],
            lambda code, data: "public_job_id" not in data,
        )
        self.assertEqual(status, 202, backend_job)
        self.assertEqual(backend_job["status"], "queued")
        return "/api/research/jobs/" + backend_job["job_id"]

    def test_background_context_and_budget_over_real_http(self):
        first_job = self.start_through_gateway()
        self.assertTrue(self.entered.wait(2))
        status, running = self.request("GET", first_job)
        self.assertEqual(status, 200)
        self.assertEqual(running["status"], "running")
        self.release.set()
        _, succeeded = self.poll(first_job, lambda code, data: data.get("status") not in ("queued", "running"))
        self.assertEqual(succeeded["status"], "succeeded")
        self.assertEqual(succeeded["result"]["model_calls"], 1)
        second_job = self.start_through_gateway()
        _, blocked = self.poll(second_job, lambda code, data: data.get("status") not in ("queued", "running"))
        self.assertEqual(blocked["status"], "failed")
        self.assertIn("openbare AI-proefbudget", blocked["error"])
        self.assertEqual(self.start_contexts, [True, True])
        self.assertEqual(self.provider_calls, [{"public": True, "model": PROFILE}])
        self.assertFalse(PUBLIC_REQUEST.get())
        with closing(sqlite3.connect(self.budget_path)) as db:
            reservations = db.execute("SELECT amount FROM public_model_charges").fetchall()
        self.assertEqual(reservations, [(20000,)])
        print("PUBLIC_TRANSPORT_E2E_REPORT " + json.dumps({
            "test": "background_budget", "status": "passed", "transport": "actual_http",
            "gateway_start_http": 202, "backend_start_http": 202,
            "running_http": 200, "terminal_http": 200,
            "first_run": succeeded["status"], "second_run": blocked["status"],
            "public_context_in_both_runs": True, "provider_calls": len(self.provider_calls),
            "reserved_eur": "0.020000", "budget_eur": "0.020000",
            "database": "minimal_stub_no_postgresql", "provider": "fake",
        }), flush=True)

    def test_unsigned_invalid_signature_and_admin_denied(self):
        denied = {}
        for label, options in (
            ("unsigned", {"signed": False}),
            ("wrong_secret", {"token": self.signature(secret="wrong-secret")}),
            ("expired", {"token": self.signature(lifetime=-60)}),
        ):
            for method in ("GET", "POST"):
                with self.subTest(case=label, method=method):
                    path = "/api/health" if method == "GET" else START_PATH
                    # Toegangscontrole gaat vooraf aan body parsing. Een lege
                    # POST voorkomt een tweede TCP-write na de vroege 403 op Windows.
                    status, _ = self.request(method, path, **options)
                    self.assertEqual(status, 403)
                    denied[label + "_" + method] = status
        self.assertEqual(self.request("GET", "/api/health")[0], 200)
        for method in ("GET", "POST"):
            for path in ("/api/admin", "/api/admin/execution/versions"):
                with self.subTest(method=method, path=path):
                    status, _ = self.request(method, path)
                    self.assertEqual(status, 403)
                    denied[method + " " + path] = status
        self.assertEqual(self.start_contexts, [])
        self.assertEqual(self.provider_calls, [])
        self.assertEqual(len(denied), 10, "Niet alle toegangscontroles zijn geslaagd.")
        print("PUBLIC_TRANSPORT_E2E_REPORT " + json.dumps({
            "test": "signature_and_admin", "status": "passed", "transport": "actual_http",
            "signature": "real_hmac_sha256", "denials": denied, "provider_calls": 0,
        }), flush=True)


if __name__ == "__main__":
    unittest.main()
