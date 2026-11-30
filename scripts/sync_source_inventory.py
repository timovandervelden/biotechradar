"""Haal de feeds op met de eigen inname en werk daarna de bronvoorraad bij."""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_ENDPOINT = "http://127.0.0.1:8130/api/research/source-inventory"


def sync_source_inventory(endpoint: str | None = None, *, timeout_seconds: int = 300) -> dict[str, Any]:
    """Vraag de draaiende radar de bronvoorraad bij te werken uit de eigen inname."""
    target = (endpoint or os.environ.get("RADAR_NEW_PIPELINE_SOURCE_SYNC_URL") or DEFAULT_ENDPOINT).strip()
    if not target:
        raise ValueError("RADAR_NEW_PIPELINE_SOURCE_SYNC_URL mag niet leeg zijn.")
    request = Request(
        target,
        data=b"{}",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read().decode("utf-8", errors="replace")
            status = response.status
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:800]
        raise RuntimeError(f"De broninventaris-sync gaf HTTP {error.code}: {detail}") from error
    except (URLError, TimeoutError) as error:
        raise RuntimeError("De broninventaris-sync kon de nieuwe pipeline niet bereiken.") from error
    try:
        result = json.loads(raw)
    except json.JSONDecodeError as error:
        raise RuntimeError("De broninventaris-sync gaf geen geldige JSON terug.") from error
    if status not in {200, 201} or not isinstance(result, dict) or result.get("status") != "stored":
        raise RuntimeError("De broninventaris-sync heeft geen opgeslagen resultaat bevestigd.")
    return result


def _post_json(url: str, payload: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
    request = Request(url, data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST")
    with urlopen(request, timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def _get_json(url: str, timeout_seconds: int) -> dict[str, Any]:
    with urlopen(Request(url, headers={"Accept": "application/json"}), timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def run_own_intake(sync_endpoint: str | None = None, *, max_wait_seconds: int | None = None) -> dict[str, Any]:
    """Haal eerst alle actieve feeds op. Een fout hier houdt de synchronisatie van de bronvoorraad niet tegen."""
    target = (sync_endpoint or os.environ.get("RADAR_NEW_PIPELINE_SOURCE_SYNC_URL") or DEFAULT_ENDPOINT).strip()
    base = target.rsplit("/api/research/", 1)[0]
    # Met alle feeds en Jina Reader duurt de eerste run langer dan een kwartier.
    try:
        if max_wait_seconds is None:
            try:
                max_wait_seconds = int(os.environ.get("RADAR_OWN_INTAKE_MAX_WAIT_SECONDS", "3600") or 3600)
            except ValueError:
                raise ValueError("RADAR_OWN_INTAKE_MAX_WAIT_SECONDS moet een geheel aantal seconden zijn.") from None
        started = _post_json(f"{base}/api/research/own-intake", {"then_sync": False}, 30)
        if started.get("status") != "queued":
            return {"status": started.get("status"), "message": started.get("message")}
        deadline = time.monotonic() + max_wait_seconds
        while time.monotonic() < deadline:
            job = _get_json(f"{base}/api/research/jobs/{started['job_id']}", 30)
            if job.get("status") == "succeeded":
                intake = (job.get("result") or {}).get("intake") or {}
                return {"status": intake.get("status"), "totals": intake.get("totals")}
            if job.get("status") == "failed":
                return {"status": "failed", "error": job.get("error")}
            time.sleep(3)
        return {"status": "timeout"}
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError) as error:
        return {"status": "failed", "error": str(error)[:300]}


def _safe_summary(result: dict[str, Any]) -> dict[str, Any]:
    summary = result.get("summary") or {}
    source = result.get("source") or {}
    return {
        "sync_run_id": result.get("sync_run_id"),
        "run_id": result.get("run_id"),
        "source_kind": source.get("source_kind"),
        "database_id": source.get("database_id"),
        "population_count": summary.get("population_count"),
        "last_source_version_id": summary.get("last_source_version_id"),
        "new_versions": summary.get("new_versions"),
        "unchanged_versions": summary.get("unchanged_versions"),
        "changed_records": summary.get("changed_records"),
        "technical_duplicates": summary.get("technical_duplicates"),
    }


if __name__ == "__main__":
    print(json.dumps({"own_intake": run_own_intake()}, ensure_ascii=False), file=sys.stderr)
    print(json.dumps(_safe_summary(sync_source_inventory()), ensure_ascii=False))
