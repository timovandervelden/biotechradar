"""Regio van een signaal: Nederland, Europa, buiten Europa of onbekend. Eén regel voor de hele radar.

De woorden staan in de kaart `regio`; deze module past de regel toe, zonder AI. Bron is de hoofdgebeurtenis: de
gebeurtenis van de titel, of anders de eerste. Daarvan tellen vestiging en Nederlandse betrokkenheid van de organisaties,
gebeurtenislocatie en geldigheidsgebied. Noemt die niets, dan tellen de andere gebeurtenissen en de gebiedsonderwerpen.
De link met Nederland moet concreet zijn: een plek telt alleen als Nederland het enige land in die tekst is.
Nederland gaat voor Europa, Europa voor de rest van de wereld. Niets herkend: onbekend.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Literal, get_args

import yaml

from .kaartenset import pad

SCOPES = ("nl", "europa", "wereld", "onbekend")
RANG = {scope: rang for rang, scope in enumerate(SCOPES)}
KAART = yaml.safe_load(pad("regio").read_text(encoding="utf-8"))
LABELS: dict[str, str] = KAART["labels"]
_BETROKKEN = KAART["betrokkenheid"]
_JA = {w.lower() for w in _BETROKKEN["ja"]}
Stand = Literal["nederland", "internationaal"]
STANDEN: tuple[Stand, ...] = get_args(Stand)
_STAND = KAART["stand"]
STAND_LABELS: dict[str, str] = {s: _STAND["labels"][s] for s in STANDEN}
_NEGATIEF = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in _BETROKKEN["niet"]) + r")\b", re.I)


def _patroon(woorden: list[str]) -> re.Pattern[str]:
    codes = set(KAART["codes"])
    gewoon = sorted((w for w in woorden if w not in codes), key=len, reverse=True)
    hoofdletters = sorted((w.upper() for w in woorden if w in codes), key=len, reverse=True)
    delen = [f"(?i:{'|'.join(re.escape(w) for w in gewoon)})"] if gewoon else []
    delen += [re.escape(code) for code in hoofdletters]
    return re.compile(r"(?<![\w-])(?:" + "|".join(delen) + r")(?![\w-])")


_NEDERLAND = _patroon(KAART["nederland"])
_ORGANISATIES = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(n) for n in sorted(KAART["organisaties"], key=len, reverse=True)) + r")(?![\w-])", re.I)
FOCUS: list[str] = KAART["focus"]["volgorde"]
_LANDEN = [(scope, naam, _patroon(woorden)) for scope, namen in KAART["landen"].items() for naam, woorden in namen.items()]


def _tekst(waarde: Any, grens: int) -> str:
    if isinstance(waarde, dict):
        waarde = waarde.get("value", waarde.get("text"))
    if not isinstance(waarde, str) or waarde.strip().upper() == "UNKNOWN":
        return ""
    return waarde.strip()[:grens]


def _landen_in(tekst: str) -> set[str]:
    """De landen die een tekst noemt, zonder het algemene Europa."""
    return {naam for _, naam, patroon in _LANDEN if naam != KAART["algemeen"] and patroon.search(tekst)}


def _alleen_nederland(tekst: str) -> bool:
    """Noemt de tekst Nederland en geen ander land. Nederland als een van meer landen is niet concreet genoeg."""
    return bool(_NEDERLAND.search(tekst)) and not _landen_in(tekst)


def nederlandse_betrokkenheid(org: dict[str, Any]) -> str | None:
    """Waarom deze organisatie Nederlands telt, of None. Alleen het expliciete veld telt, nooit de naam.
    Ja telt niet als de vestiging een ander land noemt. Vrije tekst telt alleen met bewijs.
    Negatieve of onzekere tekst telt niet."""
    veld = org.get("dutch_involvement")
    waarde = veld
    if isinstance(veld, dict):
        waarde = veld.get("value") if veld.get("availability", "present") == "present" else None
    if waarde is True or isinstance(waarde, str) and waarde.strip().lower() in _JA:
        return None if _landen_in(_tekst(org.get("actor_jurisdiction"), 120)) else KAART["basis"]["organisatie"]
    if not isinstance(waarde, str) or not waarde.strip() or waarde.strip().upper() == "UNKNOWN" or _NEGATIEF.search(waarde):
        return None
    if isinstance(veld, dict) and veld.get("availability") == "present" and veld.get("evidence_refs"):
        return waarde
    return None


def nederlandse_partij(org: dict[str, Any]) -> bool:
    """Telt deze organisatie als Nederlandse partij: het expliciete veld, of een bekende Nederlandse organisatie uit de kaart."""
    naam = _tekst(org.get("name") or org.get("original_name"), 80)
    return bool(nederlandse_betrokkenheid(org) or naam and _ORGANISATIES.search(naam))


def _hoofdgebeurtenis(card: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any] | None:
    """De gebeurtenis waar de titel over gaat; zonder geldige verwijzing de eerste."""
    titel = card.get("title_parts") if isinstance(card.get("title_parts"), dict) else {}
    ref = titel.get("event_mention_id") or titel.get("event_ref")
    return next((e for e in events if ref and e.get("event_mention_id") == ref), events[0] if events else None)


def _bewijs(events: list[dict[str, Any]], subjects: list[Any]) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Plekken, organisaties met Nederlandse betrokkenheid en bekende Nederlandse organisaties uit deze gebeurtenissen."""
    organisaties = [org for e in events for org in e.get("organizations") or [] if isinstance(org, dict)]
    teksten = [_tekst(org.get("actor_jurisdiction"), 120) for org in organisaties]
    teksten += [_tekst(e.get(veld), 120) for e in events for veld in ("event_location", "validity_area")]
    # De gebiedsonderwerpen samen als één tekst: Nederland naast andere landen is niet concreet.
    teksten.append(", ".join(filter(None, (_tekst(s.get("value") or s.get("original_name"), 120) for s in subjects
                                           if isinstance(s, dict) and s.get("kind") == "geography"))))
    nederlands = [_tekst(org.get("name") or org.get("original_name"), 80) or KAART["basis"]["zonder_naam"]
                  for org in organisaties if nederlandse_betrokkenheid(org)]
    namen = [_tekst(org.get("name") or org.get("original_name"), 80) for org in organisaties]
    return tuple(t for t in teksten if t), tuple(nederlands), tuple(naam for naam in namen if naam and _ORGANISATIES.search(naam))


