import hashlib
import unittest
from datetime import date

from src.radar_app import briefing_beleid
from src.radar_app.briefing_keuze import Periode, selectie
from src.radar_app.briefing_lab import opdracht
from src.radar_app.kaartenset import KaartensetError

PER = Periode(date(2026, 10, 1), date(2026, 10, 31))


def eigen(i):
    """Eigen woorden per signaal, zodat de regel voor hetzelfde nieuws (`ontdubbelen`) ze niet bundelt."""
    code = hashlib.sha512(i.encode()).hexdigest()
    return " ".join(code[n:n + 8] for n in range(0, len(code), 8))


def rij(i, datum="2026-10-10", scope="europa", soort="regulatory", uitkomst="haakt_aan"):
    return {"signal_card_id": i, "title": f"Signaal {i}", "publisher": "q.eu", "published_at": datum, "summary": f"Over {i}. {eigen(i)}",
            "region": {"scope": scope}, "events": [{"type": soort, "change": "x", "status": "announced"}], "triage": {"outcome": uitkomst}}


def jev(kansen):
    """Een Jev die per vraag de kans uit `kansen` geeft, in de volgorde van de vragen."""
    vragen = []

    def transport(frozen):
        vragen.append(frozen["request"])
        return {"answers": {k: {"type": "noul", "noul": kansen[n]} for n, k in enumerate(frozen["request"]["questions"])},
                "usage": {"input_tokens": 1000}, "model": "jev-test"}
    return transport, vragen


class Budget:
    def reserve_model_budget(self, amount):
        pass

    def settle_model_budget(self, *args, **kwargs):
        pass


class RegelsTest(unittest.TestCase):
    def setUp(self):
        self.kaart = opdracht()

    def test_de_kaart_geeft_de_regels(self):
        r = briefing_beleid.regels(self.kaart)
        self.assertEqual((r["gebeurtenis"], r["regio"]), (["regulatory"], ["nl", "europa"]))
        self.assertLessEqual(r["getoond"], r["kandidaten"])

    def test_foute_regels_stoppen(self):
        goed = self.kaart["beleid_periode"]
        for fout in ({"getoond": 0}, {"getoond": goed["kandidaten"] + 1}, {"drempel": 0}, {"drempel": 1.5}, {"drempel": True},
                     {"regio": ["mars"]}, {"gebeurtenis": []}):
            with self.subTest(fout=fout), self.assertRaises(KaartensetError):
                briefing_beleid.regels({**self.kaart, "beleid_periode": {**goed, **fout}})

    def test_de_vraag_voor_jev_staat_in_de_transitiekaart(self):
        self.assertTrue(briefing_beleid.tekst()["vraag"])


class KandidatenTest(unittest.TestCase):
    def setUp(self):
        self.kaart = opdracht()
        self.r, self.sel = briefing_beleid.regels(self.kaart), selectie(self.kaart)

    def test_alleen_relevante_regelgevende_signalen_uit_de_periode(self):
        rijen = [rij("a"), rij("oud", datum="2026-09-01"), rij("buiten", uitkomst="gefilterd"), rij("geld", soort="funding")]
        self.assertEqual([s["signal_card_id"] for s in briefing_beleid.regelgevend(rijen, PER, self.r)], ["a"])

    def test_eerst_nederland_dan_europa_dan_de_rest_binnen_een_regio_het_nieuwste(self):
        rijen = [rij("wereld", datum="2026-10-30", scope="wereld"), rij("eu-oud", datum="2026-10-02"), rij("eu-nieuw", datum="2026-10-20"),
                 rij("nl", datum="2026-10-05", scope="nl")]
        uit = briefing_beleid.kandidaten(rijen, self.sel, self.r)
        self.assertEqual([s["signal_card_id"] for s in uit], ["nl", "eu-nieuw", "eu-oud", "wereld"])

    def test_een_gebeurtenis_telt_een_keer_en_de_lijst_heeft_een_grens(self):
        soort = self.sel["samenvoegen"][0]
        uit = briefing_beleid.kandidaten([rij("a", datum="2026-10-03"), rij("b", datum="2026-10-04")], self.sel, self.r, [("a", "b", soort)])
        self.assertEqual([s["signal_card_id"] for s in uit], ["b"])
        veel = [rij(f"s{n}", datum=f"2026-10-{n + 1:02d}") for n in range(self.r["kandidaten"] + 3)]
        self.assertEqual(len(briefing_beleid.kandidaten(veel, self.sel, self.r)), self.r["kandidaten"])


class ToetsTest(unittest.TestCase):
    def setUp(self):
        self.r = briefing_beleid.regels(opdracht())

    def test_een_jev_aanroep_met_een_vraag_per_signaal_en_de_kansen_per_signaal(self):
        transport, vragen = jev([0.9, 0.2])
        uit = briefing_beleid.toets(transport, Budget(), [rij("a"), rij("b")])
        self.assertEqual(len(vragen), 1)
        self.assertEqual(list(vragen[0]["questions"]), ["beleid_1", "beleid_2"])
        self.assertIn("Signaal a", vragen[0]["questions"]["beleid_1"]["instructions"])
        self.assertEqual([s["id"] for s in vragen[0]["state"]["signalen"]], ["a", "b"])
        self.assertEqual((uit["kansen"], uit["model"]), ({"a": 0.9, "b": 0.2}, "jev-test"))

    def test_de_briefing_houdt_wat_vanaf_de_drempel_beleid_is_hoogstens_getoond(self):
        signalen = [rij(f"s{n}") for n in range(self.r["getoond"] + 2)]
        kansen = {s["signal_card_id"]: 0.95 for s in signalen} | {"s0": self.r["drempel"] - 0.01, "s1": None}
        uit = briefing_beleid.gehouden(signalen, kansen, self.r)
        self.assertEqual([s["signal_card_id"] for s in uit], [f"s{n}" for n in range(2, 2 + self.r["getoond"])])


if __name__ == "__main__":
    unittest.main()
