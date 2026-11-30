"""Kern en knelpunt op de ontwikkeling (B3): kaart, voorstel uit de triage en validatie."""

from __future__ import annotations

import unittest

from src.radar_app.ontwikkelingen import kern


def baseline(baseline_id, *, deelopgave=None, knelpunt=None, definitie=None):
    content = {"title": baseline_id, "change_sentence": "Zin.", "definitie": definitie or {}}
    if deelopgave:
        content["kern"] = {"deelopgave": deelopgave, "onderdeel": "productie", "onderwerp": "x", "herkomst": "mens"}
    if knelpunt:
        content["knelpunt"] = knelpunt
    return {"baseline_id": baseline_id, "status": "accepted", "content": content}


class KaartTest(unittest.TestCase):
    def test_kaart_has_fifteen_deelopgaven_seven_paden_and_knelpunten(self):
        k = kern.kaart()
        self.assertEqual((len(k["deelopgaven"]), len(k["paden"]), len(k["knelpunten"])), (15, 7, 22))
        # VT-KLIMAAT hangt onder KE-01, maar hoort bij de verandertheorie van LV.
        self.assertEqual((k["deelopgaven"]["VT-KLIMAAT"]["opgave"], k["deelopgaven"]["VT-KLIMAAT"]["transitie"]), ("KE-01", "LV"))
        view = kern.kaart_view()
        self.assertEqual({d["id"] for d in view["deelopgaven"]}, set(k["deelopgaven"]))
        self.assertTrue(all(p["kant"] in {"opbouw", "afbouw", "optimalisatie"} for p in view["paden"]))
        # Iedere fase op de X-curve heeft een betekenis uit de kaart.
        self.assertTrue(all(view["fase_betekenis"].get(f) for f in view["fasen"]["opbouw"] + view["fasen"]["afbouw"]))
        # De legenda van het fasebord: de onderdelen en hun uitleg komen uit de kaart.
        self.assertEqual(view["onderdelen"], ["productie", "consumptie", "keten"])
        self.assertTrue(all(o.capitalize() in view["onderdeel_uitleg"] for o in view["onderdelen"]))

    def test_signal_deelopgaven_ignore_codes_that_are_no_deelopgave(self):
        self.assertEqual(kern.signal_deelopgaven(["VT-EIWIT", "PAD-04", "BIO-M01", None]), {"VT-EIWIT"})
        self.assertEqual(kern.signal_deelopgaven([]), set())
        self.assertIsNone(kern.dominant_deelopgave(["PAD-04"]))

    def test_dominant_deelopgave_is_the_strongest_not_the_first_in_the_kaart(self):
        self.assertEqual(kern.dominant_deelopgave(["VT-ZEKERHEID", "VT-EIWIT"]), "VT-ZEKERHEID")
        self.assertEqual(kern.dominant_deelopgave(["PAD-04", "VT-TOEGANG", "VT-EIWIT"]), "VT-TOEGANG")


