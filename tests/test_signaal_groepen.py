"""Stap 4, Onder de radar strook 3: groepen zonder ontwikkeling (bedrijf, technologie, beleid, knelpunt), uit code.

Het eerste deel draait zonder database op vaste kaarten. Het tweede deel draait de service tegen een tijdelijke
PostgreSQL: parkeren en terugkomen, Vraag voorstel via het nepcodeboek, Hang onder bekende.
"""

from __future__ import annotations

import json
import os
import unittest

from src.radar_app.ontwikkelingen import groepen
from src.radar_app.ontwikkelingen.groepen import SignalGroups, gedeelde_sleutels, groepeer, kenmerken, met_status
from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments
from src.radar_app.ontwikkelingen.plaatsing import SignalPlacementService

import test_plaatsing as placement_tests
from fakes import poort
from test_ontwikkeling import fake_baseline_model


def rij(card_id, title, *, publisher="bron.nl", published="2026-09-01", con="VT-EIWIT", summary="", soort="stap", **poortvelden):
    """Een rij zoals `_relevant_rows` haar geeft; `soort` en `poortvelden` vullen de poort (standaard een stap met TF-07)."""
    return {"signal_card_id": card_id, "title": title, "summary": summary, "publisher": publisher, "published_at": published,
            "triage": {"outcome": "haakt_aan", "matched_ids": [con] if con else [], "poort": poort(soort=soort, **poortvelden)}}


def kaart(*, orgs=(), techs=()):
    return {"event_mentions": [{"event_type": "production", "organizations": [{"name": o} for o in orgs],
                                "technologies": [{"term": t, "trl": trl} for t, trl in techs]}]}


