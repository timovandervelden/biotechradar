"""Hetzelfde nieuws uit meer bronnen: één hoofdsignaal, de andere bronnen eronder. Voorbeelden uit de feed van oktober 2026."""

from __future__ import annotations

import unittest

from src.radar_app.ontdubbelen import group_signals, signal_relations


def sig(card_id, title, publisher, datum, summary="", bron="model"):
    return {"signal_card_id": card_id, "title": title, "summary": summary, "publisher": publisher, "published_at": datum,
            "triage": {"source": bron}}


BETTER_DAIRY = [
    sig("bd1", "Better Dairy: Better Dairy heeft een zelfbevestigde GRAS-status voor lactopontin aangekondigd.", "foodnavigator.com", "2026-10-20"),
    sig("bd2", "Better Dairy: Better Dairy heeft zelf-bevestigde GRAS-status voor lactopontine behaald en richt zich op de Amerikaanse markt.",
        "foodbusinessnews.net", "2026-10-20"),
    sig("bd3", "Better Dairy: Better Dairy heeft in de VS de zelfbevestigde GRAS-status gekregen voor lactopontine.", "cultivated-x.com", "2026-10-19"),
    sig("bd4", "Better Dairy: Better Dairy heeft in de VS de zelfbevestigde GRAS-status gekregen voor lactopontine.", "vegconomist.com", "2026-10-19"),
]


class ZelfdeNieuwsTest(unittest.TestCase):
    def test_hetzelfde_nieuws_uit_vier_bronnen_is_een_regel(self):
        bundels = group_signals(BETTER_DAIRY, signal_relations(BETTER_DAIRY, []))
        self.assertEqual(len(bundels), 1)
        self.assertEqual({r["relation"] for r in bundels[0]["related"]}, {"zelfde_nieuws"})

    def test_ander_nieuws_over_hetzelfde_bedrijf_blijft_apart(self):
        signalen = [sig("bm1", "Believer Meats: opent gesprekken met mogelijke kopers voor zijn technologieportfolio", "vegconomist.com", "2026-06-23"),
                    sig("bm2", "Believer Meats trustee sets August 5 deadline for cultivated meat IP auction", "agfundernews.com", "2026-07-20")]
        self.assertEqual(signal_relations(signalen, []), {})

    def test_ver_uit_elkaar_in_de_tijd_is_geen_zelfde_nieuws(self):
        later = {**BETTER_DAIRY[0], "signal_card_id": "bd-later", "published_at": "2026-11-20"}
        self.assertNotIn(frozenset(("bd1", "bd-later")), signal_relations([BETTER_DAIRY[0], later], []))

    def test_hoofdsignaal_is_het_menselijk_oordeel_en_anders_de_eerste_publicatie(self):
        relaties = signal_relations(BETTER_DAIRY, [])
        hoofd = lambda s: (s["triage"]["source"] != "mens", s["published_at"], s["signal_card_id"])
        self.assertEqual(group_signals(BETTER_DAIRY, relaties, hoofd=hoofd)[0]["signal_card_id"], "bd3")
        met_mens = [*BETTER_DAIRY[:1], {**BETTER_DAIRY[1], "triage": {"source": "mens"}}, *BETTER_DAIRY[2:]]
        self.assertEqual(group_signals(met_mens, relaties, hoofd=hoofd)[0]["signal_card_id"], "bd2")

    def test_de_bundel_staat_op_de_plek_van_het_eerste_lid(self):
        los = sig("los", "Solar Foods wordt lid van het Deep Space Food Consortium", "greenqueen.com.hk", "2026-10-21")
        rijen = [los, *BETTER_DAIRY]
        bundels = group_signals(rijen, signal_relations(rijen, []))
        self.assertEqual([b["signal_card_id"] for b in bundels], ["los", "bd1"])


if __name__ == "__main__":
    unittest.main()
