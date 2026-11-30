"""Summary, profiel onder de radar: de bijlage kiest streng Nederlandse innovaties die de radar nog niet kent. Code, geen model."""

from __future__ import annotations

import copy
import unittest
from datetime import date

from src.radar_app.briefing_bijlage import Radar, kies_bijlage, profiel
from src.radar_app.briefing_keuze import Periode
from src.radar_app.briefing_lab import opdracht
from src.radar_app.kaartenset import KaartensetError

from fakes import poort

PERIODE = Periode(date(2026, 10, 6), date(2026, 11, 4))
OPGAVEN = {"LV-01": "Duurzame landbouw", "LV-04": "Verduurzamen tuinbouw"}
DEEL = {"VT-EIWIT": {"naam": "Eiwittransitie", "opgave": "LV-01", "betekenis": "Minder dierlijk eiwit. Tweede zin."},
        "VT-TEELT": {"naam": "Teelt", "opgave": "LV-04", "betekenis": "Duurzame teelt."}}
TECH = {"TF-07": "Precisiefermentatie", "TF-15": "Zeldzame suikers", "TF-09": "Reststromen"}


def rij(card_id, datum, tech, deel="VT-EIWIT", scope="nl", outcome="haakt_aan"):
    return {"signal_card_id": card_id, "title": f"Titel {card_id}", "summary": f"Samenvatting {card_id}", "url": f"https://x/{card_id}",
            "publisher": "a.nl", "published_at": datum, "region": {"scope": scope},
            "triage": {"outcome": outcome, "matched_ids": [deel], "poort": poort(tech)}}


def kaart(bedrijf, rol="producer", soort="launch", nl=True):
    org = {"original_name": bedrijf, "role": rol, "dutch_involvement": {"value": "ja" if nl else "nee"}}
    return {"event_mentions": [{"event_type": "other", "organizations": []}, {"event_type": soort, "organizations": [org]}]}


RIJEN = [
    rij("suiker", "2026-10-20", ["TF-15"]),                      # nieuwe technologie voor de opgave
    rij("ferment", "2026-11-02", ["TF-07"]),                     # technologie met ontwikkeling
    rij("start", "2026-10-28", ["TF-07"]),                       # startup met investering
    rij("zelfde", "2026-10-30", ["TF-07"]),                      # hetzelfde bedrijf als ferment
    rij("geplaatst", "2026-11-03", ["TF-07"]),                   # al in een ontwikkeling, het bedrijf kwam er eerder voor
    rij("nieuwkomer", "2026-11-01", ["TF-07"]),                  # al in een ontwikkeling, maar een nieuw bedrijf daar
    rij("kaarttech", "2026-10-26", []),                          # technologie alleen in de signaalkaart
    rij("partner", "2026-10-29", ["TF-07"]),                     # partnerschap op afstand telt niet
    rij("klant", "2026-10-29", ["TF-07"]),                       # afnemer bij een lancering is geen vernieuwer
    rij("buitenlands", "2026-10-29", ["TF-07"]),                 # het bedrijf is niet Nederlands
    rij("oud", "2026-08-01", ["TF-15"]),                         # buiten de periode
    rij("wereld", "2026-10-21", ["TF-15"], scope="wereld"),      # niet Nederlands
    rij("zonder", "2026-10-22", []),                             # geen technologie
    rij("teelt", "2026-10-23", ["TF-09"], deel="VT-TEELT"),      # andere opgave
    rij("ruis", "2026-10-24", ["TF-15"], outcome="gefilterd"),   # haakt niet aan
]
CARDS = {"suiker": {**kaart("Fooditive"), "summary": {"value": "Hele samenvatting uit de kaart."}}, "ferment": kaart("Vivici", soort="production"),
         "start": kaart("Those Vegan Cowboys", rol="recipient", soort="financing"), "zelfde": kaart("vivici"), "geplaatst": kaart("Revyve"),
         "nieuwkomer": kaart("HenArt"), "kaarttech": {**kaart("ECOFERM", rol="partner", soort="research"),
                                                      "subjects": [{"kind": "technology", "value": {"value": "Continue precisiefermentatie"}}]},
         "partner": kaart("Cosun", rol="investor", soort="partnership"), "klant": kaart("Hoogwegt", rol="recipient"),
         "buitenlands": kaart("Oobli", nl=False), "oud": kaart("Oud"), "wereld": kaart("Ander"), "zonder": kaart("Zonder"),
         "teelt": kaart("BioBTX", rol="owner", soort="research"), "ruis": kaart("Ruis")}
