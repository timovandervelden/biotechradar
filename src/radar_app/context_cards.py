"""Contextkaarten volgens `contextkaart-v1`: knelpunten- en instrumentenkaart.

Het contract staat in docs/contracts/nieuwe-pipeline/08-contextkaarten-en-codeboek.md.
De validator is puur Python; alleen het inlezen van YAML gebruikt PyYAML.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable

from .kaartenset import pad

SCHEMA_VERSION = "contextkaart-v1"
# De transitiekaart heeft geen eigen kaartbestand.
CARD_LISTS = {"transitiekaart": "codes", "knelpuntenkaart": "knelpunten", "instrumentenkaart": "instrumenten"}
CARD_FILES = {"knelpuntenkaart": "knelpuntenkaart.yaml", "instrumentenkaart": "instrumentenkaart.yaml"}
# Beide kaarten staan samen in de domeinmap; de kaartenset noemt waar.
DEFAULT_CARD_DIRECTORY = pad("knelpuntenkaart").parent

VALUE_STATES = ("KNOWN", "UNKNOWN", "NOT_APPLICABLE", "NOT_SPECIFIED", "VARIES", "CONFLICT")
FILE_STATUS = ("concept", "beoordeeld", "vastgesteld")
REVIEW_STATUS = ("concept", "beoordeeld", "vastgesteld", "afgewezen")
PROVENANCE_GROUPS = ("bron", "kaart", "voorstel_agent")
EXEMPT_FROM_PROVENANCE = {"id", "soort", "aliassen", "herkomst", "review"}
MAX_TEXT = 300
MAX_PASSAGE = 1500

BOTTLENECK_DOMAINS = ("voedsel", "groen_overig", "wit", "overkoepelend")
# Dezelfde soorten als mechanism.kind op de signaalkaart, zonder unknown en not_applicable.
MECHANISM_KINDS = ("regulatory", "money", "physical", "market", "people", "organization", "knowledge")
LEVELS = ("NL", "EU", "regionaal", "internationaal")
PHASES = ("verkennen", "ontwikkelen", "opschalen")

INSTRUMENT_KINDS = ("regeling", "ngf_project")
APPLICATION_ROUTES = ("ja", "consortium", "indirect", "nee")
DOMAINS = ("groen", "wit", "rood", "alle")
SUPPORT_FORMS = ("r_en_d_subsidie", "opschalingskapitaal", "risicokapitaal", "kennis_netwerk_uitvoering")
ACTIVITIES = ("onderzoek", "ontwikkeling", "pilot", "demonstratie", "testen", "investering", "samenwerking", "kennis_en_netwerk")
ORDERS_OF_MAGNITUDE = ("<0,5", "0,5-5", "5-30", ">30")
REGIONS = ("NL", "EU", "buiten-EU")
INSTRUMENT_STATUS = ("open", "gesloten", "tijdelijk_gesloten", "deels_gesloten", "gepland", "afgerond", "doorlopend")
CONDITION_AXES = ("regio", "fase", "activiteit", "doelgroep", "samenwerking", "kosten", "looptijd", "bedrag", "timing", "thema", "overig")
CONDITION_RULES = ("in", "=", ">=", "<=", "tekst")
CONDITION_USE = ("voorselectie", "verificatie")

ID_PATTERNS = {
    "knelpuntenkaart": re.compile(r"^K[GOW]\d{1,2}$"),
    "instrumentenkaart": re.compile(r"^(RVO|NGF)-[A-Z0-9]+(-[A-Z0-9]+)*$"),
}
SOURCE_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
RULE_ID = re.compile(r"^R\d+$")
CONDITION_ID = re.compile(r"^C\d+$")
# Een toets van een voorwaarde heeft drie uitkomsten; 'zegt er niets over' hoort bij onbekend, niet bij nee.
UNKNOWN_IN_NO_CRITERION = re.compile(r"\bzegt( er)? niets\b|\bnoemt geen\b|\bnoemt (het|de) [^.]* niet\b", re.IGNORECASE)
# Herkomst hoort in het bronveld, niet in de lopende tekst.
PROVENANCE_IN_TEXT = re.compile(r"\b(volgens|zie)\s+(de\s+)?(slide|dia|pagina|p\.)|\bslide\s*\d", re.IGNORECASE)
# In deze velden mag een bron wel genoemd worden.
SOURCE_TALK_ALLOWED = {"noot", "onbekendheden", "bron", "bronnen", "review", "opmerking", "passage", "tekst", "document", "plek", "titel"}


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def error(self, where: str, message: str) -> None:
        self.errors.append(f"{where}: {message}")

    def warn(self, where: str, message: str) -> None:
        self.warnings.append(f"{where}: {message}")

    @property
    def ok(self) -> bool:
        return not self.errors


def is_state(value: Any) -> bool:
    """Een toestand zonder waarde, zoals {value_state: UNKNOWN, noot: ...}."""
    return isinstance(value, dict) and "value_state" in value and "waarde" not in value


def plain_value(value: Any) -> Any:
    """De waarde zelf; None bij een toestand zonder waarde."""
    if isinstance(value, dict) and "value_state" in value:
        return value.get("waarde")
    return value


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


# Basiscontroles. Iedere controle krijgt (report, where, value, key).

Check = Callable[[Report, str, Any, str], None]


def text(max_len: int = MAX_TEXT) -> Check:
    def check(report: Report, where: str, value: Any, key: str) -> None:
        if not isinstance(value, str) or not value.strip():
            report.error(where, "verwacht een niet-lege tekst.")
            return
        if len(value) > max_len:
            report.error(where, f"tekst is {len(value)} tekens; de grens is {max_len}.")
        if key not in SOURCE_TALK_ALLOWED and PROVENANCE_IN_TEXT.search(value):
            report.error(where, "herkomst staat in de lopende tekst; zet die in het bronveld.")
    return check


def text_or_number(report: Report, where: str, value: Any, key: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        report.error(where, "verwacht een jaar of een tekst.")
    elif isinstance(value, str):
        text()(report, where, value, key)


def boolean(report: Report, where: str, value: Any, key: str) -> None:
    if not isinstance(value, bool):
        report.error(where, "verwacht true of false.")


def a_date(report: Report, where: str, value: Any, key: str) -> None:
    if _as_date(value) is None:
        report.error(where, "verwacht een datum JJJJ-MM-DD.")


def date_or_text(report: Report, where: str, value: Any, key: str) -> None:
    if _as_date(value) is None:
        text()(report, where, value, key)


def one_of(allowed: tuple[str, ...]) -> Check:
    def check(report: Report, where: str, value: Any, key: str) -> None:
        if value not in allowed:
            report.error(where, f"'{value}' staat niet in de waardelijst {list(allowed)}.")
    return check


def list_of(item_check: Check, min_items: int = 0, unique: bool = True) -> Check:
    def check(report: Report, where: str, value: Any, key: str) -> None:
        if not isinstance(value, list):
            report.error(where, "verwacht een lijst.")
            return
        if len(value) < min_items:
            report.error(where, f"verwacht minstens {min_items} item(s).")
        seen = []
        for index, item in enumerate(value, start=1):
            item_check(report, f"{where}[{index}]", item, key)
            if unique and isinstance(item, (str, int)):
                if item in seen:
                    report.error(f"{where}[{index}]", f"'{item}' staat dubbel in de lijst.")
                seen.append(item)
    return check


def mapping(fields: dict[str, tuple[bool, Check]], allow_provenance: bool = False) -> Check:
    """Een object met vaste sleutels; (verplicht, controle) per sleutel."""
    def check(report: Report, where: str, value: Any, key: str) -> None:
        if not isinstance(value, dict):
            report.error(where, "verwacht een object.")
            return
        allowed = set(fields) | ({"herkomst"} if allow_provenance else set())
        for unknown in sorted(set(value) - allowed):
            report.error(where, f"onbekend veld '{unknown}'.")
        for name, (required, field_check) in fields.items():
            if name not in value or value[name] is None:
                if required:
                    report.error(where, f"verplicht veld '{name}' ontbreekt.")
                continue
            field_check(report, f"{where}.{name}", value[name], name)
        if allow_provenance and "herkomst" in value:
            one_of(PROVENANCE_GROUPS)(report, f"{where}.herkomst", value["herkomst"], "herkomst")
    return check


def state_check(report: Report, where: str, value: dict[str, Any]) -> None:
    allowed = {"value_state", "waarde", "noot"}
    for unknown in sorted(set(value) - allowed):
        report.error(where, f"onbekend veld '{unknown}' in een toestand.")
    state = value.get("value_state")
    if state not in VALUE_STATES:
        report.error(where, f"value_state '{state}' staat niet in {list(VALUE_STATES)}.")
        return
    if state != "KNOWN":
        note = value.get("noot")
        if not isinstance(note, str) or not note.strip():
            report.error(where, f"value_state {state} vraagt een korte noot.")
        else:
            text()(report, f"{where}.noot", note, "noot")
    if state == "KNOWN" and "waarde" not in value:
        report.error(where, "value_state KNOWN vraagt een waarde.")


@dataclass(frozen=True)
class Spec:
    name: str
    required: bool | Callable[[dict[str, Any]], bool]
    check: Check
    state: bool = False  # mag het veld een toestand zijn?


def _check_object(report: Report, where: str, item: dict[str, Any], specs: tuple[Spec, ...]) -> None:
    known = {spec.name for spec in specs} | {"id", "herkomst", "review"}
    for unknown in sorted(set(item) - known):
        report.error(where, f"onbekend veld '{unknown}'.")
    for spec in specs:
        required = spec.required(item) if callable(spec.required) else spec.required
        if spec.name not in item or item[spec.name] is None:
            if required:
                report.error(where, f"verplicht veld '{spec.name}' ontbreekt.")
            continue
        value = item[spec.name]
        field_where = f"{where}.{spec.name}"
        if isinstance(value, dict) and "value_state" in value:
            if not spec.state:
                report.error(field_where, "dit veld mag geen toestand zijn.")
                continue
            state_check(report, field_where, value)
            if "waarde" in value:
                spec.check(report, field_where, value["waarde"], spec.name)
            elif required and value.get("value_state") == "KNOWN":
                report.error(field_where, "verplicht veld zonder waarde.")
            continue
        spec.check(report, field_where, value, spec.name)
    _check_review(report, where, item.get("review"))
    _check_provenance(report, where, item, specs)


def _check_review(report: Report, where: str, review: Any) -> None:
    mapping({
        "status": (True, one_of(REVIEW_STATUS)),
        "door": (False, text()),
        "datum": (False, a_date),
        "opmerking": (False, text(600)),
    })(report, f"{where}.review", review, "review")


def _check_provenance(report: Report, where: str, item: dict[str, Any], specs: tuple[Spec, ...]) -> None:
    provenance = item.get("herkomst")
    if not isinstance(provenance, dict):
        report.error(where, "verplicht veld 'herkomst' ontbreekt of is geen object.")
        return
    spec_names = {spec.name for spec in specs}
    placed: dict[str, str] = {}
    for group, names in provenance.items():
        if group not in PROVENANCE_GROUPS:
            report.error(f"{where}.herkomst", f"onbekende groep '{group}'; kies uit {list(PROVENANCE_GROUPS)}.")
            continue
        if not isinstance(names, list):
            report.error(f"{where}.herkomst.{group}", "verwacht een lijst met veldnamen.")
            continue
        for name in names:
            if name not in spec_names or name in EXEMPT_FROM_PROVENANCE:
                report.error(f"{where}.herkomst.{group}", f"'{name}' is geen inhoudsveld van deze kaart.")
            elif name not in item:
                report.error(f"{where}.herkomst.{group}", f"'{name}' staat in herkomst maar niet in het object.")
            elif name in placed:
                report.error(f"{where}.herkomst", f"'{name}' staat in '{placed[name]}' en in '{group}'.")
            else:
                placed[name] = group
    for name, value in item.items():
        if name in EXEMPT_FROM_PROVENANCE or name not in spec_names or value is None or is_state(value):
            continue
        if name not in placed:
            report.error(f"{where}.herkomst", f"veld '{name}' heeft geen herkomst.")


# Samengestelde velden.

BORDERLINE_CASE = mapping({
    "situatie": (True, text()),
    "antwoord": (True, one_of(("ja", "nee"))),
    "waarom": (True, text()),
}, allow_provenance=True)

EXAMPLES = mapping({
    "past": (False, list_of(text())),
    "past_niet": (False, list_of(text())),
})

TEST_QUESTION = mapping({
    "vraag": (True, text()),
    "ja_als": (True, text()),
    "nee_als": (True, text()),
})


def borderline_cases(report: Report, where: str, value: Any, key: str) -> None:
    list_of(BORDERLINE_CASE, min_items=2)(report, where, value, key)
    if isinstance(value, list) and len(value) >= 2:
        answers = {case.get("antwoord") for case in value if isinstance(case, dict)}
        if len(answers) == 1:
            report.warn(where, "alle grensgevallen hebben hetzelfde antwoord; voeg een tegenvoorbeeld toe.")


def place_source(report: Report, where: str, value: Any, key: str) -> None:
    mapping({
        "document": (True, text()),
        "plek": (True, text()),
        "passage": (True, _passage_or_state),
    })(report, where, value, key)


def _passage_or_state(report: Report, where: str, value: Any, key: str) -> None:
    if isinstance(value, dict):
        state_check(report, where, value)
    else:
        text(MAX_PASSAGE)(report, where, value, "passage")


def condition(report: Report, where: str, value: Any, key: str) -> None:
    mapping({
        "id": (True, _condition_id),
        "as": (True, one_of(CONDITION_AXES)),
        "regel": (True, one_of(CONDITION_RULES)),
        "waarde": (False, _condition_value),
        "eenheid": (False, text()),
        "tekst": (True, text()),
        "gebruik": (True, one_of(CONDITION_USE)),
        "toets": (False, TEST_QUESTION),
        "value_state": (False, one_of(VALUE_STATES)),
        "noot": (False, text()),
        "bron": (True, list_of(text(), min_items=1)),
    }, allow_provenance=True)(report, where, value, key)
    if not isinstance(value, dict):
        return
    if value.get("regel") != "tekst" and "waarde" not in value:
        report.error(where, "een voorwaarde met regel in, =, >= of <= vraagt een waarde.")
    if value.get("gebruik") == "verificatie" and "toets" not in value:
        report.error(where, "een verificatievoorwaarde vraagt een toets (vraag, ja_als, nee_als).")
    if value.get("value_state") not in (None, "KNOWN") and "noot" not in value:
        report.error(where, "een voorwaarde met een onzekere toestand vraagt een noot.")


def _condition_id(report: Report, where: str, value: Any, key: str) -> None:
    if not isinstance(value, str) or not CONDITION_ID.fullmatch(value):
        report.error(where, "verwacht een ID als C1, C2.")


def _condition_value(report: Report, where: str, value: Any, key: str) -> None:
    if isinstance(value, list):
        list_of(text_or_number, min_items=1)(report, where, value, key)
    elif isinstance(value, bool) or not isinstance(value, (str, int, float)):
        report.error(where, "verwacht een getal, tekst of lijst.")


def instrument_source(report: Report, where: str, value: Any, key: str) -> None:
    mapping({
        "id": (True, _source_id),
        "soort": (True, text()),
        "titel": (True, text()),
        "url": (True, _url_or_state),
        "datum": (False, _date_or_state),
        "gecontroleerd_op": (True, a_date),
        "passages": (False, list_of(mapping({"id": (True, text()), "tekst": (True, text(MAX_PASSAGE))}))),
    })(report, where, value, key)


def _source_id(report: Report, where: str, value: Any, key: str) -> None:
    if not isinstance(value, str) or not SOURCE_ID.fullmatch(value):
        report.error(where, "verwacht een bron-ID in kleine letters, cijfers en streepjes.")


def _url_or_state(report: Report, where: str, value: Any, key: str) -> None:
    if isinstance(value, dict):
        state_check(report, where, value)
    elif not isinstance(value, str) or not value.startswith(("https://", "http://")):
        report.error(where, "verwacht een URL of een toestand.")


def _date_or_state(report: Report, where: str, value: Any, key: str) -> None:
    if isinstance(value, dict):
        state_check(report, where, value)
    else:
        a_date(report, where, value, key)


def bottleneck_instrument(report: Report, where: str, value: Any, key: str) -> None:
    mapping({
        "id": (False, text()),
        "naam": (False, text()),
        "relatie": (True, text()),
        "in_set": (True, boolean),
    }, allow_provenance=True)(report, where, value, key)
    if isinstance(value, dict):
        if value.get("in_set") is True and not value.get("id"):
            report.error(where, "een instrument in de set vraagt een id.")
        if value.get("in_set") is False and not value.get("naam"):
            report.error(where, "een instrument buiten de set vraagt een naam.")


# Velden per kaartsoort.

def _is_matchable(item: dict[str, Any]) -> bool:
    return item.get("matchbaar") is True


BOTTLENECK_SPECS = (
    Spec("naam", True, text()),
    Spec("omschrijving", True, text(600)),
    Spec("domein", True, one_of(BOTTLENECK_DOMAINS)),
    Spec("matchbaar", True, boolean),
    Spec("mechanisme", True, list_of(one_of(MECHANISM_KINDS), min_items=1), state=True),
    Spec("niveau", True, list_of(one_of(LEVELS), min_items=1), state=True),
    Spec("getroffen_actoren", True, list_of(text(), min_items=1), state=True),
    Spec("belemmerde_activiteit", True, list_of(text(), min_items=1), state=True),
    Spec("getroffen_fase", True, list_of(one_of(PHASES), min_items=1), state=True),
    Spec("herkenning", _is_matchable, list_of(text(), min_items=1)),
    Spec("geen_bewijs", False, list_of(text())),
    Spec("ja_als", _is_matchable, text()),
    Spec("nee_als", _is_matchable, text()),
    Spec("grensgevallen", _is_matchable, borderline_cases),
    Spec("verergert_als", False, list_of(text(), min_items=1)),
    Spec("verbetert_als", False, list_of(text(), min_items=1)),
    Spec("instrumenten", False, list_of(bottleneck_instrument)),
    Spec("transitie", False, list_of(text())),
    Spec("mogelijke_rvo_rol", False, text(), state=True),
    Spec("bron", True, place_source),
    Spec("peildatum", True, a_date, state=True),
    Spec("onbekendheden", True, list_of(text(600))),
)

INSTRUMENT_SPECS = (
    Spec("aliassen", True, list_of(text(), min_items=1)),
    Spec("naam", True, text()),
    Spec("soort", True, one_of(INSTRUMENT_KINDS)),
    Spec("aanvraagbaar", True, one_of(APPLICATION_ROUTES)),
    Spec("domein", True, list_of(one_of(DOMAINS), min_items=1)),
    Spec("programma", True, text(), state=True),
    Spec("beheerder", True, text(), state=True),
    Spec("uitvoerder", True, text(), state=True),
    Spec("rvo_rol", True, text(), state=True),
    Spec("aanvraagroute", True, text(), state=True),
    Spec("doel", True, text()),
    Spec("steunvorm", True, list_of(one_of(SUPPORT_FORMS), min_items=1), state=True),
    Spec("activiteit", True, list_of(one_of(ACTIVITIES), min_items=1), state=True),
    Spec("fase", True, list_of(one_of(PHASES), min_items=1), state=True),
    Spec("doelgroep", True, list_of(text(), min_items=1), state=True),
    Spec("ordegrootte", True, list_of(one_of(ORDERS_OF_MAGNITUDE), min_items=1), state=True),
    Spec("budget", True, text(), state=True),
    Spec("regio", True, list_of(one_of(REGIONS), min_items=1), state=True),
    Spec("thema", True, list_of(text(), min_items=1)),
    Spec("samenwerking_verplicht", True, one_of(("ja", "nee")), state=True),
    Spec("cofinanciering", True, one_of(("vereist", "niet_vereist")), state=True),
    Spec("voorwaarden", True, list_of(condition)),
    Spec("uitsluitingen", True, list_of(text())),
    Spec("status", True, one_of(INSTRUMENT_STATUS), state=True),
    Spec("status_geldig_op", True, a_date),
    Spec("open_tot", True, a_date, state=True),
    Spec("openstelling", True, text(), state=True),
    Spec("bronnen", True, list_of(instrument_source, min_items=1)),
    Spec("onbekendheden", True, list_of(text(600))),
    Spec("vragen_aan_bedrijf", False, list_of(text())),
    Spec("signaalvoorbeelden", False, EXAMPLES, state=True),
    Spec("transitie", False, list_of(text())),
)

SPECS = {"knelpuntenkaart": BOTTLENECK_SPECS, "instrumentenkaart": INSTRUMENT_SPECS}

FILE_SOURCE = mapping({
    "id": (True, _source_id),
    "titel": (True, text()),
    "uitgever": (True, text()),
    "datum": (True, date_or_text),
    "soort": (True, text()),
    "url": (True, _url_or_state),
    "noot": (False, text()),
})


def validate_card(data: Any, kind: str, report: Report | None = None) -> Report:
    """Controleer één kaartbestand zonder verwijzingen naar andere kaarten."""
    report = report or Report()
    if kind not in SPECS:
        raise ValueError(f"Onbekende kaartsoort: {kind}")
    if not isinstance(data, dict):
        report.error(kind, "het bestand moet een object zijn.")
        return report
    list_key = CARD_LISTS[kind]
    allowed = {"kaart", "schema_versie", "kaartversie", "peildatum", "status", "eigenaar", "bronnen", "regels", list_key}
    for unknown in sorted(set(data) - allowed):
        report.error(kind, f"onbekend veld '{unknown}' in de kop.")
    if data.get("kaart") != kind:
        report.error(kind, f"'kaart' moet '{kind}' zijn.")
    if data.get("schema_versie") != SCHEMA_VERSION:
        report.error(kind, f"'schema_versie' moet '{SCHEMA_VERSION}' zijn.")
    text()(report, f"{kind}.kaartversie", data.get("kaartversie"), "kaartversie")
    a_date(report, f"{kind}.peildatum", data.get("peildatum"), "peildatum")
    one_of(FILE_STATUS)(report, f"{kind}.status", data.get("status"), "status")
    owner = data.get("eigenaar")
    if isinstance(owner, dict):
        state_check(report, f"{kind}.eigenaar", owner)
    else:
        text()(report, f"{kind}.eigenaar", owner, "eigenaar")
    list_of(FILE_SOURCE, min_items=1)(report, f"{kind}.bronnen", data.get("bronnen"), "bronnen")
    if "regels" in data:
        _check_rules(report, f"{kind}.regels", data["regels"])

    items = data.get(list_key)
    if not isinstance(items, list) or not items:
        report.error(kind, f"'{list_key}' moet een niet-lege lijst zijn.")
        return report
    pattern = ID_PATTERNS[kind]
    seen: set[str] = set()
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            report.error(f"{kind}[{index}]", "verwacht een object.")
            continue
        item_id = item.get("id")
        where = f"{kind}.{item_id}" if isinstance(item_id, str) else f"{kind}[{index}]"
        if not isinstance(item_id, str) or not pattern.fullmatch(item_id):
            report.error(where, f"ongeldige ID '{item_id}'.")
        elif item_id in seen:
            report.error(where, "ID komt dubbel voor.")
        else:
            seen.add(item_id)
        _check_object(report, where, item, SPECS[kind])
        if kind == "knelpuntenkaart":
            _check_bottleneck_extras(report, where, item)
        else:
            _check_instrument_extras(report, where, item, data.get("peildatum"))
    _check_file_source_refs(report, kind, data, items)
    return report


def _check_rules(report: Report, where: str, rules: Any) -> None:
    rule = mapping({"id": (True, _rule_id), "tekst": (True, text()), "herkomst": (True, one_of(PROVENANCE_GROUPS))})
    list_of(rule, min_items=1)(report, where, rules, "regels")
    ids = [item.get("id") for item in rules if isinstance(item, dict)] if isinstance(rules, list) else []
    for duplicate in sorted({rule_id for rule_id in ids if ids.count(rule_id) > 1}):
        report.error(where, f"regel '{duplicate}' komt dubbel voor.")


def _rule_id(report: Report, where: str, value: Any, key: str) -> None:
    if not isinstance(value, str) or not RULE_ID.fullmatch(value):
        report.error(where, "verwacht een ID als R1, R2.")


def _check_bottleneck_extras(report: Report, where: str, item: dict[str, Any]) -> None:
    if item.get("matchbaar") is True and not (item.get("verergert_als") and item.get("verbetert_als")):
        report.warn(where, "matchbaar knelpunt zonder 'verergert_als' en 'verbetert_als'; de richting is dan niet te toetsen.")


def _check_instrument_extras(report: Report, where: str, item: dict[str, Any], file_date: Any) -> None:
    if item.get("soort") == "ngf_project" and item.get("aanvraagbaar") != "nee":
        report.error(where, "een NGF-project is geen loket; 'aanvraagbaar' moet 'nee' zijn.")
    source_ids = {source.get("id") for source in item.get("bronnen") or [] if isinstance(source, dict)}
    condition_ids: set[str] = set()
    for index, cond in enumerate(item.get("voorwaarden") or [], start=1):
        if not isinstance(cond, dict):
            continue
        if cond.get("id") in condition_ids:
            report.error(f"{where}.voorwaarden[{index}]", f"ID '{cond.get('id')}' komt dubbel voor.")
        condition_ids.add(cond.get("id"))
        for ref in cond.get("bron") or []:
            if ref not in source_ids:
                report.error(f"{where}.voorwaarden[{index}].bron", f"'{ref}' staat niet in de bronnen van dit instrument.")
    for index, cond in enumerate(item.get("voorwaarden") or [], start=1):
        no_criterion = ((cond.get("toets") or {}).get("nee_als") if isinstance(cond, dict) else None) or ""
        if isinstance(no_criterion, str) and UNKNOWN_IN_NO_CRITERION.search(no_criterion):
            report.warn(f"{where}.voorwaarden[{index}].toets.nee_als",
                        "lijkt 'de bron zegt er niets over' te bevatten; dat is de uitkomst onbekend, niet nee.")
    status = plain_value(item.get("status"))
    closing = _as_date(plain_value(item.get("open_tot")))
    reference = _as_date(file_date)
    if status == "open" and closing and reference and closing < reference:
        report.warn(where, f"status open, maar open_tot {closing.isoformat()} ligt vóór de peildatum: verlopen volgens kaart.")


def _check_file_source_refs(report: Report, kind: str, data: dict[str, Any], items: list[Any]) -> None:
    if kind == "instrumentenkaart":
        return
    file_sources = {source.get("id") for source in data.get("bronnen") or [] if isinstance(source, dict)}
    for item in items:
        if not isinstance(item, dict):
            continue
        source = item.get("bron")
        document = source.get("document") if isinstance(source, dict) and "value_state" not in source else None
        if document and document not in file_sources:
            report.error(f"{kind}.{item.get('id')}.bron", f"document '{document}' staat niet in 'bronnen' van de kop.")


def validate_cards(cards: dict[str, Any]) -> Report:
    """Controleer de aanwezige kaarten en hun onderlinge verwijzingen."""
    report = Report()
    for kind, data in cards.items():
        validate_card(data, kind, report)
    ids = {
        kind: {item.get("id") for item in (data or {}).get(CARD_LISTS[kind]) or [] if isinstance(item, dict)}
        for kind, data in cards.items()
        if isinstance(data, dict)
    }
    instrument_ids = ids.get("instrumentenkaart")
    _check_unique_aliases(report, cards.get("instrumentenkaart"))
    for kind, data in cards.items():
        if not isinstance(data, dict):
            continue
        for item in data.get(CARD_LISTS[kind]) or []:
            if not isinstance(item, dict):
                continue
            where = f"{kind}.{item.get('id')}"
            if kind == "knelpuntenkaart" and instrument_ids is not None:
                linked = [link.get("id") for link in item.get("instrumenten") or [] if isinstance(link, dict) and link.get("in_set")]
                _check_refs(report, f"{where}.instrumenten", linked, instrument_ids, "instrumentenkaart")
    return report


def _check_unique_aliases(report: Report, card: Any) -> None:
    owners: dict[str, str] = {}
    for item in (card or {}).get("instrumenten") or [] if isinstance(card, dict) else []:
        if not isinstance(item, dict):
            continue
        for alias in item.get("aliassen") or []:
            if alias in owners and owners[alias] != item.get("id"):
                report.error(f"instrumentenkaart.{item.get('id')}.aliassen",
                             f"alias '{alias}' hoort ook bij {owners[alias]}; een alias wijst naar één instrument.")
            owners.setdefault(alias, item.get("id"))


def _check_refs(report: Report, where: str, refs: Any, known: set[Any], card: str) -> None:
    for ref in refs or []:
        if ref not in known:
            report.error(where, f"'{ref}' bestaat niet in de {card}.")


def load_card_file(path: Path) -> Any:
    try:
        import yaml  # alleen nodig voor het importformaat
    except ImportError as error:
        raise ContextCardError("PyYAML ontbreekt. Installeer requirements-new-pipeline.txt.") from error

    with Path(path).open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_context_cards(directory: Path = DEFAULT_CARD_DIRECTORY) -> dict[str, Any]:
    """Lees de aanwezige kaartbestanden uit een map."""
    cards = {}
    for kind, filename in CARD_FILES.items():
        path = Path(directory) / filename
        if path.exists():
            cards[kind] = load_card_file(path)
    return cards


class ContextCardError(ValueError):
    """De contextkaarten ontbreken of voldoen niet aan het contract."""

