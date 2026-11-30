"""Contracttests voor de signalenlijst: periode op binnenkomst, triage en filters."""

from __future__ import annotations

import json
import tempfile
import os
import re
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.public_gateway import GET_ROUTES
from src.radar_app.signal_triage import SignalTriage
from src.radar_app.storage import ResearchStore, StorageValidationError

from src.radar_app.regio import nederlandse_betrokkenheid, regio

from test_prototype_pages import card
from tests.fakes import FakeJev


def kaart(organisaties, titel=None):
    return {"title": titel, "event_mentions": [{"organizations": organisaties}]}


def request(server, path):
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    connection.request("GET", path)
    response = connection.getresponse()
    data = json.loads(response.read().decode("utf-8") or "{}")
    connection.close()
    return response.status, data


class SignalFeedRouteTest(unittest.TestCase):
    def test_public_gateway_may_read_the_feed(self):
        self.assertTrue(any(re.fullmatch(route, "/api/research/signal-feed") for route in GET_ROUTES))


class SignalFeedRegionTest(unittest.TestCase):
    """Regio is een vaste regel op de kaart, zonder AI. Nederland gaat voor Europa, Europa voor de wereld."""

    def test_region_follows_card_fields(self):
        self.assertEqual(regio(kaart([{"actor_jurisdiction": "Australië"}]))["scope"], "wereld")
        mixed = regio(kaart([{"actor_jurisdiction": "Germany"}, {"actor_jurisdiction": {"value": "United States"}}]))
        self.assertEqual((mixed["scope"], mixed["label"], mixed["countries"]), ("europa", "Duitsland", ["Duitsland", "Verenigde Staten"]))
        dutch = regio(kaart([{"name": "Flevo Campus", "actor_jurisdiction": "Stichting Flevo Campus", "dutch_involvement": True}]))
        self.assertEqual((dutch["scope"], dutch["label"]), ("nl", "Nederland"))
        self.assertIn("Flevo Campus", dutch["basis"])
        self.assertEqual(regio({"event_mentions": [{"event_location": "Wageningen"}]})["scope"], "nl")
        self.assertEqual(regio({"subjects": [{"kind": "geography", "value": "Nederland"}]})["scope"], "nl")
        self.assertEqual(regio({})["scope"], "onbekend")

    def test_the_main_event_decides_and_a_side_event_in_the_netherlands_does_not(self):
        # Ivy Farm (vegconomist, 4 nov 2026): toelating in het VK; een presentatie op een congres in Amsterdam is bijzaak.
        vk = {"event_mention_id": "e1", "event_location": "Verenigd Koninkrijk",
              "organizations": [{"name": "Ivy Farm Technologies", "actor_jurisdiction": "Verenigd Koninkrijk"}]}
        congres = {"event_mention_id": "e2", "event_location": "Amsterdam", "organizations": [{"name": "Meatable"}]}
        ivy = regio({"title_parts": {"event_mention_id": "e1"}, "event_mentions": [congres, vk],
                     "subjects": [{"kind": "geography", "value": "Amsterdam"}]})
        self.assertEqual((ivy["scope"], ivy["label"], ivy["countries"]), ("europa", "Verenigd Koninkrijk", ["Verenigd Koninkrijk"]))
        # Zonder verwijzing van de titel is de eerste gebeurtenis de hoofdgebeurtenis.
        self.assertEqual(regio({"event_mentions": [vk, congres]})["scope"], "europa")
        # Noemt de hoofdgebeurtenis geen plek of partij, dan tellen de andere gebeurtenissen en de gebiedsonderwerpen.
        leeg = {"event_mention_id": "e3", "organizations": [{"name": "Onbekend bedrijf"}]}
        verder = regio({"title_parts": {"event_mention_id": "e3"}, "event_mentions": [leeg, congres]})
        self.assertEqual(verder["scope"], "nl")
        self.assertEqual(regio({"event_mentions": [leeg], "subjects": [{"kind": "geography", "value": "Nederland"}]})["scope"], "nl")

    def test_the_link_with_the_netherlands_must_be_concrete(self):
        # Nederland als een van meer landen in een plek of gebied telt niet.
        lijst = regio({"event_mentions": [{"validity_area": "VS, Europa, VK, Duitsland, Nederland, Canada"}]})
        self.assertNotEqual(lijst["scope"], "nl")
        self.assertNotIn("Nederland", lijst["countries"])
        self.assertEqual(regio({"event_mentions": [{}], "subjects": [{"kind": "geography", "value": "Nederland"},
                                                                     {"kind": "geography", "value": "Australië"}]})["scope"], "wereld")
        # Ja bij een organisatie met vestiging in een ander land telt niet; "none" telt niet.
        self.assertIsNone(nederlandse_betrokkenheid({"actor_jurisdiction": "België", "dutch_involvement": True}))
        bewijs = {"availability": "present", "evidence_refs": ["p1"]}
        self.assertIsNone(nederlandse_betrokkenheid({"dutch_involvement": {**bewijs, "value": "none"}}))
        self.assertEqual(nederlandse_betrokkenheid({"actor_jurisdiction": "Verenigde Staten",
                                                    "dutch_involvement": {**bewijs, "value": "testlocatie in Nederland"}}),
                         "testlocatie in Nederland")

    def test_known_dutch_organisation_from_the_kaart_makes_the_signal_dutch(self):
        bekend = regio(kaart([{"name": "Vivici B.V.", "actor_jurisdiction": "UNKNOWN"}], "Precision fermentation scales up in the US"))
        self.assertEqual((bekend["scope"], bekend["countries"][0]), ("nl", "Nederland"))
        self.assertIn("Vivici B.V.", bekend["basis"])
        # Alleen een hele naam telt: een ander bedrijf met dezelfde letters niet.
        self.assertEqual(regio(kaart([{"name": "Jumbotron Inc", "actor_jurisdiction": "USA"}]))["scope"], "wereld")

    def test_dutch_organisation_needs_an_explicit_positive_field(self):
        self.assertTrue(nederlandse_betrokkenheid({"dutch_involvement": "ja"}))
        bewezen = {"dutch_involvement": {"value": "Vestiging in Delft", "availability": "present", "evidence_refs": ["p1"]}}
        self.assertEqual(nederlandse_betrokkenheid(bewezen), "Vestiging in Delft")
        self.assertIsNone(nederlandse_betrokkenheid({"dutch_involvement": {"value": "Vestiging in Delft"}}))
        self.assertIsNone(nederlandse_betrokkenheid({"dutch_involvement": {"value": "geen Nederlandse partij", "availability": "present", "evidence_refs": ["p1"]}}))
        self.assertIsNone(nederlandse_betrokkenheid({"name": "Dutch Foods", "actor_jurisdiction": "Nederland"}))

    def test_region_is_remembered_per_card_content_without_sharing_the_result(self):
        from src.radar_app.regio import _uit_teksten
        _uit_teksten.cache_clear()
        first = regio(kaart([{"actor_jurisdiction": "Germany"}], "Fermentatie in Wageningen"))
        first["countries"].append("aangepast")
        second = regio(kaart([{"actor_jurisdiction": "Germany"}], "Fermentatie in Wageningen"))
        self.assertEqual(second["countries"], ["Duitsland"])  # een aanpassing bij de aanroeper blijft buiten de opslag
        self.assertEqual(_uit_teksten.cache_info().hits, 1)
        # Andere inhoud geeft een ander antwoord, ook met dezelfde titel.
        self.assertEqual(regio(kaart([{"actor_jurisdiction": "Japan"}], "Fermentatie in Wageningen"))["label"], "Japan")

    def test_title_is_only_a_fallback_and_short_codes_need_capitals(self):
        self.assertEqual(regio({"title": "US startup raises money"})["label"], "Verenigde Staten")
        self.assertEqual(regio({"title": "Food vs feed: tell us more"})["scope"], "onbekend")
        # De samenvatting noemt vaak partners elders. Die telt niet mee.
        self.assertEqual(regio({"title": "Vivici haalt geld op", "summary": "partnerschap in de VAE"})["scope"], "onbekend")
        # Een veld op de kaart gaat voor de titel.
        self.assertEqual(regio(kaart([{"actor_jurisdiction": "België"}], "Dutch startup"))["label"], "België")


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class SignalFeedPostgreSQLTest(unittest.TestCase):
    def setUp(self):
        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.store = self.new_store()
        # Drie artikelen: twee binnen scope met kaart, één binnen scope zonder kaart, één buiten scope.
        specs = [("foodnavigator", "in_scope", "2026-09-20"), ("nature_food", "in_scope", "2026-09-10"),
                 ("hollandbio", "in_scope", "2026-09-21"), ("foodnavigator", "out_of_scope", "2026-09-21")]
        records = [{"record_key": f"f:{n}", "source_id": src, "source_raw_id": str(n), "source_version": f"v{n}",
                    "publisher": "www.example.org" if n else "foodnavigator.com", "scope_status": scope, "text_status": "available",
                    "title": f"Artikel {n}", "url": f"https://example.org/{n}", "published_at": "2026-08-01T00:00:00+00:00", "content": "tekst"}
                   for n, (src, scope, _) in enumerate(specs)]
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": records})
        versions = {r["record_key"]: r["version_id"] for r in self.store.get_source_inventory(imported["run_id"])["records"]}
        with self.store._connect() as connection, connection.cursor() as cursor:
            for n, (_, _, arrived) in enumerate(specs):
                cursor.execute("UPDATE source_record_versions SET created_at = %s WHERE version_id = %s", (f"{arrived}T09:00:00+00:00", versions[f"f:{n}"]))
            for n, card_id, text in ((0, "s-new", "Alpha opent een fermentatiefabriek."), (1, "s-old", "Beta onderzoekt schimmeleiwit.")):
                payload = card(card_id, text=text, url=f"https://example.org/{n}", published="2026-08-0" + str(n + 1))
                payload["subjects"] = [{"kind": "technology", "value": "precisiefermentatie"}, {"kind": "topic", "value": "zuivel"},
                                       {"kind": "organization", "value": "Alpha"}]
                run_id = str(uuid4())
                cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload) VALUES (%s, %s, %s, 'succeeded', '{}'::jsonb, %s::jsonb)",
                               (run_id, versions[f"f:{n}"], f"fp-{card_id}", json.dumps(payload)))
                cursor.execute("INSERT INTO signal_card_versions(signal_card_id, run_id, source_version_id, extraction_fingerprint, version_number, payload) VALUES (%s, %s, %s, %s, 1, %s::jsonb)",
                               (card_id, run_id, versions[f"f:{n}"], f"fp-{card_id}", json.dumps(payload)))

    def new_store(self):
        import psycopg
        from psycopg import sql
        name = "radar_feed_test_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        self.addCleanup(self.drop, name)
        config = RadarConfig(urlunsplit(urlsplit(self.database_url)._replace(path="/" + name)), None, "127.0.0.1", 0,
                             Path(__file__).parents[1] / "src/radar_app/schema.sql", Path(tempfile.gettempdir()))
        store = ResearchStore(config)
        store.initialize()
        return store

    def drop(self, name):
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))

    def test_period_follows_arrival_and_counts_intake(self):
        feed = self.store.signal_feed({"date_from": "2026-09-15", "date_to": "2026-09-21", "basis": "arrival"})
        self.assertEqual([i["signal_card_id"] for i in feed["items"]], ["s-new"])
        item = feed["items"][0]
        self.assertEqual((item["arrived_at"][:10], item["published_at"], item["category"]), ("2026-09-20", "2026-08-01", "vakmedia"))
        self.assertEqual(item["topics"], ["zuivel", "precisiefermentatie"])
        self.assertEqual(item["triage"]["outcome"], "niet_getrieerd")
        self.assertEqual(feed["intake"], {"basis": "arrival", "arrived": 3, "in_scope": 2, "carded": 1, "waiting": 1})
        self.assertEqual(feed["model_calls"], 0)
        everything = self.store.signal_feed({"basis": "arrival"})
        self.assertEqual([i["signal_card_id"] for i in everything["items"]], ["s-new", "s-old"])
        # Standaard telt de publicatiedatum: s-old is later gepubliceerd (2 augustus) dan s-new (1 augustus).
        default = self.store.signal_feed({})
        self.assertEqual(default["period"]["basis"], "published")
        self.assertEqual([i["signal_card_id"] for i in default["items"]], ["s-old", "s-new"])
        published = self.store.signal_feed({"date_from": "2026-08-02", "date_to": "2026-08-02"})
        self.assertEqual([i["signal_card_id"] for i in published["items"]], ["s-old"])
        self.assertEqual(published["intake"]["basis"], "published")
        self.assertEqual(self.store.signal_feed({"date_from": "2026-09-15", "date_to": "2026-09-21"})["total"], 0)

    def test_all_rows_follow_a_new_card_and_a_new_extraction(self):
        def titels():
            return {r["signal_card_id"]: r["title"] for r in self.store.all_signal_feed_rows()}

        self.assertEqual(set(titels()), {"s-new", "s-old"})
        self.store.all_signal_feed_rows()[0]["title"] = "gewijzigd door een lezer"
        self.assertNotIn("gewijzigd door een lezer", titels().values())
        versie = self.store.get_source_inventory(self.store.get_latest_source_inventory()["run_id"])["records"][2]["version_id"]
        with self.store._connect() as connection, connection.cursor() as cursor:
            for card_id, tekst in (("s-new", "Alpha opent een tweede fabriek."), ("s-third", "Gamma start een proeffabriek.")):
                cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload) VALUES (%s, %s, %s, 'succeeded', '{}'::jsonb, %s::jsonb)",
                               (str(uuid4()), versie, f"fp2-{card_id}", json.dumps(card(card_id, text=tekst))))
        nu = titels()
        self.assertEqual(set(nu), {"s-new", "s-old", "s-third"})
        self.assertIn("tweede fabriek", nu["s-new"])

    def test_region_filter_facets_and_dutch_first_sort(self):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""UPDATE signal_card_runs SET result_payload = jsonb_set(result_payload, '{event_mentions}',
                              '[{"event_type": "production", "change": "fabriek", "organizations": [{"name": "Alpha", "actor_jurisdiction": "Nederland"}]}]'::jsonb)
                              WHERE result_payload ->> 'signal_card_id' = 's-new'""")
        feed = self.store.signal_feed({})
        regions = {item["signal_card_id"]: item["region"]["scope"] for item in feed["items"]}
        self.assertEqual(regions["s-new"], "nl")
        self.assertEqual({r["value"]: r["count"] for r in feed["facets"]["regions"]}["nl"], 1)
        self.assertEqual([i["signal_card_id"] for i in self.store.signal_feed({"region": "nl"})["items"]], ["s-new"])
        self.assertEqual([i["signal_card_id"] for i in self.store.signal_feed({"sort": "nl_first"})["items"]][0], "s-new")
        with self.assertRaises(StorageValidationError):
            self.store.signal_feed({"region": "mars"})

    def test_triage_outcome_filters_counts_and_human_label(self):
        jev = FakeJev()
        self.assertEqual(SignalTriage(self.store, jev).run("s-new")["model_calls"], 2)
        feed = self.store.signal_feed({})
        self.assertEqual(feed["counts"], {"haakt_aan": 1, "onvoldoende_informatie": 0, "geen_aansluiting_aangetoond": 0, "niet_getrieerd": 1, "all": 2})
        relevant = self.store.signal_feed({"outcome": "haakt_aan"})
        self.assertEqual(relevant["total"], 1)
        self.assertEqual(relevant["items"][0]["triage"]["matched_ids"], ["VT-EIWIT"])
        self.assertEqual(relevant["items"][0]["triage"]["opgaven"], ["LV-01"])
        self.assertEqual(relevant["items"][0]["triage"]["source"], "model")
        self.assertEqual(self.store.signal_feed({"opgave": "VT-EIWIT"})["total"], 1)
        self.assertEqual(self.store.signal_feed({"opgave": "LV-01"})["total"], 1)
        # Meerdere uitkomsten tegelijk, gescheiden door komma's.
        self.assertEqual(self.store.signal_feed({"outcome": "haakt_aan,niet_getrieerd"})["total"], 2)
        self.assertEqual(self.store.signal_feed({"outcome": "onvoldoende_informatie,geen_aansluiting_aangetoond"})["total"], 0)
        with self.assertRaises(StorageValidationError):
            self.store.signal_feed({"outcome": "haakt_aan,onzin"})
        self.assertEqual(self.store.signal_feed({"opgave": "VT-VERSPILLING"})["total"], 0)
        self.store.save_triage_label({"signal_card_id": "s-new", "label_kind": "review", "outcome": "geen_aansluiting_aangetoond", "context_ids": []})
        item = self.store.signal_feed({"signal_card_id": "s-new"})["items"][0]
        self.assertEqual((item["triage"]["outcome"], item["triage"]["source"]), ("geen_aansluiting_aangetoond", "mens"))
        self.assertEqual(item["triage"]["model"]["result"]["outcome"], "haakt_aan")
        ranked = self.store.signal_feed({"sort": "relevance", "basis": "arrival"})
        self.assertEqual([i["signal_card_id"] for i in ranked["items"]], ["s-old", "s-new"])

    def test_opgave_filter_reaches_the_opgave_through_its_deelopgave(self):
        self.store.save_triage_label({"signal_card_id": "s-new", "label_kind": "review", "outcome": "haakt_aan", "context_ids": ["VT-KLIMAAT"]})
        self.store.save_triage_label({"signal_card_id": "s-old", "label_kind": "review", "outcome": "onvoldoende_informatie", "context_ids": ["VT-EIWIT"]})
        ids = lambda filters: [i["signal_card_id"] for i in self.store.signal_feed(filters)["items"]]
        # VT-KLIMAAT valt onder KE-01 in een andere transitie; het signaal staat niet aan de poort bij KE-01.
        self.assertEqual(ids({"opgave": "KE-01"}), ["s-new"])
        self.assertEqual(ids({"opgave": "LV-01"}), ["s-old"])
        self.assertEqual(ids({"opgave": "VT-EIWIT"}), ["s-old"])
        self.assertEqual(ids({"opgave": "LV-02"}), [])

    def test_opgave_facet_counts_without_the_opgave_filter_and_within_the_outcome(self):
        self.store.save_triage_label({"signal_card_id": "s-new", "label_kind": "review", "outcome": "haakt_aan", "context_ids": ["VT-KLIMAAT"]})
        self.store.save_triage_label({"signal_card_id": "s-old", "label_kind": "review", "outcome": "onvoldoende_informatie", "context_ids": ["VT-EIWIT"]})
        def facets(filters):
            feed = self.store.signal_feed(filters)["facets"]
            return feed["opgaven"], feed["opgaven_alle"]

        beide = {"KE-01": 1, "VT-KLIMAAT": 1, "LV-01": 1, "VT-EIWIT": 1}
        self.assertEqual(facets({}), (beide, 2))
        self.assertEqual(facets({"opgave": "KE-01"}), (beide, 2))
        self.assertEqual(facets({"outcome": "haakt_aan"}), ({"KE-01": 1, "VT-KLIMAAT": 1}, 1))
        self.assertEqual(facets({"outcome": "haakt_aan", "opgave": "LV-01"}), ({"KE-01": 1, "VT-KLIMAAT": 1}, 1))
        self.assertEqual(facets({"q": "schimmel"}), ({"LV-01": 1, "VT-EIWIT": 1}, 1))

    def test_search_source_topic_facets_and_validation(self):
        self.assertEqual(self.store.signal_feed({"q": "schimmel"})["items"][0]["signal_card_id"], "s-old")
        feed = self.store.signal_feed({})
        self.assertIn({"value": "zuivel", "count": 2}, feed["facets"]["topics"])
        self.assertEqual({f["value"] for f in feed["facets"]["sources"]}, {"foodnavigator.com", "example.org"})
        self.assertEqual(self.store.signal_feed({"source": "example.org"})["items"][0]["signal_card_id"], "s-old")
        self.assertEqual(self.store.signal_feed({"topic": "zuivel", "limit": "1"})["total"], 2)
        self.assertEqual(len(self.store.signal_feed({"topic": "zuivel", "limit": "1"})["items"]), 1)
        for bad in ({"outcome": "x"}, {"basis": "x"}, {"date_from": "gisteren"}, {"date_from": "2026-09-10", "date_to": "2026-09-01"},
                    {"limit": "500"}, {"onbekend": "1"}):
            with self.assertRaises(StorageValidationError):
                self.store.signal_feed(bad)

    def test_no_hundred_card_cap(self):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT source_version_id FROM signal_card_runs LIMIT 1")
            version_id = cursor.fetchone()[0]
            for n in range(120):
                payload = card(f"bulk-{n}", text=f"Bulk {n}")
                run_id = str(uuid4())
                cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload) VALUES (%s, %s, %s, 'succeeded', '{}'::jsonb, %s::jsonb)",
                               (run_id, version_id, f"fp-bulk-{n}", json.dumps(payload)))
        feed = self.store.signal_feed({"limit": "200"})
        # De bulkkaarten zijn hetzelfde nieuws en staan onder één hoofdsignaal; geen enkel signaal valt weg.
        self.assertEqual(feed["signalen"], 122)
        self.assertEqual(sum(1 + len(item["related"]) for item in feed["items"]), 122)
        self.assertEqual(len(feed["items"]), feed["total"])

    def test_http_route(self):
        from src.radar_app.server import RadarApplication
        app = RadarApplication(SimpleNamespace(host="127.0.0.1", port=0, public_proxy_secret=None), store=self.store)
        server = app.create_server()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, data = request(server, "/api/research/signal-feed?date_from=2026-09-15&date_to=2026-09-21&basis=arrival&limit=10")
            self.assertEqual((status, data["total"], data["model_calls"]), (200, 1, 0))
            self.assertEqual(request(server, "/api/research/signal-feed?outcome=fout")[0], 400)
            self.assertEqual(request(server, "/api/research/signal-feed?limit=1&limit=2")[0], 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)


if __name__ == "__main__":
    unittest.main()
