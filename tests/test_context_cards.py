"""Contextkaarten volgens contextkaart-v1: schema, verwijzingen en de kaarten in de repository."""

from __future__ import annotations

import copy
import unittest
from datetime import date

import sys
import tempfile
from pathlib import Path
from unittest import mock

import yaml

from src.radar_app.context_cards import (
    CARD_FILES,
    DEFAULT_CARD_DIRECTORY,
    ContextCardError,
    load_card_file,
    load_context_cards,
    validate_card,
    validate_cards,
)


def bottleneck_card() -> dict:
    return {
        "kaart": "knelpuntenkaart",
        "schema_versie": "contextkaart-v1",
        "kaartversie": "2.0-test",
        "peildatum": "2026-10-01",
        "status": "concept",
        "eigenaar": "een specialist",
        "bronnen": [{
            "id": "pptx-knelpunten",
            "titel": "Knelpunten biotech",
            "uitgever": "RVO",
            "datum": "2026-08",
            "soort": "presentatie",
            "url": {"value_state": "NOT_APPLICABLE", "noot": "Interne presentatie."},
        }],
        "knelpunten": [{
            "id": "KG2",
            "naam": "Lange toelatingsprocedures belemmeren markttoegang van nieuwe voedingsmiddelen.",
            "omschrijving": "Novel Food-procedures duren lang en kosten veel.",
            "domein": "voedsel",
            "matchbaar": True,
            "mechanisme": ["regulatory"],
            "niveau": ["EU"],
            "getroffen_actoren": ["startup"],
            "belemmerde_activiteit": ["toelating"],
            "getroffen_fase": ["opschalen"],
            "herkenning": ["Novel Food-dossier vertraagd"],
            "ja_als": "De bron beschrijft vertraging of hoge kosten van een toelating voor nieuw voedsel.",
            "nee_als": "De bron noemt alleen dat een dossier is ingediend.",
            "grensgevallen": [
                {"situatie": "Toelating in Singapore eerder dan in de EU.", "antwoord": "ja", "waarom": "Uitwijken door EU-traagheid."},
                {"situatie": "Dossier ingediend bij EFSA.", "antwoord": "nee", "waarom": "Geen vertraging genoemd."},
            ],
            "verergert_als": ["Doorlooptijd of kosten nemen toe."],
            "verbetert_als": ["Doorlooptijd of kosten nemen af."],
            "instrumenten": [{"naam": "Toelatingsloket", "relatie": "geen instrument in de set", "in_set": False}],
            "transitie": ["CON-02"],
            "bron": {"document": "pptx-knelpunten", "plek": "slide 7", "passage": {"value_state": "UNKNOWN", "noot": "Slidetekst niet in de repository."}},
            "peildatum": {"value_state": "UNKNOWN", "noot": "Vast te stellen bij de review."},
            "onbekendheden": [],
            "herkomst": {
                "kaart": ["naam", "omschrijving", "matchbaar", "mechanisme", "niveau", "bron"],
                "voorstel_agent": ["domein", "getroffen_actoren", "belemmerde_activiteit", "getroffen_fase", "herkenning", "ja_als", "nee_als", "grensgevallen", "verergert_als", "verbetert_als", "instrumenten", "transitie", "onbekendheden"],
            },
            "review": {"status": "concept"},
        }],
    }


