#!/usr/bin/env python3
"""Controleert kaarten/transitiekaart.yaml (transitiekaart-v4) en de lenzen.

Controles:
- de YAML leest;
- iedere transitie, opgave en deelopgave heeft een betekenis: een tekst of {value_state: UNKNOWN};
- iedere deelopgave heeft een bak die bestaat, en ja_als en nee_als;
- een bewijspunt van een deelopgave heeft een uniek id, een vraag, ja_als, nee_als en essentieel; minstens één is essentieel;
- een grensgeval van een deelopgave heeft een situatie, antwoord ja of nee, en waarom;
- doelen verwijzen naar een bestaande deelopgave; deelopgaven naar een bestaand doel;
- bakken verwijzen naar bestaande uitgangspunten;
- paden verwijzen naar een bestaand handelingsperspectief; sturingsrichtingen naar bestaande deelopgaven en uitgangspunten;
- overheidstaken verwijzen naar bestaande fasen, systeemfactoren of paden;
- oorzaken verwijzen naar een bestaande systeemfactor;
- begrippen noemen een bestaande laag;
- de identiteit van een ontwikkeling en de regels voor haar innovatie en opgaven hebben een tekst en een herkomst;
- de woordenlijsten voor richting, knelpunteffect, instrumentstatus en de plaatsing hebben per woord een uniek id en een tekst;
- de soort knelpunt bij de plaatsing heeft een vraag en precies een optie per soort uit knelpunt.soorten, plus geen;
- de routetabel van de plaatsing heeft precies een route per optie van de soortvraag plus onbekend, ieder toestand of kiezen,
  en een herkomst;
- de vensters van Onder de radar hebben een uniek id, en hun soorten zijn opties van de soortvraag;
- de vrijstelling op het gemengd-filter noemt alleen innovatietypen en heeft een tekst en een herkomst;
- de soortvraag van de triage heeft een vraag en opties met een uniek id, een naam en een tekst; de ruis-optie bestaat;
- de opgavevraag heeft een vraag met {naam} en {omschrijving}, ja_als met {ja_als}, nee_als met {nee_als} en {nee_altijd}, en een nee_altijd;
  minstens één opgave heeft ja_als en nee_als;
- de innovatievraag heeft per type een vraag en een tekst voor geen; per naam een vraag, een optie met {naam} en {trefwoorden},
  teksten voor nieuw en geen, een drempel tussen 0 en 1 en max_innovaties van minstens 1;
- de deelopgavevraag heeft een vraag met {naam} en {doel} en max_deelopgaven van minstens 1;
- de redenen van de triage hebben een tekst voor haakt_aan, ruis, geen_opgave, twijfel_opgave en onvolledig;
- de innovatietypen hebben een uniek id, een naam en een tekst;
- de toets tegen bestaande ontwikkelingen heeft een vraag, een optie met titel, veranderingszin en object, en een tekst voor nieuw;
- de toets van de opgaven van een ontwikkeling heeft een vraag met naam, betekenis, opgave_betekenis en
  transitie_betekenis, ja_als en nee_als met de criteria van de deelopgave, en een vraag naar de richting met naam;
- de bijdrageschaal heeft de stappen 2, 1, 0 en -1;
- de lenzen verwijzen alleen naar bestaande opgaven; een innovatie in een lens heeft een type uit innovatietypen.

Gebruik: python3 scripts/check_transitiekaart.py [pad-naar-kaart]
"""
from __future__ import annotations

import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("PyYAML ontbreekt: pip install pyyaml")
    sys.exit(2)


