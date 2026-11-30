"""Nederlandse bedrijven uit de signaalkaarten: lijst, zoeken en detail per bedrijf.

Alleen lezen, geen modelaanroep. Een bedrijf komt in de lijst als minstens één kaart
Nederlandse betrokkenheid vastlegt (zelfde regel als de briefing). Namen worden
eenvoudig genormaliseerd; dubbele namen samenvoegen door een mens volgt later.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .regio import nederlandse_betrokkenheid
from .storage_core import StorageError, StorageValidationError, _json_value

ROLE_LABELS = {"investor": "investeerder", "recipient": "ontvanger", "owner": "eigenaar", "producer": "producent",
               "partner": "partner", "researcher": "onderzoeker", "regulator": "toezichthouder", "other": "anders",
               "unknown": "onbekend"}
EVENT_LABELS = {"financing": "financiering", "facility_announcement": "nieuwe faciliteit", "production": "productie",
                "research": "onderzoek", "partnership": "samenwerking", "acquisition": "overname", "launch": "lancering",
                "regulatory": "regelgeving", "other": "anders"}
# Rechtsvormen en vulwoorden die niets zeggen over welk bedrijf het is.
_SUFFIXES = {"bv", "b.v.", "b.v", "nv", "n.v.", "n.v", "holding", "holdings", "group", "groep", "inc", "inc.", "ltd", "ltd.",
             "gmbh", "a/s", "as", "ag", "sa", "s.a.", "plc", "co", "co.", "corp", "corp.", "corporation", "company", "the", "de", "het"}
_KEY = re.compile(r"^[a-z0-9-]{1,80}$")


def company_key(name: str) -> str:
    """Vaste sleutel uit een naam: kleine letters, zonder accenten, rechtsvorm en leestekens."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = [word for word in re.split(r"\s+", text.replace(",", " ")) if word and word not in _SUFFIXES]
    return re.sub(r"[^a-z0-9]+", "-", " ".join(words)).strip("-")[:80]


def technology_key(term: str) -> str:
    """Vaste sleutel uit een technologieterm: kleine letters, zonder accenten en leestekens."""
    text = unicodedata.normalize("NFKD", term).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:80]


def trl_level(value: str) -> int | None:
    """Het eerste getal 1 tot en met 9 in een TRL-waarde, anders None."""
    match = re.search(r"(?<!\d)([1-9])(?!\d)", value or "")
    return int(match.group(1)) if match else None


def _plain(value: Any, limit: int = 200) -> str:
    if isinstance(value, dict):
        value = value.get("value") if value.get("availability", "present") == "present" else None
    if value is None or isinstance(value, bool):
        return ""
    text = str(value).strip()
    return "" if text.upper() == "UNKNOWN" else text[:limit]


def _refs(value: Any) -> list[str]:
    refs = value.get("evidence_refs") if isinstance(value, dict) else None
    return [str(ref) for ref in refs] if isinstance(refs, list) else []


def _org_name(org: dict[str, Any]) -> str:
    return _plain(org.get("original_name") or org.get("name"), 160)


def _tech_term(tech: Any) -> str:
    if isinstance(tech, dict):
        return _plain(tech.get("original_term") or tech.get("term") or tech.get("name"), 120)
    return _plain(tech, 120)


def _role(org: dict[str, Any]) -> str:
    role = _plain(org.get("role"), 40).lower()
    return role if role in ROLE_LABELS else "unknown"


def _date(source: dict[str, Any]) -> str:
    return _plain(source.get("published_at"), 40)[:10]


