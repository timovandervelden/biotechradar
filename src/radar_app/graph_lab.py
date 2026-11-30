"""Graph-lab: wat laat een graaf zien over bedrijven, technologieën, ontwikkelingen, soorten technologie en opgaven?

Een proefpagina voor de producteigenaar. Alleen lezen, geen model:

- Knopen en lijnen komen uit het bedrijfsmodel (signaalkaarten met Nederlandse betrokkenheid) en uit de kaarten.
- De relaties staan als register in de kaart `graph_lab`, met herkomst bron, kaart of afgeleid. De code heeft per relatie
  één bouwer. Een relatie in de kaart zonder bouwer, of een bouwer zonder relatie in de kaart, is een fout.
- Gaten laten zien wat ontbreekt. De code vult niets aan en voegt geen organisaties samen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Iterator

import yaml

from .kaart_context import huidige_kaartenset
from .kaartenset import KaartensetError, pad

SOORTEN = ("bedrijf", "technologie", "ontwikkeling", "soort_technologie", "deelopgave", "opgave", "knelpunt", "instrument")
KEUZE = "{keuze}"
HERKOMSTEN = ("bron", "kaart", "afgeleid")
MAX_SIGNALEN = 5
MAX_VOORBEELDEN = 8


def knoop(soort: str, key: str) -> str:
    return f"{soort}:{key}"


@dataclass(frozen=True)
class Lijn:
    """Een lijn zoals een bouwer haar vindt. Relatie en herkomst komen uit de kaart."""
    van: str
    naar: str
    gewicht: int
    signalen: tuple[str, ...] = ()
    info: dict[str, Any] | None = None


@dataclass(frozen=True)
class Bron:
    """Het bedrijfsmodel, de domeinlens en de opgaven waaruit de graaf komt."""
    companies: dict[str, dict[str, Any]]
    technologies: dict[str, dict[str, Any]]
    lens: list[dict[str, Any]]
    opgaven: dict[str, dict[str, Any]]
    statussen: frozenset[str]
    deelopgaven: dict[str, dict[str, Any]]
    ontwikkelingen_opgaven: dict[str, dict[str, Any]]
    knelpunten: dict[str, dict[str, Any]]
    gebeurtenis_knelpunt: dict[str, str]

    def ontwikkelingen(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        return [d for d in item.get("developments") or [] if d.get("status") in self.statussen]

    def knelpunt_ids(self, company: dict[str, Any]) -> list[str]:
        """Kandidaat-knelpunten uit de soorten gebeurtenis van het bedrijf, via de koppeling in de kaart."""
        return sorted({self.gebeurtenis_knelpunt[e["value"]] for e in company.get("event_types") or [] if e.get("value") in self.gebeurtenis_knelpunt})

    def eigen_knelpunten(self) -> list[str]:
        """De knelpunten die de koppeling gebeurtenis → knelpunt kan aanwijzen, in de volgorde van de knelpuntenkaart."""
        return [k for k in self.knelpunten if k in set(self.gebeurtenis_knelpunt.values())]

    def partners(self, company: dict[str, Any]) -> Iterator[dict[str, Any]]:
        """De verbindingen met een ander Nederlands bedrijf dat zelf een knoop is."""
        return (c for c in company.get("connections") or [] if c.get("dutch") and c["key"] in self.companies)


# ---------------------------------------------------------------------- relaties (één bouwer per relatie-id)
def _bedrijf_technologie(b: Bron) -> Iterator[Lijn]:
    for company in b.companies.values():
        for tech in company.get("technologies") or []:
            gevonden = b.technologies.get(tech["key"])
            if not gevonden:
                continue
            ids = tuple(s["signal_card_id"] for s in gevonden.get("timeline") or [] if company["name"] in (s.get("companies") or []))
            yield Lijn(knoop("bedrijf", company["key"]), knoop("technologie", tech["key"]), tech.get("count") or 1, ids,
                       {"trl": tech.get("trl") or None})


def _paren(b: Bron, past: Callable[[dict[str, Any]], bool], gericht: bool) -> Iterator[Lijn]:
    """Lijnen tussen bedrijven uit de gebeurtenissen die ze delen. Ongericht: één lijn per paar."""
    gezien: set[tuple[str, str]] = set()
    for company in b.companies.values():
        for partner in b.partners(company):
            links = [link for link in partner.get("links") or [] if past(link)]
            paar = (company["key"], partner["key"]) if gericht else tuple(sorted((company["key"], partner["key"])))
            if not links or paar in gezien:
                continue
            gezien.add(paar)
            ids = tuple(dict.fromkeys(link["signal_card_id"] for link in links))
            rollen = sorted({f"{link.get('own_role')}/{link.get('other_role')}" for link in links})
            yield Lijn(knoop("bedrijf", paar[0]), knoop("bedrijf", paar[1]), len(ids), ids, {"rollen": rollen})


def _samen_in_gebeurtenis(b: Bron) -> Iterator[Lijn]:
    return _paren(b, lambda link: True, gericht=False)


def _financiert(b: Bron) -> Iterator[Lijn]:
    return _paren(b, lambda link: link.get("event_type") == "financing" and link.get("own_role") == "investor"
                  and link.get("other_role") != "investor", gericht=True)


def _investeert_samen(b: Bron) -> Iterator[Lijn]:
    return _paren(b, lambda link: link.get("event_type") == "financing" and link.get("own_role") == "investor"
                  and link.get("other_role") == "investor", gericht=False)


def _bedrijf_ontwikkeling(b: Bron) -> Iterator[Lijn]:
    for company in b.companies.values():
        for d in b.ontwikkelingen(company):
            yield Lijn(knoop("bedrijf", company["key"]), knoop("ontwikkeling", d["baseline_id"]), d.get("signals") or 1,
                       info={"plaatsing": d.get("placement"), "rol": d.get("role")})


def _technologie_ontwikkeling(b: Bron) -> Iterator[Lijn]:
    for tech in b.technologies.values():
        for d in b.ontwikkelingen(tech):
            yield Lijn(knoop("technologie", tech["key"]), knoop("ontwikkeling", d["baseline_id"]), d.get("signals") or 1,
                       info={"plaatsing": d.get("placement")})


def _technologie_soort(b: Bron) -> Iterator[Lijn]:
    for tech in b.technologies.values():
        namen = [tech["term"], *(tech.get("aliases") or [])]
        for soort in b.lens:
            treffer = next(((w, n) for w in soort.get("trefwoorden") or [] for n in namen if str(w).lower() in n.lower()), None)
            if treffer:
                yield Lijn(knoop("technologie", tech["key"]), knoop("soort_technologie", soort["id"]), 1,
                           info={"trefwoord": treffer[0], "naam": treffer[1]})


def _soort_opgave(b: Bron) -> Iterator[Lijn]:
    for soort in b.lens:
        for opgave in soort.get("opgaven") or []:
            if opgave in b.opgaven:
                yield Lijn(knoop("soort_technologie", soort["id"]), knoop("opgave", opgave), 1)


def _bedrijf_technologie_via_ontwikkeling(b: Bron) -> Iterator[Lijn]:
    per_tech = {key: {d["baseline_id"]: d.get("title") for d in b.ontwikkelingen(t)} for key, t in b.technologies.items()}
    for company in b.companies.values():
        if company.get("technologies"):
            continue
        eigen = {d["baseline_id"] for d in b.ontwikkelingen(company)}
        for key, ontwikkelingen in per_tech.items():
            gedeeld = sorted(eigen & set(ontwikkelingen))
            if gedeeld:
                yield Lijn(knoop("bedrijf", company["key"]), knoop("technologie", key), len(gedeeld),
                           info={"via": [ontwikkelingen[d] for d in gedeeld]})


def _ontwikkeling_deelopgave(b: Bron) -> Iterator[Lijn]:
    """De getoetste deelopgaven van een ontwikkeling. Het gewicht is de kans (0 tot 10); Jev stelt voor, de mens bevestigt."""
    for baseline_id, o in b.ontwikkelingen_opgaven.items():
        for opgave in o["opgaven"]:
            if opgave["deelopgave"] in b.deelopgaven:
                yield Lijn(knoop("ontwikkeling", baseline_id), knoop("deelopgave", opgave["deelopgave"]), round(opgave["kans"] * 10),
                           info={"kans": opgave["kans"], "richting": opgave.get("richting"), "herkomst": opgave.get("herkomst")})


def _deelopgave_opgave(b: Bron) -> Iterator[Lijn]:
    for deelopgave_id, d in b.deelopgaven.items():
        for opgave in d["opgaven"]:
            if opgave in b.opgaven:
                yield Lijn(knoop("deelopgave", deelopgave_id), knoop("opgave", opgave), 1)


def _bedrijf_knelpunt(b: Bron) -> Iterator[Lijn]:
    """Afgeleid: de soort gebeurtenis van het bedrijf past bij het mechanisme van het knelpunt. Eén bedrijf is een waarneming."""
    for company in b.companies.values():
        for knelpunt_id in b.knelpunt_ids(company):
            via = sorted(e["value"] for e in company.get("event_types") or [] if b.gebeurtenis_knelpunt.get(e.get("value")) == knelpunt_id)
            yield Lijn(knoop("bedrijf", company["key"]), knoop("knelpunt", knelpunt_id), 1, info={"via_gebeurtenis": via})


def _knelpunt_instrument(b: Bron) -> Iterator[Lijn]:
    for knelpunt_id in b.eigen_knelpunten():
        for instrument in b.knelpunten[knelpunt_id].get("instrumenten") or []:
            yield Lijn(knoop("knelpunt", knelpunt_id), knoop("instrument", instrumentnaam(instrument)), 1, info={"relatie": instrument.get("relatie")})


RELATIES: dict[str, Callable[[Bron], Iterator[Lijn]]] = {
    "bedrijf_technologie": _bedrijf_technologie, "samen_in_gebeurtenis": _samen_in_gebeurtenis, "financiert": _financiert,
    "investeert_samen": _investeert_samen, "bedrijf_ontwikkeling": _bedrijf_ontwikkeling,
    "technologie_ontwikkeling": _technologie_ontwikkeling, "technologie_soort": _technologie_soort, "soort_opgave": _soort_opgave,
    "bedrijf_technologie_via_ontwikkeling": _bedrijf_technologie_via_ontwikkeling, "ontwikkeling_deelopgave": _ontwikkeling_deelopgave,
    "deelopgave_opgave": _deelopgave_opgave, "bedrijf_knelpunt": _bedrijf_knelpunt, "knelpunt_instrument": _knelpunt_instrument,
}


def instrumentnaam(instrument: dict[str, Any]) -> str:
    return str(instrument.get("naam") or instrument.get("id"))


def rvo_rol(knelpunt: dict[str, Any]) -> str | None:
    rol = knelpunt.get("mogelijke_rvo_rol")
    return rol if isinstance(rol, str) else None


def ontwikkelingen_uit(baselines: list[dict[str, Any]], statussen: set[str]) -> dict[str, dict[str, Any]]:
    """Titel, status en getoetste deelopgaven per ontwikkeling, alleen voor de statussen die de kaart noemt."""
    uit = {}
    for b in baselines:
        if b.get("status") not in statussen:
            continue
        content = b.get("content") or {}
        opgaven = [o for o in content.get("opgaven") or [] if o.get("deelopgave") and isinstance(o.get("kans"), (int, float))]
        uit[b["baseline_id"]] = {"title": content.get("title") or b["baseline_id"], "status": b["status"], "opgaven": opgaven}
    return uit


def deelopgaven_uit(transitiekaart: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Naam en opgaven per deelopgave. Een opgave noemt een deelopgave als definitie (dict) of als verwijzing (id)."""
    uit: dict[str, dict[str, Any]] = {}
    verwijzingen: list[tuple[str, str]] = []
    for transitie in transitiekaart.get("transities") or []:
        for opgave in transitie.get("opgaven") or []:
            for d in opgave.get("deelopgaven") or []:
                if isinstance(d, dict):
                    uit[d["id"]] = {"naam": d.get("naam") or d["id"], "opgaven": [opgave["id"]]}
                else:
                    verwijzingen.append((str(d), opgave["id"]))
    for deelopgave_id, opgave_id in verwijzingen:
        if deelopgave_id in uit and opgave_id not in uit[deelopgave_id]["opgaven"]:
            uit[deelopgave_id]["opgaven"].append(opgave_id)
    return uit


