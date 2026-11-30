"""Routes van de pagina Data: bronnen en artikelen, de eigen inname en de dagelijkse verwerking, bedrijven, technologieën en de graaf."""

from __future__ import annotations

from typing import Any

from . import graph_lab
from . import graph_nieuwkomers
from .article_batches import validate_id
from .http_routes import Router
from .source_scope_jev import MAX_BATCH as SCOPE_MAX_BATCH, SourceScopeError, procedure as scope_procedure
from .routes_invoer import require_empty, single_filters


def registreer(router: Router, app: Any) -> None:
    store = lambda: app.store  # noqa: E731 - tests vervangen de opslag na het maken van de server
    get, post = router.get, router.post

    get("/api/research/source-overview")(lambda r: r.send(200, store().get_source_overview(), cache_control="no-store"))

    @get("/api/research/source-articles")
    def _(r):
        r.send(200, store().list_source_articles(r.one("publisher"), r.one("scope"), r.one("has_card"), int(r.one("limit", 50)), int(r.one("offset", 0))),
               cache_control="no-store")

    get("/api/research/intake-overview")(lambda r: r.send(200, store().get_intake_overview(), cache_control="no-store"))

    @get("/api/research/intake-articles")
    def _(r):
        r.send(200, store().list_intake_articles({key: values[0] for key, values in r.query.items() if values}), cache_control="no-store")

    @get("/api/research/intake/feed")
    def _(r):
        filters = single_filters(r, {"source_id"}, "Kies precies één bron met source_id.")
        r.send(200, store().intake_feed_detail((filters.get("source_id") or [""])[0]), cache_control="no-store")

    @get("/api/research/intake/article")
    def _(r):
        filters = single_filters(r, {"record_key"}, "Kies precies één artikel met record_key.")
        r.send(200, store().intake_article_detail((filters.get("record_key") or [""])[0]), cache_control="no-store")

    @get("/api/research/intake/scope-procedure")
    def _(r):
        r.send(200, {"status": "ready", **scope_procedure(), "configured": app.source_scope.transport is not None, "model_calls": 0})

    @get("/api/research/intake/jev-runs/{run_id*}")
    def _(r):
        r.found(store().get_source_scope_jev_run(r.arg("run_id")), "Jev-run niet gevonden.",
                lambda run: {"status": "ready", **run, "model_calls": 0}, cache_control="no-store")

    get("/api/research/graph-lab")(lambda r: r.send(200, graph_lab.lees(store()), cache_control="no-store"))
    get("/api/research/graph-lab/nieuwkomers")(lambda r: r.send(200, graph_nieuwkomers.lees(store(), r.one("dagen")), cache_control="no-store"))

    get("/api/research/own-intake")(lambda r: r.send(200, app.own_intake.status(), cache_control="no-store"))

    @get("/api/research/companies")
    def _(r):
        filters = single_filters(r, {"q", "role", "event_type", "technology", "sort", "limit", "offset"}, "Onbekend of dubbel filter voor de bedrijvenlijst.")
        r.send(200, store().company_index({key: values[0] for key, values in filters.items()}), cache_control="no-store")

    get("/api/research/companies/{company_key}")(lambda r: r.found(
        store().company_detail(r.arg("company_key")), "Dit bedrijf staat niet in de lijst met Nederlandse bedrijven.",
        lambda company: {"status": "ready", "company": company, "model_calls": 0}, cache_control="no-store"))

    @get("/api/research/technologies")
    def _(r):
        filters = single_filters(r, {"q", "sort", "limit", "offset"}, "Onbekend of dubbel filter voor de technologielijst.")
        r.send(200, store().technology_index({key: values[0] for key, values in filters.items()}), cache_control="no-store")

    get("/api/research/technologies/{technology_key}")(lambda r: r.found(
        store().technology_detail(r.arg("technology_key")), "Geen Nederlands bedrijf noemt deze technologie.",
        lambda technology: {"status": "ready", "technology": technology, "model_calls": 0}, cache_control="no-store"))

    @get("/api/research/daily-intake")
    def _(r):
        r.send(200, app.daily_intake.status(), cache_control="no-store")

    get("/api/research/article-batches/{batch_id*}")(
        lambda r: r.found(store().get_article_batch(validate_id(r.arg("batch_id"))), "Batch niet gevonden."))

    @post("/api/research/intake/jev")
    def _(r):
        if set(r.payload) - {"record_key", "force"} or not isinstance(r.payload.get("record_key"), str):
            raise ValueError("Stuur record_key en optioneel force.")
        r.send(200, app.source_scope.run(r.payload["record_key"], force=bool(r.payload.get("force"))))

    @post("/api/research/intake/jev-batch")
    def _(r):
        payload = r.payload
        if set(payload) - {"record_keys", "selection", "limit", "force"}:
            raise ValueError("Stuur record_keys of selection, en optioneel limit en force.")
        limit = int(payload.get("limit") or 100)
        if not 1 <= limit <= SCOPE_MAX_BATCH:
            raise ValueError(f"Kies een batch van 1 tot {SCOPE_MAX_BATCH} artikelen.")
        if isinstance(payload.get("record_keys"), list):
            record_keys = [str(key) for key in payload["record_keys"]][:limit]
        else:
            record_keys = store().intake_selection(str(payload.get("selection") or "unscored"), limit)
        if app.source_scope.transport is None:
            raise SourceScopeError("Jev is niet geconfigureerd: OPENROUTER_API_KEY ontbreekt op de server.")
        if not record_keys:
            r.send(200, {"status": "empty", "message": "Geen artikelen voor deze selectie.", "model_calls": 0})
            return
        force = bool(payload.get("force"))
        r.send(202, {**app.start_job("intake-scope-jev", lambda progress: app.run_scope_batch(record_keys, force, progress)), "articles": len(record_keys)})

    post("/api/research/intake/labels")(lambda r: r.send(201, store().save_source_scope_label(r.payload)))

    @post("/api/research/article-batches")
    def _(r):
        if set(r.payload) != {"batch_id", "source_version_ids"}:
            raise ValueError("Stuur batch_id en de geselecteerde source_version_ids.")
        r.send(201, app.article_batches.start(r.payload["batch_id"], r.payload["source_version_ids"]))

    @post("/api/research/article-batches/{batch_id*}/resume")
    def _(r):
        require_empty(r.payload, "Hervatten gebruikt de al vastgelegde selectie en versies.")
        r.send(200, app.article_batches.resume(r.arg("batch_id")))

    @post("/api/research/daily-intake")
    def _(r):
        require_empty(r.payload, "Start de dagelijkse verwerking zonder extra invoer; de selectie volgt de bronvoorraad.")
        started = app.start_daily_intake("manual")
        r.send(202 if started.get("status") == "queued" else 200, started)

    @post("/api/research/own-intake")
    def _(r):
        if set(r.payload) - {"then_sync"} or not isinstance(r.payload.get("then_sync", True), bool):
            raise ValueError("Stuur een leeg object of alleen then_sync (true of false). De feeds staan in het bronregister.")
        started = app.start_own_intake("manual", bool(r.payload.get("then_sync", True)))
        r.send(202 if started.get("status") == "queued" else 200, started)

    @post("/api/research/own-intake/rescore")
    def _(r):
        if set(r.payload) - {"days", "apply"} or not isinstance(r.payload.get("days"), int) or not isinstance(r.payload.get("apply", False), bool):
            raise ValueError("Stuur days (aantal dagen) en optioneel apply (true of false).")
        if not r.payload.get("apply"):
            r.send(200, app.own_intake.rescore(r.payload["days"], apply=False))
            return
        started = app.start_own_intake_rescore(r.payload["days"])
        r.send(202 if started.get("status") == "queued" else 200, started)

    @post("/api/research/source-inventory")
    def _(r):
        require_empty(r.payload, "Start een inventaris zonder inhoudelijke records; de server leest de eigen inname.")
        r.send(201, {"status": "stored", **app.import_source_inventory()})
