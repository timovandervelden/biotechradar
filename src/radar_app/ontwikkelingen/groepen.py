"""Onder de radar, strook 3: signalen zonder ontwikkeling, gegroepeerd zodat je er iets in ziet.

Vier soorten groepen, uit code en zonder extra model. De eerste drie volgen de inhoud van de signalen, niet de transitiekaart:
- bedrijf: dezelfde organisatie in de gebeurtenissen van de signaalkaart;
- technologie: dezelfde technologieterm, of dezelfde technologie uit de lijst van het domein (trefwoorden);
- beleid: de soort uit de poort is beleid, regel, instrument of regeling (kaart: onder_de_radar.vensters[beleid].soorten),
  per technologie uit de lijst, anders algemeen;
- knelpunt: dezelfde soort knelpunt (`knelpunt.soorten` in de kaart), die Jev bij de plaatsing koos voor een knelpuntsignaal
  in de bak. Zo'n terugkerend knelpunt is een patroon van waarnemingen, geen structureel knelpunt en geen ontwikkeling. Zij haalt
  de drempel pas bij minstens twee organisaties; één bedrijf is een waarneming. Een terugkerend knelpunt krijgt geen voorstel.

De deelopgave staat bij een groep als label en filter. `lijkt_op` noemt de bekende ontwikkeling waarvan de signalen
de sleutel van de groep het vaakst delen. Een signaal kan in meer groepen staan. Hetzelfde nieuws uit meer bronnen is één nieuwsfeit
(`ontdubbelen`). Een groep telt pas vanaf twee nieuwsfeiten. De drempel voor een voorstel is dezelfde als voor een patroon
(twee nieuwsfeiten uit twee bronnen). De mens kiest per groep: Vraag voorstel
(de AI schrijft een voorgestelde ontwikkeling via het codeboek), Hang onder bekende, Parkeer of Wijs af.
De groep zelf wordt iedere keer opnieuw berekend; alleen het besluit van de mens staat in de database, met versies.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable

from ..kaart_context import TECHNOLOGIE_TYPE
from ..ontdubbelen import group_signals, signal_relations
from ..statussen import GROEP_SOORTEN
from . import innovatie
from .kern import dominant_deelopgave, kaart
from .plaatsing import (CANDIDATE_ORIGIN, IN_DE_BAK, PATTERN_MIN_SIGNALS, PATTERN_MIN_SOURCES, PATTERN_TASK, RELEVANT_OUTCOME,
                        SignalPlacementService, signaal_plek)

BELEID_ALGEMEEN = "beleid:algemeen"
MIN_GEDEELD = 2
KNELPUNT_MIN_ORGANISATIES = 2
MIN_GROEP = 2
MAX_SIGNALEN_PER_GROEP = 60
MAX_POOL = 1500
_SUFFIXES = {"bv", "b.v.", "nv", "n.v.", "ltd", "inc", "gmbh", "sa", "plc", "llc", "co", "the"}
_NOW = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")  # noqa: E731


def _plain(value: Any, limit: int = 200) -> str:
    if isinstance(value, dict):
        value = value.get("value")
    if value is None or isinstance(value, bool):
        return ""
    text = str(value).strip()
    return "" if text.upper() == "UNKNOWN" else text[:limit]


def sleutel(naam: str) -> str:
    """Vaste sleutel uit een naam of term: kleine letters, zonder accenten, rechtsvorm en leestekens."""
    text = unicodedata.normalize("NFKD", naam).encode("ascii", "ignore").decode().lower()
    words = [w for w in re.split(r"\s+", text.replace(",", " ")) if w and w not in _SUFFIXES]
    return re.sub(r"[^a-z0-9]+", "-", " ".join(words)).strip("-")[:80]


def trl_uit(value: Any) -> int | None:
    match = re.search(r"(?<!\d)([1-9])(?!\d)", _plain(value))
    return int(match.group(1)) if match else None


def kenmerken(row: dict[str, Any], card: dict[str, Any], knelpuntsoort: str | None = None) -> dict[str, Any]:
    """Wat één signaal bijdraagt aan de groepen: organisaties, technologieën (met TRL), deelopgave, beleid (de soort uit de poort)
    en de soort knelpunt van de plaatsing."""
    tekst = f"{_plain(row.get('title'), 400)} {_plain(row.get('summary'), 1200)}".lower()
    orgs: dict[str, str] = {}
    techs: dict[str, dict[str, Any]] = {}
    for event in card.get("event_mentions") or []:
        if not isinstance(event, dict):
            continue
        for org in event.get("organizations") or []:
            naam = _plain(org.get("original_name") or org.get("name"), 160) if isinstance(org, dict) else ""
            if len(naam) >= 3:
                orgs.setdefault(sleutel(naam), naam)
        for tech in event.get("technologies") or []:
            term = _plain(tech.get("original_term") or tech.get("term") or tech.get("name"), 120) if isinstance(tech, dict) else _plain(tech, 120)
            if len(term) >= 3:
                key = sleutel(term)
                entry = techs.setdefault(key, {"term": term, "trl": None})
                trl = trl_uit(tech.get("trl")) if isinstance(tech, dict) else None
                if trl and (entry["trl"] is None or trl > entry["trl"]):
                    entry["trl"] = trl
    tekst_tech = tekst + " " + " ".join(t["term"].lower() for t in techs.values())
    lens = [i for i in innovatie.lijst(TECHNOLOGIE_TYPE) if any(w.lower() in tekst_tech for w in i.trefwoorden)]
    beleid = row["triage"]["poort"]["soort"] in kaart()["beleidssoorten"]
    return {"orgs": orgs, "techs": techs, "lens": lens, "deelopgave": dominant_deelopgave(row["triage"].get("matched_ids")), "beleid": beleid,
            "knelpuntsoort": knelpuntsoort}


def bijdragen(k: dict[str, Any]) -> list[tuple[str, str, str, dict[str, Any]]]:
    """De groepen waarin één signaal valt, uit zijn kenmerken: (groep_id, soort, naam, extra)."""
    uit = [(f"bedrijf:{key}", "bedrijf", naam, {}) for key, naam in k["orgs"].items()]
    uit += [(f"technologie:{key}", "technologie", tech["term"], {"trl": tech["trl"]}) for key, tech in k["techs"].items()]
    uit += [(f"technologie:{lens.id}", "technologie", lens.naam, {"lens_id": lens.id}) for lens in k["lens"]]
    if k["beleid"]:
        uit += [(f"beleid:{lens.id}", "beleid", f"Beleid: {lens.naam}", {"lens_id": lens.id}) for lens in k["lens"]] \
            or [(BELEID_ALGEMEEN, "beleid", "Beleid: algemeen", {})]
    soort = kaart()["knelpuntsoorten"].get(k["knelpuntsoort"] or "")
    if soort:
        uit.append((f"knelpunt:{soort['id']}", "knelpunt", soort["naam"], {}))
    return uit


def gedeelde_sleutels(kenmerken_per_signaal: list[dict[str, Any]]) -> Counter[str]:
    """Per groep-id: in hoeveel van deze signalen de sleutel voorkomt. Beleid zonder lenstechnologie heeft geen sleutel."""
    return Counter(groep_id for k in kenmerken_per_signaal for groep_id in {b[0] for b in bijdragen(k)} if groep_id != BELEID_ALGEMEEN)


def lijkt_op(groep_id: str, doelen: list[dict[str, Any]]) -> dict[str, Any] | None:
    """De bekende ontwikkeling waarvan de geplaatste signalen de sleutel van de groep het vaakst delen, vanaf MIN_GEDEELD."""
    gedeeld, doel = max(((d["sleutels"][groep_id], d) for d in doelen), key=lambda x: x[0], default=(0, None))
    return {"baseline_id": doel["baseline_id"], "title": doel["title"], "gedeeld": gedeeld} if doel and gedeeld >= MIN_GEDEELD else None


def groepeer(rows: dict[str, dict[str, Any]], cards: dict[str, dict[str, Any]], doelen: list[dict[str, Any]] | None = None,
             knelpuntsoorten: dict[str, str | None] | None = None, relaties: dict[frozenset, str] | None = None) -> list[dict[str, Any]]:
    """Alle groepen met minstens twee signalen, uit de signalen in `rows`. Nieuwste signaal eerst.

    `relaties` zijn de paren signalen over hetzelfde nieuws (`ontdubbelen`). Die tellen als één nieuwsfeit in `nieuwsfeiten`;
    de drempel telt nieuwsfeiten, niet signalen.

    `doelen` zijn de bekende ontwikkelingen met per groep-id hoe vaak hun geplaatste signalen die sleutel delen
    (`gedeelde_sleutels`). Daaruit volgt `lijkt_op`. `knelpuntsoorten` geeft per signaal de soort knelpunt van zijn plaatsing.
    """
    deelopgaven = kaart()["deelopgaven"]
    leden: dict[str, dict[str, Any]] = {}
    per_signaal: dict[str, dict[str, Any]] = {}
    for card_id, row in rows.items():
        k = kenmerken(row, cards.get(card_id) or {}, (knelpuntsoorten or {}).get(card_id))
        per_signaal[card_id] = k
        for groep_id, soort, naam, extra in bijdragen(k):
            g = leden.setdefault(groep_id, {"groep_id": groep_id, "soort": soort, "namen": Counter(), "signalen": set(), "trl": None, "lens_id": None})
            g["namen"][naam] += 1
            g["signalen"].add(card_id)
            if extra.get("trl") and (g["trl"] is None or extra["trl"] > g["trl"]):
                g["trl"] = extra["trl"]
            if extra.get("lens_id"):
                g["lens_id"] = extra["lens_id"]

    # group_signals loopt iedere relatie langs die het krijgt. Daarom krijgt iedere groep alleen de relaties tussen haar eigen signalen.
    relaties = relaties or {}
    relaties_van: dict[str, list[frozenset]] = {}
    for paar in relaties:
        for c in paar:
            relaties_van.setdefault(c, []).append(paar)
    uit = []
    for g in leden.values():
        ids = sorted(g["signalen"], key=lambda c: (str(rows[c].get("published_at") or ""), c), reverse=True)[:MAX_SIGNALEN_PER_GROEP]
        in_groep = set(ids)
        binnen = {paar: relaties[paar] for c in ids for paar in relaties_van.get(c, ()) if paar <= in_groep}
        nieuwsfeiten = [[b["signal_card_id"], *(r["signal_card_id"] for r in b["related"])]
                        for b in group_signals([{"signal_card_id": c} for c in ids], binnen)]
        if len(nieuwsfeiten) < MIN_GROEP:
            continue
        bronnen = {rows[c].get("publisher") for c in ids if rows[c].get("publisher")}
        datums = sorted(str(rows[c].get("published_at") or "")[:10] for c in ids if rows[c].get("published_at"))
        deel = Counter(per_signaal[c]["deelopgave"] for c in ids if per_signaal[c]["deelopgave"]).most_common(1)
        deelopgave = deel[0][0] if deel else None
        organisaties = sorted({key: naam for c in ids for key, naam in per_signaal[c]["orgs"].items()}.values(), key=str.lower)
        onderbouwing = {"signalen": len(ids), "nieuwsfeiten": len(nieuwsfeiten), "bronnen": len(bronnen), "drempel_signalen": PATTERN_MIN_SIGNALS,
                        "drempel_bronnen": PATTERN_MIN_SOURCES, "gehaald": len(nieuwsfeiten) >= PATTERN_MIN_SIGNALS and len(bronnen) >= PATTERN_MIN_SOURCES}
        if g["soort"] == "knelpunt":
            onderbouwing.update(organisaties=len(organisaties), drempel_organisaties=KNELPUNT_MIN_ORGANISATIES,
                                gehaald=onderbouwing["gehaald"] and len(organisaties) >= KNELPUNT_MIN_ORGANISATIES)
        uit.append({
            "groep_id": g["groep_id"], "soort": g["soort"], "naam": g["namen"].most_common(1)[0][0], "lens_id": g["lens_id"],
            "deelopgave": deelopgave, "deelopgave_naam": (deelopgaven.get(deelopgave) or {}).get("naam") if deelopgave else None,
            "trl_max": g["trl"], "signal_card_ids": ids, "nieuwsfeiten": nieuwsfeiten, "eerste": datums[0] if datums else None, "laatste": datums[-1] if datums else None,
            "organisaties": organisaties, "lijkt_op": lijkt_op(g["groep_id"], doelen or []), "onderbouwing": onderbouwing,
        })
    uit.sort(key=lambda g: (GROEP_SOORTEN.index(g["soort"]), -g["onderbouwing"]["nieuwsfeiten"], -g["onderbouwing"]["bronnen"], g["naam"]))
    return uit


def met_status(groepen: list[dict[str, Any]], besluiten: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Leg het laatste menselijke besluit over de berekende groepen. Een geparkeerde groep die groeit, komt terug."""
    uit = []
    for g in groepen:
        besluit = besluiten.get(g["groep_id"])
        status = besluit["status"] if besluit else "open"
        teruggekomen = False
        if besluit and status == "geparkeerd" and g["onderbouwing"]["signalen"] > len(besluit.get("signal_card_ids") or []):
            status, teruggekomen = "open", True
        uit.append({**g, "status": status, "teruggekomen": teruggekomen,
                    "besluit": {"status": besluit["status"], "reason": besluit.get("reason"), "baseline_id": besluit.get("baseline_id"),
                                "created_at": besluit.get("created_at"), "version_number": besluit.get("version_number")} if besluit else None})
    return uit


