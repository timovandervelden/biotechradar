"""Keuze voor de briefing van een periode: welke bekende en welke voorgestelde ontwikkelingen. Code, geen model.

- Invoer: de gevolgde en de voorgestelde ontwikkelingen zoals de pagina Ontwikkelingen ze toont. De voorgestelde staan
  onder de radar: nog niet gevolgd en nog niet beoordeeld door een specialist.
- De getallen, lijsten en teksten staan onder `selectie` in de kaart `briefing`. De code past alleen de regels toe.
- Het overzicht geeft beide lijsten met hun beweging in de periode, in de volgorde van `selectie.volgorde`, en het
  voorstel van de radar (5 + 5). Iedere regel draagt haar aantallen en een korte reden (`waarom`).
- De specialist mag het voorstel wijzigen binnen `selectie.grenzen`; `gekozen` controleert die keuze tegen het overzicht.
- Per ontwikkeling ook de relevante signalen over haar technologie die onder geen gevolgde ontwikkeling staan (`niet_geplaatst`).
- Signalen uit de regio's van `selectie.regio` (Nederland, dan Europa) gaan voor; de rest van de wereld is context.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from .kaartenset import KaartensetError
from .ontwikkelingen.baseline import REALIZED_STATUSES
from .ontwikkelingen.nieuw import eerste_keer
from .ontdubbelen import group_signals, signal_relations
from .ontwikkelingen.plaatsing import RELEVANT_OUTCOME
from .ontwikkelingen.richting import richting_per_periode
from .ontwikkelingen import innovatie
from .regio import SCOPES, nederlands, regio

GETALLEN = ("periode_dagen", "bekend", "onder_de_radar", "dragend")
# Per keuze: de lijst in het overzicht, haar sleutel, de naam van een regel en hoe een melding de lijst noemt.
KEUZE = {"bekend": ("ontwikkelingen", "baseline_id", "titel", "bekende ontwikkelingen"),
         "onder_de_radar": ("voorgesteld", "baseline_id", "titel", "voorgestelde ontwikkelingen")}
NIEUW, STIL = "nieuw", "stil"
# De richtingen die `richting_per_periode` geeft; zonder gebeurtenis in de periode geeft zij stil.
BEWEGINGEN = ("versterkt", "remt", "gemengd", "onbekend", STIL)
# De kenmerken van `eerste_keer` die de keuze kan wegen; een knelpunt vraagt een antwoord van Jev en dat heeft de keuze niet.
KEUZE_KENMERKEN = ("partij", "gebeurtenis", "trl", "nederland")
# De sleutels voor `selectie.volgorde`, in de periode.
VOLGORDE = ("veranderd", "nederland", "laatste_nederland", "laatste", "bronnen")


@dataclass(frozen=True)
class Periode:
    """Een periode van `van` tot en met `tot`, op publicatiedatum."""
    van: date
    tot: date

    def bevat(self, datum: Any) -> bool:
        return self.van.isoformat() <= str(datum or "")[:10] <= self.tot.isoformat()

    def uit(self) -> dict[str, str]:
        return {"van": self.van.isoformat(), "tot": self.tot.isoformat()}


def _dag(waarde: Any, naam: str) -> date | None:
    if waarde is None or waarde == "":
        return None
    try:
        return date.fromisoformat(str(waarde))
    except ValueError as error:
        raise ValueError(f"{naam} moet een datum zijn, zoals 2026-10-21.") from error


def periode(van: Any, tot: Any, dagen: int, vandaag: date) -> Periode:
    """De gekozen periode. Zonder `tot` eindigt zij vandaag; zonder `van` telt zij precies `dagen` dagen, het einde meegeteld."""
    eind = _dag(tot, "tot") or vandaag
    begin = _dag(van, "van") or eind - timedelta(days=dagen - 1)
    if begin > eind:
        raise ValueError("De periode begint na het einde.")
    return Periode(begin, eind)


def selectie(kaart: dict[str, Any]) -> dict[str, Any]:
    """De regels onder `selectie` in de kaart, gecontroleerd op de getallen, de grenzen, de bewegingen en de volgorde."""
    sel = kaart.get("selectie")
    if not isinstance(sel, dict) or any(not isinstance(sel.get(k), int) or sel[k] < 1 for k in GETALLEN):
        raise KaartensetError(f"Briefing-lab: selectie moet positieve gehele getallen hebben voor {', '.join(GETALLEN)}.")
    if not sel.get("plaatsing"):
        raise KaartensetError("Briefing-lab: selectie heeft geen plaatsing.")
    grenzen = sel.get("grenzen") or {}
    for wat in KEUZE:
        laag, hoog = grenzen.get(wat) or (None, None)
        if not (isinstance(laag, int) and isinstance(hoog, int) and 0 <= laag <= min(sel[wat], hoog)):
            raise KaartensetError(f"Briefing-lab: selectie.grenzen.{wat} is [minstens, hoogstens] rond het voorstel van {sel[wat]}.")
    if [b.get("id") for b in sel.get("beweging") or []][:1] != [NIEUW] or {b.get("id") for b in sel["beweging"]} != {NIEUW, *BEWEGINGEN}:
        raise KaartensetError(f"Briefing-lab: selectie.beweging begint met {NIEUW} en noemt {', '.join(BEWEGINGEN)}.")
    relevant = sel.get("relevant") or {}
    beweging, kenmerken = relevant.get("beweging"), relevant.get("kenmerken")
    if not (isinstance(beweging, list) and isinstance(kenmerken, dict) and set(beweging) <= {NIEUW, *BEWEGINGEN} and set(kenmerken) <= set(KEUZE_KENMERKEN)):
        raise KaartensetError(f"Briefing-lab: selectie.relevant noemt alleen bewegingen en de kenmerken {', '.join(KEUZE_KENMERKEN)}.")
    if not (isinstance(sel.get("regio"), list) and set(sel["regio"]) <= set(SCOPES) and len(set(sel["regio"])) == len(sel["regio"])):
        raise KaartensetError(f"Briefing-lab: selectie.regio noemt elk één keer een van {', '.join(SCOPES)}.")
    volgorde = sel.get("volgorde")
    if not (isinstance(volgorde, list) and volgorde and set(volgorde) <= set(VOLGORDE) and len(set(volgorde)) == len(volgorde)):
        raise KaartensetError(f"Briefing-lab: selectie.volgorde noemt elk één keer een van {', '.join(VOLGORDE)}.")
    return sel


def _datum(signaal: dict[str, Any]) -> str:
    return str(signaal.get("published_at") or "")[:10]


def _bron(signaal: dict[str, Any]) -> str:
    """De uitgever, genormaliseerd zoals bij de drempel voor een nieuwe ontwikkeling. Leeg of onbekend is geen bron."""
    bron = str(signaal.get("publisher") or "").strip().lower()
    return "" if bron == "onbekend" else bron


def _bronnen(signalen: list[dict[str, Any]]) -> int:
    return len({_bron(s) for s in signalen} - {""})


def _gerealiseerd(signaal: dict[str, Any]) -> bool:
    return bool({str(s).lower() for s in signaal.get("statuses") or []} & REALIZED_STATUSES)


def _volgorde(sel: dict[str, Any], signaal: dict[str, Any]) -> int:
    """Plaats van de plaatsing in de kaartlijst: akkoord voor voorstel. Zonder plaatsing achteraan."""
    status = signaal.get("placement_status")
    return sel["plaatsing"].index(status) if status in sel["plaatsing"] else len(sel["plaatsing"])


def regio_rang(sel: dict[str, Any], card: dict[str, Any]) -> int:
    """Plaats van de regio van het signaal in `selectie.regio`. Een andere regio staat achteraan."""
    scope = regio(card)["scope"]
    return sel["regio"].index(scope) if scope in sel["regio"] else len(sel["regio"])


def _tel(sel: dict[str, Any], woord: str, aantal: int) -> str:
    enkelvoud, meervoud = sel["telwoorden"][woord]
    return f"{aantal} {enkelvoud if aantal == 1 else meervoud}"


def _rang(item: dict[str, Any], volgorde: list[str]) -> tuple[Any, ...]:
    """De plek van een ontwikkeling volgens `selectie.volgorde`, hoogste eerst. Wie niet te kiezen is, staat onderaan."""
    waarden = {"veranderd": bool(item["relevant"]), "nederland": item["nederland"]["nederlands"] > 0,
               "laatste_nederland": item["laatste_nederland"] or "", "laatste": item["laatste"] or "", "bronnen": item["aantallen"]["bronnen"]}
    return (item["te_kiezen"], *(waarden[k] for k in volgorde))


def per_gebeurtenis(signalen: list[dict[str, Any]], relaties: dict[frozenset, str], sel: dict[str, Any]) -> list[dict[str, Any]]:
    """Eén signaal per publicatie of gebeurtenis, met de relaties van de radar: akkoord voor voorstel, dan gerealiseerd, dan het nieuwste."""
    uit = []
    for groep in group_signals(sorted(signalen, key=_datum, reverse=True), relaties):
        leden = sorted([groep, *groep["related"]], key=_datum, reverse=True)
        uit.append(min(leden, key=lambda s: (_volgorde(sel, s), not _gerealiseerd(s))))
    return uit


def dragend(signalen: list[dict[str, Any]], sel: dict[str, Any], cards: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """De dragende signalen uit één signaal per gebeurtenis: eerst de regio's van `selectie.regio` in hun volgorde, dan akkoord
    voor voorstel, dan gerealiseerd voor aangekondigd of gepland, dan een bron die nog niet gekozen is, dan het nieuwste.
    De regio komt uit de signaalkaart in `cards`; zonder kaart is zij onbekend."""
    cards = cards or {}
    rest = sorted(signalen, key=_datum, reverse=True)
    rang = {s["signal_card_id"]: regio_rang(sel, cards.get(s["signal_card_id"]) or {}) for s in rest}
    gekozen: list[dict[str, Any]] = []
    bronnen: set[str] = set()
    while rest and len(gekozen) < sel["dragend"]:
        s = min(rest, key=lambda s: (rang[s["signal_card_id"]], _volgorde(sel, s), not _gerealiseerd(s), not _bron(s) or _bron(s) in bronnen))
        rest.remove(s)
        gekozen.append(s)
        bronnen.add(_bron(s))
    return [{"signal_card_id": s["signal_card_id"], "titel": s.get("title"), "url": s.get("url"), "bron": s.get("publisher"),
             "datum": _datum(s) or None, "plaatsing": s.get("placement_status"), "gerealiseerd": _gerealiseerd(s),
             "regio": regio(cards.get(s["signal_card_id"]) or {})["scope"]} for s in gekozen]


def _beweging(alle: list[dict[str, Any]], richting: str, per: Periode) -> str:
    """Nieuw als het eerste signaal in de periode valt, anders de richting. Signalen zonder gebeurtenis: richting onbekend."""
    if min(_datum(s) for s in alle) >= per.van.isoformat():
        return NIEUW
    return "onbekend" if richting == STIL else richting


def _relevant(beweging: str, alle: list[dict[str, Any]], signalen: list[dict[str, Any]], cards: dict[str, dict[str, Any]],
              sel: dict[str, Any]) -> list[str]:
    """Waarom de ontwikkeling in de periode relevant is: haar beweging, en de kenmerken die een signaal uit de periode als
    eerste heeft. Leeg is niets nieuws en geen rem. `cards` moet ook de oudere signalen hebben, anders lijkt alles nieuw."""
    relevant = sel["relevant"]
    eerste = eerste_keer(alle, cards, {})
    gezien = {k["kenmerk"] for s in signalen for k in eerste.get(s["signal_card_id"], [])}
    labels = {b["id"]: b["label"] for b in sel["beweging"]}
    return [*([labels[beweging]] if beweging in relevant["beweging"] else []),
            *(tekst for kenmerk, tekst in relevant["kenmerken"].items() if kenmerk in gezien)]


def niet_geplaatst(followed: list[dict[str, Any]], rijen: list[dict[str, Any]], sel: dict[str, Any], per: Periode) -> dict[str, list[dict[str, Any]]]:
    """Per ontwikkeling de relevante signalen uit de periode over haar innovatie die onder geen gevolgde ontwikkeling staan.
    De innovatie is het oordeel van de mens, anders het voorstel uit haar signalen. Zonder innovatie: geen signalen.
    `rijen` zijn de signalen met hun triage, zoals de plaatsing ze leest."""
    geplaatst = {s["signal_card_id"] for v in followed for s in v.get("signals") or [] if s.get("placement_status") in sel["plaatsing"]}
    los = [r for r in rijen if r["triage"]["outcome"] == RELEVANT_OUTCOME and r["signal_card_id"] not in geplaatst
           and per.bevat(r.get("published_at"))]
    uit = {}
    for v in followed:
        eigen = (innovatie.van_view(v) or {}).get("ids") or []
        uit[v["baseline_id"]] = [{"signal_card_id": r["signal_card_id"], "title": r.get("title"), "publisher": r.get("publisher"), "url": r.get("url"),
                                  "published_at": r.get("published_at"), "innovatie": r["triage"]["poort"]["innovaties"]}
                                 for r in los if innovatie.gedeeld(eigen, r["triage"]["poort"]["innovaties"])]
    return uit


def _bekend(view: dict[str, Any], sel: dict[str, Any], per: Periode, relaties: dict[frozenset, str],
            cards: dict[str, dict[str, Any]], los: list[dict[str, Any]]) -> dict[str, Any]:
    """De ontwikkeling met haar tellingen, beweging en relevantie in de periode. Zonder signaal in de periode is zij stil en
    niet te kiezen. `nederland` telt alle signalen uit de periode, dezelfde als in het dossier, en hoeveel daarvan Nederlands zijn.
    `niet_geplaatst`: de signalen uit `los`, één per gebeurtenis, nieuwste eerst."""
    alle = [s for s in view.get("signals") or [] if s.get("placement_status") in sel["plaatsing"]]
    signalen = [s for s in alle if per.bevat(s.get("published_at"))]
    zonder_plaats = sorted(per_gebeurtenis(los, relaties, sel), key=_datum, reverse=True)
    nl = [s for s in signalen if nederlands(cards.get(s["signal_card_id"]) or {})]
    basis = {"baseline_id": view["baseline_id"], "titel": view.get("title"), "nederland": {"nederlands": len(nl), "totaal": len(signalen)},
             "laatste_nederland": max((_datum(s) for s in nl), default=None), "niet_geplaatst": zonder_plaats}
    if not signalen:
        return {**basis, "beweging": STIL, "richting": STIL,
                "aantallen": {"signalen": 0, "bronnen": 0, "niet_geplaatst": len(zonder_plaats), **dict.fromkeys(sel["plaatsing"], 0)},
                "laatste": max((_datum(s) for s in alle), default=None), "waarom": sel["waarom"]["stil"] + ".", "dragend": [], "relevant": [],
                "te_kiezen": False}
    uniek = per_gebeurtenis(signalen, relaties, sel)
    per_status = {status: sum(1 for s in uniek if s["placement_status"] == status) for status in sel["plaatsing"]}
    aantallen = {"signalen": len(uniek), "bronnen": _bronnen(signalen), "niet_geplaatst": len(zonder_plaats), **per_status}
    waarom = sel["waarom"]["bekend"].format(bronnen=_tel(sel, "bronnen", aantallen["bronnen"]), signalen=_tel(sel, "signalen", len(uniek)))
    if per_status.get("voorstel"):
        waarom += sel["waarom"]["voorstel"].format(voorstel=per_status["voorstel"])
    if zonder_plaats:
        waarom += sel["waarom"]["niet_geplaatst"].format(signalen=_tel(sel, "signalen", len(zonder_plaats)))
    richting = richting_per_periode(uniek, cards, None, (view.get("richting") or {}).get("kant"), sel["plaatsing"])["label"]
    beweging = _beweging(alle, richting, per)
    relevant = _relevant(beweging, alle, signalen, cards, sel)
    waarom += sel["waarom"]["relevant"].format(redenen=", ".join(relevant)) if relevant else sel["waarom"]["niet_relevant"]
    return {**basis, "beweging": beweging, "richting": richting, "aantallen": aantallen, "laatste": max(_datum(s) for s in uniek),
            "waarom": waarom + ".", "dragend": dragend(uniek, sel, cards), "relevant": relevant, "te_kiezen": True}


def _lijst_met_voorstel(rijen: list[dict[str, Any]], sel: dict[str, Any], aantal: int) -> list[dict[str, Any]]:
    """De rijen volgens `selectie.volgorde`, de stille onderaan. Het voorstel: de bovenste `aantal` die te kiezen zijn."""
    rijen = sorted(rijen, key=lambda b: _rang(b, sel["volgorde"]), reverse=True)
    voorstel = {b["baseline_id"] for b in [b for b in rijen if b["te_kiezen"]][:aantal]}
    return [{**b, "voorstel_radar": b["baseline_id"] in voorstel} for b in rijen]


def _getallen(sel: dict[str, Any]) -> dict[str, Any]:
    (bekend_min, bekend_max), (onder_min, onder_max) = sel["grenzen"]["bekend"], sel["grenzen"]["onder_de_radar"]
    labels = {b["id"]: b["label"] for b in sel["beweging"]}
    return {**{k: sel[k] for k in GETALLEN}, "relevant_beweging": ", ".join(labels[b] for b in sel["relevant"]["beweging"]),
            "relevant_kenmerken": ", ".join(sel["relevant"]["kenmerken"].values()), "bekend_min": bekend_min, "bekend_max": bekend_max, "onder_min": onder_min, "onder_max": onder_max}


def kies_overzicht(followed: list[dict[str, Any]], voorgesteld: list[dict[str, Any]], sel: dict[str, Any], per: Periode, *,
                   cards: dict[str, dict[str, Any]] | None = None, paren: list[tuple[str, str, str]] = (),
                   los: dict[str, list[dict[str, Any]]] | None = None, hoofd: dict[str, str | None] | None = None,
                   opgave: str | None = None) -> dict[str, Any]:
    """Het overzicht van de periode: alle bekende en alle voorgestelde ontwikkelingen, en het voorstel van de radar.

    - `ontwikkelingen` en `voorgesteld`: beide lijsten volgens `selectie.volgorde`, de stille onderaan.
    - `bekend` en `onder_de_radar`: het voorstel, de bovenste die te kiezen zijn.
      Iedere regel in de lijsten zegt met `voorstel_radar` of zij in het voorstel zit.

    `cards` zijn de signaalkaarten van alle signalen van de ontwikkelingen: de periode voor de richting, de oudere voor wat nieuw is. `paren` zijn de opgeslagen relaties tussen signalen;
    alleen de bevestigde soorten uit `selectie.samenvoegen` voegen samen. Zelfde bron, dag en titel bepaalt de code zelf.
    `los` zijn per bekende ontwikkeling de signalen zonder plaatsing (`niet_geplaatst`).
    `hoofd` is per ontwikkeling de opgave van haar hoofdopgave. Met `opgave` doen alleen de ontwikkelingen met die opgave mee;
    `per_opgave` telt per opgave wat te kiezen is, over alle ontwikkelingen.
    """
    hoofd = hoofd or {}
    los = los or {}
    alle = {s["signal_card_id"]: s for x in [*followed, *voorgesteld, *({"signals": r} for r in los.values())] for s in x.get("signals") or []}
    bevestigd = [p for p in paren if p[2] in sel["samenvoegen"]]
    relaties = {k: v for k, v in signal_relations(list(alle.values()), bevestigd).items() if v in sel["samenvoegen"]}

    def alle_rijen(views: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{**_bekend(v, sel, per, relaties, cards or {}, los.get(v["baseline_id"], [])), "opgave": hoofd.get(v["baseline_id"])}
                for v in views if not v.get("demo")]

    alle_bekend, alle_onder = alle_rijen(followed), alle_rijen(voorgesteld)
    per_opgave: dict[str, dict[str, int]] = {}
    for wat, lijst in (("bekend", alle_bekend), ("onder_de_radar", alle_onder)):
        for b in lijst:
            if b["opgave"] and b["te_kiezen"]:
                telling = per_opgave.setdefault(b["opgave"], {"bekend": 0, "onder_de_radar": 0})
                telling[wat] += 1

    def rijen(lijst: list[dict[str, Any]], aantal: int) -> list[dict[str, Any]]:
        return _lijst_met_voorstel([b for b in lijst if opgave is None or b["opgave"] == opgave], sel, aantal)

    ontwikkelingen, onder = rijen(alle_bekend, sel["bekend"]), rijen(alle_onder, sel["onder_de_radar"])
    return {"periode": per.uit(), "opgave": opgave, "per_opgave": per_opgave,
            "bekend": [b for b in ontwikkelingen if b["voorstel_radar"]], "onder_de_radar": [b for b in onder if b["voorstel_radar"]],
            "ontwikkelingen": ontwikkelingen, "voorgesteld": onder,
            "kandidaten": {"bekend": sum(b["te_kiezen"] for b in ontwikkelingen), "onder_de_radar": sum(b["te_kiezen"] for b in onder)},
            "grenzen": sel["grenzen"], "keuzelogica": [regel.format(**_getallen(sel)) for regel in sel["keuzelogica"]]}


def _lijst(overzicht: dict[str, Any], wat: str, gevraagd: tuple[str, ...] | None, grens: list[int]) -> list[dict[str, Any]]:
    """De gekozen regels uit het overzicht, in de volgorde van het overzicht. Zonder vraag het voorstel van de radar."""
    lijst, sleutel, naam, woord = KEUZE[wat]
    if gevraagd is None:
        return [x for x in overzicht[lijst] if x["voorstel_radar"]]
    rijen = {x[sleutel]: x for x in overzicht[lijst]}
    onbekend = [g for g in gevraagd if g not in rijen]
    if onbekend:
        raise ValueError(f"Deze {woord} doen niet mee in de periode: {', '.join(onbekend)}.")
    stil = [rijen[g][naam] for g in gevraagd if not rijen[g]["te_kiezen"]]
    if stil:
        raise ValueError(f"Geen signaal in de periode, dus niet te kiezen: {', '.join(stil)}.")
    laag, hoog = grens
    if not laag <= len(gevraagd) <= hoog:
        raise ValueError(f"Kies {laag} tot en met {hoog} {woord}; gekozen zijn er {len(gevraagd)}.")
    return [x for x in overzicht[lijst] if x[sleutel] in set(gevraagd)]


def gekozen(overzicht: dict[str, Any], ontwikkelingen: tuple[str, ...] | None, voorgesteld: tuple[str, ...] | None) -> dict[str, Any]:
    """De keuze voor de briefing: die van de specialist, of het voorstel van de radar voor wat de pagina niet kiest.

    Een onbekende of stille regel, of een aantal buiten `selectie.grenzen`, is een ValueError. `anders` noemt per lijst wat
    erbij kwam en wat eruit ging ten opzichte van het voorstel; `door` is radar als niets anders is.
    """
    uit: dict[str, Any] = {"anders": {}}
    for wat, gevraagd in (("bekend", ontwikkelingen), ("onder_de_radar", voorgesteld)):
        lijst, sleutel, naam, _ = KEUZE[wat]
        uit[wat] = _lijst(overzicht, wat, gevraagd, overzicht["grenzen"][wat])
        ids = {x[sleutel] for x in uit[wat]}
        verschil = {"erbij": [{"id": x[sleutel], "naam": x[naam]} for x in uit[wat] if not x["voorstel_radar"]],
                    "eruit": [{"id": x[sleutel], "naam": x[naam]} for x in overzicht[lijst] if x["voorstel_radar"] and x[sleutel] not in ids]}
        if verschil["erbij"] or verschil["eruit"]:
            uit["anders"][lijst] = verschil
    if not uit["bekend"]:
        if overzicht.get("opgave"):
            raise ValueError("Deze periode heeft bij deze opgave geen bekende ontwikkeling met signalen. Kies een andere periode of opgave.")
        raise ValueError("Deze periode heeft geen bekende ontwikkeling met signalen. Kies een andere periode.")
    return {**uit, "door": "specialist" if uit["anders"] else "radar"}
