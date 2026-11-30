"""De innovatie van een ontwikkeling: het anker waarop de keten signalen en ontwikkelingen koppelt (besluit productontwerper, 9 november 2026).

- De poort kiest per signaal innovaties uit de lijst van het domein: technologieën (TF, type technologisch) en innovaties van de
  andere typen (IN). Technologie is een type, geen eigen pad.
- De geldende innovatie van een ontwikkeling: het oordeel van de mens (`content.innovatie`, ook "bewust geen"), anders het voorstel
  uit de innovaties van haar signalen, anders geen. Filter, akkoord en scherm lezen alleen die regel.
- De volgorde telt (besluit productontwerper, 10 november 2026). De eerste id is de hoofdinnovatie, het anker; de rest, hoogstens twee, "raakt
  ook". Raakt ook staat op de kaart en telt mee in zoeken en filteren, verder nergens.
- Een ondersteunende technologie (zoals opschalingscapaciteit) telt niet mee: zij raakt iedere ontwikkeling.
- Plaatsing: Jev kiest uit ontwikkelingen waarvan de hoofdinnovatie bij de innovaties van het signaal hoort, en uit ontwikkelingen
  zonder innovatie.
- Volgen of valideren: alleen signalen met de hoofdinnovatie krijgen akkoord; de rest blijft een voorstel.
- Ontdekstap: kernsignalen over verschillende innovaties zijn gemengd, behalve als de poort voor hen overwegend een type uit
  `innovatie.vrijstelling_gemengd` koos.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterable, Literal, Mapping, NotRequired, Sequence, TypedDict

from ..kaart_context import TECHNOLOGIE_TYPE, huidige_kaartenset
from ..triage_regel import GEEN_INNOVATIE, INNOVATIES, Poort


@dataclass(frozen=True, slots=True)
class Innovatie:
    id: str
    naam: str
    type: str
    ondersteunend: bool
    trefwoorden: tuple[str, ...]


class Waarde(TypedDict):
    """De innovatie van een ontwikkeling zoals opgeslagen (`content.innovatie`) en getoond. Lege `ids` met herkomst mens: bewust geen."""
    ids: list[str]
    herkomst: Literal["mens", "voorstel"]
    basis: NotRequired[dict[str, Any]]


LIJST: dict[str, Innovatie] = {i["id"]: Innovatie(i["id"], i["naam"], i["type"], bool(i["ondersteunend"]), tuple(i["trefwoorden"])) for i in INNOVATIES}
VRIJSTELLING_GEMENGD: frozenset[str] = frozenset(huidige_kaartenset().transitiekaart["innovatie"]["vrijstelling_gemengd"]["typen"])
MAX_PER_ONTWIKKELING = 3
# Het voorstel vraagt minstens zoveel signalen met een inhoudelijke innovatie; een innovatie telt mee vanaf dit aandeel.
VOORSTEL_MIN_SIGNALEN = 2
VOORSTEL_AANDEEL = 1 / 3
# Een nieuw voorstel is gemengd als geen innovatie bij minstens dit aandeel van de kernsignalen met innovatie staat.
GEMENGD_AANDEEL = 2 / 3
GEEN = "geen"


def lijst(type: str | None = None) -> list[Innovatie]:
    """Alle innovaties uit de lijst van het domein, of die van één type, in kaartvolgorde."""
    return [i for i in LIJST.values() if type is None or i.type == type]


def namen(ids: Iterable[str]) -> list[str]:
    """De namen bij de ids; een onbekend id blijft het id."""
    return [LIJST[i].naam if i in LIJST else i for i in ids]


def technologieen(ids: Iterable[str]) -> list[str]:
    return [i for i in ids if i in LIJST and LIJST[i].type == TECHNOLOGIE_TYPE]


def inhoudelijk(ids: Iterable[str] | None) -> list[str]:
    return [i for i in ids or [] if i in LIJST and not LIJST[i].ondersteunend]


def trefwoorden() -> list[str]:
    """Alle trefwoorden van de lijst, in kleine letters."""
    return [w.lower() for i in LIJST.values() for w in i.trefwoorden]


def gedeeld(a: Iterable[str], b: Iterable[str]) -> bool:
    return bool(set(inhoudelijk(a)) & set(inhoudelijk(b)))


def hoofd(ids: Sequence[str]) -> str | None:
    """De hoofdinnovatie: de eerste id, als die inhoudelijk is. Een ondersteunende technologie is nooit het anker."""
    return ids[0] if inhoudelijk(ids[:1]) else None


def raakt_ook(ids: Sequence[str]) -> list[str]:
    return inhoudelijk(ids[1:])


def van(baseline: Mapping[str, Any]) -> Waarde | None:
    """De innovatie die de mens bevestigde, of None. Een lege lijst betekent: bewust geen vaste innovatie."""
    waarde = (baseline.get("content") or {}).get("innovatie")
    return waarde if isinstance(waarde, dict) and isinstance(waarde.get("ids"), list) else None


def voorstel(poorten: Sequence[Poort]) -> Waarde | None:
    """Voorstel uit de innovaties van de signalen: elke inhoudelijke innovatie bij minstens een derde van de signalen met innovatie."""
    lijsten = [inhoudelijk(p["innovaties"]) for p in poorten]
    met = sum(1 for ids in lijsten if ids)
    if met < VOORSTEL_MIN_SIGNALEN:
        return None
    stemmen = Counter(i for ids in lijsten for i in ids)
    ids = [i for i, n in stemmen.most_common() if n >= met * VOORSTEL_AANDEEL][:MAX_PER_ONTWIKKELING]
    return {"ids": ids, "herkomst": "voorstel", "basis": {"signalen": met, "stemmen": dict(stemmen)}} if ids else None


def geldend(baseline: Mapping[str, Any], poorten: Sequence[Poort]) -> list[str]:
    """De ids die voor een ontwikkeling gelden: het oordeel van de mens (ook bewust geen), anders het voorstel, anders leeg."""
    waarde = van(baseline) or voorstel(poorten) or {}
    return list(waarde.get("ids") or [])


def van_view(view: Mapping[str, Any]) -> Waarde | None:
    """De innovatie zoals het overzicht haar toont: bevestigd, anders het voorstel."""
    return view.get("innovatie") or view.get("innovatie_voorstel") or None


def normaliseer(raw: Any) -> Waarde | None:
    """Het oordeel van de mens: een lijst ids uit de lijst van het domein, de hoofdinnovatie eerst. Leeg of `null` haalt de
    innovatie weg. `GEEN` legt vast dat de ontwikkeling bewust geen vaste innovatie heeft (beleid of regels die meer innovaties
    raken): het voorstel uit de signalen telt dan niet mee en de plaatsing toetst ieder signaal tegen haar."""
    if raw is None or raw == []:
        return None
    if raw == GEEN:
        return {"ids": [], "herkomst": "mens"}
    if not isinstance(raw, list) or not all(isinstance(i, str) for i in raw):
        raise ValueError("Stuur de innovatie als lijst van id's uit de lijst van het domein, de hoofdinnovatie eerst, bijvoorbeeld [\"TF-07\"].")
    onbekend = [i for i in raw if i not in LIJST]
    if onbekend:
        raise ValueError(f"Onbekende innovatie: {', '.join(onbekend)}.")
    ids = list(dict.fromkeys(raw))
    if len(ids) > MAX_PER_ONTWIKKELING:
        raise ValueError(f"Kies één hoofdinnovatie en hoogstens {MAX_PER_ONTWIKKELING - 1} die zij ook raakt.")
    return {"ids": ids, "herkomst": "mens"}


def kandidaten(signaal: Sequence[str] | None, per_ontwikkeling: Mapping[str, Sequence[str]]) -> list[str]:
    """De ontwikkelingen waaruit Jev mag kiezen: zonder hoofdinnovatie, of met de hoofdinnovatie bij de innovaties van het signaal."""
    eigen = set(inhoudelijk(signaal))
    if not eigen:
        return list(per_ontwikkeling)
    return [b for b, ids in per_ontwikkeling.items() if hoofd(ids) is None or hoofd(ids) in eigen]


def akkoord(baseline: Mapping[str, Any], per_signaal: Mapping[str, Poort], voorstellen: set[str]) -> list[str]:
    """Bij volgen of valideren: de voorstellen waarvan de innovaties de hoofdinnovatie van de ontwikkeling bevatten (`geldend` over
    al haar signalen). Bewust geen, of geen voorstel: geen signaal krijgt akkoord; de mens beslist dan per signaal."""
    anker = hoofd(geldend(baseline, list(per_signaal.values())))
    return [c for c in sorted(voorstellen) if anker and c in per_signaal and anker in per_signaal[c]["innovaties"]]


def gemengd(kernsignalen: Sequence[Poort]) -> bool:
    """Ontdekstap: de kernsignalen van één voorstel wijzen op meer innovaties. Signalen zonder innovatie tellen niet mee.

    Vrijstelling: het type dat de poort strikt het vaakst koos onder de kernsignalen met een type staat in VRIJSTELLING_GEMENGD.
    Gelijke stand is geen vrijstelling.
    """
    typen = Counter(p["innovatietype"] for p in kernsignalen if p["innovatietype"] not in (None, GEEN_INNOVATIE))
    top = typen.most_common(2)
    if top and (len(top) == 1 or top[0][1] > top[1][1]) and top[0][0] in VRIJSTELLING_GEMENGD:
        return False
    lijsten = [set(ids) for ids in (inhoudelijk(p["innovaties"]) for p in kernsignalen) if ids]
    if len(lijsten) < VOORSTEL_MIN_SIGNALEN:
        return False
    stemmen = Counter(i for ids in lijsten for i in ids)
    return max(stemmen.values()) < len(lijsten) * GEMENGD_AANDEEL