class SignalGroups:
    """Strook 3: groepen berekenen, filteren en per groep een besluit vastleggen."""

    def __init__(self, store: Any, placements: SignalPlacementService):
        self.store = store
        self.placements = placements

    # ------------------------------------------------------------ lezen
    def _pool(self) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        """Relevante signalen zonder plaatsing onder een gevolgde of voorgestelde ontwikkeling: de bak en wat nog niet is getoetst.

        Geeft ook alle relevante signalen en de plaatsingen terug.
        """
        rows = {r["signal_card_id"]: r for r in self.placements._relevant_rows()}
        placements = self.store.current_placements()
        live = {b["baseline_id"] for b in self.placements._targets()}
        pool: dict[str, dict[str, Any]] = {}
        for card_id, row in rows.items():
            p = placements.get(card_id)
            if p is None:
                if row["triage"]["outcome"] == RELEVANT_OUTCOME:
                    pool[card_id] = row
            elif signaal_plek(p, live) in IN_DE_BAK:
                pool[card_id] = row
        ids = sorted(pool, key=lambda c: str(pool[c].get("published_at") or ""), reverse=True)[:MAX_POOL]
        return {c: pool[c] for c in ids}, rows, placements

    def _groepen(self) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        rows, alle, placements = self._pool()
        targets = self.placements._targets()
        geplaatst = {t["baseline_id"]: [c for c, p in placements.items() if p.get("baseline_id") == t["baseline_id"]
                                        and p["status"] in {"voorstel", "akkoord"} and c in alle] for t in targets}
        wanted = sorted(set(rows) | {c for ids in geplaatst.values() for c in ids})
        cards = self.store.card_event_mentions(wanted) if wanted else {}
        doelen = [{"baseline_id": t["baseline_id"], "title": (t.get("content") or {}).get("title"),
                   "sleutels": gedeelde_sleutels([kenmerken(alle[c], cards.get(c) or {}) for c in geplaatst[t["baseline_id"]]])} for t in targets]
        knelpuntsoorten = {c: p.get("knelpuntsoort") for c, p in placements.items()}
        paren = [p for p in self.store.signal_card_relations(list(rows))["pairs"] if p[2] != "mogelijk_zelfde_event"] if rows else []
        relaties = signal_relations(list(rows.values()), paren)
        return met_status(groepeer(rows, cards, doelen, knelpuntsoorten, relaties), self.store.current_signal_groups()), rows, placements

    def overview(self, *, soort: str | None = None, deelopgave: str | None = None, q: str | None = None, status: str | None = None) -> dict[str, Any]:
        groepen, rows, _ = self._groepen()
        zoek = (q or "").strip().lower()
        gekozen = []
        for g in groepen:
            if soort and g["soort"] != soort:
                continue
            if deelopgave and g["deelopgave"] != deelopgave:
                continue
            if status and g["status"] != status:
                continue
            if not status and g["status"] in {"afgewezen", "voorgesteld", "onder_bekende"}:
                continue
            if zoek and zoek not in g["naam"].lower() and not any(zoek in _plain(rows[c].get("title"), 400).lower() for c in g["signal_card_ids"]):
                continue
            signaal = lambda c: {"signal_card_id": c, "title": _plain(rows[c].get("title"), 300), "publisher": rows[c].get("publisher"),
                                 "published_at": rows[c].get("published_at"), "url": rows[c].get("url")}
            gekozen.append({**g, "signals": [{**signaal(hoofd), "related": [signaal(c) for c in rest]} for hoofd, *rest in g["nieuwsfeiten"]]})
        in_groep = {c for g in groepen for c in g["signal_card_ids"]}
        deelopgaven = kaart()["deelopgaven"]
        return {
            "status": "ready", "groepen": gekozen, "soorten": list(GROEP_SOORTEN),
            "filters": {"soort": soort, "deelopgave": deelopgave, "q": q, "status": status},
            "deelopgaven": [{"id": i, "naam": d.get("naam")} for i, d in deelopgaven.items()],
            "counts": {"groepen": len(groepen), "getoond": len(gekozen), "signalen_in_pool": len(rows), "los": len(set(rows) - in_groep),
                       **{s: sum(1 for g in groepen if g["soort"] == s) for s in GROEP_SOORTEN},
                       "geparkeerd": sum(1 for g in groepen if g["status"] == "geparkeerd"),
                       "drempel_gehaald": sum(1 for g in groepen if g["status"] == "open" and g["onderbouwing"]["gehaald"])},
            "configured": self.placements.transport is not None, "model_calls": 0,
        }

    # ------------------------------------------------------------ besluiten
    def _groep(self, groep_id: str) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        groepen, rows, placements = self._groepen()
        groep = next((g for g in groepen if g["groep_id"] == groep_id), None)
        if groep is None:
            raise ValueError("Deze groep bestaat niet meer; de signalen zijn intussen geplaatst of de groep is te klein.")
        return groep, rows, placements

    def _bewaar(self, groep: dict[str, Any], status: str, reason: str | None, *, baseline_id: str | None = None) -> dict[str, Any]:
        return self.store.save_signal_group(groep["groep_id"], {"soort": groep["soort"], "naam": groep["naam"], "deelopgave": groep["deelopgave"],
                                                                "signal_card_ids": groep["signal_card_ids"], "status": status,
                                                                "baseline_id": baseline_id, "reason": (reason or "")[:800] or None})

    def vraag_voorstel(self, groep_id: str, progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Knop "Vraag voorstel (AI)": het codeboek schrijft een definitie uit precies deze signalen en toetst ze. Het voorstel komt in strook 1.

        Is de definitie volgens Jev een bekende ontwikkeling, dan komt er geen voorstel. De signalen kunnen dan als voorstel
        onder die ontwikkeling komen (`al_bekend`).
        """
        groep, rows, placements = self._groep(groep_id)
        if groep["soort"] == "knelpunt":
            raise ValueError("Een terugkerend knelpunt is een patroon van waarnemingen, geen ontwikkeling. Hang de signalen onder een bekende ontwikkeling, parkeer of wijs af.")
        if self.placements.transport is None:
            raise ValueError("Het taalmodel is niet ingesteld; de AI kan geen voorstel schrijven.")
        result = self.placements.codebook_round(groep["signal_card_ids"], rows, placements, targets=self.placements._targets(), task=PATTERN_TASK,
                                                min_signals=PATTERN_MIN_SIGNALS, min_sources=PATTERN_MIN_SOURCES, limit=3, origin=CANDIDATE_ORIGIN,
                                                toets_existing=False, progress=progress)
        proposals = result.get("proposals") or []
        if proposals:
            saved = self._bewaar(groep, "voorgesteld", f"Voorstel gevraagd: {proposals[0]['title']}", baseline_id=proposals[0]["baseline_id"])
        elif result.get("al_bekend"):
            saved = self._bewaar(groep, "open", f"Zat al in {result['al_bekend'][0]['baseline_title']}.")
        else:
            saved = self._bewaar(groep, "open", result.get("message") or "AI vond in deze groep geen ontwikkeling die de drempel haalt.")
        return {"status": result.get("status"), "message": result.get("message"), "proposals": proposals, "al_bekend": result.get("al_bekend", []),
                "placed": result.get("placed", 0), "groep": saved, "model_calls": result.get("model_calls", 0), "cost_eur": result.get("cost_eur")}

    def hang_onder(self, groep_id: str, payload: Any) -> dict[str, Any]:
        """De signalen van de groep gaan als voorstel onder een bekende ontwikkeling; de mens bevestigt ze in strook 2."""
        payload = payload if isinstance(payload, dict) else {}
        if set(payload) - {"target_baseline_id", "reason", "role"}:
            raise ValueError("Stuur de doelontwikkeling, de rol en een reden.")
        groep, _rows, placements = self._groep(groep_id)
        target_id = str(payload.get("target_baseline_id") or "").strip()
        target = next((b for b in self.store.list_baselines() if b["baseline_id"] == target_id), None)
        if target is None or target["status"] != "accepted":
            raise ValueError("Kies een gevolgde ontwikkeling.")
        role = payload.get("role") or "supporting"
        reason = str(payload.get("reason") or "").strip()
        items = [{"signal_card_id": c, "status": "voorstel", "baseline_id": target_id, "role": role, "origin": "mens",
                  "reason": f"Groep {groep['naam']} onder bekende ontwikkeling gehangen." + (f" {reason}" if reason else "")}
                 for c in groep["signal_card_ids"] if (placements.get(c) or {}).get("baseline_id") != target_id]
        moved = len(self.store.save_placements(items)) if items else 0
        saved = self._bewaar(groep, "onder_bekende", reason or f"Onder {(target.get('content') or {}).get('title') or target_id} gehangen.", baseline_id=target_id)
        return {"status": "stored", "groep": saved, "moved_signals": moved, "model_calls": 0}

    def parkeer(self, groep_id: str, payload: Any) -> dict[str, Any]:
        """Parkeren: de groep blijft staan en groeit. Zij komt terug zodra er meer signalen zijn dan bij het parkeren."""
        groep, _, _ = self._groep(groep_id)
        reason = str((payload or {}).get("reason") or "") if isinstance(payload, dict) else ""
        return {"status": "stored", "groep": self._bewaar(groep, "geparkeerd", reason or "Geparkeerd; nog te dun."), "model_calls": 0}

    def heropen(self, groep_id: str, payload: Any) -> dict[str, Any]:
        groep, _, _ = self._groep(groep_id)
        reason = str((payload or {}).get("reason") or "") if isinstance(payload, dict) else ""
        return {"status": "stored", "groep": self._bewaar(groep, "open", reason or "Opnieuw geopend."), "model_calls": 0}

    def wijs_af(self, groep_id: str, payload: Any) -> dict[str, Any]:
        """Afwijzen van de groep: deze groepering zegt niets. De signalen blijven in de bak en kunnen in andere groepen staan."""
        groep, _, _ = self._groep(groep_id)
        reason = str((payload or {}).get("reason") or "") if isinstance(payload, dict) else ""
        return {"status": "stored", "groep": self._bewaar(groep, "afgewezen", reason or "Geen zinvolle groep."), "model_calls": 0}
