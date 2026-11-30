"""Routes van de pagina Ontwikkelingen: gevolgde ontwikkelingen en voorstellen, de plaatsing van signalen, en Onder de radar (groepen en vensters)."""

from __future__ import annotations

from datetime import date
from typing import Any

from .ontwikkelingen.baseline import seed_demo
from .ontwikkelingen.teksten import werk_bij as werk_teksten_bij
from .http_routes import Router
from .routes_invoer import require_empty, single_filters


def registreer(router: Router, app: Any) -> None:
    store = lambda: app.store  # noqa: E731 - tests vervangen de opslag na het maken van de server
    get, post = router.get, router.post

    @get("/api/research/followed-developments")
    def _(r):
        since = r.one("since")
        r.send(200, app.followed.overview(date.fromisoformat(since) if since else None), cache_control="no-store")

    get("/api/research/placements")(lambda r: r.send(200, app.placements.overview(), cache_control="no-store"))

    @post("/api/research/baselines/demo")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(201, seed_demo(store()))

    @post("/api/research/followed-developments/propose")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(202, app.start_job("baseline-proposal", lambda progress: app.followed.propose(progress)))

    @post("/api/research/followed-developments/define-missing")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(202, app.start_job("codebook-define", lambda progress: app.followed.define_missing(progress)))

    @post("/api/research/followed-developments/retire-demo")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(201, app.followed.retire_demo())

    post("/api/research/followed-developments/{baseline_id}/validate")(lambda r: r.send(201, app.followed.validate(r.arg("baseline_id"), r.payload)))
    post("/api/research/followed-developments/{baseline_id}/edit")(lambda r: r.send(201, app.followed.edit(r.arg("baseline_id"), r.payload)))
    post("/api/research/followed-developments/{baseline_id}/retire")(lambda r: r.send(201, app.followed.retire(r.arg("baseline_id"), r.payload)))

    @post("/api/research/followed-developments/bepaal-opgaven")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(202, app.start_job("opgaven-jev", lambda progress: app.followed.bepaal_opgaven(None, progress)))

    @post("/api/research/followed-developments/bepaal-beleid")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(202, app.start_job("beleid-jev", lambda progress: app.followed.bepaal_beleid(progress)))

    @post("/api/research/followed-developments/bereid-briefing")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(202, app.start_job("briefing-jev", lambda progress: app.followed.bereid_briefing(progress)))

    @post("/api/research/followed-developments/{baseline_id}/bepaal-opgaven")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(201, app.followed.bepaal_opgaven(r.arg("baseline_id")))
    post("/api/research/followed-developments/{baseline_id}/voeg-samen")(lambda r: r.send(201, app.followed.voeg_samen(r.arg("baseline_id"), r.payload)))

    @post("/api/research/followed-developments/teksten")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(202, app.start_job("teksten", lambda progress: werk_teksten_bij(app.followed, progress=progress)))

    @post("/api/research/followed-developments/{baseline_id}/teksten")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        baseline_id = r.arg("baseline_id")
        r.send(202, app.start_job(f"teksten-{baseline_id}", lambda progress: werk_teksten_bij(app.followed, [baseline_id], progress=progress)))

    @post("/api/research/followed-developments/{baseline_id}/beschrijf")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(201, app.followed.beschrijf(r.arg("baseline_id")))

    @post("/api/research/followed-developments/{baseline_id}/bakscore")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        r.send(201, app.followed.bakscore_bepalen(r.arg("baseline_id")))

    @get("/api/research/groepen")
    def _(r):
        filters = {k: v[0] for k, v in single_filters(r, {"soort", "deelopgave", "q", "status"}, "Onbekend of dubbel filter voor de groepen.").items()}
        r.send(200, app.groepen.overview(soort=filters.get("soort") or None, deelopgave=filters.get("deelopgave") or None,
                                         q=filters.get("q") or None, status=filters.get("status") or None))

    @post("/api/research/groepen/{groep_id}/vraag-voorstel")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        groep_id = r.arg("groep_id")
        r.send(202, app.start_job("placement", lambda progress: app.groepen.vraag_voorstel(groep_id, progress)))

    get("/api/research/onder-radar/vensters")(lambda r: r.send(200, app.onder_radar.vensters(), cache_control="no-store"))
    post("/api/research/onder-radar/oordeel")(lambda r: r.send(201, app.onder_radar.oordeel(r.payload)))

    post("/api/research/groepen/{groep_id}/hang-onder")(lambda r: r.send(201, app.groepen.hang_onder(r.arg("groep_id"), r.payload)))
    post("/api/research/groepen/{groep_id}/parkeer")(lambda r: r.send(201, app.groepen.parkeer(r.arg("groep_id"), r.payload)))
    post("/api/research/groepen/{groep_id}/heropen")(lambda r: r.send(201, app.groepen.heropen(r.arg("groep_id"), r.payload)))
    post("/api/research/groepen/{groep_id}/wijs-af")(lambda r: r.send(201, app.groepen.wijs_af(r.arg("groep_id"), r.payload)))

    @post("/api/research/placements/check")
    def _(r):
        if set(r.payload) - {"scope"} or r.payload.get("scope", "nieuw") not in {"nieuw", "bak"}:
            raise ValueError("Stuur alleen scope: nieuw of bak.")
        scope = r.payload.get("scope", "nieuw")
        if scope == "bak":
            r.send(202, app.start_job("placement", lambda progress: app.placements.recheck_bin(progress)))
        else:
            r.send(202, app.start_job("placement", lambda progress: app.placements.check(scope="nieuw", progress=progress)))

    post("/api/research/placements/decisions")(lambda r: r.send(201, app.placements.decide_many(r.payload)))
    post("/api/research/placements/same-event")(lambda r: r.send(201, app.placements.mark_same_event(r.payload)))
