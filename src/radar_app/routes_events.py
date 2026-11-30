"""Routes voor events, identiteiten en onderzoeksobjecten. Geen scherm gebruikt deze routes; de code blijft."""

from __future__ import annotations

from typing import Any

from .http_routes import Router
from .routes_invoer import single_filters


def _truthy(value: str) -> bool:
    return value.lower() in {"1", "true", "yes"}


def registreer(router: Router, app: Any) -> None:
    store = lambda: app.store  # noqa: E731 - tests vervangen de opslag na het maken van de server
    get, post = router.get, router.post

    get("/api/research/objects/{key*}")(
        lambda r: r.found(store().get_object(r.arg("key")), "Onderzoeksobject niet gevonden.", lambda record: {"status": "ready", **record}))

    @get("/api/research/canonical-events")
    def _(r):
        historical = _truthy(r.one("historical", "0"))
        events = store().list_canonical_events(historical=historical, event_type=r.one("event_type"))
        r.send(200, {"status": "ready", "historical": historical, "events": events,
                     "counts": {"canonical_events": len(events), "event_mentions": sum(len(item["mentions"]) for item in events)}})

    get("/api/research/review-reassessment-marks")(lambda r: r.send(200, {"status": "ready", "marks": store().list_review_reassessment_marks(r.one("status"))}))

    @get("/api/research/identities")
    def _(r):
        filters = single_filters(r, {"object_type"}, "Kies hoogstens één soort objectidentiteit.")
        identities = store().list_entity_identities(filters.get("object_type", [None])[0])
        r.send(200, {"status": "ready", "identities": identities, "counts": {"identities": len(identities)}})

    get("/api/research/canonical-events/{event_id*}")(
        lambda r: r.found(store().get_canonical_event(r.arg("event_id"), historical=_truthy(r.one("historical", "0"))),
                          "Canoniek event niet gevonden.", lambda record: {"status": "ready", **record}))
    get("/api/research/event-link-proposals")(lambda r: r.send(200, {"status": "ready", "proposals": store().list_event_link_proposals(r.one("status"))}))
    get("/api/research/event-linking-runs")(lambda r: r.send(200, {"status": "ready", "runs": store().list_event_linking_runs()}))
    get("/api/research/event-reassessment-marks")(lambda r: r.send(200, {"status": "ready", "marks": store().list_event_reassessment_marks(r.one("status"))}))
    get("/api/research/identities/{identity_id*}")(
        lambda r: r.found(store().get_entity_identity(r.arg("identity_id"), historical=_truthy(r.one("historical", "0"))),
                          "Objectidentiteit niet gevonden.", lambda record: {"status": "ready", **record}))

    @get("/api/research/entity-mentions")
    def _(r):
        historical = _truthy(r.one("historical", "0"))
        mentions = store().list_entity_mentions(
            identity_id=r.one("identity_id"),
            object_type=r.one("object_type"),
            event_mention_id=r.one("event_mention_id"),
            historical=historical,
            include_candidates=r.one("include_candidates", "1").lower() not in {"0", "false", "no"},
        )
        r.send(200, {"status": "ready", "historical": historical, "mentions": mentions})

    get("/api/research/identity-reassessment-marks")(
        lambda r: r.send(200, {"status": "ready", "marks": store().list_identity_reassessment_marks(r.one("mention_id"))}))

    @post("/api/research/event-linking")
    def _(r):
        if set(r.payload) - {"event_mention_ids", "selection_basis"}:
            raise ValueError("Stuur optioneel event_mention_ids en selection_basis.")
        r.send(200, store().link_event_mentions(r.payload.get("event_mention_ids"), str(r.payload.get("selection_basis", "expliciet gestarte eventkoppeling"))))

    @post("/api/research/canonical-events/{event_id*}/merge")
    def _(r):
        if set(r.payload) != {"target_event_id", "reason"}:
            raise ValueError("Stuur target_event_id en reason.")
        r.send(200, store().merge_canonical_events(r.arg("event_id"), str(r.payload["target_event_id"]), str(r.payload["reason"])))

    @post("/api/research/canonical-events/{event_id*}/split")
    def _(r):
        if set(r.payload) != {"groups", "reason"}:
            raise ValueError("Stuur groups en reason.")
        r.send(200, store().split_canonical_event(r.arg("event_id"), r.payload["groups"], str(r.payload["reason"])))

    @post("/api/research/identities")
    def _(r):
        payload = r.payload
        if set(payload) - {"object_type", "preferred_name", "meaning", "provenance"} or "object_type" not in payload or "preferred_name" not in payload:
            raise ValueError("Stuur object_type, preferred_name en optioneel meaning/provenance.")
        result = store().create_entity_identity(str(payload["object_type"]), str(payload["preferred_name"]), str(payload.get("meaning", "UNKNOWN")),
                                                payload.get("provenance") or {})
        r.send(201, {"status": "created", **result})

    @post("/api/research/identities/merge")
    def _(r):
        if set(r.payload) != {"source_identity_id", "target_identity_id", "reason"}:
            raise ValueError("Stuur source_identity_id, target_identity_id en reason.")
        r.send(200, store().merge_entity_identities(str(r.payload["source_identity_id"]), str(r.payload["target_identity_id"]), str(r.payload["reason"])))

    @post("/api/research/identities/split")
    def _(r):
        if set(r.payload) != {"identity_id", "assignments", "reason"}:
            raise ValueError("Stuur identity_id, assignments en reason.")
        r.send(200, store().split_entity_identity(str(r.payload["identity_id"]), r.payload["assignments"], str(r.payload["reason"])))

    @post("/api/research/identities/{identity_id*}/versions")
    def _(r):
        if set(r.payload) != {"preferred_name", "meaning", "provenance"}:
            raise ValueError("Stuur preferred_name, meaning en provenance.")
        result = store().version_entity_identity(r.arg("identity_id"), str(r.payload["preferred_name"]), str(r.payload["meaning"]), r.payload["provenance"])
        r.send(201, {"status": "stored", **result})

    @post("/api/research/identities/{identity_id*}/aliases")
    def _(r):
        payload = r.payload
        if set(payload) - {"alias", "rationale", "evidence_refs", "provenance", "source_mention_id"} or not {"alias", "rationale", "evidence_refs", "source_mention_id"}.issubset(payload):
            raise ValueError("Stuur alias, rationale, evidence_refs en source_mention_id.")
        result = store().add_entity_alias(r.arg("identity_id"), str(payload["alias"]), str(payload["rationale"]), payload["evidence_refs"],
                                          payload.get("provenance") or {}, payload.get("source_mention_id"))
        r.send(201, {"status": "stored", **result})

    @post("/api/research/entity-mentions/{mention_id*}/candidate")
    def _(r):
        payload = r.payload
        if set(payload) - {"identity_id", "candidate_label", "rationale", "evidence_refs"} or "rationale" not in payload:
            raise ValueError("Stuur rationale en optioneel identity_id, candidate_label en evidence_refs.")
        r.send(200, store().propose_entity_link(r.arg("mention_id"), payload.get("identity_id"), str(payload["rationale"]),
                                                payload.get("candidate_label"), payload.get("evidence_refs")))

    @post("/api/research/entity-mentions/{mention_id*}/confirm")
    def _(r):
        payload = r.payload
        if set(payload) - {"identity_id", "reason", "evidence_refs", "alias", "alias_provenance"} or not {"identity_id", "reason", "evidence_refs"}.issubset(payload):
            raise ValueError("Stuur identity_id, reason en evidence_refs.")
        r.send(200, store().confirm_entity_link(r.arg("mention_id"), str(payload["identity_id"]), str(payload["reason"]), payload["evidence_refs"],
                                                payload.get("alias"), payload.get("alias_provenance") or {}))

    @post("/api/research/entity-mentions/{mention_id*}/detach")
    def _(r):
        if set(r.payload) != {"reason"}:
            raise ValueError("Stuur reason.")
        r.send(200, store().detach_entity_link(r.arg("mention_id"), str(r.payload["reason"])))

    @post("/api/research/test-content")
    def _(r):
        if not app.config.test_content_route_enabled:
            r.error(404, "Route niet gevonden.")
            return
        if set(r.payload) != {"object_key", "object_type", "content", "provenance"}:
            raise ValueError("Stuur object_key, object_type, content en provenance.")
        record = store().save_test_content(str(r.payload["object_key"]), str(r.payload["object_type"]), r.payload["content"], r.payload["provenance"])
        r.send(201, {"status": "stored", **record})