def _bewijspunt_fouten(deel_id: str, deel: dict) -> list[str]:
    """Jev krijgt bewijspunten en grensgevallen letterlijk als vraag en criterium; een ontbrekend veld breekt de duiding."""
    fouten: list[str] = []
    punten = [p if isinstance(p, dict) else {} for p in deel.get("bewijspunten") or []]
    for punt in punten:
        ontbreekt = [v for v in ("id", "vraag", "ja_als", "nee_als") if not punt.get(v)]
        ontbreekt += [] if isinstance(punt.get("essentieel"), bool) else ["essentieel"]
        if ontbreekt:
            fouten.append(f"deelopgave {deel_id}: bewijspunt {punt.get('id')} mist {', '.join(ontbreekt)}")
    ids = [p.get("id") for p in punten]
    if len(set(ids)) != len(ids):
        fouten.append(f"deelopgave {deel_id}: bewijspunt-id komt dubbel voor")
    if punten and not any(p.get("essentieel") is True for p in punten):
        fouten.append(f"deelopgave {deel_id}: minstens één bewijspunt moet essentieel zijn")
    for geval in deel.get("grensgevallen") or []:
        if not (isinstance(geval, dict) and geval.get("situatie") and geval.get("waarom") and geval.get("antwoord") in ("ja", "nee")):
            fouten.append(f"deelopgave {deel_id}: grensgeval vraagt situatie, antwoord ja of nee, en waarom")
    return fouten


def _betekenis_fout(soort: str, item: dict) -> list[str]:
    """De AI krijgt bij iedere deelopgave de betekenis van deelopgave, opgave en transitie; een open waarde blijft UNKNOWN."""
    waarde = item.get("betekenis")
    if (isinstance(waarde, str) and waarde.strip()) or (isinstance(waarde, dict) and waarde.get("value_state") == "UNKNOWN"):
        return []
    return [f"{soort} {item.get('id')}: betekenis ontbreekt (een tekst of {{value_state: UNKNOWN}})"]


def _ids(items, key="id"):
    return {item[key] for item in items if isinstance(item, dict) and key in item}


def _plekken(tekst, namen) -> bool:
    return all(f"{{{naam}}}" in str(tekst or "") for naam in namen)


def _tekst(item) -> bool:
    return isinstance(item, dict) and bool(item.get("tekst"))


def _triage_fouten(triage: dict, kaart: dict) -> list[str]:
    """Jev krijgt de vragen van de poort letterlijk uit de kaart; een ontbrekend veld of een verkeerde plaatshouder breekt de triage."""
    fouten: list[str] = []
    soortvraag = triage.get("soortvraag")
    if soortvraag is not None:
        opties = soortvraag.get("opties") if isinstance(soortvraag, dict) else None
        opties = opties if isinstance(opties, list) else []
        ids = [o.get("id") for o in opties if isinstance(o, dict)]
        if not (isinstance(soortvraag, dict) and soortvraag.get("vraag") and opties and len(ids) == len(opties) and len(set(ids)) == len(ids)
                and all(o.get("naam") and o.get("tekst") for o in opties if isinstance(o, dict))):
            fouten.append("toets.triage.soortvraag: een vraag en opties met een uniek id, een naam en een tekst")
        if isinstance(soortvraag, dict) and soortvraag.get("ruis") not in ids:
            fouten.append("toets.triage.soortvraag: ruis is het id van een optie")
    opgavevraag = triage.get("opgavevraag")
    if opgavevraag is not None:
        if not (isinstance(opgavevraag, dict) and _plekken(opgavevraag.get("vraag"), ("naam", "omschrijving")) and _plekken(opgavevraag.get("ja_als"), ("ja_als",))
                and _plekken(opgavevraag.get("nee_als"), ("nee_als", "nee_altijd")) and opgavevraag.get("nee_altijd")):
            fouten.append("toets.triage.opgavevraag: een vraag met {naam} en {omschrijving}, ja_als met {ja_als}, nee_als met {nee_als} en {nee_altijd}, en een nee_altijd")
        if not any(o.get("ja_als") and o.get("nee_als") for t in kaart.get("transities", []) for o in t.get("opgaven", []) if isinstance(o, dict)):
            fouten.append("toets.triage.opgavevraag: minstens één opgave heeft ja_als en nee_als")
    innovatievraag = triage.get("innovatievraag")
    if innovatievraag is not None:
        innovatievraag = innovatievraag if isinstance(innovatievraag, dict) else {}
        soort = innovatievraag.get("type")
        if not (isinstance(soort, dict) and soort.get("vraag") and _tekst(soort.get("geen"))):
            fouten.append("toets.triage.innovatievraag.type: een vraag en een tekst voor geen")
        naam = innovatievraag.get("naam")
        if not (isinstance(naam, dict) and naam.get("vraag") and _plekken(naam.get("optie"), ("naam", "trefwoorden")) and _tekst(naam.get("nieuw")) and _tekst(naam.get("geen"))
                and isinstance(naam.get("drempel"), (int, float)) and 0 < naam["drempel"] < 1
                and isinstance(naam.get("max_innovaties"), int) and naam["max_innovaties"] >= 1):
            fouten.append("toets.triage.innovatievraag.naam: een vraag, een optie met {naam} en {trefwoorden}, teksten voor nieuw en geen, "
                          "een drempel tussen 0 en 1 en max_innovaties van minstens 1")
    deelopgavevraag = triage.get("deelopgavevraag")
    if deelopgavevraag is not None and not (isinstance(deelopgavevraag, dict) and _plekken(deelopgavevraag.get("vraag"), ("naam", "doel"))
                                            and isinstance(deelopgavevraag.get("max_deelopgaven"), int) and deelopgavevraag["max_deelopgaven"] >= 1):
        fouten.append("toets.triage.deelopgavevraag: een vraag met {naam} en {doel} en max_deelopgaven van minstens 1")
    redenen = triage.get("redenen")
    if redenen is not None and not (isinstance(redenen, dict) and all(redenen.get(reden) for reden in ("haakt_aan", "ruis", "geen_opgave", "twijfel_opgave", "onvolledig"))):
        fouten.append("toets.triage.redenen: een tekst voor haakt_aan, ruis, geen_opgave, twijfel_opgave en onvolledig")
    return fouten


