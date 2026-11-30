"""Zet de meting van de duiding naast een specialists labels en schrijf het proefrapport (stappenplan duiding, stap 5).

    python3 scripts/rapport_duiding.py --meting meting.jsonl --labelblad labelblad-ingevuld.xlsx --uit rapport.md

- Labels: het tabblad Labels van het labelblad, gelezen zonder extra bibliotheek.
- De eenheid is het signaal, niet de run. Een code telt als genoemd als zij in meer dan de helft
  van de herhalingen staat. Herhalingen zijn geen nieuwe gevallen; zij meten alleen de stabiliteit.
- Maten per variant en lens: gevonden juiste opties (recall) en precisie, elk met een 95%-interval
  (Wilson), valse koppelingen, negatieve signalen met een koppeling, stabiliteit, passages en kosten.
- Voor B en C ook: waar juiste opties afvallen (voor Jev, onder de drempel, buiten de beste drie,
  niet geschreven), en of bewijskracht en de controle van C samengaan met een juiste koppeling.
- Een opgave met het label 'twijfel' telt niet mee: niet als gemist en niet als vals.
- De beslisregel van stap 6 staat onderaan: hoogstens 1 op de 10 juiste opties missen,
  en minder valse koppelingen dan A'. Het oordeel van een specialist over de tekst komt er los bij.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
import math
from pathlib import Path
import re
import sys
from typing import Any
from xml.etree import ElementTree
import zipfile

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
VARIANT_NAMES = {"A": "A", "A2": "A'", "B": "B", "C": "C"}
LENS_PATTERNS = {"transitie": re.compile(r"^CON-\d{2}$"), "knelpunten": re.compile(r"^K[GOW]\d{1,2}$"),
                 "instrumenten": re.compile(r"^(RVO|NGF)-[A-Z0-9-]+$")}
TARGET_RECALL = 0.9


# ------------------------------------------------------------------ labelblad lezen

def _column_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    index = 0
    for letter in letters:
        index = index * 26 + ord(letter) - 64
    return index - 1


def read_sheet(path: Path, sheet_name: str) -> list[list[str]]:
    """Lees één tabblad van een xlsx-bestand als rijen met tekst."""
    with zipfile.ZipFile(path) as archive:
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        relations = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {rel.get("Id"): rel.get("Target") for rel in relations}
        sheet = next((s for s in workbook.find("m:sheets", NS) if s.get("name") == sheet_name), None)
        if sheet is None:
            raise ValueError(f"Tabblad '{sheet_name}' ontbreekt in {path.name}.")
        target = targets[sheet.get(f"{{{NS['r']}}}id")].lstrip("/")
        target = target if target.startswith("xl/") else f"xl/{target}"
        shared: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            for item in ElementTree.fromstring(archive.read("xl/sharedStrings.xml")).findall("m:si", NS):
                shared.append("".join(node.text or "" for node in item.iter(f"{{{NS['m']}}}t")))
        rows = []
        for row in ElementTree.fromstring(archive.read(target)).find("m:sheetData", NS):
            values: dict[int, str] = {}
            for cell in row.findall("m:c", NS):
                kind, value = cell.get("t"), cell.find("m:v", NS)
                if kind == "s" and value is not None:
                    text = shared[int(value.text)]
                elif kind == "inlineStr":
                    text = "".join(node.text or "" for node in cell.iter(f"{{{NS['m']}}}t"))
                else:
                    text = value.text if value is not None and value.text is not None else ""
                values[_column_index(cell.get("r"))] = text
            rows.append([values.get(i, "") for i in range(max(values) + 1)] if values else [])
        return rows


def read_labels(path: Path) -> dict[str, dict[str, Any]]:
    """Labels per signaal-ID: opgaven (ja, twijfel), knelpunten en instrumenten. Een lege cel is 'niet gelabeld'."""
    rows = read_sheet(path, "Labels")
    header = rows[0]
    position = {name: index for index, name in enumerate(header)}
    id_column = next(index for name, index in position.items() if name.startswith("Technisch: signaal-ID"))
    con_columns = {name.split()[0]: index for name, index in position.items() if re.match(r"CON-\d{2}\b", name)}
    bottleneck_column = next(index for name, index in position.items() if name.startswith("Knelpunten"))
    instrument_column = next(index for name, index in position.items() if name.startswith("Instrumenten"))
    labels = {}
    for row in rows[1:]:
        cell = lambda index: row[index].strip() if index < len(row) and row[index] else ""
        card_id = cell(id_column)
        if not card_id:
            continue
        tasks = {code: cell(index).lower() for code, index in con_columns.items()}
        filled_tasks = all(tasks.values())
        bottlenecks = cell(bottleneck_column)
        instruments = cell(instrument_column)
        labels[card_id] = {
            "transitie": {code for code, value in tasks.items() if value == "ja"} if filled_tasks else None,
            "transitie_twijfel": {code for code, value in tasks.items() if value == "twijfel"},
            "knelpunten": _ids(bottlenecks, LENS_PATTERNS["knelpunten"]),
            "instrumenten": None if "niet te beoordelen" in instruments.lower() else _ids(instruments, LENS_PATTERNS["instrumenten"]),
        }
    return labels


def _ids(text: str, pattern: re.Pattern) -> set[str] | None:
    if not text.strip():
        return None
    if text.strip().lower() == "geen":
        return set()
    return {token for token in re.split(r"[\s,;]+", text.upper()) if pattern.match(token)}


# ------------------------------------------------------------------ maten

def canonical(ref: Any) -> str:
    """Eén code per instrument. Variant A leest de instrumentenkaart v2 (INST-WBSO, INST-NGF-BBC);
    het labelblad en de YAML-kaart gebruiken RVO-WBSO en NGF-BBC."""
    code = str(ref or "").strip().upper()
    if code.startswith("INST-"):
        rest = code[len("INST-"):]
        return rest if rest.startswith("NGF-") else f"RVO-{rest}"
    return code


def predicted(record: dict[str, Any]) -> set[str]:
    pattern = LENS_PATTERNS[record["lens"]]
    refs = set()
    for answer in (record.get("resultaat") or {}).get("answers") or []:
        for link in answer.get("links") or []:
            ref = canonical(link.get("ref"))
            if pattern.match(ref):
                refs.add(ref)
    return refs


def jev_chosen(record: dict[str, Any]) -> set[str] | None:
    options = ((record.get("resultaat") or {}).get("jev") or {}).get("opties")
    if options is None:
        return None
    pattern = LENS_PATTERNS[record["lens"]]
    return {o["id"] for o in options if o.get("gekozen") and pattern.match(o["id"])}


def _jaccard(a: set[str], b: set[str]) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def majority(found: list[set[str]]) -> set[str]:
    """De codes die in meer dan de helft van de herhalingen staan."""
    counts = Counter(code for codes in found for code in codes)
    return {code for code, count in counts.items() if count * 2 > len(found)}


def wilson(hits: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """95%-interval voor een aandeel (Wilson). Voorbeeld: 27 van 30 geeft ongeveer 74% tot 97%."""
    if not total:
        return None
    share = hits / total
    denominator = 1 + z * z / total
    centre = (share + z * z / (2 * total)) / denominator
    half = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


LOSS_STEPS = ("gevonden", "afgevallen voor Jev", "niet gevraagd", "onder de drempel", "buiten de beste drie", "niet geschreven", "onleesbaar")


def loss_step(code: str, record: dict[str, Any], written: set[str]) -> str:
    """Waar een juiste optie in deze run bleef: gevonden, of de stap waar zij afviel."""
    if code in written:
        return "gevonden"
    jev = (record.get("resultaat") or {}).get("jev") or {}
    if any(item.get("id") == code for item in jev.get("afgevallen") or []):
        return "afgevallen voor Jev"
    option = next((item for item in jev.get("opties") or [] if item.get("id") == code), None)
    if option is None:
        return "niet gevraagd"
    probability = option.get("kans")
    if probability is None and "kans" in option:
        return "onleesbaar"
    if probability is not None and probability < (jev.get("drempels") or {}).get("kandidaat", 0.25):
        return "onder de drempel"
    return "niet geschreven" if option.get("gekozen") else "buiten de beste drie"


def _links(record: dict[str, Any]) -> list[dict[str, Any]]:
    return [link for answer in (record.get("resultaat") or {}).get("answers") or [] for link in answer.get("links") or []]


def metrics(records: list[dict[str, Any]], labels: dict[str, dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        if record.get("status") == "geslaagd":
            groups[(record.get("gebruikte_variant") or record["variant"], record["lens"])].append(record)
    table = {}
    for (variant, lens), items in sorted(groups.items()):
        pattern = LENS_PATTERNS[lens]
        per_signal: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for record in items:
            per_signal[record["signal_card_id"]].append(record)
        hits = gold_total = pred_total = false_links = signals = negative = negative_with_link = 0
        jev_hits = jev_gold = links = without_passage = supported = checked = 0
        stability: list[float] = []
        losses: Counter = Counter()
        strength: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        control: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for card_id, runs in per_signal.items():
            found = [predicted(record) for record in runs]
            stability += [_jaccard(a, b) for a, b in combinations(found, 2)]
            for record in runs:
                for link in _links(record):
                    links += 1
                    without_passage += bool(link.get("zonder_passage"))
                    if link.get("gedragen") is not None:
                        checked += 1
                        supported += bool(link["gedragen"])
            label = labels.get(card_id) or {}
            gold = label.get(lens)
            if gold is None:
                continue
            doubt = label.get(f"{lens}_twijfel") or set()
            signals += 1
            agreed = majority(found) - doubt
            hits += len(agreed & gold)
            gold_total += len(gold)
            pred_total += len(agreed)
            false_links += len(agreed - gold)
            if not gold:
                negative += 1
                negative_with_link += bool(agreed)
            chosen = [jev_chosen(record) for record in runs]
            if chosen and all(item is not None for item in chosen):
                jev_hits += len(majority(chosen) & gold)
                jev_gold += len(gold)
            for record, written in zip(runs, found):
                jev = (record.get("resultaat") or {}).get("jev")
                if jev is not None:
                    for code in gold:
                        losses[loss_step(code, record, written)] += 1
                options = {option.get("id"): option for option in (jev or {}).get("opties") or []}
                # Eén telling per code per run: dezelfde code kan bij meerdere vragen staan.
                checks: dict[str, set[Any]] = defaultdict(set)
                for link in _links(record):
                    ref = canonical(link.get("ref"))
                    if pattern.match(ref) and ref not in doubt:
                        checks[ref].add(link.get("gedragen", "geen controle"))
                for ref, values in checks.items():
                    correct = ref in gold
                    if jev is not None:
                        entry = strength[str((options.get(ref) or {}).get("bewijskracht") or "onbekend")]
                        entry[0] += correct
                        entry[1] += 1
                    if values != {"geen controle"}:
                        state = "niet gedragen" if False in values else "gedragen" if True in values else "niet gecontroleerd"
                        control[state][0] += correct
                        control[state][1] += 1
        costs = [float(record["kosten_eur"]) for record in items if record.get("kosten_eur")]
        durations = [float(record.get("duur_s") or 0) for record in items]
        table[(variant, lens)] = {
            "runs": len(items), "signalen": signals,
            "recall": hits / gold_total if gold_total else None, "recall_ci": wilson(hits, gold_total),
            "juist": hits, "juist_totaal": gold_total,
            "precisie": hits / pred_total if pred_total else None, "precisie_ci": wilson(hits, pred_total),
            "valse_per_signaal": false_links / signals if signals else None,
            "negatief_met_koppeling": f"{negative_with_link}/{negative}" if negative else "-",
            "jev_recall": jev_hits / jev_gold if jev_gold else None,
            "stabiliteit": sum(stability) / len(stability) if stability else None,
            "zonder_passage": without_passage / links if links else None,
            "gedragen": supported / checked if checked else None,
            "kosten_per_run": sum(costs) / len(costs) if costs else None,
            "duur_per_run": sum(durations) / len(durations) if durations else None,
            "verlies": dict(losses), "bewijskracht": dict(strength), "controle": dict(control),
        }
    return table


def _fmt(value: Any, percent: bool = False, digits: int = 2) -> str:
    if value is None:
        return "-"
    if isinstance(value, str):
        return value
    return f"{value * 100:.0f}%" if percent else f"{value:.{digits}f}"


def _fmt_ci(value: float | None, interval: tuple[float, float] | None) -> str:
    if value is None or interval is None:
        return "-"
    return f"{value * 100:.0f}% ({interval[0] * 100:.0f}–{interval[1] * 100:.0f}%)"


def _shares(counts: dict[str, list[int]], order: tuple[str, ...]) -> str:
    keys = [key for key in order if key in counts] + sorted(key for key in counts if key not in order)
    return "; ".join(f"{key.replace('_', ' ')}: {counts[key][0]} van {counts[key][1]} juist" for key in keys) or "geen koppelingen"


def report(table: dict[tuple[str, str], dict[str, Any]], records: list[dict[str, Any]]) -> str:
    lines = ["# Proef J1: meting van de duiding", "",
             f"- Runs: {len(records)}, waarvan {sum(r.get('status') == 'geslaagd' for r in records)} geslaagd.",
             "- De eenheid is het signaal. Een code telt als genoemd als zij in meer dan de helft van de herhalingen staat.",
             "- Recall: welk deel van de juiste opties de duiding noemt. Precisie: welk deel van de genoemde opties klopt. "
             "Tussen haakjes het 95%-interval: met 20 tot 30 signalen is de onzekerheid groot.",
             "- Valse koppelingen: gemiddeld aantal per gelabeld signaal. Negatief: signalen zonder juiste optie die toch een koppeling kregen.",
             "- Stabiliteit: overeenkomst tussen herhalingen (1 = gelijk). Gedragen: koppelingen die Jev in de passage terugvond (alleen C).",
             "- Transitie telt alleen de opgaven (CON). De mechanismen (BIO-M) hebben geen label. Een opgave met 'twijfel' telt niet mee.", ""]
    for lens in ("transitie", "knelpunten", "instrumenten"):
        rows = [(variant, values) for (variant, current), values in table.items() if current == lens]
        if not rows:
            continue
        rows.sort(key=lambda row: list(VARIANT_NAMES).index(row[0]) if row[0] in VARIANT_NAMES else 9)
        lines += [f"## {lens.capitalize()}", "",
                  "| Variant | Runs | Signalen gelabeld | Recall | Precisie | Valse per signaal | Negatief met koppeling | Recall Jev-keuze | Stabiliteit | Zonder passage | Gedragen | Kosten per run (€) | Duur per run (s) |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for variant, v in rows:
            lines.append(f"| {VARIANT_NAMES.get(variant, variant)} | {v['runs']} | {v['signalen']} | {_fmt_ci(v['recall'], v['recall_ci'])} | "
                         f"{_fmt_ci(v['precisie'], v['precisie_ci'])} | {_fmt(v['valse_per_signaal'])} | {v['negatief_met_koppeling']} | "
                         f"{_fmt(v['jev_recall'], True)} | {_fmt(v['stabiliteit'])} | {_fmt(v['zonder_passage'], True)} | {_fmt(v['gedragen'], True)} | "
                         f"{_fmt(v['kosten_per_run'], digits=4)} | {_fmt(v['duur_per_run'], digits=1)} |")
        jev_rows = [(variant, v) for variant, v in rows if v["verlies"] or v["bewijskracht"]]
        if jev_rows:
            lines += ["", "**Waar juiste opties blijven (per run):**", ""]
            for variant, v in jev_rows:
                total = sum(v["verlies"].values())
                parts = [f"{step} {v['verlies'][step]}" for step in LOSS_STEPS if v["verlies"].get(step)]
                lines.append(f"- {VARIANT_NAMES.get(variant, variant)}: {'; '.join(parts) or 'geen juiste opties'} (van {total}).")
            lines += ["", "**Bewijskracht en controle naast het label (per code per run):**", ""]
            for variant, v in jev_rows:
                lines.append(f"- {VARIANT_NAMES.get(variant, variant)}, bewijskracht: {_shares(v['bewijskracht'], ('sterk', 'middel', 'te_toetsen', 'past_mogelijk_niet'))}.")
                if v["controle"]:
                    lines.append(f"- {VARIANT_NAMES.get(variant, variant)}, controle: {_shares(v['controle'], ('gedragen', 'niet gedragen', 'niet gecontroleerd'))}.")
        lines += ["", "**Beslisregel (stap 6), deel dat de code kan toetsen:**", ""]
        baseline = dict(rows).get("A2")
        for variant in ("B", "C"):
            values = dict(rows).get(variant)
            if not values:
                continue
            recall_ok = values["recall"] is not None and values["recall"] >= TARGET_RECALL
            lower = values["recall_ci"][0] if values["recall_ci"] else None
            fewer = (baseline and values["valse_per_signaal"] is not None and baseline["valse_per_signaal"] is not None
                     and values["valse_per_signaal"] < baseline["valse_per_signaal"])
            caution = " De ondergrens van het interval ligt onder 90%." if recall_ok and lower is not None and lower < TARGET_RECALL else ""
            lines.append(f"- {variant}: recall {_fmt_ci(values['recall'], values['recall_ci'])}, {values['juist']} van {values['juist_totaal']} "
                         f"(doel 90%: {'ja' if recall_ok else 'nee'}); minder valse koppelingen dan A': "
                         f"{'ja' if fewer else 'nee' if baseline else 'onbekend'}.{caution}")
        lines.append("")
    lines += ["Het oordeel van een specialist over juistheid en onderbouwing van de tekst, en de kosten, beoordeelt productontwerper apart (stap 6).", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--meting", type=Path, required=True)
    parser.add_argument("--labelblad", type=Path, required=True)
    parser.add_argument("--uit", type=Path, required=True)
    args = parser.parse_args(argv)
    records = [json.loads(line) for line in args.meting.read_text(encoding="utf-8").splitlines() if line.strip()]
    labels = read_labels(args.labelblad)
    args.uit.write_text(report(metrics(records, labels), records), encoding="utf-8")
    print(f"Geschreven: {args.uit} ({len(records)} runs, {len(labels)} gelabelde signalen)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
