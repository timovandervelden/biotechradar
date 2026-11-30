"""De kaartenset van de transitieradar: één ingang voor alle kaarten.

`kaarten/kaartenset.yaml` noemt waar elke kaart staat. Lees de kaarten via `load_kaartenset`;
verwijs niet rechtstreeks naar de bestanden. De functie controleert ook de verwijzingen tussen de kaarten.
De inhoud van de transitiekaart zelf controleert `scripts/check_transitiekaart.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
KAARTENSET_PATH = ROOT / "kaarten" / "kaartenset.yaml"
# De keten van de pagina Beleid; regel volgt uit een kernpunt met regel, richting staat buiten de dossiers.
BELEID_ROLLEN = ("probleem", "plan", "regel", "richting")
BELEID_VAN_KRACHT = "van_kracht"


class KaartensetError(ValueError):
    """De kaartenset of een verwijzing tussen kaarten klopt niet."""


def pad(sleutel: str, path: Path = KAARTENSET_PATH) -> Path:
    """Het bestand dat de kaartenset onder `kaarten` of `instellingen` noemt."""
    set_ = yaml.safe_load(path.read_text(encoding="utf-8"))
    for groep in ("kaarten", "instellingen"):
        waarde = (set_.get(groep) or {}).get(sleutel)
        if isinstance(waarde, str):
            return path.resolve().parents[1] / waarde
    raise KaartensetError(f"De kaartenset noemt geen bestand {sleutel!r}.")


@dataclass(frozen=True)
class Kaartenset:
    versie: str
    transitiekaart: dict[str, Any]
    lenzen: dict[str, dict[str, Any]]
    knelpuntenkaart: dict[str, Any]
    instrumentenkaart: dict[str, Any]
    instrumentindex: dict[str, Any]
    beleidsankers: dict[str, Any] = field(default_factory=dict)
    scopevragen: dict[str, Any] = field(default_factory=dict)
    ontwikkelkaart: dict[str, Any] = field(default_factory=dict)
    paden: dict[str, str] = field(default_factory=dict)

    def opgaven(self) -> dict[str, dict[str, Any]]:
        return {o["id"]: o for t in self.transitiekaart["transities"] for o in t["opgaven"]}

    def knelpunten(self) -> dict[str, dict[str, Any]]:
        return {k["id"]: k for k in self.knelpuntenkaart["knelpunten"]}

    def instrumenten(self) -> dict[str, dict[str, Any]]:
        return {i["id"]: i for i in self.instrumentenkaart["instrumenten"]}


def _lees(root: Path, pad: str) -> dict[str, Any]:
    bestand = root / pad
    if not bestand.is_file():
        raise KaartensetError(f"Kaart ontbreekt: {pad}")
    return yaml.safe_load(bestand.read_text(encoding="utf-8"))


def _alle_ids(waarde: Any) -> set[str]:
    """Ieder `id` in een kaart, op elke diepte."""
    if isinstance(waarde, dict):
        return ({waarde["id"]} if isinstance(waarde.get("id"), str) else set()).union(*map(_alle_ids, waarde.values()))
    if isinstance(waarde, list):
        return set().union(*map(_alle_ids, waarde))
    return set()


def _ontwikkelkaart_fouten(kaart: dict[str, Any]) -> list[str]:
    """De regeltabel van het oordeel noemt alleen bestaande oordelen, haakjes en uitkomsten, heeft per regel een uitleg en eindigt
    met één regel zonder voorwaarde."""
    beweging = kaart.get("beweging") or {}
    haakjes = {h["id"] for h in beweging.get("haakjes") or []}
    oordelen, uitkomsten = set(beweging.get("oordelen") or {}), set(beweging.get("uitkomsten") or {})
    regels = beweging.get("regels") or []
    fouten = [f"Ontwikkelkaart: onbekend oordeel {r.get('oordeel')} in de regels" for r in regels if r.get("oordeel") not in oordelen]
    fouten += [f"Ontwikkelkaart, regel {r.get('oordeel')}: zonder uitleg" for r in regels if not isinstance(r.get("uitleg"), str)]
    for regel in regels:
        for haak, uitkomst in {**(regel.get("alle") or {}), **(regel.get("een_van") or {})}.items():
            if haak not in haakjes:
                fouten.append(f"Ontwikkelkaart, regel {regel.get('oordeel')}: onbekende haak {haak}")
            if uitkomst not in uitkomsten:
                fouten.append(f"Ontwikkelkaart, regel {regel.get('oordeel')}: onbekende uitkomst {uitkomst}")
    zonder = [i for i, r in enumerate(regels) if not r.get("alle") and not r.get("een_van")]
    if zonder != [len(regels) - 1]:
        fouten.append("Ontwikkelkaart: alleen de laatste regel van het oordeel is zonder voorwaarde")
    ids = [b.get("id") for b in kaart.get("blokken") or []]
    if len(set(ids)) != len(ids):
        fouten.append("Ontwikkelkaart: ieder blok heeft een uniek id")
    return fouten


def _beleidspagina_fouten(ankers: dict[str, Any], ontwikkelkaart: dict[str, Any], knelpunten: set[str]) -> list[str]:
    """De pagina Beleid: de vier rollen, een rol per anker en alleen een afwijkende rol per kernpunt zonder regel, een label per stand,
    een oordeeltabel met bekende oordelen en voorwaarden die eindigt met één regel zonder voorwaarde, en de indeling over knelpunten."""
    pagina = ankers.get("beleidspagina")
    if pagina is None:
        return []
    rollen = [r.get("id") for r in pagina.get("rollen") or []]
    fouten = [] if rollen == list(BELEID_ROLLEN) else [f"Beleidspagina: de rollen zijn {', '.join(BELEID_ROLLEN)}, in die volgorde"]
    eigen = set(BELEID_ROLLEN) - {"regel"}
    for anker in ankers.get("ankers") or []:
        if anker.get("rol") not in eigen:
            fouten.append(f"Beleidsanker {anker['id']}: onbekende rol {anker.get('rol')}")
        for punt in anker.get("kernpunten") or []:
            if "rol" in punt and ("regel" in punt or punt["rol"] not in eigen):
                fouten.append(f"Beleidsanker {anker['id']}, {punt.get('kop')}: rol {punt['rol']} kan niet (een kernpunt met regel heeft rol regel)")
    standen = {s["id"] for s in ankers.get("standen") or []} | {BELEID_VAN_KRACHT}
    if set(pagina.get("regelstanden") or {}) != standen:
        fouten.append(f"Beleidspagina: regelstanden noemt precies de standen en {BELEID_VAN_KRACHT}")
    oordelen = [o.get("id") for o in pagina.get("oordelen") or []]
    if len(set(oordelen)) != len(oordelen):
        fouten.append("Beleidspagina: ieder oordeel heeft een uniek id")
    bekend = {"schuurt": {True}, "regel": standen, "markt": set((ontwikkelkaart.get("beweging") or {}).get("oordelen") or {}), "rol": set(rollen)}
    regels = pagina.get("oordeel_regels") or []
    for regel in regels:
        if regel.get("oordeel") not in oordelen:
            fouten.append(f"Beleidspagina: onbekend oordeel {regel.get('oordeel')} in de oordeelregels")
        for sleutel, waarde in (regel.get("als") or {}).items():
            waarden = waarde if isinstance(waarde, list) else [waarde]
            if sleutel not in bekend or not waarden or not set(waarden) <= bekend[sleutel]:
                fouten.append(f"Beleidspagina, oordeel {regel.get('oordeel')}: onbekende voorwaarde {sleutel}: {waarde}")
    if [i for i, r in enumerate(regels) if not r.get("als")] != [len(regels) - 1]:
        fouten.append("Beleidspagina: alleen de laatste oordeelregel is zonder voorwaarde")
    if not isinstance(pagina.get("nieuw_dagen"), int) or pagina["nieuw_dagen"] < 1:
        fouten.append("Beleidspagina: nieuw_dagen is een heel getal vanaf 1")
    if not isinstance(pagina.get("max_per_stap"), int) or pagina["max_per_stap"] < 1:
        fouten.append("Beleidspagina: max_per_stap is een heel getal vanaf 1")
    soorten = (pagina.get("beleidssignaal") or {}).get("soorten") or []
    if len({s.get("id") for s in soorten}) != len(soorten) or not all(s.get("woorden") for s in soorten):
        fouten.append("Beleidspagina: iedere soort beleidssignaal heeft een uniek id en woorden")
    indeling = pagina.get("indeling") or {}
    drempel = indeling.get("drempel")
    if not isinstance(drempel, (int, float)) or not 0 < drempel <= 1:
        fouten.append("Beleidspagina: de drempel van de indeling ligt tussen 0 en 1")
    if (indeling.get("geen") or {}).get("id") in knelpunten | {None}:
        fouten.append("Beleidspagina: de keuze geen van de indeling heeft een eigen id, geen knelpunt-id")
    return fouten


def controleer(kaarten: Kaartenset) -> list[str]:
    """Geef de fouten in de verwijzingen tussen de kaarten. Een lege lijst betekent: alles klopt."""
    fouten: list[str] = []
    opgaven = kaarten.opgaven()
    soorten = {s["id"] for s in kaarten.transitiekaart.get("instrumentsoorten", [])}
    idx = kaarten.instrumentindex
    innovatietypen = {t["id"] for t in kaarten.transitiekaart.get("innovatietypen", [])}
    for naam, lens in kaarten.lenzen.items():
        for t in lens.get("technologieen", []):
            fouten += [f"Lens {naam}, {t['id']}: onbekende opgave {o}" for o in t.get("opgaven", []) if o not in opgaven]
            fouten += [f"Lens {naam}, {t['id']}: onbekend mechanisme {m}" for m in t.get("bm", []) if m not in lens.get("mechanismen", {})]
        for i in lens.get("innovaties", []):
            fouten += [f"Lens {naam}, {i['id']}: onbekende opgave {o}" for o in i.get("opgaven", []) if o not in opgaven]
            if i.get("type") not in innovatietypen:
                fouten.append(f"Lens {naam}, {i['id']}: onbekend innovatietype {i.get('type')}")
        ids = [x["id"] for x in [*lens.get("technologieen", []), *lens.get("innovaties", [])]]
        fouten += [f"Lens {naam}: innovatie-id {i} komt dubbel voor" for i in sorted({i for i in ids if ids.count(i) > 1})]
    technologieen = {t["id"] for lens in kaarten.lenzen.values() for t in lens.get("technologieen", [])}
    index = {i["id"] for i in idx.get("instrumenten", [])}
    bron = set(kaarten.instrumenten())
    if index != bron:
        fouten.append(f"Instrumentindex en instrumentenkaart verschillen: {sorted(index ^ bron)}")
    fasen = {f["fase"] for f in idx.get("innovatiefase_naar_instrument", {}).values()}
    xfasen = {f for lijst in kaarten.transitiekaart.get("fasen", {}).values() if isinstance(lijst, list) for f in lijst}
    for xfase, naar in idx.get("xcurvefase_naar_instrumentfase", {}).items():
        if xfase not in xfasen:
            fouten.append(f"Instrumentindex: onbekende fase {xfase} in xcurvefase_naar_instrumentfase")
        fouten += [f"Instrumentindex, {xfase}: onbekende instrumentfase {f}" for f in naar if f not in fasen]
    vlekken = {v["id"] for v in kaarten.transitiekaart.get("witte_vlekken", [])}
    for sleutel, regels in idx.get("witte_vlek_regels", {}).items():
        fouten += [f"Instrumentindex, witte_vlek_regels {sleutel}.{w}: onbekende witte vlek {v}" for w, lijst in regels.items() for v in lijst if v not in vlekken]
    for i in idx.get("instrumenten", []):
        if i["soort"] not in soorten:
            fouten.append(f"Instrument {i['id']}: onbekende instrumentsoort {i['soort']}")
        fouten += [f"Instrument {i['id']}: onbekende fase {f}" for f in i["fase"] if f not in fasen]
        if i["technologie"] != "alle":
            fouten += [f"Instrument {i['id']}: onbekende technologie {t}" for t in i["technologie"] if t not in technologieen]
        if i["opgaven"] != "alle":
            fouten += [f"Instrument {i['id']}: onbekende opgave {o}" for o in i["opgaven"] if o not in opgaven]
    standen = {s["id"] for s in kaarten.beleidsankers.get("standen", [])}
    for anker in kaarten.beleidsankers.get("ankers", []):
        for punt in anker.get("kernpunten", []):
            fouten += [f"Beleidsanker {anker['id']}, {punt['kop']}: onbekende opgave {o}" for o in punt.get("opgaven", []) if o not in opgaven]
            if "regel" in punt and punt["regel"].get("stand") not in standen:
                fouten.append(f"Beleidsanker {anker['id']}, {punt['kop']}: onbekende stand {punt['regel'].get('stand')}")
    labels = (kaarten.scopevragen.get("domein_vraag") or {}).get("labels") or []
    ids = [label.get("id") for label in labels]
    if len(set(ids)) != len(ids) or [label.get("scope") for label in labels].count("in_scope") != 1 or sum(1 for label in labels if label.get("rood")) > 1:
        fouten.append("Scopevragen: ieder label heeft een uniek id, precies één label heeft scope in_scope en hoogstens één heeft rood")
    mech = idx.get("knelpuntmechanisme_naar_instrumentsoort", {})
    for m, lijst in mech.items():
        fouten += [f"Mechanisme {m}: onbekende instrumentsoort {s}" for s in lijst if s not in soorten]
    transitie_ids = _alle_ids(kaarten.transitiekaart) | {m for lens in kaarten.lenzen.values() for m in lens.get("mechanismen", {})}
    for soort, items in (("Knelpunt", kaarten.knelpuntenkaart["knelpunten"]), ("Instrument", kaarten.instrumentenkaart.get("instrumenten", []))):
        fouten += [f"{soort} {item['id']}: transitie {t} staat niet in de transitiekaart of een lens"
                   for item in items for t in item.get("transitie") or [] if t not in transitie_ids]
    for k in kaarten.knelpuntenkaart["knelpunten"]:
        for m in k.get("mechanisme") if isinstance(k.get("mechanisme"), list) else []:
            if m not in mech:
                fouten.append(f"Knelpunt {k['id']}: mechanisme {m} heeft geen instrumentsoort in de index")
    return fouten + _ontwikkelkaart_fouten(kaarten.ontwikkelkaart) + _beleidspagina_fouten(kaarten.beleidsankers, kaarten.ontwikkelkaart, set(kaarten.knelpunten()))


def load_kaartenset(path: Path = KAARTENSET_PATH, streng: bool = True) -> Kaartenset:
    """Lees alle kaarten uit de kaartenset. Met `streng` faalt het bij een fout in de verwijzingen."""
    root = path.resolve().parents[1]
    k = yaml.safe_load(path.read_text(encoding="utf-8"))["kaarten"]
    paden = {naam: pad for naam, pad in k.items() if isinstance(pad, str)}
    paden.update({f"lens:{naam}": pad for naam, pad in k["lenzen"].items()})
    set_ = yaml.safe_load(path.read_text(encoding="utf-8"))
    kaarten = Kaartenset(
        versie=str(set_["versie"]),
        transitiekaart=_lees(root, k["transitiekaart"]),
        lenzen={naam: _lees(root, pad) for naam, pad in k["lenzen"].items()},
        knelpuntenkaart=_lees(root, k["knelpuntenkaart"]),
        instrumentenkaart=_lees(root, k["instrumentenkaart"]),
        instrumentindex=_lees(root, k["instrumentindex"]),
        beleidsankers=_lees(root, k["beleidsankers"]),
        scopevragen=_lees(root, k["scopevragen"]),
        ontwikkelkaart=_lees(root, k["ontwikkelkaart"]),
        paden=paden,
    )
    fouten = controleer(kaarten)
    if streng and fouten:
        raise KaartensetError("; ".join(fouten))
    return kaarten
