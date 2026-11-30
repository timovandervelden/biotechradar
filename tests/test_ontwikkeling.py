"""Gevolgde ontwikkelingen: baseline uit signalen, validatie, versies en geschiedenis."""

from __future__ import annotations

import json
import os
import re
import unittest
from datetime import date
from unittest import mock

from src.radar_app.ontwikkelingen import definitie as codebook
from src.radar_app.ontwikkelingen import ontwikkeling as followed_developments, plaatsing as signal_placement
from src.radar_app.ontwikkelingen import plaatsing
from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments, history_entries
from src.radar_app.public_gateway import GET_ROUTES, POST_ROUTES
from src.radar_app.ontwikkelingen.plaatsing import SignalPlacementService, build_overview
from src.radar_app.ontwikkelingen.weergave import OntwikkelingWeergave
from src.radar_app.storage import ResearchStore

import test_plaatsing as placement_tests
from fakes import fake_model, met_poort, poort


class FollowedLogicTest(unittest.TestCase):
    def test_history_names_what_happened_and_when(self):
        versions = [{"baseline_id": "b1", "version_number": 1, "status": "proposed", "title": "T", "change_sentence": "Z", "reason": None, "created_at": "2026-09-28T08:00:00+00:00"},
                    {"baseline_id": "b1", "version_number": 2, "status": "accepted", "title": "T", "change_sentence": "Z", "reason": None, "created_at": "2026-09-28T08:05:00+00:00"},
                    {"baseline_id": "b1", "version_number": 3, "status": "accepted", "title": "T2", "change_sentence": "Z", "reason": None, "created_at": "2026-09-28T08:10:00+00:00"}]
        events = [{"signal_card_id": "s1", "status": "voorstel", "baseline_id": "b1", "previous_status": None, "previous_baseline_id": None, "created_at": "2026-09-28T08:00:01+00:00"},
                  {"signal_card_id": "s1", "status": "akkoord", "baseline_id": "b1", "previous_status": "voorstel", "previous_baseline_id": "b1", "created_at": "2026-09-28T08:05:01+00:00"},
                  {"signal_card_id": "s1", "status": "bak", "baseline_id": None, "previous_status": "akkoord", "previous_baseline_id": "b1", "created_at": "2026-09-28T08:20:00+00:00"}]
        entries = history_entries(versions, events, {"b1": "T2"}, {"s1": "Signaal één"})
        self.assertEqual([e["text"] for e in entries], ["Signaal weggehaald", "Titel of veranderingszin aangepast", "Signaal geaccordeerd",
                                                         "Gevalideerd: we volgen deze ontwikkeling", "Signaal voorgesteld", "Voorgesteld"])
        self.assertTrue(all(e["at"] for e in entries))

    def test_baseline_proposals_are_validated_on_developments_not_on_te_beoordelen(self):
        rows = [{"signal_card_id": "a", "title": "a", "publisher": "x.nl"}, {"signal_card_id": "b", "title": "b", "publisher": "y.nl"}]
        baselines = [{"baseline_id": "bp", "status": "proposed", "origin": "ai_baseline", "content": {"title": "Voorstel"}}]
        placement = lambda: {"placement_id": "p", "status": "voorstel", "baseline_id": "bp", "role": "supporting"}
        data = build_overview(rows, {"a": placement(), "b": placement()}, baselines, {})
        self.assertEqual((data["counts"]["proposals"], data["counts"]["bin"], data["counts"]["candidates"]), (0, 0, 0))

    def test_public_gateway_allows_the_page(self):
        self.assertTrue(any(re.fullmatch(r, "/api/research/followed-developments") for r in GET_ROUTES))
        for path in ("propose", "retire-demo", "define-missing", "baseline:abc/validate", "baseline:abc/edit", "baseline:abc/retire",
                     "baseline:abc/beschrijf", "baseline:abc/bakscore", "baseline:abc/voeg-samen", "bepaal-opgaven", "baseline:abc/bepaal-opgaven", "bepaal-beleid", "bereid-briefing"):
            self.assertTrue(any(re.fullmatch(r, f"/api/research/followed-developments/{path}") for r in POST_ROUTES), path)


