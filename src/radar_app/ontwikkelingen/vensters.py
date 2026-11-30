"""Onder de radar, strook 3: nieuw en nog onbekend. Relevante signalen zonder ontwikkeling, geordend op drie vragen.

De vensters staan in de transitiekaart (`onder_de_radar`). Code kiest per venster, zonder model:
- stokt: een toestand- of knelpuntsignaal, volgens de poort of zijn plaatsing (`toestand_signaal`). Dezelfde soort knelpunt bij
  meer organisaties staat bovenaan;
- beleid: de soort uit de poort is beleid, regel, instrument of regeling (`kenmerken`, net als de beleidsgroepen). Nederland en Europa eerst;
- innovatie: eerst de signalen waarvoor de poort een innovatietype koos maar geen innovatie uit de lijst (`nieuwe_innovatie`),
  dan de termen uit de signaalkaarten die in geen lijst staan en bij geen signaal onder een gevolgde ontwikkeling.

De opgave is een label: alle deelopgaven die Jev in de triage koos, niet alleen de sterkste. Technologie is geen indeling.
Per kaartje legt de specialist een oordeel vast (nieuw, bekend, ruis). Dat oordeel is de waarheid over wat nieuw is;
eerdere versies blijven staan.
"""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache
from typing import Any

from ..regio import RANG
from ..triage_regel import nieuwe_innovatie
from . import innovatie
from .groepen import KNELPUNT_MIN_ORGANISATIES, MAX_POOL, kenmerken, sleutel
from .kern import kaart
from .plaatsing import IN_DE_BAK, RELEVANT_OUTCOME, SignaalPlek, SignalPlacementService, signaal_plek, toestand_signaal

OORDELEN = ("nieuw", "bekend", "ruis")
MAX_ONDERWERPEN = 40
MAX_SIGNALEN_PER_ONDERWERP = 5


def signaal_sleutel(card_id: str) -> str:
    return f"signaal:{card_id}"


def onderwerp_sleutel(term_sleutel: str) -> str:
    return f"onderwerp:{term_sleutel}"


def in_pool(row: dict[str, Any], placement: dict[str, Any] | None, live: set[str]) -> bool:
    """Zonder ontwikkeling: nog niet getoetst, in de bak, of zonder concrete stap. Niet relevant valt af."""
    if placement is None:
        return row["triage"]["outcome"] == RELEVANT_OUTCOME
    return signaal_plek(placement, live) in IN_DE_BAK | {SignaalPlek.GEEN_ONTWIKKELING}


def term_bekend(term: str, lens_woorden: list[str], bekende_sleutels: set[str]) -> bool:
    """Een term is bekend als een trefwoord uit de lijst er als heel woord in staat, of als hij al bij een signaal onder een gevolgde
    ontwikkeling hoort.

    Beide kanten gaan door `sleutel`: kleine letters, zonder accenten, woorden gescheiden door een streepje.
    """
    key = sleutel(term)
    patroon = _lens_patroon(tuple(lens_woorden))
    return key in bekende_sleutels or bool(patroon and patroon.search(key))


@lru_cache(maxsize=4)
def _lens_patroon(lens_woorden: tuple[str, ...]) -> re.Pattern[str] | None:
    """Eén patroon voor alle lenswoorden, eenmaal per lens opgebouwd."""
    sleutels = [w for w in map(sleutel, lens_woorden) if w]
    return re.compile("|".join(rf"(?<![a-z0-9]){re.escape(w)}" for w in sleutels)) if sleutels else None


