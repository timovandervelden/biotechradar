"""Context voor de AI-stappen uit de kaartenset (`kaarten/kaartenset.yaml`).

Eén plek die de kaarten omzet naar wat Jev en het taalmodel krijgen:

- **Transitie.** De opties zijn de deelopgaven van de transitiekaart (`VT-*`), met `ja_als`, `nee_als`, doel, bak,
  opgave, herkenning, grensgevallen, bewijspunten, `onvoldoende_bewijs` en `tegenvraag` uit de kaart.
  Uitgangspunten (`PR-*`) en systeemfactoren (`SYS-*`) komen uit de transitiekaart.
- **Knelpunten en instrumenten.** De knelpuntenkaart en de instrumentenkaart uit de kaartenset, gecontroleerd volgens
  `contextkaart-v1`. De instrumentindex levert het voorfilter.
- **Regels.** De regels R1 tot en met R16 van de transitiekaart.
- **Toetsvragen.** De vragen, opties en criteria die Jev krijgt bij de triage, de plaatsing en de duiding, uit `toets` van de transitiekaart.
- **Triage.** De opgaven met een ja- en nee-criterium (`opgavecatalogus`), de deelopgaven (`triage_catalogus`), en de innovaties
  en innovatietypen uit de lenzen en de transitiekaart (`innovaties`, `innovatietypen`).

Het taalmodel en Jev zien dus dezelfde ID's als het bord, de kern van een ontwikkeling en de demo.
De pagina's krijgen de kaarten via `kaartweergave` (op `/api/transitiekaart`), rechtstreeks uit de yaml.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .kaartenset import KAARTENSET_PATH, Kaartenset, load_kaartenset

# Het innovatietype van de technologieën in een lens; de innovaties van de andere typen noemen hun type zelf (transitiekaart, `innovatie.startlijst`).
TECHNOLOGIE_TYPE = "technologisch"
WOORDENLIJSTEN = {"richting": ("begrippen", "richting", "waarden"), "knelpunt_effect": ("begrippen", "knelpunt", "effect", "waarden")}


def _stempel(path: Path) -> tuple[tuple[str, float], ...]:
    """Wijzigingstijd van de kaartenset en alle kaarten; een wijziging leest de kaarten opnieuw."""
    paden = [path] + sorted(path.resolve().parent.rglob("*.yaml"))
    return tuple((str(p), p.stat().st_mtime) for p in paden if p.exists())


@lru_cache(maxsize=4)
def _geladen(path: str, stempel: tuple[tuple[str, float], ...]) -> Kaartenset:
    return load_kaartenset(Path(path))


KNELPUNT_VELDEN = ("id", "naam", "omschrijving", "domein", "matchbaar", "mechanisme", "niveau", "getroffen_fase", "verergert_als", "verbetert_als", "transitie", "herkenning")
INSTRUMENT_VELDEN = ("id", "naam", "soort", "aanvraagbaar", "doel", "steunvorm", "activiteit", "fase", "domein", "thema", "status")


def _plat(waarde: Any) -> Any:
    """Platte waarde uit een contextkaart-veld; UNKNOWN en dergelijke worden None."""
    if isinstance(waarde, dict) and "value_state" in waarde:
        return waarde.get("waarde") if waarde["value_state"] in ("KNOWN", "CONFLICT", "VARIES") else None
    return waarde


def kaartweergave(path: Path = KAARTENSET_PATH) -> dict[str, Any]:
    """De kaartenset als JSON voor de pagina's en de ontwikkelingen: de transitiekaart, de lens, een compacte
    knelpunten- en instrumentenkaart, de instrumentindex, de beleidsankers en de ontwikkelkaart. Gecachet zolang geen kaart wijzigt."""
    return _weergave(str(path), _stempel(path))


@lru_cache(maxsize=4)
def _weergave(path: str, stempel: tuple[tuple[str, float], ...]) -> dict[str, Any]:
    ks = _geladen(path, stempel)
    knelpunten = [{veld: item.get(veld) for veld in KNELPUNT_VELDEN if veld in item} for item in ks.knelpuntenkaart.get("knelpunten", [])]
    instrumenten = [{veld: _plat(item.get(veld)) for veld in INSTRUMENT_VELDEN if veld in item} for item in ks.instrumentenkaart.get("instrumenten", [])]
    data = {"kaart": ks.transitiekaart, "lens": next(iter(ks.lenzen.values()), {}), "knelpunten": knelpunten, "instrumenten": instrumenten,
            "instrumentindex": ks.instrumentindex, "beleidsankers": ks.beleidsankers, "ontwikkelkaart": ks.ontwikkelkaart,
            "kaartenset": {"versie": ks.versie, "paden": ks.paden}}
    # Via JSON: datums worden tekst, en de cache deelt geen objecten met de kaartenset.
    return json.loads(json.dumps(data, ensure_ascii=False, default=str))


def huidige_kaartenset(path: Path = KAARTENSET_PATH) -> Kaartenset:
    """De kaartenset, gecontroleerd en gecachet zolang geen kaart wijzigt."""
    return _geladen(str(path), _stempel(path))


def doelen(ks: Kaartenset) -> dict[str, dict[str, Any]]:
    return {d["id"]: d for t in ks.transitiekaart["transities"] for d in t.get("doelen_en_afspraken") or []}


def deelopgaven(ks: Kaartenset) -> list[dict[str, Any]]:
    """Alle deelopgaven in kaartvolgorde, met opgave en transitie erbij, en hun betekenis uit de kaart."""
    opgaven = ks.opgaven()
    uit: list[dict[str, Any]] = []
    for t in ks.transitiekaart["transities"]:
        transitie = {"transitie": t["id"], "transitie_betekenis": kaartwaarde(t.get("betekenis"))}
        for o in t.get("opgaven") or []:
            uit += [{**d, "opgave": o["id"], "opgave_naam": o.get("naam"), "opgave_betekenis": kaartwaarde(o.get("betekenis")), **transitie}
                    for d in o.get("deelopgaven") or [] if isinstance(d, dict)]
        uit += [{**d, "opgave": d.get("onder_opgave"), "opgave_betekenis": kaartwaarde((opgaven.get(d.get("onder_opgave")) or {}).get("betekenis")),
                 **transitie, "elders": True} for d in t.get("deelopgaven_elders") or []]
    return uit


def oude_codes(ks: Kaartenset) -> dict[str, str]:
    """Vertaling van een oude CON-code naar de deelopgave of het pad van de transitiekaart.

    Alleen voor triageruns en labels van vóór de vragen per deelopgave. Weg na de hertriage van alle kaarten.
    """
    uit: dict[str, str] = {}
    for item in deelopgaven(ks) + list(ks.transitiekaart.get("paden") or []):
        for code in str(item.get("oude_code") or "").split(","):
            if code.strip().startswith("CON-"):
                uit[code.strip()] = item["id"]
    return uit


def _doeltekst(ks: Kaartenset, doel: Any) -> tuple[str | None, Any]:
    if isinstance(doel, str):
        d = doelen(ks).get(doel) or {}
        return d.get("tekst"), d.get("jaar")
    if isinstance(doel, dict):
        return doel.get("noot"), None
    return None, None




def opgavecatalogus(ks: Kaartenset) -> list[dict[str, Any]]:
    """De opgavevragen aan de poort van de triage: iedere opgave van de transitiekaart met een ja- en een nee-criterium."""
    return [{"id": o["id"], "kind": "opgave", "name": o.get("naam"), "omschrijving": o.get("omschrijving_rvo"),
             "include": o["ja_als"], "exclude": o["nee_als"], "transitie": t["id"]}
            for t in ks.transitiekaart["transities"] for o in t.get("opgaven") or [] if o.get("ja_als") and o.get("nee_als")]


def opgavefilter(ks: Kaartenset) -> list[dict[str, Any]]:
    """Wat de triage aan een signaal kan toekennen, per transitie in kaartvolgorde: de opgaven aan de poort en de opgaven
    waar een deelopgave uit `deelopgaven_elders` onder valt, elk met haar deelopgaven."""
    deel = deelopgaven(ks)
    toekenbaar = {o["id"] for o in opgavecatalogus(ks)} | {d["opgave"] for d in deel if d.get("elders")}
    boom = []
    for t in ks.transitiekaart["transities"]:
        opgaven = [{"id": o["id"], "naam": o.get("naam"),
                    "deelopgaven": [{"id": d["id"], "naam": d.get("naam")} for d in deel if d["opgave"] == o["id"]]}
                   for o in t.get("opgaven") or [] if o["id"] in toekenbaar]
        if opgaven:
            boom.append({"id": t["id"], "naam": t.get("kort"), "opgaven": opgaven})
    return boom


def triage_catalogus(ks: Kaartenset) -> list[dict[str, Any]]:
    """De deelopgaven van de transitiekaart als kandidaten voor de tweede triage-aanroep, met het ID uit de kaart.

    `elders` is waar voor een deelopgave uit `deelopgaven_elders`: zij hoort bij een opgave van een andere transitie.
    """
    catalogus = []
    for d in deelopgaven(ks):
        tekst, _ = _doeltekst(ks, d.get("doel"))
        catalogus.append({"id": d["id"], "kind": "deelopgave", "name": d.get("naam"), "doel": tekst or d.get("naam"),
                          "opgave": d.get("opgave"), "transitie": d.get("transitie"), "elders": bool(d.get("elders")),
                          "include": d.get("ja_als"), "exclude": d.get("nee_als")})
    return catalogus


def innovatietypen(ks: Kaartenset) -> list[dict[str, Any]]:
    """De innovatietypen van de transitiekaart: per type een id, een naam en een tekst."""
    return ks.transitiekaart["innovatietypen"]


def innovaties(ks: Kaartenset) -> list[dict[str, Any]]:
    """Alle innovaties uit de lenzen van de domeinen: de technologieën (type `TECHNOLOGIE_TYPE`) en de innovaties van de andere typen.

    `ondersteunend` is waar voor een technologie met de kleur ondersteunend, zoals opschalingscapaciteit.
    """
    uit = []
    for lens in ks.lenzen.values():
        uit += [{"id": t["id"], "naam": t["naam"], "type": TECHNOLOGIE_TYPE, "trefwoorden": [str(w) for w in t.get("trefwoorden") or []],
                 "ondersteunend": t.get("kleur") == "ondersteunend"} for t in lens.get("technologieen") or [] if isinstance(t, dict)]
        uit += [{"id": i["id"], "naam": i["naam"], "type": i.get("type"), "trefwoorden": [str(w) for w in i.get("trefwoorden") or []],
                 "ondersteunend": False} for i in lens.get("innovaties") or [] if isinstance(i, dict)]
    return uit


def kaartwaarde(waarde: Any) -> str | None:
    """Een lijst als tekst; een open waarde ({value_state: UNKNOWN}) blijft zichtbaar als die state."""
    if isinstance(waarde, list):
        return ", ".join(map(str, waarde)) or None
    if isinstance(waarde, dict):
        return waarde.get("value_state")
    return waarde


def woordenlijst(ks: Kaartenset, naam: str) -> list[dict[str, Any]]:
    """Een vaste woordenlijst uit de transitiekaart: per woord een `id` en een `tekst`."""
    waarde: Any = ks.transitiekaart
    for sleutel in WOORDENLIJSTEN[naam]:
        waarde = waarde[sleutel]
    return waarde


def toetsvragen(ks: Kaartenset, stap: str) -> dict[str, Any]:
    """De vragen en criteria voor Jev bij een stap uit `toets` van de transitiekaart, zoals `triage` of `plaatsing`."""
    return ks.transitiekaart["toets"][stap]


def regels(ks: Kaartenset) -> list[dict[str, Any]]:
    return [{"id": r["id"], "tekst": r["tekst"], "herkomst": "kaart"} for r in ks.transitiekaart.get("regels") or []]



def instrumentindex(ks: Kaartenset) -> dict[str, dict[str, Any]]:
    return {i["id"]: i for i in (ks.instrumentindex or {}).get("instrumenten") or []}


def technologie_namen(ks: Kaartenset) -> dict[str, str]:
    """Per technologie (onderwerp) uit de lenzen van de domeinen: de naam."""
    return {t["id"]: t["naam"] for lens in ks.lenzen.values() for t in lens.get("technologieen") or [] if isinstance(t, dict)}


def lens_trefwoorden(ks: Kaartenset) -> dict[str, list[str]]:
    """Per onderwerp (TF) de trefwoorden uit de lenzen. Alleen voor het voorfilter, nooit als bewijs."""
    return {t["id"]: [str(w).lower() for w in t.get("trefwoorden") or []]
            for lens in ks.lenzen.values() for t in lens.get("technologieen") or []}
