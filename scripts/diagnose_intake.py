"""Alleen-lezen diagnose van de inname op de VPS, via de openbare route.

Laat zien wanneer de laatste synchronisatie en dagelijkse verwerking draaiden, wat ze opleverden en wat de
nieuwste signalen zijn. Start nooit iets. Gebruik: python scripts/diagnose_intake.py --site https://biotechradar.pages.dev
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any


def get(site: str, path: str) -> tuple[int, Any]:
    request = urllib.request.Request(site.rstrip("/") + path, headers={"Accept": "application/json", "User-Agent": "radar-diagnose"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")[:500]
        return error.code, {"error": body}
    except Exception as error:  # noqa: BLE001 - diagnose: toon iedere fout
        return 0, {"error": f"{type(error).__name__}: {error}"}


def short_list(items: Any, limit: int = 5) -> Any:
    return items[:limit] if isinstance(items, list) else items


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", default="https://biotechradar.pages.dev")
    parser.add_argument("--gap", action="store_true", help="Extra: kaarten per dag, backlog zonder kaart, binnenkomst per dag, Tweede Kamer")
    args = parser.parse_args()
    report: dict[str, Any] = {}
    status, info = get(args.site, "/api/public-info")
    report["vps_revision"] = info.get("revision") if isinstance(info, dict) else None
    status, daily = get(args.site, "/api/research/daily-intake")
    if status == 200:
        report["daily_intake"] = {key: daily.get(key) for key in
                                  ("today", "auto", "limit", "used_today", "remaining_today", "pending", "fresh_pending", "max_age_days", "skipped",
                                   "running", "triage_configured", "progress")}
        report["daily_runs"] = [{
            "started_at": run.get("started_at"), "finished_at": run.get("finished_at"), "status": run.get("status"), "trigger": run.get("trigger"),
            "intake_date": run.get("intake_date"), "selected": len(run.get("selected") or []), "carded": len(run.get("carded") or []),
            "triaged": len(run.get("triaged") or []), "failed": len(run.get("failed") or []),
            "failed_examples": short_list(run.get("failed"), 3), "note": run.get("note"), "error": run.get("error"),
        } for run in (daily.get("runs") or [])[:4]]
        # Fouttypen per run: getallen in de tekst vervangen, zodat gelijke fouten samen tellen.
        import re
        report["failure_reasons"] = []
        for run in (daily.get("runs") or [])[:4]:
            counts: dict[str, int] = {}
            for item in run.get("failed") or []:
                reason = re.sub(r"\d+", "N", str(item.get("reason") or item.get("error") or "onbekend"))[:160]
                key = f"{item.get('step')}: {reason}"
                counts[key] = counts.get(key, 0) + 1
            report["failure_reasons"].append({"intake_date": run.get("intake_date"),
                                              "reasons": dict(sorted(counts.items(), key=lambda kv: -kv[1]))})
        report["failed_example_full"] = ((daily.get("runs") or [{}])[0].get("failed") or [None])[0]
    else:
        report["daily_intake_error"] = {"status": status, **(daily if isinstance(daily, dict) else {})}
    status, overview = get(args.site, "/api/research/intake-overview")
    if status == 200:
        report["last_sync"] = overview.get("last_sync")
        report["arrivals_last_days"] = [{key: day.get(key) for key in ("day", "total", "in_scope")} for day in (overview.get("daily") or [])[-7:]]
        report["totals"] = {key: (overview.get("totals") or {}).get(key) for key in ("articles", "last_24h", "last_24h_in_scope")}
    else:
        report["overview_error"] = {"status": status, **(overview if isinstance(overview, dict) else {})}
    for basis in ("published", "arrival"):
        status, feed = get(args.site, f"/api/research/signal-feed?basis={basis}&sort=date_desc&limit=5&offset=0")
        items = feed.get("items") if isinstance(feed, dict) else None
        report[f"signal_feed_{basis}"] = {"status": status, "total": feed.get("total") if isinstance(feed, dict) else None,
                                          "newest": [{key: item.get(key) for key in ("published_at", "arrived_at", "title")} for item in (items or [])[:5]],
                                          **({"error": feed.get("error")} if isinstance(feed, dict) and feed.get("error") else {})}
    status, overview_ai = get(args.site, "/api/ai-overview")
    report["ai_steps"] = [{key: step.get(key) for key in ("step", "status", "model_id", "model_status", "configuration_version", "provider", "provider_route", "settings")}
                          for step in (overview_ai.get("steps") or [])] if isinstance(overview_ai, dict) else {"status": status}
    progress = (daily.get("progress") or {}) if isinstance(daily, dict) else {}
    report["failed_run_structure"] = [describe_run(args.site, run_id) for run_id in (progress.get("failed_run_ids") or [])[:3]]
    if args.gap:
        report["gap"] = gap_report(args.site)
    print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    # De samenvatting gaat naar stderr: stdout blijft één JSON-document voor tests en scripts; het Actions-log toont beide.
    print("\n=== SAMENVATTING ===", file=sys.stderr)
    print(json.dumps(summary(report), indent=1, ensure_ascii=False, default=str), file=sys.stderr)
    return 0


def summary(report: dict[str, Any]) -> dict[str, Any]:
    """Korte stand voor het einde van het log: versie, daglimiet, voortgang, budget, laatste rondes en nieuwste kaarten."""
    daily = report.get("daily_intake") or {}
    progress = daily.get("progress") or {}
    return {
        "vps_revision": report.get("vps_revision"),
        "daily_intake": {key: daily.get(key) for key in ("running", "used_today", "remaining_today", "pending", "fresh_pending")},
        "progress": {key: progress.get(key) for key in ("since", "run_status", "attempts", "cards_saved", "budget", "errors")},
        "attempts_by_provider_3_days": progress.get("attempts_by_provider_3_days"),
        "latest_runs": [{key: run.get(key) for key in ("started_at", "finished_at", "status", "intake_date", "selected", "carded", "failed", "note")}
                        for run in (report.get("daily_runs") or [])[:3]],
        "failure_reasons_latest": (report.get("failure_reasons") or [{}])[0],
        "signal_feed_total": (report.get("signal_feed_arrival") or {}).get("total"),
        "newest_cards": (report.get("signal_feed_arrival") or {}).get("newest"),
        "arrivals_last_days": (report.get("arrivals_last_days") or [])[-4:],
    }


DEFAULT_OUTCOMES = {"haakt_aan", "onvoldoende_informatie", "niet_getrieerd"}  # standaardweergave van Signalen (radar.js)


def paged(site: str, path: str, key: str, limit: int = 200, pages: int = 4) -> tuple[int | None, list[dict[str, Any]]]:
    """Haal meerdere pagina's op; geeft (totaal, rijen)."""
    rows: list[dict[str, Any]] = []
    total = None
    for page in range(pages):
        status, data = get(site, f"{path}&limit={limit}&offset={page * limit}")
        if status != 200 or not isinstance(data, dict):
            return total, rows + [{"error": f"{status} {str(data)[:120]}"}]
        total = data.get("total", total)
        batch = data.get(key) or []
        rows.extend(batch)
        if len(batch) < limit or (total is not None and len(rows) >= total):
            break
    return total, rows


