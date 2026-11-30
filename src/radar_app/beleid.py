"""Pagina Beleid: per knelpunt uit de knelpuntenkaart één dossier met de keten probleem, plan, regel en markt, het oordeel en wat nieuw is.

Alle tekst, rollen, standen, oordelen en woorden staan in de kaart beleidsankers (blok `beleidspagina`).

Gegevens:
- Kernpunt: {ref, anker, kort, document, kop, passage, pagina, bron_url, opgaven, let_op, rol_kaart, rol, regel, indeling}.
  ref = "{anker}-{plaats}", zoals `beleid_jev.kernpunten`. rol_kaart is regel bij een kernpunt met regel, anders de rol van het kernpunt
  of van het anker. rol is de rol van de mens als die afwijkt, anders rol_kaart. regel.stand is van_kracht vanaf geldt_vanaf.
- Indeling: versies in beleid_indeling {kernpunt, kop, version_number, keuze_uit, knelpunt of None, rol of None, schuurt, herkomst, kansen}.
  Geldend (`geldend`): per kernpunt de nieuwste mens-versie, anders de nieuwste jev-versie. Alleen versies met keuze_uit knelpunt en
  de kop van de kaart tellen.
- Ontwikkeling (markt): een gevolgde ontwikkeling met haar dossier: de knelpunten van "Waar het stokt" en het oordeel "Zet het door?".
- Dossier (`dossiers`): {id, naam, omschrijving, opgaven, stappen: {probleem, plan, regel: [kernpunt]}, markt: [{ontwikkeling, titel,
  koppeling, oordeel}], let_op: [{ref, tekst}], oordeel}. Ieder knelpunt met minstens één kernpunt buiten richting is een dossier.
- Nieuw (`nieuw`): {datum, soort, label, tekst, detail, bron, url, dossiers, signal_card_id}: standen en geplande stappen uit de kaart,
  en de beleidssignalen van de laatste `nieuw_dagen` dagen.
- Overzicht (GET /api/research/beleid, geen modelaanroep): {kaartversie, peildatum, review_status, pagina, knelpunten, markt_oordelen,
  opgaven, nieuw, dossiers, richting, zonder_knelpunt, te_delen, jev, model_calls: 0}.

Rollen: Jev kiest alleen het knelpunt (`deel_in`, één aanroep voor alle kernpunten zonder geldende indeling). Code neemt het knelpunt over
vanaf de drempel uit de kaart. De mens bevestigt, kiest een ander knelpunt of een andere rol, of zet schuurt (`Beleid.oordeel`).
Code kiest het oordeel per dossier met de tabel in de kaart (`oordeel_regels`).
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Callable, Iterable

from .kaart_context import huidige_kaartenset
from .kaartenset import BELEID_VAN_KRACHT, Kaartenset
from .ontwikkelingen.jev import read_choice, vraag_jev
from .storage_core import StorageValidationError

BELEIDSCATEGORIE = "beleid"
MAX_BELEIDSSIGNALEN = 15
AANGENOMEN = "aangenomen"
KETEN = ("probleem", "plan", "regel")
RICHTING = "richting"
EIGEN_ROLLEN = {"probleem", "plan", RICHTING}


def regelstand(regel: dict[str, Any], vandaag: date) -> str:
    """De stand van een regel op `vandaag`. Een aangenomen regel is van kracht vanaf `geldt_vanaf`, of direct als die datum leeg is."""
    vanaf = regel.get("geldt_vanaf")
    if regel["stand"] == AANGENOMEN and (not vanaf or date.fromisoformat(str(vanaf)) <= vandaag):
        return BELEID_VAN_KRACHT
    return regel["stand"]


def _tekst(waarde: Any) -> str | None:
    return None if waarde is None else str(waarde)


def _regel(regel: dict[str, Any], vandaag: date) -> dict[str, Any]:
    stap = regel.get("volgende_stap")
    return {"stand": regelstand(regel, vandaag), "stand_kaart": regel["stand"],
            **{k: _tekst(regel.get(k)) for k in ("stand_datum", "geldt_vanaf", "procedure", "handeling", "bron")},
            "volgende_stap": {"datum": _tekst(stap.get("datum")), "wat": stap.get("wat")} if stap else None}


def kernpunten(ankers: dict[str, Any], vandaag: date) -> list[dict[str, Any]]:
    """Alle kernpunten in de volgorde van de kaart, met hun rol uit de kaart en de stand van hun regel."""
    return [{"ref": f"{anker['id']}-{index}", "anker": anker["id"], "kort": anker.get("kort"), "document": anker.get("titel"),
             "kop": punt.get("kop"), "passage": punt.get("passage"), "pagina": punt.get("pagina"),
             "bron_url": punt.get("bron_url") or anker.get("url"), "opgaven": punt.get("opgaven") or [], "let_op": punt.get("let_op"),
             "rol_kaart": "regel" if punt.get("regel") else punt.get("rol") or anker["rol"],
             "regel": _regel(punt["regel"], vandaag) if punt.get("regel") else None}
            for anker in ankers.get("ankers") or [] for index, punt in enumerate(anker.get("kernpunten") or [], start=1)]


def geldend(versies: Iterable[dict[str, Any]], koppen: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Per kernpunt de geldende versie: de nieuwste van de mens, anders de nieuwste van Jev. Alleen een keuze uit de knelpunten telt,
    met de kop uit `koppen`."""
    uit: dict[str, dict[str, Any]] = {}
    for versie in sorted(versies, key=lambda v: v["version_number"]):
        if versie["keuze_uit"] != "knelpunt" or koppen.get(versie["kernpunt"]) != versie["kop"]:
            continue
        vorige = uit.get(versie["kernpunt"])
        if vorige is None or versie["herkomst"] == "mens" or vorige["herkomst"] == "jev":
            uit[versie["kernpunt"]] = versie
    return uit


