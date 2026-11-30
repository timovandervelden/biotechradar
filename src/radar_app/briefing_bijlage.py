"""Summary, profiel onder de radar: de bijlage met Nederlandse innovaties die de radar nog niet kent. Code, geen model.

De bijlage kiest volgens `profielen.onder_de_radar` in de kaart briefing, streng: signalen uit de periode die aanhaken,
Nederlands zijn, een gebeurtenis uit `gebeurtenissen` hebben waarin een Nederlands bedrijf de vernieuwer is, een
inhoudelijke technologie hebben (triage, anders uit de signaalkaart via de trefwoorden van de lens), de gekozen opgave raken
en in geen ontwikkeling staan, of daar een nieuw bedrijf brengen. Volgorde uit `volgorde`, hoogstens
`per_bedrijf` per bedrijf en `aantal` in totaal. Ieder onderwerp krijgt de relevantie voor de opgave uit de transitiekaart.
"""

from __future__ import annotations

import re
from typing import Any, Callable, NamedTuple

from .briefing_keuze import Periode
from .kaartenset import KaartensetError
from .ontwikkelingen.plaatsing import RELEVANT_OUTCOME
from .ontwikkelingen.innovatie import inhoudelijk, technologieen
from .regio import nederlandse_partij

PROFIEL = "onder_de_radar"
NEDERLAND = "nl"
# De teksten van het profiel; PAGINA is het deel dat de pagina Summary toont.
PAGINA = ("laden", "kiezen", "knop", "geen", "bron", "bestandsnaam")
TEKSTEN = ("naam", "uitleg", "leeg", *PAGINA)
RELEVANTIE = ("kop", "tekst", "nieuw", "nieuw_bedrijf")

# De volgorde-sleutels die de kaart mag noemen; hoger is eerder.
RANG: dict[str, Callable[[dict[str, Any]], Any]] = {
    "technologie_nieuw": lambda o: bool(o["technologie_nieuw"]),
    "niet_geplaatst": lambda o: o["ontwikkeling"] is None,
    "laatste": lambda o: o["published_at"] or "",
}


class Radar(NamedTuple):
    """Wat de bijlage uit de radar en de kaarten leest.

    - `rijen`: de signalen met hun triage (plaatsing, `_relevant_rows`).
    - `cards`: de signaalkaarten van de Nederlandse kandidaten, voor de gebeurtenissen, de bedrijven en de technologieën.
    - `dekking`: per opgave de technologieën van de gevolgde ontwikkelingen.
    - `geplaatst`: per signaal de ontwikkelingen waar het in staat, elk met haar titel en signalen.
    - `teksten`: per signaal de datum en de tekst (titel en samenvatting), om te zien of een bedrijf eerder voorkwam.
    - `trefwoorden`: per technologie de trefwoorden uit de lens.
    - `deelopgaven`: per deelopgave haar naam, opgave en betekenis uit de transitiekaart.
    - `opgaven` en `technologieen`: de namen uit de kaarten."""
    rijen: list[dict[str, Any]]
    cards: dict[str, dict[str, Any]]
    dekking: dict[str, set[str]]
    geplaatst: dict[str, list[dict[str, Any]]]
    teksten: dict[str, tuple[str, str]]
    trefwoorden: dict[str, list[str]]
    deelopgaven: dict[str, dict[str, Any]]
    opgaven: dict[str, str]
    technologieen: dict[str, str]


