"""Feitenblad van de signaalkaart: iedere vraag één regel, uit inhoud en extractie samen."""

from __future__ import annotations

import json
import unittest

from src.radar_app.feitenblad import BLAD, feitenblad


def veld(value, refs=("p1",)):
    return {"value": value, "availability": "present", "evidence_refs": list(refs)}


def kaart(inhoud=None):
    card = {
        "signal_card_id": "s1",
        "claims": [
            {"text": "Het bedrijf noemt de MIT-regeling.", "claim_type": "named_instrument", "evidence_refs": ["p1"]},
            {"text": "Het bedrijf verwacht in 2027 te leveren.", "claim_type": "expectation", "evidence_refs": ["p1"]},
            {"text": "Critici twijfelen aan de kostprijs.", "claim_type": "counterargument", "evidence_refs": ["p1"]},
        ],
        "event_mentions": [{
            "change": veld("bouw van een demofabriek"), "event_type": "facility_announcement", "statement_status": veld("planned"),
            "organizations": [
                {"original_name": "Vivici", "role": "producer", "dutch_involvement": veld(True), "actor_jurisdiction": veld("Nederland"), "evidence_refs": ["p1"]},
                {"original_name": "Standing Ovation", "role": "partner", "dutch_involvement": veld(False), "actor_jurisdiction": veld("Frankrijk")},
            ],
            "technologies": [{"term": veld("precisiefermentatie"), "trl": veld("TRL 6")}],
            "products": [{"name": veld("Vivitein LF")}],
            "technical_stage": veld("demonstratie"), "market_status": veld("beschikbaar voor merken"),
            "magnitudes": [{"currency": veld("EUR"), "value": veld("30 miljoen"), "nature": "target"}],
        }],
    }
    if inhoud is not None:
        card["inhoud"] = inhoud
    return card


INHOUD = {
    "innovatie": {"tekst": "Melkeiwit uit fermentatie.", "bewijs": ["a1"]},
    "probleem_en_waarde": {"tekst": "Minder koeien nodig voor eiwit.", "bewijs": ["a2"]},
    "partij_soort": [{"tekst": "Vivici: precisiefermentatiebedrijf, partner van Standing Ovation", "keuze": "startup", "bewijs": ["a1"]},
                     {"tekst": "Een Belgische afnemer", "keuze": "groot_bedrijf", "bewijs": ["a3"]}],
    "innovatiefase": {"keuze": "markt", "bewijs": ["a2"]},
    "zoekt_of_nodig": [{"tekst": "Zoekt partners voor opschaling.", "keuze": "KG-01", "bewijs": ["a3"]}],
    "samenwerking": [{"tekst": "Werkt met Standing Ovation aan caseïne.", "bewijs": ["a3"]}],
    "volgende_stap": {"tekst": "Lancering in de VS in 2026.", "bewijs": ["a4"]},
    "genoemde_instrumenten": [{"tekst": "MIT", "keuze": "MIT-regeling", "bewijs": ["a4"]}],
}


def regels(blad):
    return {regel["id"]: regel for regel in blad["regels"]}


def teksten(regel):
    return [item.get("tekst") for item in regel["items"]]


