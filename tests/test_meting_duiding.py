"""Rapport van de proef: labels lezen uit het labelblad en maten uitrekenen."""

from __future__ import annotations

import random
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts import maak_labelblad_duiding as labelblad
from scripts import rapport_duiding
from tests.test_labelblad_duiding import pool


def filled_labelblad(directory: Path) -> tuple[Path, list[str]]:
    """Een labelblad zoals een specialist het invult: opgaven, knelpunten en instrumenten per signaal."""
    chosen = labelblad.select(pool(), random.Random(4))[:3]
    sheets = labelblad.build_sheets(chosen)
    rows = sheets[1]["rows"]
    header = rows[0]
    column = {name: index for index, name in enumerate(header)}
    con = {name.split()[0]: index for name, index in column.items() if name.startswith("CON-")}
    bottlenecks = next(i for n, i in column.items() if n.startswith("Knelpunten"))
    instruments = next(i for n, i in column.items() if n.startswith("Instrumenten"))
    fills = [
        ({"CON-02": "ja", "CON-03": "twijfel"}, "KG2, KO3", "RVO-WBSO"),
        ({}, "geen", "geen"),
        ({"CON-01": "ja"}, "", "niet te beoordelen"),
    ]
    for row, (tasks, knelpunten, instrumenten) in zip(rows[1:], fills):
        for code, index in con.items():
            row[index] = tasks.get(code, "nee")
        row[bottlenecks], row[instruments] = knelpunten, instrumenten
    path = directory / "labelblad.xlsx"
    labelblad.write_xlsx(path, sheets)
    return path, [row[-2] for row in rows[1:]]


class LabelReadingTests(unittest.TestCase):
    def test_labels_from_the_generated_sheet(self):
        with tempfile.TemporaryDirectory() as directory:
            path, ids = filled_labelblad(Path(directory))
            labels = rapport_duiding.read_labels(path)
        first, second, third = (labels[card_id] for card_id in ids)
        self.assertEqual(first["transitie"], {"CON-02"})
        self.assertEqual(first["transitie_twijfel"], {"CON-03"})
        self.assertEqual(first["knelpunten"], {"KG2", "KO3"})
        self.assertEqual(first["instrumenten"], {"RVO-WBSO"})
        self.assertEqual((second["transitie"], second["knelpunten"], second["instrumenten"]), (set(), set(), set()))
        self.assertIsNone(third["knelpunten"])      # leeg: niet gelabeld
        self.assertIsNone(third["instrumenten"])    # niet te beoordelen

    def test_shared_strings_as_excel_saves_them(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "excel.xlsx"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                                 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                                 '<sheet name="Labels" sheetId="1" r:id="rId1"/></sheets></workbook>')
                archive.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                 '<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>')
                archive.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                                 '<si><t>Nr</t></si><si><t>ja</t></si></sst>')
                archive.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                                 '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
                                 '<row r="2"><c r="A2"><v>7</v></c></row></sheetData></worksheet>')
            rows = rapport_duiding.read_sheet(path, "Labels")
        self.assertEqual(rows, [["Nr", "", "ja"], ["7"]])


def record(card_id, lens, variant, refs, repeat=1, passages=True, supported=None, chosen=None, jev=None):
    links = [{"ref": ref, "passages": ["p1"] if passages else [], "zonder_passage": not passages,
              **({"gedragen": supported} if supported is not None else {})} for ref in refs]
    result = {"answers": [{"question_id": "t1", "links": links}]}
    if chosen is not None:
        result["jev"] = {"opties": [{"id": ref, "gekozen": True} for ref in chosen]}
    if jev is not None:
        result["jev"] = jev
    return {"signal_card_id": card_id, "lens": lens, "variant": variant, "herhaling": repeat, "status": "geslaagd",
            "resultaat": result, "kosten_eur": "0.001", "duur_s": 2.0}