def profiel(kaart: dict[str, Any]) -> dict[str, Any]:
    """Het profiel onder de radar uit de kaart briefing, gecontroleerd op de getallen, de gebeurtenissen, de volgorde en de teksten."""
    p = (kaart.get("profielen") or {}).get(PROFIEL)
    if not isinstance(p, dict):
        raise KaartensetError(f"Briefing: profielen.{PROFIEL} ontbreekt.")
    if not all(isinstance(p.get(k), int) and p[k] >= 1 for k in ("aantal", "per_bedrijf")):
        raise KaartensetError(f"Briefing: profielen.{PROFIEL} heeft aantal en per_bedrijf als positieve gehele getallen.")
    soorten = p.get("gebeurtenissen")
    if not soorten or not isinstance(soorten, dict) or not all(
            isinstance(g, dict) and isinstance(g.get("label"), str) and g.get("rollen") and all(isinstance(r, str) for r in g["rollen"])
            for g in soorten.values()):
        raise KaartensetError(f"Briefing: profielen.{PROFIEL}.gebeurtenissen geeft per soort gebeurtenis een label en de rollen van het bedrijf.")
    if not p.get("volgorde") or set(p["volgorde"]) - set(RANG):
        raise KaartensetError(f"Briefing: profielen.{PROFIEL}.volgorde kiest uit {', '.join(RANG)}.")
    if not all(isinstance(p.get(k), str) for k in TEKSTEN) or not all(isinstance((p.get("relevantie") or {}).get(k), str) for k in RELEVANTIE):
        raise KaartensetError(f"Briefing: profielen.{PROFIEL} heeft relevantie ({', '.join(RELEVANTIE)}) en de teksten {', '.join(TEKSTEN)}.")
    return p


def kandidaten(rijen: list[dict[str, Any]], per: Periode) -> list[dict[str, Any]]:
    """De Nederlandse signalen uit de periode die aanhaken. Voor de gebeurtenissen en de technologie zijn hun signaalkaarten
    nodig; zo leest de radar alleen die."""
    return [r for r in rijen if per.bevat(r.get("published_at")) and r["triage"]["outcome"] == RELEVANT_OUTCOME
            and (r.get("region") or {}).get("scope") == NEDERLAND]


def _technologie(r: dict[str, Any], card: dict[str, Any], trefwoorden: dict[str, list[str]]) -> list[str]:
    """De inhoudelijke technologie uit de triage; zonder die de technologieën die de signaalkaart noemt, via de trefwoorden."""
    uit_triage = inhoudelijk(technologieen(r["triage"]["poort"]["innovaties"]))
    if uit_triage:
        return uit_triage
    termen = [_waarde(t.get("term")) or _waarde(t.get("original_term")) for e in card.get("event_mentions") or [] if isinstance(e, dict)
              for t in e.get("technologies") or [] if isinstance(t, dict)]
    termen += [_waarde(s.get("value")) for s in card.get("subjects") or [] if isinstance(s, dict) and s.get("kind") == "technology"]
    tekst = " | ".join(t.casefold() for t in termen if t)
    return inhoudelijk([tf for tf, woorden in trefwoorden.items() if tekst and any(w in tekst for w in woorden)])


def _nieuw_in(r: dict[str, Any], bedrijven: list[str], radar: Radar) -> str | None | bool:
    """None: het signaal staat in geen ontwikkeling. Anders de titel van de eerste ontwikkeling waarin geen eerder signaal een
    van de bedrijven noemt, of False als ieder bedrijf daar al eerder voorkwam."""
    plekken = radar.geplaatst.get(r["signal_card_id"])
    if not plekken:
        return None
    datum = str(r.get("published_at") or "")[:10]
    namen = [b.casefold() for b in bedrijven]
    for plek in plekken:
        eerder = [radar.teksten.get(s, ("", ""))[1] for s in plek["signalen"]
                  if s != r["signal_card_id"] and radar.teksten.get(s, ("", ""))[0] < datum]
        if not any(n in t for n in namen for t in eerder):
            return plek["titel"]
    return False


def _naam(org: dict[str, Any]) -> str:
    naam = org.get("name") or org.get("original_name")
    return naam.strip() if isinstance(naam, str) else ""


def _vernieuwing(card: dict[str, Any], soorten: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], list[str]] | None:
    """De eerste gebeurtenis uit `soorten` waarin een Nederlands bedrijf een vernieuwersrol heeft, met die bedrijven."""
    for e in card.get("event_mentions") or []:
        soort = soorten.get(e.get("event_type")) if isinstance(e, dict) else None
        if not soort:
            continue
        bedrijven = [_naam(o) for o in e.get("organizations") or []
                     if isinstance(o, dict) and o.get("role") in soort["rollen"] and nederlandse_partij(o) and _naam(o)]
        if bedrijven:
            return soort, list(dict.fromkeys(bedrijven))
    return None