def instrument_card() -> dict:
    return {
        "kaart": "instrumentenkaart",
        "schema_versie": "contextkaart-v1",
        "kaartversie": "2.0-test",
        "peildatum": date(2026, 10, 1),
        "status": "concept",
        "eigenaar": {"value_state": "UNKNOWN", "noot": "Nog geen eigenaar aangewezen."},
        "bronnen": [{
            "id": "instrumentkaart-v1",
            "titel": "RVO instrumentenkaart Biotech Radar V1",
            "uitgever": "RVO",
            "datum": "2026-09-03",
            "soort": "werkkaart",
            "url": {"value_state": "NOT_APPLICABLE", "noot": "Interne kaart."},
        }],
        "instrumenten": [{
            "id": "RVO-MIT-RD",
            "aliassen": ["INST-MIT-RD", "mit_rd_samenwerking"],
            "naam": "MIT: R&D-samenwerkingsprojecten",
            "soort": "regeling",
            "aanvraagbaar": "ja",
            "domein": ["alle"],
            "programma": "MIT",
            "beheerder": "Ministerie van Economische Zaken",
            "uitvoerder": "RVO",
            "rvo_rol": "uitvoering",
            "aanvraagroute": "direct bij RVO",
            "doel": "Samenwerkingsprojecten van mkb-ondernemers voor nieuwe producten ondersteunen.",
            "steunvorm": ["r_en_d_subsidie"],
            "activiteit": ["ontwikkeling", "samenwerking"],
            "fase": ["ontwikkelen"],
            "doelgroep": ["mkb"],
            "ordegrootte": ["<0,5"],
            "budget": "Hoogstens €350.000 per project.",
            "regio": ["NL"],
            "thema": ["generiek"],
            "samenwerking_verplicht": "ja",
            "cofinanciering": "vereist",
            "voorwaarden": [
                {"id": "C1", "as": "regio", "regel": "in", "waarde": ["NL"], "tekst": "Het project vindt plaats in Nederland.", "gebruik": "voorselectie", "bron": ["mit-pagina"]},
                {
                    "id": "C2", "as": "samenwerking", "regel": ">=", "waarde": 2, "eenheid": "mkb-deelnemers",
                    "tekst": "Minstens twee mkb-ondernemers werken samen.", "gebruik": "verificatie",
                    "toets": {
                        "vraag": "Werken minstens twee mkb-bedrijven samen?",
                        "ja_als": "De bron noemt twee of meer mkb-bedrijven als partner.",
                        "nee_als": "De bron meldt dat één bedrijf het project alleen uitvoert.",
                    },
                    "bron": ["mit-pagina"],
                },
            ],
            "uitsluitingen": [],
            "status": "gesloten",
            "status_geldig_op": date(2026, 10, 1),
            "open_tot": {"waarde": date(2026, 9, 15), "value_state": "CONFLICT", "noot": "Het MIT-overzicht noemt 17 september."},
            "openstelling": "jaarlijks",
            "bronnen": [{"id": "mit-pagina", "soort": "RVO-pagina", "titel": "MIT R&D-samenwerkingsprojecten", "url": "https://www.rvo.nl/subsidies-financiering/mit", "gecontroleerd_op": "2026-09-03"}],
            "onbekendheden": [],
            "transitie": ["CON-02"],
            "herkomst": {
                "bron": ["naam", "programma", "beheerder", "uitvoerder", "rvo_rol", "aanvraagroute", "doel", "doelgroep", "budget", "samenwerking_verplicht", "cofinanciering", "voorwaarden", "uitsluitingen", "status", "status_geldig_op", "open_tot", "openstelling", "bronnen"],
                "kaart": ["aanvraagbaar", "domein", "steunvorm", "activiteit", "fase", "ordegrootte", "regio", "thema", "onbekendheden"],
                "voorstel_agent": ["transitie"],
            },
            "review": {"status": "concept"},
        }],
    }


def all_cards() -> dict:
    cards = {"knelpuntenkaart": bottleneck_card(), "instrumentenkaart": instrument_card()}
    cards["knelpuntenkaart"]["knelpunten"][0]["instrumenten"].append({"id": "RVO-MIT-RD", "relatie": "financiering van samenwerking", "in_set": True})
    return cards


