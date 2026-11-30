"""Database, tab Bedrijven: Nederlandse bedrijven uit signaalkaarten, zonder modelaanroep."""

from __future__ import annotations

import re
import unittest

from src.radar_app.public_gateway import GET_ROUTES
from src.radar_app.storage_companies import CompanyStoreMixin, company_key, technology_key, trl_level


def bound(value, refs=()):
    return {"value": value, "availability": "present", "evidence_refs": list(refs)}


def card(card_id, date, events, passages=()):
    return (card_id, {"title": f"Titel {card_id}", "source": {"published_at": date, "url": f"https://x.nl/{card_id}", "publisher": "www.x.nl"},
                      "passages": [{"id": pid, "text": text} for pid, text in passages], "event_mentions": events})


ROWS = [
    card("s1", "2026-05-01", [{
        "event_type": "financing", "change": "Ronde van 10 miljoen",
        "organizations": [
            {"original_name": "Meatable B.V.", "role": "recipient", "dutch_involvement": bound("Hoofdkantoor in Leiden", ["p1"])},
            {"original_name": "BOM", "role": "investor", "dutch_involvement": bound("Brabantse investeerder", ["p2"])},
            {"original_name": "Foreign Fund Inc.", "role": "investor", "dutch_involvement": {"value": None, "availability": "unknown", "evidence_refs": []}},
        ],
        "technologies": [{"original_term": "kweekvlees", "trl": bound("5", ["p1"])}],
    }], passages=[("p1", "Meatable, gevestigd in Leiden, haalt geld op."), ("p2", "De BOM investeert mee.")]),
    card("s2", "2026-06-01", [{
        "event_type": "partnership",
        "organizations": [{"name": "Meatable", "dutch_involvement": True}, {"name": "Foreign Fund", "dutch_involvement": None}],
        "technologies": [{"term": "kweekvlees"}],
    }]),
    card("s3", "2026-06-02", [{"event_type": "research", "organizations": [{"name": "Only Abroad Ltd", "dutch_involvement": "geen Nederlandse betrokkenheid"}]}]),
]
PLACEMENTS = {"s1": {"status": "akkoord", "baseline_id": "b1", "role": "supporting"}, "s2": {"status": "voorstel", "baseline_id": "b2", "role": None}}
BASELINES = {"b1": {"baseline_id": "b1", "status": "accepted", "title": "Kweekvlees schaalt op"},
             "b2": {"baseline_id": "b2", "status": "proposed", "title": "Nieuwe financiering"}}


class CompanyKeyTest(unittest.TestCase):
    def test_legal_forms_case_and_accents_do_not_split_a_company(self):
        self.assertEqual(company_key("Meatable B.V."), company_key("meatable"))
        self.assertEqual(company_key("Nestlé Nederland N.V."), "nestle-nederland")
        self.assertEqual(company_key("Foreign Fund Inc."), company_key("Foreign Fund"))


class CompanyModelTest(unittest.TestCase):
    def setUp(self):
        self.model = CompanyStoreMixin._build_company_model(ROWS, PLACEMENTS, BASELINES)["companies"]

    def test_only_organisations_with_dutch_involvement_are_listed(self):
        self.assertEqual(sorted(self.model), ["bom", "meatable"])

    def test_mentions_merge_and_keep_passages_roles_technology_and_developments(self):
        meatable = self.model["meatable"]
        self.assertEqual(meatable["signal_count"], 2)
        self.assertEqual(meatable["name"], "Meatable")
        self.assertEqual(meatable["aliases"], ["Meatable B.V."])
        self.assertEqual(meatable["last_date"], "2026-06-01")
        self.assertIn("Meatable, gevestigd in Leiden, haalt geld op.", [p for e in meatable["evidence"] for p in e["passages"]])
        self.assertEqual(meatable["technologies"][0]["term"], "kweekvlees")
        self.assertEqual(meatable["technologies"][0]["trl"], "5")
        self.assertEqual([(d["baseline_id"], d["placement"]) for d in meatable["developments"]], [("b1", "akkoord"), ("b2", "voorstel")])

    def test_connections_come_from_the_same_event_and_mark_dutch_partners(self):
        links = {c["key"]: c for c in self.model["meatable"]["connections"]}
        self.assertEqual(set(links), {"bom", "foreign-fund"})
        self.assertTrue(links["bom"]["dutch"])
        self.assertFalse(links["foreign-fund"]["dutch"])
        self.assertEqual(links["foreign-fund"]["count"], 2)
        self.assertEqual(links["bom"]["links"][0]["other_role"], "investor")
        self.assertEqual(links["bom"]["links"][0]["event_type"], "financing")


