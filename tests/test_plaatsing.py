"""Plaatsing van relevante signalen onder te volgen ontwikkelingen, de bak en kandidaten."""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.ontwikkelingen import definitie as codebook
from src.radar_app.ontwikkelingen import innovatie
from src.radar_app.ontwikkelingen import plaatsing
from src.radar_app.configuration import RadarConfig
from src.radar_app.taalmodel import TaalmodelFout
from src.radar_app.public_gateway import GET_ROUTES, POST_ROUTES
from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments
from src.radar_app.ontwikkelingen.plaatsing import (KIEZEN, TOESTAND, TOESTAND_REASON, SignaalPlek, SignalPlacementService, blijft_staan, build_overview,
                                                    normalise_placements, passage_found, placement_item, route_van, signaal_plek, target_brief,
                                                    toestand_signaal)
from src.radar_app.triage_regel import POORT_LEEG
from src.radar_app.storage import ResearchStore

from fakes import PROFILE, FakeJev, fake_model, met_poort, poort
from test_prototype_pages import card

SIGNALS = [{"id": "s1", "passages": [{"id": "p1", "tekst": "Alpha opent een fermentatiefabriek in Delft voor zuiveleiwit."}]},
           {"id": "s2", "passages": []}]


class PlacementLogicTest(unittest.TestCase):
    def test_signal_under_a_development_that_no_longer_counts_is_an_orphan(self):
        gevolgd = {"b1"}
        for status, baseline_id, plek in (("voorstel", "b1", SignaalPlek.ONDER_ONTWIKKELING), ("akkoord", "b1", SignaalPlek.ONDER_ONTWIKKELING),
                                          ("voorstel", "b2", SignaalPlek.WEES), ("akkoord", "b2", SignaalPlek.WEES), ("bak", None, SignaalPlek.BAK),
                                          ("geen_ontwikkeling", None, SignaalPlek.GEEN_ONTWIKKELING), ("niet_relevant", None, SignaalPlek.NIET_RELEVANT)):
            with self.subTest(status=status, baseline_id=baseline_id):
                self.assertIs(signaal_plek({"status": status, "baseline_id": baseline_id}, gevolgd), plek)
        self.assertIsNone(signaal_plek(None, gevolgd))

    def test_valid_placement_keeps_role_reason_and_literal_passage(self):
        result = normalise_placements({"plaatsingen": [
            {"signaal_id": "s1", "uitkomst": "past", "ontwikkeling_id": "b1", "rol": "nuancing", "reden": "Nieuwe fabriek.",
             "overeenkomst": "nieuwe productiecapaciteit voor zuiveleiwit", "bronpassage": "opent een fermentatiefabriek in Delft", "zekerheid": 0.8},
            {"signaal_id": "s2", "uitkomst": "past_niet", "reden": "Ander onderwerp."}]}, SIGNALS, {"b1"}, {})
        first, second = result
        self.assertEqual((first["outcome"], first["baseline_id"], first["role"]), ("past", "b1", "nuancing"))
        self.assertEqual(first["passage"], "opent een fermentatiefabriek in Delft")
        self.assertTrue(first["rationale"].startswith("Raakt: nieuwe productiecapaciteit voor zuiveleiwit."))
        # 'past_niet' uit een oudere modelversie telt als 'past_nergens'.
        self.assertEqual((second["outcome"], second["baseline_id"], second["role"]), ("past_nergens", None, None))

    def test_unknown_target_excluded_target_and_invented_passage_are_caught(self):
        unknown = normalise_placements({"plaatsingen": [{"signaal_id": "s1", "uitkomst": "past", "ontwikkeling_id": "bX", "reden": "x"}]}, SIGNALS, {"b1"}, {})
        self.assertEqual(unknown[0]["outcome"], "onvoldoende_info")
        excluded = normalise_placements({"plaatsingen": [{"signaal_id": "s1", "uitkomst": "past", "ontwikkeling_id": "b1", "reden": "x"}]}, SIGNALS, {"b1"}, {"s1": ["b1"]})
        self.assertEqual(excluded[0]["outcome"], "past_nergens")
        self.assertIn("haalde dit signaal", excluded[0]["notes"][0])
    def test_placement_needs_literal_passage_named_match_and_enough_confidence(self):
        base = {"signaal_id": "s1", "uitkomst": "past", "ontwikkeling_id": "b1", "reden": "x", "overeenkomst": "fabriek voor zuiveleiwit",
                "bronpassage": "opent een fermentatiefabriek in Delft", "zekerheid": 0.8}
        place = lambda **change: normalise_placements({"plaatsingen": [{**base, **change}]}, SIGNALS, {"b1"}, {})[0]
        self.assertEqual(place()["outcome"], "past")
        invented = place(bronpassage="Alpha sluit de fabriek definitief.")
        self.assertEqual((invented["outcome"], invented["baseline_id"], invented["passage"]), ("onvoldoende_info", None, None))
        self.assertIn("Geen letterlijke bronpassage", invented["notes"][0])
        self.assertEqual(place(overeenkomst="")["outcome"], "onvoldoende_info")
        self.assertEqual(place(zekerheid=0.5)["outcome"], "onvoldoende_info")
        self.assertEqual(place(zekerheid=None)["outcome"], "onvoldoende_info")

    def test_unknown_and_duplicate_signals_are_dropped_and_missing_stay_unchecked(self):
        result = normalise_placements({"plaatsingen": [{"signaal_id": "zz", "uitkomst": "past_niet"}, {"signaal_id": "s1", "uitkomst": "past_niet"},
                                                       {"signaal_id": "s1", "uitkomst": "past", "ontwikkeling_id": "b1", "reden": "x"}]}, SIGNALS, {"b1"}, {})
        self.assertEqual([(r["signal_card_id"], r["outcome"]) for r in result], [("s1", "past_nergens")])
        with self.assertRaises(TaalmodelFout):
            normalise_placements({"iets": []}, SIGNALS, {"b1"}, {})

    def test_passage_check_ignores_case_whitespace_and_short_fragments(self):
        sources = [{"tekst": "Alpha  opent een\nfermentatiefabriek."}]
        self.assertTrue(passage_found("alpha opent een fermentatiefabriek", sources))
        self.assertFalse(passage_found("Alpha", sources))

    def test_placement_needs_an_anchor_of_the_chosen_development(self):
        anchors = {"b1": {"A1": "nieuwe fermentatiefabriek voor zuiveleiwit"}, "b2": {}}
        base = {"signaal_id": "s1", "uitkomst": "past", "ontwikkeling_id": "b1", "anker_id": "A1", "reden": "Nieuwe fabriek.",
                "overeenkomst": "fabriek voor zuiveleiwit", "bronpassage": "opent een fermentatiefabriek in Delft", "zekerheid": 0.8}
        place = lambda **change: normalise_placements({"plaatsingen": [{**base, **change}]}, SIGNALS, anchors, {})[0]
        placed = place()
        self.assertEqual((placed["outcome"], placed["anchor_id"]), ("past", "A1"))
        self.assertTrue(placed["rationale"].startswith("Anker: nieuwe fermentatiefabriek voor zuiveleiwit. Raakt: fabriek voor zuiveleiwit."))
        # Een verzonnen of ontbrekend anker telt niet; een ontwikkeling zonder ankers toetst op de veranderingszin.
        self.assertEqual(place(anker_id="A7")["outcome"], "onvoldoende_info")
        self.assertIn("geen anker", place(anker_id="")["notes"][0])
        self.assertEqual(place(ontwikkeling_id="b2", anker_id="")["outcome"], "past")

    def test_no_development_needs_a_kind_and_does_not_go_to_the_bin(self):
        result = normalise_placements({"plaatsingen": [
            {"signaal_id": "s1", "uitkomst": "geen_ontwikkeling", "soort": "toestand_of_knelpunt", "reden": "Beschrijft een knelpunt."},
            {"signaal_id": "s2", "uitkomst": "geen_ontwikkeling", "reden": "Geen reden."}]}, SIGNALS, {"b1": {}}, {})
        first, second = result
        self.assertEqual((first["outcome"], first["kind"], first["baseline_id"], first["passage"]), ("geen_ontwikkeling", "toestand_of_knelpunt", None, None))
        self.assertEqual(second["outcome"], "past_nergens")
        item = placement_item(first, None)
        self.assertEqual(item["status"], "geen_ontwikkeling")
        self.assertIn("toestand of knelpunt", item["reason"])
        self.assertEqual(placement_item(second, None)["status"], "bak")

    def test_route_follows_the_soort_of_the_poort_and_the_kaart_names_only_known_routes(self):
        self.assertEqual(route_van(poort(soort="knelpunt_of_toestand")), TOESTAND)
        self.assertEqual([route_van(poort(soort=s)) for s in ("stap", "beleid_of_regel", "instrument_of_regeling", "cijfer_of_richting", "kennis", "geen")], [KIEZEN] * 6)
        self.assertEqual(route_van(dict(POORT_LEEG)), KIEZEN, "zonder soort kiest het signaal mee: een mens vond het relevant")
        self.assertEqual(plaatsing._routetabel({"stap": "kiezen", "onbekend": "toestand"}), {"stap": "kiezen", None: "toestand"})
        with self.assertRaisesRegex(ValueError, "route_per_soort.*wegwerpen"):
            plaatsing._routetabel({"stap": "wegwerpen"})

    def test_a_toestand_or_a_human_decision_is_not_asked_again(self):
        toestand = placement_item({"signal_card_id": "s1", "outcome": "toestand", "notes": []}, None)
        nergens = placement_item({"signal_card_id": "s1", "outcome": "past_nergens", "notes": []}, None)
        self.assertEqual((toestand["status"], toestand["reason"], toestand["uitkomst"], nergens["uitkomst"]), ("bak", TOESTAND_REASON, "toestand", "past_nergens"))
        self.assertEqual([blijft_staan(p) for p in (None, toestand, nergens, {**nergens, "origin": "mens"})], [False, True, False, True])
        self.assertTrue(toestand_signaal(poort(soort="stap"), toestand), "een plaatsing als toestand telt, ook als de poort een stap zegt")
        self.assertFalse(toestand_signaal(poort(soort="stap"), nergens))
        self.assertTrue(toestand_signaal(poort(soort="knelpunt_of_toestand"), None))
        self.assertFalse(toestand_signaal(poort(soort="cijfer_of_richting"), None),
                         "een cijfer of richting is geen knelpunt: het staat niet in Wat stokt en kiest een ontwikkeling")

    def test_target_brief_carries_definition_and_human_counterexamples(self):
        definition = codebook.normalise_definition({"object": "zuiveleiwit via precisiefermentatie", "verandering": "van proef naar fabriek",
                                                    "typen": ["capacity_infrastructure"], "ankers": ["nieuwe fabriek", "nieuwe fabriek", "offtakecontract"],
                                                    "grenzen": "fermentatie voor medicijnen\n"})
        self.assertEqual([a["id"] for a in definition["ankers"]], ["A1", "A2"])
        self.assertEqual((definition["grenzen"], definition["herkomst"]), (["fermentatie voor medicijnen"], "ai"))
        self.assertNotIn("typen", definition, "een veld dat de code niet kent, komt niet in de definitie")
        baseline = {"baseline_id": "b1", "status": "accepted", "content": {"title": "Fermentatie", "change_sentence": "Zin.", "definitie": definition}}
        brief = target_brief(baseline, ["Alpha opent fabriek"], [{"titel": "Beta opent kantoor", "reden": "Geen productie."}])
        self.assertEqual((brief["object"], [a["id"] for a in brief["ankers"]]), ("zuiveleiwit via precisiefermentatie", ["A1", "A2"]))
        self.assertEqual(brief["weggehaald_door_mens"], [{"titel": "Beta opent kantoor", "reden": "Geen productie."}])
        # Zonder definitie: lege ankers, dus de toets gebruikt de veranderingszin.
        self.assertEqual(target_brief({"baseline_id": "b2", "status": "accepted", "content": {"title": "T", "change_sentence": "Z"}}, [])["ankers"], [])
        self.assertIsNone(codebook.normalise_definition({"object": "x", "verandering": "y", "ankers": []}))

    def test_discovery_needs_a_definition_and_seeds_from_two_sources(self):
        item = {"titel": "Insectenmeel in veevoer", "veranderingszin": "Veevoerbedrijven kopen insectenmeel.", "object": "insectenmeel",
                "verandering": "meer verkoop", "ankers": ["verkoop van insectenmeel aan veehouders"], "kern_signaal_ids": ["s3", "s4", "onbekend"]}
        found = codebook.normalise_discovery({"ontwikkelingen": [item, {**item, "ankers": []}]}, {"s3", "s4"}, {"s3": "a.nl", "s4": "b.nl"})
        self.assertEqual([f["seed_ids"] for f in found], [["s3", "s4"]])
        self.assertEqual(codebook.normalise_discovery({"ontwikkelingen": [item]}, {"s3", "s4"}, {"s3": "a.nl", "s4": "a.nl"}), [])
        with self.assertRaises(TaalmodelFout):
            codebook.normalise_discovery({"patronen": []}, {"s3"})

    def test_merge_joins_definitions_and_keeps_anchors_of_every_part(self):
        make = lambda i, anchors, seeds: {"id": i, "title": i, "change_sentence": "Zin.", "kind": "ontwikkeling", "seed_ids": seeds, "rationale": i, "unknowns": [],
                                          "definitie": codebook.normalise_definition({"object": "o", "verandering": "v", "ankers": anchors})}
        found = [make("d1", ["a", "b", "c"], ["s1", "s2"]), make("d2", ["x", "b"], ["s2", "s3"]), make("d3", ["z"], ["s4", "s5"])]
        groups = codebook.normalise_groups({"groepen": [{"ids": ["d1", "d2", "onbekend"], "titel": "Samen", "veranderingszin": "Samen."}, {"ids": ["d2", "d3"]}]},
                                           {"d1", "d2", "d3"})
        self.assertEqual([g["ids"] for g in groups], [["d1", "d2"]])
        merged = codebook.merge_definitions(found, groups)
        self.assertEqual([m["title"] for m in merged], ["Samen", "d3"])
        self.assertEqual([a["tekst"] for a in merged[0]["definitie"]["ankers"]], ["a", "x", "b", "c"])
        self.assertEqual(merged[0]["seed_ids"], ["s1", "s2", "s3"])

    def test_discovery_blocks_fit_the_model_and_keep_related_signals_together(self):
        briefs = {f"s{n}": {"id": f"s{n}", "samenvatting": "x" * 800, "opgaven_en_mechanismen": [("VT-GEZOND", "VT-EIWIT")[n % 2]], "datum": f"2026-09-{n:02d}"}
                  for n in range(1, 61)}
        order = codebook.discovery_order(list(briefs), briefs)
        self.assertEqual({briefs[c]["opgaven_en_mechanismen"][0] for c in order[:30]}, {"VT-EIWIT"})
        small = codebook.discovery_chunks(order, briefs, max_input_tokens=16000, overhead_tokens=4000)
        large = codebook.discovery_chunks(order, briefs, max_input_tokens=128000, overhead_tokens=4000)
        self.assertGreater(len(small), 1)
        self.assertEqual(len(large), 1)
        self.assertEqual(sum(len(c) for c in small), 60)
        self.assertEqual(len(codebook.discovery_chunks(order, briefs, max_input_tokens=None, overhead_tokens=0)), 2)

    def test_discovery_sees_the_technology_of_signals_and_existing_developments(self):
        row = {"signal_card_id": "c1", "title": "Verley opent een fabriek", "publisher": "a.nl", "triage": {"poort": poort(["TF-07"])}}
        brief = plaatsing.discovery_brief(row)
        for level in ("volledig", "kort"):
            self.assertEqual(codebook.compact_brief(brief, "s1", level)["innovatie"], ["Fermentatie-eiwit: precisiefermentatie"], level)
        definition = codebook.normalise_definition({"object": "o", "verandering": "v", "ankers": ["a"], "grenzen": ["geen biomassafermentatie"]})
        baseline = {"content": {"title": "T", "change_sentence": "Z.", "definitie": definition, "innovatie": {"ids": ["TF-07"], "herkomst": "mens"}}}
        bestaand = codebook.compact_definition(baseline)
        self.assertEqual((bestaand["grenzen"], bestaand["innovatie"]), (["geen biomassafermentatie"], ["Fermentatie-eiwit: precisiefermentatie"]))
        self.assertNotIn("innovatie", codebook.compact_definition({"content": {"title": "T", "definitie": definition}}))
        self.assertNotIn("innovatie", codebook.compact_definition({"content": {"title": "T", "innovatie": {"ids": [], "herkomst": "mens"}}}))

    def test_discovery_sees_the_newest_rejected_proposals_with_the_human_reason(self):
        baselines = [{"status": "rejected", "updated_at": f"2026-11-0{n}", "reason": f"reden {n}", "content": {"title": f"Afgewezen {n}"}}
                     for n in range(1, 4)] + [{"status": "proposed", "updated_at": "2026-11-09", "content": {"title": "Open"}}]
        self.assertEqual([(r["titel"], r["reden"]) for r in codebook.compact_rejected(baselines, limit=2)],
                         [("Afgewezen 3", "reden 3"), ("Afgewezen 2", "reden 2")])
        briefs = {f"c{n}": {"innovatie": [("Precisie", "Biomassa")[n % 2]], "opgaven_en_mechanismen": [("VT-A", "VT-B")[n // 2 % 2]]}
                  for n in range(8)}
        order = codebook.discovery_order(list(briefs), briefs)
        self.assertEqual([briefs[c]["innovatie"] for c in order], [["Biomassa"]] * 4 + [["Precisie"]] * 4, "dezelfde innovatie in één blok")

    def test_discovery_splits_a_block_that_does_not_fit_and_merges_across_blocks(self):
        from src.radar_app.taalmodel import InputTooLarge
        calls = []

        def run(procedure, instructions, task, schema, model_input, normalise, step):
            if procedure == codebook.DISCOVERY_PROCEDURE:
                ids = [s["id"] for s in model_input["signalen"]]
                if len(ids) > 25:
                    raise InputTooLarge("Te groot.")
                calls.append(ids)
                return normalise({"ontwikkelingen": [{"titel": f"T{len(calls)}", "veranderingszin": "Z.", "object": "o", "verandering": "v",
                                                      "ankers": ["a"], "kern_signaal_ids": ids[:2]}]}), f"run{len(calls)}", 0.001
            calls.append("samenvoegen")
            return normalise({"groepen": [{"ids": ["d1", "d2"], "titel": "Samen", "veranderingszin": "Samen."}]}), "merge", 0.001

        briefs = {f"c{n}": {"id": f"c{n}", "titel": f"Signaal {n}", "opgaven_en_mechanismen": [], "datum": f"2026-09-{n:02d}"} for n in range(1, 41)}
        sources = {card_id: f"bron{n}.nl" for n, card_id in enumerate(briefs)}
        result = codebook.discover(run, list(briefs), briefs, [], task="t", sources=sources, max_input_tokens=None)
        # De hele periode past op geen enkel niveau, en een blok van 40 ook niet: twee blokken van 20, daarna samenvoegen.
        self.assertEqual([len(c) for c in calls if c != "samenvoegen"], [20, 20])
        self.assertEqual((calls[-1], result["model_calls"], result["chunks"], result["route"]), ("samenvoegen", 3, 2, "groepen"))
        self.assertIn("paste niet in één aanroep", result["notice"])
        self.assertEqual([d["title"] for d in result["definitions"]], ["Samen"])
        # Het model ziet korte aliassen; de kernsignalen komen terug als echte signaal-id's.
        self.assertTrue(all(i.startswith("s") for i in calls[0]))
        self.assertTrue(set(result["definitions"][0]["seed_ids"]) <= set(briefs))

    def test_discovery_reads_the_whole_period_in_one_call_with_the_richest_input_that_fits(self):
        from src.radar_app.taalmodel import InputTooLarge
        calls = []

        def run(procedure, instructions, task, schema, model_input, normalise, step):
            signals = model_input["signalen"]
            if any("gebeurtenissen" in s for s in signals):
                raise InputTooLarge("Te groot.")
            calls.append((signals, schema["limits"]["max_ontwikkelingen"]))
            return normalise({"ontwikkelingen": [{"titel": "T", "veranderingszin": "Z.", "object": "o", "verandering": "v", "ankers": ["a"],
                                                  "kern_signaal_ids": [signals[0]["id"], signals[1]["id"]]}]}), "run", 0.001

        briefs = {f"c{n}": {"id": f"c{n}", "titel": f"Signaal {n}", "samenvatting": "Een fabriek opent." * 10, "gebeurtenissen": ["productie"],
                            "datum": f"2026-0{n % 9 + 1}-01", "bron": f"bron{n}.nl"} for n in range(1, 13)}
        sources = {card_id: card_id + ".nl" for card_id in briefs}
        result = codebook.discover(run, list(briefs), briefs, [], task="t", sources=sources, max_input_tokens=16000, max_output_tokens=4000,
                                   max_definitions=20)
        # Volledig paste niet (te groot, geen aanroep); kort ook niet; kern wel. Eén aanroep over alle twaalf signalen.
        self.assertEqual((result["route"], result["detail"], result["model_calls"]), ("hele_periode", "kern", 1))
        signals, limit = calls[0]
        self.assertEqual(len(signals), 12)
        self.assertEqual((signals[0]["id"], len(signals[0]["samenvatting"]) <= 100, "maand" in signals[0]), ("s1", True, True))
        # 4.000 uitvoertokens geven ruimte voor 12 definities in één aanroep.
        self.assertEqual(limit, 12)
        self.assertTrue(set(result["definitions"][0]["seed_ids"]) <= set(briefs))

    def test_discovery_uses_the_development_profile_only_when_it_is_set(self):
        calls = []

        def fake_resolve(store, fallback, *, require_managed, step="context"):
            calls.append(step)
            return {"model_id": step}

        class Store:
            def __init__(self, stored):
                self.stored = stored

            def get_current_model_profile(self, step):
                return self.stored

        with mock.patch.object(plaatsing, "resolve_profile", side_effect=fake_resolve):
            self.assertEqual(SignalPlacementService(Store({"model_id": "sterk-model"}))._profile("development"), {"model_id": "development"})
            self.assertEqual(SignalPlacementService(Store(None))._profile("development"), {"model_id": "context"})
        # Een ingesteld profiel wordt gebruikt (en blokkeert zelf als het ongeldig is); alleen een ontbrekend profiel valt terug.
        self.assertEqual(calls, ["development", "context"])

    def test_human_edit_of_a_definition_is_marked_as_human(self):
        current = codebook.normalise_definition({"object": "o", "verandering": "v", "ankers": ["a"]})
        edited = codebook.edited_definition(current, {"ankers": "eerste anker\ntweede anker\n\n", "grenzen": ["niet dit"]})
        self.assertEqual(([a["tekst"] for a in edited["ankers"]], edited["grenzen"], edited["herkomst"]), (["eerste anker", "tweede anker"], ["niet dit"], "mens"))
        self.assertIsNone(codebook.edited_definition(current, {"title": "T"}))
        fresh = codebook.edited_definition(None, {"object": "o", "ankers": "a"}, default_change="Veranderingszin.")
        self.assertEqual(fresh["verandering"], "Veranderingszin.")
        with self.assertRaises(ValueError):
            codebook.edited_definition(current, {"ankers": ""})

    def test_overview_sorts_signals_into_the_right_place(self):
        rows = [{"signal_card_id": c, "title": c, "published_at": f"2026-09-0{i}", "publisher": "bron.nl"} for i, c in enumerate(["a", "b", "c", "d", "e", "f", "g"], 1)]
        baselines = [{"baseline_id": "t1", "status": "accepted", "content": {"title": "Te volgen"}},
                     {"baseline_id": "k1", "status": "proposed", "origin": "ai_pattern", "content": {"title": "Kandidaat"}},
                     {"baseline_id": "old", "status": "retired", "content": {"title": "Ingetrokken"}},
                     {"baseline_id": "syn", "status": "proposed", "origin": "ai_synthesis", "content": {"title": "Bundel van kandidaten"}}]
        placement = lambda status, target=None: {"placement_id": str(uuid4()), "status": status, "baseline_id": target, "role": "supporting"}
        placements = {"b": placement("voorstel", "t1"), "c": placement("akkoord", "t1"), "d": placement("bak"),
                      "e": placement("voorstel", "k1"), "f": placement("akkoord", "old"), "g": placement("voorstel", "syn"),
                      "h": placement("geen_ontwikkeling")}
        rows.append({"signal_card_id": "h", "title": "h", "published_at": "2026-09-08", "publisher": "bron.nl"})
        data = build_overview(rows, placements, baselines, {})
        # Hoort niet onder een ontwikkeling: niet in de bak, wel zichtbaar.
        self.assertEqual([s["signal_card_id"] for s in data["no_development"]], ["h"])
        self.assertEqual(data["counts"]["no_development"], 1)
        self.assertEqual([s["signal_card_id"] for s in data["unchecked"]], ["a"])
        self.assertEqual([s["signal_card_id"] for s in data["proposals"]], ["b"])
        # Een voorstel dat niet uit signalen ontstond (oude bundeling van kandidaten) is geen nieuwe ontwikkeling.
        self.assertEqual([s["signal_card_id"] for s in data["bin"]], ["g", "f", "d"])
        self.assertEqual([c["baseline_id"] for c in data["candidates"]], ["k1"])
        self.assertEqual([s["signal_card_id"] for s in data["candidates"][0]["signals"]], ["e"])
        self.assertIn("Te weinig signalen", data["candidates"][0]["blocked_reason"])
        self.assertEqual(data["targets"][0]["counts"], {"akkoord": 1, "voorstel": 1})
        self.assertEqual(data["counts"]["accepted"], 1)
        self.assertEqual(data["model_calls"], 0)

    def test_daily_intake_runs_placement_and_reports_it_in_the_note(self):
        from src.radar_app.daily_intake import DailyIntake
        from src.radar_app.storage_core import StorageBudgetError

        class Placement:
            transport = object()
            def __init__(self, error=None):
                self.error = error
            def daily(self, progress):
                if self.error:
                    raise self.error
                return {"new": {"checked": 5, "placed": 3, "bin": 2, "status": "succeeded"}, "patterns": {"patterns": [{"baseline_id": "k1"}]}}

        intake = DailyIntake(object(), object(), object(), limit=10, placement=Placement())
        note = intake._place(lambda *a: None)
        self.assertIn("5 signalen getoetst, 3 onder een ontwikkeling voorgesteld, 2 in de bak", note)
        self.assertIn("1 nieuwe kandidaat", note)
        self.assertTrue(DailyIntake(object(), object(), object(), limit=10, placement=Placement(StorageBudgetError("op")))._place(lambda *a: None).startswith("Budget"))
        self.assertIsNone(DailyIntake(object(), object(), object(), limit=10)._place(lambda *a: None))

    def test_same_publication_and_same_event_are_grouped_under_one_row(self):
        # Het geval uit de gebruikerstest: twee keer proveg.org met bijna gelijke titel, en eiwittrends.nl over dezelfde gebeurtenis.
        rows = [{"signal_card_id": "eiw", "title": "Actieplan plantaardig eten: Coalitie van 46 agrifood-organisaties biedt actieplan aan",
                 "publisher": "eiwittrends.nl", "published_at": "2026-09-14", "summary": "Een coalitie biedt een actieplan aan."},
                {"signal_card_id": "pv1", "title": "Nieuw actieplan plantaardige voeding aangeboden aan de Tweede Kamer",
                 "publisher": "proveg.org", "published_at": "2026-09-10", "summary": "Het actieplan stimuleert plantaardige voeding."},
                {"signal_card_id": "pv2", "title": "Actieplan Meer Plantaardige Voeding: aangeboden aan de Tweede Kamer",
                 "publisher": "proveg.org", "published_at": "2026-09-10", "summary": "Het actieplan stimuleert plantaardige voeding."},
                {"signal_card_id": "ander", "title": "Nieuw actieplan voor insectenkweek", "publisher": "proveg.org",
                 "published_at": "2026-09-11", "summary": "Iets anders."}]
        baselines = [{"baseline_id": "k1", "status": "proposed", "origin": "ai_pattern", "content": {"title": "Actieplan"}}]
        placement = lambda: {"placement_id": str(uuid4()), "status": "voorstel", "baseline_id": "k1", "role": "supporting"}
        placements = {c: placement() for c in ("eiw", "pv1", "pv2", "ander")}
        data = build_overview(rows, placements, baselines, {}, [("eiw", "pv1", "zelfde_event")])
        candidate = data["candidates"][0]
        self.assertEqual(candidate["signal_count"], 4)
        self.assertEqual([s["signal_card_id"] for s in candidate["signals"]], ["eiw", "ander"])
        related = {r["signal_card_id"]: r["relation"] for r in candidate["signals"][0]["related"]}
        self.assertEqual(related, {"pv1": "zelfde_event", "pv2": "zelfde_bron_en_titel"})
        self.assertEqual(candidate["signals"][1]["related"], [])
        self.assertIsNone(candidate["blocked_reason"])
        # Zonder het andere signaal blijft één melding over: die mag geen nieuwe ontwikkeling worden.
        del placements["ander"]
        blocked = build_overview(rows, placements, baselines, {}, [("eiw", "pv1", "zelfde_event")])["candidates"][0]
        self.assertIn("afzonderlijke meldingen", blocked["blocked_reason"])

    def test_same_news_from_other_publishers_is_one_row_but_targets_stay_apart(self):
        rows = [{"signal_card_id": c, "title": "Alpha opent fabriek in Delft", "publisher": pub, "published_at": "2026-09-01"}
                for c, pub in (("a", "x.nl"), ("b", "y.nl"), ("c", "x.nl"))]
        baselines = [{"baseline_id": t, "status": "accepted", "content": {"title": t}} for t in ("t1", "t2")]
        placements = {"a": {"placement_id": "p1", "status": "voorstel", "baseline_id": "t1"},
                      "b": {"placement_id": "p2", "status": "voorstel", "baseline_id": "t1"},
                      "c": {"placement_id": "p3", "status": "voorstel", "baseline_id": "t2"}}
        data = build_overview(rows, placements, baselines, {})
        # Zelfde nieuws bij een andere uitgever: één regel. Zelfde nieuws maar ander doel: apart. De telling blijft per signaal.
        self.assertEqual(sorted(s["signal_card_id"] for s in data["proposals"]), ["a", "c"])
        a = next(s for s in data["proposals"] if s["signal_card_id"] == "a")
        self.assertEqual([(r["signal_card_id"], r["relation"]) for r in a["related"]], [("b", "zelfde_nieuws")])
        self.assertEqual(data["counts"]["proposals"], 3)

    def test_public_gateway_allows_reading_and_deciding(self):
        self.assertTrue(any(re.fullmatch(r, "/api/research/placements") for r in GET_ROUTES))
        for path in ("/api/research/placements/check", "/api/research/placements/decisions", "/api/research/placements/same-event"):
            self.assertTrue(any(re.fullmatch(r, path) for r in POST_ROUTES), path)


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class PlacementPostgreSQLTest(unittest.TestCase):
    TEXTS = {"s1": "Alpha opent een fermentatiefabriek in Delft voor zuiveleiwit.",
             "s2": "Beta bouwt een tweede fermentatiefabriek in Groningen.",
             "s3": "Gamma verkoopt insectenmeel aan veevoerbedrijven in Brabant.",
             "s4": "Delta levert insectenmeel aan varkenshouders.",
             "s5": "Epsilon opent een nieuw kantoor in Amsterdam."}

    def setUp(self):
        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {None, "localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.store = self.new_store()
        records = [{"record_key": f"f:{n}", "source_id": "foodnavigator", "source_raw_id": str(n), "source_version": f"v{n}",
                    "publisher": f"bron{n}.nl", "scope_status": "in_scope", "text_status": "available", "title": f"Artikel {n}",
                    "url": f"https://example.org/{n}", "published_at": "2026-08-01T00:00:00+00:00", "content": "tekst"}
                   for n in range(len(self.TEXTS))]
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": records})
        versions = [r["version_id"] for r in sorted(self.store.get_source_inventory(imported["run_id"])["records"], key=lambda r: r["record_key"])]
        with self.store._connect() as connection, connection.cursor() as cursor:
            for n, (card_id, text) in enumerate(self.TEXTS.items()):
                payload = card(card_id, text=text, url=f"https://example.org/{n}", published=f"2026-09-0{n + 1}")
                run_id = str(uuid4())
                cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload) VALUES (%s, %s, %s, 'succeeded', '{}'::jsonb, %s::jsonb)",
                               (run_id, versions[n], f"fp-{card_id}", json.dumps(payload)))
                cursor.execute("INSERT INTO signal_card_versions(signal_card_id, run_id, source_version_id, extraction_fingerprint, version_number, payload) VALUES (%s, %s, %s, %s, 1, %s::jsonb)",
                               (card_id, run_id, versions[n], f"fp-{card_id}", json.dumps(payload)))
        for card_id in self.TEXTS:
            outcome = "geen_aansluiting_aangetoond" if card_id == "s5" else "haakt_aan"
            self.store.save_triage_label({"signal_card_id": card_id, "label_kind": "review", "outcome": outcome,
                                          "context_ids": ["VT-EIWIT"] if outcome == "haakt_aan" else []})
        self.patch = mock.patch.object(plaatsing, "resolve_profile", return_value=dict(PROFILE))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.service = SignalPlacementService(self.store, fake_model)
        self.ontwikkelingen = FollowedDevelopments(self.store, self.service)

    def new_store(self):
        import psycopg
        from psycopg import sql
        name = "radar_placement_test_" + uuid4().hex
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

    def status(self):
        return {c: (p["status"], p["baseline_id"]) for c, p in self.store.current_placements().items()}

    def test_without_targets_relevant_signals_go_to_the_bin_without_model_call(self):
        result = self.service.check(scope="nieuw")
        self.assertEqual((result["status"], result["model_calls"], result["bin"]), ("no_targets", 0, 4))
        self.assertNotIn("s5", self.status())

    def test_language_model_route_keeps_a_toestand_in_the_bin_without_a_call(self):
        met_poort(self.store, per_kaart={"s3": poort(soort="knelpunt_of_toestand")})
        target = self.store.save_baseline(None, {"title": "Precisiefermentatie schaalt op", "change_sentence": "Bedrijven bouwen fermentatiecapaciteit."},
                                          status="accepted", origin="manual")["baseline_id"]
        result = self.service.check(scope="nieuw")
        self.assertEqual((result["checked"], result["placed"], result["bin"], result["model_calls"], len(result["run_ids"])), (4, 2, 2, 1, 1))
        placements = self.store.current_placements()
        self.assertEqual(self.status(), {"s1": ("voorstel", target), "s2": ("voorstel", target), "s3": ("bak", None), "s4": ("bak", None)})
        self.assertEqual((placements["s3"]["reason"], placements["s3"]["run_id"], placements["s3"]["knelpuntsoort"], float(placements["s3"]["confidence"])),
                         (TOESTAND_REASON, None, None, 0.9))
        self.assertEqual(placements["s4"]["run_id"], result["run_ids"][0], "alleen de route kiezen gaat naar het taalmodel")
        again = self.service.check(scope="bak")
        self.assertEqual((again["checked"], again["model_calls"]), (1, 1), "een toestand wordt niet opnieuw bevraagd")
        self.assertEqual(self.store.current_placements()["s3"]["placement_id"], placements["s3"]["placement_id"])

    def test_without_targets_a_toestand_still_goes_through_the_test(self):
        met_poort(self.store, per_kaart={"s3": poort(soort="knelpunt_of_toestand")})
        result = self.service.check(scope="nieuw")
        self.assertEqual((result["status"], result["model_calls"], result["bin"]), ("succeeded", 0, 4))
        placements = self.store.current_placements()
        self.assertEqual((placements["s3"]["reason"], placements["s3"]["uitkomst"]), (TOESTAND_REASON, "toestand"))
        self.assertEqual((placements["s1"]["reason"], placements["s1"]["uitkomst"]), ("Er is nog geen te volgen ontwikkeling om tegen te toetsen.", "past_nergens"))

    def test_full_route_from_signal_to_followed_development(self):
        target = self.store.save_baseline(None, {"title": "Precisiefermentatie schaalt op", "change_sentence": "Bedrijven bouwen fermentatiecapaciteit."},
                                          status="accepted", origin="manual")["baseline_id"]
        # 1. Toets: fermentatie onder de ontwikkeling, insecten in de bak, het niet-relevante signaal blijft buiten beeld.
        first = self.service.check(scope="nieuw")
        self.assertEqual((first["checked"], first["placed"], first["bin"], first["model_calls"]), (4, 2, 2, 1))
        self.assertEqual(self.status(), {"s1": ("voorstel", target), "s2": ("voorstel", target), "s3": ("bak", None), "s4": ("bak", None)})
        overview = self.service.overview()
        self.assertEqual((overview["counts"]["proposals"], overview["counts"]["bin"], overview["counts"]["unchecked"]), (2, 2, 0))
        self.assertTrue(overview["proposals"][0]["placement"]["passage"])
        # 2. Een mens geeft akkoord op s1 en haalt s2 weg.
        self.service.decide_many({"items": [{"signal_card_id": "s1", "action": "akkoord"},
                                            {"signal_card_id": "s2", "action": "weghalen", "reason": "Gaat over kantoren."}]})
        self.assertEqual(self.status()["s1"], ("akkoord", target))
        self.assertEqual(self.store.placement_checks()["s2"]["removed_from"], [target])
        # 3. Een nieuwe AI-toets overschrijft het akkoord niet en zet s2 niet terug onder dezelfde ontwikkeling.
        again = self.service.check(scope="bak")
        self.assertEqual(self.status()["s1"], ("akkoord", target))
        self.assertEqual(self.status()["s2"], ("bak", None))
        self.assertIn("haalde dit signaal", self.store.current_placements()["s2"]["reason"])
        self.assertEqual(again["model_calls"], 1)
        # 4. Patroon in de bak wordt een kandidaat met de twee insectensignalen.
        patterns = self.service.find_patterns()
        self.assertEqual(len(patterns["patterns"]), 1)
        candidate = patterns["patterns"][0]["baseline_id"]
        self.assertEqual({c: s for c, s in self.status().items() if c in {"s3", "s4"}}, {"s3": ("voorstel", candidate), "s4": ("voorstel", candidate)})
        overview = self.service.overview()
        self.assertEqual(overview["candidates"][0]["title"], "Insectenmeel gaat naar veevoer")
        self.assertEqual(len(overview["candidates"][0]["signals"]), 2)
        # 5. Met één signaal kan een nieuwe ontwikkeling niet gevolgd worden.
        self.service.decide_many({"items": [{"signal_card_id": "s4", "action": "weghalen"}]})
        self.assertIn("Te weinig signalen", self.service.overview()["candidates"][0]["blocked_reason"])
        with self.assertRaisesRegex(ValueError, "Te weinig signalen"):
            self.ontwikkelingen.validate(candidate, {})
        # De specialist zet s4 terug en zet een vinkje: de kandidaat wordt te volgen. s3 heeft de technologie van de kandidaat en
        # krijgt akkoord; s4 had al akkoord van de mens.
        self.service.decide_many({"items": [{"signal_card_id": "s4", "action": "verplaats", "baseline_id": candidate}]})
        met_poort(self.store, standaard=poort(["TF-09"]))
        followed = self.ontwikkelingen.validate(candidate, {"title": "Insectenmeel in veevoer"})
        self.assertEqual(followed["accepted_signals"], 1)
        self.assertEqual(self.status()["s3"], ("akkoord", candidate))
        self.assertEqual(self.status()["s4"], ("akkoord", candidate))
        baseline = next(b for b in self.store.list_baselines() if b["baseline_id"] == candidate)
        self.assertEqual((baseline["status"], baseline["origin"], baseline["content"]["title"]), ("accepted", "ai_pattern", "Insectenmeel in veevoer"))
        # 6. Het ontwikkelingenoverzicht toont de geplaatste signalen; de toets telt alleen akkoord.
        first_target = next(b for b in self.ontwikkelingen.overview()["followed"] if b["baseline_id"] == target)
        self.assertEqual([p["signal_card_id"] for p in first_target["signals"]], ["s1"])
        self.assertEqual(first_target["counts"], {"akkoord": 1, "voorstel": 0})
        # 7. Dagelijkse stap: de bak (s2) is ouder dan de nieuwe ontwikkeling en wordt opnieuw getoetst.
        daily = self.service.daily()
        self.assertEqual(daily["new"]["status"], "nothing_to_do")
        self.assertEqual(daily["bin"]["checked"], 1)
        self.assertEqual(self.status()["s2"], ("bak", None))  # weggehaald bij de fermentatie-ontwikkeling: niet opnieuw voorstellen
        # 8. Iedere stap is een versie; niets is overschreven.
        history = self.store.placement_history("s2")
        self.assertEqual([(h["status"], h["origin"]) for h in history[:3]], [("voorstel", "ai"), ("bak", "mens"), ("bak", "ai")])
        self.assertEqual(self.store.placement_history("s1")[0]["origin"], "ai")

    def test_ai_write_skips_signal_that_a_human_changed_meanwhile(self):
        target = self.store.save_baseline(None, {"title": "Fermentatie", "change_sentence": "Zin."}, status="accepted", origin="manual")["baseline_id"]
        self.store.save_placements([{"signal_card_id": "s1", "status": "akkoord", "baseline_id": target, "origin": "mens"}])
        saved = self.store.save_placements([{"signal_card_id": "s1", "status": "bak", "origin": "ai"}], only_if_current={"s1": None})
        self.assertEqual(saved, [])
        self.assertEqual(self.status()["s1"], ("akkoord", target))

    def test_a_batch_of_decisions_is_saved_completely_or_not_at_all(self):
        target = self.store.save_baseline(None, {"title": "Fermentatie", "change_sentence": "Zin."}, status="accepted", origin="manual")["baseline_id"]
        self.store.save_placements([{"signal_card_id": c, "status": "voorstel", "baseline_id": target, "origin": "ai"} for c in ("s1", "s2")]
                                   + [{"signal_card_id": "s3", "status": "bak", "origin": "ai"}])
        before = self.store.current_placements()
        # Het laatste item is ongeldig: een verouderde plaatsing, of akkoord zonder voorstel. Dan slaat ook het eerste item niet op.
        for bad in ({"signal_card_id": "s2", "action": "akkoord", "placement_id": str(uuid4())}, {"signal_card_id": "s3", "action": "akkoord"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.service.decide_many({"items": [{"signal_card_id": "s1", "action": "akkoord"}, bad]})
            self.assertEqual(self.store.current_placements(), before)
        self.service.decide_many({"items": [{"signal_card_id": "s1", "action": "akkoord"}, {"signal_card_id": "s2", "action": "weghalen", "reason": "Niet hier."}]})
        self.assertEqual({c: s for c, s in self.status().items() if c in {"s1", "s2"}}, {"s1": ("akkoord", target), "s2": ("bak", None)})

    def test_rejected_candidate_returns_signals_to_the_bin_and_retired_target_counts_as_bin(self):
        candidate = self.store.save_baseline(None, {"title": "Kandidaat", "change_sentence": "Zin."}, status="proposed", origin="ai_pattern")["baseline_id"]
        self.store.save_placements([{"signal_card_id": c, "status": "voorstel", "baseline_id": candidate, "origin": "ai_patroon"} for c in ("s3", "s4")])
        result = self.ontwikkelingen.retire(candidate, {"reason": "Te algemeen."})
        self.assertEqual(result["returned_to_bin"], 2)
        self.assertEqual(self.status()["s3"], ("bak", None))
        target = self.store.save_baseline(None, {"title": "Oud", "change_sentence": "Zin."}, status="accepted", origin="manual")["baseline_id"]
        self.service.decide_many({"items": [{"signal_card_id": "s1", "action": "verplaats", "baseline_id": target, "role": "contradicting"}]})
        self.assertEqual(self.store.current_placements()["s1"]["role"], "contradicting")
        self.store.decide_baseline(target, {"status": "retired", "reason": "Vervangen."})
        self.assertIn("s1", [s["signal_card_id"] for s in self.service.overview()["bin"]])
        with self.assertRaises(ValueError):
            self.service.decide_many({"items": [{"signal_card_id": "s1", "action": "verplaats", "baseline_id": target}]})

    def test_same_event_merge_groups_signals_and_stays_versioned(self):
        target = self.store.save_baseline(None, {"title": "Fermentatie", "change_sentence": "Zin."}, status="accepted", origin="manual")["baseline_id"]
        self.store.save_placements([{"signal_card_id": c, "status": "voorstel", "baseline_id": target, "origin": "ai"} for c in ("s1", "s2")])
        with self.store._connect() as connection, connection.cursor() as cursor:
            for card_id in ("s1", "s2", "s3"):
                cursor.execute("SELECT source_version_id FROM signal_card_versions WHERE signal_card_id = %s", (card_id,))
                mention = f"{card_id}:e1"
                cursor.execute("INSERT INTO event_mentions(event_mention_id, signal_card_id, source_version_id, payload) VALUES (%s, %s, %s, '{}'::jsonb)",
                               (mention, card_id, cursor.fetchone()[0]))
                self.store._create_canonical_event_cursor(cursor, mention, "separate", {}, [])
        self.assertEqual(self.store.signal_card_relations(["s1", "s2"])["pairs"], [])
        self.assertEqual(len(self.service.overview()["proposals"]), 2)
        with self.assertRaises(ValueError):
            self.service.mark_same_event({"signal_card_id": "s1", "other_signal_card_id": "s5"})
        merged = self.service.mark_same_event({"signal_card_id": "s2", "other_signal_card_id": "s1", "reason": "Zelfde fabriek."})
        self.assertEqual((merged["status"], merged["model_calls"]), ("merged", 0))
        self.assertEqual(self.store.signal_card_relations(["s1", "s2", "s3"])["pairs"], [("s1", "s2", "zelfde_event")])
        overview = self.service.overview()
        self.assertEqual(len(overview["proposals"]), 1)
        self.assertEqual(overview["counts"]["proposals"], 2)
        self.assertEqual([r["signal_card_id"] for r in overview["proposals"][0]["related"]], ["s1"])
        self.assertEqual(self.service.mark_same_event({"signal_card_id": "s1", "other_signal_card_id": "s2"})["status"], "already_linked")
        # De mergecorrectie is een nieuwe versie; de oude lidmaatschapsversie blijft bewaard.
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT decision FROM canonical_event_membership_versions WHERE event_mention_id = 's2:e1' ORDER BY membership_version")
            self.assertEqual([r[0] for r in cursor.fetchall()], ["separate", "manual_merged"])
        # Twee signalen over dezelfde gebeurtenis zijn samen één melding: geen nieuwe ontwikkeling.
        candidate = self.store.save_baseline(None, {"title": "Kandidaat", "change_sentence": "Zin."}, status="proposed", origin="ai_pattern")["baseline_id"]
        self.store.save_placements([{"signal_card_id": c, "status": "voorstel", "baseline_id": candidate, "origin": "ai_patroon"} for c in ("s1", "s2")])
        with self.assertRaisesRegex(ValueError, "afzonderlijke meldingen"):
            self.ontwikkelingen.validate(candidate, {})

    def test_backup_contains_placements(self):
        target = self.store.save_baseline(None, {"title": "Fermentatie", "change_sentence": "Zin."}, status="accepted", origin="manual")["baseline_id"]
        self.service.check(scope="nieuw")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "backup.json"
            self.store.backup(path)
            snapshot = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(snapshot["schema_version"], "0035-duiding-variants")
        self.assertEqual(len(snapshot["tables"]["signal_placements"]), 4)
        self.assertEqual(len(snapshot["tables"]["signal_placement_runs"]), 1)
        self.assertTrue(any(row[4] == target for row in snapshot["tables"]["signal_placements"]))


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class CodebookPostgreSQLTest(unittest.TestCase):
    """Eerst definiëren, dan alles indelen: ook een signaal dat de ontdekstap niet als kernsignaal noemde."""
    TEXTS = {"s1": "Alpha verkoopt insectenmeel aan veevoerbedrijven in Brabant.",
             "s2": "Beta levert insectenmeel aan varkenshouders in Limburg.",
             "s3": "Gamma verkoopt insectenmeel aan pluimveehouders in Gelderland.",
             "s4": "Delta geeft een mening over de eiwittransitie in Nederland.",
             "s5": "Epsilon opent een nieuw kantoor in Amsterdam.",
             "s6": "Zeta opent een fermentatiefabriek voor zuiveleiwit in Delft."}
    setUp = PlacementPostgreSQLTest.setUp
    new_store = PlacementPostgreSQLTest.new_store
    drop = PlacementPostgreSQLTest.drop

    def status(self):
        return {c: (p["status"], p["baseline_id"]) for c, p in self.store.current_placements().items()}

    def test_bin_round_defines_first_then_assigns_every_bin_signal_on_anchors(self):
        # Zonder ontwikkelingen gaan de relevante signalen zonder modelaanroep in de bak.
        self.assertEqual(self.service.check(scope="nieuw")["status"], "no_targets")
        result = self.service.recheck_bin()
        # Eén ontdekaanroep en één toets over de hele bak.
        self.assertEqual((result["model_calls"], result["patterns"]["model_calls"]), (2, 1))
        self.assertEqual(len(result["patterns"]["patterns"]), 1)
        candidate = result["patterns"]["patterns"][0]["baseline_id"]
        status = self.status()
        # s3 was geen kernsignaal van de ontdekstap, maar laat het anker zien: de toets deelt het toch in.
        self.assertEqual({c: status[c] for c in ("s1", "s2", "s3")}, {c: ("voorstel", candidate) for c in ("s1", "s2", "s3")})
        self.assertEqual(status["s4"], ("geen_ontwikkeling", None))
        self.assertEqual(status["s6"], ("bak", None))
        self.assertNotIn("s5", status)
        placed = self.store.current_placements()["s3"]
        self.assertTrue(placed["rationale"].startswith("Anker: verkoop of levering van insectenmeel aan veehouders."))
        self.assertTrue(placed["passage"])
        overview = self.service.overview()
        self.assertEqual(overview["candidates"][0]["definitie"]["ankers"][0]["id"], "A1")
        self.assertEqual(overview["candidates"][0]["definitie"]["herkomst"], "ai")
        self.assertEqual([s["signal_card_id"] for s in overview["no_development"]], ["s4"])
        self.assertEqual([s["signal_card_id"] for s in overview["bin"]], ["s6"])
        # De dagelijkse stap zoekt pas opnieuw als er nieuwe signalen in de bak liggen; s4 wordt niet opnieuw getoetst.
        daily = self.service.daily()
        self.assertEqual(daily["patterns"]["status"], "nothing_to_do")
        self.assertEqual(self.status()["s4"], ("geen_ontwikkeling", None))
        # Een mens kan het oordeel 'geen ontwikkeling' terugdraaien.
        self.service.decide_many({"items": [{"signal_card_id": "s4", "action": "terug_naar_bak"}]})
        self.assertEqual(self.status()["s4"], ("bak", None))

    def test_daily_round_tests_the_bin_only_against_new_definitions(self):
        target = self.store.save_baseline(None, {"title": "Precisiefermentatie schaalt op", "change_sentence": "Bedrijven bouwen fermentatiecapaciteit."},
                                          status="accepted", origin="manual")["baseline_id"]
        self.service.check(scope="nieuw")
        self.assertEqual(self.status()["s6"], ("voorstel", target))
        result = self.service.find_patterns(only_new=True)
        self.assertEqual(len(result["patterns"]), 1)
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""SELECT frozen_input -> 'model_input' -> 'ontwikkelingen' FROM signal_placement_runs
                              WHERE frozen_input -> 'procedure' ->> 'procedure_key' = 'signal-placement-v2' ORDER BY created_at DESC LIMIT 1""")
            codebook = cursor.fetchone()[0]
        self.assertEqual([item["id"] for item in codebook], ["nieuw:1"])
        self.assertEqual(self.status()["s6"], ("voorstel", target))

    def test_without_enough_sources_a_definition_is_dropped_and_signals_stay_in_the_bin(self):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE source_record_versions SET payload = jsonb_set(payload, '{publisher}', '\"zelfdebron.nl\"')")
        self.service.check(scope="nieuw")
        result = self.service.recheck_bin()
        self.assertEqual(result["patterns"]["patterns"], [])
        self.assertEqual({self.status()[c] for c in ("s1", "s2", "s3")}, {("bak", None)})

    def test_existing_development_gets_a_definition_and_a_human_can_edit_it(self):
        target = self.store.save_baseline(None, {"title": "Fermentatiecapaciteit groeit", "change_sentence": "Bedrijven bouwen fermentatiefabrieken."},
                                          status="accepted", origin="manual")["baseline_id"]
        followed = FollowedDevelopments(self.store, self.service, fake_model)
        self.assertEqual(followed.overview()["counts"]["without_definition"], 1)
        result = followed.define_missing()
        self.assertEqual((result["defined"], result["model_calls"]), (1, 1))
        baseline = next(b for b in self.store.list_baselines() if b["baseline_id"] == target)
        self.assertEqual((baseline["status"], baseline["version_number"], baseline["content"]["title"]), ("accepted", 2, "Fermentatiecapaciteit groeit"))
        self.assertEqual(baseline["content"]["definitie"]["herkomst"], "ai")
        self.assertEqual(followed.define_missing()["status"], "nothing_to_do")
        edited = followed.edit(target, {"ankers": "nieuwe of grotere fermentatiefabriek voor eiwit\nproductie op fabrieksschaal"})
        definition = edited["baseline"]["content"]["definitie"]
        self.assertEqual(([a["id"] for a in definition["ankers"]], definition["herkomst"]), (["A1", "A2"], "mens"))
        self.assertEqual(followed.edit(target, {"ankers": ["nieuwe of grotere fermentatiefabriek voor eiwit", "productie op fabrieksschaal"]})["status"], "unchanged")
        # Het fermentatiesignaal wordt nu op het anker ingedeeld.
        self.service.check(scope="nieuw")
        self.assertEqual(self.status()["s6"], ("voorstel", target))
        self.assertTrue(self.store.current_placements()["s6"]["rationale"].startswith("Anker: nieuwe of grotere fermentatiefabriek voor eiwit."))


def ontdekking(titel, *, kern=lambda s: "fermentatie" in s["samenvatting"].lower()):
    """Nepmodel: de ontdekstap geeft één fermentatievoorstel met de signalen die `kern` kiest; de rest gaat naar het nepcodeboek."""
    def model(frozen):
        if frozen["procedure"]["procedure_key"] != codebook.DISCOVERY_PROCEDURE:
            return fake_model(frozen)
        content = {"ontwikkelingen": [{"titel": titel, "veranderingszin": "Bedrijven bouwen fabrieken voor fermentatie-eiwit.", "soort": "ontwikkeling",
                                       "object": "fermentatie-eiwit", "verandering": "van proef naar fabriek",
                                       "ankers": ["nieuwe fabriek voor fermentatie van eiwit"],
                                       "kern_signaal_ids": [s["id"] for s in frozen["model_input"]["signalen"] if kern(s)], "reden": "Fabrieken."}]}
        return {"content": json.dumps(content), "usage": {"prompt_tokens": 900, "completion_tokens": 200}}
    return model


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class InnovatieVoorstelPostgreSQLTest(unittest.TestCase):
    """Een nieuw voorstel gaat over één innovatie: een familie zoals 'fermentatie' wordt geen voorstel (besluit productontwerper, 23 oktober 2026)."""
    TEXTS = {"s1": "Verley opent een fermentatiefabriek voor melkeiwit in Lyon.",
             "s2": "Formo bouwt een fermentatiefabriek voor caseïne in Brandenburg.",
             "s3": "Protein Brewery opent een fermentatiefabriek voor biomassa-eiwit in Breda.",
             "s4": "Enough bouwt een fermentatiefabriek voor mycoproteïne in Sas van Gent.",
             "s5": "Epsilon opent een nieuw kantoor in Amsterdam."}
    INNOVATIE = {"s1": ["TF-07"], "s2": ["TF-07"], "s3": ["TF-16"], "s4": ["TF-16"]}
    FAMILIE = "Opschaling van fermentatie voor alternatieve eiwitten"
    setUp = PlacementPostgreSQLTest.setUp
    new_store = PlacementPostgreSQLTest.new_store
    drop = PlacementPostgreSQLTest.drop
    status = PlacementPostgreSQLTest.status

    def zoek(self, model, jev=None, innovatietype=None):
        typen = innovatietype or {}
        met_poort(self.store, {c: poort(ids, innovatietype=typen.get(c, "technologisch")) for c, ids in self.INNOVATIE.items()}, standaard=poort([]))
        service = SignalPlacementService(self.store, model, jev_transport=jev)
        self.assertEqual(service.check(scope="nieuw")["status"], "no_targets")
        return service.find_patterns()

    def test_a_proposal_whose_seeds_mix_technologies_is_dropped_and_reported(self):
        result = self.zoek(ontdekking(self.FAMILIE))
        self.assertEqual(result["patterns"], [])
        self.assertEqual(result["gemengd"], [{"title": self.FAMILIE, "stemmen": {"TF-07": 2, "TF-16": 2}}])
        self.assertIn("verschillende technologieën", result["message"])
        self.assertEqual({self.status()[c] for c in self.INNOVATIE}, {("bak", None)})
        self.assertEqual(self.store.list_baselines(), [])

    def test_policy_signals_may_span_technologies(self):
        # De poort koos voor drie van de vier kernsignalen het type beleid: de vrijstelling uit de kaart geldt.
        result = self.zoek(ontdekking("Regels voor fermentatie-eiwit"), innovatietype={"s1": "beleid", "s2": "beleid", "s3": "beleid"})
        self.assertEqual(result["gemengd"], [])
        self.assertEqual([p["title"] for p in result["patterns"]], ["Regels voor fermentatie-eiwit"])

    def test_a_tie_between_policy_and_technology_is_no_exemption(self):
        result = self.zoek(ontdekking(self.FAMILIE), innovatietype={"s1": "beleid", "s2": "beleid"})
        self.assertEqual(result["gemengd"], [{"title": self.FAMILIE, "stemmen": {"TF-07": 2, "TF-16": 2}}])
        self.assertEqual(result["patterns"], [])

    def test_a_new_precision_proposal_does_not_attract_biomass_signals(self):
        jev = FakeJev()
        precisie = lambda s: "Fermentatie-eiwit: precisiefermentatie" in (s.get("innovatie") or [])
        result = self.zoek(ontdekking("Opschaling precisiefermentatie", kern=precisie), jev)
        candidate = result["patterns"][0]["baseline_id"]
        status = self.status()
        self.assertEqual({c: status[c] for c in self.INNOVATIE},
                         {"s1": ("voorstel", candidate), "s2": ("voorstel", candidate), "s3": ("bak", None), "s4": ("bak", None)})
        gekozen = [r["state"]["signaal"]["titel"] for r in jev.requests if "ontwikkelingen" in r["state"]]
        self.assertEqual(sorted(gekozen), sorted([self.TEXTS["s1"], self.TEXTS["s2"]]), "Jev kiest alleen voor signalen met dezelfde innovatie")
        baseline = next(b for b in self.store.list_baselines() if b["baseline_id"] == candidate)
        self.assertNotIn("innovatie", baseline["content"], "een opgeslagen innovatie betekent: bevestigd door een mens")

    def test_a_proposal_over_an_innovation_of_another_type_filters_the_same_way(self):
        # s1 en s2 kregen van de poort true pricing (IN-04), s3 en s4 biomassafermentatie: alleen s1 en s2 komen bij het voorstel.
        jev = FakeJev()
        naam = innovatie.LIJST["IN-04"].naam
        met_poort(self.store, {"s1": poort(["IN-04"], innovatietype="financieel_en_business"), "s2": poort(["IN-04"], innovatietype="financieel_en_business"),
                               "s3": poort(["TF-16"]), "s4": poort(["TF-16"])}, standaard=poort([]))
        service = SignalPlacementService(self.store, ontdekking("Fermentatie-eiwit met true pricing", kern=lambda s: naam in (s.get("innovatie") or [])), jev_transport=jev)
        self.assertEqual(service.check(scope="nieuw")["status"], "no_targets")
        result = service.find_patterns()
        self.assertEqual(result["gemengd"], [])
        candidate = result["patterns"][0]["baseline_id"]
        status = self.status()
        self.assertEqual({c: status[c] for c in self.INNOVATIE},
                         {"s1": ("voorstel", candidate), "s2": ("voorstel", candidate), "s3": ("bak", None), "s4": ("bak", None)})

    def test_migratie_0040_hernoemt_technologie_naar_innovatie_en_is_herhaalbaar(self):
        dev = self.store.save_baseline(None, {"title": "T", "change_sentence": "Z."}, status="accepted", origin="manual")["baseline_id"]
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE baseline_development_versions SET content = content || %s::jsonb WHERE baseline_id = %s",
                           (json.dumps({"technologie": {"ids": ["TF-07"], "herkomst": "mens"}}), dev))
        schema = (Path(__file__).parents[1] / "src/radar_app/schema.sql").read_text(encoding="utf-8")
        for _ in range(2):
            with self.store._connect() as connection, connection.cursor() as cursor:
                cursor.execute(schema)
            content = next(b for b in self.store.list_baselines() if b["baseline_id"] == dev)["content"]
            self.assertEqual((content.get("innovatie"), "technologie" in content), ({"ids": ["TF-07"], "herkomst": "mens"}, False))

    def test_a_rejected_proposal_goes_to_discovery_with_the_reason(self):
        afgewezen = self.store.save_baseline(None, {"title": self.FAMILIE, "change_sentence": "Fermentatie schaalt op."}, status="proposed", origin="ai_pattern")
        self.store.decide_baseline(afgewezen["baseline_id"], {"status": "rejected", "reason": "verzamelbak precisie + biomassa"})
        invoer = []
        model = ontdekking("Opschaling precisiefermentatie")

        def kijk(frozen):
            if frozen["procedure"]["procedure_key"] == codebook.DISCOVERY_PROCEDURE:
                invoer.append(frozen["model_input"]["afgewezen_voorstellen"])
            return model(frozen)
        self.zoek(kijk)
        self.assertEqual(invoer[0], [{"titel": self.FAMILIE, "verandering": "Fermentatie schaalt op.", "reden": "verzamelbak precisie + biomassa"}])


if __name__ == "__main__":
    unittest.main()
