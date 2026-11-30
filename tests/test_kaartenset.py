"""De kaartenset is de ene ingang voor alle kaarten; de verwijzingen tussen de kaarten kloppen."""
import json
import unittest
from pathlib import Path, PurePosixPath

import yaml

from src.radar_app.kaart_context import kaartweergave
from src.radar_app.kaartenset import KAARTENSET_PATH, ROOT, controleer, load_kaartenset

DOMEINEN = ROOT / "kaarten" / "domeinen"
SJABLOON = "_sjabloon"


def _teksten(waarde):
    if isinstance(waarde, dict):
        return [t for v in waarde.values() for t in _teksten(v)]
    if isinstance(waarde, list):
        return [t for v in waarde for t in _teksten(v)]
    return [waarde] if isinstance(waarde, str) else []


KAARTSOORTEN = {".yaml", ".json"}  # wat de code laadt; uitleg in .md telt niet mee


def domeinbestanden() -> dict[str, set[str]]:
    """Per domeinmap de bestanden die het domein heeft: wat in de map staat en wat de kaartenset er noemt."""
    uit = {map_.name: {p.name for p in map_.iterdir() if p.suffix in KAARTSOORTEN} for map_ in DOMEINEN.iterdir() if map_.is_dir()}
    set_ = yaml.safe_load(KAARTENSET_PATH.read_text(encoding="utf-8"))
    for pad in _teksten({"kaarten": set_["kaarten"], "instellingen": set_["instellingen"]}):
        delen = PurePosixPath(pad).parts
        if delen[:2] == ("kaarten", "domeinen") and len(delen) > 3:
            uit.setdefault(delen[2], set()).add("/".join(delen[3:]))
    return uit


def _lees(pad: Path):
    tekst = pad.read_text(encoding="utf-8")
    return json.loads(tekst) if pad.suffix == ".json" else yaml.safe_load(tekst)


class DomeinsjabloonTest(unittest.TestCase):
    """Een nieuw domein begint met een kopie van kaarten/domeinen/_sjabloon/ en krijgt dan dezelfde bestanden als biotech."""

    def test_sjabloon_heeft_ieder_bestand_van_een_domein(self):
        bestanden = domeinbestanden()
        sjabloon = bestanden.pop(SJABLOON)
        self.assertIn("biotech", bestanden)
        for domein, eigen in bestanden.items():
            self.assertEqual(sorted(eigen - sjabloon), [], f"Het sjabloon mist bestanden die {domein} heeft of die de kaartenset voor {domein} noemt.")

    def test_kaartenset_noemt_alleen_bestaande_domeinbestanden(self):
        for domein, eigen in domeinbestanden().items():
            for naam in eigen:
                self.assertTrue((DOMEINEN / domein / naam).is_file(), f"De kaartenset noemt {domein}/{naam}, maar dat bestand ontbreekt.")

    def test_sjabloon_is_leesbaar_noemt_herkomst_en_geen_domein(self):
        domeinnamen = [map_.name.lower() for map_ in DOMEINEN.iterdir() if map_.is_dir() and map_.name != SJABLOON]
        for pad in sorted((DOMEINEN / SJABLOON).iterdir()):
            tekst = pad.read_text(encoding="utf-8").lower()
            self.assertEqual([d for d in domeinnamen if d in tekst], [], f"{pad.name} bevat inhoud van een bestaand domein.")
            if pad.suffix in {".yaml", ".json"}:
                self.assertIn("herkomst", json.dumps(_lees(pad), default=str), f"{pad.name} heeft geen veld herkomst.")