def gap_report(site: str) -> dict[str, Any]:
    """Waar zit het gat? Kaarten per dag, wat de standaardweergave toont, de backlog en de binnenkomst per dag."""
    out: dict[str, Any] = {}
    since = (datetime.now(timezone.utc) - timedelta(days=15)).date().isoformat()

    # 1. Kaarten per dag, op publicatiedatum en op binnenkomst. 'standaard' = regio Nederland en de drie standaarduitkomsten.
    for basis, field in (("published", "published_at"), ("arrival", "arrived_at")):
        total, items = paged(site, f"/api/research/signal-feed?basis={basis}&sort=date_desc&date_from={since}", "items")
        per_day: dict[str, Counter] = {}
        for item in items:
            if "error" in item:
                out[f"cards_by_{basis}_error"] = item["error"]
                continue
            day = str(item.get(field) or "onbekend")[:10]
            counter = per_day.setdefault(day, Counter())
            region = (item.get("region") or {}).get("scope") or "onbekend"
            outcome = (item.get("triage") or {}).get("outcome")
            counter["totaal"] += 1
            counter[f"regio_{region}"] += 1
            if region == "nl" and outcome in DEFAULT_OUTCOMES:
                counter["standaardweergave"] += 1
        out[f"cards_by_{basis}_day"] = {"total_in_period": total, "days": {day: dict(per_day[day]) for day in sorted(per_day)}}

    # 2. Backlog: artikelen binnen scope zonder kaart, per publicatiedag.
    total, rows = paged(site, "/api/research/source-articles?scope=in_scope&has_card=no", "articles", pages=3)
    days = Counter(str(row.get("published_at") or "onbekend") for row in rows if "error" not in row)
    out["backlog_in_scope_without_card"] = {
        "total": total,
        "per_published_day_recent": {day: days[day] for day in sorted(days, reverse=True)[:16]},
        "text_status": dict(Counter(row.get("text_status") for row in rows if "error" not in row)),
        "top_publishers": dict(Counter(row.get("publisher") for row in rows if "error" not in row).most_common(8)),
    }

    # 3. Binnenkomst per dag: wanneer is een artikel gepubliceerd dat vandaag binnenkwam? Een grote bak met oude data wijst op laat ophalen.
    arrivals = {}
    for offset in range(8, -1, -1):
        day = (datetime.now(timezone.utc) - timedelta(days=offset)).date().isoformat()
        total, rows = paged(site, f"/api/research/intake-articles?arrived_on={day}&sort=published", "articles", pages=2)
        rows = [row for row in rows if "error" not in row]
        arrivals[day] = {
            "total": total,
            "in_scope": sum(1 for row in rows if row.get("scope") == "in_scope"),
            "published_days": dict(sorted(Counter(str(row.get("published_at") or "onbekend")[:10] for row in rows).items(), reverse=True)[:6]),
            "sources": dict(Counter(row.get("feed_name") for row in rows).most_common(4)),
        }
    out["arrivals_by_day"] = arrivals

    # 4. Tweede Kamer: komt er iets binnen en wat is de scope?
    status, feed = get(site, "/api/research/intake/feed?source_id=v5_tweedekamer_eiwit_biotech")
    if status == 200 and isinstance(feed, dict):
        out["tweede_kamer"] = {
            "feed": {key: (feed.get("feed") or {}).get(key) for key in ("id", "name", "status", "type")},
            "counts": feed.get("counts"), "health": feed.get("health"),
            "first_published": feed.get("first_published"), "last_published": feed.get("last_published"), "last_arrived": feed.get("last_arrived"),
            "own_history": (feed.get("own_history") or [])[:4] if isinstance(feed.get("own_history"), list) else feed.get("own_history"),
            "newest_articles": [{key: item.get(key) for key in ("title", "published_at", "arrived_at", "scope", "reason_key", "signal_card_id")}
                                for item in (feed.get("articles") or [])[:8]],
        }
    else:
        out["tweede_kamer"] = {"status": status, **(feed if isinstance(feed, dict) else {})}
    return out