class FakeStore(CompanyStoreMixin):
    def _company_model(self):
        return CompanyStoreMixin._build_company_model(ROWS, PLACEMENTS, BASELINES)


class CompanyIndexTest(unittest.TestCase):
    def test_search_filters_and_detail(self):
        store = FakeStore()
        everything = store.company_index({})
        self.assertEqual((everything["total"], everything["model_calls"]), (2, 0))
        self.assertEqual(everything["items"][0]["key"], "meatable")
        self.assertEqual(everything["items"][0]["development_count"], 1)
        self.assertEqual([c["key"] for c in store.company_index({"q": "b.v."})["items"]], ["meatable"])
        self.assertEqual(store.company_index({"q": "kweekvlees"})["total"], 2)
        self.assertEqual([c["key"] for c in store.company_index({"role": "investor"})["items"]], ["bom"])
        self.assertEqual(store.company_index({"event_type": "partnership"})["total"], 1)
        self.assertEqual(store.company_index({"technology": "Kweekvlees"})["total"], 2)
        self.assertEqual([c["key"] for c in store.company_index({"sort": "name"})["items"]], ["bom", "meatable"])
        self.assertEqual(store.company_detail("bom")["name"], "BOM")
        self.assertIsNone(store.company_detail("only-abroad"))

    def test_invalid_filters_are_refused(self):
        store = FakeStore()
        for filters in ({"role": "koning"}, {"event_type": "x"}, {"sort": "x"}, {"limit": "0"}, {"onbekend": "1"}):
            with self.assertRaises(ValueError, msg=filters):
                store.company_index(filters)
        with self.assertRaises(ValueError):
            store.company_detail("../etc")


class TechnologyTest(unittest.TestCase):
    def test_keys_and_trl_levels(self):
        self.assertEqual(technology_key("Précision-Fermentatie "), "precision-fermentatie")
        self.assertEqual([trl_level(v) for v in ("5", "TRL 7", "4-6", "pilot", "10", "")], [5, 7, 4, None, None, None])

    def test_technology_groups_dutch_companies_with_latest_trl_and_developments(self):
        store = FakeStore()
        model = store._company_model()["technologies"]
        self.assertEqual(list(model), ["kweekvlees"])
        tech = model["kweekvlees"]
        self.assertEqual((tech["company_count"], tech["signal_count"], tech["last_date"]), (2, 2, "2026-06-01"))
        meatable = next(c for c in tech["companies"] if c["key"] == "meatable")
        self.assertEqual((meatable["trl"], meatable["trl_level"], meatable["signals"]), ("5", 5, 2))
        self.assertEqual(tech["trl_levels"]["5"], 2)
        self.assertEqual(sorted(p["company_key"] for p in tech["trl_points"]), ["bom", "meatable"])
        self.assertEqual([(d["baseline_id"], d["placement"], d["signals"]) for d in tech["developments"]], [("b1", "akkoord", 1), ("b2", "voorstel", 1)])
        self.assertEqual(store._company_model()["companies"]["meatable"]["technologies"][0]["key"], "kweekvlees")

    def test_index_search_sort_and_detail(self):
        store = FakeStore()
        index = store.technology_index({})
        self.assertEqual((index["total"], index["model_calls"]), (1, 0))
        row = index["items"][0]
        self.assertEqual((row["trl_min"], row["trl_max"], row["development_count"]), (5, 5, 1))
        self.assertEqual(store.technology_index({"q": "bom"})["total"], 1)
        self.assertEqual(store.technology_index({"q": "zonne"})["total"], 0)
        self.assertEqual(store.technology_detail("kweekvlees")["term"], "kweekvlees")
        self.assertIsNone(store.technology_detail("zonnepanelen"))
        for filters in ({"sort": "x"}, {"limit": "500"}, {"role": "investor"}):
            with self.assertRaises(ValueError, msg=filters):
                store.technology_index(filters)


class CompanyPublicRouteTest(unittest.TestCase):
    def test_public_gateway_allows_the_read_routes(self):
        for path in ("/api/research/companies", "/api/research/companies/meatable",
                     "/api/research/technologies", "/api/research/technologies/kweekvlees"):
            self.assertTrue(any(re.fullmatch(route, path) for route in GET_ROUTES), path)


if __name__ == "__main__":
    unittest.main()