class ContextCardSchemaTests(unittest.TestCase):
    def assert_error(self, report, fragment):
        self.assertTrue(any(fragment in message for message in report.errors), f"'{fragment}' niet in {report.errors}")

    def test_minimal_cards_are_valid(self):
        report = validate_cards(all_cards())
        self.assertEqual(report.errors, [])
        self.assertEqual(report.warnings, [])

    def test_provenance_must_cover_every_filled_field(self):
        card = bottleneck_card()
        card["knelpunten"][0]["herkomst"]["voorstel_agent"].remove("herkenning")
        self.assert_error(validate_card(card, "knelpuntenkaart"), "veld 'herkenning' heeft geen herkomst")

    def test_text_length_limit(self):
        card = bottleneck_card()
        card["knelpunten"][0]["ja_als"] = "x" * 301
        self.assert_error(validate_card(card, "knelpuntenkaart"), "de grens is 300")

    def test_state_without_note_is_an_error(self):
        card = bottleneck_card()
        card["knelpunten"][0]["getroffen_actoren"] = {"value_state": "UNKNOWN"}
        self.assert_error(validate_card(card, "knelpuntenkaart"), "vraagt een korte noot")

    def test_provenance_text_in_content_is_an_error(self):
        card = bottleneck_card()
        card["knelpunten"][0]["omschrijving"] = "Volgens slide 7 duren procedures lang."
        self.assert_error(validate_card(card, "knelpuntenkaart"), "herkomst staat in de lopende tekst")

    def test_mechanism_uses_signal_card_values(self):
        card = bottleneck_card()
        card["knelpunten"][0]["mechanisme"] = ["regel"]
        self.assert_error(validate_card(card, "knelpuntenkaart"), "'regel' staat niet in de waardelijst")

    def test_matchable_bottleneck_needs_codebook(self):
        card = bottleneck_card()
        item = card["knelpunten"][0]
        del item["grensgevallen"]
        item["herkomst"]["voorstel_agent"].remove("grensgevallen")
        self.assert_error(validate_card(card, "knelpuntenkaart"), "verplicht veld 'grensgevallen'")
        item["matchbaar"] = False
        self.assertEqual(validate_card(card, "knelpuntenkaart").errors, [])

    def test_ngf_project_cannot_be_applied_for(self):
        card = instrument_card()
        card["instrumenten"][0]["soort"] = "ngf_project"
        self.assert_error(validate_card(card, "instrumentenkaart"), "NGF-project is geen loket")

    def test_status_needs_a_date(self):
        card = instrument_card()
        del card["instrumenten"][0]["status_geldig_op"]
        card["instrumenten"][0]["herkomst"]["bron"].remove("status_geldig_op")
        self.assert_error(validate_card(card, "instrumentenkaart"), "verplicht veld 'status_geldig_op'")

    def test_verification_condition_needs_a_test_question(self):
        card = instrument_card()
        del card["instrumenten"][0]["voorwaarden"][1]["toets"]
        self.assert_error(validate_card(card, "instrumentenkaart"), "verificatievoorwaarde vraagt een toets")

    def test_condition_source_must_exist(self):
        card = instrument_card()
        card["instrumenten"][0]["voorwaarden"][0]["bron"] = ["onbekende-bron"]
        self.assert_error(validate_card(card, "instrumentenkaart"), "'onbekende-bron' staat niet in de bronnen")

    def test_expired_open_instrument_gives_warning(self):
        card = instrument_card()
        card["instrumenten"][0]["status"] = "open"
        card["instrumenten"][0]["open_tot"] = date(2026, 9, 15)
        report = validate_card(card, "instrumentenkaart")
        self.assertEqual(report.errors, [])
        self.assertTrue(any("verlopen volgens kaart" in message for message in report.warnings))

    def test_unknown_in_no_criterion_gives_warning(self):
        card = instrument_card()
        card["instrumenten"][0]["voorwaarden"][1]["toets"]["nee_als"] = "De bron noemt één bedrijf, of zegt er niets over."
        report = validate_card(card, "instrumentenkaart")
        self.assertEqual(report.errors, [])
        self.assertTrue(any("uitkomst onbekend" in message for message in report.warnings))

    def test_alias_points_to_one_instrument(self):
        cards = all_cards()
        twin = copy.deepcopy(cards["instrumentenkaart"]["instrumenten"][0])
        twin["id"] = "RVO-MIT-RD-KOPIE"
        cards["instrumentenkaart"]["instrumenten"].append(twin)
        self.assert_error(validate_cards(cards), "alias 'INST-MIT-RD' hoort ook bij RVO-MIT-RD")

    def test_bottleneck_instrument_link_must_exist(self):
        cards = all_cards()
        cards["knelpuntenkaart"]["knelpunten"][0]["instrumenten"].append({"id": "RVO-ONBEKEND", "relatie": "test", "in_set": True})
        self.assert_error(validate_cards(cards), "'RVO-ONBEKEND' bestaat niet")

    def test_card_rules_are_checked(self):
        card = bottleneck_card()
        card["regels"] = [
            {"id": "R1", "tekst": "Een trefwoord alleen bewijst geen relatie.", "herkomst": "kaart"},
            {"id": "R1", "tekst": "Dubbel.", "herkomst": "onbekend"},
        ]
        report = validate_card(card, "knelpuntenkaart")
        self.assert_error(report, "regel 'R1' komt dubbel voor")
        self.assert_error(report, "'onbekend' staat niet in de waardelijst")
        card["regels"] = card["regels"][:1]
        self.assertEqual(validate_card(card, "knelpuntenkaart").errors, [])

class CardFileTests(unittest.TestCase):


    def test_missing_pyyaml_gives_a_clear_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / CARD_FILES["knelpuntenkaart"]
            path.write_text(yaml.safe_dump(bottleneck_card(), allow_unicode=True), encoding="utf-8")
            with mock.patch.dict(sys.modules, {"yaml": None}), self.assertRaises(ContextCardError) as raised:
                load_card_file(path)
        self.assertIn("PyYAML ontbreekt", str(raised.exception))


class RepositoryContextCardTests(unittest.TestCase):
    """De kaarten in de domeinmap moeten aan het contract voldoen."""

    def test_repository_cards_are_valid(self):
        cards = load_context_cards(DEFAULT_CARD_DIRECTORY)
        if not cards:
            self.skipTest("Nog geen kaarten in de repository.")
        report = validate_cards(cards)
        self.assertEqual(report.errors, [])

if __name__ == "__main__":
    unittest.main()