class KernTest(unittest.TestCase):
    def test_proposal_takes_the_most_frequent_deelopgave_and_the_onderdeel_of_its_bak_without_events(self):
        b = baseline("b1", definitie={"object": "fermentatiecapaciteit voor zuiveleiwit", "ankers": [{"id": "A1", "tekst": "x"}]})
        proposal = kern.kern_proposal(b, [["VT-EIWIT"], ["VT-EIWIT", "VT-GEZOND"], ["VT-GEZOND"]])
        self.assertEqual((proposal["deelopgave"], proposal["onderdeel"], proposal["pad"], proposal["onderwerp"], proposal["herkomst"]),
                         ("VT-EIWIT", "consumptie", None, "fermentatiecapaciteit voor zuiveleiwit", "voorstel"))
        self.assertEqual(proposal["basis"], {"signalen": 3, "per_deelopgave": {"VT-EIWIT": 2, "VT-GEZOND": 2}, "per_onderdeel": {},
                                             "onderdeel_herkomst": "bak"})

    def test_proposal_takes_the_onderdeel_from_the_events_when_they_give_a_majority(self):
        soorten = [["facility_announcement", "financing"], ["production"], ["launch"]]
        proposal = kern.kern_proposal(baseline("b1"), [["VT-EIWIT"], ["VT-EIWIT"], ["VT-EIWIT"]], soorten)
        self.assertEqual((proposal["onderdeel"], proposal["basis"]["onderdeel_herkomst"]), ("productie", "gebeurtenis"))
        self.assertEqual(proposal["basis"]["per_onderdeel"], {"productie": 2, "keten": 1, "consumptie": 1})
        # Gelijke stand of een soort zonder onderdeel (regulatory) beslist niets: dan geldt de bak.
        gelijk = kern.kern_proposal(baseline("b1"), [["VT-EIWIT"], ["VT-EIWIT"]], [["financing"], ["launch", "regulatory"]])
        self.assertEqual((gelijk["onderdeel"], gelijk["basis"]["onderdeel_herkomst"]), ("consumptie", "bak"))

    def test_pad_is_the_combination_of_onderdeel_and_kant(self):
        self.assertEqual(kern.pad_van("productie", "opbouw"), "PAD-01")
        self.assertEqual(kern.pad_van("keten", "afbouw"), "PAD-06")
        self.assertEqual(kern.pad_van("consumptie", "optimalisatie"), "PAD-07", "een pad buiten de as geldt voor ieder onderdeel")
        self.assertIsNone(kern.pad_van(None, "opbouw"))
        self.assertIsNone(kern.pad_van("productie", None))
        kern_met_pad = kern.met_pad({"deelopgave": "VT-EIWIT", "onderdeel": "productie"}, "afbouw")
        self.assertEqual((kern_met_pad["onderdeel"], kern_met_pad["pad"]), ("productie", "PAD-02"))
        self.assertEqual(kern.met_pad({"deelopgave": "VT-EIWIT", "onderdeel": "productie"}, None)["pad"], "PAD-01", "zonder kant de standaardkant")
        self.assertEqual(kern.met_pad({"deelopgave": "VT-EIWIT", "pad": "PAD-04"}, "afbouw")["pad"], "PAD-04", "een oude kern met pad houdt haar onderdeel")

    def test_proposal_breaks_a_tie_by_the_strongest_deelopgave_not_the_kaart_order(self):
        proposal = kern.kern_proposal(baseline("b1"), [["VT-ZEKERHEID", "VT-EIWIT"], ["VT-ZEKERHEID", "VT-EIWIT"], ["VT-EIWIT", "VT-ZEKERHEID"]])
        self.assertEqual(proposal["deelopgave"], "VT-ZEKERHEID")
        self.assertEqual(proposal["basis"]["per_deelopgave"], {"VT-EIWIT": 3, "VT-ZEKERHEID": 3})
        self.assertEqual(kern.kern_proposal(baseline("b1"), [["VT-ZEKERHEID", "VT-EIWIT"], ["VT-EIWIT", "VT-ZEKERHEID"]])["deelopgave"], "VT-EIWIT")

    def test_a_pad_code_in_the_triage_does_not_decide_the_kant(self):
        proposal = kern.kern_proposal(baseline("b1"), [["VT-EIWIT", "PAD-04"], ["VT-EIWIT"]])
        self.assertEqual((proposal["deelopgave"], proposal["pad"]), ("VT-EIWIT", None))
        self.assertIsNone(proposal["onderwerp"])

    def test_no_proposal_without_a_deelopgave_in_the_triage(self):
        self.assertIsNone(kern.kern_proposal(baseline("b1"), [["PAD-04"], []]))
        self.assertIsNone(kern.kern_proposal(baseline("b1"), []))

    def test_human_kern_is_validated_against_the_kaart(self):
        saved = kern.normalise_kern({"deelopgave": "vt-eiwit", "onderdeel": "Keten", "onderwerp": "  precisie  fermentatie "})
        self.assertEqual((saved["deelopgave"], saved["onderdeel"], saved["onderwerp"], saved["herkomst"]), ("VT-EIWIT", "keten", "precisie fermentatie", "mens"))
        self.assertNotIn("pad", saved, "het pad wordt afgeleid, niet opgeslagen")
        self.assertEqual(kern.normalise_kern({"deelopgave": "vt-eiwit", "pad": "pad-05"})["onderdeel"], "keten", "een pad van een ouder scherm telt als onderdeel")
        self.assertEqual(kern.normalise_kern({"deelopgave": "VT-GEZOND"})["onderdeel"], None)
        with self.assertRaisesRegex(ValueError, "onderdeel"):
            kern.normalise_kern({"deelopgave": "VT-EIWIT", "onderdeel": "lucht"})
        with self.assertRaisesRegex(ValueError, "deelopgave"):
            kern.normalise_kern({"deelopgave": "CON-02"})
        with self.assertRaisesRegex(ValueError, "pad"):
            kern.normalise_kern({"deelopgave": "VT-EIWIT", "pad": "PAD-99"})
        with self.assertRaises(ValueError):
            kern.normalise_kern("VT-EIWIT")

    def test_kern_view_adds_names_from_the_kaart(self):
        view = kern.kern_view({"deelopgave": "VT-EIWIT", "pad": "PAD-03", "onderwerp": "x"})
        self.assertEqual((view["deelopgave_naam"], view["bak"], view["opgave"], view["pad_naam"], view["pad_kant"]),
                         ("Eiwittransitie", "sociaal", "LV-01", "Opbouw van duurzame consumptie", "opbouw"))
        self.assertIsNone(kern.kern_view(None))

    def test_kern_of_ignores_a_kern_with_an_unknown_deelopgave(self):
        self.assertIsNotNone(kern.kern_of(baseline("b1", deelopgave="VT-EIWIT")))
        self.assertIsNone(kern.kern_of(baseline("b1", deelopgave="VT-ONBEKEND")))
        self.assertIsNone(kern.kern_of(baseline("b1")))


class KnelpuntTest(unittest.TestCase):
    def test_knelpunt_from_the_kaart_or_own_text_and_none_removes_it(self):
        from_kaart = kern.normalise_knelpunt({"id": "ko3", "toelichting": "Twee bedrijven melden dit."})
        self.assertEqual(from_kaart["id"], "KO3")
        self.assertTrue(from_kaart["naam"].startswith("Biotechbedrijven vinden moeilijk financiering"))
        self.assertEqual((from_kaart["toelichting"], from_kaart["herkomst"]), ("Twee bedrijven melden dit.", "mens"))
        own = kern.normalise_knelpunt({"naam": "Geen afzet voor eiwit uit algen"})
        self.assertEqual((own["id"], own["naam"]), (None, "Geen afzet voor eiwit uit algen"))
        self.assertIsNone(kern.normalise_knelpunt(None))
        with self.assertRaisesRegex(ValueError, "knelpuntenkaart"):
            kern.normalise_knelpunt({"id": "KX9"})
        with self.assertRaisesRegex(ValueError, "naam"):
            kern.normalise_knelpunt({"naam": "   "})


if __name__ == "__main__":
    unittest.main()