def regio(card: dict[str, Any]) -> dict[str, Any]:
    """Regio uit de signaalkaart, met de landen en de reden (`basis`). Een plek of partij in een bijzaak, zoals een
    congres in Amsterdam bij een toelating in het VK, telt niet zolang de hoofdgebeurtenis zelf een plek of partij noemt."""
    events = [e for e in card.get("event_mentions") or [] if isinstance(e, dict)]
    hoofd = _hoofdgebeurtenis(card, events)
    teksten, nederlands, bekend = _bewijs([hoofd] if hoofd else [], [])
    if not (teksten or nederlands or bekend):
        teksten, nederlands, bekend = _bewijs(events, card.get("subjects") or [])
    gevonden = _uit_teksten(teksten, nederlands, _tekst(card.get("title"), 300), bekend)
    # Een kopie: de aanroeper mag het resultaat aanpassen zonder de onthouden waarde te wijzigen.
    return {**gevonden, "countries": list(gevonden["countries"])}


def nederlands(card: dict[str, Any]) -> bool:
    return regio(card)["scope"] == "nl"


def stand(card: dict[str, Any], soort: str | None) -> Stand:
    """Telt dit signaal voor de Nederlandse stand of de internationale. Nederlands is een regio uit `stand.nederland`, of een
    beleid, regel of regeling van de EU zelf (geen lidstaat): een soort uit de triage in `stand.eu.soorten`."""
    gebied, eu = regio(card), _STAND["eu"]
    if gebied["scope"] in _STAND["nederland"]:
        return "nederland"
    if gebied["scope"] == "europa" and gebied["label"] == eu["land"] and soort in eu["soorten"]:
        return "nederland"
    return "internationaal"


@lru_cache(maxsize=8192)
def _uit_teksten(teksten: tuple[str, ...], nederlands: tuple[str, ...], titel: str, bekend: tuple[str, ...] = ()) -> dict[str, Any]:
    """De regio hangt alleen van deze teksten af. Het zoeken met ruim vijftig patronen kost de meeste tijd van een lijst;
    onthouden per kaartinhoud scheelt dat bij iedere aanvraag en iedere verversing."""
    nl, algemeen, basis = LABELS["nl"], KAART["algemeen"], KAART["basis"]

    def zoek(waarden: list[str]) -> dict[str, str]:
        gevonden: dict[str, str] = {}
        for tekst in waarden:
            if _alleen_nederland(tekst):
                gevonden.setdefault(nl, "nl")
            for scope, naam, patroon in _LANDEN:
                if patroon.search(tekst) and not (naam == algemeen and gevonden):
                    gevonden.setdefault(naam, scope)
        return gevonden

    gevonden = zoek(list(teksten))
    # Terugval: de kaart heeft geen vestiging of locatie. Kijk dan alleen naar de titel. De samenvatting noemt vaak
    # partners of markten elders; dat zegt weinig over waar het bedrijf zit.
    uit_titel = not gevonden and not nederlands and not bekend
    if uit_titel:
        gevonden = zoek([titel])
    if nederlands or bekend or nl in gevonden:
        scope = "nl"
    elif "europa" in gevonden.values():
        scope = "europa"
    elif gevonden:
        scope = "wereld"
    else:
        scope = "onbekend"
    landen = sorted(gevonden, key=lambda naam: (RANG[gevonden[naam]], naam == algemeen, naam))
    if (nederlands or bekend) and nl not in landen:
        landen.insert(0, nl)
    label = landen[0] if landen and scope != "onbekend" else LABELS[scope]
    if scope == "nl":
        reden = (basis["nl_organisaties"].format(namen=", ".join(dict.fromkeys(nederlands[:3]))) if nederlands
                 else basis["nl_plaats"] if nl in gevonden else basis["nl_bekend"].format(namen=", ".join(dict.fromkeys(bekend[:3]))))
    elif scope == "onbekend":
        reden = basis["onbekend"]
    else:
        reden = basis["plaats"]
    if uit_titel and scope != "onbekend":
        reden = basis["titel"]
    return {"scope": scope, "label": label, "scope_label": LABELS[scope], "countries": landen[:4], "basis": reden}
