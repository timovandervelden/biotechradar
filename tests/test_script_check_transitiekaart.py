"""Basistests voor scripts/check_transitiekaart.py (verwijzingscontrole van kaarten/transitiekaart.yaml)."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_transitiekaart.py"


def laad_script():
    spec = importlib.util.spec_from_file_location("script_check_transitiekaart", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def geldige_kaart() -> dict:
    return {
        "schema_versie": "transitiekaart-v4",
        "lagen": [{"id": "L1"}],
        "begrippen": {"begrip": {"laag": "L1"}, "richting": {"laag": "L1", "waarden": [{"id": "versterkt", "tekst": "Dichter bij het doel."}]}},
        "instrumentstatus": [{"id": "sluit_aan", "tekst": "Past."}],
        "uitgangspunten": [{"id": "PR-01"}],
        "bakken": {"B1": {"uitgangspunten": ["PR-01"]}},
        "systeemfactoren": [{"id": "SYS-01"}],
        "fasen": {"opbouw": ["F1"], "afbouw": ["F2"]},
        "paden": [{"id": "PAD-A", "handelingsperspectief": "HP1"}],
        "handelingsperspectief": {
            "kolommen": [{"id": "HP1", "stuurt_op": [{"id": "HP1a", "deelopgave": "D1", "uitgangspunt": "PR-01"}]}],
        },
        "transities": [{
            "id": "T1",
            "betekenis": "Transitie.",
            "doelen_en_afspraken": [{"id": "DOEL-01", "deelopgave": "D1", "bak": "B1"}],
            "opgaven": [{"id": "CON-01", "betekenis": {"value_state": "UNKNOWN"}, "deelopgaven": [
                {"id": "D1", "bak": "B1", "ja_als": "ja", "nee_als": "nee", "doel": "DOEL-01", "betekenis": "Deelopgave."},
            ]}],
            "deelopgaven_elders": [{"id": "D2", "bak": "B1", "ja_als": "ja", "nee_als": "nee", "onder_opgave": "CON-01", "betekenis": "Elders."}],
        }],
        "overheidstaken": [{"id": "OT1", "past_bij": ["F1", "SYS-01", "PAD-A"]}],
        "oorzaken": [{"id": "OORZ1", "systeemfactor": "SYS-01"}],
    }


def geldige_lens() -> dict:
    return {
        "mechanismen": {"M1": {}},
        "technologieen": [{"id": "TECH1", "opgaven": ["CON-01"], "bm": ["M1"]}],
        "primaire_transities": ["T1"],
    }


class CheckTransitiekaartTest(unittest.TestCase):
    def setUp(self):
        self.m = laad_script()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.map = Path(self._tmp.name)
        self.kaart_pad = self.map / "transitiekaart.yaml"

    def schrijf(self, kaart=None, lens=None, domein="biotech"):
        kaart = geldige_kaart() if kaart is None else kaart
        self.kaart_pad.write_text(yaml.safe_dump(kaart, allow_unicode=True), encoding="utf-8")
        if lens is not None:
            (self.map / "domeinen" / domein).mkdir(parents=True, exist_ok=True)
            (self.map / "domeinen" / domein / "lens.yaml").write_text(yaml.safe_dump(lens), encoding="utf-8")
        return self.kaart_pad

    def fouten(self, wijzig=None, lens=None):
        kaart = geldige_kaart()
        if wijzig:
            wijzig(kaart)
        self.schrijf(kaart, lens)
        return self.m.check(self.kaart_pad)

    def assertFout(self, fouten, fragment):
        self.assertTrue(any(fragment in f for f in fouten), f"{fragment!r} niet in {fouten}")

    # --- check() ---

    def test_geldige_kaart_en_lens_geeft_geen_fouten(self):
        self.assertEqual(self.fouten(lens=geldige_lens()), [])

    def test_echte_kaart_en_lenzen_geven_geen_fouten(self):
        self.assertEqual(self.m.check(ROOT / "kaarten" / "transitiekaart.yaml"), [])

    def test_verkeerde_schema_versie(self):
        self.assertFout(self.fouten(lambda k: k.update(schema_versie="v3")), "schema_versie moet transitiekaart-v4 zijn")

    def test_ontbrekende_schema_versie(self):
        self.assertFout(self.fouten(lambda k: k.pop("schema_versie")), "schema_versie")

    def test_begrip_met_onbekende_laag(self):
        self.assertFout(self.fouten(lambda k: k["begrippen"].update(slecht={"laag": "L9"})), "begrip slecht: laag 'L9'")

    def test_begrip_zonder_laag(self):
        self.assertFout(self.fouten(lambda k: k["begrippen"].update(leeg={})), "begrip leeg: laag 'None'")

    def test_woordenlijst_vraagt_uniek_id_en_tekst(self):
        self.assertFout(self.fouten(lambda k: k.update(instrumentstatus=["sluit_aan"])),
                        "woordenlijst instrumentstatus: ieder woord heeft een uniek id en een tekst")
        self.assertFout(self.fouten(lambda k: k["instrumentstatus"].append({"id": "sluit_aan", "tekst": "Dubbel."})),
                        "woordenlijst instrumentstatus: ieder woord heeft een uniek id en een tekst")
        self.assertFout(self.fouten(lambda k: k["begrippen"]["richting"]["waarden"].append({"id": "remt"})),
                        "woordenlijst begrippen.richting.waarden: ieder woord heeft een uniek id en een tekst")

    def test_soortvraag_vraagt_opties_met_id_naam_en_tekst_en_een_ruis_optie(self):
        soort = {"vraag": "Wat meldt de bron?", "ruis": "geen", "opties": [{"id": "stap", "naam": "stap", "tekst": "Een stap."}, {"id": "geen", "naam": "geen", "tekst": "Niets."}]}
        self.assertEqual(self.fouten(lambda k: k.update(toets={"triage": {"soortvraag": soort}})), [])
        self.assertFout(self.fouten(lambda k: k.update(toets={"triage": {"soortvraag": {**soort, "opties": soort["opties"] + [dict(soort["opties"][0])]}}})),
                        "toets.triage.soortvraag: een vraag en opties met een uniek id, een naam en een tekst")
        self.assertFout(self.fouten(lambda k: k.update(toets={"triage": {"soortvraag": {**soort, "opties": [{"id": "stap", "naam": "stap"}]}}})),
                        "toets.triage.soortvraag: een vraag en opties met een uniek id, een naam en een tekst")
        self.assertFout(self.fouten(lambda k: k.update(toets={"triage": {"soortvraag": {**soort, "ruis": "mening"}}})),
                        "toets.triage.soortvraag: ruis is het id van een optie")

    def test_opgavevraag_vraagt_plaatshouders_en_een_opgave_met_criteria(self):
        vraag = {"vraag": "Past dit onder '{naam}': {omschrijving}?", "ja_als": "{ja_als}", "nee_als": "{nee_als} {nee_altijd}", "nee_altijd": "Nooit medisch."}

        def met_criteria(k):
            k.update(toets={"triage": {"opgavevraag": vraag}})
            k["transities"][0]["opgaven"][0].update(ja_als="Ja.", nee_als="Nee.")
        self.assertEqual(self.fouten(met_criteria), [])
        self.assertFout(self.fouten(lambda k: k.update(toets={"triage": {"opgavevraag": vraag}})),
                        "toets.triage.opgavevraag: minstens één opgave heeft ja_als en nee_als")
        for veld, waarde in (("vraag", "Past dit onder {naam}?"), ("ja_als", "Ja."), ("nee_als", "{nee_als}"), ("nee_altijd", "")):
            self.assertFout(self.fouten(lambda k: k.update(toets={"triage": {"opgavevraag": {**vraag, veld: waarde}}})),
                            "toets.triage.opgavevraag: een vraag met {naam} en {omschrijving}, ja_als met {ja_als}, nee_als met {nee_als} en {nee_altijd}, en een nee_altijd")

    def test_innovatievraag_vraagt_type_en_naam_met_drempel_en_maximum(self):
        naam = {"vraag": "Welke innovatie?", "optie": "{naam}. Herkenbaar aan: {trefwoorden}.", "nieuw": {"tekst": "Nieuw."}, "geen": {"tekst": "Geen."}, "drempel": 0.25, "max_innovaties": 2}
        vraag = {"type": {"vraag": "Welk type?", "geen": {"tekst": "Geen."}}, "naam": naam}
        self.assertEqual(self.fouten(lambda k: k.update(toets={"triage": {"innovatievraag": vraag}})), [])
        self.assertFout(self.fouten(lambda k: k.update(toets={"triage": {"innovatievraag": {**vraag, "type": {"vraag": "Welk type?"}}}})),
                        "toets.triage.innovatievraag.type: een vraag en een tekst voor geen")
        for veld, waarde in (("optie", "{naam}"), ("nieuw", {}), ("drempel", 1), ("drempel", 0), ("max_innovaties", 0), ("max_innovaties", "2")):
            self.assertFout(self.fouten(lambda k: k.update(toets={"triage": {"innovatievraag": {**vraag, "naam": {**naam, veld: waarde}}}})),
                            "toets.triage.innovatievraag.naam: een vraag, een optie met {naam} en {trefwoorden}, teksten voor nieuw en geen, "
                            "een drempel tussen 0 en 1 en max_innovaties van minstens 1")

    def test_deelopgavevraag_vraagt_naam_doel_en_maximum(self):
        vraag = {"vraag": "Raakt dit '{naam}': {doel}?", "max_deelopgaven": 3}
        self.assertEqual(self.fouten(lambda k: k.update(toets={"triage": {"deelopgavevraag": vraag}})), [])
        for wijziging in ({"vraag": "Raakt dit {naam}?"}, {"max_deelopgaven": 0}, {"max_deelopgaven": None}):
            self.assertFout(self.fouten(lambda k: k.update(toets={"triage": {"deelopgavevraag": {**vraag, **wijziging}}})),
                            "toets.triage.deelopgavevraag: een vraag met {naam} en {doel} en max_deelopgaven van minstens 1")

    def test_redenen_van_de_triage_hebben_vijf_teksten(self):
        redenen = {"haakt_aan": "Past onder {opgaven}.", "ruis": "Ruis.", "geen_opgave": "Geen opgave.", "twijfel_opgave": "Twijfel.", "onvolledig": "Onvolledig."}
        self.assertEqual(self.fouten(lambda k: k.update(toets={"triage": {"redenen": redenen}})), [])
        self.assertFout(self.fouten(lambda k: k.update(toets={"triage": {"redenen": {**redenen, "onvolledig": ""}}})),
                        "toets.triage.redenen: een tekst voor haakt_aan, ruis, geen_opgave, twijfel_opgave en onvolledig")

    def test_innovatietypen_vragen_uniek_id_naam_en_tekst(self):
        typen = [{"id": "technologisch", "naam": "Technologisch", "tekst": "Nieuwe techniek."}]
        self.assertEqual(self.fouten(lambda k: k.update(innovatietypen=typen)), [])
        self.assertFout(self.fouten(lambda k: k.update(innovatietypen=typen + [dict(typen[0])])), "innovatietypen: ieder type heeft een uniek id, een naam en een tekst")
        self.assertFout(self.fouten(lambda k: k.update(innovatietypen=[{"id": "sociaal", "naam": "Sociaal"}])), "innovatietypen: ieder type heeft een uniek id, een naam en een tekst")

    def test_innovatieregel_van_een_ontwikkeling_vraagt_tekst_en_herkomst(self):
        self.assertFout(self.fouten(lambda k: k["begrippen"].update(ontwikkeling={"laag": "L1", "innovatie": {"tekst": "Eén innovatie."}})),
                        "begrippen.ontwikkeling.innovatie: een tekst en een herkomst")

    def test_lens_innovatie_met_onbekende_opgave_of_onbekend_type(self):
        lens = {**geldige_lens(), "innovaties": [{"id": "IN-01", "type": "consument", "opgaven": ["CON-01"]}]}
        self.assertEqual(self.fouten(lambda k: k.update(innovatietypen=[{"id": "consument", "naam": "Consument", "tekst": "Aanbod."}]), lens=lens), [])
        fouten = self.fouten(lens={**lens, "innovaties": [{"id": "IN-01", "type": "consument", "opgaven": ["CON-99"]}]})
        self.assertFout(fouten, "lens biotech, IN-01: opgave CON-99 bestaat niet")
        self.assertFout(fouten, "lens biotech, IN-01: innovatietype consument bestaat niet")

    def test_toets_bestaand_vraagt_een_optie_met_titel_veranderingszin_en_object(self):
        bestaand = {"data_noot": "Data.", "vraag": "Bestaat dit al?", "optie": "{titel}: {veranderingszin} ({object})", "nieuw": "Nieuw.", "herkomst": "voorstel"}
        self.assertEqual(self.fouten(lambda k: k.update(toets={"bestaand": bestaand})), [])
        self.assertFout(self.fouten(lambda k: k.update(toets={"bestaand": {**bestaand, "optie": "{titel}"}})),
                        "toets.bestaand: data_noot, vraag, nieuw, herkomst en een optie met {titel}, {veranderingszin} en {object}")

    def test_identiteit_van_een_ontwikkeling_vraagt_tekst_en_herkomst(self):
        self.assertFout(self.fouten(lambda k: k["begrippen"].update(ontwikkeling={"laag": "ontwikkeling", "identiteit": {"tekst": "Eén ding."}})),
                        "begrippen.ontwikkeling.identiteit: een tekst en een herkomst")
        self.assertFout(self.fouten(lambda k: k["begrippen"].update(ontwikkeling={"laag": "ontwikkeling", "opgaven": {"herkomst": "voorstel"}})),
                        "begrippen.ontwikkeling.opgaven: een tekst en een herkomst")

    def test_toets_opgaven_vraagt_de_velden_van_de_deelopgave(self):
        opgaven = {"data_noot": "Data.", "vraag": "Raakt dit {naam}? {betekenis} {opgave_betekenis} {transitie_betekenis}", "ja_als": "Ja. {ja_als}", "nee_als": "Nee. {nee_als}",
                   "richting": "Richting voor {naam}?", "herkomst": "voorstel"}
        self.assertEqual(self.fouten(lambda k: k.update(toets={"opgaven": opgaven})), [])
        self.assertFout(self.fouten(lambda k: k.update(toets={"opgaven": {**opgaven, "vraag": "Raakt dit {naam}?"}})),
                        "toets.opgaven: data_noot, herkomst, een vraag met {naam}, {betekenis}, {opgave_betekenis} en {transitie_betekenis}, "
                        "ja_als met {ja_als}, nee_als met {nee_als} en een richting met {naam}")

    def test_transitie_opgave_en_deelopgave_hebben_een_betekenis_of_unknown(self):
        self.assertFout(self.fouten(lambda k: k["transities"][0].pop("betekenis")),
                        "transitie T1: betekenis ontbreekt (een tekst of {value_state: UNKNOWN})")
        self.assertFout(self.fouten(lambda k: k["transities"][0]["opgaven"][0].update(betekenis={"value_state": "NOT_SPECIFIED"})),
                        "opgave CON-01: betekenis ontbreekt (een tekst of {value_state: UNKNOWN})")
        self.assertFout(self.fouten(lambda k: k["transities"][0]["opgaven"][0]["deelopgaven"][0].update(betekenis="  ")),
                        "deelopgave D1: betekenis ontbreekt (een tekst of {value_state: UNKNOWN})")
        self.assertFout(self.fouten(lambda k: k["transities"][0]["deelopgaven_elders"][0].pop("betekenis")),
                        "deelopgave D2: betekenis ontbreekt (een tekst of {value_state: UNKNOWN})")

    def test_plaatsingsopties_vragen_uniek_id_en_tekst(self):
        self.assertFout(self.fouten(lambda k: k.update(toets={"plaatsing": {"rol": {"opties": [{"id": "supporting"}]}}})),
                        "woordenlijst toets.plaatsing.rol.opties: ieder woord heeft een uniek id en een tekst")

    def test_knelpuntsoort_heeft_een_optie_per_soort_knelpunt_plus_geen(self):
        def met(opties):
            def wijzig(k):
                k["knelpunt"] = {"soorten": [{"id": "KS-A", "naam": "A"}, {"id": "KS-B", "naam": "B"}]}
                k["toets"] = {"plaatsing": {"knelpuntsoort": {"vraag": "Welke soort?", "opties": opties}}}
            return wijzig
        a, b, geen = ({"id": i, "tekst": f"Tekst {i}."} for i in ("KS-A", "KS-B", "geen"))
        self.assertEqual(self.fouten(met([a, b, geen])), [])
        fout = "toets.plaatsing.knelpuntsoort: een vraag en precies een optie per knelpunt.soorten, plus geen"
        self.assertFout(self.fouten(met([a, geen])), fout)
        self.assertFout(self.fouten(met([a, b])), fout)
        self.assertFout(self.fouten(met([a, b, geen, {"id": "KS-X", "tekst": "Onbekend."}])), fout)
        self.assertFout(self.fouten(met([a, b, {"id": "geen"}])), "woordenlijst toets.plaatsing.knelpuntsoort.opties: ieder woord heeft een uniek id en een tekst")

    def test_routetabel_heeft_een_route_per_soort_plus_onbekend(self):
        soort = {"vraag": "Wat meldt de bron?", "ruis": "geen", "opties": [{"id": "stap", "naam": "stap", "tekst": "Een stap."}, {"id": "geen", "naam": "geen", "tekst": "Niets."}]}

        def met(route):
            return lambda k: k.update(toets={"triage": {"soortvraag": soort}, "plaatsing": {"route_per_soort": route}})
        goed = {"tabel": {"stap": "kiezen", "geen": "kiezen", "onbekend": "kiezen"}, "herkomst": "voorstel"}
        self.assertEqual(self.fouten(met(goed)), [])
        fout = "toets.plaatsing.route_per_soort: een tabel met precies een route per optie van toets.triage.soortvraag plus onbekend"
        self.assertFout(self.fouten(met({**goed, "tabel": {"stap": "kiezen", "onbekend": "kiezen"}})), fout)
        self.assertFout(self.fouten(met({**goed, "tabel": {**goed["tabel"], "kennis": "kiezen"}})), fout)
        self.assertFout(self.fouten(met({**goed, "tabel": {**goed["tabel"], "stap": "bak"}})), fout)
        self.assertFout(self.fouten(met({"tabel": goed["tabel"]})), fout)
        self.assertFout(self.fouten(met(goed["tabel"])), fout)

    def test_vensters_hebben_een_uniek_id_en_soorten_uit_de_soortvraag(self):
        soort = {"vraag": "Wat meldt de bron?", "ruis": "geen", "opties": [{"id": "beleid_of_regel", "naam": "beleid", "tekst": "Een regel."}, {"id": "geen", "naam": "geen", "tekst": "Niets."}]}

        def met(vensters):
            return lambda k: k.update(toets={"triage": {"soortvraag": soort}}, onder_de_radar={"vensters": vensters})
        stokt, beleid = {"id": "stokt", "naam": "Wat stokt"}, {"id": "beleid", "naam": "Beleid", "soorten": ["beleid_of_regel"]}
        self.assertEqual(self.fouten(met([stokt, beleid])), [])
        fout = "onder_de_radar.vensters: ieder venster heeft een uniek id; soorten zijn opties van toets.triage.soortvraag"
        self.assertFout(self.fouten(met([stokt, dict(stokt)])), fout)
        self.assertFout(self.fouten(met([stokt, {"naam": "Zonder id"}])), fout)
        self.assertFout(self.fouten(met([stokt, {**beleid, "soorten": ["beleid_of_regel", "instrument_of_regeling"]}])), fout)

    def test_vrijstelling_gemengd_noemt_alleen_innovatietypen(self):
        typen = [{"id": "beleid", "naam": "Beleidsinnovatie", "tekst": "Een regel."}]

        def met(vrijstelling):
            return lambda k: k.update(innovatietypen=typen, innovatie={"vrijstelling_gemengd": vrijstelling})
        goed = {"typen": ["beleid"], "tekst": "Beleid mag meer innovaties raken.", "herkomst": "voorstel"}
        self.assertEqual(self.fouten(met(goed)), [])
        fout = "innovatie.vrijstelling_gemengd: typen uit innovatietypen, een tekst en een herkomst"
        self.assertFout(self.fouten(met({**goed, "typen": ["beleid", "sociaal"]})), fout)
        self.assertFout(self.fouten(met({**goed, "typen": "beleid"})), fout)
        self.assertFout(self.fouten(met({"typen": ["beleid"]})), fout)

    def test_fasevraag_heeft_een_optie_per_fase_plus_niet_te_zeggen(self):
        def met(opties):
            def wijzig(k):
                k["toets"] = {"triage": {"fasevraag": {"vraag": "Welke fase?", "opties": opties}}}
            return wijzig
        op, af, geen = ({"id": i, "tekst": f"Tekst {i}."} for i in ("F1", "F2", "niet_te_zeggen"))
        self.assertEqual(self.fouten(met([op, af, geen])), [])
        fout = "toets.triage.fasevraag: een vraag en precies een optie per fase in fasen.opbouw en fasen.afbouw, plus niet_te_zeggen"
        self.assertFout(self.fouten(met([op, geen])), fout)
        self.assertFout(self.fouten(met([af, op, geen])), fout)

    def test_bijdrageschaal_heeft_vier_stappen(self):
        self.assertEqual(self.fouten(lambda k: k.update(bijdrage_schaal={2: "a", 1: "b", 0: "c", -1: "d"})), [])
        self.assertFout(self.fouten(lambda k: k.update(bijdrage_schaal={2: "a", 1: "b", 0: "c"})), "bijdrage_schaal: de stappen zijn 2, 1, 0 en -1")

    def test_bak_met_onbekend_uitgangspunt(self):
        self.assertFout(self.fouten(lambda k: k["bakken"]["B1"].update(uitgangspunten=["PR-99"])), "bak B1: uitgangspunt PR-99")

    def test_deelopgave_met_onbekende_bak(self):
        def wijzig(k):
            k["transities"][0]["opgaven"][0]["deelopgaven"][0]["bak"] = "B9"
        self.assertFout(self.fouten(wijzig), "deelopgave D1: bak 'B9'")

    def test_deelopgave_zonder_ja_als_en_nee_als(self):
        def wijzig(k):
            deel = k["transities"][0]["opgaven"][0]["deelopgaven"][0]
            del deel["ja_als"]
            deel["nee_als"] = ""
        fouten = self.fouten(wijzig)
        self.assertFout(fouten, "deelopgave D1: ja_als ontbreekt")
        self.assertFout(fouten, "deelopgave D1: nee_als ontbreekt")

    def test_bewijspunten_en_grensgevallen_van_een_deelopgave(self):
        def wijzig(k):
            deel = k["transities"][0]["opgaven"][0]["deelopgaven"][0]
            deel["bewijspunten"] = [{"id": "D1.B1", "vraag": "Noemt de bron een product?", "ja_als": "Ja.", "essentieel": False},
                                    {"id": "D1.B1", "vraag": "Noemt de bron een markt?", "ja_als": "Ja.", "nee_als": "Nee.", "essentieel": False}]
            deel["grensgevallen"] = [{"situatie": "Een fabriek opent.", "antwoord": "misschien", "waarom": "Onduidelijk."}]
        fouten = self.fouten(wijzig)
        self.assertFout(fouten, "deelopgave D1: bewijspunt D1.B1 mist nee_als")
        self.assertFout(fouten, "deelopgave D1: bewijspunt-id komt dubbel voor")
        self.assertFout(fouten, "deelopgave D1: minstens één bewijspunt moet essentieel zijn")
        self.assertFout(fouten, "deelopgave D1: grensgeval vraagt situatie, antwoord ja of nee, en waarom")

    def test_deelopgave_met_onbekend_doel(self):
        def wijzig(k):
            k["transities"][0]["opgaven"][0]["deelopgaven"][0]["doel"] = "DOEL-99"
        self.assertFout(self.fouten(wijzig), "deelopgave D1: doel DOEL-99")

    def test_deelopgave_doel_mag_geen_tekst_zijn(self):
        """Een doel dat geen string is (bijvoorbeeld een lijst) wordt niet gecontroleerd."""
        def wijzig(k):
            k["transities"][0]["opgaven"][0]["deelopgaven"][0]["doel"] = ["DOEL-99"]
        self.assertEqual(self.fouten(wijzig), [])

    def test_deelopgave_elders_met_onbekende_onder_opgave(self):
        def wijzig(k):
            k["transities"][0]["deelopgaven_elders"][0]["onder_opgave"] = "CON-99"
        self.assertFout(self.fouten(wijzig), "deelopgave D2: onder_opgave CON-99")

    def test_deelopgave_als_losse_tekst_wordt_overgeslagen(self):
        def wijzig(k):
            k["transities"][0]["opgaven"][0]["deelopgaven"].append("gewoon tekst")
        self.assertEqual(self.fouten(wijzig), [])

    def test_doel_met_onbekende_deelopgave_en_bak(self):
        def wijzig(k):
            k["transities"][0]["doelen_en_afspraken"][0].update(deelopgave="D9", bak="B9")
        fouten = self.fouten(wijzig)
        self.assertFout(fouten, "doel DOEL-01: deelopgave D9")
        self.assertFout(fouten, "doel DOEL-01: bak 'B9'")

    def test_doel_zonder_deelopgave_is_toegestaan(self):
        def wijzig(k):
            k["transities"][0]["doelen_en_afspraken"][0]["deelopgave"] = None
        self.assertEqual(self.fouten(wijzig), [])

    def test_pad_met_onbekend_handelingsperspectief(self):
        self.assertFout(self.fouten(lambda k: k["paden"][0].update(handelingsperspectief="HP9")), "pad PAD-A: handelingsperspectief HP9")

    def test_stuurt_op_met_onbekende_verwijzingen(self):
        def wijzig(k):
            item = k["handelingsperspectief"]["kolommen"][0]["stuurt_op"][0]
            item.update(deelopgave="D9", uitgangspunt="PR-99")
        fouten = self.fouten(wijzig)
        self.assertFout(fouten, "handelingsperspectief HP1a: deelopgave D9")
        self.assertFout(fouten, "handelingsperspectief HP1a: uitgangspunt PR-99")

    def test_handelingsperspectieven_als_alternatieve_sleutel(self):
        def wijzig(k):
            kolommen = k.pop("handelingsperspectief")["kolommen"]
            k["handelingsperspectieven"] = kolommen
        self.assertEqual(self.fouten(wijzig), [])

    def test_overheidstaak_met_onbekende_past_bij(self):
        self.assertFout(self.fouten(lambda k: k["overheidstaken"][0].update(past_bij=["XXX"])), "overheidstaak OT1: past_bij XXX")

    def test_oorzaak_met_onbekende_systeemfactor(self):
        self.assertFout(self.fouten(lambda k: k["oorzaken"][0].update(systeemfactor="SYS-99")), "oorzaak OORZ1: systeemfactor SYS-99")

    def test_lens_met_onbekende_opgave_mechanisme_en_transitie(self):
        lens = geldige_lens()
        lens["technologieen"][0].update(opgaven=["CON-99"], bm=["M9"])
        lens["primaire_transities"] = ["T9"]
        fouten = self.fouten(lens=lens)
        self.assertFout(fouten, "lens biotech, TECH1: opgave CON-99")
        self.assertFout(fouten, "lens biotech, TECH1: mechanisme M9")
        self.assertFout(fouten, "lens biotech: transitie T9")

    def test_lens_gebruikt_mechanismen_als_bm_ontbreekt(self):
        lens = geldige_lens()
        lens["technologieen"][0].pop("bm")
        lens["technologieen"][0]["mechanismen"] = ["M9"]
        self.assertFout(self.fouten(lens=lens), "mechanisme M9")

    def test_lens_met_underscore_wordt_overgeslagen(self):
        kaart = geldige_kaart()
        slecht = geldige_lens()
        slecht["technologieen"][0]["opgaven"] = ["CON-99"]
        self.schrijf(kaart, slecht, domein="_sjabloon")
        self.assertEqual(self.m.check(self.kaart_pad), [])

    def test_zonder_domeinenmap_geen_fout(self):
        self.assertEqual(self.fouten(), [])

    def test_meerdere_fouten_worden_samen_gemeld(self):
        def wijzig(k):
            k["schema_versie"] = "x"
            k["oorzaken"][0]["systeemfactor"] = "SYS-99"
            k["bakken"]["B1"]["uitgangspunten"] = ["PR-99"]
        self.assertEqual(len(self.fouten(wijzig)), 3)

    def test_lege_kaart_zonder_secties_geeft_alleen_schemafout(self):
        self.kaart_pad.write_text("schema_versie: transitiekaart-v4\n", encoding="utf-8")
        self.assertEqual(self.m.check(self.kaart_pad), [])

    def test_kaart_bestand_ontbreekt_geeft_oserror(self):
        with self.assertRaises(OSError):
            self.m.check(self.map / "bestaat-niet.yaml")

    def test_leeg_yaml_bestand_geeft_attributeerror(self):
        """Huidig gedrag: een leeg bestand (yaml -> None) breekt met AttributeError in plaats van een nette melding."""
        self.kaart_pad.write_text("", encoding="utf-8")
        with self.assertRaises(AttributeError):
            self.m.check(self.kaart_pad)

    def test_check_is_idempotent_en_wijzigt_invoer_niet(self):
        self.schrijf(None, geldige_lens())
        voor = self.kaart_pad.read_text(encoding="utf-8")
        eerste = self.m.check(self.kaart_pad)
        tweede = self.m.check(self.kaart_pad)
        self.assertEqual(eerste, tweede)
        self.assertEqual(voor, self.kaart_pad.read_text(encoding="utf-8"))

    # --- hulpfuncties ---

    def test_ids_slaat_items_zonder_sleutel_en_geen_dicts_over(self):
        self.assertEqual(self.m._ids([{"id": "a"}, {"naam": "b"}, "c", None]), {"a"})
        self.assertEqual(self.m._ids([]), set())
        self.assertEqual(self.m._ids([{"x": 1}], key="x"), {1})

    def test_alle_opgaven_verzamelt_over_transities(self):
        kaart = {"transities": [{"opgaven": [{"id": "A"}]}, {"opgaven": [{"id": "B"}, {"id": "C"}]}, {}]}
        self.assertEqual(self.m._alle_opgaven(kaart), {"A", "B", "C"})
        self.assertEqual(self.m._alle_opgaven({}), set())

    # --- main() ---

    def draai_main(self, argv):
        uit = io.StringIO()
        with mock.patch.object(sys, "argv", ["check_transitiekaart.py", *argv]), contextlib.redirect_stdout(uit):
            code = self.m.main()
        return code, uit.getvalue()

    def test_main_geeft_nul_en_samenvatting_bij_geldige_kaart(self):
        self.schrijf(None, geldige_lens())
        code, uit = self.draai_main([str(self.kaart_pad)])
        self.assertEqual(code, 0)
        self.assertIn("1 transities, 1 opgaven, 2 deelopgaven, 1 paden, 1 uitgangspunten, 2 begrippen", uit)
        self.assertIn("0 fouten", uit)

    def test_main_geeft_een_bij_fouten(self):
        kaart = geldige_kaart()
        kaart["oorzaken"][0]["systeemfactor"] = "SYS-99"
        self.schrijf(kaart)
        code, uit = self.draai_main([str(self.kaart_pad)])
        self.assertEqual(code, 1)
        self.assertIn("FOUT: oorzaak OORZ1", uit)
        self.assertIn("1 fouten", uit)

    def test_main_tekent_alleen_dict_deelopgaven_mee(self):
        kaart = geldige_kaart()
        kaart["transities"][0]["opgaven"][0]["deelopgaven"].append("tekst")
        self.schrijf(kaart)
        _, uit = self.draai_main([str(self.kaart_pad)])
        self.assertIn("2 deelopgaven", uit)

    def test_main_gebruikt_standaardpad_relatief_aan_werkmap(self):
        """Zonder argument zoekt het script kaarten/transitiekaart.yaml in de werkmap."""
        oud = Path.cwd()
        try:
            os.chdir(ROOT)
            code, uit = self.draai_main([])
        finally:
            os.chdir(oud)
        self.assertEqual(code, 0, uit)
        self.assertIn("kaarten/transitiekaart.yaml:", uit)

    def test_main_met_ontbrekend_bestand_geeft_oserror(self):
        with self.assertRaises(OSError):
            self.draai_main([str(self.map / "weg.yaml")])


if __name__ == "__main__":
    unittest.main()
