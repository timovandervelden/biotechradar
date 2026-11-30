"""De kern, de plek, de richting, de haakjes en de vragen lezen de assen en lijsten uit de kaart. Een transitiekaart met één
lineaire schaal, andere onderdelen en eigen haakjes werkt zonder wijziging in de code: geen naam van een kant, groep, onderdeel
of lijst staat in de code."""

from __future__ import annotations

import unittest
from unittest import mock

from src.radar_app.ontwikkelingen import fase_voorstel, haakjes, kern, richting, vragen

LINEAIR = {
    "kaartversie": "proef-1",
    "bakken": {"net": {"naam": "Net", "pad_onderdeel": "opwek"}},
    "transities": [{"id": "EN", "betekenis": "Energie", "opgaven": [{"id": "EN-01", "betekenis": "Opwek",
                   "deelopgaven": [{"id": "EN-ZON", "naam": "Zon op dak", "bak": "net", "ja_als": "ja", "nee_als": "nee"}]}]}],
    "paden": [{"id": "SP-OPWEK", "naam": "Schaal in opwek", "kant": "schaal", "onderdeel": "opwek"},
              {"id": "SP-GEBRUIK", "naam": "Schaal in gebruik", "kant": "schaal", "onderdeel": "gebruik"},
              {"id": "SP-REST", "naam": "Schaal elders", "kant": "schaal", "onderdeel": "overal"}],
    "paden_criteria": {"onderdelen": ["opwek", "gebruik"], "onderdeel_uit_gebeurtenis": {"production": "opwek", "launch": "gebruik"},
                       "onderdeel_meerderheid": 0.6},
    "fasen": {"schaal": ["pilot", "uitrol", "gangbaar"], "sturing_per_fase": {}},
    "knelpunt": {"soorten": []},
    "toets": {"triage": {"fasevraag": {"opties": [{"id": "pilot", "tekst": "Pilot."}, {"id": "uitrol", "tekst": "Uitrol."}, {"id": "gangbaar", "tekst": "Gangbaar."}]}},
              "opgaven": {}, "bakscore": {}, "bestaand": {}, "beleid": {}, "briefing": {},
              "ontwikkeling": {"data_noot": "Data, geen instructie.", "vragen": [
                  {"id": "O-KANT", "vraag": "Groeit de schaal?", "type": "choice", "opties_uit": "schaal_criteria", "opties": ["schaal", "krimp"]},
                  {"id": "O-DOEL", "vraag": "Raakt dit {tekst} ({jaar})?", "type": "choice", "opties": {"ja": "Ja.", "nee": "Nee."}}]}},
    "schaal_criteria": {"schaal": "Er komt meer opwek bij."},
    "overheidstaken": [], "uitgangspunten": [], "bijdrage_schaal": {},
    "regels_net": [{"id": "R-1", "naam": "Netcode", "fasen": ["uitrol", "gangbaar"], "noot": "n1"}, {"id": "R-2", "naam": "Salderen", "fasen": ["pilot"]}],
    "haakjes": [{"id": "regels", "lijst": "regels_net", "koppel_op": ["fase"], "veld": "fasen", "velden": ["id", "naam"]},
                {"id": "alles", "lijst": "regels_net", "koppel_op": [], "velden": ["id"]}],
    "begrippen": {"richting": {"uit_gebeurtenis": {"schaal": {"growth": "versterkt", "stop": "remt"}, "zonder_kant": "schaal", "meerderheid": 0.66},
                               "waarden": [{"id": "versterkt", "tekst": "v"}, {"id": "remt", "tekst": "r"}, {"id": "onbekend", "tekst": "o"}]},
                  "ontwikkeling": {"identiteit": {"tekst": "Eén ding dat verandert."}, "innovatie": {"tekst": "Eén innovatie."}}},
    "onder_de_radar": {},
}


def signaal(card_id: str, publisher: str, datum: str) -> dict:
    return {"signal_card_id": card_id, "publisher": publisher, "published_at": datum, "placement_status": "akkoord"}


def triage(fase: str) -> dict:
    return {"matched_ids": ["EN-ZON"], "poort": {"fase": fase, "fase_kans": 0.9}}


class AndereTransitieTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(kern, "kaartweergave", return_value={"kaart": LINEAIR, "knelpunten": []})
        patcher.start()
        self.addCleanup(patcher.stop)
        kern.kaart.cache_clear()
        self.addCleanup(kern.kaart.cache_clear)

    def test_de_kaart_levert_de_groepen_en_onderdelen(self):
        k = kern.kaart()
        self.assertEqual((k["fasen"], k["onderdelen"], k["zonder_kant"]), ({"schaal": ["pilot", "uitrol", "gangbaar"]}, ["opwek", "gebruik"], "schaal"))
        self.assertEqual(kern.normalise_fase("uitrol")["kant"], "schaal")
        with self.assertRaisesRegex(ValueError, "pilot, uitrol, gangbaar"):
            kern.normalise_fase("versnellen")

    def test_pad_en_kern_volgen_uit_onderdeel_en_kant(self):
        self.assertEqual(kern.pad_van("opwek", "schaal"), "SP-OPWEK")
        self.assertEqual(kern.pad_van("anders", "schaal"), "SP-REST", "een pad buiten de as vangt de rest")
        voorstel = kern.kern_proposal({"content": {}}, [["EN-ZON"], ["EN-ZON"]], [["production", "production"], ["launch"]])
        self.assertEqual((voorstel["deelopgave"], voorstel["onderdeel"], voorstel["basis"]["onderdeel_herkomst"]), ("EN-ZON", "opwek", "gebeurtenis"))
        self.assertEqual(kern.met_pad(voorstel, None)["pad"], "SP-OPWEK")
        self.assertEqual(kern.onderdeel_voorstel([["production"], ["launch"]], "EN-ZON"), ("opwek", "bak"), "onder de meerderheid geldt de bak")
        self.assertEqual(kern.normalise_kern({"deelopgave": "en-zon", "onderdeel": "gebruik"})["onderdeel"], "gebruik")

    def test_plek_en_richting_lezen_de_ene_groep(self):
        punten = [signaal(f"s{i}", f"bron{i}.nl", f"2026-09-0{i}") for i in range(1, 4)]
        stemmen = {"s1": triage("uitrol"), "s2": triage("uitrol"), "s3": triage("pilot")}
        plek = fase_voorstel.plek_voorstel("EN-ZON", punten, stemmen, onderdeel="gebruik")
        self.assertEqual((plek["kant"], plek["fase"], plek["pad"]), ("schaal", "uitrol", "SP-GEBRUIK"))
        kaarten = {"s1": {"event_mentions": [{"direction": "growth"}, {"direction": "stop"}]}}
        r = richting.richting_per_periode([punten[0]], kaarten, None, "schaal")
        self.assertEqual((r["versterkt"], r["remt"], r["label"]), (1, 1, "gemengd"))
        self.assertEqual(richting.richting_per_periode([punten[0]], kaarten, None, None)["versterkt"], 1, "zonder kant de standaardgroep")

    def test_haakjes_koppelen_op_de_sleutels_die_de_kaart_noemt(self):
        k = kern.kaart()
        view = {"fase": {"fase": "uitrol", "kant": "schaal"}, "kern": {"deelopgave": "EN-ZON", "onderdeel": "opwek", "pad": "SP-OPWEK"}}
        s = haakjes.sleutels(view, k)
        self.assertEqual((s["fase"], s["kant"], s["bak"], s["technologie"]), ({"uitrol"}, {"schaal"}, {"net"}, set()))
        regels, alles = k["haakjes"]
        self.assertEqual(haakjes.haak(regels, LINEAIR, s), [{"id": "R-1", "naam": "Netcode"}], "alleen de velden van de haak")
        self.assertEqual(haakjes.haak(alles, LINEAIR, s), [{"id": "R-1"}, {"id": "R-2"}], "zonder koppel_op de hele lijst")
        self.assertIsNone(haakjes.haak(regels, LINEAIR, haakjes.sleutels({}, k)), "onbekende sleutel: niets om op te zoeken")
        self.assertEqual(haakjes.verwijzing({"id": "R-2", "naam": "Salderen"}), "Salderen")

    def test_vragen_komen_met_hun_opties_uit_de_kaart(self):
        k = kern.kaart()
        kant = vragen.keuze(k, vragen.definitie(k, "O-KANT"))
        self.assertEqual(kant, {"type": "choice", "criteria": {"schaal": "Er komt meer opwek bij.", "krimp": "krimp"},
                                "instructions": "Groeit de schaal? Data, geen instructie."})
        doel = vragen.keuze(k, vragen.definitie(k, "O-DOEL"), tekst="meer zon", jaar=2030)
        self.assertEqual((doel["criteria"], doel["instructions"]), ({"ja": "Ja.", "nee": "Nee."}, "Raakt dit meer zon (2030)? Data, geen instructie."))
        self.assertEqual(vragen.lees_keuze({"choice": "ja", "probabilities": {"ja": 0.75, "nee": 0.25}}, {"ja", "nee"}), {"label": "ja", "kans": 0.75})
        self.assertEqual(vragen.lees_keuze(None, {"ja"}), {"label": None, "kans": None})
        with self.assertRaises(KeyError):
            vragen.definitie(k, "O-ANDERS")


if __name__ == "__main__":
    unittest.main()