class CompanyStoreMixin:
    """Leest de actuele signaalkaarten en plaatsingen. Schrijft niets."""

    _company_cache: tuple[Any, dict[str, Any]] | None = None

    def _company_fingerprint(self, cursor) -> tuple[Any, ...]:
        cursor.execute(
            """SELECT (SELECT COUNT(*) FROM signal_card_runs WHERE status = 'succeeded'),
                      (SELECT MAX(created_at) FROM signal_card_runs WHERE status = 'succeeded'),
                      (SELECT MAX(created_at) FROM review_subject_versions),
                      (SELECT MAX(created_at) FROM signal_placements),
                      (SELECT MAX(created_at) FROM baseline_development_versions)"""
        )
        return tuple(cursor.fetchone())

    def _company_model(self) -> dict[str, Any]:
        """Alle Nederlandse bedrijven met hun vermeldingen. Blijft bewaard tot een kaart, oordeel of plaatsing wijzigt."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                fingerprint = self._company_fingerprint(cursor)
                cached = type(self)._company_cache
                if cached and cached[0] == fingerprint:
                    return cached[1]
                cursor.execute(
                    """
                    WITH cards AS (
                        SELECT DISTINCT ON (r.result_payload ->> 'signal_card_id')
                               r.result_payload, r.result_payload ->> 'signal_card_id' AS signal_card_id
                        FROM signal_card_runs AS r
                        WHERE r.status = 'succeeded' AND r.result_payload ? 'signal_card_id'
                        ORDER BY r.result_payload ->> 'signal_card_id', r.created_at DESC
                    )
                    SELECT c.signal_card_id,
                           jsonb_build_object('title', content -> 'title', 'summary', content -> 'summary',
                                              'source', content -> 'source', 'passages', content -> 'passages',
                                              'event_mentions', content -> 'event_mentions')
                    FROM cards AS c
                    LEFT JOIN LATERAL (
                        SELECT content AS review_content FROM review_subject_versions
                        WHERE subject_type = 'signal_card' AND subject_id = c.signal_card_id
                        ORDER BY version_number DESC LIMIT 1
                    ) AS rv ON TRUE
                    CROSS JOIN LATERAL (SELECT COALESCE(rv.review_content, c.result_payload) AS content) AS pick
                    """
                )
                rows = cursor.fetchall()
                cursor.execute(
                    """SELECT DISTINCT ON (baseline_id) baseline_id, status, content ->> 'title', content ->> 'change_sentence'
                       FROM baseline_development_versions ORDER BY baseline_id, version_number DESC"""
                )
                baselines = {r[0]: {"baseline_id": r[0], "status": r[1], "title": r[2] or r[3] or r[0]} for r in cursor.fetchall()}
        except Exception as error:
            raise StorageError("De bedrijven konden niet worden gelezen.") from error
        placements = self.current_placements([row[0] for row in rows]) if rows else {}
        model = self._build_company_model(rows, placements, baselines)
        type(self)._company_cache = (fingerprint, model)
        return model

    @staticmethod
    def _build_company_model(rows: list[tuple], placements: dict[str, dict[str, Any]], baselines: dict[str, dict[str, Any]]) -> dict[str, Any]:
        companies: dict[str, dict[str, Any]] = {}
        mentions: list[dict[str, Any]] = []
        for card_id, compact in rows:
            card = _json_value(compact) if compact is not None else {}
            card = card if isinstance(card, dict) else {}
            source = card.get("source") if isinstance(card.get("source"), dict) else {}
            passages = {str(p.get("id")): _plain(p.get("text"), 600) for p in card.get("passages") or [] if isinstance(p, dict)}
            signal = {"signal_card_id": card_id, "title": _plain(card.get("title"), 240) or _plain(source.get("title"), 240) or "Titel onbekend",
                      "date": _date(source), "url": _plain(source.get("url"), 600) or None,
                      "publisher": (_plain(source.get("publisher"), 120) or "").replace("www.", "")}
            placement = placements.get(card_id) or {}
            baseline = baselines.get(placement.get("baseline_id") or "")
            development = None
            if baseline and placement.get("status") in {"akkoord", "voorstel"}:
                development = {**baseline, "placement": placement["status"], "role": placement.get("role")}
            for event in card.get("event_mentions") or []:
                if not isinstance(event, dict):
                    continue
                orgs = [org for org in event.get("organizations") or [] if isinstance(org, dict) and _org_name(org)]
                techs = []
                for tech in event.get("technologies") or []:
                    term = _tech_term(tech)
                    if term:
                        techs.append({"term": term, "trl": _plain(tech.get("trl"), 40) if isinstance(tech, dict) else ""})
                event_info = {"type": _plain(event.get("event_type"), 40) or "other", "change": _plain(event.get("change"), 240),
                              "status": _plain(event.get("statement_status"), 40)}
                entries = []
                for org in orgs:
                    name = _org_name(org)
                    key = company_key(name)
                    if not key:
                        continue
                    reden = nederlandse_betrokkenheid(org)
                    refs = _refs(org.get("dutch_involvement"))
                    entries.append({"key": key, "name": name, "role": _role(org), "dutch": reden is not None, "dutch_reason": reden or "",
                                    "dutch_passages": [passages[ref] for ref in refs if passages.get(ref)],
                                    "jurisdiction": _plain(org.get("actor_jurisdiction"), 120)})
                for entry in entries:
                    mentions.append({**entry, "signal": signal, "event": event_info, "technologies": techs, "development": development,
                                     "others": [{"key": other["key"], "name": other["name"], "role": other["role"], "dutch": other["dutch"]}
                                                for other in entries if other["key"] != entry["key"]]})
        by_key: dict[str, list[dict[str, Any]]] = {}
        for mention in mentions:
            by_key.setdefault(mention["key"], []).append(mention)
        for key, items in by_key.items():
            if not any(item["dutch"] for item in items):
                continue
            companies[key] = CompanyStoreMixin._company_summary(key, items)
        # Een partner is ook Nederlands als hij zelf in de lijst staat.
        for company in companies.values():
            for connection in company["connections"]:
                connection["dutch"] = connection["key"] in companies
        return {"companies": companies, "technologies": CompanyStoreMixin._technology_model(mentions, companies)}

    @staticmethod
    def _technology_model(mentions: list[dict[str, Any]], companies: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Technologie bij Nederlandse bedrijven: per technologie de bedrijven, TRL, ontwikkelingen en signalen."""
        grouped: dict[str, dict[str, Any]] = {}
        for mention in sorted(mentions, key=lambda m: m["signal"]["date"] or "", reverse=True):
            company = companies.get(mention["key"])
            if not company:
                continue
            signal = mention["signal"]
            for tech in mention["technologies"]:
                key = technology_key(tech["term"])
                if not key:
                    continue
                entry = grouped.setdefault(key, {"key": key, "names": {}, "companies": {}, "signals": {}, "developments": {}, "points": []})
                entry["names"][tech["term"]] = entry["names"].get(tech["term"], 0) + 1
                holder = entry["companies"].setdefault(company["key"], {"key": company["key"], "name": company["name"], "trl": "",
                                                                         "trl_level": None, "date": "", "signals": set()})
                holder["signals"].add(signal["signal_card_id"])
                if tech["trl"] and not holder["trl"]:
                    holder["trl"], holder["trl_level"], holder["date"] = tech["trl"], trl_level(tech["trl"]), signal["date"]
                point = (signal["signal_card_id"], company["key"])
                if tech["trl"] and point not in {(p["signal_card_id"], p["company_key"]) for p in entry["points"]}:
                    entry["points"].append({"signal_card_id": signal["signal_card_id"], "company_key": company["key"], "company": company["name"],
                                            "date": signal["date"], "trl": tech["trl"], "trl_level": trl_level(tech["trl"])})
                timeline = entry["signals"].setdefault(signal["signal_card_id"], {**signal, "companies": []})
                if company["name"] not in timeline["companies"]:
                    timeline["companies"].append(company["name"])
                development = mention["development"]
                if development:
                    found = entry["developments"].setdefault(development["baseline_id"], {**development, "signals": set()})
                    found["signals"].add(signal["signal_card_id"])
                    if development["placement"] == "akkoord":
                        found["placement"] = "akkoord"
        technologies = {}
        for key, entry in grouped.items():
            names = sorted(entry["names"], key=lambda name: (-entry["names"][name], name.lower()))
            holders = [{**h, "signals": len(h["signals"])} for h in entry["companies"].values()]
            levels = {str(level): 0 for level in range(1, 10)} | {"onbekend": 0}
            for holder in holders:
                levels[str(holder["trl_level"]) if holder["trl_level"] else "onbekend"] += 1
            timeline = sorted(entry["signals"].values(), key=lambda s: s["date"] or "", reverse=True)
            technologies[key] = {
                "key": key, "term": names[0], "aliases": names[1:6],
                "company_count": len(holders), "signal_count": len(timeline),
                "last_date": next((s["date"] for s in timeline if s["date"]), ""),
                "trl_levels": levels,
                "companies": sorted(holders, key=lambda h: (-(h["trl_level"] or 0), -h["signals"], h["name"].lower())),
                "developments": sorted(({**d, "signals": len(d["signals"])} for d in entry["developments"].values()),
                                       key=lambda d: (d["placement"] != "akkoord", -d["signals"], d["title"])),
                "trl_points": sorted(entry["points"], key=lambda p: p["date"] or ""),
                "timeline": timeline,
            }
        return technologies

    @staticmethod
    def _company_summary(key: str, items: list[dict[str, Any]]) -> dict[str, Any]:
        names: dict[str, int] = {}
        roles: dict[str, int] = {}
        event_types: dict[str, int] = {}
        technologies: dict[str, dict[str, Any]] = {}
        developments: dict[str, dict[str, Any]] = {}
        connections: dict[str, dict[str, Any]] = {}
        signals: dict[str, dict[str, Any]] = {}
        evidence: list[dict[str, Any]] = []
        for item in sorted(items, key=lambda m: m["signal"]["date"] or "", reverse=True):
            signal, event = item["signal"], item["event"]
            names[item["name"]] = names.get(item["name"], 0) + 1
            roles[item["role"]] = roles.get(item["role"], 0) + 1
            event_types[event["type"]] = event_types.get(event["type"], 0) + 1
            for tech in item["technologies"]:
                tech_key = technology_key(tech["term"])
                if not tech_key:
                    continue
                found = technologies.setdefault(tech_key, {"key": tech_key, "term": tech["term"], "count": 0, "trl": "", "date": ""})
                found["count"] += 1
                if tech["trl"] and not found["trl"]:
                    found["trl"], found["date"] = tech["trl"], signal["date"]
            development = item["development"]
            if development:
                found = developments.setdefault(development["baseline_id"], {**development, "signals": 0})
                found["signals"] += 1
                if development["placement"] == "akkoord":
                    found["placement"] = "akkoord"
            for other in item["others"]:
                link = connections.setdefault(other["key"], {"key": other["key"], "name": other["name"], "dutch": other["dutch"],
                                                              "count": 0, "links": []})
                link["count"] += 1
                if len(link["links"]) < 5:
                    link["links"].append({"own_role": item["role"], "other_role": other["role"], "event_type": event["type"],
                                          "date": signal["date"], "signal_card_id": signal["signal_card_id"], "title": signal["title"]})
            if item["dutch"] and len(evidence) < 3:
                evidence.append({"reason": item["dutch_reason"], "passages": item["dutch_passages"][:2], "signal_card_id": signal["signal_card_id"],
                                 "title": signal["title"], "date": signal["date"]})
            entry = signals.setdefault(signal["signal_card_id"], {**signal, "roles": [], "events": []})
            if item["role"] not in entry["roles"]:
                entry["roles"].append(item["role"])
            if len(entry["events"]) < 3:
                entry["events"].append(event)
        timeline = sorted(signals.values(), key=lambda s: s["date"] or "", reverse=True)
        top = lambda counts: sorted(counts, key=lambda k: (-counts[k], k))
        return {
            "key": key,
            "name": top(names)[0],
            "aliases": top(names)[1:6],
            "signal_count": len(timeline),
            "last_date": next((s["date"] for s in timeline if s["date"]), ""),
            "roles": [{"value": role, "label": ROLE_LABELS[role], "count": roles[role]} for role in top(roles)],
            "event_types": [{"value": value, "label": EVENT_LABELS.get(value, value), "count": event_types[value]} for value in top(event_types)],
            "technologies": sorted(technologies.values(), key=lambda t: (-t["count"], t["term"].lower())),
            "developments": sorted(developments.values(), key=lambda d: (d["placement"] != "akkoord", -d["signals"], d["title"])),
            "connections": sorted(connections.values(), key=lambda c: (-c["count"], c["name"].lower())),
            "evidence": evidence,
            "timeline": timeline,
        }

    def company_index(self, filters: dict[str, Any]) -> dict[str, Any]:
        allowed = {"q", "role", "event_type", "technology", "sort", "limit", "offset"}
        if set(filters) - allowed:
            raise StorageValidationError("Onbekend filter voor de bedrijvenlijst.")
        role, event_type = filters.get("role") or "", filters.get("event_type") or ""
        if role and role not in ROLE_LABELS:
            raise StorageValidationError("Kies een geldige rol.")
        if event_type and event_type not in EVENT_LABELS:
            raise StorageValidationError("Kies een geldig soort gebeurtenis.")
        sort = filters.get("sort") or "signals"
        if sort not in {"signals", "recent", "name"}:
            raise StorageValidationError("Kies een geldige sortering.")
        try:
            limit, offset = int(filters.get("limit") or 50), int(filters.get("offset") or 0)
        except (TypeError, ValueError) as error:
            raise StorageValidationError("Limiet en positie moeten getallen zijn.") from error
        if not 1 <= limit <= 200 or offset < 0:
            raise StorageValidationError("Kies een limiet tussen 1 en 200.")
        query = str(filters.get("q") or "").strip().lower()[:120]
        technology = str(filters.get("technology") or "").strip().lower()[:120]
        companies = list(self._company_model()["companies"].values())
        roles, event_types, techs = {}, {}, {}
        selected = []
        for company in companies:
            haystack = " ".join([company["name"], *company["aliases"], *(t["term"] for t in company["technologies"])]).lower()
            if query and query not in haystack:
                continue
            if technology and technology not in {t["term"].lower() for t in company["technologies"]}:
                continue
            for item in company["roles"]:
                roles[item["value"]] = roles.get(item["value"], 0) + 1
            for item in company["event_types"]:
                event_types[item["value"]] = event_types.get(item["value"], 0) + 1
            for item in company["technologies"]:
                techs[item["term"]] = techs.get(item["term"], 0) + 1
            if role and role not in {item["value"] for item in company["roles"]}:
                continue
            if event_type and event_type not in {item["value"] for item in company["event_types"]}:
                continue
            selected.append(company)
        if sort == "name":
            selected.sort(key=lambda c: c["name"].lower())
        elif sort == "recent":
            selected.sort(key=lambda c: (c["last_date"], c["signal_count"]), reverse=True)
        else:
            selected.sort(key=lambda c: (-c["signal_count"], c["name"].lower()))
        rows = [{
            "key": c["key"], "name": c["name"], "aliases": c["aliases"], "signal_count": c["signal_count"], "last_date": c["last_date"],
            "main_role": c["roles"][0] if c["roles"] else None,
            "technologies": [t["term"] for t in c["technologies"][:3]],
            "development_count": sum(1 for d in c["developments"] if d["placement"] == "akkoord"),
            "connection_count": len(c["connections"]),
        } for c in selected[offset:offset + limit]]
        facet = lambda counts, labels=None: sorted(({"value": k, "label": (labels or {}).get(k, k), "count": v} for k, v in counts.items()),
                                                   key=lambda x: (-x["count"], x["label"]))
        return {
            "status": "ready",
            "total": len(selected),
            "all": len(companies),
            "facets": {"roles": facet(roles, ROLE_LABELS), "event_types": facet(event_types, EVENT_LABELS), "technologies": facet(techs)[:40]},
            "items": rows,
            "rule": "Een organisatie staat in de lijst als minstens één signaalkaart Nederlandse betrokkenheid vastlegt.",
            "model_calls": 0,
        }

    def company_detail(self, key: str) -> dict[str, Any] | None:
        """Eén bedrijf, of None als het niet in de lijst met Nederlandse bedrijven staat."""
        if not _KEY.match(key or ""):
            raise StorageValidationError("Onbekende bedrijfssleutel.")
        return self._company_model()["companies"].get(key)

    def technology_index(self, filters: dict[str, Any]) -> dict[str, Any]:
        allowed = {"q", "sort", "limit", "offset"}
        if set(filters) - allowed:
            raise StorageValidationError("Onbekend filter voor de technologielijst.")
        sort = filters.get("sort") or "companies"
        if sort not in {"companies", "signals", "recent", "name"}:
            raise StorageValidationError("Kies een geldige sortering.")
        try:
            limit, offset = int(filters.get("limit") or 50), int(filters.get("offset") or 0)
        except (TypeError, ValueError) as error:
            raise StorageValidationError("Limiet en positie moeten getallen zijn.") from error
        if not 1 <= limit <= 200 or offset < 0:
            raise StorageValidationError("Kies een limiet tussen 1 en 200.")
        query = str(filters.get("q") or "").strip().lower()[:120]
        technologies = list(self._company_model()["technologies"].values())
        selected = [t for t in technologies
                    if not query or query in " ".join([t["term"], *t["aliases"], *(c["name"] for c in t["companies"])]).lower()]
        if sort == "name":
            selected.sort(key=lambda t: t["term"].lower())
        elif sort == "recent":
            selected.sort(key=lambda t: (t["last_date"], t["signal_count"]), reverse=True)
        elif sort == "signals":
            selected.sort(key=lambda t: (-t["signal_count"], t["term"].lower()))
        else:
            selected.sort(key=lambda t: (-t["company_count"], -t["signal_count"], t["term"].lower()))
        rows = []
        for t in selected[offset:offset + limit]:
            known = [c["trl_level"] for c in t["companies"] if c["trl_level"]]
            rows.append({"key": t["key"], "term": t["term"], "aliases": t["aliases"], "company_count": t["company_count"],
                         "signal_count": t["signal_count"], "last_date": t["last_date"],
                         "trl_min": min(known) if known else None, "trl_max": max(known) if known else None,
                         "trl_unknown": t["trl_levels"]["onbekend"],
                         "companies": [c["name"] for c in t["companies"][:3]],
                         "development_count": sum(1 for d in t["developments"] if d["placement"] == "akkoord")})
        return {"status": "ready", "total": len(selected), "all": len(technologies), "items": rows,
                "rule": "Technologie die een signaalkaart noemt bij een Nederlands bedrijf, in dezelfde gebeurtenis.", "model_calls": 0}

    def technology_detail(self, key: str) -> dict[str, Any] | None:
        """Eén technologie, of None als geen Nederlands bedrijf haar noemt."""
        if not _KEY.match(key or ""):
            raise StorageValidationError("Onbekende technologiesleutel.")
        return self._company_model()["technologies"].get(key)
