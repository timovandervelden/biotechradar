"""Opgaven, kern en knelpunt op de ontwikkeling (backbone-stap B3).

Een ontwikkeling raakt een of meer deelopgaven, elk met een eigen richting (`begrippen.ontwikkeling.opgaven` in de
transitiekaart). De eerste opgave is de hoofdopgave: zij bepaalt alleen de volgorde. De kern van een ontwikkeling is:
hoofdopgave + pad + innovatie. De kern is een label achteraf. Wat één ontwikkeling is, volgt uit de inhoud van de
signalen (`begrippen.ontwikkeling.identiteit`). De deelopgaven en paden komen uit de transitiekaart
(`kaarten/transitiekaart.yaml`, gelezen via `kaart_context.kaartweergave`). De innovatie staat apart op de ontwikkeling
(innovatie.py). Een opgeslagen onderwerp (vrije tekst) blijft in de kern staan; het scherm vraagt er niet meer om.

Het pad is geen eigen keuze maar een combinatie (`paden_criteria.afleiding`): de kant komt uit de groep van de fase op
de X-curve, het onderdeel uit de gebeurtenissen op de signaalkaarten (`onderdeel_uit_gebeurtenis`), met het onderdeel
van de bak van de deelopgave als terugval. De code kent de namen van kanten, groepen en onderdelen niet; zij leest ze
uit de kaart, zodat een andere transitiekaart andere assen kan hebben.

- Code telt de deelopgaven uit de triage van de geplaatste signalen; Jev toetst de kandidaten (opgaven_jev.py).
- Een mens bevestigt, haalt weg, voegt toe of zet de richting. Een opgave met herkomst mens verandert alleen door een mens.
  Opgaven en kern staan in de versie-inhoud van de ontwikkeling, zodat iedere wijziging een nieuwe versie is en de
  vorige bewaard blijft.
- Het knelpunt is alleen van de specialist: ingevoerd of gekozen uit de knelpuntenkaart. Geen model leidt het af.
  Jev toetst later per signaal of het signaal het knelpunt raakt (B4).
"""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
from typing import Any

from .herkomst import door_mens
from ..kaart_context import TECHNOLOGIE_TYPE, kaartwaarde, kaartweergave
from ..regio import FOCUS, LABELS as REGIO_LABELS, STAND_LABELS
from . import innovatie

KERN_VERSION = "ontwikkeling-kern-v1"
MAX_ONDERWERP = 120
MAX_KNELPUNT_NAAM = 200
MAX_TOELICHTING = 400


def _lijst(value: Any) -> list[str]:
    """Een veld dat een tekst of een lijst teksten mag zijn, als lijst."""
    return [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, str)]


