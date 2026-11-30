"""Labelblad voor de proef van de duiding: selectie, blindheid en een geldig xlsx-bestand."""

from __future__ import annotations

import random
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from scripts import maak_labelblad_duiding as labelblad


def candidate(index: int, outcome: str, con: str | None = None, event_type: str = "launch") -> labelblad.Candidate:
    probabilities = {item: 0.1 for item in labelblad.CON_IDS}
    if con:
        probabilities[con] = 0.5 + (index % 40) / 100
    card = {
        "title": {"value": f"Signaal {index}"},
        "summary_sentences": [{"text": f"Samenvatting {index}.", "evidence_refs": ["p1"]}],
        "source": {"url": f"https://example.org/{index}", "published_at": "2026-09-01T10:00:00+00:00"},
        "event_mentions": [{"event_type": event_type, "statement_status": {"value": "realized"}, "change": {"value": "groei"}}],
        "passages": [{"id": "p1", "text": f"Passage {index} & meer <tekst>."}],
    }
    return labelblad.Candidate(f"signal-{index}", f"signal-{index}", outcome, probabilities, True, card)


def pool() -> list[labelblad.Candidate]:
    items = []
    for index in range(60):
        con = labelblad.CON_IDS[index % 6]
        event_type = "financing" if index % 10 == 0 else "regulatory" if index % 10 == 1 else "launch"
        items.append(candidate(index, "haakt_aan", con, event_type))
    items += [candidate(100 + index, "onvoldoende_informatie", "CON-02") for index in range(8)]
    items += [candidate(200 + index, "geen_aansluiting_aangetoond", "CON-01" if index < 3 else None) for index in range(20)]
    return items


class LabelbladSelectionTests(unittest.TestCase):
    def test_selects_thirty_spread_over_groups_and_opgaven(self):
        chosen = labelblad.select(pool(), random.Random(1))
        groups = [item.group for item in chosen]
        self.assertEqual(len(chosen), 30)
        self.assertEqual(groups.count("negatief"), 10)
        self.assertEqual(groups.count("twijfel"), 4)
        self.assertEqual(groups.count("relevant"), 16)
        self.assertEqual(len({item.signal_card_id for item in chosen}), 30)
        reasons = " ".join(item.reason for item in chosen)
        for con in labelblad.CON_IDS:
            self.assertIn(f"hoogste kans {con}", reasons)
        self.assertIn("spreiding: financing", reasons)
        self.assertIn("spreiding: regulatory", reasons)

    def test_selection_is_repeatable(self):
        first = [item.signal_card_id for item in labelblad.select(pool(), random.Random(5))]
        second = [item.signal_card_id for item in labelblad.select(pool(), random.Random(5))]
        self.assertEqual(first, second)

    def test_skips_duplicate_titles_and_incomplete_cards(self):
        items = pool()
        twin = candidate(999, "haakt_aan", "CON-02")
        twin.card["title"] = items[1].card["title"]
        incomplete = candidate(998, "haakt_aan", "CON-03")
        incomplete.complete = False
        chosen = labelblad.select(items + [twin, incomplete], random.Random(1))
        titles = [labelblad._title_key(item.card) for item in chosen]
        self.assertEqual(len(titles), len(set(titles)))
        self.assertNotIn("signal-998", {item.signal_card_id for item in chosen})


class LabelbladWorkbookTests(unittest.TestCase):
    def test_workbook_is_valid_and_blind(self):
        chosen = labelblad.select(pool(), random.Random(2))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "labelblad.xlsx"
            labelblad.write_xlsx(path, labelblad.build_sheets(chosen))
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
                self.assertIn("xl/workbook.xml", names)
                self.assertIn("xl/styles.xml", names)
                sheets = [name for name in names if name.startswith("xl/worksheets/")]
                self.assertEqual(len(sheets), 6)
                texts = []
                for name in names:
                    if name.endswith(".xml") or name.endswith(".rels"):
                        ElementTree.fromstring(archive.read(name))  # goed gevormd
                    if name.startswith("xl/worksheets/"):
                        texts.append(archive.read(name).decode("utf-8"))
        content = " ".join(texts)
        for hidden in ("haakt_aan", "hoogste kans", "negatief", "twijfelde", "0.5"):
            self.assertNotIn(hidden, content)
        self.assertIn("Passage", content)
        self.assertIn("&amp; meer &lt;tekst&gt;", content)

    def test_label_sheet_has_dropdowns_for_opgaven(self):
        sheets = labelblad.build_sheets(labelblad.select(pool(), random.Random(3)))
        labels = next(sheet for sheet in sheets if sheet["name"] == "Labels")
        self.assertEqual(len(labels["rows"]), 31)
        self.assertEqual(labels["validations"][0], ("G2:L31", ["ja", "nee", "twijfel"]))
        self.assertTrue(labels["rows"][0][6].startswith("CON-01"))


if __name__ == "__main__":
    unittest.main()
