"""Randgevallen in de opslag: dubbel afsluiten van een AI-run, twee besluiten tegelijk, een AI-stap op een ontwikkeling, het budget na een mislukte aanroep en de scopefilter van het bronoverzicht."""

import threading
import unittest
from copy import deepcopy
from decimal import Decimal
from uuid import uuid4

from _storage_extra_support import IsolatedStoreCase

from src.radar_app import storage_budget
from src.radar_app.openrouter_transport import OpenRouterTransportError
from src.radar_app.statussen import AiRunStatus
from src.radar_app.storage import StorageValidationError
from src.radar_app.taalmodel import budgeted_call
from test_signal_extraction import source_record


class AiRunAfsluitenTest(IsolatedStoreCase):
    def test_een_afgeronde_run_wordt_niet_overschreven(self):
        run_id = str(uuid4())
        self.store.start_ai_run("signal_placement_runs", run_id, {"procedure": {"procedure_key": "proef"}})
        self.store.finish_ai_run("signal_placement_runs", run_id, AiRunStatus.SUCCEEDED, result={"uitkomst": "goed"})

        with self.assertRaises(StorageValidationError):
            self.store.finish_ai_run("signal_placement_runs", run_id, AiRunStatus.UNCERTAIN, error="tweede afsluiting")

        run = self.store.list_ai_runs("signal_placement_runs", "proef", None)[0]
        self.assertEqual((run["status"], run["error"]), ("succeeded", None))

    def test_een_onbekende_run_geeft_een_fout(self):
        with self.assertRaises(StorageValidationError):
            self.store.finish_ai_run("signal_placement_runs", str(uuid4()), AiRunStatus.SUCCEEDED)


class TweeBesluitenTegelijkTest(IsolatedStoreCase):
    def test_het_tweede_besluit_ziet_het_eerste(self):
        baseline = self.store.save_baseline(None, {"title": "Proef", "change_sentence": "Er verandert iets."}, status="proposed", origin="manual")
        lezen = self.store.list_baselines
        beide_gelezen = threading.Barrier(2, timeout=0.5)

        def lezen_en_wachten():
            result = lezen()
            try:
                beide_gelezen.wait()
            except threading.BrokenBarrierError:
                pass
            return result

        self.store.list_baselines = lezen_en_wachten
        self.addCleanup(delattr, self.store, "list_baselines")
        uitkomsten: list[str] = []

        def besluit(status):
            try:
                self.store.decide_baseline(baseline["baseline_id"], {"status": status})
                uitkomsten.append(status)
            except StorageValidationError:
                uitkomsten.append("geweigerd")

        threads = [threading.Thread(target=besluit, args=(status,)) for status in ("accepted", "rejected")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)

        self.assertEqual(sorted(uitkomsten).count("geweigerd"), 1, uitkomsten)
        versies = self.count("baseline_development_versions", "WHERE baseline_id = %s", (baseline["baseline_id"],))
        self.assertEqual(versies, 2)


class AiStapSchrijftTest(IsolatedStoreCase):
    def _voorstel(self):
        return self.store.save_baseline(None, {"title": "Proef", "change_sentence": "Er verandert iets."}, status="proposed", origin="manual")

    def test_de_ai_stap_schrijft_op_de_versie_van_nu(self):
        baseline_id = self._voorstel()["baseline_id"]
        self.store.decide_baseline(baseline_id, {"status": "accepted", "content": {"title": "Titel van de mens"}})
        gezien: list[str] = []

        def velden(inhoud):
            gezien.append(inhoud["title"])
            return {"beschrijving": {"tekst": "Door AI."}}

        na = self.store.vul_baseline_aan(baseline_id, velden, "Beschrijving geschreven door AI.")

        self.assertEqual(gezien, ["Titel van de mens"])
        self.assertEqual((na["status"], na["content"]["title"], na["content"]["beschrijving"]), ("accepted", "Titel van de mens", {"tekst": "Door AI."}))

    def test_een_gestopte_ontwikkeling_krijgt_geen_uitkomst_van_een_ai_stap(self):
        baseline_id = self._voorstel()["baseline_id"]
        gestopt = self.store.decide_baseline(baseline_id, {"status": "rejected"})

        with self.assertRaises(StorageValidationError):
            self.store.vul_baseline_aan(baseline_id, lambda _: {"beschrijving": {"tekst": "Door AI."}}, "Beschrijving geschreven door AI.")

        nu = next(b for b in self.store.list_baselines() if b["baseline_id"] == baseline_id)
        self.assertEqual((nu["version_number"], nu["content"].get("beschrijving")), (gestopt["version_number"], None))


class BudgetNaEenMislukteAanroepTest(IsolatedStoreCase):
    RESERVERING = Decimal("0.01")

    def _verbruik(self):
        with self.store._connect() as connection, connection.cursor() as cursor:
            register = storage_budget.snapshot(cursor)
        return register["reserved_eur"], register["spent_eur"], register["unknown_eur"]

    def _mislukt(self, fout):
        def verstuur():
            raise fout

        with self.assertRaises(type(fout)):
            budgeted_call(self.store, self.RESERVERING, verstuur, lambda _: None)

    def test_een_aanroep_die_de_provider_weigert_kost_geen_budget(self):
        voor = self._verbruik()
        for status in (402, 429):
            self._mislukt(OpenRouterTransportError("Geweigerd.", http_status=status, category="provider_http_error"))
        self.assertEqual(self._verbruik(), voor, "de provider verwerkte niets en rekende niets")

    def test_een_aanroep_met_een_onzekere_afloop_houdt_haar_reservering_als_onbekend_verbruik(self):
        gereserveerd, besteed, onbekend = self._verbruik()
        self._mislukt(TimeoutError())
        self._mislukt(OpenRouterTransportError("Storing.", http_status=502, category="provider_http_error"))
        self.assertEqual(self._verbruik(), (gereserveerd, besteed, onbekend + 2 * self.RESERVERING))


class BronoverzichtScopeTest(IsolatedStoreCase):
    def test_de_lijst_onbekend_toont_wat_het_overzicht_onbekend_telt(self):
        records = []
        for index, scope in enumerate(("needs_review", None, "in_scope")):
            record = deepcopy(source_record())
            record.update(record_key=f"scope-test:{index}", source_version=f"scope-versie:{index}", publisher="Scopeproef")
            if scope:
                record["scope_status"] = scope
            else:
                record.pop("scope_status", None)
            records.append(record)
        self.store.save_source_inventory({"source": {"read_only": True}, "records": records})

        overzicht = next(p for p in self.store.get_source_overview()["publishers"] if p["publisher"] == "Scopeproef")
        lijst = self.store.list_source_articles("Scopeproef", "unknown", None, 50, 0)

        self.assertEqual(overzicht["scope"]["unknown"], 2)
        self.assertEqual(len(lijst["articles"]), 2)


if __name__ == "__main__":
    unittest.main()