class KaartensetTest(unittest.TestCase):
    def test_set_laadt_alle_kaarten(self):
        kaarten = load_kaartenset()
        self.assertEqual(len(kaarten.opgaven()), 20)
        self.assertIn("biotech", kaarten.lenzen)
        self.assertTrue(kaarten.knelpunten())
        self.assertTrue(kaarten.instrumenten())
        self.assertTrue(KAARTENSET_PATH.is_file())

    def test_verwijzingen_kloppen(self):
        self.assertEqual(controleer(load_kaartenset(streng=False)), [])

    def test_beleidsankers_hebben_letterlijke_kernpunten(self):
        ankers = load_kaartenset().beleidsankers["ankers"]
        self.assertEqual([a["id"] for a in ankers], ["wennink", "visie", "agenda", "eu"])
        for anker in ankers:
            self.assertTrue(anker["url"].startswith("https://"))
            for punt in anker["kernpunten"]:
                self.assertTrue(punt["passage"] and punt["kop"])
                # Een pdf heeft een pagina; een webpagina (alleen met eigen bron_url) niet.
                self.assertTrue(isinstance(punt["pagina"], int) or punt.get("bron_url", "").startswith("https://"))

    def test_onbekende_opgave_in_beleidsanker_wordt_gemeld(self):
        kaarten = load_kaartenset(streng=False)
        kaarten.beleidsankers["ankers"][0]["kernpunten"][0]["opgaven"] = ["XX-99"]
        self.assertTrue(any("XX-99" in f for f in controleer(kaarten)))

    def test_onbekende_stand_van_een_eu_regel_wordt_gemeld(self):
        kaarten = load_kaartenset(streng=False)
        punt = next(p for a in kaarten.beleidsankers["ankers"] for p in a["kernpunten"] if "regel" in p)
        punt["regel"]["stand"] = "bijna_klaar"
        self.assertTrue(any("bijna_klaar" in f for f in controleer(kaarten)))

    def test_beleidspagina_met_onbekende_rol_stand_of_voorwaarde_wordt_gemeld(self):
        kaarten = load_kaartenset(streng=False)
        pagina = kaarten.beleidsankers["beleidspagina"]
        ankers = kaarten.beleidsankers["ankers"]
        ankers[0]["rol"] = "wens"
        next(p for a in ankers for p in a["kernpunten"] if "regel" in p)["rol"] = "plan"
        del pagina["regelstanden"]["akkoord"]
        pagina["oordeel_regels"].insert(0, {"oordeel": "misschien", "als": {"markt": ["vliegt"]}})
        pagina["indeling"]["geen"]["id"] = "KG2"
        fouten = controleer(kaarten)
        for woord in ("onbekende rol wens", "rol plan kan niet", "regelstanden", "onbekend oordeel misschien", "vliegt", "geen knelpunt-id"):
            self.assertTrue(any(woord in f for f in fouten), (woord, fouten))

    def test_oordeeltabel_eindigt_met_een_regel_zonder_voorwaarde(self):
        kaarten = load_kaartenset(streng=False)
        kaarten.beleidsankers["beleidspagina"]["oordeel_regels"].pop()
        self.assertTrue(any("zonder voorwaarde" in f for f in controleer(kaarten)))

    def test_onbekende_transitieverwijzing_wordt_gemeld(self):
        kaarten = load_kaartenset(streng=False)
        kaarten.knelpuntenkaart["knelpunten"][0]["transitie"] = ["CON-02"]
        kaarten.instrumentenkaart["instrumenten"][0]["transitie"] = ["BIO-M01"]
        fouten = controleer(kaarten)
        self.assertTrue(any("CON-02" in f for f in fouten))
        self.assertTrue(any("BIO-M01" in f for f in fouten))

    def test_innovatie_in_een_lens_met_onbekend_type_dubbel_id_of_onbekende_opgave_wordt_gemeld(self):
        kaarten = load_kaartenset(streng=False)
        lens = kaarten.lenzen["biotech"]
        lens["innovaties"][0]["type"] = "onbekend"
        lens["innovaties"][1]["opgaven"] = ["XX-99"]
        lens["innovaties"].append({"id": lens["technologieen"][0]["id"], "type": lens["innovaties"][2]["type"], "opgaven": []})
        fouten = controleer(kaarten)
        self.assertTrue(any("onbekend innovatietype onbekend" in f for f in fouten), fouten)
        self.assertTrue(any("XX-99" in f for f in fouten), fouten)
        self.assertTrue(any(f"innovatie-id {lens['technologieen'][0]['id']} komt dubbel voor" in f for f in fouten), fouten)

    def test_fout_wordt_gemeld(self):
        kaarten = load_kaartenset(streng=False)
        kaarten.instrumentindex["instrumenten"] = kaarten.instrumentindex["instrumenten"][1:]
        self.assertTrue(controleer(kaarten))

    def test_ontwikkelkaart_eindigt_het_oordeel_met_een_regel_zonder_voorwaarde(self):
        beweging = load_kaartenset().ontwikkelkaart["beweging"]
        laatste = beweging["regels"][-1]
        self.assertFalse(laatste.get("alle") or laatste.get("een_van"))
        self.assertEqual({h["id"] for h in beweging["haakjes"]},
                         {"richting", "fase_stap", "tempo", "realisatie", "bewijspunten", "laatste_signaal"})

    def test_regel_met_onbekende_haak_in_de_ontwikkelkaart_wordt_gemeld(self):
        kaarten = load_kaartenset(streng=False)
        kaarten.ontwikkelkaart["beweging"]["regels"].insert(0, {"oordeel": "remt", "alle": {"snelheid": "remt"}})
        kaarten.ontwikkelkaart["beweging"]["regels"].append({"oordeel": "zweeft"})
        fouten = controleer(kaarten)
        self.assertTrue(any("snelheid" in f for f in fouten))
        self.assertTrue(any("zweeft" in f for f in fouten))
        self.assertTrue(any("laatste regel" in f for f in fouten))
        self.assertTrue(any("zonder uitleg" in f for f in fouten))

    def test_weergave_bevat_de_set(self):
        data = kaartweergave()
        kaarten = load_kaartenset()
        self.assertEqual(data["lens"]["technologieen"], next(iter(kaarten.lenzen.values()))["technologieen"])
        self.assertEqual(data["kaart"]["peildatum"], str(kaarten.transitiekaart["peildatum"]))
        self.assertEqual(data["kaart"]["kaartversie"], kaarten.transitiekaart["kaartversie"])
        self.assertEqual([i["id"] for i in data["instrumentindex"]["instrumenten"]], [i["id"] for i in kaarten.instrumentindex["instrumenten"]])
        self.assertEqual({i["id"] for i in data["instrumenten"]}, set(kaarten.instrumenten()))

    def test_inhoud_bepaalt_de_identiteit_van_een_ontwikkeling(self):
        data = kaartweergave()
        kaart = load_kaartenset().transitiekaart
        identiteit = kaart["begrippen"]["ontwikkeling"]["identiteit"]
        self.assertEqual(identiteit["herkomst"], "voorstel")
        self.assertIn("labelt een ontwikkeling achteraf", identiteit["tekst"])
        self.assertEqual(data["kaart"]["begrippen"]["ontwikkeling"]["identiteit"], identiteit)
        bestaand = kaart["toets"]["bestaand"]
        self.assertEqual(bestaand["herkomst"], "voorstel")
        self.assertEqual(data["kaart"]["toets"]["bestaand"], bestaand)
        self.assertIn("{titel}", bestaand["optie"])
        plaatsing = kaart["toets"]["plaatsing"]["ontwikkeling"]
        self.assertIn("tegenspreekt (stop, faillissement, verkoop, uitstel, krimp) hoort bij dezelfde ontwikkeling", plaatsing["vraag"])
        self.assertIn("ook niet in de tegengestelde richting", plaatsing["geen_keuze"][0]["tekst"])
        anker = kaart["toets"]["plaatsing"]["anker"]
        self.assertIn("tegendeel", anker["vraag"])
        self.assertIn("stopt, mislukt", anker["ja_als"])
        self.assertIn("andere toepassing is niet genoeg", plaatsing["vraag"])

    def test_opgaven_van_een_ontwikkeling_staan_als_voorstel_in_de_kaart(self):
        data = kaartweergave()
        kaart = load_kaartenset().transitiekaart
        self.assertEqual((kaart["toets"]["opgaven"]["herkomst"], kaart["begrippen"]["ontwikkeling"]["opgaven"]["herkomst"]), ("voorstel", "voorstel"))
        self.assertEqual(data["kaart"]["toets"]["opgaven"], kaart["toets"]["opgaven"])
        self.assertNotIn("deelopgave", kaart["toets"])

    def test_fasevraag_volgt_de_fasen_van_de_x_curve(self):
        kaart = load_kaartenset().transitiekaart
        fasevraag = kaart["toets"]["triage"]["fasevraag"]
        self.assertEqual([o["id"] for o in fasevraag["opties"]], kaart["fasen"]["opbouw"] + kaart["fasen"]["afbouw"] + ["niet_te_zeggen"])
        self.assertTrue(all(o["herkomst"] == "voorstel" and o["tekst"] for o in fasevraag["opties"]))

    def test_innovatievraag_kiest_uit_de_technologieen_en_de_innovaties_van_de_lens(self):
        from src.radar_app.signal_triage import POORT_VRAGEN
        ks = load_kaartenset()
        ids = [t["id"] for lens in ks.lenzen.values() for t in lens["technologieen"]] + [i["id"] for lens in ks.lenzen.values() for i in lens["innovaties"]]
        self.assertEqual(list(POORT_VRAGEN["innovatie"]["criteria"]), ids + ["nieuw", "geen"])
        self.assertEqual(list(POORT_VRAGEN["innovatie_type"]["criteria"]), [t["id"] for t in ks.transitiekaart["innovatietypen"]] + ["geen"])
        self.assertTrue(all(isinstance(t["naam"], str) and all(v is not None for v in t.values()) for lens in ks.lenzen.values() for t in lens["technologieen"]),
                        "een naam met een komma staat tussen aanhalingstekens")
        self.assertEqual((POORT_VRAGEN["innovatie"]["type"], POORT_VRAGEN["soort"]["type"]), ("choice", "choice"))

    def test_knelpuntsoort_volgt_de_soorten_knelpunt_van_de_kaart(self):
        data = kaartweergave()
        kaart = load_kaartenset().transitiekaart
        knelpuntsoort = kaart["toets"]["plaatsing"]["knelpuntsoort"]
        self.assertEqual([o["id"] for o in knelpuntsoort["opties"]], [s["id"] for s in kaart["knelpunt"]["soorten"]] + ["geen"])
        self.assertTrue(all(o["herkomst"] == "voorstel" and o["tekst"] for o in knelpuntsoort["opties"]))
        self.assertEqual(data["kaart"]["toets"]["plaatsing"]["knelpuntsoort"], knelpuntsoort)
        self.assertTrue(any("terugkerend knelpunt" in regel for regel in kaart["knelpunt"]["regels"]))


if __name__ == "__main__":
    unittest.main()
