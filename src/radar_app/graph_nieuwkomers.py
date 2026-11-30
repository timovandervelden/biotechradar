"""Graph-lab, tweede graaf: nieuwkomers en hun koppelpunten.

Een nieuwkomer is een organisatie met Nederlandse betrokkenheid waarvan het eerste signaal in de gekozen periode valt.
De graaf hangt iedere nieuwkomer aan wat de opgave kent: technologie, ontwikkeling, deelopgave, bekende speler, groep,
knelpunt, instrument en bericht. Alleen lezen, geen model:

- De regels (groepen, ruis, gebeurtenis → knelpunt, de vijf vragen) staan in de sectie `nieuwkomers` van de kaart `graph_lab`.
  De code leest ze en vult niets aan.
- Iedere relatie-id en ieder gat-id in die sectie heeft hier één bouwer. Een id zonder bouwer, of een bouwer zonder id, is een fout.
- Een koppeling naar een knelpunt of een groep is afgeleid en heet in de graaf een voorstel.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Callable, Iterator

from .graph_lab import (HERKOMSTEN, MAX_SIGNALEN, MAX_VOORBEELDEN, Lijn, _signalen, controleer_register, instrumentnaam, knoop, lees_kaart,
                        ontwikkelingen_uit, rvo_rol)
from .kaart_context import huidige_kaartenset
from .kaartenset import KaartensetError

SOORTEN = ("nieuwkomer", "bekende_speler", "technologie", "ontwikkeling", "deelopgave", "groep", "knelpunt", "instrument", "bericht")
MAX_DAGEN = 366


@dataclass(frozen=True)
class Nieuwkomer:
    """Eén nieuwkomer zoals het bedrijfsmodel haar kent, plus wat de regels uit de kaart eraan toevoegen (groep, ruis)."""
    key: str
    naam: str
    eerste: str
    signalen: tuple[str, ...]
    rollen: frozenset[str]
    gebeurtenissen: frozenset[str]
    technologieen: tuple[dict[str, Any], ...]
    ontwikkelingen: tuple[dict[str, Any], ...]
    bekenden: tuple[dict[str, Any], ...]
    groep: str
    ruis: str | None

    @property
    def heeft_koppelpunt(self) -> bool:
        return bool(self.technologieen or self.ontwikkelingen or self.bekenden)


@dataclass(frozen=True)
class Bron:
    """Wat de bouwers nodig hebben: de nieuwkomers, de ontwikkelingen met hun deelopgaven, de knelpunten en de berichten."""
    nieuwkomers: dict[str, Nieuwkomer]
    companies: dict[str, dict[str, Any]]
    technologies: dict[str, dict[str, Any]]
    ontwikkelingen: dict[str, dict[str, Any]]
    knelpunten: dict[str, dict[str, Any]]
    gebeurtenis_knelpunt: dict[str, str]
    berichten: dict[str, list[str]]
    groepen: list[dict[str, Any]]

    def knelpunt_ids(self, n: Nieuwkomer) -> list[str]:
        return sorted({self.gebeurtenis_knelpunt[g] for g in n.gebeurtenissen if g in self.gebeurtenis_knelpunt})


# ---------------------------------------------------------------------- regels uit de kaart
def eerste_datum(company: dict[str, Any]) -> str | None:
    datums = [s["date"] for s in company.get("timeline") or [] if s.get("date")]
    return min(datums) if datums else None


def groep_van(regels: list[dict[str, Any]], rollen: set[str], gebeurtenissen: set[str], via: set[str], heeft_ontwikkeling: bool) -> str:
    """De eerste regel waarvan iedere genoemde voorwaarde past. De laatste regel zonder voorwaarden vangt de rest."""
    for regel in regels:
        toetsen = [
            (regel.get("ontwikkeling") is None or bool(regel["ontwikkeling"]) == heeft_ontwikkeling),
            ("rollen" not in regel or bool(rollen & set(regel["rollen"]))),
            ("gebeurtenissen" not in regel or bool(gebeurtenissen & set(regel["gebeurtenissen"]))),
            ("via" not in regel or bool(via & set(regel["via"]))),
        ]
        if all(toetsen):
            return regel["id"]
    return regels[-1]["id"]


def ruis_van(regel: dict[str, Any], aantal_signalen: int, groot_bericht: bool, heeft_koppelpunt: bool) -> str | None:
    """De reden waarom een nieuwkomer ruis is, of None."""
    if aantal_signalen > regel["max_signalen"]:
        return None
    if groot_bericht:
        return regel["tekst_bericht"]
    if not heeft_koppelpunt:
        return regel["tekst_los"]
    return None


# ---------------------------------------------------------------------- bron
def splits(model: dict[str, Any], baselines: dict[str, dict[str, Any]], sectie: dict[str, Any], knelpunten: dict[str, dict[str, Any]],
           grens: date) -> Bron:
    companies = model["companies"]
    nieuw = {k for k, c in companies.items() if (eerste_datum(c) or "") >= grens.isoformat()}
    per_bericht: dict[str, list[str]] = {}
    for key in nieuw:
        for s in companies[key].get("timeline") or []:
            per_bericht.setdefault(s["signal_card_id"], []).append(key)
    groot = {s for s, keys in per_bericht.items() if len(keys) >= sectie["ruis"]["bericht_minimaal"]}
    nieuwkomers = {}
    for key in sorted(nieuw):
        c = companies[key]
        signalen = tuple(s["signal_card_id"] for s in c.get("timeline") or [])
        ontwikkelingen = tuple(d for d in c.get("developments") or [] if d["baseline_id"] in baselines)
        bekenden = tuple(p for p in c.get("connections") or [] if p["key"] in companies and p["key"] not in nieuw)
        rollen = frozenset(r["value"] for r in c.get("roles") or [])
        gebeurtenissen = frozenset(e["value"] for e in c.get("event_types") or [])
        technologieen = tuple(t for t in c.get("technologies") or [] if t["key"] in model["technologies"])
        groep = groep_van(sectie["groepen"], set(rollen), set(gebeurtenissen), {p["key"] for p in bekenden}, bool(ontwikkelingen))
        ruis = ruis_van(sectie["ruis"], len(signalen), bool(signalen) and all(s in groot for s in signalen),
                        bool(technologieen or ontwikkelingen or bekenden))
        nieuwkomers[key] = Nieuwkomer(key, c["name"], eerste_datum(c) or "", signalen, rollen, gebeurtenissen, technologieen,
                                      ontwikkelingen, bekenden, groep, ruis)
    berichten = {s: keys for s, keys in per_bericht.items() if len(keys) >= sectie["bericht_minimaal"]}
    gebruikt = {d["baseline_id"] for n in nieuwkomers.values() for d in n.ontwikkelingen}
    return Bron(nieuwkomers, companies, model["technologies"], {k: v for k, v in baselines.items() if k in gebruikt}, knelpunten,
                sectie["gebeurtenis_knelpunt"], berichten, sectie["groepen"])


# ---------------------------------------------------------------------- relaties (één bouwer per relatie-id)
def _nieuwkomer_technologie(b: Bron) -> Iterator[Lijn]:
    for n in b.nieuwkomers.values():
        for t in n.technologieen:
            tech = b.technologies[t["key"]]
            ids = tuple(s["signal_card_id"] for s in tech.get("timeline") or [] if n.naam in (s.get("companies") or []))
            yield Lijn(knoop("nieuwkomer", n.key), knoop("technologie", t["key"]), t.get("count") or 1, ids)


def _nieuwkomer_ontwikkeling(b: Bron) -> Iterator[Lijn]:
    for n in b.nieuwkomers.values():
        for d in n.ontwikkelingen:
            yield Lijn(knoop("nieuwkomer", n.key), knoop("ontwikkeling", d["baseline_id"]), d.get("signals") or 1, n.signalen,
                       {"plaatsing": d.get("placement"), "status": b.ontwikkelingen[d["baseline_id"]]["status"]})


def _ontwikkeling_deelopgave(b: Bron) -> Iterator[Lijn]:
    for baseline_id, o in b.ontwikkelingen.items():
        for opgave in o["opgaven"]:
            yield Lijn(knoop("ontwikkeling", baseline_id), knoop("deelopgave", opgave["deelopgave"]), max(1, round(opgave["kans"] * 10)),
                       info={"kans": opgave["kans"], "richting": opgave.get("richting"), "herkomst": opgave.get("herkomst")})


def _nieuwkomer_bekende_speler(b: Bron) -> Iterator[Lijn]:
    for n in b.nieuwkomers.values():
        for p in n.bekenden:
            ids = tuple(dict.fromkeys(link["signal_card_id"] for link in p.get("links") or []))
            rollen = sorted({f"{link.get('own_role')}/{link.get('other_role')}" for link in p.get("links") or []})
            yield Lijn(knoop("nieuwkomer", n.key), knoop("bekende_speler", p["key"]), len(ids) or 1, ids, {"rollen": rollen})


def _nieuwkomer_groep(b: Bron) -> Iterator[Lijn]:
    for n in b.nieuwkomers.values():
        yield Lijn(knoop("nieuwkomer", n.key), knoop("groep", n.groep), 1)


def _nieuwkomer_knelpunt(b: Bron) -> Iterator[Lijn]:
    for n in b.nieuwkomers.values():
        for knelpunt_id in b.knelpunt_ids(n):
            via = sorted(g for g in n.gebeurtenissen if b.gebeurtenis_knelpunt.get(g) == knelpunt_id)
            yield Lijn(knoop("nieuwkomer", n.key), knoop("knelpunt", knelpunt_id), 1, n.signalen, {"via_gebeurtenis": via})


def _knelpunt_instrument(b: Bron) -> Iterator[Lijn]:
    gebruikt = {k for n in b.nieuwkomers.values() for k in b.knelpunt_ids(n)}
    for knelpunt_id in sorted(gebruikt):
        for instrument in b.knelpunten[knelpunt_id].get("instrumenten") or []:
            yield Lijn(knoop("knelpunt", knelpunt_id), knoop("instrument", instrumentnaam(instrument)), 1, info={"relatie": instrument.get("relatie")})


def _nieuwkomer_bericht(b: Bron) -> Iterator[Lijn]:
    for signal_id, keys in b.berichten.items():
        for key in keys:
            yield Lijn(knoop("nieuwkomer", key), knoop("bericht", signal_id), 1, (signal_id,))


RELATIES: dict[str, Callable[[Bron], Iterator[Lijn]]] = {
    "nieuwkomer_technologie": _nieuwkomer_technologie, "nieuwkomer_ontwikkeling": _nieuwkomer_ontwikkeling,
    "ontwikkeling_deelopgave": _ontwikkeling_deelopgave, "nieuwkomer_bekende_speler": _nieuwkomer_bekende_speler,
    "nieuwkomer_groep": _nieuwkomer_groep, "nieuwkomer_knelpunt": _nieuwkomer_knelpunt, "knelpunt_instrument": _knelpunt_instrument,
    "nieuwkomer_bericht": _nieuwkomer_bericht,
}


# ---------------------------------------------------------------------- gaten (één teller per gat-id)
Gat = tuple[int, int, list[tuple[str, str]]]


def _nieuwkomers_zonder(b: Bron, heeft: Callable[[Nieuwkomer], bool]) -> Gat:
    alle = list(b.nieuwkomers.values())
    missend = [n for n in alle if not heeft(n)]
    return len(missend), len(alle), [(n.naam, knoop("nieuwkomer", n.key)) for n in missend]


def _gat_zonder_koppelpunt(b: Bron) -> Gat:
    return _nieuwkomers_zonder(b, lambda n: n.heeft_koppelpunt)


def _gat_zonder_deelopgave(b: Bron) -> Gat:
    return _nieuwkomers_zonder(b, lambda n: any(b.ontwikkelingen[d["baseline_id"]]["opgaven"] for d in n.ontwikkelingen))


def _gat_ontwikkeling_nog_voorstel(b: Bron) -> Gat:
    voorstel = [(k, o) for k, o in b.ontwikkelingen.items() if o["status"] != "accepted"]
    return len(voorstel), len(b.ontwikkelingen), [(o["title"], knoop("ontwikkeling", k)) for k, o in voorstel]


def _gat_ruis(b: Bron) -> Gat:
    return _nieuwkomers_zonder(b, lambda n: n.ruis is None)


def _gat_knelpunt_zonder_instrument(b: Bron) -> Gat:
    gebruikt = sorted({k for n in b.nieuwkomers.values() for k in b.knelpunt_ids(n)})
    zonder = [k for k in gebruikt if not b.knelpunten[k].get("instrumenten")]
    return len(zonder), len(gebruikt), [(f"{k} {b.knelpunten[k]['naam']}", knoop("knelpunt", k)) for k in zonder]


GATEN: dict[str, Callable[[Bron], Gat]] = {
    "nieuwkomer_zonder_koppelpunt": _gat_zonder_koppelpunt, "nieuwkomer_zonder_deelopgave": _gat_zonder_deelopgave,
    "ontwikkeling_nog_voorstel": _gat_ontwikkeling_nog_voorstel, "nieuwkomer_ruis": _gat_ruis,
    "knelpunt_zonder_instrument": _gat_knelpunt_zonder_instrument,
}


# ---------------------------------------------------------------------- kaart
def controleer(sectie: dict[str, Any], knelpunt_ids: set[str]) -> list[str]:
    """Fouten in de sectie `nieuwkomers`: register, groepsregels, ruisregel, periodes en knelpuntverwijzingen."""
    fouten = controleer_register(sectie, RELATIES, GATEN, SOORTEN)
    groepen = sectie.get("groepen") or []
    if not groepen or any(k in groepen[-1] for k in ("rollen", "gebeurtenissen", "via", "ontwikkeling")):
        fouten.append("de laatste groepsregel moet zonder voorwaarden zijn")
    if len({g["id"] for g in groepen}) != len(groepen):
        fouten.append("groepen met een dubbel id")
    if {"max_signalen", "bericht_minimaal", "tekst_bericht", "tekst_los"} - set(sectie.get("ruis") or {}):
        fouten.append("de ruisregel mist een veld")
    if not isinstance(sectie.get("bericht_minimaal"), int) or not sectie.get("periodes"):
        fouten.append("bericht_minimaal en periodes zijn verplicht")
    if onbekend := sorted(set((sectie.get("gebeurtenis_knelpunt") or {}).values()) - knelpunt_ids):
        fouten.append(f"gebeurtenis_knelpunt wijst naar onbekende knelpunten: {onbekend}")
    return fouten


def opdracht(knelpunt_ids: set[str]) -> dict[str, Any]:
    """De sectie `nieuwkomers` van de kaart `graph_lab`, gecontroleerd, met de herkomsten van de kaart erbij."""
    kaart = lees_kaart()
    sectie = {**(kaart.get("nieuwkomers") or {}),
              **{k: kaart.get(k) for k in ("herkomsten", "ontwikkeling_status", "versie", "review_status", "herkomst", "grafen", "gebeurtenis_knelpunt")}}
    if fouten := controleer(sectie, knelpunt_ids):
        raise KaartensetError("Graph-lab nieuwkomers: " + "; ".join(fouten))
    return sectie


# ---------------------------------------------------------------------- graaf
def _knopen(b: Bron, signalen: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    groep = {g["id"]: g for g in b.groepen}
    knopen: dict[str, dict[str, Any]] = {}
    for n in b.nieuwkomers.values():
        c = b.companies[n.key]
        knopen[knoop("nieuwkomer", n.key)] = {
            "soort": "nieuwkomer", "label": n.naam, "gewicht": len(n.signalen),
            "info": {"eerste_signaal": n.eerste, "signalen": len(n.signalen), "groep": groep[n.groep]["label"], "ruis": n.ruis,
                     "rollen": [{"label": r["label"], "aantal": r["count"]} for r in c.get("roles") or []],
                     "gebeurtenissen": [{"label": e["label"], "aantal": e["count"]} for e in c.get("event_types") or []],
                     "technologie": [t["term"] for t in n.technologieen] or None,
                     "bronnen": sorted({s.get("publisher") for s in c.get("timeline") or [] if s.get("publisher")}) or None,
                     "rvo_instrument": None}}
        for p in n.bekenden:
            knopen.setdefault(knoop("bekende_speler", p["key"]), {
                "soort": "bekende_speler", "label": p["name"], "gewicht": b.companies[p["key"]].get("signal_count") or 0,
                "info": {"eerste_signaal": eerste_datum(b.companies[p["key"]]), "signalen": b.companies[p["key"]].get("signal_count") or 0}})
        for t in n.technologieen:
            tech = b.technologies[t["key"]]
            knopen.setdefault(knoop("technologie", t["key"]), {"soort": "technologie", "label": tech["term"], "gewicht": tech.get("signal_count") or 0,
                                                             "info": {"bedrijven": tech.get("company_count")}})
    for baseline_id, o in b.ontwikkelingen.items():
        knopen[knoop("ontwikkeling", baseline_id)] = {"soort": "ontwikkeling", "label": o["title"], "gewicht": 0,
                                                     "info": {"status": o["status"], "beoordeeld": o["status"] == "accepted"}}
        for opgave in o["opgaven"]:
            knopen.setdefault(knoop("deelopgave", opgave["deelopgave"]), {
                "soort": "deelopgave", "label": f"{opgave['deelopgave']} {opgave.get('naam') or ''}".strip(), "gewicht": 0, "info": {}})
    for g in b.groepen:
        knopen[knoop("groep", g["id"])] = {"soort": "groep", "label": g["label"], "gewicht": 0, "info": {"kleur": g.get("kleur")}}
    for knelpunt_id in sorted({k for n in b.nieuwkomers.values() for k in b.knelpunt_ids(n)}):
        k = b.knelpunten[knelpunt_id]
        knopen[knoop("knelpunt", knelpunt_id)] = {
            "soort": "knelpunt", "label": f"{knelpunt_id} {k['naam']}", "gewicht": 0,
            "info": {"mechanisme": k.get("mechanisme"), "niveau": k.get("niveau") if isinstance(k.get("niveau"), list) else None,
                     "mogelijke_rvo_rol": rvo_rol(k), "instrumenten": [instrumentnaam(i) for i in k.get("instrumenten") or []] or None}}
        for instrument in k.get("instrumenten") or []:
            knopen.setdefault(knoop("instrument", instrumentnaam(instrument)), {"soort": "instrument", "label": instrumentnaam(instrument), "gewicht": 0,
                                                                                "info": {"gebruik_door_nieuwkomer": None}})
    for signal_id, keys in b.berichten.items():
        s = signalen.get(signal_id) or {}
        knopen[knoop("bericht", signal_id)] = {"soort": "bericht", "label": s.get("title") or signal_id, "gewicht": len(keys),
                                              "info": {"datum": s.get("date"), "url": s.get("url"), "nieuwkomers": len(keys)}}
    return knopen


def bouw_graaf(model: dict[str, Any], baselines: list[dict[str, Any]], sectie: dict[str, Any], knelpunten: dict[str, dict[str, Any]],
               vandaag: date, dagen: int) -> dict[str, Any]:
    """De graaf van nieuwkomers uit het bedrijfsmodel, de ontwikkelingen en de kaarten. Geen database, geen model."""
    grens = vandaag - timedelta(days=dagen)
    b = splits(model, ontwikkelingen_uit(baselines, set(sectie["ontwikkeling_status"])), sectie, knelpunten, grens)
    signalen = _signalen(model)
    knopen = _knopen(b, signalen)
    lijnen = []
    for relatie in sectie["relaties"]:
        for lijn in RELATIES[relatie["id"]](b):
            if lijn.van not in knopen or lijn.naar not in knopen:
                raise ValueError(f"Graph-lab nieuwkomers: lijn {relatie['id']} wijst naar een onbekende knoop: {lijn.van} -> {lijn.naar}")
            lijnen.append({"van": lijn.van, "naar": lijn.naar, "relatie": relatie["id"], "gewicht": lijn.gewicht, "herkomst": relatie["herkomst"],
                           "signalen": [signalen[s] for s in lijn.signalen[:MAX_SIGNALEN] if s in signalen],
                           **({"info": lijn.info} if lijn.info else {})})
    graad: dict[str, int] = {}
    for lijn in lijnen:
        for kant in (lijn["van"], lijn["naar"]):
            graad[kant] = graad.get(kant, 0) + 1
    for knoop_id, item in knopen.items():
        if item["soort"] in ("ontwikkeling", "deelopgave", "groep", "knelpunt", "instrument"):
            item["gewicht"] = graad.get(knoop_id, 0)
    gaten = []
    for gat in sectie["gaten"]:
        aantal, totaal, voorbeelden = GATEN[gat["id"]](b)
        gaten.append({**gat, "aantal": aantal, "totaal": totaal, "voorbeelden": [label for label, _ in voorbeelden[:MAX_VOORBEELDEN]],
                      "knopen": [knoop_id for _, knoop_id in voorbeelden[:MAX_VOORBEELDEN]]})
    per_relatie = {r["id"]: sum(1 for lijn in lijnen if lijn["relatie"] == r["id"]) for r in sectie["relaties"]}
    volgorde = {soort: n for n, soort in enumerate(SOORTEN)}
    return {
        "periode": {"dagen": dagen, "vanaf": grens.isoformat(), "tot": vandaag.isoformat(), "keuzes": sectie["periodes"]},
        "knopen": [{"id": k, **v} for k, v in sorted(knopen.items(), key=lambda kv: (volgorde[kv[1]["soort"]], -kv[1]["gewicht"], kv[1]["label"].lower()))],
        "lijnen": lijnen,
        "relaties": [{**r, "aantal": per_relatie[r["id"]]} for r in sectie["relaties"]],
        "gaten": gaten,
        "voorbeelden": [{**v, "beschikbaar": True} for v in sectie.get("voorbeelden") or []],
        "tellingen": {"knopen": {soort: sum(1 for v in knopen.values() if v["soort"] == soort) for soort in SOORTEN},
                      "lijnen": {h: sum(1 for lijn in lijnen if lijn["herkomst"] == h) for h in HERKOMSTEN},
                      "signalen": len({s for n in b.nieuwkomers.values() for s in n.signalen}),
                      "ruis": sum(1 for n in b.nieuwkomers.values() if n.ruis)},
        "model_calls": 0,
    }


def dagen_uit(waarde: str | None, keuzes: list[int]) -> int:
    """Het aantal dagen uit de URL, of de eerste keuze uit de kaart. Buiten 1 tot en met 366 is een fout."""
    if waarde is None or waarde == "":
        return int(keuzes[0])
    try:
        dagen = int(waarde)
    except ValueError as error:
        raise ValueError("dagen moet een geheel getal zijn.") from error
    if not 1 <= dagen <= MAX_DAGEN:
        raise ValueError(f"dagen moet tussen 1 en {MAX_DAGEN} liggen.")
    return dagen


def lees(store: Any, dagen: str | None, vandaag: date | None = None) -> dict[str, Any]:
    """De graaf op de huidige database en kaarten, met de teksten voor de pagina uit de kaart."""
    ks = huidige_kaartenset()
    knelpunten = ks.knelpunten()
    sectie = opdracht(set(knelpunten))
    pagina = {k: sectie.get(k) for k in ("titel", "intro", "soorten", "hoofdsoort", "herkomsten", "teksten", "versie", "review_status", "herkomst", "grafen")}
    graaf = bouw_graaf(store._company_model(), store.list_baselines(), sectie, knelpunten, vandaag or date.today(),
                       dagen_uit(dagen, sectie["periodes"]))
    return {"status": "ready", "kaart": pagina, **graaf}