class FeitenbladZonderInhoudTest(unittest.TestCase):
    def test_de_extractie_vult_het_blad_zoals_de_kaart_het_ordent(self):
        blad = feitenblad(kaart())
        r = regels(blad)
        self.assertEqual([regel["id"] for regel in blad["regels"]], ["wat", "innovatie", "partijen", "fase", "omvang", "instrument", "vooruitzicht"])
        self.assertEqual(r["wat"]["items"][0], {"tekst": "bouw van een demofabriek", "bewijs": ["p1"], "tag": "faciliteit", "sub": "gepland"})
        hoofd = r["partijen"]["items"][0]
        self.assertEqual((hoofd["tekst"], hoofd["nadruk"], hoofd["sub"], hoofd["badge"]), ("Vivici", True, "producent · Nederland", "Nederlandse betrokkenheid"))
        self.assertEqual(r["partijen"]["items"][1], {"tekst": "Standing Ovation (partner)", "bewijs": [], "kop": "Met"})
        self.assertEqual(r["fase"]["items"][0]["chips"], [{"id": "activiteit", "tekst": "Investering of activiteit"}])
        self.assertIn("6", teksten(r["fase"]))
        self.assertEqual(teksten(r["instrument"]), ["Het bedrijf noemt de MIT-regeling."])
        self.assertEqual(teksten(r["vooruitzicht"]), ["Het bedrijf verwacht in 2027 te leveren.", "Critici twijfelen aan de kostprijs."])
        # Zonder inhoud valt "Probleem en waarde" weg en staat het niet bij "niet genoemd": de bron is niet gelezen.
        self.assertEqual(blad["niet_genoemd"]["regels"], [{"label": "Nodig en knelpunt"}])

    def test_een_lege_kaart_noemt_alleen_de_regels_die_leeg_mogen_tonen(self):
        blad = feitenblad({})
        self.assertEqual(blad["regels"], [])
        self.assertNotIn("Volgende stap en vooruitzicht", [r["label"] for r in blad["niet_genoemd"]["regels"]])


class FeitenbladMetInhoudTest(unittest.TestCase):
    def test_de_inhoud_leidt_en_de_extractie_vult_aan(self):
        r = regels(feitenblad(kaart(INHOUD)))
        self.assertEqual(teksten(r["innovatie"])[:2], ["Melkeiwit uit fermentatie.", "precisiefermentatie"])
        self.assertEqual(teksten(r["probleem"]), ["Minder koeien nodig voor eiwit."])
        vivici, afnemer, ook, samen = r["partijen"]["items"]
        self.assertEqual((vivici["tekst"], vivici["badge"], vivici["sub"], vivici["bewijs"]), ("Vivici: precisiefermentatiebedrijf, partner van Standing Ovation", "Nederlandse betrokkenheid", "Nederland", ["a1"]))
        self.assertNotIn("badge", afnemer)
        self.assertEqual((ook["kop"], ook["tekst"]), ("Ook", "Standing Ovation (partner)"))
        self.assertEqual((samen["kop"], samen["tekst"]), ("Samenwerking", "Werkt met Standing Ovation aan caseïne."))
        self.assertEqual(r["fase"]["items"][1], {"tekst": "markt", "bewijs": ["a2"], "kop": "Innovatiefase"})
        self.assertEqual(teksten(r["nodig"]), ["Zoekt partners voor opschaling."])
        # De instrumentnaam komt uit de instrumentindex; de losse uitspraak uit de extractie valt weg.
        self.assertEqual(teksten(r["instrument"]), ["MIT-regeling"])
        # De volgende stap vervangt de verwachting; tegengeluid blijft altijd staan.
        self.assertEqual(teksten(r["vooruitzicht"]), ["Lancering in de VS in 2026.", "Critici twijfelen aan de kostprijs."])
        self.assertEqual(r["vooruitzicht"]["items"][1]["stijl"], "tegen")

    def test_ieder_inhoudsveld_staat_precies_één_keer_op_het_blad(self):
        blad = json.dumps(feitenblad(kaart(INHOUD)), ensure_ascii=False)
        for veld_id, waarde in INHOUD.items():
            for item in waarde if isinstance(waarde, list) else [waarde]:
                tekst = item["keuze"] if veld_id in {"innovatiefase", "genoemde_instrumenten"} else item["tekst"]
                self.assertEqual(blad.count(json.dumps(tekst, ensure_ascii=False)), 1, f"{veld_id}: {tekst}")

    def test_de_regels_komen_uit_de_kaart(self):
        self.assertEqual(len(BLAD["regels"]), 9)
        self.assertTrue(all(regel["bron"] in {"inhoud", "extractie", "beide"} for regel in BLAD["regels"]))


if __name__ == "__main__":
    unittest.main()