# ---------------------------------------------------------------------- gaten (één teller per gat-id)
Gat = tuple[int, int, list[tuple[str, str]]]


def _zonder(items: list[dict[str, Any]], soort: str, heeft: Callable[[dict[str, Any]], bool], label: str) -> Gat:
    missend = [i for i in items if not heeft(i)]
    return len(missend), len(items), [(i[label], knoop(soort, i["key"])) for i in missend]


def _gat_bedrijf_zonder_technologie(b: Bron, lijnen: list[dict[str, Any]]) -> Gat:
    return _zonder(list(b.companies.values()), "bedrijf", lambda c: bool(c.get("technologies")), "name")


def _gat_technologie_zonder_soort(b: Bron, lijnen: list[dict[str, Any]]) -> Gat:
    met_soort = {lijn["van"] for lijn in lijnen if lijn["relatie"] == "technologie_soort"}
    return _zonder(list(b.technologies.values()), "technologie", lambda t: knoop("technologie", t["key"]) in met_soort, "term")


def _gat_bedrijf_zonder_ontwikkeling(b: Bron, lijnen: list[dict[str, Any]]) -> Gat:
    return _zonder(list(b.companies.values()), "bedrijf", lambda c: bool(b.ontwikkelingen(c)), "name")


def _gat_trl_ontbreekt(b: Bron, lijnen: list[dict[str, Any]]) -> Gat:
    paren = [(c, t) for c in b.companies.values() for t in c.get("technologies") or []]
    missend = [(c, t) for c, t in paren if not t.get("trl")]
    return len(missend), len(paren), [(f"{c['name']} en {t['term']}", knoop("bedrijf", c["key"])) for c, t in missend]