PLEK = {"titel": "Diervrije zuivel", "signalen": ["oud-revyve", "geplaatst", "nieuwkomer"]}
TEKSTEN = {"oud-revyve": ("2026-09-01", "revyve lanceert gist")}
RADAR = Radar(RIJEN, CARDS, {"LV-01": {"TF-07"}}, {"geplaatst": [PLEK], "nieuwkomer": [PLEK]}, TEKSTEN,
              {"TF-07": ["precisiefermentatie"]}, DEEL, OPGAVEN, TECH)


class BijlageTest(unittest.TestCase):
    def setUp(self):
        self.kaart = opdracht()
        self.p = profiel(self.kaart)

    def kies(self, opgave="LV-01", p=None):
        return kies_bijlage(RADAR, p or self.p, PERIODE, opgave)

    def test_kiest_alleen_nederlandse_vernieuwers_die_de_radar_niet_kent(self):
        uit = self.kies()
        self.assertEqual([o["sleutel"] for o in uit["onderwerpen"]], ["suiker", "ferment", "start", "kaarttech", "nieuwkomer"])
        self.assertEqual(uit["counts"], {"kandidaten": 6, "gekozen": 5})

    def test_technologie_uit_de_signaalkaart_en_nieuw_bedrijf_in_een_ontwikkeling(self):
        uit = {o["sleutel"]: o for o in self.kies()["onderwerpen"]}
        self.assertEqual(uit["kaarttech"]["technologie"], [{"id": "TF-07", "naam": "Precisiefermentatie"}])
        self.assertEqual(uit["nieuwkomer"]["ontwikkeling"], "Diervrije zuivel")
        self.assertTrue(uit["nieuwkomer"]["relevantie"].endswith("Nieuw bedrijf in de ontwikkeling Diervrije zuivel."))

    def test_soort_en_relevantie_voor_de_opgave(self):
        suiker, ferment, start = self.kies()["onderwerpen"][:3]
        soorten = self.p["gebeurtenissen"]
        self.assertEqual((suiker["soort"], ferment["soort"], start["soort"]),
                         (soorten["launch"]["label"], soorten["production"]["label"], soorten["financing"]["label"]))
        self.assertEqual(suiker["relevantie"], "Eiwittransitie (Duurzame landbouw). Minder dierlijk eiwit. "
                                               "De radar volgt hier nog geen ontwikkeling over Zeldzame suikers.")
        self.assertEqual(ferment["relevantie"], "Eiwittransitie (Duurzame landbouw). Minder dierlijk eiwit.")
        self.assertEqual((suiker["bedrijven"], suiker["summary"], ferment["summary"]),
                         (["Fooditive"], "Hele samenvatting uit de kaart.", "Samenvatting ferment"))

    def test_zonder_opgave_doen_alle_opgaven_mee(self):
        uit = self.kies(opgave=None)
        self.assertEqual([o["sleutel"] for o in uit["onderwerpen"]], ["teelt", "suiker", "ferment", "start", "kaarttech"])
        self.assertEqual(uit["onderwerpen"][0]["opgave"]["naam"], "Verduurzamen tuinbouw")

    def test_aantal_begrenst(self):
        self.assertEqual(len(self.kies(p={**self.p, "aantal": 2})["onderwerpen"]), 2)

    def test_profiel_weigert_een_onbekende_volgorde_of_een_ontbrekende_tekst(self):
        for veld, waarde in (("volgorde", ["prijs"]), ("aantal", 0), ("gebeurtenissen", {"launch": {"label": "x", "rollen": []}}),
                             ("relevantie", {"kop": "x"}), ("knop", None)):
            kaart = copy.deepcopy(self.kaart)
            kaart["profielen"]["onder_de_radar"][veld] = waarde
            with self.assertRaises(KaartensetError):
                profiel(kaart)


if __name__ == "__main__":
    unittest.main()
