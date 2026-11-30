"""De gezondheidscontrole meldt een onbereikbare database, en een onverwachte fout geeft een 500 met incidentnummer.

Iedere serverfout staat met haar oorzaak in het logboek; ieder API-verzoek krijgt één regel.

De transitiekaart komt live uit de kaarten, zonder database.
"""

import json
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread

from src.radar_app.configuration import RadarConfig
from src.radar_app.kaartenset import load_kaartenset
from src.radar_app.server import RadarApplication
from src.radar_app.storage import StorageError


class Store:
    def __init__(self, database_up=True):
        self.database_up = database_up

    def initialize(self):
        return None

    def ping(self):
        if not self.database_up:
            try:
                raise ConnectionError("verbinding geweigerd op poort 5432")
            except ConnectionError as cause:
                raise StorageError("De eigen PostgreSQL-onderzoeksopslag antwoordt niet.") from cause

    def list_context_library(self):
        raise KeyError("context_type")


class ServerHealthTest(unittest.TestCase):
    def serve(self, store):
        config = RadarConfig(
            research_database_url="postgresql://app@localhost:5432/research",
            source_database_url=None,
            host="127.0.0.1",
            port=0,
            schema_path=Path("schema.sql"),
            backup_dir=Path(".tmp"),
        )
        server = RadarApplication(config, store=store).create_server()
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def get(self, server, path):
        connection = HTTPConnection(*server.server_address, timeout=5)
        connection.request("GET", path)
        response = connection.getresponse()
        body = json.loads(response.read())
        connection.close()
        return response.status, body

    def test_health_is_ok_when_database_answers(self):
        status, body = self.get(self.serve(Store()), "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["database"], "ok")

    def test_transitiekaart_komt_uit_de_kaarten(self):
        server = self.serve(Store(database_up=False))
        status, body = self.get(server, "/api/transitiekaart")
        self.assertEqual(status, 200)
        self.assertEqual(body["kaart"]["kaartversie"], load_kaartenset().transitiekaart["kaartversie"])
        self.assertIn("instrumentindex", body)
        connection = HTTPConnection(*server.server_address, timeout=5)
        connection.request("GET", "/transitiekaart.json")
        self.assertEqual(connection.getresponse().status, 404)
        connection.close()

    def test_health_fails_when_database_is_down(self):
        with self.assertLogs("src.radar_app.server", level="ERROR"):
            status, body = self.get(self.serve(Store(database_up=False)), "/api/health")
        self.assertEqual(status, 503)
        self.assertIn("antwoordt niet", body["error"])

    def test_unexpected_error_returns_500_with_incident_and_logs_it(self):
        server = self.serve(Store())
        with self.assertLogs("src.radar_app.server", level="ERROR") as logs:
            status, body = self.get(server, "/api/admin/context/questions")
        self.assertEqual(status, 500)
        self.assertEqual(body["status"], "server_error")
        incident = body["error"].rsplit(" ", 1)[-1].rstrip(".")
        self.assertIn(incident, logs.output[0])

    def test_opslagfout_staat_met_oorzaak_in_het_logboek(self):
        server = self.serve(Store(database_up=False))
        with self.assertLogs("src.radar_app.server", level="ERROR") as logs:
            status, _ = self.get(server, "/api/health")
        self.assertEqual(status, 503)
        self.assertIn("GET /api/health", logs.output[0])
        self.assertIn("verbinding geweigerd op poort 5432", logs.output[0])

    def test_afgewezen_invoer_is_geen_serverfout_in_het_logboek(self):
        server = self.serve(Store())
        connection = HTTPConnection(*server.server_address, timeout=5)
        with self.assertNoLogs("src.radar_app.server", level="ERROR"):
            connection.request("POST", "/api/research/reviews", body=b"geen json", headers={"Content-Type": "application/json"})
            status = connection.getresponse().status
        connection.close()
        self.assertEqual(status, 400)

    def test_api_verzoek_krijgt_een_regel_met_methode_pad_en_status(self):
        server = self.serve(Store())
        with self.assertLogs("src.radar_app.server", level="INFO") as logs:
            self.get(server, "/api/health")
        self.assertRegex(logs.output[0], r"GET /api/health 200 \d+ ms$")


if __name__ == "__main__":
    unittest.main()
