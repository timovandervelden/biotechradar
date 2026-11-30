"""Routes van de pagina Beheer: het overzicht, de AI-stappen, de modelkeuze en de teksten die een beheerder wijzigt."""

from __future__ import annotations

from typing import Any
from urllib.parse import unquote

from . import model_presets
from .http_routes import Router
from .model_profiles import looks_like_secret


def registreer(router: Router, app: Any) -> None:
    store = lambda: app.store  # noqa: E731 - tests vervangen de opslag na het maken van de server
    get, post = router.get, router.post

    get("/api/admin")(lambda r: r.send(200, app.admin_overview()))
    get("/api/admin/model-presets")(lambda r: r.send(200, model_presets.overview(store()), cache_control="no-store"))
    get("/api/ai-overview")(lambda r: r.send(200, app.tester_ai_overview(), cache_control="no-store"))
    get("/api/admin/context/questions")(lambda r: r.send(200, store().list_context_library()))

    @post("/api/admin/context/questions/{rest*}")
    def _(r):
        parts = [unquote(item) for item in r.params["rest"].split("/") if item]
        if len(parts) != 3 or parts[2] not in {"versions", "freeze", "rollback"}:
            raise ValueError("Gebruik een contextvraagversie-, freeze- of rollback-route.")
        context_type, slot_number, action = parts
        try:
            slot_number = int(slot_number)
        except ValueError as error:
            raise ValueError("Een contextvraagplaats gebruikt nummer 1, 2 of 3.") from error
        if action == "versions":
            r.send(201, store().save_context_question_version(context_type, slot_number, r.payload))
        elif action == "freeze":
            r.send(200, store().freeze_context_question_version(context_type, slot_number, r.payload))
        else:
            r.send(200, store().rollback_context_question_version(context_type, slot_number, r.payload))

    @post("/api/admin/model-profiles/{step*}/versions")
    def _(r):
        step = r.arg("step").strip("/")
        if not step or "/" in step:
            raise ValueError("Gebruik een geldige AI-stap voor de modelconfiguratieroute.")
        r.send(201, {"status": "stored", **store().save_model_profile(step, r.payload)})

    @post("/api/admin/{key*}/versions")
    def _(r):
        key, payload = r.arg("key"), r.payload
        if key == "execution":
            if set(payload) != {"batch_size", "max_retries"}:
                raise ValueError("Stuur alleen batch_size en max_retries; vaste proceduretekst, schema en tools zijn niet via deze route bewerkbaar.")
            r.send(201, {"status": "stored", **store().save_execution_settings(payload["batch_size"], payload["max_retries"])})
            return
        allowed_prompt_fields = {"editable_text", "contract_version"} if key == "prompts_procedures" else {"editable_text"}
        if set(payload) - allowed_prompt_fields or "editable_text" not in payload:
            raise ValueError("Stuur alleen editable_text en, voor extractie, een ondersteunde contract_version; vaste proceduretekst, schema en tools zijn niet via deze route bewerkbaar.")
        for value in payload.values():
            if isinstance(value, str) and ("api_key" in value.lower() or looks_like_secret(value)):
                raise ValueError("Secrets horen niet in beheeropslag.")
        if key == "prompts_procedures" and "contract_version" in payload:
            result = store().save_admin_version(key, str(payload["editable_text"]), str(payload["contract_version"]))
        else:
            result = store().save_admin_version(key, str(payload["editable_text"]))
        r.send(201, {"status": "stored", **result})
