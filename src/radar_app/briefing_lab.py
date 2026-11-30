"""Briefing-lab: wat schrijft de huidige modelroute over één gevolgde ontwikkeling, uit een dossier in blokken?

Een proefpagina voor de producteigenaar. De kwaliteit moet uit de keten komen, niet uit handwerk:

- Code bouwt het dossier uit de gevolgde ontwikkeling en de kaarten. Geen model. Ieder blok heeft een herkomst:
  kaart, code, voorstel of mens. Een blok zonder invoer heet onbekend; de code vult niets aan.
- Het taalmodel schrijft uit dat dossier. Iedere zin noemt signaalnummers of kaartverwijzingen uit het dossier.
  De code laat onbekende verwijzingen weg en een zin zonder bekende verwijzing valt weg.
- De schrijfopdracht, de opbouw van het dossier en de uitvoer staan in de kaart `briefing` van de kaartenset,
  per diepte: overzicht (kort kaartje) en verdieping. De pagina kiest de diepte en mag de opdracht per run aanpassen;
  de run bewaart de diepte en de opdracht die het model kreeg.
- De diepte briefing schrijft één verhaal over de keuze van de periode: de dossiers van de bekende ontwikkelingen
  en de signalen van de voorgestelde ontwikkelingen onder de radar, met verwijzingen die over de hele invoer uniek zijn (O1-3, R2-1).
  De specialist kiest uit het overzicht van de periode, of laat het voorstel van de radar staan. De pagina mag per run
  de knoppen anders zetten (`Knoppen`). Het `Plan` controleert keuze, knoppen en omvang vóór er een taak start.
  De run bewaart de keuze, de knoppen en wat anders stond dan de kaart. Het resultaat draagt wat het document van de
  code nodig heeft: de overzichtstabel, de dragende signalen en wat de radar niet ziet.
- De run staat in `baseline_synthesis_runs`, net als de beschrijving van een ontwikkeling.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Literal, NamedTuple, Sequence
from uuid import uuid4

import yaml

from .ontwikkelingen.herkomst import door_mens
from . import briefing_beleid
from . import briefing_bijlage
from .briefing_bijlage import PAGINA as BIJLAGE_PAGINA
from .briefing_bijlage import profiel as bijlage_profiel
from .briefing_keuze import STIL, Periode, gekozen, kies_overzicht, niet_geplaatst, periode, regio_rang, selectie
from .bronfragmenten import select_fragments
from .inhoud_op_kaart import VELD_IDS
from .kaart_context import deelopgaven, doelen, huidige_kaartenset, lens_trefwoorden, technologie_namen
from .kaartenset import Kaartenset, KaartensetError, pad
from .ontwikkelingen.feiten import SOORT_LABEL, feiten
from .ontwikkelingen.nieuw import KENMERKEN, eerste_keer
from .ontwikkelingen.richting import richting_per_periode
from .taalmodel import TaalmodelFout, build_frozen, estimated_input_tokens, resolve_profile, run_recorded
from .ontwikkelingen.briefing_jev import DOEL, kandidaat_doelen, voorfilter
from .ontwikkelingen.dossier import BELEID_SOORTEN, beleid_oordeel, jev_regels, sturingsrichtingen, witte_vlekken
from .ontwikkelingen.duiding_tekst import BLOKKEN as DUIDING_BLOKKEN
from .ontwikkelingen.haakjes import haak, sleutels as haak_sleutels, verwijzing
from .ontwikkelingen.kern import kaart as kern_kaart
from .ontwikkelingen.vragen import definitie as vraag_definitie
from .ontwikkelingen import innovatie
from .regio import nederlands, nederlandse_partij, regio

PROCEDURE = "briefing-lab-v1"
INHOUD_VELDEN = [v for v in VELD_IDS if v != "samenvatting"]  # de samenvatting gaat apart mee
PROCEDURE_BRIEFING = "briefing-lab-briefing-v2"
EERDERE_BRIEFINGS = ("briefing-lab-briefing-v1",)
DOSSIER_VERSIE = "briefing-lab-dossier-v8"
BRIEFING_VERSIE = "briefing-lab-briefing-invoer-v8"
RUN_TABLE = "baseline_synthesis_runs"
BRIEFING = "briefing"
NIET_GEZIEN = "wat_we_niet_zien"
MAX_INSTRUCTIE = 12000
MAX_ZIN = 600
MAX_ALINEA = 1500
MAX_LENGTE = 10
MAX_FRAGMENTEN = 3
KNOPPEN = ("van", "tot", "opgave", "ontwikkelingen", "voorgesteld", "blokken", "lengte", "signalen", "bronfragmenten", "instructie")
MAX_KEUZE = 50


class Soort(NamedTuple):
    """Een soort item in de briefing: de lijst in de invoer, de sleutel, de naam en het voorvoegsel van de ref. De sleutel is de
    korte ref (O1, R1): een lange id schrijft het model niet altijd goed over."""
    lijst: str
    sleutel: str
    naam: str
    voorvoegsel: str


PER = {"ontwikkeling": Soort("ontwikkelingen", "ref", "titel", "O"), "voorgesteld": Soort("onder_de_radar", "ref", "titel", "R")}

Herkomst = Literal["kaart", "code", "voorstel", "mens"]
Blok = tuple[Herkomst, Any, dict[str, str]]


def _geheel(waarde: Any, laag: int, hoog: int) -> bool:
    return isinstance(waarde, int) and not isinstance(waarde, bool) and laag <= waarde <= hoog


def onderdelen(uitvoer: dict[str, Any]) -> list[dict[str, Any]]:
    """De onderdelen met zinnen van de briefing: de delen over alles heen en de secties van de delen met secties."""
    return [s for d in uitvoer["delen"] for s in d.get("secties", [d])]


def _aan(uitvoer: dict[str, Any]) -> dict[str, Any]:
    """De uitvoer zonder de onderdelen die in de kaart uit staan. Een deel waarvan alle secties uit staan, valt weg."""
    delen = [{**d, "secties": [s for s in d["secties"] if s["aan"]]} if "secties" in d else d for d in uitvoer["delen"] if d["aan"]]
    return {**uitvoer, "delen": [d for d in delen if d.get("secties", True)]}


def _controleer_briefing(kaart: dict[str, Any]) -> None:
    opdr = kaart["dieptes"].get(BRIEFING)
    if not opdr:
        raise KaartensetError(f"Briefing-lab: de kaart heeft geen diepte {BRIEFING}.")
    if not all(isinstance(x.get("aan"), bool) for x in [*opdr["uitvoer"]["delen"], *onderdelen(opdr["uitvoer"])]):
        raise KaartensetError("Briefing-lab: ieder deel en ieder onderdeel van de briefing heeft aan: true of aan: false.")
    if any(s["id"] == NIET_GEZIEN and not s["aan"] for s in onderdelen(opdr["uitvoer"])):
        raise KaartensetError(f"Briefing-lab: {NIET_GEZIEN} blijft aan; de code zet de lege blokken en de vaste grenzen erbij.")
    if not (isinstance(opdr.get("stijl"), str) and opdr["stijl"].strip()):
        raise KaartensetError("Briefing-lab: de briefing heeft schrijfregels onder stijl.")
    ids = [s["id"] for s in onderdelen(opdr["uitvoer"])]
    if len(ids) != len(set(ids)) or not all(_geheel(s["max"], 0, MAX_LENGTE) for s in onderdelen(opdr["uitvoer"])):
        raise KaartensetError(f"Briefing-lab: de onderdelen van de briefing hebben een uniek id en een max van 0 tot en met {MAX_LENGTE}.")
    if any(d.get("per") not in (None, *PER) for d in opdr["uitvoer"]["delen"]):
        raise KaartensetError(f"Briefing-lab: per in de briefing is een van {', '.join(PER)}.")
    if set(opdr["blokken"]) - {b["id"] for b in kaart["blokken"]}:
        raise KaartensetError("Briefing-lab: de briefing noemt blokken die de kaart niet heeft.")
    if not _geheel(opdr["signalen"], 1, kaart["max_signalen"]) or not _geheel(opdr["bronfragmenten"], 0, MAX_FRAGMENTEN):
        raise KaartensetError("Briefing-lab: signalen en bronfragmenten van de briefing vallen buiten de grenzen.")
    if not (opdr.get("pagina") and opdr.get("document")):
        raise KaartensetError("Briefing-lab: de briefing heeft een pagina en een document.")
    if not all(_geheel(opdr["document"].get("omvang", {}).get(k), 1, 100_000) for k in ("max_woorden", "woorden_per_a4")):
        raise KaartensetError("Briefing-lab: document.omvang heeft max_woorden en woorden_per_a4 als positieve gehele getallen.")


def _controleer_jev(jev: Any, max_signalen: int) -> None:
    kansen = [jev.get("drempel"), jev.get("bewijs"), jev.get("nodig"), *((jev.get("beleid") or {}).get(s, {}).get("vanaf") for s in BELEID_SOORTEN)]
    if not all(isinstance(k, (int, float)) and 0 < k <= 1 for k in kansen):
        raise KaartensetError("Ontwikkelkaart: jev.drempel, ja_vanaf van bewijspunten, stokt.nodig.kans_vanaf en beleid in_lijn en spanning "
                              "zijn elk een kans van meer dan 0 tot en met 1.")
    if not all(_geheel(jev.get(k), 1, max_signalen) for k in ("knelpunt_bronnen", "regelingen_max", "tegenslag_signalen", "tegenslag_getoond")):
        raise KaartensetError("Ontwikkelkaart: knelpunt_bronnen, regelingen_max, tegenslag_signalen en tegenslag_getoond van jev zijn gehele getallen "
                              "van 1 tot en met max_signalen.")
    if not jev.get("tegenslag") or not isinstance(jev.get("geen_nederlandse_partij"), str):
        raise KaartensetError("Ontwikkelkaart: jev noemt de richtingen van tegenslag en de tekst zonder Nederlandse partij.")
    kenmerken = jev.get("nieuw_kenmerken")
    if (not _geheel(jev.get("nieuw_getoond"), 1, max_signalen) or not isinstance(kenmerken, dict)
            or set(kenmerken) != set(KENMERKEN) or not all(isinstance(w, str) and w for w in kenmerken.values())):
        raise KaartensetError(f"Ontwikkelkaart: jev heeft nieuw_getoond (1 tot en met max_signalen) en een label voor ieder kenmerk in "
                              f"nieuw_kenmerken: {', '.join(KENMERKEN)}.")


def opdracht() -> dict[str, Any]:
    """De kaart `briefing`: blokken en per diepte taak, instructie en uitvoer. Iedere aanroep leest de kaart opnieuw."""
    kaart = yaml.safe_load(pad("briefing").read_text(encoding="utf-8"))
    if not isinstance(kaart.get("max_signalen"), int) or kaart["max_signalen"] < 1:
        raise KaartensetError("Briefing-lab: max_signalen moet een positief geheel getal zijn.")
    if not _geheel(kaart.get("bronfragmenten"), 0, MAX_FRAGMENTEN):
        raise KaartensetError(f"Briefing-lab: bronfragmenten is een geheel getal van 0 tot en met {MAX_FRAGMENTEN}.")
    if not _geheel(kaart.get("nederland_signalen"), 1, kaart["max_signalen"]):
        raise KaartensetError("Briefing-lab: nederland_signalen is een geheel getal van 1 tot en met max_signalen.")
    if not _geheel(kaart.get("niet_geplaatst_signalen"), 1, kaart["max_signalen"]):
        raise KaartensetError("Briefing-lab: niet_geplaatst_signalen is een geheel getal van 1 tot en met max_signalen.")
    _controleer_jev(jev_regels(huidige_kaartenset().ontwikkelkaart), kaart["max_signalen"])
    onbekend = [b["id"] for b in kaart["blokken"] if _bouwer(b["id"]) is None]
    if onbekend:
        raise KaartensetError(f"Briefing-lab: de code en de haakjes van de transitiekaart kennen deze blokken niet: {onbekend}")
    if not kaart.get("dieptes"):
        raise KaartensetError("Briefing-lab: de kaart heeft geen dieptes.")
    _controleer_briefing(kaart)
    kaart["dieptes"][BRIEFING]["uitvoer"] = _aan(kaart["dieptes"][BRIEFING]["uitvoer"])
    selectie(kaart)
    bijlage_profiel(kaart)
    briefing_beleid.regels(kaart)
    return kaart


def per_ontwikkeling(kaart: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """De dieptes die over één ontwikkeling schrijven: alle behalve de briefing."""
    return {naam: d for naam, d in kaart["dieptes"].items() if naam != BRIEFING}


def diepte(kaart: dict[str, Any], naam: Any) -> tuple[str, dict[str, Any]]:
    """De gekozen diepte, of de eerste uit de kaart als de pagina niets kiest."""
    dieptes = per_ontwikkeling(kaart)
    if naam is None:
        naam = next(iter(dieptes))
    if not isinstance(naam, str) or naam not in dieptes:
        raise ValueError(f"Kies een diepte uit de kaart: {', '.join(dieptes)}.")
    return naam, dieptes[naam]


# ---------------------------------------------------------------------- dossier (code, geen model)
@dataclass(frozen=True)
class Bron:
    """Waaruit de blokken komen: de ontwikkeling, de kaarten, de signaalnummers, de feiten, de signaalkaarten, de richting,
    het aantal bronfragmenten per signaal, de Nederlandse laag (hoeveel signalen Nederlands zijn en welke het dossier toont),
    alle signalen van de keuze (ook zonder nummer), de drempels voor de antwoorden van Jev (`jev_regels` van de ontwikkelkaart), de signalen
    met wat nieuw is (`_nieuw`) en de signalen over dezelfde technologie zonder plaatsing, met hun nummer."""
    view: dict[str, Any]
    ks: Kaartenset
    nummers: dict[str, int | str]
    feiten: dict[str, Any]
    cards: dict[str, dict[str, Any]]
    richting: dict[str, Any] | None
    fragmenten: int
    nederland: dict[str, Any]
    alle: tuple[dict[str, Any], ...]
    jev: dict[str, Any]
    nieuw: tuple[dict[str, Any], ...]
    los: dict[str, dict[str, Any]]

    def nrs(self, card_ids: list[str] | None) -> list[int | str]:
        """De nummers van deze signalen, oudste eerst."""
        ids = set(card_ids or [])
        return [nr for card_id, nr in self.nummers.items() if card_id in ids]

    def kern(self) -> dict[str, Any]:
        """De bevestigde kern, anders de kern van Jev of het voorstel uit de triage."""
        return self.view.get("kern") or self.view.get("kern_voorstel") or {}

    def kern_herkomst(self) -> Herkomst:
        return "mens" if door_mens(self.view.get("kern")) else "voorstel"

    def deelopgave(self) -> dict[str, Any] | None:
        return next((d for d in deelopgaven(self.ks) if d["id"] == self.kern().get("deelopgave")), None)

    def pad(self) -> dict[str, Any] | None:
        return next((p for p in self.ks.transitiekaart.get("paden") or [] if p["id"] == self.kern().get("pad")), None)

    def briefing_jev(self) -> dict[str, Any]:
        return self.view.get("briefing_jev") or {}

    def soorten(self) -> dict[str, dict[str, Any]]:
        """De soorten knelpunt uit de transitiekaart, met hun mechanisme."""
        return _soorten(self.ks)

    def nodig(self) -> dict[str, str]:
        """Per signaal van de keuze de soort die Jev noemt (V2), vanaf de drempel. Niets genoemd telt niet."""
        return _nodig_soort(self.view, self.ks, self.jev, self.alle)

    def tegenslag(self) -> list[dict[str, Any]]:
        """De signalen van de keuze met een gebeurtenis die krimpt, stopt, uitstelt of blokkeert, oudste eerst."""
        return [s for s in self.alle if _tegenslag(self.cards.get(s["signal_card_id"]) or {}, self.jev["tegenslag"])]


def _soorten(ks: Kaartenset) -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in (ks.transitiekaart.get("knelpunt") or {}).get("soorten") or [] if isinstance(s, dict) and s.get("id")}


def _nodig_soort(view: dict[str, Any], ks: Kaartenset, jev: dict[str, Any], signalen: Any) -> dict[str, str]:
    """Per signaal de soort knelpunt die Jev noemt (V2), vanaf de drempel, in de volgorde van `signalen`."""
    soorten = _soorten(ks)
    antwoorden = (view.get("briefing_jev") or {}).get("nodig") or {}
    return {s["signal_card_id"]: a["soort"] for s in signalen if (a := antwoorden.get(s["signal_card_id"]))
            and a.get("soort") in soorten and (a.get("kans") or 0) >= jev["nodig"]}


def _nieuw_kiezen(view: dict[str, Any], ks: Kaartenset, jev: dict[str, Any], alle: list[dict[str, Any]], geschiedenis: list[dict[str, Any]],
                  cards: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """De signalen uit `alle` met wat er voor het eerst gebeurt, ten opzichte van de oudere signalen in `geschiedenis`.
    Heeft Jev het signaal gezien, dan telt het alleen vanaf de drempel, ook zonder nieuw kenmerk; anders telt het op de
    kenmerken alleen. Hoogste kans eerst, dan het nieuwste; hoogstens `nieuw_getoond`."""
    kenmerken = eerste_keer(geschiedenis, cards, _nodig_soort(view, ks, jev, geschiedenis))
    kansen = (view.get("briefing_jev") or {}).get("nieuw") or {}
    gekozen = []
    for s in alle:
        card_id = s["signal_card_id"]
        if card_id in kansen and (kansen[card_id] or 0) < jev["drempel"]:
            continue
        if card_id in kansen or card_id in kenmerken:
            gekozen.append({"signaal": s, "kans": kansen.get(card_id), "kenmerken": kenmerken.get(card_id) or []})
    gekozen.sort(key=lambda g: (g["kans"] or 0, str(g["signaal"].get("published_at") or "")), reverse=True)
    return gekozen[:jev["nieuw_getoond"]]


def _tegenslag(card: dict[str, Any], richtingen: list[str]) -> bool:
    for e in card.get("event_mentions") or []:
        richting = e.get("direction") if isinstance(e, dict) else None
        if isinstance(richting, dict):
            richting = richting.get("value")
        if richting in richtingen:
            return True
    return False


def _opgave(b: Bron) -> Blok | None:
    deel = b.deelopgave()
    if not deel:
        return None
    opgave = b.ks.opgaven().get(deel.get("opgave")) or {}
    doel = deel.get("doel")
    if isinstance(doel, str):
        uit_kaart = doelen(b.ks).get(doel) or {}
        doel_uit = {"id": doel, "tekst": uit_kaart.get("tekst"), "jaar": uit_kaart.get("jaar")}
    else:
        doel_uit = {"tekst": None, **{k: v for k, v in (doel or {}).items() if k in ("value_state", "noot")}}
    refs = {deel["id"]: deel.get("naam") or deel["id"]}
    if opgave:
        refs[opgave["id"]] = opgave.get("naam") or opgave["id"]
    if doel_uit.get("id"):
        refs[doel_uit["id"]] = doel_uit["tekst"] or doel_uit["id"]
    inhoud = {"opgave": {"id": opgave.get("id"), "naam": opgave.get("naam"), "betekenis": deel.get("opgave_betekenis")},
              "transitie": {"id": deel.get("transitie"), "betekenis": deel.get("transitie_betekenis")},
              "deelopgave": {"id": deel["id"], "naam": deel.get("naam"), "bak": deel.get("bak")},
              "betekenis": deel.get("betekenis"), "doel": doel_uit, "onderwerp": b.kern().get("onderwerp")}
    return b.kern_herkomst(), inhoud, refs


def _plek(b: Bron) -> Blok | None:
    """Waar de ontwikkeling staat: het onderdeel (uit de gebeurtenissen of de bak, met die herkomst), de kant uit de fase, het
    afgeleide pad met zijn kaarttekst, de fase met haar betekenis, en het oordeel van Jev over de kant (O-KANT) met een botsing als
    dat oordeel van de kant van de fase afwijkt. Zonder kern niets."""
    kern = b.kern()
    if not kern.get("deelopgave"):
        return None
    tk = b.ks.transitiekaart
    criteria = tk.get("paden_criteria") or {}
    pad = b.pad() or {}
    fase = b.view.get("fase") or b.view.get("fase_voorstel") or {}
    kant = fase.get("kant") or pad.get("kant")
    betekenis = {o["id"]: o.get("tekst") for o in tk["toets"]["triage"]["fasevraag"]["opties"] if isinstance(o, dict) and o.get("id")}
    oordeel = b.briefing_jev().get("kant") or {}
    jev = ({"kant": oordeel["label"], "kans": oordeel["kans"], "criterium": criteria.get(oordeel["label"]), "botst": bool(kant) and oordeel["label"] != kant}
           if oordeel.get("label") and (oordeel.get("kans") or 0) >= b.jev["drempel"] else None)
    inhoud = {"onderdeel": kern.get("onderdeel") or pad.get("onderdeel"), "onderdeel_herkomst": "mens" if b.kern_herkomst() == "mens"
              else ((kern.get("basis") or {}).get("onderdeel_herkomst")), "onderdeel_criterium": criteria.get("onderdeel"), "kant": kant,
              "pad": {"id": pad.get("id"), "naam": pad.get("naam"), "noot": pad.get("noot")} if pad else None,
              "fase": fase.get("fase"), "fase_betekenis": betekenis.get(fase.get("fase")), "kant_jev": jev}
    refs = {pad["id"]: pad.get("naam") or pad["id"]} if pad else {}
    if jev:
        refs[jev["kant"]] = jev["criterium"] or jev["kant"]
    return b.kern_herkomst(), inhoud, refs


def _doelen(b: Bron) -> Blok | None:
    """De doelen waar de ontwikkeling aan kan raken (de doelen van de geraakte deelopgaven en van de transitie), met het oordeel van
    Jev (O-DOEL) per doel. `gekozen`: hoogstens `doelen_max` doelen die dichterbij of verder weg komen, hoogste kans eerst, bij
    gelijke kans een doel met jaartal voor. Daarbij de score van Jev per bak (bakscore). Zonder kandidaat niets."""
    kandidaten = kandidaat_doelen(b.view, kern_kaart())
    if not kandidaten:
        return None
    oordelen = b.briefing_jev().get("doelen") or {}
    doelen = [{"id": d["id"], "tekst": d.get("tekst"), "jaar": d.get("jaar"), "bak": d.get("bak"), "deelopgave": d.get("deelopgave"),
               "niveau": d.get("niveau"), **(oordelen.get(d["id"]) or {"label": None, "kans": None})} for d in kandidaten]
    telt = set(vraag_definitie(kern_kaart(), DOEL).get("telt") or [])
    raakt = [d for d in doelen if d["label"] in telt and (d["kans"] or 0) >= b.jev["drempel"]]
    raakt.sort(key=lambda d: (-(d["kans"] or 0), d["jaar"] is None))
    gekozen = raakt[:b.jev["doelen_max"]]
    bakken = b.ks.transitiekaart.get("bakken") or {}
    scores = (b.view.get("bakscore") or {}).get("scores") or {}
    per_bak = [{"bak": bak_id, "naam": bak.get("naam"), "doelstelling": bak.get("doelstelling"), "score": scores[bak_id].get("score"), "kans": scores[bak_id].get("kans")}
               for bak_id, bak in bakken.items() if (scores.get(bak_id) or {}).get("label")]
    inhoud = {"gekozen": gekozen, "kandidaten": [{k: d[k] for k in ("id", "tekst", "jaar", "label", "kans")} for d in doelen if d not in gekozen],
              "per_bak": per_bak}
    refs = {d["id"]: d["tekst"] or d["id"] for d in gekozen}
    return ("voorstel" if oordelen or per_bak else "kaart"), inhoud, refs


def _opgaven(b: Bron) -> Blok | None:
    """Alle deelopgaven die de ontwikkeling raakt, hoofdopgave eerst, elk met haar eigen richting en plek op de X-curve."""
    opgaven = b.view.get("opgaven") or []
    if not opgaven:
        return None
    herkomst: Herkomst = "mens" if all(door_mens(o) for o in opgaven) else "voorstel"
    inhoud = [{"deelopgave": o["deelopgave"], "naam": o.get("naam"), "richting": o.get("richting"), "fase": (o.get("plek") or {}).get("fase"),
               "herkomst": "mens" if door_mens(o) else "voorstel"} for o in opgaven]
    return herkomst, inhoud, {o["deelopgave"]: o.get("naam") or o["deelopgave"] for o in opgaven}


def _bijdrage(b: Bron) -> Blok | None:
    """V1: per geraakte deelopgave de bewijspunten die de signalen volgens Jev tonen, en die ze niet tonen."""
    bijdrage = b.briefing_jev().get("bijdrage")
    if not bijdrage:
        return None
    per_id = {d["id"]: d for d in deelopgaven(b.ks)}
    inhoud, refs = [], {}
    for deel_id, kansen in bijdrage.items():
        punten = {p["id"]: p for p in (per_id.get(deel_id) or {}).get("bewijspunten") or []}
        getoond = [p for bp, p in punten.items() if (kansen.get(bp) or 0) >= b.jev["bewijs"]]
        inhoud.append({"deelopgave": deel_id, "naam": (per_id.get(deel_id) or {}).get("naam"),
                       "getoond": [{"id": p["id"], "vraag": p["vraag"]} for p in getoond],
                       "niet_getoond": [{"id": p["id"], "vraag": p["vraag"]} for p in punten.values() if p not in getoond]})
        refs.update({p["id"]: p["vraag"] for p in getoond})
    return "voorstel", {"signalen": b.briefing_jev().get("gevraagd"), "deelopgaven": inhoud}, refs


def _nodig(b: Bron) -> Blok | None:
    """V2: wat de partijen volgens Jev nodig hebben, geteld per soort. Een soort uit genoeg verschillende bronnen is een knelpunt."""
    if not b.briefing_jev().get("nodig"):
        return None
    soorten, nodig = b.soorten(), b.nodig()
    bron = {s["signal_card_id"]: s.get("publisher") for s in b.alle}
    inhoud = []
    for soort_id in dict.fromkeys(nodig.values()):
        ids = [card_id for card_id, s in nodig.items() if s == soort_id]
        bronnen = len({bron[i] for i in ids if bron.get(i)})
        inhoud.append({"id": soort_id, "naam": soorten[soort_id]["naam"], "signalen": len(ids), "bronnen": bronnen,
                       "knelpunt": bronnen >= b.jev["knelpunt_bronnen"], "nrs": b.nrs(ids)})
    inhoud.sort(key=lambda x: (-x["bronnen"], -x["signalen"]))
    gevraagd = sum(1 for s in b.alle if s["signal_card_id"] in b.briefing_jev()["nodig"])
    return "voorstel", {"gevraagd": gevraagd, "soorten": inhoud}, {x["id"]: x["naam"] for x in inhoud}


def _regeling(b: Bron) -> Blok | None:
    """V3: welke regelingen van de instrumentenkaart volgens Jev het best passen (hoogstens `regelingen_max`), en welke genoemde
    soort knelpunt geen passend instrument heeft (gat). Alleen de instrumenten na het voorfilter op technologie en fase, ook
    als Jev eerder over alle instrumenten werd gevraagd. Per regeling de status en het loket uit de instrumentindex.
    Alleen met een Nederlandse partij; zonder staat dat in het blok."""
    jev = b.briefing_jev()
    if not jev:
        return None
    if not jev.get("nederlands"):
        return "code", {"nederlandse_partij": False, "tekst": b.jev["geen_nederlandse_partij"]}, {}
    index = {i["id"]: i for i in b.ks.instrumentindex.get("instrumenten") or []}
    kaart = {i["id"]: i for i in voorfilter(b.view, b.ks)[0]}
    namen = {s["id"]: s["naam"] for s in b.ks.transitiekaart.get("instrumentsoorten") or []}
    mechanisme = b.ks.instrumentindex.get("knelpuntmechanisme_naar_instrumentsoort") or {}
    kansen = {iid: kans for iid, kans in (jev.get("regelingen") or {}).items() if (kans or 0) >= b.jev["drempel"] and iid in kaart}
    passend = sorted(kansen, key=lambda iid: -kansen[iid])[:b.jev["regelingen_max"]]
    sluit_aan = [{"id": iid, "naam": kaart[iid].get("naam"), "doel": kaart[iid].get("doel"), "soort": namen.get((index.get(iid) or {}).get("soort")),
                  "fase": (index.get(iid) or {}).get("fase"), "status": (index.get(iid) or {}).get("status"),
                  "loket": (index.get(iid) or {}).get("loket")} for iid in passend]
    soorten_passend = {(index.get(iid) or {}).get("soort") for iid in kansen}
    gat = []
    for soort_id in dict.fromkeys(b.nodig().values()):
        soort = b.soorten()[soort_id]
        nodig = mechanisme.get(soort.get("mechanisme")) or []
        if not soorten_passend & set(nodig):
            gat.append({"id": soort_id, "naam": soort["naam"], "instrumentsoorten": [namen.get(i, i) for i in nodig]})
    refs = {x["id"]: x["naam"] for x in sluit_aan} | {x["id"]: x["naam"] for x in gat}
    return "voorstel", {"nederlandse_partij": True, "sluit_aan": sluit_aan, "gat": gat}, refs


def _nieuw(b: Bron) -> Blok | None:
    """Wat nieuw is: per signaal wat er voor het eerst gebeurt (code) en de kans van Jev dat het het beeld verandert."""
    if not b.nieuw:
        return None
    labels, soorten = b.jev["nieuw_kenmerken"], b.soorten()
    inhoud = [{"nr": b.nummers.get(g["signaal"]["signal_card_id"]), "titel": g["signaal"].get("title"), "datum": g["signaal"].get("published_at"),
               "kans": g["kans"], "kenmerken": [{"kenmerk": labels[k["kenmerk"]],
                                                 "waarde": soorten[k["waarde"]]["naam"] if k["kenmerk"] == "knelpunt"
                                                 else SOORT_LABEL.get(k["waarde"], k["waarde"]) if k["kenmerk"] == "gebeurtenis" else k["waarde"]}
                                                for k in g["kenmerken"]]} for g in b.nieuw]
    return ("voorstel" if any(g["kans"] is not None for g in b.nieuw) else "code"), inhoud, {}


def _wat_stopt(b: Bron) -> Blok | None:
    """V5: de signalen met tegenslag en de reden die Jev noemt. Alleen vanaf `tegenslag_signalen` signalen."""
    tegenslag = b.tegenslag()
    if len(tegenslag) < b.jev["tegenslag_signalen"]:
        return None
    soorten, nodig = b.soorten(), b.nodig()
    inhoud = [{"nr": b.nummers.get(s["signal_card_id"]), "titel": s.get("title"), "datum": s.get("published_at"), "bron": s.get("publisher"),
               "reden": soorten[nodig[s["signal_card_id"]]]["naam"] if s["signal_card_id"] in nodig else None} for s in tegenslag]
    refs = {nodig[s["signal_card_id"]]: soorten[nodig[s["signal_card_id"]]]["naam"] for s in tegenslag if s["signal_card_id"] in nodig}
    return "voorstel", {"signalen": len(tegenslag), "van": len(b.alle), "tegenslag": inhoud}, refs


def _fase(b: Bron) -> Blok | None:
    fase = b.view.get("fase") or b.view.get("fase_voorstel")
    if not fase:
        return None
    herkomst: Herkomst = "mens" if door_mens(b.view.get("fase")) else "voorstel"
    telling = (fase.get("basis") or {}).get("stemmen") or {}
    stemmen = ", ".join(f"{n} {f}" for f, n in sorted(telling.items(), key=lambda kv: -kv[1]))
    basis = fase.get("toelichting") or (f"fase per signaal: {stemmen}" if stemmen else None)
    return herkomst, {"fase": fase.get("fase"), "kant": fase.get("kant"), "basis": basis}, {}


def _richting(b: Bron) -> Blok | None:
    richting = b.richting
    if not richting or not richting.get("totaal"):
        return None
    begrip = b.ks.transitiekaart["begrippen"]["richting"]
    betekenis = next((w["tekst"] for w in begrip.get("waarden") or [] if w["id"] == richting.get("label")), None)
    inhoud = {k: richting.get(k) for k in ("label", "versterkt", "remt", "onbekend", "totaal", "kant", "periode")}
    return "code", {**inhoud, "betekenis": betekenis, "let_op": begrip.get("hoort_niet")}, {}


def _per_signaal(gebeurtenissen: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """De gebeurtenissen uit de feiten per signaal, in de vorm die het model leest."""
    uit: dict[str, list[dict[str, Any]]] = {}
    for g in gebeurtenissen:
        uit.setdefault(g["signal_card_id"], []).append(
            {"wat": g.get("wat") or None, "soort": g.get("soort_label"), "status": g.get("status_label") or None,
             "richting": g.get("richting_label") or None, "organisaties": g.get("organisaties") or []})
    return uit


def _inhoud(card: dict[str, Any]) -> dict[str, Any] | None:
    """Het inhoudsblok van de signaalkaart zonder bewijsverwijzingen, per veld van de kaart `inhoud`. Leeg zonder inhoud."""
    inhoud = card.get("inhoud") if isinstance(card.get("inhoud"), dict) else {}
    uit: dict[str, Any] = {}
    for veld in INHOUD_VELDEN:
        waarde = inhoud.get(veld)
        if isinstance(waarde, dict) and (tekst := waarde.get("tekst") or waarde.get("keuze")):
            uit[veld] = tekst
        elif isinstance(waarde, list) and (items := [i["tekst"] + (f" ({i['keuze']})" if i.get("keuze") else "")
                                                       for i in waarde if isinstance(i, dict) and i.get("tekst")]):
            uit[veld] = items
    return uit or None


def _gebeurtenissen(b: Bron) -> Blok | None:
    """Per genummerd signaal: of de beschrijving het al verwerkte (basis bekend) of niet (basis nieuw), de regio, de samenvatting
    van het artikel, het inhoudsblok, de gebeurtenissen en de bronfragmenten."""
    if not b.nummers:
        return None
    signalen = {s["signal_card_id"]: s for s in b.view.get("signals") or []}
    per_signaal = _per_signaal(b.feiten["gebeurtenissen"])
    verwerkt = basis(b.view)["bronnen"]
    uit = []
    for card_id, nr in b.nummers.items():
        s = signalen[card_id]
        card = b.cards.get(card_id) or {}
        samenvatting = card.get("summary")
        fragmenten, _dekking = select_fragments(card, b.fragmenten)
        uit.append({"nr": nr, "datum": s.get("published_at"), "titel": s.get("title"), "bron": s.get("publisher"), "plaatsing": s.get("placement_status"),
                    "basis": "bekend" if card_id in verwerkt else "nieuw",
                    "regio": regio(card)["scope"], "samenvatting": (samenvatting.get("value") if isinstance(samenvatting, dict) else samenvatting) or None,
                    "inhoud": _inhoud(card), "gebeurtenissen": per_signaal.get(card_id) or None,
                    "bronfragmenten": [f["tekst"] for f in fragmenten] or None, "plaatsingspassage": s.get("passage")})
    return "code", uit, {}


def _niet_geplaatst(b: Bron) -> Blok | None:
    """De signalen uit de periode over de technologie van de ontwikkeling die onder geen gevolgde ontwikkeling staan."""
    if not b.los:
        return None
    uit = []
    for nr, s in b.los.items():
        fragmenten, _dekking = select_fragments(b.cards.get(s["signal_card_id"]) or {}, b.fragmenten)
        uit.append({"nr": nr, "datum": s.get("published_at"), "titel": s.get("title"), "bron": s.get("publisher"),
                    "technologie": innovatie.namen(s.get("innovatie") or []),
                    "bronfragmenten": [f["tekst"] for f in fragmenten] or None})
    return "code", uit, {}


def _partijen(b: Bron) -> Blok | None:
    """De partijen uit de signalen. Tegenslag: de partij staat bij een gebeurtenis die krimpt, stopt, uitstelt of blokkeert."""
    partijen = b.feiten["partijen"]
    if not partijen:
        return None
    tegenslag = {o.lower() for g in b.feiten["gebeurtenissen"] if g["richting"] in b.jev["tegenslag"] for o in g["organisaties"]}
    return "code", [{"naam": p["naam"], "aantal": p["aantal"], "nederlands": p["nederlands"], "tegenslag": p["naam"].lower() in tegenslag,
                     "signalen": b.nrs(p.get("signalen"))} for p in partijen], {}


def _technologie(b: Bron) -> Blok | None:
    """De technologie van de ontwikkeling uit de lens (bevestigd door de mens, anders het voorstel uit de signalen), met wat zij
    in het systeem verandert (mechanismen) en de tegenvraag van de lens, en de termen en de TRL zoals de signaalkaarten ze noemen."""
    gekozen = innovatie.van_view(b.view)
    ids = innovatie.technologieen((gekozen or {}).get("ids") or [])
    termen = [{"term": t["term"], "trl": t.get("trl_max"), "signalen": b.nrs(t.get("signalen"))} for t in b.feiten["technologieen"]]
    if not (ids or termen):
        return None
    herkomst: Herkomst = "mens" if (b.view.get("innovatie") or {}).get("ids") else "voorstel" if ids else "code"
    uit_lens = {t["id"]: (t, lens.get("mechanismen") or {}) for lens in b.ks.lenzen.values() for t in lens.get("technologieen") or []}
    lens = []
    for tf in ids:
        item, mechanismen = uit_lens.get(tf) or ({}, {})
        lens.append({"id": tf, "naam": innovatie.LIJST[tf].naam, "tegenvraag": item.get("tegenvraag"),
                     "mechanismen": [{"id": m, "naam": mechanismen[m]} for m in item.get("bm") or [] if m in mechanismen]})
    refs = {t["id"]: t["naam"] for t in lens} | {m["id"]: m["naam"] for t in lens for m in t["mechanismen"]}
    return herkomst, {"technologie": lens, "termen": termen}, refs


def _nederland(b: Bron) -> Blok:
    """Wat er in Nederland gebeurt: hoeveel signalen Nederlands zijn en de nieuwste daarvan. Nul is ook een uitkomst."""
    signalen = []
    for s in b.nederland["signalen"]:
        card = b.cards.get(s["signal_card_id"]) or {}
        namen = [org.get("original_name") or org.get("name") for e in card.get("event_mentions") or [] if isinstance(e, dict)
                 for org in e.get("organizations") or [] if isinstance(org, dict) and nederlandse_partij(org)]
        signalen.append({"nr": b.nummers[s["signal_card_id"]], "titel": s.get("title"), "datum": s.get("published_at"), "bron": s.get("publisher"),
                         "partijen": list(dict.fromkeys(n.strip() for n in namen if isinstance(n, str) and n.strip())), "regio": regio(card)["basis"]})
    return "code", {"nederlands": b.nederland["nederlands"], "totaal": b.nederland["totaal"], "signalen": signalen}, {}


def _knelpunt(b: Bron) -> Blok | None:
    knelpunt = b.view.get("knelpunt")
    if not knelpunt:
        return None
    refs = {knelpunt["id"]: knelpunt["naam"]} if knelpunt.get("id") else {}
    return "mens", {"id": knelpunt.get("id"), "naam": knelpunt.get("naam"), "toelichting": knelpunt.get("toelichting")}, refs


def _beleid(b: Bron) -> Blok | None:
    """V4: de kernpunten van de beleidsankers waarvan Jev zegt dat de ontwikkeling er in lijn mee loopt of er spanning mee
    heeft, vanaf de drempels van de ontwikkelkaart, zoals de ontwikkelkaart ze toont. De tekst is van de beleidsankers."""
    oordelen = (b.view.get("beleid_jev") or {}).get("kernpunten")
    if not oordelen:
        return None
    punten, refs = [], {}
    for anker in b.ks.beleidsankers.get("ankers") or []:
        for index, punt in enumerate(anker.get("kernpunten") or [], start=1):
            ref = f"{anker['id']}-{index}"
            soort = beleid_oordeel(oordelen.get(ref), b.jev["beleid"])
            if not soort:
                continue
            punten.append({"ref": ref, "oordeel": soort, "kans": oordelen[ref]["kansen"][soort], "document": anker.get("titel"),
                           "kop": punt.get("kop"), "passage": punt.get("passage"), "pagina": punt.get("pagina"), "let_op": punt.get("let_op"),
                           "url": punt.get("bron_url") or anker.get("url")})
            refs[ref] = f"{anker.get('titel')}: {punt.get('kop')}"
    return ("voorstel", punten, refs) if punten else None


def _impact(b: Bron) -> Blok | None:
    """De kolom van het handelingsperspectief bij het pad, met de sturingsrichtingen die bij de deelopgave of de uitgangspunten
    van haar bak passen (zonder zo'n richting: alle richtingen van de kolom). De overheidstaken zijn een haak uit de transitiekaart
    (blok overheidstaken). Zonder hoofdopgave of zonder kolom niets. Interpretatie, geen advies."""
    deel = b.kern().get("deelopgave")
    pad = b.pad() or {}
    hp = b.ks.transitiekaart.get("handelingsperspectief") or {}
    kolom = next((k for k in hp.get("kolommen") or [] if k["id"] == pad.get("handelingsperspectief")), None)
    if not (deel and kolom):
        return None
    bak = (b.deelopgave() or {}).get("bak")
    eigen = (b.ks.transitiekaart.get("bakken") or {}).get(bak, {}).get("uitgangspunten") or []
    richtingen = [{"id": r["id"], "tekst": r["tekst"]} for r in sturingsrichtingen(kolom.get("stuurt_op") or [], deel, eigen)]
    refs = {kolom["id"]: kolom["naam"], **{r["id"]: r["tekst"] for r in richtingen}}
    inhoud = {"kolom": {"id": kolom["id"], "naam": kolom["naam"]}, "stuurt_op": richtingen,
              "let_op": b.ks.transitiekaart["begrippen"]["handelingsperspectief"].get("hoort_niet")}
    return "kaart", inhoud, refs


def _grenzen(b: Bron) -> Blok | None:
    deel = b.deelopgave() or {}
    if not (deel.get("onvoldoende_bewijs") or deel.get("tegenvraag")):
        return None
    return ("kaart", {"onvoldoende_bewijs": deel.get("onvoldoende_bewijs") or [], "tegenvraag": deel.get("tegenvraag")},
            {deel["id"]: deel.get("naam") or deel["id"]})


def _definitie(b: Bron) -> Blok | None:
    """Wat de ontwikkeling is: het object, de verandering, de ankers (wat meetelt) en de grenzen (wat niet meetelt)."""
    d = b.view.get("definitie") or {}
    inhoud = {"object": d.get("object"), "verandering": d.get("verandering") or b.view.get("change_sentence"),
              "ankers": [a["tekst"] for a in d.get("ankers") or [] if isinstance(a, dict) and a.get("tekst")],
              "grenzen": [g for g in d.get("grenzen") or [] if isinstance(g, str)]}
    if not (inhoud["object"] or inhoud["ankers"]):
        return None
    return "mens" if door_mens(d) else "voorstel", inhoud, {}


def basis(view: dict[str, Any]) -> dict[str, Any]:
    """De stand van de ontwikkelkaart: de dag waarop de beschrijving is geschreven en de signalen die zij verwerkte.
    Zonder beschrijving is er geen stand; dan telt ieder signaal als nieuw."""
    besch = view.get("beschrijving") or {}
    geschreven = besch.get("geschreven_op")
    return {"peildatum": geschreven[:10] if isinstance(geschreven, str) else None, "bronnen": frozenset(besch.get("bronnen") or [])}


def _beschrijving(b: Bron) -> Blok | None:
    """De beschrijving van de ontwikkeling over al haar signalen: wat al bekend was, per sectie, met het tegenbewijs en wat
    onbekend is. Een signaal met een nummer in dit dossier staat erbij. De peildatum en het aantal verwerkte signalen zeggen
    hoe oud de stand is."""
    besch = b.view.get("beschrijving") or {}
    def zinnen(items: Any) -> list[dict[str, Any]]:
        return [{"zin": z["zin"], "signalen": b.nrs(z.get("signaal_ids"))} for z in items or [] if isinstance(z, dict) and z.get("zin")]
    secties = [{"id": s.get("id"), "kop": s.get("kop"), "zinnen": zinnen(s.get("zinnen"))} for s in besch.get("secties") or [] if isinstance(s, dict)]
    secties = [s for s in secties if s["zinnen"]]
    if not secties:
        return None
    stand = basis(b.view)
    inhoud = {"peildatum": stand["peildatum"], "signalen": len(stand["bronnen"]), "secties": secties, "tegenbewijs": zinnen(besch.get("tegenbewijs")),
              "onbekend": [x for x in besch.get("onbekend") or [] if isinstance(x, str)]}
    return "mens" if door_mens(besch) else "voorstel", inhoud, {}


def _witte_vlekken(b: Bron) -> Blok | None:
    """De witte vlekken uit de transitiekaart. Per vlek zegt de code of zij past bij deze ontwikkeling, en waarom: vaste regels
    in de instrumentindex (`witte_vlek_regels`) op de fase, de fase van de instrumenten, het pad en wat partijen nodig hebben."""
    vlekken = b.ks.transitiekaart.get("witte_vlekken") or []
    if not vlekken:
        return None
    fase = (b.view.get("fase") or b.view.get("fase_voorstel") or {}).get("fase")
    waarom = witte_vlekken(b.ks, fase, b.pad(), b.nodig().values())
    items = [{"id": v["id"], "tekst": v["tekst"], "past": v["id"] in waarom, **({"waarom": waarom[v["id"]]} if v["id"] in waarom else {})} for v in vlekken]
    return "code", items, {i["id"]: i["tekst"] for i in items}


def _haak(definitie: dict[str, Any]) -> Callable[[Bron], Blok | None]:
    """Een haak uit de transitiekaart als blok: de items van de lijst die op de sleutels van de ontwikkeling passen, met herkomst
    kaart. Onbekende sleutels of geen passend item: onbekend."""
    def bouw(b: Bron) -> Blok | None:
        items = haak(definitie, b.ks.transitiekaart, haak_sleutels(b.view, kern_kaart()))
        return ("kaart", items, {i["id"]: verwijzing(i) for i in items}) if items else None
    return bouw


BOUWERS: dict[str, Callable[[Bron], Blok | None]] = {
    "opgave": _opgave, "doelen": _doelen, "opgaven": _opgaven, "plek": _plek, "fase": _fase, "richting": _richting, "gebeurtenissen": _gebeurtenissen,
    "nieuw": _nieuw, "partijen": _partijen, "technologie": _technologie, "nederland": _nederland, "bijdrage": _bijdrage, "nodig": _nodig,
    "knelpunt": _knelpunt, "regeling": _regeling, "wat_stopt": _wat_stopt, "beleid": _beleid, "impact": _impact, "grenzen": _grenzen,
    "niet_geplaatst": _niet_geplaatst, "witte_vlekken": _witte_vlekken, "definitie": _definitie, "beschrijving": _beschrijving,
}


def _bouwer(blok_id: str) -> Callable[[Bron], Blok | None] | None:
    """De bouwer van een blok: uit de code, anders een haak die de transitiekaart onder dat id verklaart."""
    if blok_id in BOUWERS:
        return BOUWERS[blok_id]
    definitie = next((h for h in kern_kaart()["haakjes"] if h["id"] == blok_id), None)
    return _haak(definitie) if definitie else None


def _plaatsing(kaart: dict[str, Any], per: Periode | None) -> list[str]:
    """Welke plaatsingen het dossier gebruikt: zonder periode akkoord, met een periode de lijst uit de kaart."""
    return kaart["selectie"]["plaatsing"] if per else ["akkoord"]


def _kies(signalen: list[dict[str, Any]], aantal: int, voorrang: frozenset[str], rang: Callable[[dict[str, Any]], int]) -> list[dict[str, Any]]:
    """Hoogstens `aantal` signalen: eerst die met voorrang, dan op `rang` (de regio), daarbinnen de nieuwste. In de volgorde
    van de lijst, oudste eerst."""
    eerst = [s for s in signalen if s["signal_card_id"] in voorrang][-aantal:]
    rest = sorted(reversed([s for s in signalen if s["signal_card_id"] not in voorrang]), key=rang)
    ids = {s["signal_card_id"] for s in eerst + rest[:max(0, aantal - len(eerst))]}
    return [s for s in signalen if s["signal_card_id"] in ids]


def duiding_invoer(view: dict[str, Any], cards: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """De invoer voor de duidingstekst van een ontwikkeling: het dossier zonder periode, beperkt tot de duidingsblokken uit de
    ontwikkelkaart (kaart `beschrijving`, deel `duiding`). Dezelfde bouwers als de briefing, dus één bron voor de duiding.
    De kern (`ontwikkelingen`) krijgt deze functie mee en importeert de briefing-code niet."""
    kaart = opdracht()
    dossier = bouw_dossier(view, huidige_kaartenset(), {**kaart, "blokken": [b for b in kaart["blokken"] if b["id"] in DUIDING_BLOKKEN]}, cards)
    return {"ontwikkeling": dossier["ontwikkeling"], "blokken": dossier["blokken"], "verwijzingen": dossier["verwijzingen"]}


def bouw_dossier(view: dict[str, Any], ks: Kaartenset, kaart: dict[str, Any], cards: dict[str, dict[str, Any]],
                 per: Periode | None = None, *, voorrang: frozenset[str] = frozenset(), prefix: str = "",
                 los: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
    """Het dossier van één gevolgde ontwikkeling. Zonder periode: de signalen met akkoord. Met een periode: de signalen uit
    de periode met een plaatsing uit `selectie.plaatsing` van de kaart, dus ook voorstellen. Tot `max_signalen` krijgen een
    nummer, oudste eerst: eerst de signalen met `voorrang`, dan die uit de regio's van `selectie.regio` (Nederland, dan Europa),
    dan de nieuwste. Gaat het blok nederland mee, dan krijgen ook de
    nieuwste `nederland_signalen` Nederlandse signalen een nummer, zodat het model ze kan noemen; gaat het blok wat_stopt mee,
    dan ook de nieuwste `jev.tegenslag_getoond` signalen met tegenslag; gaat het blok nieuw mee, dan ook de signalen met wat
    nieuw is (`jev.nieuw_getoond`), getoetst tegen alle oudere signalen van de ontwikkeling. Met een `prefix` zijn de nummers
    tekst, zoals O1-3, zodat ze uniek zijn over meer dossiers. De feiten worden over die signalen opnieuw geteld, zonder de grens
    van het overzicht. Gaat het blok niet_geplaatst mee, dan krijgen de eerste `niet_geplaatst_signalen` uit `los` (nieuwste
    eerst) een nummer met L, zoals L2 of O1-L2. Zij tellen niet mee voor de feiten en de richting.
    """
    plaatsing = _plaatsing(kaart, per)
    jev = jev_regels(ks.ontwikkelkaart)
    alle = sorted((s for s in view.get("signals") or [] if s.get("placement_status") in plaatsing and (per is None or per.bevat(s.get("published_at")))),
                  key=lambda s: (str(s.get("published_at") or ""), s["signal_card_id"]))
    nederlandse = [s for s in alle if nederlands(cards.get(s["signal_card_id"]) or {})]
    aan = {b["id"] for b in kaart["blokken"]}
    getoond = nederlandse[-kaart["nederland_signalen"]:] if "nederland" in aan else []
    tegenslag = [s for s in alle if _tegenslag(cards.get(s["signal_card_id"]) or {}, jev["tegenslag"])] if "wat_stopt" in aan else []
    geschiedenis = [s for s in view.get("signals") or [] if s.get("placement_status") in plaatsing]
    nieuw = _nieuw_kiezen(view, ks, jev, alle, geschiedenis, cards) if "nieuw" in aan else []
    ids = {s["signal_card_id"] for s in [*_kies(alle, kaart["max_signalen"], voorrang,
                                                                  lambda s: regio_rang(kaart["selectie"], cards.get(s["signal_card_id"]) or {})), *getoond, *tegenslag[-jev["tegenslag_getoond"]:],
                                         *(g["signaal"] for g in nieuw)]}
    gekozen = [s for s in alle if s["signal_card_id"] in ids]
    nummers = {s["signal_card_id"]: f"{prefix}-{nr}" if prefix else nr for nr, s in enumerate(gekozen, start=1)}
    zonder_plaats = list(los)[:kaart["niet_geplaatst_signalen"]][::-1] if "niet_geplaatst" in aan else []
    los_nummers = {f"{prefix}-L{nr}" if prefix else f"L{nr}": s for nr, s in enumerate(zonder_plaats, start=1)}
    richting = view.get("richting")
    if per:
        richting = {**richting_per_periode(alle, cards, None, (richting or {}).get("kant"), plaatsing), "periode": per.uit()}
    bron = Bron(view, ks, nummers, feiten(gekozen, cards, max_gebeurtenissen=None, plaatsing=plaatsing), cards, richting, kaart["bronfragmenten"],
                {"nederlands": len(nederlandse), "totaal": len(alle), "signalen": getoond[::-1]}, tuple(alle), jev, tuple(nieuw),
                los_nummers)
    blokken, kaart_refs = [], {}
    for definitie in kaart["blokken"]:
        gebouwd = _bouwer(definitie["id"])(bron)
        blok = {"id": definitie["id"], "kop": definitie["kop"], **({"label": definitie["label"]} if definitie.get("label") else {})}
        if gebouwd is None:
            blokken.append({**blok, "onbekend": True})
            continue
        herkomst, inhoud, refs = gebouwd
        blokken.append({**blok, "herkomst": herkomst, "inhoud": inhoud})
        kaart_refs.update(refs)
    return {
        "versie": DOSSIER_VERSIE, "baseline_id": view["baseline_id"], "kaartversie": ks.transitiekaart.get("kaartversie"),
        "opdrachtversie": kaart.get("versie"), "periode": per.uit() if per else None,
        "ontwikkeling": {"titel": view.get("title"), "veranderingszin": view.get("change_sentence"),
                         "signalen": {"beschikbaar": len(alle), "in_dossier": len(gekozen),
                                      "voorstel": sum(1 for s in gekozen if s["placement_status"] == "voorstel")}},
        "blokken": blokken,
        "verwijzingen": {"signalen": {**{str(nummers[s["signal_card_id"]]): _signaal(s, s["placement_status"]) for s in gekozen},
                                      **{nr: _signaal(s, None) for nr, s in los_nummers.items()}},
                         "kaart": kaart_refs},
    }


def _signaal(s: dict[str, Any], plaatsing: str | None) -> dict[str, Any]:
    return {"signal_card_id": s["signal_card_id"], "titel": s.get("title"), "url": s.get("url"), "bron": s.get("publisher"),
            "datum": s.get("published_at"), "plaatsing": plaatsing}


def model_invoer(dossier: dict[str, Any]) -> dict[str, Any]:
    """Wat het model leest: het dossier zonder de verwijzingstabel, die alleen de code nodig heeft."""
    return {k: v for k, v in dossier.items() if k != "verwijzingen"}


# ---------------------------------------------------------------------- uitvoer
ZIN = {"type": "object", "required": ["text", "refs"],
       "properties": {"text": {"type": "string"}, "refs": {"type": "array", "items": {"type": ["integer", "string"]}}}}


def _lijst(sectie: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "description": sectie["beschrijving"], "maxItems": sectie["max"], "items": ZIN}


def schema(opdr: dict[str, Any]) -> dict[str, Any]:
    uitvoer = opdr["uitvoer"]
    return {
        "schema_version": PROCEDURE, "type": "object", "required": ["kop", *(s["id"] for s in uitvoer["secties"])],
        "properties": {"kop": {"type": "string", "description": uitvoer["kop"]}, **{s["id"]: _lijst(s) for s in uitvoer["secties"]}},
    }


def _ref(value: Any, verwijzingen: dict[str, Any]) -> dict[str, Any] | None:
    """Een bekende verwijzing: een signaalnummer (3, of O1-3 in de briefing) of een kaartverwijzing. Hoofdletters tellen niet."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    tekst = str(value).strip().strip("#[]()")
    if tekst.isascii() and tekst.isdigit():
        signaal = verwijzingen["signalen"].get(str(int(tekst)))
        return {"nr": int(tekst), **signaal} if signaal else None
    signaal = next((k for k in verwijzingen["signalen"] if k.lower() == tekst.lower()), None)
    if signaal:
        return {"nr": signaal, **verwijzingen["signalen"][signaal]}
    kaart = verwijzingen["kaart"]
    sleutel = next((k for k in kaart if k.lower() == tekst.lower()), None)
    return {"kaart": sleutel, "tekst": kaart[sleutel]} if sleutel else None


def _kop(output: Any) -> str:
    if not isinstance(output, dict):
        raise TaalmodelFout("Het model gaf geen object terug.")
    kop = output.get("kop")
    if not isinstance(kop, str) or not kop.strip():
        raise TaalmodelFout("Het antwoord mist een kop.")
    return kop.strip()[:MAX_ZIN]


def _sectie(sectie: dict[str, Any], ruw: Any, verwijzingen: dict[str, Any], plek: str, weggelaten: list[dict[str, Any]]) -> dict[str, Any]:
    """De zinnen van één sectie met bekende verwijzingen, tot het maximum. Wat wegvalt, gaat naar `weggelaten` met de plek.
    Een sectie met `alinea` heeft alinea's van enkele zinnen, met een ruimere lengte."""
    zinnen, lengte = [], MAX_ALINEA if sectie.get("alinea") else MAX_ZIN
    for item in ruw if isinstance(ruw, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
            continue
        lijst = item.get("refs") if isinstance(item.get("refs"), list) else [item.get("refs")]
        refs = [r for r in (_ref(v, verwijzingen) for v in lijst) if r]
        refs = list({(r.get("nr"), r.get("kaart")): r for r in refs}.values())
        tekst = item["text"].strip()[:lengte]
        if not (refs or sectie.get("bron_verplicht") is False):
            weggelaten.append({"sectie": plek, "text": tekst, "refs": item.get("refs"), "reden": "geen bekende verwijzing"})
        elif len(zinnen) >= sectie["max"]:
            weggelaten.append({"sectie": plek, "text": tekst, "refs": item.get("refs"), "reden": f"meer dan {sectie['max']} zinnen"})
        else:
            zinnen.append({"text": tekst, "refs": refs})
    return {"id": sectie["id"], "kop": sectie["kop"], **({"label": sectie["label"]} if sectie.get("label") else {}),
            **({"alinea": True} if sectie.get("alinea") else {}), "zinnen": zinnen, "bron_verplicht": sectie.get("bron_verplicht") is not False}


def _met_bron(secties: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not any(s["zinnen"] for s in secties if s["bron_verplicht"]):
        raise TaalmodelFout("Het antwoord heeft geen zin met een bekende verwijzing naar het dossier.")
    return secties


def normaliseer(output: Any, dossier: dict[str, Any], opdr: dict[str, Any]) -> dict[str, Any]:
    """Houd per sectie de zinnen met bekende verwijzingen. Wat wegvalt, blijft zichtbaar onder `weggelaten`."""
    kop, weggelaten = _kop(output), []
    secties = [_sectie(s, output.get(s["id"]), dossier["verwijzingen"], s["id"], weggelaten) for s in opdr["uitvoer"]["secties"]]
    return {"kop": kop, "secties": _met_bron(secties), "weggelaten": weggelaten}


def _instructie(waarde: Any, standaard: str) -> tuple[str, str]:
    """De instructie voor deze run en haar herkomst: de kaart, of aangepast op de pagina."""
    if waarde is None:
        return standaard, "kaart"
    if not isinstance(waarde, str) or not waarde.strip():
        raise ValueError("De instructie moet tekst zijn, of laat haar weg voor de instructie uit de kaart.")
    if len(waarde) > MAX_INSTRUCTIE:
        raise ValueError(f"De instructie is langer dan {MAX_INSTRUCTIE} tekens.")
    tekst = waarde.strip()
    return tekst, "kaart" if tekst == standaard.strip() else "aangepast"


def _periode(kaart: dict[str, Any], van: Any, tot: Any) -> Periode | None:
    """De periode van het dossier, of geen als de pagina er geen kiest."""
    if van is None and tot is None:
        return None
    return periode(van, tot, kaart["selectie"]["periode_dagen"], date.today())


# ---------------------------------------------------------------------- briefing over de keuze van de periode
@dataclass(frozen=True)
class Knoppen:
    """De knoppen van één briefing. Wat de pagina niet zet, komt uit de kaart; zonder keuze geldt het voorstel van de radar."""
    periode: Periode
    blokken: tuple[str, ...]
    lengte: dict[str, int]
    signalen: int
    bronfragmenten: int
    instructie: str
    herkomst: str
    ontwikkelingen: tuple[str, ...] | None = None
    voorgesteld: tuple[str, ...] | None = None
    opgave: str | None = None

    def uit(self) -> dict[str, Any]:
        return {"opgave": self.opgave, "blokken": list(self.blokken), "lengte": dict(self.lengte), "signalen": self.signalen,
                "bronfragmenten": self.bronfragmenten}

    def afwijkend(self, standaard: dict[str, Any]) -> dict[str, Any]:
        """Welke knoppen anders stonden dan de kaart, met hun waarde in deze run."""
        anders = {"blokken_uit": [b for b in standaard["blokken"] if b not in self.blokken],
                  "blokken_aan": [b for b in self.blokken if b not in standaard["blokken"]],
                  "lengte": {k: n for k, n in self.lengte.items() if n != standaard["lengte"][k]},
                  "signalen": self.signalen if self.signalen != standaard["signalen"] else None,
                  "bronfragmenten": self.bronfragmenten if self.bronfragmenten != standaard["bronfragmenten"] else None,
                  "instructie": self.herkomst if self.herkomst != "kaart" else None}
        return {k: v for k, v in anders.items() if v not in (None, [], {})}


def standaard(kaart: dict[str, Any]) -> dict[str, Any]:
    """De knoppen zoals de kaart ze zet."""
    opdr = kaart["dieptes"][BRIEFING]
    return {"blokken": list(opdr["blokken"]), "lengte": {s["id"]: s["max"] for s in onderdelen(opdr["uitvoer"])},
            "signalen": opdr["signalen"], "bronfragmenten": opdr["bronfragmenten"], "instructie": opdr["instructie"]}


def _ids(waarde: Any, naam: str) -> tuple[str, ...] | None:
    """De ids die de pagina koos, of geen als zij niets koos. Of ze in de periode meedoen, toetst `gekozen`."""
    if waarde is None:
        return None
    if not isinstance(waarde, list) or len(waarde) > MAX_KEUZE or not all(isinstance(x, str) and x for x in waarde):
        raise ValueError(f"{naam}: stuur een lijst met ids uit het overzicht van de periode.")
    if len(set(waarde)) != len(waarde):
        raise ValueError(f"{naam}: kies iedere regel hoogstens één keer.")
    return tuple(waarde)


def knoppen(kaart: dict[str, Any], payload: Any, vandaag: date) -> Knoppen:
    """De knoppen van de pagina, gecontroleerd tegen de kaart. Een foute waarde is een ValueError, vóór er iets start."""
    if not isinstance(payload, dict) or set(payload) - set(KNOPPEN):
        raise ValueError(f"Stuur alleen {', '.join(KNOPPEN)}; wat ontbreekt komt uit de kaart.")
    std, alle = standaard(kaart), [b["id"] for b in kaart["blokken"]]
    blokken = payload.get("blokken", std["blokken"])
    if not isinstance(blokken, list) or not all(isinstance(b, str) for b in blokken) or set(blokken) - set(alle):
        raise ValueError(f"Kies blokken uit de kaart: {', '.join(alle)}.")
    lengte = payload.get("lengte", {})
    if not isinstance(lengte, dict) or set(lengte) - set(std["lengte"]) or not all(_geheel(n, 0, MAX_LENGTE) for n in lengte.values()):
        raise ValueError(f"Lengte: per onderdeel uit de kaart ({', '.join(std['lengte'])}) een geheel getal van 0 tot en met {MAX_LENGTE}.")
    signalen = payload.get("signalen", std["signalen"])
    if not _geheel(signalen, 1, kaart["max_signalen"]):
        raise ValueError(f"Signalen: een geheel getal van 1 tot en met {kaart['max_signalen']}.")
    fragmenten = payload.get("bronfragmenten", std["bronfragmenten"])
    if not _geheel(fragmenten, 0, MAX_FRAGMENTEN):
        raise ValueError(f"Bronfragmenten: een geheel getal van 0 tot en met {MAX_FRAGMENTEN}.")
    tekst, herkomst = _instructie(payload.get("instructie"), std["instructie"])
    per = periode(payload.get("van"), payload.get("tot"), kaart["selectie"]["periode_dagen"], vandaag)
    opgave = payload.get("opgave")
    if opgave is not None and not (isinstance(opgave, str) and opgave):
        raise ValueError("Opgave: stuur het id van een opgave uit de transitiekaart, of niets voor alle opgaven.")
    return Knoppen(per, tuple(b for b in alle if b in blokken), {**std["lengte"], **lengte}, signalen, fragmenten, tekst, herkomst,
                   _ids(payload.get("ontwikkelingen"), "Ontwikkelingen"), _ids(payload.get("voorgesteld"), "Voorgestelde ontwikkelingen"), opgave)


def met_lengte(uitvoer: dict[str, Any], lengte: dict[str, int]) -> dict[str, Any]:
    """De uitvoer uit de kaart met het maximum aantal zinnen van deze run."""
    def zet(s: dict[str, Any]) -> dict[str, Any]:
        return {**s, "max": lengte[s["id"]]}
    return {**uitvoer, "delen": [{**d, "secties": [zet(s) for s in d["secties"]]} if "secties" in d else zet(d) for d in uitvoer["delen"]]}


def _ontdubbel(blok: dict[str, Any], ref: str, gezien: dict[tuple[str, str], str]) -> dict[str, Any]:
    """Een blok met dezelfde inhoud als bij een eerdere ontwikkeling verwijst daarnaar, zodat de invoer klein blijft."""
    if "inhoud" not in blok:
        return blok
    sleutel = (blok["id"], json.dumps(blok["inhoud"], sort_keys=True, ensure_ascii=False))
    if sleutel in gezien:
        return {**{k: v for k, v in blok.items() if k != "inhoud"}, "zelfde_als": gezien[sleutel]}
    gezien[sleutel] = ref
    return blok


def _onder_signalen(view: dict[str, Any], rij: dict[str, Any], sel: dict[str, Any], cards: dict[str, dict[str, Any]], k: Knoppen) -> list[dict[str, Any]]:
    """De signalen van een voorgestelde ontwikkeling uit de periode: eerst de dragende, dan die uit de regio's van
    `selectie.regio`, dan de nieuwste; oudste eerst getoond."""
    voorrang = {d["signal_card_id"] for d in rij["dragend"]}
    in_periode = sorted((s for s in view.get("signals") or [] if s.get("placement_status") in sel["plaatsing"] and k.periode.bevat(s.get("published_at"))),
                        key=lambda s: (str(s.get("published_at") or ""), s["signal_card_id"]), reverse=True)
    gekozen_signalen = sorted(in_periode, key=lambda s: (s["signal_card_id"] not in voorrang,
                                                         regio_rang(sel, cards.get(s["signal_card_id"]) or {})))[:k.signalen]
    return sorted(gekozen_signalen, key=lambda s: (str(s.get("published_at") or ""), s["signal_card_id"]))


def bouw_briefing(keuze: dict[str, Any], views: dict[str, dict[str, Any]], ks: Kaartenset, kaart: dict[str, Any],
                  cards: dict[str, dict[str, Any]], k: Knoppen, beleid: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
    """De invoer van de briefing over de keuze van de periode (`gekozen`). Code, geen model.

    - Per bekende ontwikkeling haar beweging en het dossier van de periode met de blokken die aan staan, ref O1, O2 enzovoort.
      De dragende signalen uit de keuze gaan eerst. Een blok gelijk aan dat van een eerdere ontwikkeling verwijst ernaar (`zelfde_als`).
    - Per voorgestelde ontwikkeling onder de radar haar veranderingszin, beweging en signalen uit de periode, ref R1, R2 enzovoort,
      met per signaal de gebeurtenissen en bronfragmenten: daaruit komt het concrete feit dat de lezer nog niet wist.
    - De signalen die Jev als beleid herkende (`beleid`), nummer B1, B2 enzovoort.
    - Signaalnummers zijn uniek over de hele invoer (O1-3, R2-1, B1). De verwijzingstabel is voor de code, niet voor het model.
    """
    dossierkaart = {**kaart, "blokken": [b for b in kaart["blokken"] if b["id"] in k.blokken], "max_signalen": k.signalen,
                    "bronfragmenten": k.bronfragmenten}
    signalen: dict[str, Any] = {}
    kaart_refs: dict[str, str] = {}
    gezien: dict[tuple[str, str], str] = {}
    ontwikkelingen = []
    for n, b in enumerate(keuze["bekend"], start=1):
        ref = f"{PER['ontwikkeling'].voorvoegsel}{n}"
        dossier = bouw_dossier(views[b["baseline_id"]], ks, dossierkaart, cards, k.periode,
                               voorrang=frozenset(d["signal_card_id"] for d in b["dragend"]), prefix=ref, los=b["niet_geplaatst"])
        signalen.update(dossier["verwijzingen"]["signalen"])
        kaart_refs.update(dossier["verwijzingen"]["kaart"])
        ontwikkelingen.append({"ref": ref, "baseline_id": b["baseline_id"], "titel": dossier["ontwikkeling"]["titel"],
                               "veranderingszin": dossier["ontwikkeling"]["veranderingszin"], "beweging": b["beweging"],
                               "keuze": {"waarom": b["waarom"], "aantallen": b["aantallen"]},
                               "signalen": dossier["ontwikkeling"]["signalen"],
                               "blokken": [_ontdubbel(blok, ref, gezien) for blok in dossier["blokken"]]})
    onder = []
    for n, v in enumerate(keuze["onder_de_radar"], start=1):
        ref = f"{PER['voorgesteld'].voorvoegsel}{n}"
        view = views[v["baseline_id"]]
        nummers = {f"{ref}-{nr}": s for nr, s in enumerate(_onder_signalen(view, v, kaart["selectie"], cards, k), start=1)}
        signalen.update({nr: _signaal(s, s.get("placement_status")) for nr, s in nummers.items()})
        per_signaal = _per_signaal(feiten(list(nummers.values()), cards, max_gebeurtenissen=None, plaatsing=kaart["selectie"]["plaatsing"])["gebeurtenissen"])
        onder.append({"ref": ref, "baseline_id": v["baseline_id"], "titel": v["titel"], "veranderingszin": view.get("change_sentence"),
                      "beweging": v["beweging"], "keuze": {"waarom": v["waarom"], "aantallen": v["aantallen"]},
                      "signalen": [{"nr": nr, "titel": s.get("title"), "bron": s.get("publisher"), "datum": s.get("published_at"),
                                    "plaatsing": s.get("placement_status"), "regio": regio(cards.get(s["signal_card_id"]) or {})["scope"],
                                    "gebeurtenissen": per_signaal.get(s["signal_card_id"]) or None,
                                    "bronfragmenten": [f["tekst"] for f in select_fragments(cards.get(s["signal_card_id"]) or {}, k.bronfragmenten)[0]] or None}
                                   for nr, s in nummers.items()]})
    beleid_nummers = {f"B{nr}": s for nr, s in enumerate(beleid, start=1)}
    signalen.update({nr: _signaal(s, None) for nr, s in beleid_nummers.items()})
    beleid_in_de_periode = [{"nr": nr, "titel": s.get("title"), "bron": s.get("publisher"), "datum": s.get("published_at"),
                             "regio": (s.get("region") or {}).get("label")} for nr, s in beleid_nummers.items()]
    return {"model_invoer": {"versie": BRIEFING_VERSIE, "kaartversie": ks.transitiekaart.get("kaartversie"), "opdrachtversie": kaart.get("versie"),
                             "periode": k.periode.uit(), "ontwikkelingen": ontwikkelingen, "onder_de_radar": onder,
                             "beleid_in_de_periode": beleid_in_de_periode},
            "verwijzingen": {"signalen": signalen, "kaart": kaart_refs}}


def schema_briefing(uitvoer: dict[str, Any], model_invoer: dict[str, Any]) -> dict[str, Any]:
    """Het schema van het antwoord. Een deel met per is een lijst items; de secties van een deel zonder per staan los."""
    def per(d: dict[str, Any]) -> dict[str, Any]:
        soort = PER[d["per"]]
        sleutel, ids = soort.sleutel, [x[soort.sleutel] for x in model_invoer[soort.lijst]]
        velden = {sleutel: {"type": "string", **({"enum": ids} if ids else {})},
                  **({"kop": {"type": "string", "description": d["item_kop"]}} if d.get("item_kop") else {}),
                  **{s["id"]: _lijst(s) for s in d["secties"]}}
        return {"type": "array", "description": d["beschrijving"], "maxItems": len(ids),
                "items": {"type": "object", "required": list(velden), "properties": velden}}
    velden: dict[str, Any] = {"kop": {"type": "string", "description": uitvoer["kop"]}}
    for d in uitvoer["delen"]:
        if "per" in d:
            velden[d["id"]] = per(d)
        else:
            velden.update({s["id"]: _lijst(s) for s in d.get("secties", [d])})
    return {"schema_version": PROCEDURE_BRIEFING, "type": "object", "required": list(velden), "properties": velden}


def _items(deel: dict[str, Any], ruw: Any, invoer: dict[str, Any], weggelaten: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Eén item per bekende of voorgestelde ontwikkeling uit de invoer, in de volgorde van de invoer. Een item met een onbekende of
    dubbele sleutel valt weg, met al zijn zinnen zichtbaar onder `weggelaten`."""
    soort = PER[deel["per"]]
    sleutel = soort.sleutel
    bekend = {x[sleutel]: x for x in invoer["model_invoer"][soort.lijst]}
    geschreven: dict[str, dict[str, Any]] = {}
    for item in ruw if isinstance(ruw, list) else []:
        if not isinstance(item, dict):
            continue
        waarde = item.get(sleutel)
        if isinstance(waarde, str) and waarde in bekend and waarde not in geschreven:
            geschreven[waarde] = item
            continue
        reden = f"dubbele {sleutel}" if isinstance(waarde, str) and waarde in geschreven else f"onbekende {sleutel}"
        weggelaten.extend({"sectie": f"{deel['id']} {waarde}", "text": str(z.get("text"))[:MAX_ZIN], "refs": z.get("refs"), "reden": reden}
                          for s in deel["secties"] for z in item.get(s["id"]) or [] if isinstance(z, dict))
    uit = []
    for waarde, x in bekend.items():
        item = geschreven.get(waarde) or {}
        kop = item.get("kop")
        uit.append({"id": x["baseline_id"], "ref": x["ref"], "naam": x[soort.naam], "kop": kop.strip()[:MAX_ZIN] if isinstance(kop, str) and kop.strip() else None,
                    "secties": [_sectie(s, item.get(s["id"]), invoer["verwijzingen"], f"{deel['id']} {x['ref']} {s['id']}", weggelaten)
                                for s in deel["secties"]]})
    return uit


def _zinsecties(deel: dict[str, Any]) -> list[dict[str, Any]]:
    if "items" in deel:
        return [s for i in deel["items"] for s in i["secties"]]
    return deel.get("secties", [deel])


def normaliseer_briefing(output: Any, invoer: dict[str, Any], uitvoer: dict[str, Any]) -> dict[str, Any]:
    """Houd per deel, sectie en item de zinnen met bekende verwijzingen. Wat wegvalt, blijft zichtbaar onder `weggelaten`."""
    kop, weggelaten, delen = _kop(output), [], []
    for d in uitvoer["delen"]:
        if "per" in d:
            delen.append({"id": d["id"], "kop": d["kop"], "per": d["per"], "items": _items(d, output.get(d["id"]), invoer, weggelaten)})
        elif "secties" in d:
            delen.append({"id": d["id"], "kop": d["kop"],
                          "secties": [_sectie(s, output.get(s["id"]), invoer["verwijzingen"], s["id"], weggelaten) for s in d["secties"]]})
        else:
            delen.append(_sectie(d, output.get(d["id"]), invoer["verwijzingen"], d["id"], weggelaten))
    _met_bron([s for d in delen for s in _zinsecties(d)])
    return {"kop": kop, "delen": delen, "weggelaten": weggelaten}


def niet_gezien(kaart: dict[str, Any], stil: list[str], beleid_getoetst: bool = True) -> list[str]:
    """Wat de radar in deze briefing niet ziet, voor de lezer. Code, geen model: stille ontwikkelingen, beleid in de
    periode dat Jev niet toetste, en de vaste grenzen uit de kaart."""
    tekst = kaart["dieptes"][BRIEFING]["document"]["niet_gezien"]
    uit = []
    if stil:
        uit.append(tekst["stil"].format(namen=", ".join(stil)))
    if not beleid_getoetst:
        uit.append(tekst["beleid"])
    return uit + list(tekst["vast"])


def _beleid_document(kandidaten: Sequence[dict[str, Any]], getoetst: dict[str, Any] | None, beleid: Sequence[dict[str, Any]],
                     r: dict[str, Any]) -> dict[str, Any]:
    """Hoe Jev het beleid in de periode toetste, voor de verantwoording: alle kandidaten met hun kans en of ze meegingen."""
    kansen = (getoetst or {}).get("kansen") or {}
    mee = {s["signal_card_id"] for s in beleid}
    return {"getoetst": getoetst is not None or not kandidaten, "drempel": r["drempel"], "gehouden": len(mee),
            "kandidaten": [{"signal_card_id": s["signal_card_id"], "titel": s.get("title"), "bron": s.get("publisher"), "datum": s.get("published_at"),
                            "kans": kansen.get(s["signal_card_id"]), "mee": s["signal_card_id"] in mee} for s in kandidaten],
            **({"model": getoetst.get("model"), "kosten_usd": getoetst.get("kosten_usd")} if getoetst else {})}


def _basis_document(blokken: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Wat de ontwikkeling is, letterlijk uit de ontwikkelkaart: object en verandering uit de definitie, de sectie "wat" van de
    beschrijving met peildatum, en de technologie met wat zij in het systeem verandert. De pagina toont dit als eerste onderdeel;
    het taalmodel schrijft het niet. Een blok dat naar een andere ontwikkeling verwijst (zelfde_als) telt niet mee."""
    inhoud = {b["id"]: b["inhoud"] for b in blokken if "inhoud" in b}
    definitie, besch, techniek = inhoud.get("definitie") or {}, inhoud.get("beschrijving") or {}, inhoud.get("technologie") or {}
    wat = next((s["zinnen"] for s in besch.get("secties") or [] if s.get("id") == "wat"), [])
    technologie = [{"naam": t["naam"], "mechanismen": [m["naam"] for m in t.get("mechanismen") or []]} for t in techniek.get("technologie") or []]
    if not (definitie or wat or technologie):
        return None
    return {"object": definitie.get("object"), "verandering": definitie.get("verandering"), "peildatum": besch.get("peildatum"),
            "signalen": besch.get("signalen"), "wat": [z["zin"] for z in wat], "technologie": technologie}


def _duiding_document(view: dict[str, Any], kaart_refs: dict[str, str]) -> dict[str, Any] | None:
    """Wat de ontwikkeling betekent voor de opgave en voor RVO, letterlijk uit de duiding in de ontwikkelkaart. De zinnen krijgen
    dezelfde verwijzingen als de tekst van het model: het signaal (met `nr` het signaal-id, zodat de pagina het nummert en in
    de bronnen zet) en de kaartverwijzing met haar naam. Het taalmodel schrijft deze onderdelen niet."""
    duiding = view.get("duiding") or {}
    signalen = {s["signal_card_id"]: s for s in view.get("signals") or []}
    onderdelen = []
    for o in duiding.get("onderdelen") or []:
        zinnen = [{"text": z["zin"], "refs": [*({"nr": sid, **_signaal(signalen[sid], signalen[sid].get("placement_status"))}
                                                for sid in z.get("signaal_ids") or [] if sid in signalen),
                                              *({"kaart": k, "tekst": kaart_refs.get(k, k)} for k in z.get("kaart") or [])]}
                  for z in o.get("zinnen") or []]
        onderdelen.append({"id": o["id"], "kop": o["kop"], **({"label": o["label"]} if o.get("label") else {}), "zinnen": zinnen})
    if not any(o["zinnen"] for o in onderdelen):
        return None
    return {"geschreven_op": duiding.get("geschreven_op"), "herkomst": duiding.get("herkomst"), "onderdelen": onderdelen}


def document(keuze: dict[str, Any], invoer: dict[str, Any], overzicht: dict[str, Any], kaart: dict[str, Any], k: Knoppen,
             beleid: dict[str, Any], views: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Wat het document van de code nodig heeft, vast bij de run: per bekende en voorgestelde ontwikkeling de cijfers en de dragende signalen,
    de basis en de duiding uit de ontwikkelkaart (`views`), hoe Jev het beleid in de periode toetste (`beleid`, uit `_beleid_document`),
    wat de radar niet ziet, en hoe gekozen is."""
    model = invoer["model_invoer"]
    refs = {o["baseline_id"]: o["ref"] for o in [*model["ontwikkelingen"], *model["onder_de_radar"]]}
    stand = {o["baseline_id"]: _basis_document(o["blokken"]) for o in model["ontwikkelingen"]}
    duiding = {b["baseline_id"]: _duiding_document((views or {}).get(b["baseline_id"]) or {}, invoer["verwijzingen"]["kaart"]) for b in keuze["bekend"]}
    stil = [b["titel"] for b in overzicht["ontwikkelingen"] if b["beweging"] == STIL]
    opgave = next((o for o in overzicht["opgaven"] if o["id"] == overzicht["opgave"]), None)
    return {"periode": k.periode.uit(), "opgave": {"id": opgave["id"], "naam": opgave["naam"]} if opgave else None,
            "ontwikkelingen": [{"id": b["baseline_id"], "ref": refs[b["baseline_id"]], "titel": b["titel"], "beweging": b["beweging"],
                                "richting": b["richting"], "aantallen": b["aantallen"], "nederland": b["nederland"], "voorstel_radar": b["voorstel_radar"],
                                "dragend": b["dragend"], "basis": stand[b["baseline_id"]], "duiding": duiding[b["baseline_id"]]}
                               for b in keuze["bekend"]],
            "voorgesteld": [{"id": v["baseline_id"], "ref": refs[v["baseline_id"]], "titel": v["titel"], "beweging": v["beweging"],
                             "aantallen": v["aantallen"], "nederland": v["nederland"], "voorstel_radar": v["voorstel_radar"]}
                            for v in keuze["onder_de_radar"]],
            "beleid": beleid, "niet_gezien": niet_gezien(kaart, stil, beleid["getoetst"]),
            "keuze": {"door": keuze["door"], "anders": keuze["anders"]}}


class Plan(NamedTuple):
    """Een briefing klaar om te schrijven: de bevroren invoer, de invoer met verwijzingen, de uitvoer van deze run, het
    document van de code, de geschatte omvang van de invoer en de kandidaten voor beleid in de periode, die Jev toetst."""
    frozen: dict[str, Any]
    invoer: dict[str, Any]
    uitvoer: dict[str, Any]
    document: dict[str, Any]
    tokens: int
    beleid: tuple[dict[str, Any], ...] = ()

    @property
    def grens(self) -> int | None:
        grens = self.frozen["model"].get("max_input_tokens")
        return grens if isinstance(grens, int) else None


def opgave_keuzes(ks: Kaartenset) -> list[dict[str, Any]]:
    """De opgaven waaronder een deelopgave hangt, in kaartvolgorde. Alleen die kan een ontwikkeling als hoofdopgave hebben."""
    namen = ks.opgaven()
    ids = dict.fromkeys(d["opgave"] for d in deelopgaven(ks) if d.get("opgave"))
    return [{"id": i, "naam": (namen.get(i) or {}).get("naam") or i} for i in ids]


def hoofdopgave(view: dict[str, Any], onder: dict[str, str]) -> str | None:
    """De opgave van de hoofdopgave: de eerste geraakte deelopgave (`opgaven`, hoofdopgave eerst) met `onder` uit de transitiekaart.
    Zonder opgaven geldt de deelopgave van de kern, of van het voorstel voor de kern: zo heeft ook een voorgestelde
    ontwikkeling waarvoor Jev de opgaven nog niet bepaalde een opgave."""
    deel = next((o.get("deelopgave") for o in view.get("opgaven") or []), None) \
        or (view.get("kern") or view.get("kern_voorstel") or {}).get("deelopgave")
    return onder.get(deel)


class Stand(NamedTuple):
    """Wat de radar van de periode weet: het overzicht met de keuze, de bekende en voorgestelde ontwikkelingen per id, de
    signaalkaarten en de kandidaten voor beleid in de periode."""
    overzicht: dict[str, Any]
    views: dict[str, dict[str, Any]]
    cards: dict[str, dict[str, Any]]
    beleid: list[dict[str, Any]]


def _getal(n: int) -> str:
    return f"{n:,}".replace(",", ".")


# ---------------------------------------------------------------------- dienst
class BriefingLab:
    def __init__(self, store: Any, followed: Any, transport: Any = None, fallback_profile: Any = None, *, require_managed: bool = False):
        self.store = store
        self.followed = followed
        self.transport = transport
        self.fallback_profile = fallback_profile
        self.require_managed = require_managed

    def _dossier(self, baseline_id: str, kaart: dict[str, Any], per: Periode | None) -> dict[str, Any]:
        """Het dossier van één ontwikkeling. Met een periode ook haar signalen zonder plaatsing, zoals het overzicht ze telt."""
        view = self.followed._view(baseline_id)
        rijen = self._stand(kaart, per).overzicht["ontwikkelingen"] if per else []
        los = next((b["niet_geplaatst"] for b in rijen if b["baseline_id"] == baseline_id), [])
        ids = [s["signal_card_id"] for s in [*(s for s in view.get("signals") or [] if s.get("placement_status") in _plaatsing(kaart, per)), *los]]
        return bouw_dossier(view, huidige_kaartenset(), kaart, self.store.cards_by_id(ids), per, los=los)

    def _stand(self, kaart: dict[str, Any], per: Periode, opgave: str | None = None) -> Stand:
        """De stand van de periode, met `opgave` alleen voor de ontwikkelingen met die opgave als hoofdopgave. De signaalkaarten
        zijn die van de signalen van de ontwikkelingen en van de signalen zonder plaatsing, ook de oudere: zonder hen lijkt
        ieder kenmerk uit de periode nieuw. Een opgave buiten `opgave_keuzes` is een ValueError."""
        sel, r = kaart["selectie"], briefing_beleid.regels(kaart)
        ks = huidige_kaartenset()
        keuzes = opgave_keuzes(ks)
        if opgave is not None and opgave not in {o["id"] for o in keuzes}:
            raise ValueError(f"Kies een opgave uit de transitiekaart: {', '.join(o['id'] for o in keuzes)}.")
        ontwikkelingen = self.followed.overview()
        followed, voorgesteld = ontwikkelingen["followed"], ontwikkelingen["proposals"]
        rijen = self.followed.placements._relevant_rows()
        los = niet_geplaatst(followed, rijen, sel, per)
        regelgevend = briefing_beleid.regelgevend(rijen, per, r)
        geplaatst = {s["signal_card_id"] for v in [*followed, *voorgesteld] for s in v.get("signals") or [] if s.get("placement_status") in sel["plaatsing"]}
        alle = sorted(geplaatst | {s["signal_card_id"] for rij in los.values() for s in rij})
        paren = self.store.signal_card_relations(sorted({*alle, *(s["signal_card_id"] for s in regelgevend)}))["pairs"]
        cards = self.store.cards_by_id(alle)
        onder = {d["id"]: d["opgave"] for d in deelopgaven(ks)}
        hoofd = {v["baseline_id"]: hoofdopgave(v, onder) for v in [*followed, *voorgesteld]}
        overzicht = kies_overzicht(followed, voorgesteld, sel, per, cards=cards, paren=paren, los=los, hoofd=hoofd, opgave=opgave)
        per_opgave = overzicht.pop("per_opgave")
        overzicht["opgaven"] = [{**o, **per_opgave.get(o["id"], {"bekend": 0, "onder_de_radar": 0})} for o in keuzes]
        return Stand(overzicht, {v["baseline_id"]: v for v in [*followed, *voorgesteld]}, cards, briefing_beleid.kandidaten(regelgevend, sel, r, paren))

    def overzicht(self, van: Any = None, tot: Any = None, opgave: str | None = None) -> dict[str, Any]:
        """Alle bekende en voorgestelde ontwikkelingen van de periode met het voorstel van de radar, standaard de laatste
        `periode_dagen` dagen tot vandaag; met `opgave` alleen die met deze opgave als hoofdopgave. Geen modelaanroep."""
        kaart = opdracht()
        stand = self._stand(kaart, periode(van, tot, kaart["selectie"]["periode_dagen"], date.today()), opgave)
        return {"status": "ready", **stand.overzicht, "beleid": {"kandidaten": len(stand.beleid)}, "model_calls": 0}

    def bijlage(self, van: Any = None, tot: Any = None, opgave: str | None = None) -> dict[str, Any]:
        """De bijlage onder de radar: Nederlandse innovaties voor de opgave, standaard de laatste `periode_dagen` dagen tot
        vandaag; zonder `opgave` voor alle opgaven. Geen modelaanroep."""
        kaart = opdracht()
        sel, p = kaart["selectie"], bijlage_profiel(kaart)
        per = periode(van, tot, sel["periode_dagen"], date.today())
        ks = huidige_kaartenset()
        opgaven = {o["id"]: o["naam"] for o in opgave_keuzes(ks)}
        if opgave is not None and opgave not in opgaven:
            raise ValueError(f"Kies een opgave uit de transitiekaart: {', '.join(opgaven)}.")
        ontwikkelingen = self.followed.overview()
        deel = {d["id"]: {"naam": d.get("naam") or d["id"], "opgave": d["opgave"], "betekenis": d.get("betekenis")} for d in deelopgaven(ks)}
        onder = {i: d["opgave"] for i, d in deel.items()}
        dekking: dict[str, set[str]] = {}
        for v in ontwikkelingen["followed"]:
            tech = innovatie.technologieen((innovatie.van_view(v) or {}).get("ids") or [])
            dekking.setdefault(hoofdopgave(v, onder), set()).update(tech)
        geplaatst: dict[str, list[dict[str, Any]]] = {}
        for v in [*ontwikkelingen["followed"], *ontwikkelingen["proposals"]]:
            ids = [s["signal_card_id"] for s in v.get("signals") or [] if s.get("placement_status") in sel["plaatsing"]]
            for i in ids:
                geplaatst.setdefault(i, []).append({"titel": v.get("title") or v["baseline_id"], "signalen": ids})
        alle = self.followed.placements._relevant_rows()
        teksten = {r["signal_card_id"]: (str(r.get("published_at") or "")[:10], f"{r.get('title') or ''} {r.get('summary') or ''}".casefold())
                   for r in alle}
        rijen = briefing_bijlage.kandidaten(alle, per)
        radar = briefing_bijlage.Radar(rijen, self.store.cards_by_id([r["signal_card_id"] for r in rijen]), dekking, geplaatst, teksten,
                                       lens_trefwoorden(ks), deel, opgaven, technologie_namen(ks))
        return {"status": "ready", **briefing_bijlage.kies_bijlage(radar, p, per, opgave), "model_calls": 0}

    def dossier(self, baseline_id: str, van: Any = None, tot: Any = None) -> dict[str, Any]:
        """Het dossier en de opdracht uit de kaart, met of zonder periode. Geen modelaanroep."""
        kaart = opdracht()
        return {"status": "ready", "dossier": self._dossier(baseline_id, kaart, _periode(kaart, van, tot)), "versie": kaart.get("versie"),
                "dieptes": {naam: {"instructie": d["instructie"], "taak": d["taak"], "secties": d["uitvoer"]["secties"]}
                            for naam, d in per_ontwikkeling(kaart).items()},
                "model_calls": 0}

    def check(self, instructie: Any, naam: Any, van: Any = None, tot: Any = None) -> None:
        kaart = opdracht()
        _instructie(instructie, diepte(kaart, naam)[1]["instructie"])
        _periode(kaart, van, tot)

    def _run(self, frozen: dict[str, Any], normalise: Callable[[Any], Any]) -> dict[str, Any]:
        run_id = str(uuid4())
        self.store.start_ai_run(RUN_TABLE, run_id, frozen)
        uitvoer, usage, cost = run_recorded(self.store, RUN_TABLE, run_id, self.transport, frozen, normalise)
        return {"status": "succeeded", "run_id": run_id, "uitvoer": uitvoer, "usage": usage,
                "cost_eur": str(cost) if cost is not None else None, "model_calls": 1}

    def schrijf(self, baseline_id: str, instructie: Any = None, naam: Any = None, van: Any = None, tot: Any = None) -> dict[str, Any]:
        """Eén vastgelegde modelaanroep over het dossier, op de gekozen diepte en periode, met de instructie uit de kaart of van de pagina."""
        kaart = opdracht()
        naam, opdr = diepte(kaart, naam)
        tekst, herkomst = _instructie(instructie, opdr["instructie"])
        per = _periode(kaart, van, tot)
        dossier = self._dossier(baseline_id, kaart, per)
        profile = resolve_profile(self.store, self.fallback_profile, require_managed=self.require_managed)
        frozen = build_frozen(profile, procedure_key=PROCEDURE, instructions=tekst, task=opdr["taak"], schema=schema(opdr),
                              model_input=model_invoer(dossier))
        frozen["opdracht"] = {"herkomst": herkomst, "versie": kaart.get("versie"), "diepte": naam, "periode": per.uit() if per else None}
        return self._run(frozen, lambda parsed: normaliseer(parsed, dossier, opdr))

    def runs(self, baseline_id: str) -> dict[str, Any]:
        return {"status": "ready", "runs": self.store.list_ai_runs(RUN_TABLE, PROCEDURE, baseline_id), "model_calls": 0}

    def briefing_kaart(self) -> dict[str, Any]:
        """De pagina, het document en de knoppen zoals de kaart ze zet, met hun grenzen en uitleg, en de eerdere briefings,
        ook die van een eerdere procedure. Geen modelaanroep."""
        kaart = opdracht()
        opdr = kaart["dieptes"][BRIEFING]
        lengte = [{"id": s["id"], "kop": s["kop"], **({"deel": d["kop"]} if "secties" in d else {})}
                  for d in opdr["uitvoer"]["delen"] for s in d.get("secties", [d])]
        runs = sorted((r for p in (PROCEDURE_BRIEFING, *EERDERE_BRIEFINGS) for r in self.store.list_ai_runs(RUN_TABLE, p, None)),
                      key=lambda r: str(r["created_at"]), reverse=True)
        return {"status": "ready", "versie": kaart.get("versie"), "standaard": standaard(kaart),
                "blokken": [{"id": b["id"], "kop": b["kop"]} for b in kaart["blokken"]], "lengte": lengte,
                "grenzen": {"lengte": MAX_LENGTE, "signalen": kaart["max_signalen"], "bronfragmenten": MAX_FRAGMENTEN,
                            "instructie": MAX_INSTRUCTIE, **kaart["selectie"]["grenzen"]},
                "delen": [{"id": d["id"], "kop": d["kop"], "per": d.get("per")} for d in opdr["uitvoer"]["delen"]],
                "uitleg": opdr["knoppen"], "pagina": opdr["pagina"], "document": opdr["document"], "beweging": kaart["selectie"]["beweging"],
                "bijlage": {k: bijlage_profiel(kaart)[k] for k in BIJLAGE_PAGINA}, "runs": runs[:20], "model_calls": 0}

    def _plan(self, payload: Any, getoetst: dict[str, Any] | None = None) -> Plan:
        """Het plan van de briefing. `getoetst` is de Jev-toets van het beleid in de periode (`briefing_beleid.toets`);
        zonder toets komt er geen beleid in de invoer."""
        kaart = opdracht()
        opdr, r = kaart["dieptes"][BRIEFING], briefing_beleid.regels(kaart)
        k = knoppen(kaart, payload, date.today())
        uitvoer = met_lengte(opdr["uitvoer"], k.lengte)
        stand = self._stand(kaart, k.periode, k.opgave)
        keuze = gekozen(stand.overzicht, k.ontwikkelingen, k.voorgesteld)
        beleid = briefing_beleid.gehouden(stand.beleid, getoetst["kansen"], r) if getoetst else []
        invoer = bouw_briefing(keuze, stand.views, huidige_kaartenset(), kaart, stand.cards, k, beleid)
        profile = resolve_profile(self.store, self.fallback_profile, require_managed=self.require_managed)
        frozen = build_frozen(profile, procedure_key=PROCEDURE_BRIEFING, instructions=k.instructie, task=opdr["taak"],
                              schema=schema_briefing(uitvoer, invoer["model_invoer"]), model_input=invoer["model_invoer"])
        frozen["writing_rules"], frozen["writing_rules_version"] = opdr["stijl"], f"{kaart['kaart']}-{kaart.get('versie')}"
        frozen["opdracht"] = {"herkomst": k.herkomst, "versie": kaart.get("versie"), "diepte": BRIEFING, "periode": k.periode.uit(),
                              "knoppen": k.uit(), "afwijkend": k.afwijkend(standaard(kaart)),
                              "keuze": {"ontwikkelingen": [b["baseline_id"] for b in keuze["bekend"]],
                                        "voorgesteld": [v["baseline_id"] for v in keuze["onder_de_radar"]],
                                        "door": keuze["door"], "anders": keuze["anders"]},
                              "beleid": getoetst}
        return Plan(frozen, invoer, uitvoer, document(keuze, invoer, stand.overzicht, kaart, k, _beleid_document(stand.beleid, getoetst, beleid, r), stand.views),
                    estimated_input_tokens(self.transport, frozen), tuple(stand.beleid))

    def schatting(self, payload: Any) -> dict[str, Any]:
        """Hoe groot de invoer van deze briefing wordt, met deze keuze en knoppen. Geen modelaanroep."""
        plan = self._plan(payload)
        return {"status": "ready", "invoer_tokens": plan.tokens, "grens": plan.grens, "model_calls": 0}

    def plan(self, payload: Any, getoetst: dict[str, Any] | None = None) -> Plan:
        """De briefing met keuze, knoppen en omvang gecontroleerd, vóór er een taak start. Een fout is een ValueError."""
        plan = self._plan(payload, getoetst)
        if plan.grens is not None and plan.tokens > plan.grens:
            tekst = opdracht()["dieptes"][BRIEFING]["pagina"]["keuze"]["te_groot"]
            raise ValueError(tekst.format(tokens=_getal(plan.tokens), grens=_getal(plan.grens)))
        return plan

    def maak(self, payload: Any, plan: Plan, progress: Callable[[int, int], None] = lambda done, total: None) -> dict[str, Any]:
        """Knop "Maak summary": eerst Jev voor de gekozen ontwikkelingen, alleen waar een antwoord ontbreekt of veroudert;
        dan één Jev-aanroep over het beleid in de periode; dan één modelaanroep. De code bouwt het plan opnieuw, zodat de
        invoer de nieuwe antwoorden en het getoetste beleid leest. Zonder Jev of zonder kandidaten is het beleid niet getoetst."""
        progress(1, 4)
        voorbereid = self.followed.bereid_voor(plan.frozen["opdracht"]["keuze"]["ontwikkelingen"])
        progress(2, 4)
        transport = self.followed.jev_transport
        getoetst = briefing_beleid.toets(transport, self.store, list(plan.beleid)) if transport is not None and plan.beleid else None
        if voorbereid["model_calls"] or getoetst:
            plan = self.plan(payload, getoetst)
        beleid = {"model_calls": int(getoetst is not None), "gehouden": plan.document["beleid"]["gehouden"]}
        return {**self.briefing(plan, lambda done, total: progress(done + 2, total + 2)), "voorbereid": voorbereid, "beleid": beleid}

    def briefing(self, plan: Plan, progress: Callable[[int, int], None] = lambda done, total: None) -> dict[str, Any]:
        """Eén vastgelegde modelaanroep over de gekozen bekende en voorgestelde ontwikkelingen. Het resultaat draagt het document van de code."""
        progress(1, 2)
        uit = self._run(plan.frozen, lambda parsed: {**normaliseer_briefing(parsed, plan.invoer, plan.uitvoer), "overzicht": plan.document})
        progress(2, 2)
        return uit
