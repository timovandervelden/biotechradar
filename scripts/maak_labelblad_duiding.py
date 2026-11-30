"""Maak het blinde labelblad voor de proef van de duiding (stappenplan duiding, stap 4).

Alleen-lezen. Draait op de VPS met de bestaande omgeving:

    .venv/bin/python /tmp/maak_labelblad_duiding.py --uit /tmp/labelblad-duiding.xlsx

- Kiest 30 signaalkaarten: 20 voor de relevante set en 10 negatieve.
- De keuze gebruikt de laatste triage alleen om te spreiden over de opgaven.
  Het labelblad toont geen AI-uitkomst en staat in willekeurige volgorde.
- Schrijft ook een sleutelbestand (`*-sleutel.json`) met de selectiegroep per signaal.
  Dat bestand is voor de analyse, niet voor de specialist.
Het script heeft alleen psycopg en de standaardbibliotheek nodig. De uitvoer bevat
database-inhoud en hoort niet in Git.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import re
import sys
from xml.sax.saxutils import escape
import zipfile

DEFAULT_ENV_FILE = Path.home() / ".config" / "biotech-radar-v5a-new-pipeline.env"
CON_IDS = ("CON-01", "CON-02", "CON-03", "CON-04", "CON-05", "CON-06")
MAX_PASSAGES = 6
MAX_PASSAGE_CHARS = 700

# Korte namen voor de specialist. Bewust zonder de concept-criteria van het codeboek,
# zodat de labels niet op de AI-definities leunen.
OPGAVEN = [
    ("CON-01", "Gezond en duurzaam voedsel", "De gezonde en duurzame keuze wordt normaal en gemakkelijk."),
    ("CON-02", "Eiwittransitie", "Het voedingspatroon beweegt naar meer plantaardig en alternatief eiwit."),
    ("CON-03", "Betaalbaarheid en toegang", "Iedereen heeft toegang tot voldoende, betaalbaar en gezond voedsel."),
    ("CON-04", "Voedselzekerheid en voedselsoevereiniteit", "Het systeem levert voldoende voedsel en wordt weerbaarder tegen verstoringen."),
    ("CON-05", "Minder voedselverspilling", "Voedselverspilling is in 2030 gehalveerd ten opzichte van 2015."),
    ("CON-06", "Afbouw en ombouw", "Ongezonde of onduurzame consumptiepatronen worden afgebouwd of omgebouwd."),
]
KNELPUNTEN = [
    ("KO1", "Complexe en trage regelgeving & vergunningpaden", "overkoepelend"),
    ("KO2", "Opschalingsgat lab → pilot → FOAK (bron ontbreekt; telt niet mee)", "overkoepelend"),
    ("KO3", "Financieringskloof scale-up & growth (TRL 6+)", "overkoepelend"),
    ("KO4", "Tekort aan biomedisch, klinisch en technologisch talent", "overkoepelend"),
    ("KO5", "Versnipperde governance & coördinatie", "overkoepelend"),
    ("KG1", "Trage en complexe vergunningprocedures belemmeren toepassing van nieuwe teelttechnieken", "groen"),
    ("KG2", "Lange toelatingsprocedures en hoge kosten belemmeren markttoegang van nieuwe voedingsmiddelen", "groen"),
    ("KG3", "Complexe en onvoldoende passende toelatingsregels belemmeren nieuwe voedselproducten", "groen"),
    ("KG4", "Hoge aanvangsinvesteringen en onzekere businesscases bemoeilijken opschaling", "groen"),
    ("KG5", "Benodigde flexibiliteit voor productvariatie bemoeilijkt technische opschaling", "groen"),
    ("KG6", "Gebrekkige ketenaansluiting en achterblijvende marktacceptatie belemmeren opschaling", "groen"),
    ("KW1", "Lange vergunning- en autorisatieprocedures biorefineries/biomanufacturing", "wit"),
    ("KW2", "Stikstofimpasse en traag beschikbare utilities", "wit"),
    ("KW3", "Tekort aan duurzame én beschikbare biomassa", "wit"),
    ("KW4", "Prijsnadeel t.o.v. fossiel; duurzaamheidswaarde onzichtbaar", "wit"),
    ("KW5", "Beperkte demonstratiesteun voor primaire suikers veroorzaakt een opschalingsgat", "wit"),
    ("KW6", "Versnipperde regelingen en lastige combinatie van financiering belemmeren opschaling", "wit"),
    ("KW7", "Hoog technologisch en financieel risico tot FID", "wit"),
    ("KW8", "Ontbrekende infrastructuur en waardeketen", "wit"),
    ("KW9", "Juridische afvalstatus belemmert inzet reststromen", "wit"),
    ("KW10", "Strenge duurzaamheidseisen sluiten grondstoffen uit", "wit"),
]
INSTRUMENTEN = [
    ("RVO-DEI-CIRC-BIO", "DEI+: Circulaire economie en grootschalige biobased projecten", "regeling"),
    ("RVO-WBSO", "WBSO: fiscale regeling voor research en development", "regeling"),
    ("RVO-PPS-INNOVATIE", "PPS Innovatie", "regeling"),
    ("RVO-MIT-RD", "MIT: R&D-samenwerkingsprojecten", "regeling"),
    ("RVO-INNOVATIEKREDIET", "Innovatiekrediet", "regeling"),
    ("RVO-EKOO-BBC", "EKOO: Biobased Circular", "regeling"),
    ("RVO-MOOI-BBC", "MOOI: Biobased Circular", "regeling"),
    ("RVO-STCB", "Subsidie Testen circulaire biopolyesters (STCB)", "regeling"),
    ("NGF-HOLOMICROBIOOM", "Holomicrobioom", "NGF-project, geen loket"),
    ("NGF-CELLULAIRE-AGRICULTUUR", "Cellulaire Agricultuur", "NGF-project, geen loket"),
    ("NGF-REGENL", "ReGeNL", "NGF-project, geen loket"),
    ("NGF-CROPXR", "CropXR: weerbare gewassen voor duurzame landbouw", "NGF-project, geen loket"),
    ("NGF-CPNL", "Circular Plastics NL (CPNL)", "NGF-project, geen loket"),
    ("NGF-BBC", "BioBased Circular (BBC)", "NGF-project, geen loket"),
]

UITLEG = [
    ("titel", "Labelblad duiding: proefset van 30 signalen"),
    ("", ""),
    ("kop", "Waarom"),
    ("", "• We meten hoe vaak de AI-duiding de juiste opgaven, knelpunten en instrumenten kiest."),
    ("", "• Jouw labels zijn de meetlat. Er is geen goed of fout antwoord voor jou."),
    ("", ""),
    ("kop", "Wat je doet"),
    ("", "• Lees per signaal in het tabblad Labels de titel, de samenvatting en de gebeurtenissen."),
    ("", "• Twijfel je? Lees de bronpassages in het tabblad Passages, of open de link."),
    ("", "• Vul daarna de blauwe cellen in. Laat de technische kolommen staan."),
    ("", "• Werk blind: zoek de signalen niet op in de Radar en kijk niet naar AI-uitkomsten tot je klaar bent."),
    ("", "• Reken op drie à vier uur. Je hoeft niet alles in één keer te doen."),
    ("", ""),
    ("kop", "Hoe je labelt"),
    ("", "• Opgaven CON-01 tot en met CON-06: kies per opgave ja, nee of twijfel. Meer dan één ja mag. Alles nee mag ook."),
    ("", "• Ja betekent: het signaal beschrijft een verandering die bij deze opgave hoort. Een los trefwoord is niet genoeg."),
    ("", "• Andere opgave of mechanisme: noteer het als iets belangrijks niet in de lijst staat."),
    ("", "• Knelpunten: noteer de ID's, gescheiden door komma's, bijvoorbeeld 'KG2, KO3'. Schrijf 'geen' als er geen knelpunt speelt."),
    ("", "• Richting knelpunt: vergroot, verkleint, verplaatst of geen uitspraak. Alleen invullen als je een knelpunt noemt."),
    ("", "• Instrumenten: noteer de ID's, bijvoorbeeld 'RVO-WBSO', of 'geen'. Kun je het niet beoordelen, schrijf dan 'niet te beoordelen'."),
    ("", "• Een instrument noem je als het signaal een concrete activiteit beschrijft waarvoor dit instrument een te onderzoeken route is. Een NGF-project is geen loket."),
    ("", "• Kernfeit 1 en 2: één of twee feiten uit de bron die jouw keuze dragen. Kort, in je eigen woorden."),
    ("", "• Zekerheid: hoe zeker je bent van je labels voor dit signaal: hoog, middel of laag."),
    ("", ""),
    ("kop", "Over de selectie"),
    ("", "• De 30 signalen staan in willekeurige volgorde. Een deel hoort bij de voedseltransitie, een deel niet."),
    ("", "• De lijsten met opgaven, knelpunten en instrumenten staan in de laatste drie tabbladen."),
    ("", "• Lever het ingevulde bestand in bij productontwerper."),
]

LABEL_COLUMNS = [
    ("Nr", 6, "tekst"),
    ("Titel", 38, "tekst"),
    ("Samenvatting", 60, "tekst"),
    ("Gebeurtenissen", 45, "tekst"),
    ("Bron en datum", 22, "tekst"),
    ("Link", 30, "tekst"),
    *[(f"{item[0]} {item[1]}", 14, "invoer") for item in OPGAVEN],
    ("Andere opgave of mechanisme", 24, "invoer"),
    ("Knelpunten (ID's of 'geen')", 18, "invoer"),
    ("Richting knelpunt", 16, "invoer"),
    ("Instrumenten (ID's, 'geen' of 'niet te beoordelen')", 22, "invoer"),
    ("Kernfeit 1", 30, "invoer"),
    ("Kernfeit 2", 30, "invoer"),
    ("Zekerheid", 11, "invoer"),
    ("Opmerking", 30, "invoer"),
    ("Technisch: signaal-ID (niet wijzigen)", 20, "tekst"),
    ("Technisch: kaartversie (niet wijzigen)", 20, "tekst"),
]


# Database

def database_url(env_file: Path) -> str:
    url = os.environ.get("RADAR_RESEARCH_DATABASE_URL", "").strip()
    if url:
        return url
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == "RADAR_RESEARCH_DATABASE_URL":
                return value.strip().strip('"').strip("'")
    raise SystemExit(f"RADAR_RESEARCH_DATABASE_URL ontbreekt (omgeving of {env_file}).")


def connect(url: str):
    import psycopg

    connection = psycopg.connect(url)
    connection.read_only = True
    return connection


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


@dataclass
class Candidate:
    signal_card_id: str
    card_version_id: str
    outcome: str
    probabilities: dict[str, float]
    complete: bool
    card: dict = field(default_factory=dict)
    group: str = ""
    reason: str = ""

    @property
    def max_con(self) -> float:
        return max((self.probabilities.get(item) or 0.0 for item in CON_IDS), default=0.0)

    @property
    def event_types(self) -> set[str]:
        return {_value(event.get("event_type")) for event in self.card.get("event_mentions") or [] if isinstance(event, dict)}


def load_candidates(cursor) -> list[Candidate]:
    cursor.execute(
        """SELECT DISTINCT ON (signal_card_id) signal_card_id, card_version_id, result_payload
           FROM signal_triage_runs
           WHERE status = 'succeeded' AND result_payload IS NOT NULL
           ORDER BY signal_card_id, created_at DESC"""
    )
    candidates = []
    for signal_card_id, card_version_id, payload in cursor.fetchall():
        result = _json(payload) or {}
        probabilities = {
            key: float(value) for key, value in (result.get("probabilities") or {}).items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }
        coverage = result.get("coverage") or {}
        candidates.append(Candidate(
            signal_card_id=signal_card_id,
            card_version_id=card_version_id,
            outcome=str(result.get("outcome") or ""),
            probabilities=probabilities,
            complete=bool(coverage.get("complete", True)),
        ))
    ids = [item.signal_card_id for item in candidates]
    cards = load_cards(cursor, ids)
    for item in candidates:
        item.card = cards.get(item.signal_card_id) or {}
    return [item for item in candidates if item.card]


def load_cards(cursor, ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    cursor.execute(
        """SELECT DISTINCT ON (result_payload ->> 'signal_card_id') result_payload ->> 'signal_card_id', result_payload
           FROM signal_card_runs
           WHERE status = 'succeeded' AND result_payload ->> 'signal_card_id' = ANY(%s)
           ORDER BY result_payload ->> 'signal_card_id', created_at DESC""",
        (ids,),
    )
    cards = {card_id: _json(payload) for card_id, payload in cursor.fetchall()}
    # Een menselijke correctie van de kaart gaat voor op het origineel.
    cursor.execute(
        """SELECT DISTINCT ON (subject_id) subject_id, content
           FROM review_subject_versions
           WHERE subject_type = 'signal_card' AND subject_id = ANY(%s)
           ORDER BY subject_id, version_number DESC""",
        (ids,),
    )
    for card_id, content in cursor.fetchall():
        content = _json(content)
        if isinstance(content, dict) and content:
            cards[card_id] = content
    return cards


# Selectie

def _title_key(card: dict) -> str:
    return re.sub(r"[^a-z0-9]+", "", _value(card.get("title")).lower())[:80]


def select(candidates: list[Candidate], rng: random.Random, relevant: int = 20, negative: int = 10, doubt: int = 4) -> list[Candidate]:
    pools = {
        "haakt_aan": [item for item in candidates if item.outcome == "haakt_aan" and item.complete],
        "twijfel": [item for item in candidates if item.outcome == "onvoldoende_informatie" and item.complete],
        "negatief": [item for item in candidates if item.outcome == "geen_aansluiting_aangetoond" and item.complete],
    }
    for pool in pools.values():
        rng.shuffle(pool)
    chosen: list[Candidate] = []
    used_ids: set[str] = set()
    used_titles: set[str] = set()

    def take(item: Candidate, group: str, reason: str) -> bool:
        title = _title_key(item.card)
        if item.signal_card_id in used_ids or (title and title in used_titles):
            return False
        item.group, item.reason = group, reason
        chosen.append(item)
        used_ids.add(item.signal_card_id)
        if title:
            used_titles.add(title)
        return True

    def free(pool: str) -> list[Candidate]:
        return [item for item in pools[pool] if item.signal_card_id not in used_ids]

    # 1. Spreiding over lenzen: een paar financierings- en regelgevingssignalen.
    for event_type, quota in (("financing", 3), ("regulatory", 3)):
        options = sorted((item for item in free("haakt_aan") if event_type in item.event_types), key=lambda item: -item.max_con)
        taken = 0
        for item in options:
            if taken >= quota:
                break
            taken += take(item, "relevant", f"spreiding: {event_type}")
    # 2. Twijfelgevallen van de triage.
    taken = 0
    for item in free("twijfel"):
        if taken >= doubt:
            break
        taken += take(item, "twijfel", "triage twijfelde")
    # 3. Rondgang over de opgaven: per opgave de hoogste kans.
    target = relevant
    while sum(item.group in ("relevant", "twijfel") for item in chosen) < target:
        progress = False
        for con in CON_IDS:
            if sum(item.group in ("relevant", "twijfel") for item in chosen) >= target:
                break
            options = sorted(free("haakt_aan"), key=lambda item: -(item.probabilities.get(con) or 0.0))
            for item in options:
                if take(item, "relevant", f"hoogste kans {con}"):
                    progress = True
                    break
        if not progress:
            break
    # Te weinig relevante kaarten: vul aan met twijfelgevallen.
    for item in free("twijfel"):
        if sum(item.group in ("relevant", "twijfel") for item in chosen) >= target:
            break
        take(item, "twijfel", "aanvulling: te weinig relevante kaarten")
    # 4. Negatieve set: de helft lijkt op relevant (hoogste opgavekans), de rest willekeurig.
    hard = sorted(free("negatief"), key=lambda item: -item.max_con)
    taken = 0
    for item in hard:
        if taken >= negative // 2:
            break
        taken += take(item, "negatief", "lijkt relevant: hoogste opgavekans")
    for item in free("negatief"):
        if sum(item.group == "negatief" for item in chosen) >= negative:
            break
        take(item, "negatief", "willekeurig")
    rng.shuffle(chosen)
    return chosen


# Weergave van een kaart

def _value(value) -> str:
    if isinstance(value, dict):
        value = value.get("value", value.get("text"))
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.upper() in {"UNKNOWN", "NOT_APPLICABLE", "NONE"} else text


def _summary(card: dict) -> str:
    sentences = [_value(item.get("text")) for item in card.get("summary_sentences") or [] if isinstance(item, dict)]
    text = " ".join(sentence for sentence in sentences if sentence) or _value(card.get("summary"))
    return text[:1500]


def _events(card: dict) -> str:
    lines = []
    for event in (card.get("event_mentions") or [])[:6]:
        if not isinstance(event, dict):
            continue
        parts = [_value(event.get("event_type")), _value(event.get("statement_status")), _value(event.get("direction"))]
        change = _value(event.get("change"))
        organizations = ", ".join(
            name for name in (_value(org.get("name")) for org in event.get("organizations") or [] if isinstance(org, dict)) if name
        )
        line = " · ".join(part for part in parts if part)
        if change:
            line += f": {change}"
        if organizations:
            line += f" ({organizations})"
        lines.append(f"• {line}")
    return "\n".join(lines)


def _source(card: dict) -> tuple[str, str]:
    source = card.get("source") or {}
    url = _value(source.get("url"))
    host = re.sub(r"^www\.", "", re.sub(r"^https?://", "", url).split("/")[0]) if url else ""
    published = _value(source.get("published_at"))[:10]
    return f"{host} {published}".strip(), url


def _passages(card: dict) -> list[tuple[str, str]]:
    passages = [item for item in card.get("passages") or [] if isinstance(item, dict) and _value(item.get("text"))]
    referenced: list[str] = []
    for sentence in card.get("summary_sentences") or []:
        if isinstance(sentence, dict):
            referenced.extend(str(ref) for ref in sentence.get("evidence_refs") or [])
    order = sorted(passages, key=lambda item: (str(item.get("id")) not in referenced, passages.index(item)))
    return [(str(item.get("id")), _value(item.get("text"))[:MAX_PASSAGE_CHARS]) for item in order[:MAX_PASSAGES]]


# XLSX zonder externe bibliotheek

_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _column(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _cell(ref: str, value, style: int) -> str:
    if value is None or value == "":
        return f'<c r="{ref}" s="{style}"/>'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    text = escape(_ILLEGAL.sub("", str(value))[:32000])
    return f'<c r="{ref}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{text}</t></is></c>'


def _sheet_xml(sheet: dict) -> str:
    rows = sheet["rows"]
    styles = sheet.get("styles") or []
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">']
    freeze = sheet.get("freeze")
    if freeze:
        col, row = freeze
        top_left = f"{_column(col)}{row + 1}"
        pane = "bottomRight" if col and row else "bottomLeft" if row else "topRight"
        split = (f'xSplit="{col}" ' if col else "") + (f'ySplit="{row}" ' if row else "")
        parts.append(f'<sheetViews><sheetView workbookViewId="0"><pane {split}topLeftCell="{top_left}" '
                     f'activePane="{pane}" state="frozen"/><selection pane="{pane}"/></sheetView></sheetViews>')
    parts.append('<sheetFormatPr defaultRowHeight="15"/>')
    widths = sheet.get("widths") or []
    if widths:
        parts.append("<cols>" + "".join(
            f'<col min="{i + 1}" max="{i + 1}" width="{width}" customWidth="1"/>' for i, width in enumerate(widths)
        ) + "</cols>")
    parts.append("<sheetData>")
    for r, row in enumerate(rows, start=1):
        row_styles = styles[r - 1] if r - 1 < len(styles) else None
        cells = []
        for c, value in enumerate(row):
            style = row_styles[c] if isinstance(row_styles, list) and c < len(row_styles) else (row_styles or 0)
            cells.append(_cell(f"{_column(c)}{r}", value, style))
        parts.append(f'<row r="{r}">' + "".join(cells) + "</row>")
    parts.append("</sheetData>")
    validations = sheet.get("validations") or []
    if validations:
        parts.append(f'<dataValidations count="{len(validations)}">')
        for sqref, options in validations:
            formula = escape('"' + ",".join(options) + '"')
            parts.append(f'<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="{sqref}">'
                         f"<formula1>{formula}</formula1></dataValidation>")
        parts.append("</dataValidations>")
    parts.append("</worksheet>")
    return "".join(parts)


STYLES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="4"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
    '<font><b/><sz val="14"/><color rgb="FF154273"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><color rgb="FF154273"/><name val="Calibri"/></font></fonts>'
    '<fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FF154273"/><bgColor indexed="64"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFE8F4FB"/><bgColor indexed="64"/></patternFill></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="6">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf>'
    '<xf numFmtId="0" fontId="0" fillId="3" borderId="0" xfId="0" applyFill="1" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf>'
    '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
)
HEADER, WRAP, INPUT, TITLE, HEADING = 1, 2, 3, 4, 5


def write_xlsx(path: Path, sheets: list[dict]) -> None:
    sheet_entries = "".join(
        f'<sheet name="{escape(sheet["name"])}" sheetId="{i}" r:id="rId{i}"/>' for i, sheet in enumerate(sheets, start=1)
    )
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f"<sheets>{sheet_entries}</sheets></workbook>")
    relations = "".join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1)
    )
    relations += (f'<Relationship Id="rId{len(sheets) + 1}" '
                  'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>')
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, len(sheets) + 1)
    )
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" '
                     'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     '<Override PartName="/xl/styles.xml" '
                     'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                     f"{overrides}</Types>")
    root_relations = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                      'Target="xl/workbook.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_relations)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels",
                         '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                         f"{relations}</Relationships>")
        archive.writestr("xl/styles.xml", STYLES_XML)
        for i, sheet in enumerate(sheets, start=1):
            archive.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(sheet))


# Labelblad

def build_sheets(chosen: list[Candidate]) -> list[dict]:
    header = [name for name, _, _ in LABEL_COLUMNS]
    kinds = [kind for _, _, kind in LABEL_COLUMNS]
    label_rows, label_styles = [header], [HEADER]
    passage_rows, passage_styles = [["Nr", "Passage", "Tekst"]], [HEADER]
    for number, item in enumerate(chosen, start=1):
        source, url = _source(item.card)
        row = [number, _value(item.card.get("title")), _summary(item.card), _events(item.card), source, url]
        row += [""] * (len(header) - len(row) - 2) + [item.signal_card_id, item.card_version_id]
        label_rows.append(row)
        label_styles.append([INPUT if kind == "invoer" else WRAP for kind in kinds])
        for passage_id, text in _passages(item.card):
            passage_rows.append([number, passage_id, text])
            passage_styles.append(WRAP)
    last = len(chosen) + 1
    con_start = 6
    validations = [(f"{_column(con_start)}2:{_column(con_start + len(OPGAVEN) - 1)}{last}", ["ja", "nee", "twijfel"])]
    validations.append((f"{_column(header.index('Richting knelpunt'))}2:{_column(header.index('Richting knelpunt'))}{last}",
                        ["vergroot", "verkleint", "verplaatst", "geen uitspraak"]))
    validations.append((f"{_column(header.index('Zekerheid'))}2:{_column(header.index('Zekerheid'))}{last}", ["hoog", "middel", "laag"]))
    uitleg_styles = [TITLE if kind == "titel" else HEADING if kind == "kop" else WRAP for kind, _ in UITLEG]
    return [
        {"name": "Uitleg", "rows": [[text] for _, text in UITLEG], "styles": uitleg_styles, "widths": [120]},
        {"name": "Labels", "rows": label_rows, "styles": label_styles, "widths": [width for _, width, _ in LABEL_COLUMNS],
         "freeze": (2, 1), "validations": validations},
        {"name": "Passages", "rows": passage_rows, "styles": passage_styles, "widths": [6, 12, 120], "freeze": (0, 1)},
        {"name": "Opgaven", "rows": [["ID", "Naam", "Betekenis"]] + [list(item) for item in OPGAVEN],
         "styles": [HEADER] + [WRAP] * len(OPGAVEN), "widths": [10, 40, 80], "freeze": (0, 1)},
        {"name": "Knelpunten", "rows": [["ID", "Naam", "Domein"]] + [list(item) for item in KNELPUNTEN],
         "styles": [HEADER] + [WRAP] * len(KNELPUNTEN), "widths": [8, 90, 16], "freeze": (0, 1)},
        {"name": "Instrumenten", "rows": [["ID", "Naam", "Soort"]] + [list(item) for item in INSTRUMENTEN],
         "styles": [HEADER] + [WRAP] * len(INSTRUMENTEN), "widths": [28, 70, 24], "freeze": (0, 1)},
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uit", type=Path, required=True, help="Pad voor het labelblad (.xlsx).")
    parser.add_argument("--env-bestand", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--zaad", type=int, default=20261001, help="Vast startgetal voor een herhaalbare selectie.")
    args = parser.parse_args(argv)

    with connect(database_url(args.env_bestand)) as connection, connection.cursor() as cursor:
        candidates = load_candidates(cursor)
    chosen = select(candidates, random.Random(args.zaad))
    if not chosen:
        print("Geen geschikte signaalkaarten met een triage-uitkomst gevonden.")
        return 1
    write_xlsx(args.uit, build_sheets(chosen))
    key_path = args.uit.with_name(args.uit.stem + "-sleutel.json")
    key = {
        "doel": "Selectiesleutel bij het labelblad duiding. Niet aan de specialist geven.",
        "gemaakt_op": datetime.now(timezone.utc).isoformat(),
        "zaad": args.zaad,
        "kandidaten": len(candidates),
        "signalen": [
            {"nr": number, "signal_card_id": item.signal_card_id, "card_version_id": item.card_version_id,
             "groep": item.group, "reden": item.reason}
            for number, item in enumerate(chosen, start=1)
        ],
    }
    key_path.write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
    groups = {name: sum(item.group == name for item in chosen) for name in ("relevant", "twijfel", "negatief")}
    print(f"Geschreven: {args.uit} en {key_path}")
    print(f"- {len(chosen)} signalen uit {len(candidates)} kandidaten: {groups}")
    if len(chosen) < 30:
        print("- Let op: minder dan 30 signalen. Er zijn te weinig kaarten met een passende triage-uitkomst.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