def _indeling(versie: dict[str, Any] | None, knelpunten: dict[str, Any]) -> dict[str, Any] | None:
    if versie is None:
        return None
    return {"knelpunt": versie["knelpunt"] if versie["knelpunt"] in knelpunten else None, "rol": versie["rol"], "schuurt": bool(versie["schuurt"]),
            "herkomst": versie["herkomst"], "kansen": versie.get("kansen") or {}, "version_number": versie["version_number"],
            "created_at": versie.get("created_at")}


def ingedeeld(ks: Kaartenset, indelingen: Iterable[dict[str, Any]], vandaag: date) -> list[dict[str, Any]]:
    """De kernpunten met hun geldende indeling. De rol van de mens gaat voor de rol uit de kaart."""
    punten = kernpunten(ks.beleidsankers, vandaag)
    huidig = geldend(indelingen, {p["ref"]: p["kop"] for p in punten})
    knelpunten = ks.knelpunten()
    for punt in punten:
        punt["indeling"] = _indeling(huidig.get(punt["ref"]), knelpunten)
        punt["rol"] = (punt["indeling"] or {}).get("rol") or punt["rol_kaart"]
    return punten


def markt(ontwikkelingen: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Per knelpunt de gevolgde ontwikkelingen die het noemen bij "Waar het stokt", met hun oordeel "Zet het door?". Gekoppeld eerst."""
    uit: dict[str, list[dict[str, Any]]] = {}
    for o in ontwikkelingen:
        if o.get("demo"):
            continue
        dossier = o["dossier"]
        for kp in dossier["stokt"]["knelpunten"]:
            uit.setdefault(kp["id"], []).append({"ontwikkeling": o["baseline_id"], "titel": o.get("title"), "koppeling": kp["status"],
                                                 "oordeel": dossier["beweging"]["oordeel"]})
    return {kp: sorted(rijen, key=lambda r: r["koppeling"] != "gekoppeld") for kp, rijen in uit.items()}


def oordeel(feiten: dict[str, set[Any]], regels: list[dict[str, Any]]) -> str:
    """De eerste regel uit de kaart waarvan iedere voorwaarde past: minstens één van de genoemde waarden staat in `feiten`."""
    def past(waarde: Any, sleutel: str) -> bool:
        return bool(feiten[sleutel] & set(waarde if isinstance(waarde, list) else [waarde]))
    return next(r["oordeel"] for r in regels if all(past(w, s) for s, w in (r.get("als") or {}).items()))


def dossiers(ks: Kaartenset, punten: list[dict[str, Any]], ontwikkelingen: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Eén dossier per knelpunt met minstens één kernpunt buiten richting. Volgorde: de oordelen uit de kaart, dan de knelpuntenkaart."""
    pagina = ks.beleidsankers["beleidspagina"]
    per_markt = markt(ontwikkelingen)
    volgorde = list(ks.opgaven())
    uit = []
    for kp in ks.knelpunten().values():
        eigen = [p for p in punten if (p["indeling"] or {}).get("knelpunt") == kp["id"] and p["rol"] != RICHTING]
        if not eigen:
            continue
        rijen = per_markt.get(kp["id"], [])
        feiten = {"schuurt": {True} if any(p["indeling"]["herkomst"] == "mens" and p["indeling"]["schuurt"] for p in eigen) else set(),
                  "regel": {p["regel"]["stand"] for p in eigen if p["rol"] == "regel" and p["regel"]},
                  "markt": {r["oordeel"] for r in rijen}, "rol": {p["rol"] for p in eigen}}
        uit.append({"id": kp["id"], "naam": kp["naam"], "omschrijving": kp.get("omschrijving"),
                    "opgaven": sorted({o for p in eigen for o in p["opgaven"]}, key=volgorde.index),
                    "stappen": {stap: [p for p in eigen if p["rol"] == stap] for stap in KETEN}, "markt": rijen,
                    "let_op": [{"ref": p["ref"], "tekst": p["let_op"]} for stap in KETEN for p in eigen if p["rol"] == stap and p["let_op"]],
                    "oordeel": oordeel(feiten, pagina["oordeel_regels"])})
    rang = {o["id"]: i for i, o in enumerate(pagina["oordelen"])}
    return sorted(uit, key=lambda d: rang[d["oordeel"]])


def samenvatting(dossier: dict[str, Any]) -> dict[str, Any]:
    """Het dossier zoals de ontwikkelkaart het toont: oordeel, het aantal problemen en plannen, en de regels met hun stand."""
    stappen = dossier["stappen"]
    return {"id": dossier["id"], "oordeel": dossier["oordeel"], "probleem": len(stappen["probleem"]), "plan": len(stappen["plan"]),
            "regels": [{"ref": p["ref"], "kop": p["kop"], "stand": p["regel"]["stand"] if p["regel"] else None} for p in stappen["regel"]]}


def _datum(row: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(row.get("published_at") or row.get("arrived_at") or "")[:10])
    except ValueError:
        return None


def in_venster(rows: Iterable[dict[str, Any]], vandaag: date, dagen: int) -> list[dict[str, Any]]:
    """Signalen van de laatste `dagen` dagen, op publicatiedatum en anders op binnenkomst."""
    van = vandaag - timedelta(days=dagen)
    return [row for row in rows if (d := _datum(row)) is not None and d >= van]


def soort_signaal(titel: str | None, kaart_signaal: dict[str, Any]) -> tuple[str | None, str]:
    """De soort van een beleidssignaal: de eerste soort uit de kaart met een woord in de titel. Anders geen soort."""
    laag = str(titel or "").lower()
    soort = next((s for s in kaart_signaal["soorten"] if any(w.lower() in laag for w in s["woorden"])), None)
    return (soort["id"], soort["label"]) if soort else (None, kaart_signaal["anders"])


def _koppel_signaal(row: dict[str, Any], state: dict[str, Any], ks: Kaartenset, lijst: list[dict[str, Any]]) -> list[str]:
    """De dossiers van een beleidssignaal. Een procedure- of handelingsnummer van een regel in de tekst wint. Anders de regel van
    "Waar het stokt": de transitie van het knelpunt noemt een deelopgave van het signaal of een mechanisme van zijn technologie."""
    tekst = f"{row.get('title') or ''} {row.get('summary') or ''}"
    genoemd = [d["id"] for d in lijst if any(_nummer(p["regel"]) & set(re.findall(r"\d{4}/\d{3,4}", tekst)) for p in d["stappen"]["regel"] if p["regel"])]
    if genoemd:
        return genoemd
    bm = {b for lens in ks.lenzen.values() for t in lens.get("technologieen") or []
          if t["id"] in set((state.get("poort") or {}).get("innovaties") or []) for b in t.get("bm") or []}
    gezocht = bm | set(state.get("matched_ids") or [])
    knelpunten = ks.knelpunten()
    return [d["id"] for d in lijst if gezocht & set(knelpunten[d["id"]].get("transitie") or [])]


def _nummer(regel: dict[str, Any]) -> set[str]:
    """Het jaar en volgnummer van de procedure en de handeling, zoals 2025/0406 en 2026/1507."""
    return set(re.findall(r"\d{4}/\d{3,4}", f"{regel.get('procedure') or ''} {regel.get('handeling') or ''}"))


def nieuw(ks: Kaartenset, punten: list[dict[str, Any]], lijst: list[dict[str, Any]], rows: list[dict[str, Any]],
          states: dict[str, dict[str, Any]], vandaag: date) -> list[dict[str, Any]]:
    """Wat in `nieuw_dagen` dagen veranderde of gepland staat, oudste eerst. Uit de kaart: een nieuwe stand (stand_datum), een regel die
    van kracht werd (geldt_vanaf) en een geplande stap (volgende_stap, vanaf het begin van het venster). Uit de radar: beleidssignalen."""
    pagina = ks.beleidsankers["beleidspagina"]
    van = vandaag - timedelta(days=pagina["nieuw_dagen"])
    standen, woorden = pagina["regelstanden"], pagina["woorden"]
    uit = []

    def kaartitem(punt: dict[str, Any], datum: str | None, soort: str, label: str, detail: str | None, tot: date | None) -> None:
        if datum and van <= date.fromisoformat(datum) and (tot is None or date.fromisoformat(datum) <= tot):
            knelpunt = (punt["indeling"] or {}).get("knelpunt")
            uit.append({"datum": datum, "soort": soort, "label": label, "tekst": punt["kop"], "detail": detail,
                        "bron": punt["regel"]["procedure"] or punt["regel"]["handeling"], "url": punt["regel"]["bron"],
                        "dossiers": [knelpunt] if any(d["id"] == knelpunt for d in lijst) else [], "signal_card_id": None})

    for punt in punten:
        regel = punt["regel"]
        if not regel:
            continue
        kaartitem(punt, regel["stand_datum"], regel["stand_kaart"], standen[regel["stand_kaart"]], None, vandaag)
        if regel["stand"] == BELEID_VAN_KRACHT and regel["geldt_vanaf"]:
            kaartitem(punt, regel["geldt_vanaf"], BELEID_VAN_KRACHT, standen[BELEID_VAN_KRACHT], None, vandaag)
        if regel["volgende_stap"]:
            kaartitem(punt, regel["volgende_stap"]["datum"], "gepland", woorden["gepland"], regel["volgende_stap"]["wat"], None)
    signalen = sorted((row for row in in_venster(rows, vandaag, pagina["nieuw_dagen"]) if row.get("category") == BELEIDSCATEGORIE),
                      key=_datum, reverse=True)[:MAX_BELEIDSSIGNALEN]
    for row in signalen:
        soort, label = soort_signaal(row.get("title"), pagina["beleidssignaal"])
        uit.append({"datum": _datum(row).isoformat(), "soort": soort, "label": label, "tekst": row.get("title"), "detail": None,
                    "bron": row.get("publisher"), "url": row.get("url"), "signal_card_id": row["signal_card_id"],
                    "dossiers": _koppel_signaal(row, states.get(row["signal_card_id"]) or {}, ks, lijst)})
    return sorted(uit, key=lambda item: item["datum"])


def overzicht(ks: Kaartenset, indelingen: Iterable[dict[str, Any]], ontwikkelingen: list[dict[str, Any]], rows: list[dict[str, Any]],
              states: dict[str, dict[str, Any]], vandaag: date) -> dict[str, Any]:
    """De pagina Beleid. Zie de moduletekst voor de vorm."""
    ankers = ks.beleidsankers
    pagina = ankers["beleidspagina"]
    punten = ingedeeld(ks, indelingen, vandaag)
    lijst = dossiers(ks, punten, ontwikkelingen)
    in_dossier = {p["ref"] for d in lijst for stap in d["stappen"].values() for p in stap}
    richting = [p for p in punten if p["rol"] == RICHTING]
    opgaven = ks.opgaven()
    getoond = {o for d in lijst for o in d["opgaven"]} | {o for p in richting for o in p["opgaven"]}
    return {"kaartversie": ankers.get("versie"), "peildatum": _tekst(ankers.get("peildatum")), "review_status": ankers.get("review_status"),
            "pagina": {k: pagina[k] for k in ("nieuw_dagen", "max_per_stap", "rollen", "markt", "regelstanden", "oordelen", "woorden")},
            "knelpunten": [{"id": kp["id"], "naam": kp["naam"]} for kp in ks.knelpunten().values()],
            "markt_oordelen": {o: v["naam"] for o, v in ks.ontwikkelkaart["beweging"]["oordelen"].items()},
            "opgaven": [{"id": o, "naam": opgaven[o].get("naam")} for o in opgaven if o in getoond],
            "nieuw": nieuw(ks, punten, lijst, rows, states, vandaag), "dossiers": lijst, "richting": richting,
            "zonder_knelpunt": [p for p in punten if p["rol"] != RICHTING and p["ref"] not in in_dossier],
            "te_delen": len(open_kernpunten(punten)), "model_calls": 0}


def open_kernpunten(punten: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """De kernpunten die Jev indeelt: zonder geldende indeling en niet met rol richting volgens de kaart."""
    return [p for p in punten if p["indeling"] is None and p["rol_kaart"] != RICHTING]


def indeling_state(punten: list[dict[str, Any]], ks: Kaartenset) -> dict[str, Any]:
    """Wat Jev ziet: de kernpunten met letterlijke passage en de knelpunten uit de knelpuntenkaart."""
    return {"kernpunten": [{k: p[k] for k in ("ref", "document", "kop", "passage")} for p in punten],
            "knelpunten": [{k: kp.get(k) for k in ("id", "naam", "omschrijving")} for kp in ks.knelpunten().values()]}


def indeling_vragen(punten: list[dict[str, Any]], ks: Kaartenset) -> dict[str, Any]:
    """Per kernpunt één keuze uit de knelpunten of geen. Vraag, noot en de keuze geen uit de kaart (`beleidspagina.indeling`)."""
    tekst = ks.beleidsankers["beleidspagina"]["indeling"]
    criteria = {**{kp["id"]: f"{kp['naam']}: {kp.get('omschrijving')}" for kp in ks.knelpunten().values()}, tekst["geen"]["id"]: tekst["geen"]["tekst"]}
    return {f"knelpunt_{p['ref']}": {"type": "choice", "criteria": criteria,
                                     "instructions": f"{tekst['vraag'].format(document=p['document'], kop=p['kop'], passage=p['passage'])} {tekst['data_noot']}"}
            for p in punten}


def lees_indeling(answers: dict[str, Any], refs: list[str], knelpunten: list[str], geen: str, drempel: float) -> dict[str, dict[str, Any]]:
    """Per kernpunt het knelpunt vanaf `drempel`, anders geen knelpunt. Een onleesbaar antwoord ontbreekt: de volgende ronde vraagt het opnieuw."""
    uit = {}
    for ref in refs:
        gelezen = read_choice(answers.get(f"knelpunt_{ref}"), {*knelpunten, geen})
        label, kansen = gelezen["label"], gelezen["kansen"]
        if label is None:
            continue
        uit[ref] = {"knelpunt": label if label != geen and kansen.get(label, 0) >= drempel else None,
                    "kansen": {k: round(v, 3) for k, v in kansen.items()}}
    return uit


def deel_in(transport: Callable[[dict[str, Any]], Any] | None, budget: Any, store: Any, vandaag: date | None = None) -> dict[str, Any]:
    """Eén Jev-aanroep voor alle kernpunten zonder geldende indeling. Slaat per leesbaar antwoord een jev-versie op."""
    if transport is None:
        raise ValueError("Jev is niet ingesteld; de kernpunten kunnen niet worden ingedeeld.")
    ks = huidige_kaartenset()
    tekst = ks.beleidsankers["beleidspagina"]["indeling"]
    open_ = open_kernpunten(ingedeeld(ks, store.beleid_indelingen(), vandaag or date.today()))
    if not open_:
        return {"gevraagd": 0, "ingedeeld": 0, "zonder_knelpunt": 0, "onleesbaar": 0, "model_calls": 0}
    vragen = indeling_vragen(open_, ks)
    answers, record = vraag_jev(transport, budget, indeling_state(open_, ks), vragen)
    gelezen = lees_indeling(answers, [p["ref"] for p in open_], list(ks.knelpunten()), tekst["geen"]["id"], tekst["drempel"])
    verslag = {"model": record.get("model"), "kosten_usd": record.get("kosten_usd"), "beleidsversie": ks.beleidsankers.get("versie"),
               "knelpuntenversie": ks.knelpuntenkaart.get("kaartversie"), "drempel": tekst["drempel"]}
    for punt in open_:
        if punt["ref"] in gelezen:
            sleutel = f"knelpunt_{punt['ref']}"
            store.save_beleid_indeling(punt["ref"], punt["kop"], gelezen[punt["ref"]]["knelpunt"], "jev", kansen=gelezen[punt["ref"]]["kansen"],
                                       verslag={**verslag, "vraag": vragen[sleutel]["instructions"], "antwoord": answers.get(sleutel)},
                                       changed_by="jev")
    knelpunten = [g["knelpunt"] for g in gelezen.values()]
    return {"gevraagd": len(open_), "ingedeeld": sum(1 for k in knelpunten if k), "zonder_knelpunt": knelpunten.count(None),
            "onleesbaar": len(open_) - len(gelezen), "model_calls": 1}


class Beleid:
    """De pagina Beleid in de app: lezen zonder modelaanroep, het oordeel van de mens, en de indeling door Jev als achtergrondtaak.
    `ontwikkelingen` levert de gevolgde ontwikkelingen met hun dossier (de markt)."""

    def __init__(self, store: Any, ontwikkelingen: Callable[[], list[dict[str, Any]]], jev_transport: Callable[[dict[str, Any]], Any] | None = None):
        self.store = store
        self.ontwikkelingen = ontwikkelingen
        self.jev_transport = jev_transport

    def overzicht(self) -> dict[str, Any]:
        vandaag = date.today()
        ks = huidige_kaartenset()
        rows = in_venster(self.store.all_signal_feed_rows(), vandaag, ks.beleidsankers["beleidspagina"]["nieuw_dagen"])
        states = self.store.triage_state_for_cards([row["signal_card_id"] for row in rows]) if rows else {}
        return {**overzicht(ks, self.store.beleid_indelingen(), self.ontwikkelingen(), rows, states, vandaag), "jev": self.jev_transport is not None}

    def per_knelpunt(self, ontwikkelingen: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Per knelpunt met een dossier de samenvatting voor de ontwikkelkaart (blok "Wat beleid wil")."""
        ks = huidige_kaartenset()
        return {d["id"]: samenvatting(d) for d in dossiers(ks, ingedeeld(ks, self.store.beleid_indelingen(), date.today()), ontwikkelingen)}

    def oordeel(self, ref: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Een nieuwe mens-versie voor één kernpunt: het knelpunt (of geen), of het schuurt, en een rol die afwijkt van de kaart (of geen)."""
        if set(payload) != {"knelpunt", "schuurt", "rol"} or not isinstance(payload["schuurt"], bool):
            raise StorageValidationError("Stuur knelpunt (een knelpunt of null), schuurt (true of false) en rol (een rol of null).")
        ks = huidige_kaartenset()
        if payload["knelpunt"] is not None and payload["knelpunt"] not in ks.knelpunten():
            raise StorageValidationError("Kies een knelpunt uit de knelpuntenkaart.")
        punt = next((p for p in kernpunten(ks.beleidsankers, date.today()) if p["ref"] == ref), None)
        if punt is None:
            raise StorageValidationError("Dit kernpunt staat niet in de beleidsankers.")
        if payload["rol"] is not None and (payload["rol"] not in EIGEN_ROLLEN or punt["regel"]):
            raise StorageValidationError("Kies de rol probleem, plan of richting. Een kernpunt met een regel heeft altijd de rol regel.")
        return {"indeling": self.store.save_beleid_indeling(ref, punt["kop"], payload["knelpunt"], "mens", schuurt=payload["schuurt"],
                                                            rol=payload["rol"])}

    def deel_in(self, progress: Callable[..., None] | None = None) -> dict[str, Any]:
        if progress:
            progress(0, 1)
        uit = deel_in(self.jev_transport, self.store, self.store)
        if progress:
            progress(1, 1)
        return uit
