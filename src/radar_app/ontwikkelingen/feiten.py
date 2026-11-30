"""Feiten uit de signalen van een ontwikkeling: wat gebeurde er wanneer, wie, welke technologie, hoe ver, uit welke bronnen,
en welke instrumenten de inhoud van de signaalkaart noemt (`inhoud.genoemde_instrumenten`).

Code, geen model. Alles komt van de signaalkaarten met akkoord en wijst terug naar het signaal. Dit is de
basis onder de beschrijving: de lezer ziet de feiten ook zonder modelaanroep, en de AI schrijft haar
zinnen op dezelfde feiten.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Collection

from ..regio import nederlands, nederlandse_partij

SOORT_LABEL = {"production": "productie", "financing": "financiering", "regulatory": "regels en toelating", "partnership": "samenwerking",
               "research": "onderzoek", "facility_announcement": "fabriek of faciliteit", "acquisition": "overname", "launch": "lancering",
               "other": "overig"}
RICHTING_LABEL = {"growth": "groei", "contraction": "krimp", "delay": "uitstel", "blockage": "blokkade", "stop": "stop", "stable": "stabiel"}
STATUS_LABEL = {"announced": "aangekondigd", "realized": "gerealiseerd", "planned": "gepland", "cancelled": "geannuleerd"}
MAX_GEBEURTENISSEN = 40


def _plain(value: Any, limit: int = 300) -> str:
    if isinstance(value, dict):
        value = value.get("value")
    if value is None or isinstance(value, bool):
        return ""
    text = str(value).strip()
    return "" if text.upper() == "UNKNOWN" else text[:limit]


def _trl(value: Any) -> int | None:
    import re
    match = re.search(r"(?<!\d)([1-9])(?!\d)", _plain(value))
    return int(match.group(1)) if match else None


def feiten(points: list[dict[str, Any]], cards: dict[str, dict[str, Any]], max_gebeurtenissen: int | None = MAX_GEBEURTENISSEN,
           plaatsing: Collection[str] = ("akkoord",)) -> dict[str, Any]:
    """Feiten uit de signalen met een plaatsing uit `plaatsing`, standaard akkoord. Nieuwste gebeurtenis eerst.
    Iedere regel wijst naar haar signaal. max_gebeurtenissen None: alle gebeurtenissen."""
    geplaatst = [p for p in points if p.get("placement_status") in plaatsing]
    gebeurtenissen: list[dict[str, Any]] = []
    partijen: dict[str, dict[str, Any]] = {}
    technologieen: dict[str, dict[str, Any]] = {}
    soorten: Counter = Counter()
    statussen: Counter = Counter()
    richtingen: Counter = Counter()
    bronnen: Counter = Counter()
    instrumenten: list[dict[str, Any]] = []
    for p in geplaatst:
        card_id = p["signal_card_id"]
        card = cards.get(card_id) or {}
        bronnen[p.get("publisher") or "bron onbekend"] += 1
        inhoud = card.get("inhoud") if isinstance(card.get("inhoud"), dict) else {}
        instrumenten += [{"signal_card_id": card_id, "keuze": _plain(i.get("keuze"), 160) or None, "tekst": _plain(i.get("tekst"), 160) or None}
                         for i in inhoud.get("genoemde_instrumenten") or [] if isinstance(i, dict) and (i.get("keuze") or i.get("tekst"))]
        for event in card.get("event_mentions") or []:
            if not isinstance(event, dict):
                continue
            orgs, techs = [], []
            for org in event.get("organizations") or []:
                if not isinstance(org, dict):
                    continue
                naam = _plain(org.get("original_name") or org.get("name"), 160)
                if not naam:
                    continue
                orgs.append(naam)
                key = naam.lower()
                item = partijen.setdefault(key, {"naam": naam, "signalen": set(), "nederlands": False})
                item["signalen"].add(card_id)
                if nederlandse_partij(org):
                    item["nederlands"] = True
            for tech in event.get("technologies") or []:
                term = (_plain(tech.get("term"), 120) or _plain(tech.get("original_term"), 120)) if isinstance(tech, dict) else _plain(tech, 120)
                if not term:
                    continue
                trl = _trl(tech.get("trl")) if isinstance(tech, dict) else None
                techs.append(term + (f" (TRL {trl})" if trl else ""))
                item = technologieen.setdefault(term.lower(), {"term": term, "trl_max": None, "signalen": set()})
                item["signalen"].add(card_id)
                if trl and (item["trl_max"] is None or trl > item["trl_max"]):
                    item["trl_max"] = trl
            soort, status, richting = _plain(event.get("event_type"), 40), _plain(event.get("statement_status"), 40), _plain(event.get("direction"), 40)
            soorten[soort or "other"] += 1
            if status:
                statussen[status] += 1
            if richting:
                richtingen[richting] += 1
            gebeurtenissen.append({"signal_card_id": card_id, "datum": p.get("published_at"), "titel": p.get("title"), "bron": p.get("publisher"),
                                   "wat": _plain(event.get("change"), 300), "soort": soort, "soort_label": SOORT_LABEL.get(soort, soort or "overig"),
                                   "status": status, "status_label": STATUS_LABEL.get(status, status), "richting": richting,
                                   "richting_label": RICHTING_LABEL.get(richting, richting), "organisaties": orgs, "technologieen": techs})
    gebeurtenissen.sort(key=lambda g: (str(g["datum"] or ""), g["signal_card_id"]), reverse=True)
    datums = sorted(str(p.get("published_at"))[:10] for p in geplaatst if p.get("published_at"))
    return {
        "signalen": len(geplaatst),
        "gebeurtenissen": gebeurtenissen[:max_gebeurtenissen],
        "partijen": sorted(({"naam": v["naam"], "signalen": sorted(v["signalen"]), "aantal": len(v["signalen"]), "nederlands": v["nederlands"]} for v in partijen.values()),
                           key=lambda x: (-x["aantal"], x["naam"]))[:25],
        "technologieen": sorted(({"term": v["term"], "trl_max": v["trl_max"], "signalen": sorted(v["signalen"]), "aantal": len(v["signalen"])} for v in technologieen.values()),
                                key=lambda x: (-x["aantal"], x["term"]))[:15],
        "soorten": [{"soort": s, "label": SOORT_LABEL.get(s, s), "aantal": n} for s, n in soorten.most_common()],
        "statussen": [{"status": s, "label": STATUS_LABEL.get(s, s), "aantal": n} for s, n in statussen.most_common()],
        "richtingen": [{"richting": r, "label": RICHTING_LABEL.get(r, r), "aantal": n} for r, n in richtingen.most_common()],
        "bronnen": [{"bron": b, "aantal": n} for b, n in bronnen.most_common()],
        "instrumenten": instrumenten,
        "nederland": sum(1 for p in geplaatst if nederlands(cards.get(p["signal_card_id"]) or {})),
        "periode": {"eerste": datums[0] if datums else None, "laatste": datums[-1] if datums else None},
        "trl_max": max((t["trl_max"] for t in technologieen.values() if t["trl_max"]), default=None),
    }


def feiten_voor_model(f: dict[str, Any]) -> dict[str, Any]:
    """Compacte vorm voor de modelinvoer van de beschrijving."""
    return {"periode": f["periode"], "signalen": f["signalen"], "nederlandse_betrokkenheid_in_signalen": f["nederland"],
            "partijen": [f"{p['naam']} ({p['aantal']})" for p in f["partijen"][:12]],
            "technologieen": [t["term"] + (f" TRL {t['trl_max']}" if t["trl_max"] else "") for t in f["technologieen"][:10]],
            "soorten_gebeurtenis": {s["label"]: s["aantal"] for s in f["soorten"]}, "statussen": {s["label"]: s["aantal"] for s in f["statussen"]},
            "richtingen": {r["label"]: r["aantal"] for r in f["richtingen"]},
            "gebeurtenissen": [{"signaal_id": g["signal_card_id"], "datum": g["datum"], "wat": g["wat"], "soort": g["soort_label"], "status": g["status_label"],
                                "organisaties": g["organisaties"]} for g in f["gebeurtenissen"][:25]]}