def fake_baseline_model(frozen):
    """Codeboek voor de baseline: definities voor fermentatie en insecten, daarna indelen op trefwoord met het eerste anker."""
    model_input = frozen["model_input"]
    key = frozen["procedure"]["procedure_key"]
    if key == codebook.DISCOVERY_PROCEDURE:
        signals = model_input["signalen"]
        group = lambda word: [s["id"] for s in signals if word in (s.get("samenvatting") or s["titel"]).lower()]
        definition = lambda title, sentence, obj, anchor, ids: {
            "titel": title, "veranderingszin": sentence, "soort": "ontwikkeling", "object": obj, "verandering": "meer capaciteit",
            "ankers": [anchor], "grenzen": [], "kern_signaal_ids": ids[:2], "reden": "Nep.", "onbekenden": []}
        content = {"ontwikkelingen": [
            definition("Fermentatiecapaciteit groeit", "Bedrijven bouwen fermentatiefabrieken.", "fermentatie van eiwit", "nieuwe fermentatie van eiwit", group("fermentatie")),
            definition("Insectenmeel naar veevoer", "Veevoerbedrijven kopen insectenmeel.", "insectenmeel als veevoer", "verkoop van insectenmeel", group("insect"))]}
        return {"content": json.dumps(content), "usage": {"prompt_tokens": 900, "completion_tokens": 200}}
    return fake_model(frozen)


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class FaseTest(unittest.TestCase):
    """De fase: valideren, geen model. De richting staat in test_richting."""

    def test_fase_komt_uit_de_kaart_en_krijgt_kant_en_herkomst(self):
        from src.radar_app.ontwikkelingen.kern import fase_of, normalise_fase
        fase = normalise_fase("Versnellen")
        self.assertEqual((fase["fase"], fase["kant"], fase["herkomst"]), ("versnellen", "opbouw", "mens"))
        self.assertEqual(normalise_fase({"fase": "afbreken", "toelichting": "fabriek sluit"})["kant"], "afbouw")
        self.assertEqual(normalise_fase({"fase": "afbreken", "toelichting": "fabriek sluit"})["toelichting"], "fabriek sluit")
        self.assertIsNone(normalise_fase(None))
        self.assertIsNone(normalise_fase(""))
        with self.assertRaises(ValueError):
            normalise_fase("vliegen")
        self.assertIsNone(fase_of({"content": {}}))
        self.assertEqual(fase_of({"content": {"fase": fase}})["fase"], "versnellen")


