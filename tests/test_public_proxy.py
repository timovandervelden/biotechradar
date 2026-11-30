"""De publieke proxy (Cloudflare Pages) gebruikt de nieuwe pipeline-API met een ondertekend verzoek."""

import base64
import hashlib
import hmac
import json
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread

from src.radar_app.configuration import ConfigurationError, RadarConfig
from src.radar_app.server import RadarApplication


ROOT = Path(__file__).parents[1]
PUBLIC_ORIGIN = "https://biotechradar.pages.dev"


class PublicProxyTest(unittest.TestCase):
    def test_signature_requirement_cannot_be_enabled_without_secret(self):
        with self.assertRaises(ConfigurationError):
            RadarConfig.from_environment({
                "RADAR_RESEARCH_DATABASE_URL": "postgresql://app@localhost:5432/research",
                "RADAR_REQUIRE_PROXY_SIGNATURE": "true",
            })

    def test_proxy_signature_requirement_fails_closed_and_accepts_valid_signature(self):
        class Store:
            def initialize(self):
                return None

            def ping(self):
                return None

        config = RadarConfig(
            research_database_url="postgresql://app@localhost:5432/research",
            source_database_url=None,
            host="127.0.0.1",
            port=0,
            schema_path=Path("schema.sql"),
            backup_dir=Path(".tmp"),
            public_proxy_secret="test-only-secret",
            require_proxy_signature=True,
        )
        server = RadarApplication(config, store=Store()).create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        now = int(time.time())
        header = {"alg": "HS256", "typ": "JWT"}
        payload = {"iss": "radar-public-proxy", "exp": now + 120}

        def encode(value):
            raw = json.dumps(value, separators=(",", ":")).encode()
            return base64.urlsafe_b64encode(raw).decode().rstrip("=")

        signing_input = f"{encode(header)}.{encode(payload)}"
        signature = hmac.new(b"test-only-secret", signing_input.encode("ascii"), hashlib.sha256).digest()
        token = f"{signing_input}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"

        def request(token_value=None):
            connection = HTTPConnection(*server.server_address, timeout=5)
            headers = {"Origin": PUBLIC_ORIGIN}
            if token_value:
                headers["X-Radar-Proxy-Sign"] = token_value
            connection.request("GET", "/api/health", headers=headers)
            response = connection.getresponse()
            status = response.status
            response.read()
            connection.close()
            return status

        try:
            missing_signature_status = request()
            valid_signature_status = request(token)
            # Wijzig het eerste teken van de handtekening: het laatste teken bevat soms alleen opvulbits.
            head, signature_part = token.rsplit(".", 1)
            tampered = head + "." + ("A" if signature_part[0] != "A" else "B") + signature_part[1:]
            tampered_status = request(tampered)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(missing_signature_status, 403)
        self.assertEqual(valid_signature_status, 200)
        self.assertEqual(tampered_status, 403)


    def test_private_api_accepts_only_public_origin(self):
        config = RadarConfig(
            research_database_url="postgresql://app@localhost:5432/research",
            source_database_url=None,
            host="127.0.0.1",
            port=0,
            schema_path=Path("schema.sql"),
            backup_dir=Path(".tmp"),
        )
        server = RadarApplication(config, store=object()).create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(method, origin, path="/api/health"):
            connection = HTTPConnection(*server.server_address, timeout=5)
            connection.request(method, path, headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
                "Access-Control-Request-Private-Network": "true",
            })
            response = connection.getresponse()
            status, headers = response.status, dict(response.getheaders())
            response.read()
            connection.close()
            return status, headers

        try:
            allowed_status, allowed_headers = request("OPTIONS", PUBLIC_ORIGIN)
            page_status, page_headers = request("GET", PUBLIC_ORIGIN, "/")
            denied_status, denied_headers = request("OPTIONS", "https://example.org")
            post_status, _ = request("POST", "https://example.org")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(allowed_status, 204)
        self.assertEqual(allowed_headers.get("Access-Control-Allow-Origin"), PUBLIC_ORIGIN)
        self.assertEqual(allowed_headers.get("Access-Control-Allow-Private-Network"), "true")
        self.assertEqual(page_status, 200)
        self.assertEqual(page_headers.get("Access-Control-Allow-Origin"), PUBLIC_ORIGIN)
        self.assertEqual(denied_status, 403)
        self.assertNotIn("Access-Control-Allow-Origin", denied_headers)
        self.assertEqual(post_status, 403)


if __name__ == "__main__":
    unittest.main()