def _waarde(veld: Any) -> str | None:
    waarde = veld.get("value") if isinstance(veld, dict) else veld
    return waarde.strip() if isinstance(waarde, str) and waarde.strip() else None


def _eerste_zin(tekst: str | None) -> str:
    return re.split(r"(?<=[.!?])\s", tekst.strip(), maxsplit=1)[0] if tekst else ""


def _relevantie(o: dict[str, Any], deel: list[dict[str, Any]], p: dict[str, Any], radar: Radar) -> str:
    r = p["relevantie"]
    tekst = r["tekst"].format(deelopgaven=", ".join(d["naam"] for d in deel), opgave=o["opgave"]["naam"],
                              betekenis=_eerste_zin(deel[0].get("betekenis"))).strip()
    if o["technologie_nieuw"]:
        tekst += r["nieuw"].format(technologie=", ".join(radar.technologieen.get(t, t) for t in o["technologie_nieuw"]))
    if o["ontwikkeling"]:
        tekst += r["nieuw_bedrijf"].format(ontwikkeling=o["ontwikkeling"])
    return tekst


def _onderwerp(r: dict[str, Any], radar: Radar, p: dict[str, Any], opgave: str | None) -> dict[str, Any] | None:
    """Het signaal als onderwerp van de bijlage, of None als het niet aan de strenge eisen voldoet."""
    card = radar.cards.get(r["signal_card_id"]) or {}
    vernieuwing = _vernieuwing(card, p["gebeurtenissen"])
    deel = [radar.deelopgaven[m] for m in r["triage"]["matched_ids"] if m in radar.deelopgaven]
    deel = [d for d in deel if (d["opgave"] == opgave if opgave else d["opgave"] in radar.opgaven)]
    tech = _technologie(r, card, radar.trefwoorden)
    if not vernieuwing or not deel or not tech:
        return None
    soort, bedrijven = vernieuwing
    ontwikkeling = _nieuw_in(r, bedrijven, radar)
    if ontwikkeling is False:
        return None
    eigen = deel[0]["opgave"]
    o = {"sleutel": r["signal_card_id"], "bedrijven": bedrijven, "soort": soort["label"],
         "technologie": [{"id": t, "naam": radar.technologieen.get(t, t)} for t in tech],
         "opgave": {"id": eigen, "naam": radar.opgaven[eigen]}, "deelopgaven": [d["naam"] for d in deel],
         "technologie_nieuw": [t for t in tech if t not in radar.dekking.get(eigen, set())], "ontwikkeling": ontwikkeling,
         "summary": _waarde(card.get("summary")) or r.get("summary"),
         **{k: r.get(k) for k in ("title", "url", "publisher", "published_at")}}
    return {**o, "relevantie": _relevantie(o, deel, p, radar)}


def kies_bijlage(radar: Radar, p: dict[str, Any], per: Periode, opgave: str | None = None) -> dict[str, Any]:
    """De onderwerpen van de bijlage voor de periode en, met `opgave`, voor die opgave."""
    alle = [o for r in kandidaten(radar.rijen, per) if (o := _onderwerp(r, radar, p, opgave))]
    alle.sort(key=lambda o: tuple(RANG[k](o) for k in p["volgorde"]), reverse=True)
    gekozen, per_bedrijf = [], {}
    for o in alle:
        bedrijf = o["bedrijven"][0].casefold()
        if len(gekozen) < p["aantal"] and per_bedrijf.get(bedrijf, 0) < p["per_bedrijf"]:
            per_bedrijf[bedrijf] = per_bedrijf.get(bedrijf, 0) + 1
            gekozen.append(o)
    return {"naam": p["naam"], "uitleg": p["uitleg"], "leeg": p["leeg"], "relevantie": p["relevantie"]["kop"], "periode": per.uit(),
            "opgave": opgave, "onderwerpen": gekozen, "counts": {"kandidaten": len(alle), "gekozen": len(gekozen)}}