def _gat_organisatiesoort_onbekend(b: Bron, lijnen: list[dict[str, Any]]) -> Gat:
    """Het bedrijfsmodel kent geen soort organisatie. De meest genoemde rol is de enige aanwijzing."""
    companies = list(b.companies.values())
    voorbeelden = [(f"{c['name']} (rol: {(c.get('roles') or [{}])[0].get('label') or 'onbekend'})", knoop("bedrijf", c["key"]))
                   for c in companies]
    return len(companies), len(companies), voorbeelden


def _tussen_haakjes(company: dict[str, Any]) -> set[str]:
    return {m.lower() for n in [company["name"], *(company.get("aliases") or [])] for m in re.findall(r"\(([A-Za-z0-9&]{2,})\)", n)}


def _afkortingen(company: dict[str, Any]) -> set[str]:
    """Afkortingen tussen haakjes, plus namen die zelf een afkorting zijn (alleen hoofdletters)."""
    namen = [company["name"], *(company.get("aliases") or [])]
    return _tussen_haakjes(company) | {n.lower() for n in namen if re.fullmatch(r"[A-Z0-9&]{2,}", n)}


def _lijken_gelijk(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """De ene naam begint met de hele andere naam (als losse woorden), of de ene naam draagt de andere als afkorting
    tussen haakjes. Alleen het begin telt: een plaatsnaam achteraan (GGD Amsterdam) is meestal een andere organisatie.
    """
    kort, lang = sorted((a["key"].split("-"), b["key"].split("-")), key=len)
    if len("".join(kort)) >= 3 and lang[:len(kort)] == kort:
        return True
    return bool(_tussen_haakjes(a) & _afkortingen(b) or _tussen_haakjes(b) & _afkortingen(a))


def _gat_mogelijk_zelfde_organisatie(b: Bron, lijnen: list[dict[str, Any]]) -> Gat:
    companies = sorted(b.companies.values(), key=lambda c: c["key"])
    paren = [(x, y) for i, x in enumerate(companies) for y in companies[i + 1:] if _lijken_gelijk(x, y)]
    return len(paren), len(companies), [(f"{x['name']} / {y['name']}", knoop("bedrijf", x["key"])) for x, y in paren]


def _gat_ontwikkeling_zonder_deelopgave(b: Bron, lijnen: list[dict[str, Any]]) -> Gat:
    items = [{"key": k, "title": o["title"], "opgaven": o["opgaven"]} for k, o in b.ontwikkelingen_opgaven.items()]
    return _zonder(items, "ontwikkeling", lambda o: bool(o["opgaven"]), "title")


def _gat_deelopgave_zonder_ontwikkeling(b: Bron, lijnen: list[dict[str, Any]]) -> Gat:
    met = {lijn["naar"] for lijn in lijnen if lijn["relatie"] == "ontwikkeling_deelopgave"}
    items = [{"key": k, "naam": f"{k} {d['naam']}"} for k, d in b.deelopgaven.items()]
    return _zonder(items, "deelopgave", lambda d: knoop("deelopgave", d["key"]) in met, "naam")


def _gat_opgave_zonder_bewijs(b: Bron, lijnen: list[dict[str, Any]]) -> Gat:
    """Opgaven zonder één ontwikkeling die via een deelopgave is getoetst. De lens kan er wel een soort technologie aan hangen."""
    met_ontwikkeling = {lijn["naar"] for lijn in lijnen if lijn["relatie"] == "ontwikkeling_deelopgave"}
    met = {lijn["naar"] for lijn in lijnen if lijn["relatie"] == "deelopgave_opgave" and lijn["van"] in met_ontwikkeling}
    items = [{"key": k, "naam": f"{k} {o.get('naam')}"} for k, o in b.opgaven.items()]
    return _zonder(items, "opgave", lambda o: knoop("opgave", o["key"]) in met, "naam")


GATEN: dict[str, Callable[[Bron, list[dict[str, Any]]], Gat]] = {
    "bedrijf_zonder_technologie": _gat_bedrijf_zonder_technologie, "technologie_zonder_soort": _gat_technologie_zonder_soort,
    "bedrijf_zonder_ontwikkeling": _gat_bedrijf_zonder_ontwikkeling, "trl_ontbreekt": _gat_trl_ontbreekt,
    "organisatiesoort_onbekend": _gat_organisatiesoort_onbekend, "mogelijk_zelfde_organisatie": _gat_mogelijk_zelfde_organisatie,
    "ontwikkeling_zonder_deelopgave": _gat_ontwikkeling_zonder_deelopgave, "deelopgave_zonder_ontwikkeling": _gat_deelopgave_zonder_ontwikkeling,
    "opgave_zonder_bewijs": _gat_opgave_zonder_bewijs,
}


# ---------------------------------------------------------------------- kaart
def controleer_register(kaart: dict[str, Any], relaties: dict[str, Any], gaten: dict[str, Any], soorten: tuple[str, ...]) -> list[str]:
    """Fouten in een graafkaart: relaties en gaten zonder bouwer of zonder kaart, onbekende soorten, herkomsten en verwijzingen."""
    fouten = []
    for naam, register, ids in (("relaties", relaties, [r["id"] for r in kaart.get("relaties") or []]),
                                ("gaten", gaten, [g["id"] for g in kaart.get("gaten") or []])):
        if zonder_bouwer := sorted(set(ids) - set(register)):
            fouten.append(f"{naam} zonder bouwer in de code: {zonder_bouwer}")
        if zonder_kaart := sorted(set(register) - set(ids)):
            fouten.append(f"{naam} zonder kaart: {zonder_kaart}")
        if len(ids) != len(set(ids)):
            fouten.append(f"{naam} met een dubbel id")
    if sorted(s["id"] for s in kaart.get("soorten") or []) != sorted(soorten):
        fouten.append(f"de soorten moeten precies {list(soorten)} zijn")
    if any(not s.get("meervoud") for s in kaart.get("soorten") or []):
        fouten.append("iedere soort heeft een meervoud voor de telling in beeld")
    for r in kaart.get("relaties") or []:
        if r.get("van") not in soorten or r.get("naar") not in soorten or r.get("herkomst") not in HERKOMSTEN:
            fouten.append(f"relatie {r['id']}: onbekende soort of herkomst")
        if not r.get("lijntekst") or not re.fullmatch(r"#[0-9a-f]{6}", str(r.get("kleur") or "")):
            fouten.append(f"relatie {r['id']}: lijntekst of kleur (#rrggbb) ontbreekt")
    if kaart.get("hoofdsoort") not in soorten:
        fouten.append(f"hoofdsoort moet een van de soorten zijn: {list(soorten)}")
    keuze = kaart.get("keuze")
    if keuze and (keuze.get("soort") not in soorten or set(keuze.get("telling") or []) - set(relaties) or not keuze.get("label")):
        fouten.append("keuze: soort, telling (bekende relaties) en label zijn verplicht")
    for v in kaart.get("voorbeelden") or []:
        if set(v.get("relaties") or []) - set(relaties) or v.get("diepte") not in range(1, 7):
            fouten.append(f"voorbeeld {v.get('titel')!r}: onbekende relatie of diepte (1 tot 6)")
        if not v.get("uitleg") or set(v.get("gaten") or []) - set(gaten):
            fouten.append(f"voorbeeld {v.get('titel')!r}: uitleg ontbreekt of onbekend gat")
        if v.get("focus") == KEUZE and not keuze:
            fouten.append(f"voorbeeld {v.get('titel')!r}: focus {KEUZE} zonder keuze in de kaart")
        if v.get("telt") not in (None, *soorten):
            fouten.append(f"voorbeeld {v.get('titel')!r}: telt een onbekende soort")
    return fouten


def controleer(kaart: dict[str, Any]) -> list[str]:
    """Fouten in de kaart `graph_lab` voor de eerste graaf (bedrijven, technologieën, ontwikkelingen, soorten, opgaven)."""
    fouten = controleer_register(kaart, RELATIES, GATEN, SOORTEN)
    if sorted(kaart.get("herkomsten") or {}) != sorted(HERKOMSTEN):
        fouten.append(f"de herkomsten moeten precies {list(HERKOMSTEN)} zijn")
    return fouten


def lees_kaart() -> dict[str, Any]:
    """De hele kaart `graph_lab`, ongecontroleerd. Iedere aanroep leest de kaart opnieuw."""
    return yaml.safe_load(pad("graph_lab").read_text(encoding="utf-8"))


def opdracht() -> dict[str, Any]:
    """De kaart `graph_lab`, gecontroleerd voor de eerste graaf."""
    kaart = lees_kaart()
    if fouten := controleer(kaart):
        raise KaartensetError("Graph-lab: " + "; ".join(fouten))
    return kaart


# ---------------------------------------------------------------------- graaf
def _signalen(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Titel, datum en url per signaal, uit de tijdlijnen van bedrijven en technologieën."""
    index: dict[str, dict[str, Any]] = {}
    for item in [*model["companies"].values(), *model["technologies"].values()]:
        for s in item.get("timeline") or []:
            index.setdefault(s["signal_card_id"], {k: s.get(k) for k in ("signal_card_id", "title", "date", "url")})
    for company in model["companies"].values():
        for partner in company.get("connections") or []:
            for link in partner.get("links") or []:
                index.setdefault(link["signal_card_id"], {"signal_card_id": link["signal_card_id"], "title": link.get("title"),
                                                          "date": link.get("date"), "url": None})
    return index


def _knopen(b: Bron) -> dict[str, dict[str, Any]]:
    knopen: dict[str, dict[str, Any]] = {}
    for c in b.companies.values():
        knopen[knoop("bedrijf", c["key"])] = {
            "soort": "bedrijf", "label": c["name"], "gewicht": c.get("signal_count") or 0,
            "info": {"andere_namen": c.get("aliases") or [], "laatste_datum": c.get("last_date") or None, "soort_organisatie": None,
                     "rollen": [{"label": r["label"], "aantal": r["count"]} for r in c.get("roles") or []],
                     "gebeurtenissen": [{"label": e["label"], "aantal": e["count"]} for e in c.get("event_types") or []]}}
    for t in b.technologies.values():
        knopen[knoop("technologie", t["key"])] = {
            "soort": "technologie", "label": t["term"], "gewicht": t.get("signal_count") or 0,
            "info": {"andere_namen": t.get("aliases") or [], "laatste_datum": t.get("last_date") or None, "bedrijven": t.get("company_count")}}
    for baseline_id, o in b.ontwikkelingen_opgaven.items():
        knopen[knoop("ontwikkeling", baseline_id)] = {"soort": "ontwikkeling", "label": o["title"], "gewicht": 0,
                                                     "info": {"status": o["status"], "beoordeeld": o["status"] == "accepted", "plaatsing": None}}
    for item in [*b.companies.values(), *b.technologies.values()]:
        for d in b.ontwikkelingen(item):
            gevonden = knopen.setdefault(knoop("ontwikkeling", d["baseline_id"]), {
                "soort": "ontwikkeling", "label": d.get("title") or d["baseline_id"], "gewicht": 0,
                "info": {"status": d.get("status"), "beoordeeld": d.get("status") == "accepted", "plaatsing": d.get("placement")}})
            if d.get("placement") == "akkoord":
                gevonden["info"]["plaatsing"] = "akkoord"
    for soort in b.lens:
        knopen[knoop("soort_technologie", soort["id"])] = {
            "soort": "soort_technologie", "label": f"{soort['id']} {soort.get('naam')}", "gewicht": 0,
            "info": {"tegenvraag": soort.get("tegenvraag"), "scope": soort.get("scope")}}
    for deelopgave_id, d in b.deelopgaven.items():
        knopen[knoop("deelopgave", deelopgave_id)] = {"soort": "deelopgave", "label": f"{deelopgave_id} {d['naam']}", "gewicht": 0,
                                                     "info": {"opgave": d["opgaven"]}}
    for opgave_id, o in b.opgaven.items():
        knopen[knoop("opgave", opgave_id)] = {"soort": "opgave", "label": f"{opgave_id} {o.get('naam')}", "gewicht": 0,
                                             "info": {"eigenaar": o.get("eigenaar")}}
    for knelpunt_id in b.eigen_knelpunten():
        k = b.knelpunten[knelpunt_id]
        knopen[knoop("knelpunt", knelpunt_id)] = {
            "soort": "knelpunt", "label": f"{knelpunt_id} {k['naam']}", "gewicht": 0,
            "info": {"mechanisme": k.get("mechanisme"), "niveau": k.get("niveau") if isinstance(k.get("niveau"), list) else None,
                     "mogelijke_rvo_rol": rvo_rol(k), "instrumenten": [instrumentnaam(i) for i in k.get("instrumenten") or []] or None}}
        for instrument in k.get("instrumenten") or []:
            knopen.setdefault(knoop("instrument", instrumentnaam(instrument)), {"soort": "instrument", "label": instrumentnaam(instrument), "gewicht": 0,
                                                                                "info": {"gebruik_door_bedrijf": None}})
    return knopen


def bereik(start: str, keten: list[str], lijnen: list[dict[str, Any]]) -> set[str]:
    """De knopen die vanaf `start` bereikbaar zijn als iedere stap de volgende relatie uit de keten volgt, in beide richtingen."""
    bereikt, rand = {start}, {start}
    for relatie in keten:
        volgende = set()
        for lijn in lijnen:
            if lijn["relatie"] != relatie:
                continue
            if lijn["van"] in rand:
                volgende.add(lijn["naar"])
            if lijn["naar"] in rand:
                volgende.add(lijn["van"])
        rand = volgende - bereikt
        bereikt |= rand
    return bereikt


def _keuze(kaart: dict[str, Any], knopen: dict[str, dict[str, Any]], lijnen: list[dict[str, Any]]) -> dict[str, Any] | None:
    """De keuzelijst voor de vragen met focus {keuze}: iedere knoop van de gekozen soort, met het aantal bereikte hoofdsoort-knopen."""
    keuze = kaart.get("keuze")
    if not keuze:
        return None
    opties = []
    for knoop_id, item in knopen.items():
        if item["soort"] != keuze["soort"]:
            continue
        aantal = sum(1 for k in bereik(knoop_id, keuze["telling"], lijnen) if knopen[k]["soort"] == kaart["hoofdsoort"])
        opties.append({"id": knoop_id, "label": item["label"], "aantal": aantal})
    opties.sort(key=lambda o: (-o["aantal"], o["label"].lower()))
    return {"label": keuze["label"], "soort": keuze["soort"], "opties": opties, "standaard": opties[0]["id"] if opties else None}


def bouw_graaf(model: dict[str, Any], baselines: list[dict[str, Any]], kaart: dict[str, Any], lens: list[dict[str, Any]],
               opgaven: dict[str, dict[str, Any]], deelopgaven: dict[str, dict[str, Any]], knelpunten: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """De graaf uit het bedrijfsmodel, de ontwikkelingen en de kaarten. Geen database, geen model."""
    statussen = frozenset(kaart["ontwikkeling_status"])
    b = Bron(model["companies"], model["technologies"], lens, opgaven, statussen, deelopgaven, ontwikkelingen_uit(baselines, set(statussen)),
             knelpunten, kaart.get("gebeurtenis_knelpunt") or {})
    signalen = _signalen(model)
    knopen = _knopen(b)
    lijnen = []
    for relatie in kaart["relaties"]:
        for lijn in RELATIES[relatie["id"]](b):
            if lijn.van not in knopen or lijn.naar not in knopen:
                raise ValueError(f"Graph-lab: lijn {relatie['id']} wijst naar een onbekende knoop: {lijn.van} -> {lijn.naar}")
            lijnen.append({"van": lijn.van, "naar": lijn.naar, "relatie": relatie["id"], "gewicht": lijn.gewicht,
                           "herkomst": relatie["herkomst"], "signalen": [signalen[s] for s in lijn.signalen[:MAX_SIGNALEN]],
                           **({"info": lijn.info} if lijn.info else {})})
    graad: dict[str, int] = {}
    for lijn in lijnen:
        if lijn["herkomst"] != "afgeleid":
            for kant in (lijn["van"], lijn["naar"]):
                graad[kant] = graad.get(kant, 0) + 1
    for knoop_id, item in knopen.items():
        if item["soort"] not in ("bedrijf", "technologie"):
            item["gewicht"] = graad.get(knoop_id, 0)
    gaten = []
    for gat in kaart["gaten"]:
        aantal, totaal, voorbeelden = GATEN[gat["id"]](b, lijnen)
        gaten.append({**gat, "aantal": aantal, "totaal": totaal, "voorbeelden": [label for label, _ in voorbeelden[:MAX_VOORBEELDEN]],
                      "knopen": [knoop_id for _, knoop_id in voorbeelden[:MAX_VOORBEELDEN]]})
    per_relatie = {r["id"]: 0 for r in kaart["relaties"]}
    for lijn in lijnen:
        per_relatie[lijn["relatie"]] += 1
    volgorde = {soort: n for n, soort in enumerate(SOORTEN)}
    return {
        "knopen": [{"id": k, **v} for k, v in sorted(knopen.items(), key=lambda kv: (volgorde[kv[1]["soort"]], -kv[1]["gewicht"], kv[1]["label"].lower()))],
        "lijnen": lijnen,
        "relaties": [{**r, "aantal": per_relatie[r["id"]]} for r in kaart["relaties"]],
        "gaten": gaten,
        "voorbeelden": [{**v, "beschikbaar": v.get("focus") in (None, KEUZE) or v["focus"] in knopen} for v in kaart.get("voorbeelden") or []],
        "keuze": _keuze(kaart, knopen, lijnen),
        "tellingen": {"knopen": {soort: sum(1 for v in knopen.values() if v["soort"] == soort) for soort in SOORTEN},
                      "lijnen": {h: sum(1 for lijn in lijnen if lijn["herkomst"] == h) for h in HERKOMSTEN},
                      "signalen": len(signalen)},
        "model_calls": 0,
    }


def lees(store: Any) -> dict[str, Any]:
    """De graaf op de huidige database en kaarten, met de teksten voor de pagina uit de kaart."""
    kaart = opdracht()
    ks = huidige_kaartenset()
    lens = [t for domein in ks.lenzen.values() for t in domein.get("technologieen") or [] if isinstance(t, dict)]
    pagina = {k: kaart.get(k) for k in ("titel", "intro", "versie", "review_status", "herkomst", "soorten", "hoofdsoort", "herkomsten", "teksten", "grafen")}
    return {"status": "ready", "kaart": pagina, **bouw_graaf(store._company_model(), store.list_baselines(), kaart, lens, ks.opgaven(),
                                                            deelopgaven_uit(ks.transitiekaart), ks.knelpunten())}