def clip(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


@lru_cache(maxsize=1)
def kaart() -> dict[str, Any]:
    """De transitiekaart zoals de ontwikkelingen haar nodig hebben: deelopgaven, paden, knelpunten, soorten knelpunt, de identiteit, de
    technologieregel en de Jev-vragen. Met de lens, de beleidsankers, de instrumentindex en de ontwikkelkaart voor het dossier."""
    data = kaartweergave()
    k = data["kaart"]
    lens = data.get("lens") or {}
    bakken = {bak_id: {"naam": bak.get("naam"), "onderdeel": bak.get("pad_onderdeel"), "uitgangspunten": bak.get("uitgangspunten") or []}
              for bak_id, bak in (k.get("bakken") or {}).items()}
    opgaven = {o["id"]: o for t in k.get("transities") or [] for o in t.get("opgaven") or [] if isinstance(o, dict) and o.get("id")}
    deelopgaven: dict[str, dict[str, Any]] = {}

    def deelopgave(deel: dict[str, Any], opgave_id: Any, transitie: dict[str, Any]) -> dict[str, Any]:
        return {"id": deel["id"], "naam": deel.get("naam"), "bak": deel.get("bak"), "opgave": opgave_id,
                "transitie": transitie.get("id"), "betekenis": deel.get("betekenis"),
                "opgave_betekenis": kaartwaarde((opgaven.get(opgave_id) or {}).get("betekenis")),
                "transitie_betekenis": kaartwaarde(transitie.get("betekenis")),
                "ja_als": deel.get("ja_als"), "nee_als": deel.get("nee_als"), "tegenvraag": deel.get("tegenvraag"),
                "bewijspunten": [{"id": b["id"], "vraag": b.get("vraag"), "essentieel": b.get("essentieel")}
                                 for b in deel.get("bewijspunten") or [] if isinstance(b, dict) and b.get("id")],
                "onvoldoende_bewijs": [x for x in deel.get("onvoldoende_bewijs") or [] if isinstance(x, str)]}

    for transitie in k.get("transities") or []:
        for opgave in transitie.get("opgaven") or []:
            for deel in opgave.get("deelopgaven") or []:
                if isinstance(deel, dict) and deel.get("id"):
                    deelopgaven[deel["id"]] = deelopgave(deel, opgave.get("id"), transitie)
        for deel in transitie.get("deelopgaven_elders") or []:
            if isinstance(deel, dict) and deel.get("id"):
                deelopgaven[deel["id"]] = deelopgave(deel, deel.get("onder_opgave"), transitie)
    paden = {p["id"]: {"id": p["id"], "naam": p.get("naam"), "kant": p.get("kant"), "onderdeel": p.get("onderdeel"),
                       "handelingsperspectief": p["handelingsperspectief"] if isinstance(p.get("handelingsperspectief"), str) else None}
             for p in k.get("paden") or [] if isinstance(p, dict) and p.get("id")}
    knelpunten = {item["id"]: {"id": item["id"], "naam": item.get("naam"), "omschrijving": item.get("omschrijving"),
                               "verergert_als": item.get("verergert_als") or [], "verbetert_als": item.get("verbetert_als") or [],
                               "mechanisme": _lijst(item.get("mechanisme")), "transitie": _lijst(item.get("transitie"))}
                  for item in data.get("knelpunten") or [] if isinstance(item, dict) and item.get("id")}
    knelpuntsoorten = {s["id"]: {"id": s["id"], "naam": s.get("naam"), "mechanisme": _lijst(s.get("mechanisme"))}
                       for s in (k.get("knelpunt") or {}).get("soorten") or [] if isinstance(s, dict) and s.get("id")}
    # De groepen van de as fase: iedere lijst onder `fasen` is een kant van de curve. De namen komen uit de kaart.
    fasen = {kant: [f for f in lijst if isinstance(f, str)] for kant, lijst in (k.get("fasen") or {}).items() if isinstance(lijst, list)}
    criteria = k.get("paden_criteria") or {}
    # Betekenis per fase: de optietekst van de fasevraag in de triage, zodat het dossier dezelfde woorden toont als Jev krijgt.
    fase_betekenis = {o["id"]: o.get("tekst") for o in k["toets"]["triage"]["fasevraag"]["opties"] if isinstance(o, dict) and o.get("id")}
    overheidstaken = [{"id": o["id"], "naam": o.get("naam"), "noot": o.get("noot"), "past_bij": [x for x in (o.get("past_bij") or []) if isinstance(x, str)]}
                      for o in (k.get("overheidstaken") or []) if isinstance(o, dict) and o.get("id")]
    uitgangspunten = [{"id": u["id"], "naam": u.get("naam"), "bak": u.get("bak"), "kern": u.get("kern"), "vraag": u.get("vraag"), "grens": u.get("grens")}
                      for u in (k.get("uitgangspunten") or []) if isinstance(u, dict) and u.get("id")]
    idx, ankers = data.get("instrumentindex") or {}, data.get("beleidsankers") or {}
    # De doelen van de transities (doelen_en_afspraken): per doel de deelopgave of het niveau transitie. Een jaartal dat de kaart
    # open laat ({value_state}) blijft None.
    doelen = {d["id"]: {"id": d["id"], "tekst": d.get("tekst"), "jaar": d["jaar"] if isinstance(d.get("jaar"), int) else None, "bak": d.get("bak"),
                        "deelopgave": d.get("deelopgave"), "niveau": d.get("niveau"), "transitie": transitie.get("id"), "bron": d.get("bron")}
              for transitie in k.get("transities") or [] for d in transitie.get("doelen_en_afspraken") or [] if isinstance(d, dict) and d.get("id")}
    # De ordening op het scherm: transitie > opgave, in kaartvolgorde. De deelopgaven hangen eraan via hun opgave.
    transities = [{"id": t["id"], "naam": t.get("kort") or t.get("naam"),
                   "opgaven": [{"id": o["id"], "naam": o.get("naam")} for o in t.get("opgaven") or [] if isinstance(o, dict) and o.get("id")]}
                  for t in k.get("transities") or [] if isinstance(t, dict) and t.get("id")]
    return {"kaartversie": k.get("kaartversie"), "lens": (data.get("lens") or {}).get("lens"), "transities": transities, "bakken": bakken, "deelopgaven": deelopgaven, "paden": paden, "knelpunten": knelpunten,
            "knelpuntsoorten": knelpuntsoorten,
            "paden_criteria": criteria, "fasen": fasen, "fase_betekenis": fase_betekenis, "overheidstaken": overheidstaken,
            "onderdelen": [o for o in criteria.get("onderdelen") or [] if isinstance(o, str)],
            "onderdeel_uit_gebeurtenis": {str(soort): onderdeel for soort, onderdeel in (criteria.get("onderdeel_uit_gebeurtenis") or {}).items()
                                          if isinstance(onderdeel, str)},
            "onderdeel_meerderheid": float(criteria.get("onderdeel_meerderheid") or 0.5),
            "zonder_kant": k["begrippen"]["richting"]["uit_gebeurtenis"]["zonder_kant"],
            "uitgangspunten": uitgangspunten, "bijdrage_schaal": {str(a): str(b) for a, b in (k.get("bijdrage_schaal") or {}).items()},
            "richting": k["begrippen"]["richting"]["uit_gebeurtenis"],
            "richtingen": [{"id": w["id"], "tekst": w["tekst"]} for w in k["begrippen"]["richting"]["waarden"]],
            "identiteit": k["begrippen"]["ontwikkeling"]["identiteit"]["tekst"],
            "innovatie_regel": k["begrippen"]["ontwikkeling"]["innovatie"]["tekst"],
            "doelen": doelen, "haakjes": [h for h in (k.get("haakjes") or []) if isinstance(h, dict) and h.get("id") and h.get("lijst")],
            # De secties van de kaart waaruit een vraag per ontwikkeling haar opties haalt (opties_uit), zoals paden_criteria.
            "optiebronnen": {v["opties_uit"]: k.get(v["opties_uit"]) or {} for v in (k["toets"].get("ontwikkeling") or {}).get("vragen") or []
                             if isinstance(v, dict) and isinstance(v.get("opties_uit"), str)},
            "toets": {stap: k["toets"][stap] for stap in ("opgaven", "bakscore", "bestaand", "beleid", "briefing", "ontwikkeling")},
            "onder_de_radar": k["onder_de_radar"],
            # Beleid bij Onder de radar volgt de soort uit de poort: de soorten van het venster beleid.
            "beleidssoorten": frozenset(next((v.get("soorten") or [] for v in k["onder_de_radar"].get("vensters") or [] if v.get("id") == "beleid"), [])),
            "innovatietypen": {t["id"]: {"id": t["id"], "naam": t.get("naam")} for t in k.get("innovatietypen") or [] if isinstance(t, dict) and t.get("id")},
            "technologieen": {t["id"]: {"id": t["id"], "naam": t.get("naam"), "kleur": t.get("kleur"), "bm": _lijst(t.get("bm")),
                                        "tegenvraag": t.get("tegenvraag"), "noot": t.get("noot")}
                              for t in lens.get("technologieen") or [] if isinstance(t, dict) and t.get("id")},
            "mechanismen": dict(lens.get("mechanismen") or {}),
            "handelingsperspectief": [{"id": h["id"], "naam": h.get("naam"),
                                       "stuurt_op": [{"id": r["id"], "tekst": r.get("tekst"), "deelopgave": r.get("deelopgave"), "uitgangspunt": r.get("uitgangspunt")}
                                                     for r in h.get("stuurt_op") or [] if isinstance(r, dict) and r.get("id")]}
                                      for h in (k.get("handelingsperspectief") or {}).get("kolommen") or [] if isinstance(h, dict) and h.get("id")],
            "witte_vlekken": [{"id": w["id"], "tekst": w.get("tekst")} for w in k.get("witte_vlekken") or [] if isinstance(w, dict) and w.get("id")],
            "veranderingen_rvo": [{"id": v["id"], "tekst": v.get("tekst")} for v in k.get("benodigde_veranderingen_rvo") or [] if isinstance(v, dict) and v.get("id")],
            "instrumenten": {**{i["id"]: {"naam": i.get("kort") or i["id"], "op_kaart": True} for i in idx.get("instrumenten") or [] if isinstance(i, dict) and i.get("id")},
                             **{b["naam"]: {"naam": b["naam"], "op_kaart": False} for b in idx.get("buiten_kaart") or [] if isinstance(b, dict) and b.get("naam")}},
            "beleidsankers": {"versie": ankers.get("versie"), "peildatum": ankers.get("peildatum"),
                              "oordelen": {o["id"]: o["label"] for o in (ankers.get("beleidspagina") or {}).get("oordelen") or []},
                              "regelstanden": (ankers.get("beleidspagina") or {}).get("regelstanden") or {},
                              "kernpunten": {f"{a['id']}-{i}": {"document": a.get("titel"), "kop": p.get("kop")}
                                             for a in ankers.get("ankers") or [] for i, p in enumerate(a.get("kernpunten") or [], start=1)}},
            "versies": {"transitiekaart": k.get("kaartversie"), "lens": lens.get("versie"), "beleidsankers": ankers.get("versie"),
                        "instrumentindex": idx.get("versie"), "ontwikkelkaart": (data.get("ontwikkelkaart") or {}).get("versie")},
            "ontwikkelkaart": data.get("ontwikkelkaart") or {}}


def kaart_view() -> dict[str, Any]:
    """Keuzelijsten voor het scherm, en de teksten van de kaarten op id die de ontwikkelkaart toont."""
    k = kaart()
    return {"kaartversie": k["kaartversie"], "lens": k["lens"],
            "transities": [{**t, "opgaven": [{**o, "deelopgaven": [d["id"] for d in k["deelopgaven"].values() if d["opgave"] == o["id"]]}
                                             for o in t["opgaven"]]} for t in k["transities"]],
            "deelopgaven": [{"id": d["id"], "naam": d["naam"], "bak": d["bak"], "opgave": d["opgave"], "tegenvraag": d["tegenvraag"],
                             "bewijspunten": d["bewijspunten"], "onvoldoende_bewijs": d["onvoldoende_bewijs"]} for d in k["deelopgaven"].values()],
            "paden": [{"id": p["id"], "naam": p["naam"], "kant": p["kant"], "handelingsperspectief": p["handelingsperspectief"]} for p in k["paden"].values()],
            "richtingen": k["richtingen"],
            "knelpunten": [{"id": x["id"], "naam": x["naam"], "verergert_als": x["verergert_als"], "verbetert_als": x["verbetert_als"],
                            "transitie": x["transitie"]} for x in k["knelpunten"].values()],
            "knelpuntsoorten": [{"id": s["id"], "naam": s["naam"]} for s in k["knelpuntsoorten"].values()],
            "bakken": [{"id": bak_id, "naam": bak["naam"], "onderdeel": bak["onderdeel"]} for bak_id, bak in k["bakken"].items()],
            "fasen": k["fasen"],
            "fase_betekenis": k["fase_betekenis"],
            "onderdelen": k["onderdelen"], "onderdeel_uitleg": k["paden_criteria"].get("onderdeel"),
            "technologieen": [{"id": t.id, "naam": t.naam, "ondersteunend": t.ondersteunend,
                               **{veld: k["technologieen"].get(t.id, {}).get(veld) for veld in ("bm", "tegenvraag", "noot")}}
                              for t in innovatie.lijst(TECHNOLOGIE_TYPE)],
            "innovatietypen": list(k["innovatietypen"].values()),
            "innovaties": [{"id": i.id, "naam": i.naam, "type": i.type, "ondersteunend": i.ondersteunend} for i in innovatie.lijst()],
            "innovatie_max": innovatie.MAX_PER_ONTWIKKELING,
            "mechanismen": k["mechanismen"],
            "regio": {"volgorde": FOCUS, "labels": REGIO_LABELS, "standen": STAND_LABELS},
            "overheidstaken": k["overheidstaken"],
            "uitgangspunten": k["uitgangspunten"],
            "doelen": [{"id": d["id"], "tekst": d["tekst"], "jaar": d["jaar"]} for d in k["doelen"].values()],
            "handelingsperspectief": k["handelingsperspectief"],
            "witte_vlekken": k["witte_vlekken"],
            "veranderingen_rvo": k["veranderingen_rvo"],
            "instrumenten": k["instrumenten"],
            "beleidsankers": k["beleidsankers"],
            "ontwikkelkaart": k["ontwikkelkaart"],
            "bijdrage_schaal": k["bijdrage_schaal"]}


# ---------------------------------------------------------------------- pad: combinatie van kant en onderdeel
def pad_van(onderdeel: str | None, kant: str | None) -> str | None:
    """Het pad voor deze kant en dit onderdeel. Een pad met een onderdeel buiten de as (zoals 'alle') geldt voor ieder onderdeel.

    Zonder kant of onderdeel is er geen pad: de kaart vult niets in wat zij niet weet.
    """
    k = kaart()
    if not kant or not onderdeel:
        return None
    paden = [p for p in k["paden"].values() if p["kant"] == kant]
    exact = next((p["id"] for p in paden if p["onderdeel"] == onderdeel), None)
    return exact or next((p["id"] for p in paden if p["onderdeel"] not in k["onderdelen"]), None)


def bak_onderdeel(deelopgave: str | None) -> str | None:
    """Het onderdeel van de bak van de deelopgave: de terugval als de gebeurtenissen geen onderdeel geven."""
    k = kaart()
    deel = k["deelopgaven"].get(deelopgave) or {}
    return (k["bakken"].get(deel.get("bak")) or {}).get("onderdeel")


def onderdeel_telling(event_types_per_signal: list[list[str]]) -> Counter[str]:
    """Per onderdeel het aantal gebeurtenissen dat er volgens `onderdeel_uit_gebeurtenis` bij hoort."""
    tabel = kaart()["onderdeel_uit_gebeurtenis"]
    return Counter(tabel[soort] for soorten in event_types_per_signal for soort in soorten if soort in tabel)


def onderdeel_voorstel(event_types_per_signal: list[list[str]], deelopgave: str | None) -> tuple[str | None, str]:
    """Het onderdeel uit de gebeurtenissen (herkomst `gebeurtenis`), anders dat van de bak (herkomst `bak`), met de herkomst."""
    k = kaart()
    telling = onderdeel_telling(event_types_per_signal)
    totaal = sum(telling.values())
    if totaal:
        hoogste = max(telling.values())
        winnaars = [o for o in k["onderdelen"] if telling[o] == hoogste]
        if len(winnaars) == 1 and hoogste / totaal >= k["onderdeel_meerderheid"]:
            return winnaars[0], "gebeurtenis"
    return bak_onderdeel(deelopgave), "bak"


def onderdeel_of(kern: dict[str, Any] | None) -> str | None:
    """Het onderdeel van een (opgeslagen) kern. Een oude kern met alleen een pad geeft het onderdeel van dat pad."""
    if not kern:
        return None
    if kern.get("onderdeel"):
        return kern["onderdeel"]
    pad = kaart()["paden"].get(kern.get("pad")) or {}
    return pad.get("onderdeel") if pad.get("onderdeel") in kaart()["onderdelen"] else None


def met_pad(kern: dict[str, Any] | None, kant: str | None) -> dict[str, Any] | None:
    """De kern met het pad dat uit haar onderdeel en deze kant volgt. Zonder kant geldt de standaardkant van de kaart."""
    if not kern:
        return None
    onderdeel = onderdeel_of(kern)
    return {**kern, "onderdeel": onderdeel, "pad": pad_van(onderdeel, kant or kaart()["zonder_kant"])}


# ---------------------------------------------------------------------- opgaven
def mens_plek(deelopgave: str, raw: Any, onderdeel: str | None) -> dict[str, Any] | None:
    """De plek op de X-curve die een mens voor één opgave bevestigt: fase uit de kaart, met kant en pad. None haalt haar weg."""
    fase = normalise_fase(raw)
    if fase is None:
        return None
    return {"deelopgave": deelopgave, "kant": fase["kant"], "pad": pad_van(onderdeel, fase["kant"]), "fase": fase["fase"],
            "herkomst": "mens", "toelichting": fase["toelichting"]}


def opgave(deel_id: str, richting: str, herkomst: str, kans: float | None = None, signalen: int | None = None) -> dict[str, Any]:
    """Eén geraakte deelopgave: richting uit `begrippen.richting.waarden`, herkomst `ai` (Jev) of `mens`."""
    return {"deelopgave": deel_id, "naam": kaart()["deelopgaven"][deel_id]["naam"], "kans": kans, "richting": richting,
            "herkomst": herkomst, "signalen": signalen}


def orden(opgaven: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Opgaven van een mens eerst, in hun volgorde; daarna die van Jev, hoogste kans eerst. De eerste is de hoofdopgave."""
    mens = [o for o in opgaven if door_mens(o)]
    return mens + sorted((o for o in opgaven if not door_mens(o)), key=lambda o: -(o.get("kans") or 0.0))


def _zoals_opgeslagen(opgave_: dict[str, Any]) -> dict[str, Any]:
    """Een opgeslagen plek telt alleen als een mens haar bevestigde. De plekken die het overzicht berekent, horen niet in een versie;
    oudere versies kunnen ze bevatten."""
    return {veld: waarde for veld, waarde in opgave_.items()
            if veld not in {"plek_eerder", "plek_internationaal"} and (veld != "plek" or (isinstance(waarde, dict) and door_mens(waarde)))}


def opgaven_of(baseline: dict[str, Any]) -> list[dict[str, Any]]:
    """De geraakte deelopgaven, hoofdopgave eerst. Zonder opgeslagen opgaven geldt de deelopgave van de kern als enige opgave."""
    content = baseline.get("content") or {}
    deelopgaven = kaart()["deelopgaven"]
    if isinstance(content.get("opgaven"), list):
        return [_zoals_opgeslagen(o) for o in content["opgaven"] if isinstance(o, dict) and o.get("deelopgave") in deelopgaven]
    kern = content.get("kern")
    if not isinstance(kern, dict) or kern.get("deelopgave") not in deelopgaven:
        return []
    return [opgave(kern["deelopgave"], "onbekend", kern.get("herkomst") or "ai", kern.get("kans"))]


def afgewezen_of(baseline: dict[str, Any]) -> list[str]:
    """Deelopgaven waarvan een mens zei: deze ontwikkeling raakt haar niet. Jev vraagt er niet opnieuw naar."""
    return [d for d in (baseline.get("content") or {}).get("opgaven_afgewezen") or [] if isinstance(d, str)]


def oordeel_opgave(baseline: dict[str, Any], raw: Any, *, hoofd: bool = False, onderdeel: str | None = None) -> dict[str, Any]:
    """Het oordeel van een mens over één deelopgave, als inhoud voor een nieuwe versie (opgaven en afgewezen).

    - `{"deelopgave": "VT-EIWIT", "geraakt": true, "richting": "versterkt"}` bevestigt of voegt toe, met herkomst mens.
      Zonder richting blijft de richting gelijk, of wordt zij onbekend. De kans van Jev blijft staan.
    - `{"deelopgave": "VT-EIWIT", "geraakt": true, "fase": "versnellen"}` bevestigt ook de plek op de X-curve voor deze
      opgave (kant en pad volgen uit de fase); `"fase": null` haalt haar weg. Zonder fase blijft de plek gelijk.
    - `{"deelopgave": "VT-EIWIT", "geraakt": false}` haalt de opgave weg; Jev stelt haar daarna niet opnieuw voor.
    - `hoofd`: de opgave wordt de hoofdopgave (de kern). `onderdeel`: het onderdeel van de kern, voor het pad van de plek.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("geraakt", True), bool):
        raise ValueError("Stuur de opgave als object met deelopgave, geraakt (ja of nee) en richting.")
    k = kaart()
    deel = str(raw.get("deelopgave") or "").strip().upper()
    if deel not in k["deelopgaven"]:
        raise ValueError("Kies een deelopgave uit de transitiekaart.")
    huidig = opgaven_of(baseline)
    rest = [o for o in huidig if o["deelopgave"] != deel]
    afgewezen = set(afgewezen_of(baseline))
    if raw.get("geraakt") is False:
        return {"opgaven": orden(rest), "opgaven_afgewezen": sorted(afgewezen | {deel})}
    oud = next((o for o in huidig if o["deelopgave"] == deel), {})
    richting = raw.get("richting") or oud.get("richting") or "onbekend"
    if richting not in {w["id"] for w in k["richtingen"]}:
        raise ValueError("Kies een richting: " + ", ".join(w["id"] for w in k["richtingen"]) + ".")
    nieuw = opgave(deel, richting, "mens", oud.get("kans"), oud.get("signalen"))
    curve = mens_plek(deel, raw["fase"], onderdeel or onderdeel_of((baseline.get("content") or {}).get("kern"))) if "fase" in raw else oud.get("plek")
    if curve:
        nieuw["plek"] = curve
    plek = 0 if hoofd else next((i for i, o in enumerate(huidig) if o["deelopgave"] == deel), len(rest))
    return {"opgaven": orden([*rest[:plek], nieuw, *rest[plek:]]), "opgaven_afgewezen": sorted(afgewezen - {deel})}


# ---------------------------------------------------------------------- lezen
def kern_of(baseline: dict[str, Any]) -> dict[str, Any] | None:
    """De kern: de hoofdopgave, met onderdeel en onderwerp uit de opgeslagen kern. Zonder opgaven geen kern.

    Het pad volgt uit het onderdeel en de kant van de opgeslagen plek van de hoofdopgave (of de oude fase op de
    ontwikkeling); het overzicht rekent het opnieuw met de plek uit de signalen (`met_pad`).
    De herkomst is die van de hoofdopgave: zo staat de ontwikkeling als voorstel op de kaart tot een mens haar plek bevestigt.
    """
    opgaven = opgaven_of(baseline)
    if not opgaven:
        return None
    hoofd = opgaven[0]
    kern = (baseline.get("content") or {}).get("kern")
    kern = kern if isinstance(kern, dict) else {}
    kant = ((hoofd.get("plek") if isinstance(hoofd.get("plek"), dict) else None) or fase_of(baseline) or {}).get("kant")
    return met_pad({"deelopgave": hoofd["deelopgave"], "onderdeel": onderdeel_of(kern), "onderwerp": kern.get("onderwerp"),
                    "herkomst": hoofd["herkomst"], "kans": hoofd.get("kans"), "versie": KERN_VERSION, "kaartversie": kaart()["kaartversie"]}, kant)


def fase_of(baseline: dict[str, Any]) -> dict[str, Any] | None:
    """De fase op de X-curve zoals opgeslagen in de versie-inhoud, of None."""
    fase = (baseline.get("content") or {}).get("fase")
    return fase if isinstance(fase, dict) and fase.get("fase") else None


def normalise_fase(raw: Any, *, origin: str = "mens") -> dict[str, Any] | None:
    """Een fase uit de kaart, met haar kant (de groep op de curve) en herkomst. None haalt de fase weg.

    De mens bevestigt de fase; een voorstel uit de kaarten (TRL, status) krijgt herkomst `voorstel`.
    """
    if raw is None or raw == "":
        return None
    naam = raw.get("fase") if isinstance(raw, dict) else raw
    naam = str(naam or "").strip().lower()
    fasen = kaart()["fasen"]
    kant = next((k for k, lijst in fasen.items() if naam in lijst), None)
    if not kant:
        raise ValueError("Kies een fase uit de transitiekaart: " + ", ".join(f for lijst in fasen.values() for f in lijst) + ".")
    toelichting = clip((raw.get("toelichting") if isinstance(raw, dict) else "") or "", 400)
    return {"fase": naam, "kant": kant, "herkomst": origin, "toelichting": toelichting or None, "kaartversie": kaart()["kaartversie"]}


def knelpunt_of(baseline: dict[str, Any]) -> dict[str, Any] | None:
    knelpunt = (baseline.get("content") or {}).get("knelpunt")
    return knelpunt if isinstance(knelpunt, dict) and knelpunt.get("naam") else None


def kern_view(kern: dict[str, Any] | None) -> dict[str, Any] | None:
    """Met de namen uit de kaart, voor het scherm."""
    if not kern:
        return None
    k = kaart()
    deel, pad = k["deelopgaven"].get(kern.get("deelopgave")) or {}, k["paden"].get(kern.get("pad")) or {}
    return {**kern, "deelopgave_naam": deel.get("naam"), "bak": deel.get("bak"), "opgave": deel.get("opgave"), "pad_naam": pad.get("naam"),
            "pad_kant": pad.get("kant")}


# ---------------------------------------------------------------------- schrijven (mens)
def normalise_kern(raw: Any, *, origin: str = "mens") -> dict[str, Any]:
    """Een kern heeft een deelopgave uit de kaart. Onderdeel, pad en onderwerp mogen leeg zijn.

    Een pad in de invoer (oudere schermen) telt als keuze voor zijn onderdeel; de kant komt altijd uit de fase.
    """
    if not isinstance(raw, dict):
        raise ValueError("Stuur de kern als object met een deelopgave en eventueel een pad.")
    k = kaart()
    deel = str(raw.get("deelopgave") or "").strip().upper()
    if deel not in k["deelopgaven"]:
        raise ValueError("Kies een deelopgave uit de transitiekaart.")
    onderdeel = str(raw.get("onderdeel") or "").strip().lower() or None
    pad = str(raw.get("pad") or "").strip().upper() or None
    if pad is not None and pad not in k["paden"]:
        raise ValueError("Kies een pad uit de transitiekaart, of laat het pad leeg.")
    if onderdeel is None and pad is not None:
        onderdeel = onderdeel_of({"pad": pad})
    if onderdeel is not None and onderdeel not in k["onderdelen"]:
        raise ValueError("Kies een onderdeel uit de transitiekaart: " + ", ".join(k["onderdelen"]) + ", of laat het leeg.")
    return {"deelopgave": deel, "onderdeel": onderdeel, "onderwerp": clip(raw.get("onderwerp"), MAX_ONDERWERP) or None,
            "herkomst": "mens" if origin == "mens" else "voorstel", "versie": KERN_VERSION, "kaartversie": k["kaartversie"]}


def normalise_knelpunt(raw: Any) -> dict[str, Any] | None:
    """Een knelpunt uit de knelpuntenkaart (op id) of een eigen omschrijving van de specialist. None haalt het weg."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("Stuur het knelpunt als object met id of naam, of null om het weg te halen.")
    k = kaart()
    knelpunt_id = str(raw.get("id") or "").strip().upper() or None
    if knelpunt_id is not None and knelpunt_id not in k["knelpunten"]:
        raise ValueError("Dit knelpunt staat niet in de knelpuntenkaart. Laat het id leeg voor een eigen knelpunt.")
    naam = k["knelpunten"][knelpunt_id]["naam"] if knelpunt_id else clip(raw.get("naam"), MAX_KNELPUNT_NAAM)
    if not naam:
        raise ValueError("Een eigen knelpunt heeft een naam nodig.")
    return {"id": knelpunt_id, "naam": naam, "toelichting": clip(raw.get("toelichting"), MAX_TOELICHTING) or None, "herkomst": "mens"}


# ---------------------------------------------------------------------- voorstel uit de triage (code, geen model)
def signal_deelopgaven(matched_ids: Any) -> set[str]:
    """De deelopgaven die de triage van één signaal raakt. Een code die geen deelopgave is (zoals een pad) telt niet."""
    return {c for c in (matched_ids or []) if isinstance(c, str) and c in kaart()["deelopgaven"]}


def deelopgave_telling(matched_ids_per_signal: list[list[str]]) -> Counter[str]:
    """Per deelopgave het aantal signalen dat haar volgens de triage raakt."""
    return Counter(deel for ids in matched_ids_per_signal for deel in signal_deelopgaven(ids))


def kern_proposal(baseline: dict[str, Any], matched_ids_per_signal: list[list[str]],
                  event_types_per_signal: list[list[str]] | None = None) -> dict[str, Any] | None:
    """Stel een kern voor uit de triage en de gebeurtenissen van de geplaatste signalen. Geen signaal met een deelopgave, dan geen voorstel.

    - Deelopgave: de deelopgave die de meeste signalen raken. Bij gelijkspel wint de deelopgave die bij de meeste
      signalen de sterkste is (zie `dominant_deelopgave`), daarna de kaartvolgorde.
    - Onderdeel: uit de soorten gebeurtenis (`onderdeel_voorstel`); terugval op de bak van de deelopgave.
    - Onderwerp: het object uit de definitie.
    Het pad volgt pas uit het onderdeel en de kant van de plek (`met_pad`).
    """
    k = kaart()
    counts = deelopgave_telling(matched_ids_per_signal)
    strongest: Counter[str] = Counter()
    for ids in matched_ids_per_signal:
        if first := dominant_deelopgave(ids):
            strongest[first] += 1
    if not counts:
        return None
    order = list(k["deelopgaven"])
    deel_id = max(counts, key=lambda d: (counts[d], strongest[d], -order.index(d)))
    onderdeel, onderdeel_herkomst = onderdeel_voorstel(event_types_per_signal or [], deel_id)
    definition = (baseline.get("content") or {}).get("definitie") or {}
    onderwerp = clip(definition.get("object"), MAX_ONDERWERP) or None
    return {"deelopgave": deel_id, "onderdeel": onderdeel, "pad": None, "onderwerp": onderwerp, "herkomst": "voorstel", "versie": KERN_VERSION,
            "kaartversie": k["kaartversie"],
            "basis": {"signalen": len(matched_ids_per_signal), "per_deelopgave": dict(counts),
                      "per_onderdeel": dict(onderdeel_telling(event_types_per_signal or [])), "onderdeel_herkomst": onderdeel_herkomst}}


def dominant_deelopgave(matched_ids: Any) -> str | None:
    """De sterkste deelopgave van een signaal: een label voor het kernvoorstel en de groepen Onder de radar.

    `matched_ids` staat op volgorde van de Jev-kans, sterkste eerst (zie `triage_state_for_cards`). De eerste code
    die een deelopgave is wint. Codes die geen deelopgave zijn slaan we over.
    """
    return next((c for c in (matched_ids or []) if isinstance(c, str) and c in kaart()["deelopgaven"]), None)
