"""Richting van een ontwikkeling: gebeurtenissen gelezen tegen de kant van het pad. Geen database, geen model."""

from __future__ import annotations

import unittest
from datetime import date
from itertools import product

from src.radar_app.kaart_context import huidige_kaartenset, woordenlijst
from src.radar_app.ontwikkelingen.kern import kaart
from src.radar_app.ontwikkelingen.richting import deelopgave_overzicht, richting_label, richting_per_periode


def kaarten(**richtingen: list) -> dict:
    """Signaalkaarten met per kaart de richtingen van haar gebeurtenissen, als losse tekst of als brongebonden veld."""
    return {card_id: {"event_mentions": [{"direction": r} for r in lijst]} for card_id, lijst in richtingen.items()}


def punt(card_id: str, status: str = "akkoord", published_at: str | None = "2026-10-01", role: str = "supporting") -> dict:
    return {"signal_card_id": card_id, "placement_status": status, "published_at": published_at, "role": role}


class RichtingTest(unittest.TestCase):
    def test_een_stop_op_een_opbouwpad_remt_ook_als_het_signaal_de_ontwikkeling_steunt(self):
        # Meatable stopt: het signaal past bij de ontwikkeling (rol supporting), maar de beweging stopt.
        r = richting_per_periode([punt("meatable", role="supporting")], kaarten(meatable=["stop"]), None, "opbouw")
        self.assertEqual((r["versterkt"], r["remt"], r["label"]), (0, 1, "remt"))
        self.assertEqual((r["kant"], r["herkomst"]), ("opbouw", "gebeurtenis"))

    def test_een_stop_op_een_afbouwpad_versterkt(self):
        r = richting_per_periode([punt("fabriek")], kaarten(fabriek=[{"value": "stop"}]), None, "afbouw")
        self.assertEqual((r["versterkt"], r["remt"], r["label"]), (1, 0, "versterkt"))

    def test_zonder_kant_leest_de_tabel_als_de_kaart_zegt(self):
        tabel = kaart()["richting"]
        for kant in (None, "optimalisatie"):
            r = richting_per_periode([punt("a")], kaarten(a=["stop"]), None, kant)
            self.assertEqual(r["label"], tabel[tabel["zonder_kant"]]["stop"])

    def test_alleen_akkoord_in_de_periode_telt_per_gebeurtenis(self):
        cards = kaarten(nieuw=["growth", "start"], oud=["stop"], voorstel=["stop", "stop"], zonder_datum=["stop"])
        points = [punt("nieuw", published_at="2026-10-01"), punt("oud", published_at="2026-01-01"),
                  punt("voorstel", status="voorstel"), punt("zonder_datum", published_at=None)]
        r = richting_per_periode(points, cards, date(2026, 9, 15), "opbouw")
        self.assertEqual((r["versterkt"], r["remt"], r["onbekend"], r["totaal"], r["label"], r["since"]), (2, 0, 0, 2, "versterkt", "2026-09-15"))
        alles = richting_per_periode(points, cards, None, "opbouw")
        self.assertEqual((alles["versterkt"], alles["remt"], alles["totaal"]), (2, 2, 4))

    def test_gemengd_onder_de_meerderheid_van_de_kaart(self):
        meerderheid = kaart()["richting"]["meerderheid"]
        # Eén groei tegen één stop haalt bij iedere meerderheid boven de helft geen van beide kanten.
        self.assertGreater(meerderheid, 0.5)
        r = richting_per_periode([punt("a"), punt("b")], kaarten(a=["growth"], b=["stop"]), None, "opbouw")
        self.assertEqual(r["label"], "gemengd")
        # Genoeg groei om de meerderheid te halen: versterkt.
        groei = next(n for n in range(1, 100) if n / (n + 1) >= meerderheid)
        r = richting_per_periode([punt("a"), punt("b")], kaarten(a=["growth"] * groei, b=["stop"]), None, "opbouw")
        self.assertEqual(r["label"], "versterkt")
        r = richting_per_periode([punt("a"), punt("b")], kaarten(a=["growth"] * (groei - 1), b=["stop"]), None, "opbouw")
        self.assertEqual(r["label"], "gemengd" if groei > 1 else "versterkt")

    def test_alleen_onbekende_richting_is_onbekend_en_zonder_gebeurtenis_stil(self):
        cards = kaarten(a=["unknown", "not_applicable", {"value": "UNKNOWN"}, None])
        r = richting_per_periode([punt("a")], cards, None, "opbouw")
        self.assertEqual((r["onbekend"], r["totaal"], r["label"]), (4, 4, "onbekend"))
        self.assertEqual(richting_per_periode([punt("leeg")], {}, None, "opbouw")["label"], "stil")
        self.assertEqual(richting_per_periode([], {}, date(2026, 9, 15), "opbouw")["label"], "stil")

    def test_label_is_een_woord_van_de_kaart_of_stil(self):
        woorden = {w["id"] for w in woordenlijst(huidige_kaartenset(), "richting")} | {"stil"}
        meerderheid = kaart()["richting"]["meerderheid"]
        self.assertLessEqual({richting_label(v, r, meerderheid) for v, r in product(range(4), repeat=2)}, woorden)
        directions = ["start", "growth", "contraction", "stop", "delay", "blockage", "unknown", "not_applicable"]
        labels = {richting_per_periode([punt("a")], kaarten(a=lijst), None, kant)["label"]
                  for kant in ("opbouw", "afbouw", None) for n in range(3) for lijst in product(directions, repeat=n)}
        self.assertLessEqual(labels, woorden)

    def test_optelling_per_deelopgave_telt_op_en_volgt_de_kaart(self):
        deelopgaven = [{"id": "VT-EIWIT", "naam": "Eiwittransitie", "bak": "sociaal"}, {"id": "VT-BODEM", "naam": "Gezonde bodems", "bak": "ecologisch"}]
        ontwikkelingen = [
            {"baseline_id": "b1", "opgaven": [{"deelopgave": "VT-EIWIT"}], "counts": {"akkoord": 4}, "richting": {"versterkt": 3, "remt": 0, "onbekend": 1}},
            {"baseline_id": "b2", "opgaven": [{"deelopgave": "VT-EIWIT"}], "counts": {"akkoord": 2}, "richting": {"versterkt": 0, "remt": 2, "onbekend": 0}},
            {"baseline_id": "b3", "kern": None, "kern_voorstel": None, "counts": {"akkoord": 1}, "richting": {"versterkt": 0, "remt": 0, "onbekend": 1}},
            {"baseline_id": "b4", "kern": None, "kern_voorstel": {"deelopgave": "VT-BODEM"}, "counts": {"akkoord": 1}, "richting": {"versterkt": 0, "remt": 1, "onbekend": 0}},
        ]
        rijen = deelopgave_overzicht(ontwikkelingen, deelopgaven)
        self.assertEqual([r["id"] for r in rijen], ["VT-EIWIT", "VT-BODEM", "zonder_kern"])
        eiwit, bodem, zonder = rijen
        # 3 tegen 2 haalt de meerderheid niet: gemengd.
        self.assertEqual((eiwit["ontwikkelingen"], eiwit["signalen"], eiwit["versterkt"], eiwit["remt"], eiwit["onbekend"], eiwit["label"], eiwit["ontwikkeling_ids"]),
                         (2, 6, 3, 2, 1, "gemengd", ["b1", "b2"]))
        self.assertEqual((bodem["ontwikkelingen"], bodem["remt"], bodem["label"], bodem["ontwikkeling_ids"]), (1, 1, "remt", ["b4"]))
        self.assertEqual((zonder["ontwikkelingen"], zonder["label"], zonder["ontwikkeling_ids"]), (1, "onbekend", ["b3"]))
        leeg = deelopgave_overzicht([], deelopgaven)
        self.assertEqual([(r["id"], r["label"]) for r in leeg], [("VT-EIWIT", "stil"), ("VT-BODEM", "stil")])


if __name__ == "__main__":
    unittest.main()