class GroeperenTest(unittest.TestCase):
    def test_drie_soorten_groepen_uit_vaste_kaarten_zonder_deelopgavegroep(self):
        rows = {
            "a": rij("a", "Vivici bouwt fabriek", publisher="a.nl", published="2026-09-03"),
            "b": rij("b", "Vivici haalt geld op", publisher="b.nl", published="2026-09-01"),
            "c": rij("c", "Kabinet komt met subsidie voor eiwit", publisher="c.nl", published="2026-08-20", soort="instrument_of_regeling"),
            "d": rij("d", "Nieuwe wet voor novel food", publisher="d.nl", published="2026-08-10", soort="beleid_of_regel"),
            "e": rij("e", "Los signaal over bodem", publisher="e.nl", con="VT-GEZOND"),
        }
        cards = {
            "a": kaart(orgs=("Vivici B.V.",), techs=(("precisiefermentatie", "TRL 6"),)),
            "b": kaart(orgs=("Vivici",), techs=(("Precisiefermentatie", "TRL 7"),)),
            "c": kaart(orgs=("Ministerie van LVVN",)),
            "d": kaart(orgs=("EFSA",)),
            "e": kaart(techs=(("bodemmicrobioom", None),)),
        }
        uit = {g["groep_id"]: g for g in groepeer(rows, cards)}
        self.assertIn("bedrijf:vivici", uit)
        bedrijf = uit["bedrijf:vivici"]
        self.assertEqual((bedrijf["naam"], bedrijf["signal_card_ids"], bedrijf["onderbouwing"]["bronnen"], bedrijf["onderbouwing"]["gehaald"]),
                         ("Vivici B.V.", ["a", "b"], 2, True))
        self.assertEqual(bedrijf["deelopgave"], "VT-EIWIT")
        tech = uit["technologie:precisiefermentatie"]
        self.assertEqual((tech["trl_max"], tech["eerste"], tech["laatste"]), (7, "2026-09-01", "2026-09-03"))
        self.assertEqual({g["soort"] for g in uit.values()}, {"bedrijf", "technologie", "beleid"}, "de deelopgave vormt geen eigen groep")
        beleid = uit["beleid:algemeen"]
        self.assertEqual((set(beleid["signal_card_ids"]), beleid["naam"], beleid["deelopgave"]), ({"c", "d"}, "Beleid: algemeen", "VT-EIWIT"),
                         "beleid zonder lenstechnologie is één algemene groep, met de deelopgave als label")
        # Een signaal staat in meer groepen; een groep van één signaal verschijnt niet.
        self.assertTrue(all("a" in uit[k]["signal_card_ids"] for k in ("bedrijf:vivici", "technologie:precisiefermentatie")))
        self.assertNotIn("technologie:bodemmicrobioom", uit)
        # Volgorde: soort, dan omvang.
        self.assertEqual([g["soort"] for g in groepeer(rows, cards)][:1], ["bedrijf"])

    def test_lensterm_vormt_een_technologiegroep_en_drempel_telt_bronnen(self):
        rows = {"a": rij("a", "Start met precisiefermentatie van caseïne", publisher="x.nl"), "b": rij("b", "Tweede pilot precisiefermentatie", publisher="x.nl")}
        uit = {g["groep_id"]: g for g in groepeer(rows, {"a": kaart(), "b": kaart()})}
        lens = [g for g in uit.values() if g["soort"] == "technologie" and g["lens_id"]]
        self.assertTrue(lens, "de lens herkent precisiefermentatie als technologie")
        self.assertFalse(lens[0]["onderbouwing"]["gehaald"], "één bron haalt de drempel niet")

    def test_beleid_met_een_lenstechnologie_vormt_een_groep_per_technologie(self):
        rows = {"a": rij("a", "EFSA keurt precisiefermentatie van wei-eiwit goed", publisher="a.nl", soort="beleid_of_regel"),
                "b": rij("b", "Nieuwe regel voor precisiefermentatie", publisher="b.nl", con="VT-GEZOND", soort="beleid_of_regel")}
        uit = {g["groep_id"]: g for g in groepeer(rows, {"a": kaart(), "b": kaart()})}
        lens_id = uit[next(k for k in uit if k.startswith("technologie:TF-"))]["lens_id"]
        self.assertEqual(set(uit[f"beleid:{lens_id}"]["signal_card_ids"]), {"a", "b"})
        self.assertNotIn("beleid:algemeen", uit)

    def test_beleid_komt_alleen_uit_de_soort_van_de_poort(self):
        wet = rij("a", "Nieuwe wet voor novel food volgens de wetenschap", soort="stap")
        self.assertFalse(kenmerken(wet, kaart(orgs=("EFSA",)))["beleid"], "woorden in de titel maken geen beleid")
        self.assertFalse(kenmerken(rij("b", "Kabinet komt met subsidie", soort=None), kaart())["beleid"], "zonder soort geen beleid")
        self.assertTrue(kenmerken(rij("c", "Fabriek open", soort="instrument_of_regeling"), kaart())["beleid"])

    def test_lijkt_op_noemt_de_bekende_ontwikkeling_met_de_meeste_gedeelde_signalen(self):
        rows = {"a": rij("a", "Vivici bouwt fabriek", publisher="a.nl"), "b": rij("b", "Vivici haalt geld op", publisher="b.nl")}
        cards = {"a": kaart(orgs=("Vivici",)), "b": kaart(orgs=("Vivici B.V.",))}
        geplaatst = [kenmerken(rij(c, "Vivici opent pilot"), kaart(orgs=("Vivici",))) for c in ("x", "y")]
        doelen = [{"baseline_id": "b-een", "title": "Eén gedeeld", "sleutels": gedeelde_sleutels(geplaatst[:1])},
                  {"baseline_id": "b-pf", "title": "Opschaling precisiefermentatie", "sleutels": gedeelde_sleutels(geplaatst)}]
        uit = {g["groep_id"]: g for g in groepeer(rows, cards, doelen)}
        self.assertEqual(uit["bedrijf:vivici"]["lijkt_op"], {"baseline_id": "b-pf", "title": "Opschaling precisiefermentatie", "gedeeld": 2})
        self.assertIsNone({g["groep_id"]: g for g in groepeer(rows, cards, doelen[:1])}["bedrijf:vivici"]["lijkt_op"], "één gedeeld signaal is niet genoeg")
        self.assertIsNone({g["groep_id"]: g for g in groepeer(rows, cards)}["bedrijf:vivici"]["lijkt_op"])

    def test_dezelfde_soort_knelpunt_bij_twee_organisaties_is_een_terugkerend_knelpunt(self):
        rows = {"a": rij("a", "Alpha stelt fabriek uit", publisher="a.nl", published="2026-09-03"),
                "b": rij("b", "Beta vindt geen investeerder", publisher="b.nl", published="2026-09-02"),
                "c": rij("c", "Alpha zoekt nog kapitaal", publisher="c.nl", published="2026-09-01"),
                "d": rij("d", "Gamma wacht op toelating", publisher="d.nl")}
        cards = {"a": kaart(orgs=("Alpha",)), "b": kaart(orgs=("Beta B.V.",)), "c": kaart(orgs=("Alpha",)), "d": kaart(orgs=("Gamma",))}
        soorten = {"a": "KS-FINANCIERING", "b": "KS-FINANCIERING", "c": "KS-FINANCIERING", "d": "KS-REGELS"}
        uit = {g["groep_id"]: g for g in groepeer(rows, cards, knelpuntsoorten=soorten)}
        trend = uit["knelpunt:KS-FINANCIERING"]
        self.assertEqual((trend["soort"], trend["naam"], trend["signal_card_ids"], trend["organisaties"]),
                         ("knelpunt", "Financiering van opschaling", ["a", "b", "c"], ["Alpha", "Beta B.V."]))
        self.assertEqual({k: trend["onderbouwing"][k] for k in ("organisaties", "drempel_organisaties", "gehaald")}, {"organisaties": 2, "drempel_organisaties": 2, "gehaald": True})
        self.assertIsNone(trend["lijkt_op"])
        self.assertNotIn("knelpunt:KS-REGELS", uit, "één signaal is geen groep")
        self.assertEqual([g["soort"] for g in groepeer(rows, cards, knelpuntsoorten=soorten)][-1], "knelpunt")
        een_bedrijf = groepeer({c: rows[c] for c in ("a", "c")}, cards, knelpuntsoorten=soorten)
        trend = next(g for g in een_bedrijf if g["soort"] == "knelpunt")
        self.assertEqual((trend["onderbouwing"]["signalen"], trend["onderbouwing"]["bronnen"], trend["onderbouwing"]["gehaald"]), (2, 2, False),
                         "één bedrijf is een waarneming, ook uit twee bronnen")
        self.assertFalse([g for g in groepeer(rows, cards) if g["soort"] == "knelpunt"], "zonder soort knelpunt geen terugkerend knelpunt")

    def test_status_uit_besluit_en_een_geparkeerde_groep_komt_terug_als_zij_groeit(self):
        g = {"groep_id": "bedrijf:vivici", "soort": "bedrijf", "naam": "Vivici", "onderbouwing": {"signalen": 3}, "signal_card_ids": ["a", "b", "c"]}
        self.assertEqual(met_status([g], {})[0]["status"], "open")
        geparkeerd = {"bedrijf:vivici": {"status": "geparkeerd", "signal_card_ids": ["a", "b", "c"], "reason": "dun"}}
        self.assertEqual(met_status([g], geparkeerd)[0]["status"], "geparkeerd")
        gegroeid = {**g, "onderbouwing": {"signalen": 4}, "signal_card_ids": ["a", "b", "c", "d"]}
        uit = met_status([gegroeid], geparkeerd)[0]
        self.assertEqual((uit["status"], uit["teruggekomen"], uit["besluit"]["status"]), ("open", True, "geparkeerd"))

    def test_sleutel_en_trl(self):
        self.assertEqual(groepen.sleutel("Vivici B.V."), "vivici")
        self.assertEqual(groepen.sleutel("The Good Food Institute (GFI)"), "good-food-institute-gfi")
        self.assertEqual(groepen.trl_uit("TRL 6-7"), 6)
        self.assertIsNone(groepen.trl_uit("UNKNOWN"))


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class GroepenPostgreSQLTest(unittest.TestCase):
    TEXTS = {**placement_tests.PlacementPostgreSQLTest.TEXTS,
             "s6": "Zeta breidt fermentatie van zuiveleiwit uit in Wageningen.",
             "s7": "Eta start fermentatie van eiwit in Eindhoven."}
    setUp = placement_tests.PlacementPostgreSQLTest.setUp
    new_store = placement_tests.PlacementPostgreSQLTest.new_store
    drop = placement_tests.PlacementPostgreSQLTest.drop

    def groepen_service(self, transport=fake_baseline_model):
        return SignalGroups(self.store, SignalPlacementService(self.store, transport))

    def organisatie(self, card_id, naam):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE signal_card_versions SET payload = jsonb_set(payload, '{event_mentions,0,organizations}', %s::jsonb) WHERE signal_card_id = %s",
                           (json.dumps([{"name": naam}]), card_id))

    def technologie(self, card_id, term):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE signal_card_versions SET payload = jsonb_set(payload, '{event_mentions,0,technologies}', %s::jsonb) WHERE signal_card_id = %s",
                           (json.dumps([{"term": term}]), card_id))

    def test_groepen_uit_de_bak_met_parkeren_en_terugkomen(self):
        self.organisatie("s3", "Gamma Insects")
        self.organisatie("s4", "Gamma Insects B.V.")
        service = self.groepen_service()
        overzicht = service.overview()
        self.assertEqual(overzicht["status"], "ready")
        ids = {g["groep_id"]: g for g in overzicht["groepen"]}
        self.assertIn("bedrijf:gamma-insects", ids)
        self.assertEqual(set(ids["bedrijf:gamma-insects"]["signal_card_ids"]), {"s3", "s4"})
        self.assertEqual({k.split(":")[0] for k in ids} - set(groepen.GROEP_SOORTEN), set(), "groepen zijn er per bedrijf, technologie en beleid")
        self.assertEqual(overzicht["counts"]["signalen_in_pool"], 6, "s5 haakt niet aan en telt niet mee")
        for sleutel in ("groepen", "soorten", "filters", "deelopgaven", "counts", "configured"):
            self.assertIn(sleutel, overzicht)
        # Filters.
        self.assertTrue(all(g["soort"] == "bedrijf" for g in service.overview(soort="bedrijf")["groepen"]))
        self.assertEqual([g["groep_id"] for g in service.overview(q="gamma insects")["groepen"]], ["bedrijf:gamma-insects"])
        # Parkeren: een versie; de groep blijft, maar staat niet meer open.
        uit = service.parkeer("bedrijf:gamma-insects", {"reason": "Nog te dun."})
        self.assertEqual((uit["groep"]["status"], uit["groep"]["version_number"]), ("geparkeerd", 1))
        na = {g["groep_id"]: g for g in service.overview()["groepen"]}
        self.assertEqual(na["bedrijf:gamma-insects"]["status"], "geparkeerd")
        self.assertEqual(service.overview(status="geparkeerd")["counts"]["getoond"], 1)
        # Groeit de groep, dan komt zij terug als open.
        self.organisatie("s6", "Gamma Insects")
        terug = {g["groep_id"]: g for g in service.overview()["groepen"]}["bedrijf:gamma-insects"]
        self.assertEqual((terug["status"], terug["teruggekomen"], len(terug["signal_card_ids"])), ("open", True, 3))
        # Heropenen en afwijzen zijn versies; een afgewezen groep verdwijnt uit de standaardweergave.
        self.assertEqual(service.heropen("bedrijf:gamma-insects", {})["groep"]["version_number"], 2)
        service.wijs_af("bedrijf:gamma-insects", {"reason": "Zegt niets."})
        self.assertNotIn("bedrijf:gamma-insects", {g["groep_id"] for g in service.overview()["groepen"]})
        self.assertEqual(len(self.store.signal_group_history("bedrijf:gamma-insects")), 3)
        with self.assertRaises(ValueError):
            service.parkeer("bedrijf:bestaat-niet", {})

    def test_terugkerend_knelpunt_uit_de_bak_vraagt_geen_voorstel_en_kan_parkeren(self):
        self.organisatie("s3", "Gamma Insects")
        self.organisatie("s4", "Delta Feed")
        self.store.save_placements([{"signal_card_id": c, "status": "bak", "origin": "ai", "knelpuntsoort": "KS-FINANCIERING"} for c in ("s3", "s4")])
        service = self.groepen_service()
        overzicht = service.overview(soort="knelpunt")
        trend = {g["groep_id"]: g for g in overzicht["groepen"]}["knelpunt:KS-FINANCIERING"]
        self.assertEqual((trend["naam"], set(trend["signal_card_ids"]), trend["organisaties"], trend["onderbouwing"]["gehaald"]),
                         ("Financiering van opschaling", {"s3", "s4"}, ["Delta Feed", "Gamma Insects"], True))
        self.assertEqual(overzicht["counts"]["knelpunt"], 1)
        with self.assertRaisesRegex(ValueError, "terugkerend knelpunt is een patroon van waarnemingen"):
            service.vraag_voorstel("knelpunt:KS-FINANCIERING")
        uit = service.parkeer("knelpunt:KS-FINANCIERING", {"reason": "Eerst meer meldingen."})
        self.assertEqual((uit["groep"]["soort"], uit["groep"]["status"]), ("knelpunt", "geparkeerd"))

    def test_hang_onder_bekende_en_vraag_voorstel_maakt_een_voorstel_in_strook_1(self):
        self.organisatie("s1", "Alpha")
        self.organisatie("s2", "Alpha B.V.")
        self.organisatie("s3", "Gamma Insects")
        self.organisatie("s4", "Gamma Insects")
        for card_id in ("s1", "s2", "s6", "s7"):
            self.technologie(card_id, "precisiefermentatie")
        service = self.groepen_service()
        bekend = self.store.save_baseline(None, {"title": "Bekende ontwikkeling", "change_sentence": "Zin.", "kind": "ontwikkeling"},
                                          status="accepted", origin="manual")["baseline_id"]
        # Hang onder bekende: de signalen van de groep gaan als voorstel onder de gevolgde ontwikkeling; de groep verlaat de bak.
        groep = next(g for g in service.overview()["groepen"] if g["groep_id"] == "bedrijf:alpha")
        voor = len([p for p in self.store.current_placements().values() if p["status"] == "voorstel"])
        uit = service.hang_onder("bedrijf:alpha", {"target_baseline_id": bekend, "reason": "Hoort erbij."})
        self.assertEqual((uit["status"], uit["groep"]["status"], uit["moved_signals"]), ("stored", "onder_bekende", 2))
        plaatsingen = self.store.current_placements()
        self.assertEqual(len([p for p in plaatsingen.values() if p["status"] == "voorstel"]), voor + 2)
        self.assertTrue(all(plaatsingen[c]["baseline_id"] == bekend and plaatsingen[c]["status"] == "voorstel" for c in groep["signal_card_ids"]))
        self.assertNotIn("bedrijf:alpha", {g["groep_id"] for g in service.overview()["groepen"]})
        with self.assertRaises(ValueError):
            service.hang_onder("bedrijf:gamma-insects", {"target_baseline_id": "baseline:onbekend"})
        techniek = {g["groep_id"]: g for g in service.overview()["groepen"]}["technologie:precisiefermentatie"]
        self.assertEqual(set(techniek["signal_card_ids"]), {"s6", "s7"})
        self.assertEqual(techniek["lijkt_op"], {"baseline_id": bekend, "title": "Bekende ontwikkeling", "gedeeld": 2},
                         "de signalen in de bak delen hun technologie met de twee signalen onder de bekende ontwikkeling")
        groep_id = "bedrijf:gamma-insects"
        uit = service.vraag_voorstel(groep_id)
        self.assertTrue(uit["proposals"], "het nepcodeboek vindt in de insectengroep een ontwikkeling")
        self.assertEqual(uit["al_bekend"], [])
        self.assertEqual((uit["groep"]["status"], uit["groep"]["baseline_id"]), ("voorgesteld", uit["proposals"][0]["baseline_id"]))
        gevolgd = FollowedDevelopments(self.store, service.placements, fake_baseline_model)
        wachtrij = {p["baseline_id"]: p for p in gevolgd.overview()["proposals"]}
        self.assertIn(uit["proposals"][0]["baseline_id"], wachtrij)
        self.assertEqual(wachtrij[uit["proposals"][0]["baseline_id"]]["herkomst"], "patroon")
        # Zonder taalmodel geen voorstel.
        with self.assertRaises(ValueError):
            self.groepen_service(None).vraag_voorstel(groep_id)

if __name__ == "__main__":
    unittest.main()