def bouw_vensters(pool: dict[str, dict[str, Any]], cards: dict[str, dict[str, Any]], placements: dict[str, dict[str, Any]],
                  bekende_sleutels: set[str], oordelen: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """De vensters uit de kaart, gevuld uit de signalen in `pool`. `oordelen` is het laatste oordeel per sleutel (`signaal:` of `onderwerp:`)."""
    deelopgaven = kaart()["deelopgaven"]
    soorten = kaart()["knelpuntsoorten"]
    typen = kaart()["innovatietypen"]
    lens_woorden = innovatie.trefwoorden()
    poort = lambda c: pool[c]["triage"]["poort"]  # noqa: E731
    per_signaal = {c: kenmerken(row, cards.get(c) or {}, (placements.get(c) or {}).get("knelpuntsoort")) for c, row in pool.items()}

    def oordeel(key: str) -> dict[str, Any] | None:
        o = oordelen.get(key)
        return {"oordeel": o["oordeel"], "created_at": o.get("created_at"), "version_number": o.get("version_number")} if o else None

    def labels(card_ids) -> list[dict[str, str]]:
        ids = dict.fromkeys(m for c in card_ids for m in pool[c]["triage"].get("matched_ids") or [] if m in deelopgaven)
        return [{"id": m, "naam": deelopgaven[m]["naam"]} for m in ids]

    def signaal(c: str) -> dict[str, Any]:
        row = pool[c]
        return {"signal_card_id": c, "title": row.get("title"), "url": row.get("url"), "publisher": row.get("publisher"),
                "published_at": row.get("published_at"), "regio": row.get("region") or {"scope": "onbekend"}}

    def kaartje(c: str) -> dict[str, Any]:
        return {**signaal(c), "kaartje": "signaal", "sleutel": signaal_sleutel(c), "deelopgaven": labels([c]), "oordeel": oordeel(signaal_sleutel(c))}

    nieuwste = lambda c: str(pool[c].get("published_at") or "")  # noqa: E731

    stokt_ids = [c for c in pool if toestand_signaal(poort(c), placements.get(c))]
    orgs_per_soort: dict[str, set[str]] = {}
    for c in stokt_ids:
        soort = per_signaal[c]["knelpuntsoort"]
        if soort in soorten:
            orgs_per_soort.setdefault(soort, set()).update(per_signaal[c]["orgs"])
    stokt = []
    for c in sorted(stokt_ids, key=nieuwste, reverse=True):
        soort = soorten.get(per_signaal[c]["knelpuntsoort"] or "")
        organisaties = len(orgs_per_soort.get(soort["id"], ())) if soort else 0
        stokt.append({**kaartje(c), "knelpuntsoort": soort, "organisaties": organisaties, "terugkerend": organisaties >= KNELPUNT_MIN_ORGANISATIES})
    stokt.sort(key=lambda k: -k["organisaties"])

    beleid = [kaartje(c) for c in sorted((c for c in pool if per_signaal[c]["beleid"]), key=nieuwste, reverse=True)]
    beleid.sort(key=lambda k: RANG.get(k["regio"].get("scope"), len(RANG)))

    nieuw = [{**kaartje(c), "innovatietype": typen.get(poort(c)["innovatietype"]), "innovatie_label": poort(c)["innovatie_label"],
              "termen": [t["term"] for t in per_signaal[c]["techs"].values()]}
             for c in sorted((c for c in pool if nieuwe_innovatie(poort(c))), key=nieuwste, reverse=True)]
    termen: dict[str, dict[str, Any]] = {}
    for c in pool:
        for key, tech in per_signaal[c]["techs"].items():
            if not term_bekend(tech["term"], lens_woorden, bekende_sleutels):
                t = termen.setdefault(key, {"namen": Counter(), "signalen": set()})
                t["namen"][tech["term"]] += 1
                t["signalen"].add(c)
    onderwerpen = []
    for key, t in termen.items():
        ids = sorted(t["signalen"], key=nieuwste, reverse=True)
        datums = sorted(d for d in (nieuwste(c)[:10] for c in ids) if d)
        onderwerpen.append({"kaartje": "term", "sleutel": onderwerp_sleutel(key), "term": t["namen"].most_common(1)[0][0], "aantal": len(ids),
                            "bronnen": len({pool[c].get("publisher") for c in ids if pool[c].get("publisher")}),
                            "eerste": datums[0] if datums else None, "laatste": datums[-1] if datums else None,
                            "signalen": [signaal(c) for c in ids[:MAX_SIGNALEN_PER_ONDERWERP]], "deelopgaven": labels(ids),
                            "oordeel": oordeel(onderwerp_sleutel(key))})
    # Een term die vaker en bij meer bronnen terugkomt, gaat voor een losse vermelding; daarna de nieuwste.
    onderwerpen.sort(key=lambda o: (o["aantal"], o["bronnen"], o["laatste"] or ""), reverse=True)
    onderwerpen = onderwerpen[:MAX_ONDERWERPEN]

    vensters = {"stokt": stokt, "beleid": beleid, "innovatie": nieuw + onderwerpen}
    return {"vensters": vensters,
            "counts": {v: {"aantal": len(items), "open": sum(1 for i in items if not i["oordeel"])} for v, items in vensters.items()}}


class OnderRadar:
    """Strook 3: de drie vensters lezen en per kaartje een oordeel vastleggen."""

    def __init__(self, store: Any, placements: SignalPlacementService):
        self.store = store
        self.placements = placements

    def vensters(self) -> dict[str, Any]:
        rows = {r["signal_card_id"]: r for r in self.placements._relevant_rows()}
        placements = self.store.current_placements()
        live = {t["baseline_id"] for t in self.placements._targets()}
        pool = {c: row for c, row in rows.items() if in_pool(row, placements.get(c), live)}
        pool = {c: pool[c] for c in sorted(pool, key=lambda c: str(pool[c].get("published_at") or ""), reverse=True)[:MAX_POOL]}
        geplaatst = [c for c, p in placements.items() if c in rows and signaal_plek(p, live) is SignaalPlek.ONDER_ONTWIKKELING]
        cards = self.store.card_event_mentions(sorted(set(pool) | set(geplaatst))) if pool else {}
        bekend = {key for c in geplaatst for key in kenmerken(rows[c], cards.get(c) or {})["techs"]}
        uit = bouw_vensters(pool, cards, placements, bekend, self.store.current_radar_oordelen())
        k = kaart()
        return {"status": "ready", **uit, "kaart": k["onder_de_radar"],
                "deelopgaven": [{"id": i, "naam": d["naam"]} for i, d in k["deelopgaven"].items()], "model_calls": 0}

    def oordeel(self, payload: Any) -> dict[str, Any]:
        """Het oordeel van de specialist over één kaartje. Een nieuw oordeel is een nieuwe versie; `oordeel: null` trekt het in."""
        payload = payload if isinstance(payload, dict) else {}
        if set(payload) - {"sleutel", "oordeel"}:
            raise ValueError("Stuur alleen de sleutel van het kaartje en het oordeel.")
        key = str(payload.get("sleutel") or "").strip()
        if not key.startswith(("signaal:", "onderwerp:")) or len(key) > 200:
            raise ValueError("Onbekend kaartje.")
        waarde = payload.get("oordeel")
        if waarde is not None and waarde not in OORDELEN:
            raise ValueError("Kies nieuw, bekend of ruis.")
        return {"status": "stored", "oordeel": self.store.save_radar_oordeel(key, waarde), "model_calls": 0}
