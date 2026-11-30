"""Het dossier van één ontwikkeling: wat de ontwikkelkaart toont, in de blokken van `kaarten/ontwikkelkaart.yaml`.

- Code, geen model. Het dossier bouwt op wat de ontwikkeling al heeft: de signalen, de feiten, de beschrijving, de antwoorden
  van Jev en de duiding.
- "Zet het door?": zes haakjes geven elk een uitkomst; de regeltabel van de ontwikkelkaart kiest het oordeel. Een haak telt mee
  als een regel hem noemt. De regel die past, levert ook de uitleg; het dossier geeft de waarden voor die tekst.
- Teksten van de kaarten staan er niet in, alleen hun id. De pagina haalt de tekst uit de kaarten (`kaart_view`).
- Een zin is overal {zin, refs, herkomst}: refs zijn signaal-ids en verwijzingen naar de kaarten.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Iterable

from .herkomst import door_mens
from ..kaartenset import Kaartenset, KaartensetError
from . import innovatie
from .briefing_jev import voorfilter
from .fase_voorstel import MIN_BRONNEN, MIN_SIGNALEN
from .haakjes import haak, sleutels
from .kern import kaart

Uitkomst = tuple[dict[str, Any], str]


def witte_vlekken(ks: Kaartenset, fase: str | None, pad: dict[str, Any] | None, soorten: Iterable[str]) -> dict[str, list[str]]:
    """Per witte vlek die past de redenen, volgens de vaste regels in de instrumentindex (`witte_vlek_regels`): op de fase, de
    fase van de instrumenten, het onderdeel en de kant van het pad, en de soorten knelpunt die partijen noemen."""
    idx = ks.instrumentindex
    regels, reden = idx.get("witte_vlek_regels") or {}, idx.get("witte_vlek_reden") or {}
    pad = pad or {}
    waar = {"fase": [fase], "instrumentfase": (idx.get("xcurvefase_naar_instrumentfase") or {}).get(fase) or [],
            "pad_onderdeel": [pad.get("onderdeel")], "pad_kant": [pad.get("kant")], "knelpuntsoort": list(dict.fromkeys(soorten))}
    namen = {s["id"]: s.get("naam") for s in (ks.transitiekaart.get("knelpunt") or {}).get("soorten") or [] if isinstance(s, dict) and s.get("id")}
    waarom: dict[str, list[str]] = {}
    for soort, waarden in waar.items():
        for waarde in waarden:
            for wv in (regels.get(soort) or {}).get(waarde) or []:
                waarom.setdefault(wv, []).append(str(reden.get(soort, "{waarde}")).format(waarde=namen.get(waarde, waarde)))
    return waarom


def sturingsrichtingen(stuurt_op: list[dict[str, Any]], deelopgave: str | None, uitgangspunten: Iterable[str]) -> list[dict[str, Any]]:
    """De sturingsrichtingen van een kolom van het handelingsperspectief die de deelopgave of een uitgangspunt van haar bak
    noemen. Noemt geen richting ze, dan alle richtingen van de kolom."""
    eigen = set(uitgangspunten)
    return [r for r in stuurt_op if r.get("deelopgave") == deelopgave or r.get("uitgangspunt") in eigen] or stuurt_op


def _zinnen(items: Any, herkomst: str) -> list[dict[str, Any]]:
    return [{"zin": z["zin"], "refs": [*(z.get("kaart") or []), *(z.get("signaal_ids") or [])], "herkomst": herkomst}
            for z in items or [] if isinstance(z, dict) and z.get("zin")]


def _herkomst(tekst: dict[str, Any]) -> str:
    return "mens" if door_mens(tekst) else "ai"


def _datum(waarde: Any) -> date | None:
    try:
        return date.fromisoformat(str(waarde)[:10])
    except ValueError:
        return None


def _met_voorrang(ids: list[str], *voorrang: set[str]) -> list[str]:
    """De ids in kaartvolgorde; een id uit een eerdere set van `voorrang` gaat voor."""
    return sorted(ids, key=lambda i: [i not in s for s in voorrang])


@dataclass(frozen=True)
class _Invoer:
    view: dict[str, Any]
    ks: Kaartenset
    k: dict[str, Any]
    vandaag: date
    akkoord: list[dict[str, Any]]
    deel: dict[str, Any] | None
    opgave: dict[str, Any] | None
    inname: dict[str, int]


# ------------------------------------------------------------------ de zes haakjes

def _richting(inv: _Invoer, regel: dict[str, Any]) -> Uitkomst:
    """Over alle signalen met akkoord, niet over de periode van het overzicht: het oordeel hangt niet af van Nieuw sinds.
    Alleen de Nederlandse stand telt voor het oordeel; de internationale gaat mee als vergelijking."""
    def telling(r: dict[str, Any] | None) -> dict[str, int]:
        return {t: int((r or {}).get(t) or 0) for t in ("versterkt", "remt", "onbekend")}
    waarde = telling(inv.view.get("richting_alles"))
    totaal = sum(waarde.values())
    waarde["internationaal"] = telling(inv.view.get("richting_internationaal"))
    if not waarde["versterkt"] + waarde["remt"]:
        return waarde, "onbekend"
    return waarde, "remt" if waarde["remt"] * regel["remt_van"] >= regel["remt_deel"] * totaal else "ok"


def _fase_stap(inv: _Invoer, regel: dict[str, Any]) -> Uitkomst:
    """Van de plek drie maanden geleden (voorstel uit de signalen) naar de plek nu. Vooruit op dezelfde lijn is doorzetten.
    De plek is de Nederlandse stand; de internationale plek gaat mee als vergelijking en telt niet voor de uitkomst."""
    nu = inv.view.get("fase") or inv.view.get("fase_voorstel") or {}
    eerder = (inv.opgave or {}).get("plek_eerder") or {}
    basis = eerder.get("basis") or {}
    basis_nu = (nu or (inv.opgave or {}).get("plek") or {}).get("basis") or {}
    internationaal = inv.view.get("fase_internationaal") or {}
    waarde = {"van": eerder.get("fase"), "naar": nu.get("fase"), "kant": nu.get("kant"), "herkomst": "mens" if inv.view.get("fase") else "voorstel",
              "stemmen": (basis.get("stemmen") or {}).get(eerder.get("fase")), "signalen": basis.get("signalen"),
              "nederland": {"stemmen": (basis_nu.get("stemmen") or {}).get(nu.get("fase")), "signalen": basis_nu.get("signalen"),
                            "bronnen": basis_nu.get("bronnen")} if basis_nu else None,
              "drempel": {"signalen": MIN_SIGNALEN, "bronnen": MIN_BRONNEN},
              "internationaal": {"fase": internationaal["fase"], "kant": internationaal.get("kant")} if internationaal else None}
    if eerder.get("kant") != nu.get("kant") and waarde["van"] and waarde["naar"]:
        return waarde, "let_op"
    lijn = inv.k["fasen"].get(nu.get("kant")) or []
    if waarde["van"] not in lijn or waarde["naar"] not in lijn:
        return waarde, "onbekend"
    stap = lijn.index(waarde["naar"]) - lijn.index(waarde["van"])
    return waarde, "ok" if stap > 0 else "remt" if stap < 0 else "stil"


def _volle_maanden(vandaag: date, aantal: int) -> list[str]:
    """De `aantal` volle maanden voor de maand van vandaag, oudste eerst, als jjjj-mm."""
    nummer = vandaag.year * 12 + vandaag.month - 1
    return [f"{(n - 1) // 12:04d}-{(n - 1) % 12 + 1:02d}" for n in range(nummer - aantal + 1, nummer + 1)]


def _aandeel(signalen: int, alle: int) -> float | None:
    """Het deel van alle signalen van de radar, in procenten. Zonder signalen in de maanden is het aandeel onbekend."""
    return round(100 * signalen / alle, 1) if alle else None


def _tempo(inv: _Invoer, regel: dict[str, Any]) -> Uitkomst:
    """Het aandeel van de ontwikkeling in alle signalen, niet het aantal: zo telt niet mee dat de radar meer bronnen leest."""
    per = {m["month"]: int(m.get("total") or 0) for m in (inv.view.get("period") or {}).get("by_month") or []}
    n, grafiek = regel["maanden"], regel["grafiek_maanden"]
    maanden = _volle_maanden(inv.vandaag, max(2 * n, grafiek))
    nu_maanden, ervoor_maanden = maanden[-n:], maanden[-2 * n:-n]
    som = lambda tel, lijst: sum(tel.get(m, 0) for m in lijst)
    nu, ervoor = _aandeel(som(per, nu_maanden), som(inv.inname, nu_maanden)), _aandeel(som(per, ervoor_maanden), som(inv.inname, ervoor_maanden))
    waarde = {"nu": nu, "ervoor": ervoor, "nu_maanden": nu_maanden, "ervoor_maanden": ervoor_maanden,
              "per_maand": [{"maand": m, "signalen": per.get(m, 0), "alle": inv.inname.get(m, 0), "aandeel": _aandeel(per.get(m, 0), inv.inname.get(m, 0))}
                            for m in maanden[-grafiek:]]}
    if nu is None or ervoor is None:
        return waarde, "onbekend"
    return waarde, "ok" if nu > ervoor else "let_op" if nu < ervoor else "stil"


def _realisatie(inv: _Invoer, regel: dict[str, Any]) -> Uitkomst:
    tel = {s["status"]: int(s.get("aantal") or 0) for s in (inv.view.get("feiten") or {}).get("statussen") or []}
    gerealiseerd, gepland = sum(tel.get(s, 0) for s in regel["gerealiseerd"]), sum(tel.get(s, 0) for s in regel["gepland"])
    waarde = {"gerealiseerd": gerealiseerd, "gepland": gepland, "overig": sum(tel.values()) - gerealiseerd - gepland}
    if not gerealiseerd + gepland:
        return waarde, "onbekend"
    return waarde, "ok" if gerealiseerd > gepland else "let_op"


def _bewijspunten(inv: _Invoer, regel: dict[str, Any]) -> Uitkomst:
    """Per bewijspunt van de hoofdopgave het antwoord van Jev. Let op als een essentieel bewijspunt nee is."""
    deel = inv.deel or {}
    kansen = ((inv.view.get("briefing_jev") or {}).get("bijdrage") or {}).get(deel.get("id")) or {}
    punten = []
    for punt in deel.get("bewijspunten") or []:
        kans = kansen.get(punt["id"])
        if isinstance(kans, (int, float)):
            antwoord = "ja" if kans >= regel["ja_vanaf"] else "nee" if kans < regel["nee_onder"] else "twijfel"
            punten.append({"id": punt["id"], "kans": kans, "antwoord": antwoord, "essentieel": bool(punt.get("essentieel"))})
    waarde = {"deelopgave": deel.get("id"), "punten": [{x: p[x] for x in ("id", "kans", "antwoord")} for p in punten]}
    if not punten:
        return waarde, "onbekend"
    return waarde, "let_op" if any(p["essentieel"] and p["antwoord"] == "nee" for p in punten) else "ok"


def _laatste_signaal(inv: _Invoer, regel: dict[str, Any]) -> Uitkomst:
    """Het nieuwste signaal met akkoord, en hoeveel nieuwere signalen nog op controle wachten."""
    datum = next((d for s in inv.akkoord if (d := _datum(s.get("published_at")))), None)
    if not datum:
        return {"datum": None, "dagen": None, "wacht": 0}, "onbekend"
    wacht = sum(1 for s in inv.view.get("signals") or [] if s.get("placement_status") == "voorstel" and (d := _datum(s.get("published_at"))) and d > datum)
    dagen = (inv.vandaag - datum).days
    return {"datum": datum.isoformat(), "dagen": dagen, "wacht": wacht}, "stil" if dagen > regel["stil_na_dagen"] else "let_op" if wacht else "ok"


HAAKJES: dict[str, Callable[[_Invoer, dict[str, Any]], Uitkomst]] = {
    "richting": _richting, "fase_stap": _fase_stap, "tempo": _tempo, "realisatie": _realisatie, "bewijspunten": _bewijspunten,
    "laatste_signaal": _laatste_signaal,
}


def oordeel(uitkomsten: dict[str, str], regels: list[dict[str, Any]]) -> int:
    """De index van de eerste regel die past: `alle` genoemde haakjes hebben die uitkomst, en minstens één uit `een_van`."""
    for i, regel in enumerate(regels):
        alle, een_van = regel.get("alle") or {}, regel.get("een_van") or {}
        if all(uitkomsten.get(h) == u for h, u in alle.items()) and (not een_van or any(uitkomsten.get(h) == u for h, u in een_van.items())):
            return i
    raise KaartensetError("Ontwikkelkaart: geen regel van het oordeel past; de laatste regel hoort zonder voorwaarde te zijn")


def telt_mee(regels: list[dict[str, Any]]) -> set[str]:
    """De haakjes die een regel van het oordeel noemt. De andere haakjes staan er ter informatie."""
    return {h for r in regels for h in {**(r.get("alle") or {}), **(r.get("een_van") or {})}}


def _uitleg_waarden(haakjes: dict[str, dict[str, Any]], kaart_haakjes: list[dict[str, Any]]) -> dict[str, Any]:
    """De waarden die de uitleg van een regel noemt: de Nederlandse richting, de fase-stap en het laatste signaal."""
    richting, fase, laatste = (haakjes[h]["waarde"] for h in ("richting", "fase_stap", "laatste_signaal"))
    tellingen = {t: richting[t] for t in ("versterkt", "remt", "onbekend")}
    stil = next(h["stil_na_dagen"] for h in kaart_haakjes if h["id"] == "laatste_signaal")
    return {**tellingen, "gebeurtenissen": sum(tellingen.values()), "van": fase["van"], "naar": fase["naar"],
            "dagen": laatste["dagen"], "stil_na_dagen": stil}


# ------------------------------------------------------------------ de blokken

def _gebeurt(view: dict[str, Any], kaart_gebeurt: dict[str, Any]) -> dict[str, Any] | None:
    """De secties van de beschrijving als rijen per regio. Zonder zulke secties de terugvalsectie als enige rij."""
    besch = view.get("beschrijving") or {}
    if not besch:
        return None
    herkomst = _herkomst(besch)
    secties = {s.get("id"): s.get("zinnen") for s in besch.get("secties") or [] if isinstance(s, dict)}
    rijen = {r["regio"]: _zinnen(secties.get(r["sectie"]), herkomst) for r in kaart_gebeurt["rijen"]}
    rijen = {regio: zinnen for regio, zinnen in rijen.items() if zinnen}
    terugval = [] if rijen else _zinnen(secties.get(kaart_gebeurt["terugval"]["sectie"]) or besch.get("zinnen"), herkomst)
    return {"rijen": rijen, "terugval": terugval, "tegenbewijs": _zinnen(besch.get("tegenbewijs"), herkomst),
            "onbekend": [x for x in besch.get("onbekend") or [] if isinstance(x, str)], "herkomst": herkomst,
            "geschreven_op": besch.get("geschreven_op")}


def _over(inv: _Invoer, kaart_over: dict[str, Any]) -> dict[str, Any]:
    view, k = inv.view, inv.k
    waarde = innovatie.van_view(view) or {}
    herkomst = "mens" if door_mens(waarde) else "voorstel"
    ids = [i for i in waarde.get("ids") or [] if i in innovatie.LIJST]
    anker = innovatie.hoofd(ids)
    # Mechanismen en tegenvragen staan alleen in de lens, en die kent alleen technologieën.
    lens = [t for t in innovatie.technologieen(ids) if t in k["technologieen"]]
    mechanismen = list(dict.fromkeys(bm for t in lens for bm in k["technologieen"][t]["bm"] if bm in k["mechanismen"]))
    tegenvragen = [{"bron": t} for t in lens if k["technologieen"][t].get("tegenvraag")]
    if (inv.deel or {}).get("tegenvraag"):
        tegenvragen.append({"bron": inv.deel["id"]})
    partijen = (view.get("feiten") or {}).get("partijen") or []
    meest = kaart_over["partijen"]["max"]
    plek = view.get("fase") or view.get("fase_voorstel") or {}
    definitie = view.get("definitie") or {}
    return {
        "innovatie": [{"id": i, "naam": innovatie.LIJST[i].naam, "type": innovatie.LIJST[i].type, "herkomst": herkomst, "hoofd": i == anker}
                      for i in ids],
        "mechanismen": mechanismen, "tegenvragen": tegenvragen,
        "partijen": {"nl": [p["naam"] for p in partijen if p.get("nederlands")][:meest], "elders": [p["naam"] for p in partijen if not p.get("nederlands")][:meest]},
        "fase": {"id": plek.get("fase"), "kant": plek.get("kant"), "herkomst": "mens" if view.get("fase") else "voorstel"} if plek.get("fase") else None,
        "definitie": {"object": definitie.get("object"), "verandering": definitie.get("verandering"),
                      "ankers": [a["tekst"] for a in definitie.get("ankers") or [] if isinstance(a, dict) and a.get("tekst")],
                      "grenzen": [g for g in definitie.get("grenzen") or [] if isinstance(g, str)]} if definitie else None,
    }


def _nodig(view: dict[str, Any], k: dict[str, Any], vanaf: float) -> dict[str, int]:
    """Per soort knelpunt hoeveel signalen van de ontwikkeling hem noemen volgens Jev, vanaf de drempel. Meeste eerst."""
    ids = {s["signal_card_id"] for s in view.get("signals") or []}
    antwoorden = (view.get("briefing_jev") or {}).get("nodig") or {}
    tel = Counter(a["soort"] for card_id, a in antwoorden.items()
                  if card_id in ids and isinstance(a, dict) and a.get("soort") in k["knelpuntsoorten"] and (a.get("kans") or 0) >= vanaf)
    volgorde = list(k["knelpuntsoorten"])
    return dict(sorted(tel.items(), key=lambda x: (-x[1], volgorde.index(x[0]))))


def _knelpunten(inv: _Invoer, mechanismen: list[str], nodig: dict[str, int], meest: int) -> list[dict[str, Any]]:
    """Knelpunten waarvan de transitie de hoofdopgave of een mechanisme van de technologie noemt. Een knelpunt met het
    mechanisme van een soort die partijen noemen, gaat voor. Het gekoppelde knelpunt staat altijd vooraan."""
    k = inv.k
    gezocht = {(inv.deel or {}).get("id"), *mechanismen} - {None}
    soort_mechanisme = {s: set(k["knelpuntsoorten"][s]["mechanisme"]) for s in nodig}

    def gewicht(kp: dict[str, Any]) -> int:
        return sum(n for s, n in nodig.items() if soort_mechanisme[s] & set(kp["mechanisme"]))

    passend = sorted((kp for kp in k["knelpunten"].values() if gezocht & set(kp["transitie"])), key=lambda kp: -gewicht(kp))
    ids = [kp["id"] for kp in passend]
    gekoppeld = (inv.view.get("knelpunt") or {}).get("id")
    if gekoppeld in k["knelpunten"]:
        ids = [gekoppeld, *(i for i in ids if i != gekoppeld)]
    ids = ids[:meest]
    return [{"id": i, "status": "gekoppeld" if i == gekoppeld else "voorstel"} for i in ids]


def _genoemde_instrumenten(view: dict[str, Any], k: dict[str, Any]) -> list[dict[str, Any]]:
    """De instrumenten die de signaalkaarten noemen, één keer per instrument: een keuze van de kaart op haar id, anders de tekst."""
    uit: dict[str, dict[str, Any]] = {}
    for item in (view.get("feiten") or {}).get("instrumenten") or []:
        op_kaart = item.get("keuze") if item.get("keuze") in k["instrumenten"] else None
        naam = op_kaart or item.get("tekst") or item.get("keuze")
        if not naam:
            continue
        rij = uit.setdefault(naam.lower(), {"id": op_kaart, "naam": None if op_kaart else naam, "signalen": []})
        if item["signal_card_id"] not in rij["signalen"]:
            rij["signalen"].append(item["signal_card_id"])
    return list(uit.values())


def _instrumenten(inv: _Invoer, fase: str | None, pad: dict[str, Any], nodig: dict[str, int]) -> dict[str, Any]:
    """Genoemd in de bron; wat volgens de instrumentindex past op technologie en fase (None als een van beide onbekend is);
    instrumenten voor deze technologie die op de fase afvallen; en zonder passend instrument de witte vlekken die passen."""
    view, k, idx = inv.view, inv.k, inv.ks.instrumentindex
    technologie = set(innovatie.technologieen((innovatie.van_view(view) or {}).get("ids") or []))
    past = [i["id"] for i in voorfilter(view, inv.ks)[0]] if technologie and fase else None
    instrumentfase = (idx.get("xcurvefase_naar_instrumentfase") or {}).get(fase) or []
    andere_fase = [{"id": i["id"], "fasen": i.get("fase") or []} for i in idx.get("instrumenten") or []
                   if past is not None and i["id"] not in past and isinstance(i.get("technologie"), list) and technologie & set(i["technologie"])]
    return {"genoemd": _genoemde_instrumenten(view, k), "past": past, "andere_fase": andere_fase, "instrumentfase": instrumentfase,
            "gat": [w["id"] for w in k["witte_vlekken"] if w["id"] in witte_vlekken(inv.ks, fase, pad, nodig)] if past == [] else []}


def _rvo(inv: _Invoer, kaart_rvo: dict[str, Any], nodig: dict[str, int], knelpunten: list[dict[str, Any]]) -> dict[str, Any]:
    """Wat de duiding uit de kaarten noemt, gaat voor; bij de uitgangspunten daarna wat de passende knelpunten noemen."""
    view, k = inv.view, inv.k
    duiding = view.get("duiding") or {}
    onderdeel = next((o for o in duiding.get("onderdelen") or [] if isinstance(o, dict) and o.get("id") == kaart_rvo["uit_duiding"]), {})
    zinnen = _zinnen(onderdeel.get("zinnen"), _herkomst(duiding))
    genoemd = {r for z in zinnen for r in z["refs"]}
    kern = view.get("kern") or view.get("kern_voorstel") or {}
    pad = k["paden"].get(kern.get("pad")) or {}
    kolom = next((h for h in k["handelingsperspectief"] if h["id"] == pad.get("handelingsperspectief")), None)
    bak = k["bakken"].get((inv.deel or {}).get("bak")) or {}
    van = sleutels(view, k)
    hakken = {h["id"]: h for h in k["haakjes"]}

    def ids(haak_id: str) -> list[str]:
        items = haak(hakken[haak_id], inv.ks.transitiekaart, van) if haak_id in hakken else None
        return [i["id"] for i in items or []]

    uit_knelpunten = {ref for kp in knelpunten for ref in k["knelpunten"][kp["id"]]["transitie"]}
    taken, uitgangspunten = _met_voorrang(ids("overheidstaken"), genoemd), _met_voorrang(ids("uitgangspunten"), genoemd, uit_knelpunten)
    fase = (view.get("fase") or view.get("fase_voorstel") or {}).get("fase")
    return {
        "handelingsperspectief": {"id": kolom["id"], "pad": pad["id"],
                                  "richting": [r["id"] for r in sturingsrichtingen(kolom["stuurt_op"], (inv.deel or {}).get("id"), bak.get("uitgangspunten") or [])]}
        if kolom else None,
        "overheidstaak": {"id": taken[0], "ook": taken[1:]} if taken else None,
        "instrumenten": _instrumenten(inv, fase, pad, nodig),
        "uitgangspunten": uitgangspunten,
        "vraagt_van_rvo": [v["id"] for v in k["veranderingen_rvo"] if v["id"] in genoemd],
        "vraag": next((z for z in zinnen if z["zin"].rstrip().endswith("?")), None),
    }


BELEID_SOORTEN = ("in_lijn", "spanning")


def beleid_oordeel(antwoord: Any, kaart_beleid: dict[str, Any]) -> str | None:
    """In lijn of spanning als Jev die kans geeft vanaf de drempel van de ontwikkelkaart (`beleid`), in lijn eerst; anders geen."""
    kansen = (antwoord or {}).get("kansen") or {}
    return next((s for s in BELEID_SOORTEN if (kansen.get(s) or 0) >= kaart_beleid[s]["vanaf"]), None)


def jev_regels(kaart_ok: dict[str, Any]) -> dict[str, Any]:
    """Hoe de radar de antwoorden van Jev op een ontwikkeling telt, uit de ontwikkelkaart: de regels onder `jev`, met de drempels
    die bij hun blok staan (bewijspunten, wat nodig is, beleid). De ontwikkelkaart, de duiding en de briefing lezen dezelfde regels."""
    bewijs = next(h for h in kaart_ok["beweging"]["haakjes"] if h["id"] == "bewijspunten")
    return {**kaart_ok["jev"], "bewijs": bewijs["ja_vanaf"], "nodig": kaart_ok["stokt"]["nodig"]["kans_vanaf"], "beleid": kaart_ok["beleid"]}


def _beleid(view: dict[str, Any], kaart_beleid: dict[str, Any]) -> dict[str, Any]:
    """De kernpunten waarmee de ontwikkeling volgens Jev in lijn loopt of mogelijk schuurt, vanaf de drempels. Hoogste kans eerst.
    De dossiers van de pagina Beleid bij de knelpunten van de ontwikkeling vult het overzicht (`FollowedDevelopments.overview`)."""
    beleid = view.get("beleid_jev") or {}
    punten = []
    for ref, antwoord in (beleid.get("kernpunten") or {}).items():
        kansen = (antwoord or {}).get("kansen") or {}
        soort = beleid_oordeel(antwoord, kaart_beleid)
        if soort:
            punten.append({"ref": ref, "oordeel": soort, "kans": kansen[soort]})
    return {"getoetst": bool(beleid), "kernpunten": sorted(punten, key=lambda p: -p["kans"]), "dossiers": []}


def dossier(view: dict[str, Any], ks: Kaartenset, vandaag: date, inname: dict[str, int], k: dict[str, Any] | None = None) -> dict[str, Any]:
    """Het dossier van een gevolgde ontwikkeling zoals het overzicht haar levert, op de dag `vandaag`.
    `inname`: alle signalen van de radar per maand van publicatie (jjjj-mm), de noemer van het tempo."""
    k = k or kaart()
    kaart_ok = k["ontwikkelkaart"]
    beweging = kaart_ok["beweging"]
    onbekend = {h["id"] for h in beweging["haakjes"]} - set(HAAKJES)
    if onbekend:
        raise KaartensetError(f"Ontwikkelkaart: de code kent deze haakjes niet: {sorted(onbekend)}")
    kern = view.get("kern") or view.get("kern_voorstel") or {}
    deel = k["deelopgaven"].get(kern.get("deelopgave"))
    opgaven = view.get("opgaven") or []
    akkoord = sorted((s for s in view.get("signals") or [] if s.get("placement_status") == "akkoord"),
                     key=lambda s: str(s.get("published_at") or ""), reverse=True)
    inv = _Invoer(view=view, ks=ks, k=k, vandaag=vandaag, akkoord=akkoord, deel=deel, inname=inname,
                  opgave=next((o for o in opgaven if o.get("deelopgave") == kern.get("deelopgave")), opgaven[0] if opgaven else None))
    mee = telt_mee(beweging["regels"])
    haakjes = [{"id": h["id"], **dict(zip(("waarde", "uitkomst"), HAAKJES[h["id"]](inv, h))), "telt_mee": h["id"] in mee}
               for h in beweging["haakjes"]]
    regel = oordeel({h["id"]: h["uitkomst"] for h in haakjes}, beweging["regels"])
    over = _over(inv, kaart_ok["over"])
    nodig = _nodig(view, k, kaart_ok["stokt"]["nodig"]["kans_vanaf"])
    knelpunten = _knelpunten(inv, over["mechanismen"], nodig, kaart_ok["stokt"]["knelpunten"]["max"])
    doelen_jev = (view.get("briefing_jev") or {}).get("doelen") or {}
    labels = list(beweging["doelen"]["labels"])
    doelen = [{"id": d, "label": a["label"], "kans": a.get("kans")} for d in k["doelen"] if isinstance(a := doelen_jev.get(d), dict) and a.get("label") in labels]
    let_op = [{"kaart": kp["id"], "veld": "verergert_als", "index": 0}
              for kp in knelpunten[:beweging["let_op"]["knelpunten"]] if k["knelpunten"][kp["id"]]["verergert_als"]]
    if (deel or {}).get("onvoldoende_bewijs"):
        let_op.append({"kaart": deel["id"], "veld": "onvoldoende_bewijs", "index": 0})
    feiten = view.get("feiten") or {}
    gekoppeld = view.get("knelpunt")
    duiding = view.get("duiding") or {}
    return {
        "ontwikkeling": view.get("baseline_id"), "stand_op": vandaag.isoformat(), "versies": k["versies"],
        "kop": {"titel": view.get("title"), "zin": view.get("change_sentence"),
                "plek": {"lens": k["lens"], "transitie": (deel or {}).get("transitie"), "opgave": (deel or {}).get("opgave"),
                         "deelopgave": kern.get("deelopgave"), "pad": kern.get("pad")},
                "tellers": {"akkoord": len(akkoord), "voorstel": (view.get("counts") or {}).get("voorstel", 0),
                            "regio": dict(Counter(s.get("regio") or "onbekend" for s in akkoord))}},
        "over": {**over, "gebeurt": _gebeurt(view, kaart_ok["gebeurt"])},
        "beweging": {"oordeel": beweging["regels"][regel]["oordeel"], "regel": regel,
                     "uitleg": _uitleg_waarden({h["id"]: h for h in haakjes}, beweging["haakjes"]), "haakjes": haakjes,
                     "doelen": sorted(doelen, key=lambda d: (labels.index(d["label"]), -(d["kans"] or 0))), "let_op": let_op},
        "rvo": _rvo(inv, kaart_ok["rvo"], nodig, knelpunten),
        "stokt": {"nodig": nodig, "knelpunten": knelpunten,
                  "gekoppeld": {"id": gekoppeld.get("id"), "naam": gekoppeld.get("naam")} if gekoppeld else None},
        "beleid": _beleid(view, kaart_ok["beleid"]),
        "bewijs": {"signalen": [s["signal_card_id"] for s in akkoord], "gebeurtenissen": sum(int(s.get("aantal") or 0) for s in feiten.get("soorten") or []),
                   "bronnen": len(feiten.get("bronnen") or [])},
        "duiding": {"herkomst": _herkomst(duiding), "geschreven_op": duiding.get("geschreven_op"),
                    "onderdelen": [{"id": o.get("id"), "kop": o.get("kop"), "label": o.get("label"), "zinnen": _zinnen(o.get("zinnen"), _herkomst(duiding))}
                                   for o in duiding.get("onderdelen") or [] if isinstance(o, dict)]} if duiding else None,
    }