def describe_run(site: str, run_id: str) -> dict[str, Any]:
    """Vorm van een mislukte extractie: welke passages de invoer had en hoe het modelantwoord is opgebouwd."""
    status, run = get(site, f"/api/research/signal-card-runs/{run_id}")
    if status != 200 or not isinstance(run, dict):
        return {"run_id": run_id, "status": status}
    frozen = run.get("frozen_input") or {}
    passage_ids = [p.get("id") for p in frozen.get("passages") or [] if isinstance(p, dict)]
    raw = run.get("raw_response")
    if isinstance(raw, dict) and raw.get("_format") == "bounded-source-chunk-v1":
        output, text = raw.get("model_output"), None
    else:
        content = raw.get("content") if isinstance(raw, dict) else raw
        output, text = (content, None) if isinstance(content, dict) else (None, content)
        if isinstance(text, str):
            try:
                output = json.loads(text)
            except json.JSONDecodeError:
                pass
    described: dict[str, Any] = {
        "run_id": run_id, "run_status": run.get("status"), "error": run.get("error"),
        "attempt_errors": [a.get("error") for a in run.get("attempts") or []][-4:],
        "schema_version": frozen.get("schema_version"), "chunked": bool(frozen.get("chunked_execution")),
        "model": {key: (frozen.get("model") or {}).get(key) for key in ("id", "model_id", "provider", "max_output_tokens", "reasoning_effort")}
        if isinstance(frozen.get("model"), dict) else frozen.get("model"),
        "configuration": {key: (frozen.get("configuration") or {}).get(key) for key in ("max_output_tokens", "max_retries", "reasoning_effort")},
        "passages": {"count": len(passage_ids), "first": passage_ids[:4], "last": passage_ids[-2:]},
        "raw_type": type(raw).__name__, "raw_keys": sorted(raw)[:12] if isinstance(raw, dict) else None,
    }
    if isinstance(output, dict):
        assessment = output.get("source_assessment")
        described.update({
            "output_keys": sorted(output),
            "coverage": output.get("coverage"),
            "document_type": assessment.get("document_type") if isinstance(assessment, dict) else assessment,
        })
    elif isinstance(text, str):
        described["text_start"] = text[:300]
        described["text_end"] = text[-200:]
    return described


if __name__ == "__main__":
    raise SystemExit(main())