def check(kaart_pad: Path) -> list[str]:
    fouten: list[str] = []
    kaart = yaml.safe_load(kaart_pad.read_text(encoding="utf-8"))
    if kaart.get("schema_versie") != "transitiekaart-v4":
        fouten.append("schema_versie moet transitiekaart-v4 zijn")

    lagen = _ids(kaart.get("lagen", []))
    bakken = set(kaart.get("bakken", {}).keys())
    principes = _ids(kaart.get("uitgangspunten", []))
    paden = _ids(kaart.get("paden", []))
    sys_ids = _ids(kaart.get("systeemfactoren", []))
    hp_kolommen = kaart.get("handelingsperspectief", {}).get("kolommen", []) or kaart.get("handelingsperspectieven", [])
    hp_ids = _ids(hp_kolommen)
    fasen = set(kaart.get("fasen", {}).get("opbouw", [])) | set(kaart.get("fasen", {}).get("afbouw", []))

    for naam, begrip in kaart.get("begrippen", {}).items():
        if begrip.get("laag") not in lagen:
            fouten.append(f"begrip {naam}: laag '{begrip.get('laag')}' bestaat niet")

    plaatsing = kaart.get("toets", {}).get("plaatsing", {})
    begrippen = kaart.get("begrippen", {})
    woordenlijsten = {"begrippen.richting.waarden": begrippen.get("richting", {}).get("waarden"),
                      "begrippen.knelpunt.effect.waarden": begrippen.get("knelpunt", {}).get("effect", {}).get("waarden"),
                      "instrumentstatus": kaart.get("instrumentstatus"),
                      **{f"toets.plaatsing.{stap}.{lijst}": plaatsing.get(stap, {}).get(lijst)
                         for stap, lijst in (("rol", "opties"), ("ontwikkeling", "geen_keuze"), ("knelpuntsoort", "opties"))},
                      "toets.triage.fasevraag.opties": kaart.get("toets", {}).get("triage", {}).get("fasevraag", {}).get("opties")}
    for naam, woorden in woordenlijsten.items():
        if woorden is None:
            continue
        if not isinstance(woorden, list):
            woorden = [woorden]
        ids = [w["id"] for w in woorden if isinstance(w, dict) and w.get("id")]
        if len(ids) != len(woorden) or len(set(ids)) != len(ids) or not all(isinstance(w.get("tekst"), str) and w["tekst"] for w in woorden):
            fouten.append(f"woordenlijst {naam}: ieder woord heeft een uniek id en een tekst")

    knelpuntsoort = plaatsing.get("knelpuntsoort")
    if knelpuntsoort is not None:
        opties = {w.get("id") for w in knelpuntsoort.get("opties") or [] if isinstance(w, dict)}
        soorten = _ids(kaart.get("knelpunt", {}).get("soorten", []))
        if not knelpuntsoort.get("vraag") or opties != soorten | {"geen"}:
            fouten.append("toets.plaatsing.knelpuntsoort: een vraag en precies een optie per knelpunt.soorten, plus geen")

    soort_ids = _ids((kaart.get("toets", {}).get("triage", {}).get("soortvraag") or {}).get("opties") or [])
    route = plaatsing.get("route_per_soort")
    if route is not None:
        tabel = route.get("tabel") if isinstance(route, dict) else None
        if not (isinstance(tabel, dict) and set(tabel) == soort_ids | {"onbekend"} and set(tabel.values()) <= {"toestand", "kiezen"} and route.get("herkomst")):
            fouten.append("toets.plaatsing.route_per_soort: een tabel met precies een route per optie van toets.triage.soortvraag plus onbekend, "
                          "ieder toestand of kiezen, en een herkomst")

    vensters = kaart.get("onder_de_radar", {}).get("vensters")
    if vensters is not None:
        venster_ids = [v.get("id") for v in vensters if isinstance(v, dict)]
        soorten = {s for v in vensters if isinstance(v, dict) for s in v.get("soorten") or []}
        if len(venster_ids) != len(vensters) or len(set(venster_ids)) != len(venster_ids) or not all(venster_ids) or not soorten <= soort_ids:
            fouten.append("onder_de_radar.vensters: ieder venster heeft een uniek id; soorten zijn opties van toets.triage.soortvraag")

    fasevraag = kaart.get("toets", {}).get("triage", {}).get("fasevraag")
    if fasevraag is not None:
        opties = [w.get("id") for w in fasevraag.get("opties") or [] if isinstance(w, dict)]
        x_curve = kaart.get("fasen", {})
        if not fasevraag.get("vraag") or opties != [*x_curve.get("opbouw", []), *x_curve.get("afbouw", []), "niet_te_zeggen"]:
            fouten.append("toets.triage.fasevraag: een vraag en precies een optie per fase in fasen.opbouw en fasen.afbouw, plus niet_te_zeggen")

    fouten += _triage_fouten(kaart.get("toets", {}).get("triage", {}), kaart)

    innovatietypen = kaart.get("innovatietypen")
    if innovatietypen is not None:
        typen = [t for t in innovatietypen if isinstance(t, dict)]
        type_ids = [t.get("id") for t in typen]
        if len(typen) != len(innovatietypen) or len(set(type_ids)) != len(type_ids) or not all(t.get(veld) for t in typen for veld in ("id", "naam", "tekst")):
            fouten.append("innovatietypen: ieder type heeft een uniek id, een naam en een tekst")

    vrijstelling = kaart.get("innovatie", {}).get("vrijstelling_gemengd")
    if vrijstelling is not None and not (isinstance(vrijstelling, dict) and isinstance(vrijstelling.get("typen"), list)
                                         and set(vrijstelling["typen"]) <= _ids(kaart.get("innovatietypen", []) or [])
                                         and vrijstelling.get("tekst") and vrijstelling.get("herkomst")):
        fouten.append("innovatie.vrijstelling_gemengd: typen uit innovatietypen, een tekst en een herkomst")

    for sleutel in ("identiteit", "innovatie", "opgaven"):
        regel = begrippen.get("ontwikkeling", {}).get(sleutel)
        if regel is not None and not (isinstance(regel, dict) and regel.get("tekst") and regel.get("herkomst")):
            fouten.append(f"begrippen.ontwikkeling.{sleutel}: een tekst en een herkomst")

    bestaand = kaart.get("toets", {}).get("bestaand")
    if bestaand is not None and not (isinstance(bestaand, dict) and all(bestaand.get(veld) for veld in ("data_noot", "vraag", "optie", "nieuw", "herkomst"))
                                     and all(f"{{{naam}}}" in str(bestaand["optie"]) for naam in ("titel", "veranderingszin", "object"))):
        fouten.append("toets.bestaand: data_noot, vraag, nieuw, herkomst en een optie met {titel}, {veranderingszin} en {object}")

    opgaven_toets = kaart.get("toets", {}).get("opgaven")
    plekken = {"vraag": ("naam", "betekenis", "opgave_betekenis", "transitie_betekenis"), "ja_als": ("ja_als",), "nee_als": ("nee_als",), "richting": ("naam",)}
    if opgaven_toets is not None and not (isinstance(opgaven_toets, dict) and opgaven_toets.get("data_noot") and opgaven_toets.get("herkomst")
                                          and all(f"{{{naam}}}" in str(opgaven_toets.get(veld) or "") for veld, namen in plekken.items() for naam in namen)):
        fouten.append("toets.opgaven: data_noot, herkomst, een vraag met {naam}, {betekenis}, {opgave_betekenis} en {transitie_betekenis}, "
                      "ja_als met {ja_als}, nee_als met {nee_als} en een richting met {naam}")

    if "bijdrage_schaal" in kaart and set(kaart["bijdrage_schaal"]) != {2, 1, 0, -1}:
        fouten.append("bijdrage_schaal: de stappen zijn 2, 1, 0 en -1")

    for bak, inhoud in kaart.get("bakken", {}).items():
        for pr in inhoud.get("uitgangspunten", []):
            if pr not in principes:
                fouten.append(f"bak {bak}: uitgangspunt {pr} bestaat niet")

    opgaven: set[str] = set()
    deelopgaven: dict[str, dict] = {}
    doelen: dict[str, dict] = {}
    for transitie in kaart.get("transities", []):
        fouten += _betekenis_fout("transitie", transitie)
        for doel in transitie.get("doelen_en_afspraken", []) or []:
            doelen[doel["id"]] = doel
        for opgave in transitie.get("opgaven", []):
            opgaven.add(opgave["id"])
            fouten += _betekenis_fout("opgave", opgave)
            for deel in opgave.get("deelopgaven", []) or []:
                if isinstance(deel, dict):
                    deelopgaven[deel["id"]] = deel
        for deel in transitie.get("deelopgaven_elders", []) or []:
            deelopgaven[deel["id"]] = deel
            if deel.get("onder_opgave") and deel["onder_opgave"] not in _alle_opgaven(kaart):
                fouten.append(f"deelopgave {deel['id']}: onder_opgave {deel['onder_opgave']} bestaat niet")

    for deel_id, deel in deelopgaven.items():
        fouten += _betekenis_fout("deelopgave", deel)
        if deel.get("bak") not in bakken:
            fouten.append(f"deelopgave {deel_id}: bak '{deel.get('bak')}' bestaat niet")
        for veld in ("ja_als", "nee_als"):
            if not deel.get(veld):
                fouten.append(f"deelopgave {deel_id}: {veld} ontbreekt")
        doel = deel.get("doel")
        if isinstance(doel, str) and doel not in doelen:
            fouten.append(f"deelopgave {deel_id}: doel {doel} bestaat niet")
        fouten += _bewijspunt_fouten(deel_id, deel)
    for doel_id, doel in doelen.items():
        if doel.get("deelopgave") is not None and doel.get("deelopgave") not in deelopgaven:
            fouten.append(f"doel {doel_id}: deelopgave {doel.get('deelopgave')} bestaat niet")
        if doel.get("bak") not in bakken:
            fouten.append(f"doel {doel_id}: bak '{doel.get('bak')}' bestaat niet")

    for pad in kaart.get("paden", []):
        hp = pad.get("handelingsperspectief")
        if isinstance(hp, str) and hp not in hp_ids:
            fouten.append(f"pad {pad['id']}: handelingsperspectief {hp} bestaat niet")

    for kolom in hp_kolommen:
        for item in kolom.get("stuurt_op", []) or []:
            deel = item.get("deelopgave")
            if deel is not None and deel not in deelopgaven:
                fouten.append(f"handelingsperspectief {item['id']}: deelopgave {deel} bestaat niet")
            pr = item.get("uitgangspunt")
            if pr is not None and pr not in principes:
                fouten.append(f"handelingsperspectief {item['id']}: uitgangspunt {pr} bestaat niet")

    for taak in kaart.get("overheidstaken", []):
        for ref in taak.get("past_bij", []):
            if ref not in fasen | sys_ids | paden:
                fouten.append(f"overheidstaak {taak['id']}: past_bij {ref} bestaat niet")

    for oorzaak in kaart.get("oorzaken", []):
        if oorzaak.get("systeemfactor") not in sys_ids:
            fouten.append(f"oorzaak {oorzaak['id']}: systeemfactor {oorzaak.get('systeemfactor')} bestaat niet")

    # lenzen
    alle_opgaven = _alle_opgaven(kaart)
    for lens_pad in sorted((kaart_pad.parent / "domeinen").glob("*/lens.yaml")):
        domein = lens_pad.parent.name
        if domein.startswith("_"):
            continue
        lens = yaml.safe_load(lens_pad.read_text(encoding="utf-8"))
        for tech in lens.get("technologieen", []):
            for opgave in tech.get("opgaven", []):
                if opgave not in alle_opgaven:
                    fouten.append(f"lens {domein}, {tech['id']}: opgave {opgave} bestaat niet")
            for bm in tech.get("bm", []) or tech.get("mechanismen", []) or []:
                if bm not in lens.get("mechanismen", {}):
                    fouten.append(f"lens {domein}, {tech['id']}: mechanisme {bm} bestaat niet")
        type_ids = _ids(kaart.get("innovatietypen", []) or [])
        for innovatie in lens.get("innovaties", []) or []:
            for opgave in innovatie.get("opgaven", []) or []:
                if opgave not in alle_opgaven:
                    fouten.append(f"lens {domein}, {innovatie['id']}: opgave {opgave} bestaat niet")
            if innovatie.get("type") not in type_ids:
                fouten.append(f"lens {domein}, {innovatie['id']}: innovatietype {innovatie.get('type')} bestaat niet")
        for t in lens.get("primaire_transities", []):
            if t not in {tr["id"] for tr in kaart.get("transities", [])}:
                fouten.append(f"lens {domein}: transitie {t} bestaat niet")

    return fouten


def _alle_opgaven(kaart) -> set[str]:
    ids: set[str] = set()
    for transitie in kaart.get("transities", []):
        ids |= _ids(transitie.get("opgaven", []))
    return ids


def main() -> int:
    pad = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("kaarten/transitiekaart.yaml")
    fouten = check(pad)
    kaart = yaml.safe_load(pad.read_text(encoding="utf-8"))
    aantal_deel = sum(
        len([d for d in (o.get("deelopgaven") or []) if isinstance(d, dict)])
        for t in kaart.get("transities", []) for o in t.get("opgaven", [])
    ) + sum(len(t.get("deelopgaven_elders") or []) for t in kaart.get("transities", []))
    aantal_opg = len(_alle_opgaven(kaart))
    print(f"{pad}: {len(kaart.get('transities', []))} transities, {aantal_opg} opgaven, {aantal_deel} deelopgaven, "
          f"{len(kaart.get('paden', []))} paden, {len(kaart.get('uitgangspunten', []))} uitgangspunten, "
          f"{len(kaart.get('begrippen', {}))} begrippen")
    for fout in fouten:
        print(f"FOUT: {fout}")
    print(f"{len(fouten)} fouten")
    return 1 if fouten else 0


if __name__ == "__main__":
    sys.exit(main())
