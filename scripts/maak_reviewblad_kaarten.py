"""Maak het reviewblad voor de contextkaarten (stappenplan duiding, stap 2).

Leest de knelpunten- en instrumentenkaart uit de domeinmap (standaard die van de kaartenset) en de deelopgaven en regels
uit de transitiekaart. Schrijft één Excel-bestand:

    python3 scripts/maak_reviewblad_kaarten.py --uit reviewblad-contextkaarten.xlsx

- Eén regel per criterium, grensgeval, bewijspunt of voorwaarde, met de herkomst.
- De specialist kiest per regel: akkoord, aanpassen of schrappen, en schrijft zo nodig een nieuwe tekst.
- De kolom 'Pad' verbindt een oordeel later weer met het juiste veld in de YAML.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.maak_labelblad_duiding import HEADER, HEADING, INPUT, TITLE, WRAP, write_xlsx  # noqa: E402
from src.radar_app.context_cards import (  # noqa: E402
    CARD_LISTS,
    DEFAULT_CARD_DIRECTORY,
    is_state,
    load_context_cards,
    validate_cards,
)
from src.radar_app.kaart_context import deelopgaven, huidige_kaartenset, regels  # noqa: E402

HERKOMST_LABEL = {"bron": "bron", "bron_vt": "bron", "kaart": "bestaande kaart", "voorstel_agent": "AI-voorstel", "voorstel": "AI-voorstel"}
JUDGEMENTS = ["akkoord", "aanpassen", "schrappen"]
COLUMNS = [
    ("ID", 12, WRAP),
    ("Naam", 28, WRAP),
    ("Onderdeel", 18, WRAP),
    ("Tekst nu", 70, WRAP),
    ("Herkomst", 14, WRAP),
    ("Oordeel", 12, INPUT),
    ("Nieuwe tekst", 50, INPUT),
    ("Opmerking", 30, INPUT),
    ("Pad (niet wijzigen)", 30, WRAP),
]
TRANSITION_FIELDS = [
    ("betekenis", "Betekenis"),
    ("gewenste_richting", "Gewenste richting"),
    ("horizon", "Horizon"),
    ("indicatoren", "Indicatoren"),
    ("ja_als", "Ja als"),
    ("nee_als", "Nee als"),
    ("herkenning", "Herkenning"),
    ("grensgevallen", "Grensgeval"),
    ("bewijspunten", "Bewijspunt"),
    ("onvoldoende_bewijs", "Geen bewijs"),
    ("tegenvraag", "Tegenvraag"),
    ("verwant", "Verwante codes"),
]
BOTTLENECK_FIELDS = [
    ("omschrijving", "Omschrijving"),
    ("domein", "Domein"),
    ("matchbaar", "Matchbaar"),
    ("mechanisme", "Mechanisme"),
    ("niveau", "Niveau"),
    ("getroffen_actoren", "Getroffen actoren"),
    ("belemmerde_activiteit", "Belemmerde activiteit"),
    ("getroffen_fase", "Getroffen fase"),
    ("ja_als", "Ja als"),
    ("nee_als", "Nee als"),
    ("herkenning", "Herkenning"),
    ("grensgevallen", "Grensgeval"),
    ("geen_bewijs", "Geen bewijs"),
    ("verergert_als", "Verergert als"),
    ("verbetert_als", "Verbetert als"),
    ("instrumenten", "Instrument"),
    ("transitie", "Transitiecodes"),
]
INSTRUMENT_FIELDS = [
    ("doel", "Doel"),
    ("status", "Status"),
    ("status_geldig_op", "Status geldig op"),
    ("open_tot", "Open tot"),
    ("budget", "Budget"),
    ("domein", "Domein"),
    ("steunvorm", "Steunvorm"),
    ("activiteit", "Activiteit"),
    ("fase", "Fase"),
    ("ordegrootte", "Ordegrootte"),
    ("regio", "Regio"),
    ("thema", "Thema"),
    ("doelgroep", "Doelgroep"),
    ("voorwaarden", "Voorwaarde"),
    ("uitsluitingen", "Uitsluiting"),
    ("vragen_aan_bedrijf", "Vraag aan bedrijf"),
    ("onbekendheden", "Onbekend"),
]
UITLEG = [
    ("titel", "Reviewblad contextkaarten (concept 2.0)"),
    ("", ""),
    ("kop", "Waarom"),
    ("", "• De AI-duiding leest deze kaarten. Jev, het beslismodel, krijgt 'Ja als', 'Nee als', de grensgevallen en de bewijspunten letterlijk als criterium."),
    ("", "• Een fout of vaag criterium geeft dus een foute duiding. Jouw oordeel maakt de kaart betrouwbaar."),
    ("", ""),
    ("kop", "Wat je doet"),
    ("", "• Begin met Opgaven: de deelopgaven van de transitiekaart. Daarna Knelpunten voedsel, met ook de overkoepelende knelpunten."),
    ("", "• Knelpunten overig (groene niet-voedsel en witte biotech) is niet nodig voor de proef. Instrumenten zijn voor de instrumentspecialist."),
    ("", "• Bovenaan Opgaven, Knelpunten voedsel en Instrumenten staan de algemene regels. Die gelden voor de hele kaart."),
    ("", "• Lees per regel de tekst. Let vooral op regels met herkomst 'AI-voorstel': die zijn nieuw."),
    ("", "• Herkomst 'open punt' betekent: de bron noemt dit niet. Vul het aan als je het weet, bijvoorbeeld een indicator of horizon."),
    ("", "• Kies per regel een oordeel: akkoord, aanpassen of schrappen. Bij aanpassen schrijf je de nieuwe tekst ernaast."),
    ("", "• Ontbreekt er iets, zoals een grensgeval, bewijspunt of knelpunt? Zet het onderaan het tabblad in een lege regel, met de ID."),
    ("", "• Laat de kolom 'Pad' staan. Daarmee verwerken we je oordeel in de kaart."),
    ("", ""),
    ("kop", "Waar je op let"),
    ("", "• 'Ja als' en 'Nee als' zijn beweringen over wat een bron zegt. Kan iemand zonder achtergrond er ja of nee mee zeggen?"),
    ("", "• Een grensgeval is een korte situatie met het juiste antwoord. Klopt het antwoord?"),
    ("", "• Een bewijspunt is één smalle vraag. 'Essentieel: ja' betekent: zonder dit punt is de bijdrage niet aangetoond."),
    ("", "• Korte zinnen, gewoon Nederlands. Geen oordeelwoorden zoals 'geschikt' of 'kansrijk'."),
    ("", "• Reken op een halve dag voor de opgaven en een halve dag voor de knelpunten."),
]


def _text(value) -> str:
    if is_state(value):
        note = value.get("noot") or ""
        return f"[{value.get('value_state')}] {note}".strip()
    if isinstance(value, dict) and "value_state" in value:
        return f"{_text(value.get('waarde'))} [{value.get('value_state')}: {value.get('noot', '')}]"
    if isinstance(value, bool):
        return "ja" if value else "nee"
    if isinstance(value, list):
        return "; ".join(_text(item) for item in value)
    return "" if value is None else str(value)


def _item_text(field: str, item) -> str:
    if not isinstance(item, dict):
        return _text(item)
    if field == "grensgevallen":
        return f"Situatie: {item.get('situatie')}\nAntwoord: {item.get('antwoord')}\nWaarom: {item.get('waarom')}"
    if field == "bewijspunten":
        essential = "ja" if item.get("essentieel") else "nee"
        return f"Vraag: {item.get('vraag')}\nJa als: {item.get('ja_als')}\nNee als: {item.get('nee_als')}\nEssentieel: {essential}"
    if field == "voorwaarden":
        lines = [f"{item.get('tekst')}", f"As: {item.get('as')}; gebruik: {item.get('gebruik')}"]
        if item.get("regel") and item.get("regel") != "tekst":
            lines.append(f"Regel: {item.get('regel')} {_text(item.get('waarde'))} {item.get('eenheid') or ''}".rstrip())
        toets = item.get("toets") or {}
        if toets:
            lines.append(f"Toets: {toets.get('vraag')}\nJa als: {toets.get('ja_als')}\nNee als: {toets.get('nee_als')}")
        return "\n".join(lines)
    if field == "instrumenten":
        name = item.get("id") or item.get("naam")
        where = "in de set" if item.get("in_set") else "buiten de set"
        return f"{name} ({where}): {item.get('relatie')}"
    return _text(item)


def _origin(item: dict, field: str, entry=None) -> str:
    if isinstance(entry, dict) and entry.get("herkomst"):
        return HERKOMST_LABEL.get(entry["herkomst"], entry["herkomst"])
    for group, names in (item.get("herkomst") or {}).items():
        if field in (names or []):
            return HERKOMST_LABEL.get(group, group)
    return ""


def rows_for(kind: str, items: list[dict], fields: list[tuple[str, str]]) -> list[list]:
    rows = []
    for item in items:
        item_id, name = item.get("id"), item.get("naam")
        for field, label in fields:
            if field not in item:
                continue
            value = item[field]
            path = f"{kind}/{item_id}/{field}"
            if isinstance(value, list) and field in {"grensgevallen", "bewijspunten", "voorwaarden", "instrumenten",
                                                     "onvoldoende_bewijs", "geen_bewijs", "verergert_als", "verbetert_als",
                                                     "uitsluitingen", "vragen_aan_bedrijf", "onbekendheden"}:
                for index, entry in enumerate(value, start=1):
                    entry_id = entry.get("id") if isinstance(entry, dict) and entry.get("id") else str(index)
                    rows.append([item_id, name, f"{label} {entry_id}", _item_text(field, entry), _origin(item, field, entry),
                                 "", "", "", f"{path}/{entry_id}"])
            else:
                origin = "open punt" if is_state(value) else _origin(item, field)
                rows.append([item_id, name, label, _text(value), origin, "", "", "", path])
    return rows


def rule_rows(kind: str, card: dict) -> list[list]:
    """De algemene regels van een kaart: één regel per rij, bovenaan het tabblad."""
    return [
        ["Regel", "Geldt voor de hele kaart", rule.get("id"), rule.get("tekst"), HERKOMST_LABEL.get(rule.get("herkomst"), ""),
         "", "", "", f"{kind}/regels/{rule.get('id')}"]
        for rule in card.get("regels") or [] if isinstance(rule, dict)
    ]


def build_sheets(cards: dict) -> list[dict]:
    transition = (cards.get("transitiekaart") or {}).get(CARD_LISTS["transitiekaart"]) or []
    bottlenecks = (cards.get("knelpuntenkaart") or {}).get(CARD_LISTS["knelpuntenkaart"]) or []
    instruments = (cards.get("instrumentenkaart") or {}).get(CARD_LISTS["instrumentenkaart"]) or []
    order = {"voedsel": 0, "groen_overig": 1, "overkoepelend": 2, "wit": 3}
    bottlenecks = sorted(bottlenecks, key=lambda item: (order.get(item.get("domein"), 9), str(item.get("id"))))
    groups = [
        ("Opgaven", rule_rows("transitiekaart", cards.get("transitiekaart") or {})
         + rows_for("transitiekaart", transition, TRANSITION_FIELDS)),
        ("Knelpunten voedsel", rule_rows("knelpuntenkaart", cards.get("knelpuntenkaart") or {})
         + rows_for("knelpuntenkaart", [i for i in bottlenecks if i.get("domein") in ("voedsel", "overkoepelend")], BOTTLENECK_FIELDS)),
        ("Knelpunten overig", rows_for("knelpuntenkaart", [i for i in bottlenecks if i.get("domein") not in ("voedsel", "overkoepelend")],
                                       BOTTLENECK_FIELDS)),
        ("Instrumenten", rule_rows("instrumentenkaart", cards.get("instrumentenkaart") or {})
         + rows_for("instrumentenkaart", instruments, INSTRUMENT_FIELDS)),
    ]
    header = [name for name, _, _ in COLUMNS]
    widths = [width for _, width, _ in COLUMNS]
    styles = [style for _, _, style in COLUMNS]
    sheets = [{"name": "Uitleg", "rows": [[text] for _, text in UITLEG], "widths": [130],
               "styles": [TITLE if kind == "titel" else HEADING if kind == "kop" else WRAP for kind, _ in UITLEG]}]
    for name, rows in groups:
        spare = [["", "", "", "", "", "", "", "", ""] for _ in range(15)]  # ruimte voor wat ontbreekt
        all_rows = [header] + rows + spare
        last = len(all_rows)
        sheets.append({
            "name": name,
            "rows": all_rows,
            "widths": widths,
            "styles": [HEADER] + [styles] * (len(rows) + len(spare)),
            "freeze": (3, 1),
            "validations": [(f"F2:F{last}", JUDGEMENTS)],
        })
    return sheets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uit", type=Path, required=True, help="Pad voor het reviewblad (.xlsx).")
    parser.add_argument("--map", type=Path, default=DEFAULT_CARD_DIRECTORY, help="Map met de YAML-kaarten.")
    args = parser.parse_args(argv)
    cards = load_context_cards(args.map)
    report = validate_cards(cards)
    if report.errors:
        print("De kaarten bevatten fouten. Draai eerst scripts/check_contextkaarten.py.")
        return 1
    ks = huidige_kaartenset()
    cards["transitiekaart"] = {"regels": regels(ks), "codes": deelopgaven(ks)}
    sheets = build_sheets(cards)
    write_xlsx(args.uit, sheets)
    counts = {sheet["name"]: len(sheet["rows"]) - 16 for sheet in sheets[1:]}
    print(f"Geschreven: {args.uit}")
    print(f"- regels per tabblad: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