class FollowedPostgreSQLTest(unittest.TestCase):
    # Vier fermentatiesignalen uit vier bronnen: genoeg voor de baseline. Twee insectensignalen: te weinig.
    TEXTS = {**placement_tests.PlacementPostgreSQLTest.TEXTS,
             "s6": "Zeta breidt fermentatie van zuiveleiwit uit in Wageningen.",
             "s7": "Eta start fermentatie van eiwit in Eindhoven."}
    setUp = placement_tests.PlacementPostgreSQLTest.setUp
    new_store = placement_tests.PlacementPostgreSQLTest.new_store
    drop = placement_tests.PlacementPostgreSQLTest.drop

    def followed(self, transport=fake_baseline_model):
        return FollowedDevelopments(self.store, SignalPlacementService(self.store, transport), transport)

    def status(self):
        return {c: (p["status"], p["baseline_id"]) for c, p in self.store.current_placements().items()}

    def test_baseline_from_signals_is_validated_edited_and_every_version_is_kept(self):
        service = self.followed()
        demo = self.store.save_baseline(None, {"title": "Demo", "change_sentence": "Zin.", "demo": True}, status="accepted", origin="demo")["baseline_id"]
        self.store.save_placements([{"signal_card_id": "s1", "status": "akkoord", "baseline_id": demo, "origin": "mens"}])
        # 1. AI schrijft eerst definities en deelt daarna alle relevante signalen in; ook signalen onder een demo-ontwikkeling doen mee.
        # Eén ontdekaanroep en één toets. De baseline vraagt minstens vier meldingen: insecten (twee signalen) vallen af.
        result = service.propose()
        self.assertEqual((result["status"], result["model_calls"], len(result["proposals"]), result["definitions_found"]), ("succeeded", 2, 1, 2))
        self.assertEqual(self.status()["s3"], ("bak", None))
        overview = service.overview()
        self.assertEqual(overview["counts"]["proposals"], 1)
        fermentation = overview["proposals"][0]
        self.assertEqual(fermentation["title"], "Fermentatiecapaciteit groeit")
        self.assertEqual(sorted(s["signal_card_id"] for s in fermentation["signals"]), ["s1", "s2", "s6", "s7"])
        self.assertIsNone(fermentation["blocked_reason"])
        # Iedere indeling heeft een anker en een letterlijke bronpassage; de definitie staat bij het voorstel.
        self.assertTrue(all(s["passage"] and s["rationales"][0].startswith("Anker: ") for s in fermentation["signals"]))
        self.assertEqual(fermentation["definitie"]["ankers"][0]["tekst"], "nieuwe fermentatie van eiwit")
        # 2. De gebruiker past de tekst aan en valideert. Alleen signalen met de technologie van de ontwikkeling krijgen akkoord:
        # drie keer precisiefermentatie. s7 (biomassafermentatie) blijft een voorstel; de mens beslist per signaal.
        met_poort(self.store, {"s7": poort(["TF-16"])})
        validated = service.validate(fermentation["baseline_id"], {"title": "Fermentatiecapaciteit groeit in Nederland"})
        self.assertEqual(validated["accepted_signals"], 3)
        self.assertEqual((self.status()["s2"], self.status()["s7"]), (("akkoord", fermentation["baseline_id"]), ("voorstel", fermentation["baseline_id"])))
        self.assertEqual(self.store.current_placements()["s2"]["reason"], "Akkoord bij validatie: zelfde innovatie als de ontwikkeling.")
        service.edit(fermentation["baseline_id"], {"change_sentence": "Bedrijven openen fermentatiefabrieken in Delft en Groningen."})
        # 3. Een voorstel met minder dan vier meldingen kan niet worden gevalideerd.
        insects = self.store.save_baseline(None, {"title": "Insectenmeel naar veevoer", "change_sentence": "Zin."},
                                           status="proposed", origin=followed_developments.BASELINE_ORIGIN)["baseline_id"]
        self.store.save_placements([{"signal_card_id": c, "status": "voorstel", "baseline_id": insects, "origin": "ai_patroon"} for c in ("s3", "s4")])
        with self.assertRaisesRegex(ValueError, "minstens 4"):
            service.validate(insects, {})
        service.retire(insects, {"reason": "Te dun."})
        self.assertEqual(self.status()["s3"], ("bak", None))
        # 4. Demo-ontwikkelingen intrekken.
        self.assertEqual(service.retire_demo()["retired"], 1)
        # 5. Alles blijft bewaard, ook na een herstart (het schema draait dan opnieuw): versies en geschiedenis met tijdstip.
        restarted = ResearchStore(self.store.config)
        restarted.initialize()
        reopened = FollowedDevelopments(restarted, SignalPlacementService(restarted, None))
        data = reopened.overview()
        self.assertEqual([d["title"] for d in data["followed"]], ["Fermentatiecapaciteit groeit in Nederland"])
        dev = data["followed"][0]
        self.assertEqual((dev["version_number"], dev["status"], dev["origin"]), (3, "accepted", "ai_baseline"))
        self.assertEqual(dev["change_sentence"], "Bedrijven openen fermentatiefabrieken in Delft en Groningen.")
        self.assertEqual(dev["counts"], {"akkoord": 3, "voorstel": 1}, "s7 (biomassa) blijft een voorstel")
        texts = [e["text"] for e in dev["history"]]
        for expected in ("Voorgesteld", "Gevalideerd: we volgen deze ontwikkeling", "Titel of veranderingszin aangepast", "Signaal geaccordeerd"):
            self.assertIn(expected, texts)
        self.assertTrue(all(e["at"] for e in dev["history"]))
        versions = [v for v in self.store.baseline_versions() if v["baseline_id"] == dev["baseline_id"]]
        self.assertEqual([v["status"] for v in versions], ["proposed", "accepted", "accepted"])
        self.assertEqual(data["counts"]["retired"], 2)

    def test_hetzelfde_nieuws_uit_meer_bronnen_is_een_nieuwsfeit_met_akkoord_voorop(self):
        service = self.followed()
        service.propose()
        voorstel = service.overview()["proposals"][0]
        self.store.save_placements([{"signal_card_id": "s2", "status": "akkoord", "baseline_id": voorstel["baseline_id"], "origin": "mens"}])
        echte = self.store.signal_card_relations
        with mock.patch.object(self.store, "signal_card_relations",
                               lambda ids: {**echte(ids), "pairs": [*echte(ids)["pairs"], ("s1", "s2", "zelfde_event")]}):
            ontwikkeling = service.overview()["proposals"][0]
        bundels = {frozenset(n): n[0] for n in ontwikkeling["nieuwsfeiten"]}
        self.assertEqual(bundels[frozenset({"s1", "s2"})], "s2", "het signaal met akkoord leidt de bundel")
        self.assertEqual(sorted(c for n in ontwikkeling["nieuwsfeiten"] for c in n), sorted(s["signal_card_id"] for s in ontwikkeling["signals"]))
        self.assertEqual(ontwikkeling["counts"], {"akkoord": 1, "voorstel": 3}, "besluiten blijven per signaal")

    def test_de_weergave_heeft_precies_de_omschreven_velden(self):
        service = self.followed()
        service.propose()
        voorstel = service.overview()["proposals"][0]
        self.assertEqual(set(voorstel), set(OntwikkelingWeergave.__required_keys__))
        met_poort(self.store)
        service.validate(voorstel["baseline_id"], {})
        gevolgd = service.overview()["followed"][0]
        self.assertEqual(set(gevolgd), OntwikkelingWeergave.__required_keys__ | OntwikkelingWeergave.__optional_keys__,
                         "een gevolgde ontwikkeling heeft ook het dossier")

    def test_fase_bevestigen_is_een_versie_en_het_overzicht_toont_kaart_richting_en_deelopgaven(self):
        service = self.followed()
        service.propose()
        voorstel = service.overview()["proposals"][0]
        met_poort(self.store)
        service.validate(voorstel["baseline_id"], {})
        gevolgd = service.overview()["followed"][0]
        self.assertIsNone(gevolgd["fase"])
        self.assertEqual(gevolgd["richting"]["totaal"], gevolgd["counts"]["akkoord"])
        versie = gevolgd["version_number"]
        hoofd = gevolgd["kern_voorstel"]["deelopgave"]
        with self.assertRaises(ValueError):
            service.edit(gevolgd["baseline_id"], {"fase": "versnellen"})
        with self.assertRaises(ValueError):
            service.edit(gevolgd["baseline_id"], {"opgave": {"deelopgave": hoofd, "geraakt": True, "fase": "vliegen"}})
        service.edit(gevolgd["baseline_id"], {"opgave": {"deelopgave": hoofd, "geraakt": True, "fase": "versnellen"}})
        overzicht = service.overview(date(2020, 1, 1))
        d = overzicht["followed"][0]
        self.assertEqual((d["fase"]["fase"], d["fase"]["kant"], d["fase"]["herkomst"]), ("versnellen", "opbouw", "mens"))
        self.assertEqual(d["version_number"], versie + 1)
        self.assertTrue(any("fase versnellen" in (e.get("detail") or "") for e in d["history"]))
        # Iedere testkaart heeft één gebeurtenis met richting growth: op een opbouwpad versterkt ieder signaal met akkoord.
        self.assertEqual(d["richting"]["versterkt"], d["counts"]["akkoord"])
        self.assertEqual(d["richting"]["label"], "versterkt")
        # De bevestigde opgave is de hoofdopgave: de ontwikkeling staat bij die deelopgave, niet onder Zonder kern.
        self.assertEqual(d["kern"]["deelopgave"], hoofd)
        self.assertEqual([r for r in overzicht["deelopgaven"] if r["id"] == "zonder_kern"], [])
        bij_deelopgave = next(r for r in overzicht["deelopgaven"] if r["id"] == hoofd)
        self.assertEqual((bij_deelopgave["ontwikkelingen"], bij_deelopgave["ontwikkeling_ids"]), (1, [d["baseline_id"]]))
        self.assertEqual(len([r for r in overzicht["deelopgaven"] if r["id"] != "zonder_kern"]), len(overzicht["kaart"]["deelopgaven"]))
        # Fase weghalen is ook een versie.
        service.edit(d["baseline_id"], {"opgave": {"deelopgave": hoofd, "geraakt": True, "fase": None}})
        self.assertIsNone(service.overview()["followed"][0]["fase"])

    def test_een_wachtrij_met_beide_herkomsten_en_samenvoegen_met_bekende_verliest_geen_signaal(self):
        service = self.followed()
        service.propose()
        overzicht = service.overview()
        baseline_voorstel = overzicht["proposals"][0]
        self.assertEqual((baseline_voorstel["herkomst"], baseline_voorstel["drempel"]), ("baseline", {"signalen": 4, "bronnen": 2}))
        self.assertEqual([s["stap"] for s in baseline_voorstel["stappen"]], ["titel", "definitie", "kern", "signalen"])
        self.assertTrue(all(s["status"] in {"todo", "check", "done"} for s in baseline_voorstel["stappen"]))
        # Een patroonvoorstel (uit de bak) staat in dezelfde wachtrij, met zijn eigen drempel.
        patroon = self.store.save_baseline(None, {"title": "Patroon: insecten", "change_sentence": "Zin.", "kind": "ontwikkeling"},
                                           status="proposed", origin=plaatsing.CANDIDATE_ORIGIN)["baseline_id"]
        overzicht = service.overview()
        ids = {p["baseline_id"]: p for p in overzicht["proposals"]}
        self.assertIn(patroon, ids)
        self.assertEqual((ids[patroon]["herkomst"], ids[patroon]["drempel"]["signalen"]), ("patroon", 2))
        self.assertEqual(overzicht["counts"]["proposals"], 2)
        self.assertEqual(overzicht["counts"]["wacht"], 2)
        # Valideer het baselinevoorstel; voeg het patroonvoorstel samen met de gevolgde ontwikkeling.
        met_poort(self.store)
        service.validate(baseline_voorstel["baseline_id"], {})
        gevolgd = service.overview()["followed"][0]
        totaal_voor = len([p for p in self.store.current_placements().values() if p["status"] in {"voorstel", "akkoord"}])
        # Geef het patroonvoorstel twee signalen uit de bak.
        bak = [c for c, p in self.store.current_placements().items() if p["status"] == "bak"][:2]
        self.assertTrue(bak, "de nepronde laat signalen in de bak")
        self.store.save_placements([{"signal_card_id": c, "status": "voorstel", "baseline_id": patroon, "role": "supporting", "origin": "mens", "reason": "test"} for c in bak])
        with self.assertRaises(ValueError):
            service.voeg_samen(patroon, {"target_baseline_id": patroon})
        uit = service.voeg_samen(patroon, {"target_baseline_id": gevolgd["baseline_id"], "reason": "Zelfde verandering."})
        self.assertEqual((uit["status"], uit["moved_signals"]), ("stored", len(bak)))
        na = service.overview()
        self.assertEqual([p["baseline_id"] for p in na["proposals"]], [])
        d = na["followed"][0]
        self.assertEqual(d["counts"]["voorstel"], len(bak))
        self.assertEqual(na["counts"]["wacht"], len(bak))
        plaatsingen = self.store.current_placements()
        self.assertTrue(all(plaatsingen[c]["baseline_id"] == gevolgd["baseline_id"] and plaatsingen[c]["status"] == "voorstel" for c in bak))
        self.assertEqual(len([p for p in plaatsingen.values() if p["status"] in {"voorstel", "akkoord"}]), totaal_voor + len(bak))
        versie = next(b for b in self.store.list_baselines() if b["baseline_id"] == patroon)
        self.assertEqual((versie["status"], versie["content"]["samengevoegd_met"]), ("rejected", gevolgd["baseline_id"]))
        self.assertTrue(any("Samengevoegd met" in (e.get("detail") or "") for e in na["history"]))
        with self.assertRaises(ValueError):
            service.voeg_samen(patroon, {"target_baseline_id": gevolgd["baseline_id"]})

    def test_ai_definition_is_confirmed_once_as_a_new_human_version(self):
        service = self.followed()
        definition = {"object": "eiwit uit fermentatie", "verandering": "van proef naar fabriek", "typen": ["capacity_infrastructure"],
                      "ankers": [{"id": "A1", "tekst": "nieuwe fabriek voor fermentatie van eiwit"}], "grenzen": ["alleen een aankondiging"],
                      "herkomst": "ai", "versie": codebook.CODEBOOK_VERSION}
        baseline = self.store.save_baseline(None, {"title": "Fermentatie", "change_sentence": "Zin.", "definitie": definition},
                                            status="proposed", origin=followed_developments.BASELINE_ORIGIN)["baseline_id"]
        same = {"object": definition["object"], "verandering": definition["verandering"],
                "ankers": [a["tekst"] for a in definition["ankers"]], "grenzen": definition["grenzen"]}
        # Ongewijzigd opslaan bevestigt de AI-definitie: een nieuwe versie, herkomst mens, status blijft voorstel.
        confirmed = service.edit(baseline, same)
        self.assertEqual(confirmed["status"], "stored")
        dev = service.overview()["proposals"][0]
        self.assertEqual((dev["version_number"], dev["status"], dev["definitie"]["herkomst"]), (2, "proposed", "mens"))
        self.assertEqual(dev["definitie"]["ankers"], definition["ankers"])
        self.assertNotIn("typen", dev["definitie"], "een opgeslagen veld buiten de definitie telt niet als wijziging en komt niet terug")
        self.assertEqual(dev["history"][0]["detail"], "Definitie bevestigd door medewerker.")
        # Een tweede keer bevestigen maakt geen nieuwe versie.
        self.assertEqual(service.edit(baseline, same)["status"], "unchanged")

    def test_model_sees_all_signals_of_the_period_in_one_call(self):
        seen = []

        def recording(frozen):
            seen.append(frozen)
            return fake_baseline_model(frozen)
        result = self.followed(recording).propose()
        # Eén ontdekaanroep over de hele periode, daarna één toets over alle signalen.
        self.assertEqual((result["route"], result["model_calls"], len(result["proposals"])), ("hele_periode", 2, 1))
        discovery = seen[0]
        self.assertEqual(discovery["procedure"]["procedure_key"], codebook.DISCOVERY_PROCEDURE)
        signals = discovery["model_input"]["signalen"]
        # Alle zes relevante signalen in één aanroep, met kort alias, maand en bron.
        self.assertEqual(len(signals), 6)
        self.assertEqual(sorted(s["id"] for s in signals), [f"s{n}" for n in range(1, 7)])
        self.assertEqual(signals[0]["maand"], "2026-09")
        self.assertIn("samenvatting", signals[0])
        self.assertEqual(seen[1]["procedure"]["procedure_key"], signal_placement.PLACEMENT_PROCEDURE)

    def test_whole_period_uses_shorter_input_before_it_falls_back_to_groups(self):
        # Alleen titels passen binnen de invoergrens: de ontdekstap leest de hele periode dan met alleen titels.
        seen = []

        def recording(frozen):
            seen.append(frozen)
            return fake_baseline_model(frozen)

        def estimate(transport, frozen):
            if frozen["procedure"]["procedure_key"] != codebook.DISCOVERY_PROCEDURE:
                return 10
            return 99999 if any("samenvatting" in s for s in frozen["model_input"]["signalen"]) else 10
        with mock.patch.object(plaatsing, "estimated_input_tokens", side_effect=estimate):
            result = self.followed(recording).propose()
        discovery = [f for f in seen if f["procedure"]["procedure_key"] == codebook.DISCOVERY_PROCEDURE]
        # Te grote pogingen kosten geen aanroep: er is één echte ontdekaanroep, met alleen titels.
        self.assertEqual(len(discovery), 1)
        self.assertNotIn("samenvatting", discovery[0]["model_input"]["signalen"][0])
        self.assertEqual((result["route"], len(result["proposals"])), ("hele_periode", 1))


    def test_second_proposal_leaves_followed_signals_alone(self):
        service = self.followed()
        service.propose()
        first = service.overview()["proposals"]
        for proposal in first:
            service.validate(proposal["baseline_id"], {})
        again = service.propose()
        self.assertEqual(again["status"], "nothing_to_do")


if __name__ == "__main__":
    unittest.main()