class MetricTests(unittest.TestCase):
    def test_signal_is_the_unit_and_repeats_vote(self):
        labels = {"s1": {"transitie": {"CON-02", "CON-03"}}, "s2": {"transitie": set()}, "s3": {"transitie": None}}
        records = [
            record("s1", "transitie", "B", ["CON-02", "CON-05"], chosen=["CON-02", "CON-03"]),
            record("s1", "transitie", "B", ["CON-02"], repeat=2, chosen=["CON-02"]),
            record("s2", "transitie", "B", []),
            record("s3", "transitie", "B", ["CON-01"]),
            record("s1", "transitie", "A2", ["CON-02", "CON-03", "CON-06"], passages=False),
            record("s2", "transitie", "A2", ["CON-01"], passages=False),
        ]
        table = rapport_duiding.metrics(records, labels)
        b, a2 = table[("B", "transitie")], table[("A2", "transitie")]
        # CON-05 staat in 1 van de 2 herhalingen: geen meerderheid, dus niet genoemd en niet vals.
        self.assertEqual((b["runs"], b["signalen"]), (4, 2))
        self.assertAlmostEqual(b["recall"], 1 / 2)
        self.assertAlmostEqual(b["precisie"], 1.0)
        self.assertAlmostEqual(b["valse_per_signaal"], 0.0)
        self.assertEqual(b["negatief_met_koppeling"], "0/1")
        self.assertAlmostEqual(b["jev_recall"], 1 / 2)
        self.assertAlmostEqual(b["stabiliteit"], 0.5)
        self.assertAlmostEqual(a2["valse_per_signaal"], 1.0)
        self.assertEqual(a2["negatief_met_koppeling"], "1/1")
        self.assertEqual(a2["zonder_passage"], 1.0)
        text = rapport_duiding.report(table, records)
        self.assertIn("| B | 4 | 2 | 50% (9–91%) | 100% (21–100%) |", text)
        self.assertIn("minder valse koppelingen dan A': ja", text)

    def test_doubt_counts_neither_as_missed_nor_as_false(self):
        labels = {"s1": {"transitie": {"CON-02"}, "transitie_twijfel": {"CON-03"}}}
        table = rapport_duiding.metrics([record("s1", "transitie", "B", ["CON-02", "CON-03"])], labels)
        self.assertEqual((table[("B", "transitie")]["precisie"], table[("B", "transitie")]["valse_per_signaal"]), (1.0, 0.0))

    def test_instrument_codes_of_card_v2_count_as_the_label_codes(self):
        self.assertEqual([rapport_duiding.canonical(code) for code in ("INST-WBSO", "INST-NGF-BBC", "RVO-WBSO", "GEEN")],
                         ["RVO-WBSO", "NGF-BBC", "RVO-WBSO", "GEEN"])
        table = rapport_duiding.metrics([record("s1", "instrumenten", "A", ["INST-WBSO", "GEEN"])], {"s1": {"instrumenten": {"RVO-WBSO"}}})
        self.assertEqual((table[("A", "instrumenten")]["recall"], table[("A", "instrumenten")]["precisie"]), (1.0, 1.0))

    def test_wilson_interval(self):
        low, high = rapport_duiding.wilson(27, 30)
        self.assertEqual((round(low, 2), round(high, 2)), (0.74, 0.97))
        self.assertIsNone(rapport_duiding.wilson(0, 0))

    def test_where_correct_options_are_lost(self):
        jev = {"drempels": {"kandidaat": 0.25},
               "opties": [{"id": "RVO-WBSO", "kans": 0.9, "gekozen": True, "bewijskracht": "middel"},
                          {"id": "RVO-MIT-RD", "kans": 0.1, "gekozen": False},
                          {"id": "NGF-BBC", "kans": 0.6, "gekozen": False},
                          {"id": "RVO-PPS-INNOVATIE", "kans": 0.8, "gekozen": True, "bewijskracht": "sterk"},
                          {"id": "NGF-CPNL", "kans": 0.7, "gekozen": True, "bewijskracht": "te_toetsen"}],
               "afgevallen": [{"id": "RVO-STCB", "reden": "Minder aansluiting."}]}
        labels = {"s1": {"instrumenten": {"RVO-WBSO", "RVO-MIT-RD", "NGF-BBC", "RVO-STCB", "RVO-PPS-INNOVATIE"}}}
        table = rapport_duiding.metrics([record("s1", "instrumenten", "B", ["RVO-WBSO", "NGF-CPNL"], jev=jev)], labels)
        values = table[("B", "instrumenten")]
        self.assertEqual(values["verlies"], {"gevonden": 1, "onder de drempel": 1, "buiten de beste drie": 1,
                                             "afgevallen voor Jev": 1, "niet geschreven": 1})
        self.assertEqual(values["bewijskracht"], {"middel": [1, 1], "te_toetsen": [0, 1]})
        text = rapport_duiding.report(table, [])
        self.assertIn("gevonden 1; afgevallen voor Jev 1; onder de drempel 1; buiten de beste drie 1; niet geschreven 1 (van 5)", text)
        self.assertIn("middel: 1 van 1 juist; te toetsen: 0 van 1 juist", text)

    def test_supported_links_are_compared_with_the_label_for_c(self):
        table = rapport_duiding.metrics([record("s1", "knelpunten", "C", ["KG2", "KO1"], supported=True),
                                         record("s1", "knelpunten", "C", ["KG2"], repeat=2, supported=False)],
                                        {"s1": {"knelpunten": {"KG2"}}})
        values = table[("C", "knelpunten")]
        self.assertAlmostEqual(values["gedragen"], 2 / 3)
        self.assertEqual(values["controle"], {"gedragen": [1, 2], "niet gedragen": [1, 1]})


if __name__ == "__main__":
    unittest.main()
