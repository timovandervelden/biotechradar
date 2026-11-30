"""HTTP-grens van de eerste nieuwe Radar-runtime."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from contextvars import copy_context
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from .configuration import RadarConfig
from .public_model_budget import PUBLIC_REQUEST
from .beleid import Beleid
from .briefing_lab import BriefingLab, duiding_invoer
from .ontwikkelingen.plaatsing import PLACEMENT_INSTRUCTIONS, PLACEMENT_PROCEDURE, PLACEMENT_TASK, PATTERN_TASK, SignalPlacementService
from .ontwikkelingen.definitie import CODEBOOK_VERSION, DISCOVERY_INSTRUCTIONS, DISCOVERY_PROCEDURE
from .ontwikkelingen.ontwikkeling import FollowedDevelopments
from .ontwikkelingen.teksten import werk_bij as werk_teksten_bij
from .ontwikkelingen.groepen import SignalGroups
from .ontwikkelingen.vensters import OnderRadar
from .signaal_inhoud import SignaalInhoud
from .signal_triage import SignalTriage, SignalTriageError, SignalTriageValidationError
from .article_batches import ArticleBatches
from .http_routes import Request, Router
from .model_profiles import public_step_profile
from .server_routes import register_routes
from .signal_extraction import ExtractionSettings, SignalCardExtractor
from .signaalkaart_contract import supported_extraction_contracts
from . import source_register
from .own_intake import OwnIntake, enabled as own_intake_enabled, merge_into_inventory, own_inventory
from .daily_intake import DailyIntake, auto_enabled as daily_intake_auto_enabled, catch_up_enabled as daily_intake_catch_up_enabled
from .source_scope_jev import SourceScopeError, SourceScopeJev, SourceScopeValidationError
from .statussen import JobStatus
from .storage_jobs import HEARTBEAT_SECONDS
from .storage_definitions import ZONDER_BEHEERKAART
from .storage import ADMIN_SECTIONS, ProcessingBusyError, ResearchStore, StorageBudgetError, StorageConflictError, StorageError, StorageValidationError
from .step_errors import StepBudgetError, StepError, StepTransportUncertain, StepValidationError


log = logging.getLogger(__name__)

PUBLIC_SITE_ORIGIN = "https://biotechradar.pages.dev"
PRIVATE_APP_ORIGIN = "https://radar-vps.voorbeeld.ts.net:10000"
PROXY_ISSUER = "radar-public-proxy"
PROXY_SIGN_HEADER = "X-Radar-Proxy-Sign"
PROXY_TOKEN_MAX_SECONDS = 300


def _proxy_signature_problem(token: str | None, secret: str | None, *, now: int | None = None) -> str | None:
    """Geef None bij een geldige handtekening van de publieke proxy, anders een korte code voor de oorzaak.

    De code bevat nooit het geheim of een deel ervan. Een verlopen of te lang geldig token meldt de code pas
    nadat de handtekening klopt, dus wie het geheim niet kent, leert alleen dat de handtekening niet klopt.
    """
    if not secret:
        return "geen_geheim_op_server"
    if not token:
        return "handtekening_ontbreekt"
    try:
        encoded_header, encoded_payload, encoded_signature = token.split(".")
        signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
        signature = base64.urlsafe_b64decode(encoded_signature + "=" * (-len(encoded_signature) % 4))
        expected = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(signature, expected):
            return "geheim_wijkt_af"
        header = json.loads(base64.urlsafe_b64decode(encoded_header + "=" * (-len(encoded_header) % 4)))
        payload = json.loads(base64.urlsafe_b64decode(encoded_payload + "=" * (-len(encoded_payload) % 4)))
        if not isinstance(header, dict) or header.get("alg") != "HS256" or not isinstance(payload, dict):
            return "handtekening_onleesbaar"
        if payload.get("iss") != PROXY_ISSUER:
            return "uitgever_onbekend"
        current = int(time.time()) if now is None else now
        expires = payload.get("exp")
        if not isinstance(expires, int) or isinstance(expires, bool):
            return "handtekening_onleesbaar"
        if current >= expires:
            return "verlopen_klok_wijkt_af"
        if expires > current + PROXY_TOKEN_MAX_SECONDS:
            return "te_lang_geldig"
        return None
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError, base64.binascii.Error):
        return "handtekening_onleesbaar"


def _valid_proxy_signature(token: str | None, secret: str | None, *, now: int | None = None) -> bool:
    """Controleer de HS256-handtekening van de publieke proxy (Cloudflare Pages) zonder tokens op te slaan."""
    return _proxy_signature_problem(token, secret, now=now) is None


def _uncertain_transport_payload(error: Exception) -> dict[str, Any]:
    payload = {"status": "uncertain", "run_id": getattr(error, "run_id", None), "error": str(error)}
    diagnosis = getattr(error, "provider_diagnosis", None)
    if isinstance(diagnosis, dict):
        payload["provider_diagnosis"] = diagnosis
    return payload


def error_response(error: BaseException) -> tuple[int, dict[str, Any]] | None:
    """Vertaal een bekende fout naar HTTP-status en inhoud. Onbekende fouten: None."""
    if isinstance(error, StepTransportUncertain):
        return 502, _uncertain_transport_payload(error)
    if isinstance(error, (StorageBudgetError, StorageConflictError, ProcessingBusyError, StepBudgetError)):
        status = 409
    elif isinstance(error, (StorageValidationError, StepValidationError, ValueError)):
        status = 400
    elif isinstance(error, (StepError, StorageError)):
        status = 503
    elif isinstance(error, OSError):
        return 500, {"status": "blocked_request", "error": "De runtimebestanden konden niet worden gelezen."}
    else:
        return None
    return status, {"status": "blocked_request", "error": str(error)}


class RadarApplication:
    def __init__(
        self,
        config: RadarConfig,
        store: ResearchStore | None = None,
        model_transport=None,
        extraction_settings: ExtractionSettings | None = None,
        jev_transport=None,
        own_intake_fetcher=None,
    ):
        self.config = config
        self.model_transport = model_transport
        self.store = store or ResearchStore(config)
        self.require_managed_model_profiles = bool(getattr(extraction_settings, "admin_profile_required", False))
        self.signal_extractor = SignalCardExtractor(self.store, model_transport, extraction_settings, require_managed_model_profiles=self.require_managed_model_profiles)
        self.article_batches = ArticleBatches(self.store, self.signal_extractor)
        self.signal_triage = SignalTriage(self.store, jev_transport)
        self.source_scope = SourceScopeJev(self.store, jev_transport, source_register.feed)
        self.placements = SignalPlacementService(self.store, model_transport, lambda: self.signal_extractor.settings.profile(), require_managed=self.require_managed_model_profiles,
                                                 jev_transport=jev_transport)
        self.followed = FollowedDevelopments(self.store, self.placements, model_transport, lambda: self.signal_extractor.settings.profile(), require_managed=self.require_managed_model_profiles,
                                             jev_transport=jev_transport, duiding_invoer=duiding_invoer,
                                             beleid_dossiers=lambda followed: self.beleid.per_knelpunt(followed))
        self.beleid = Beleid(self.store, lambda: self.followed.overview()["followed"], jev_transport)
        self.groepen = SignalGroups(self.store, self.placements)
        self.onder_radar = OnderRadar(self.store, self.placements)
        self.inhoud = SignaalInhoud(self.store, model_transport, lambda: self.signal_extractor.settings.profile(),
                                    require_managed=self.require_managed_model_profiles)
        self.daily_intake = DailyIntake(self.store, self.article_batches, self.signal_triage, placement=self.placements, inhoud=self.inhoud,
                                        teksten=lambda progress=None: werk_teksten_bij(self.followed, progress=progress))
        self.own_intake = OwnIntake(self.store, own_intake_fetcher)
        self.briefing_lab = BriefingLab(self.store, self.followed, model_transport, lambda: self.signal_extractor.settings.profile(),
                                        require_managed=self.require_managed_model_profiles)

    def start_job(self, kind: str, operation) -> dict[str, Any]:
        """Start een lange verwerking buiten het HTTP-verzoek; de voortgang blijft opvraagbaar, ook na een herstart."""
        job_id = str(uuid4())
        if self.store.claim_job(job_id, kind) != "claimed":
            return {"status": "busy", "message": "Deze verwerking loopt al. Wacht tot zij klaar is.", "model_calls": 0}
        self._run_claimed_job(job_id, kind, operation)
        return {"status": "queued", "job_id": job_id, "model_calls": 0}

    def _run_claimed_job(self, job_id: str, kind: str, operation) -> None:
        """Voer een vastgelegde taak uit op een eigen thread. Zolang zij loopt, schrijft een tweede thread een teken van leven."""
        latest: dict[str, Any] = {"progress": None}
        stopped = Event()

        def progress(done: int, total: int, failed: int = 0) -> None:
            latest["progress"] = {"done": done, "total": total, "failed": failed}

        def heartbeat() -> None:
            while not stopped.wait(HEARTBEAT_SECONDS):
                try:
                    self.store.update_job(job_id, progress=latest["progress"])
                except StorageError:
                    log.warning("Teken van leven voor taak %s (%s) niet opgeslagen", kind, job_id, exc_info=True)

        def execute() -> None:
            try:
                self.store.update_job(job_id, status=JobStatus.RUNNING)
                Thread(target=heartbeat, name=f"heartbeat-{job_id[:8]}", daemon=True).start()
                try:
                    result = operation(progress)
                except Exception as error:  # de fout blijft zichtbaar in de jobstatus
                    log.exception("Job %s (%s) mislukt", kind, job_id)
                    self.store.finish_job(job_id, JobStatus.FAILED, progress=latest["progress"], error=str(error)[:500])
                else:
                    self.store.finish_job(job_id, JobStatus.SUCCEEDED, progress=latest["progress"], result=result)
            except StorageError:
                # Zonder journaal kan de taak haar einde niet vastleggen; na STALE_SECONDS komt de soort weer vrij.
                log.exception("Takenjournaal onbereikbaar voor taak %s (%s)", kind, job_id)
            finally:
                stopped.set()

        Thread(target=copy_context().run, args=(execute,), name=f"job-{kind}-{job_id[:8]}", daemon=True).start()

    def job_state(self, job_id: str) -> dict[str, Any] | None:
        return self.store.get_job(job_id)

    def run_triage_batch(self, card_ids: list[str], trial_id: str | None, force: bool, progress, *, allow_model: bool = True) -> dict[str, Any]:
        results, failed, needs_model = [], [], []
        progress(0, len(card_ids))
        for index, card_id in enumerate(card_ids, start=1):
            try:
                run = self.signal_triage.run(card_id, trial_id=trial_id, force=force, allow_model=allow_model)
                if run.get("status") == "needs_model":
                    needs_model.append(card_id)
                else:
                    results.append({"signal_card_id": card_id, "outcome": (run.get("result") or {}).get("outcome"),
                                    "reused": run.get("reused"), "recomputed": bool(run.get("recomputed")), "model_calls": run.get("model_calls", 0)})
            except (SignalTriageError, SignalTriageValidationError, StorageError) as error:
                failed.append({"signal_card_id": card_id, "error": str(error)[:300]})
            progress(index, len(card_ids), len(failed))
        return {"triaged": results, "failed": failed, "needs_model": needs_model,
                "recomputed": sum(1 for r in results if r["recomputed"]),
                "model_calls": sum(int(r.get("model_calls") or 0) for r in results)}

    def run_scope_batch(self, record_keys: list[str], force: bool, progress) -> dict[str, Any]:
        results, failed = [], []
        progress(0, len(record_keys))
        for index, record_key in enumerate(record_keys, start=1):
            try:
                run = self.source_scope.run(record_key, force=force)
                results.append({"record_key": record_key, "scope_status": (run.get("result") or {}).get("scope_status"), "reused": run.get("reused")})
            except StorageBudgetError as error:
                failed.append({"record_key": record_key, "error": str(error)[:300]})
                break  # Budget op: stop de batch; de rest blijft zichtbaar onbeoordeeld.
            except (SourceScopeError, SourceScopeValidationError, StorageError) as error:
                failed.append({"record_key": record_key, "error": str(error)[:300]})
            progress(index, len(record_keys), len(failed))
        return {"scored": results, "failed": failed, "not_started": len(record_keys) - len(results) - len(failed),
                "model_calls": sum(1 for r in results if not r.get("reused"))}

    def import_source_inventory(self) -> dict:
        sync_run_id = self.store.start_source_sync_run("v5_own_intake")
        try:
            articles = self.store.list_own_intake_articles()
            existing = self.store.stock_dedupe_keys() if articles else []
            result = self.store.save_source_inventory(merge_into_inventory(own_inventory(), articles, existing))
        except Exception as error:
            try:
                self.store.finish_source_sync_run(sync_run_id, status="failed", error=str(error))
            except Exception:
                # Behoud de oorspronkelijke bronfout. Een tijdelijk journaalprobleem
                # mag die diagnose niet vervangen.
                log.exception("Mislukte bronsynchronisatie %s kon niet worden vastgelegd", sync_run_id)
            raise
        self.store.finish_source_sync_run(sync_run_id, status="succeeded", inventory_result=result)
        # Automatisch alleen als er een extractiemodel is ingesteld; zonder model ontstaan geen kaarten.
        auto = daily_intake_auto_enabled() and self.model_transport is not None
        daily = self.start_daily_intake("auto") if auto else {"status": "disabled"}
        return {**result, "sync_run_id": sync_run_id, "daily_intake": daily}

    def start_own_intake(self, trigger: str, then_sync: bool) -> dict:
        """Haal de V5-feeds op de achtergrond op; daarna optioneel de gewone bronsynchronisatie."""
        if not own_intake_enabled():
            return {"status": "disabled", "message": "De eigen inname staat uit (RADAR_OWN_INTAKE_ENABLED=0).", "model_calls": 0}

        def operation(progress) -> dict:
            intake = self.own_intake.run(trigger, progress)
            if not then_sync:
                return {"intake": intake, "sync": None, "model_calls": 0}
            try:
                synced = self.import_source_inventory()
                summary = synced.get("summary") or {}
                sync = {"status": "stored", "run_id": synced.get("run_id"), "population_count": summary.get("population_count"),
                        "new_versions": summary.get("new_versions"), "daily_intake": synced.get("daily_intake")}
            except Exception as error:  # noqa: BLE001 - de opgehaalde artikelen blijven bewaard
                sync = {"status": "failed", "error": str(error)[:300]}
            return {"intake": intake, "sync": sync, "model_calls": 0}

        return self.start_job("own-intake", operation)

    def start_own_intake_rescore(self, days: int) -> dict:
        """Zet twijfel-artikelen die nu binnen de scoperegels vallen binnen scope; daarna de gewone bronsynchronisatie."""

        def operation(progress) -> dict:
            rescored = self.own_intake.rescore(days, apply=True)
            try:
                synced = self.import_source_inventory()
                sync = {"status": "stored", "run_id": synced.get("run_id"), "new_versions": (synced.get("summary") or {}).get("new_versions")}
            except Exception as error:  # noqa: BLE001 - de nieuwe scope blijft bewaard; de volgende synchronisatie neemt haar mee
                sync = {"status": "failed", "error": str(error)[:300]}
            return {"rescore": rescored, "sync": sync, "model_calls": 0}

        return self.start_job("own-intake", operation)  # zelfde soort als ophalen: nooit tegelijk schrijven

    def recover_interrupted_runs(self) -> None:
        """Na een herstart kan geen run meer lopen. Zet afgebroken runs op mislukt, zodat de volgende run kan starten."""
        for method in ("mark_interrupted_daily_intake_runs", "restore_extraction_provider_route"):
            try:
                getattr(self.store, method)()
            except Exception:  # noqa: BLE001 - herstel van het journaal mag het starten niet tegenhouden
                log.exception("Herstel na herstart mislukt: %s", method)

    def catch_up_daily_intake(self, *, include_retries: bool = False) -> dict:
        """Start de dagelijkse verwerking als er nieuwe bronnen wachten en de daggrens ruimte laat.

        Met include_retries telt ook een eerder mislukte bron. Na een herstart kan de kaartcontrole veranderd zijn;
        een opgeslagen antwoord wordt dan opnieuw gecontroleerd, zonder nieuwe modelaanroep."""
        if not daily_intake_auto_enabled() or self.model_transport is None:
            return {"status": "disabled"}
        status = self.daily_intake.status()
        if status.get("running"):
            return {"status": "busy"}
        if status.get("remaining_today", 0) <= 0:
            return {"status": "limit_reached"}
        waiting = status.get("pending") if include_retries else status.get("fresh_pending")
        if not waiting:
            return {"status": "nothing_new"}
        return self.start_daily_intake("auto")

    def start_intake_catch_up(self, *, first_delay: float = 120, interval: float = 3600) -> bool:
        """Na het starten en daarna ieder uur inhalen. Zo blijft de verwerking niet hangen na een herstart of een mislukte ochtendrun."""
        if not daily_intake_catch_up_enabled() or not daily_intake_auto_enabled() or self.model_transport is None:
            return False

        def loop() -> None:
            stop = Event()
            stop.wait(first_delay)
            first = True
            while True:
                try:
                    self.catch_up_daily_intake(include_retries=first)
                except Exception:  # noqa: BLE001 - de volgende ronde probeert het opnieuw
                    log.exception("Inhalen van de dagelijkse verwerking mislukt")
                first = False
                stop.wait(interval)

        Thread(target=loop, name="daily-intake-catch-up", daemon=True).start()
        return True

    def start_daily_intake(self, trigger: str) -> dict:
        """Start de dagelijkse verwerking op de achtergrond. Een fout hier maakt de synchronisatie niet ongeldig."""
        try:
            if self.store.daily_intake_running():
                return {"status": "busy", "message": "Er loopt al een dagelijkse verwerking.", "model_calls": 0}
            return self.start_job("daily-intake", lambda progress: self.daily_intake.run(trigger, progress))
        except Exception as error:  # noqa: BLE001 - journaal en synchronisatie blijven bruikbaar
            return {"status": "not_started", "message": str(error)[:300], "model_calls": 0}

    def admin_overview(self) -> dict:
        records = {row["document_key"]: row for row in self.store.list_admin()}
        section_keys = {key for key, _label in ADMIN_SECTIONS}
        procedures = [row for row in self.store.list_admin_procedures()
                      if row["document_key"] in section_keys]
        procedure_by_document = {row["document_key"]: row for row in procedures}
        context_question_settings = self.store.list_context_library()
        scope_configs = self.store.list_source_scope_configs()
        sections = []
        for key, label in ADMIN_SECTIONS:
            section = {
                "key": key,
                "label": label,
                "kaart_in_beheer": key not in ZONDER_BEHEERKAART,
                "status": records.get(key, {}).get("status", "not_connected"),
                "version_number": records.get(key, {}).get("version_number"),
                "fixed_procedure": records.get(key, {}).get("fixed_procedure"),
                "editable_text": records.get(key, {}).get("editable_text"),
                "versions": records.get(key, {}).get("versions", []),
            }
            if key in procedure_by_document:
                section["procedure"] = procedure_by_document[key]
            if key == "prompts_procedures":
                section["supported_contracts"] = supported_extraction_contracts()
            sections.append(section)
        execution = self.store.get_execution_overview()
        model_profile = self.signal_extractor.public_model_profile()
        model_profile["provider"] = {
            "name": getattr(self.model_transport, "provider_name", "injected-test-transport") if self.model_transport else "OpenRouter",
            "transport_configured": self.model_transport is not None,
        }
        execution["model_profile"] = model_profile
        if "model_steps" not in execution:
            try:
                context_profile = self.signal_extractor.settings.profile()
            except Exception as error:  # noqa: BLE001 - de reden staat in het profiel
                context_profile = {"status": "not_configured", "reason": str(error)}
            execution["model_steps"] = [
                {"step": "extraction", "label": "Extractie: bron naar signaalkaart", "model_profile": model_profile},
                {"step": "development", "label": "Ontwikkeling vormen", "model_profile": public_step_profile(self.store, "development", self.signal_extractor.settings, self.require_managed_model_profiles)},
                {"step": "context", "label": "Contextduiding: transitie, knelpunten en instrumenten", "model_profile": context_profile},
            ]
        return {
            "status": "ready",
            "settings": self.config.public_settings(),
            "sections": sections,
            "procedures": procedures,
            "context_question_settings": {
                "status": "ready",
                "collections": [
                    {
                        "context_type": collection["context_type"],
                        "label": collection["label"],
                        "questions": collection["questions"],
                    }
                    for collection in context_question_settings["collections"]
                ],
                "model_calls": 0,
            },
            "execution": execution,
            "inherited_v3_scope_configurations": scope_configs,
            "local_scope_concept_effect": "none",
        }

    def tester_ai_overview(self) -> dict:
        """Return a compact, read-only map of configured AI procedures."""
        overview = self.admin_overview()
        section_keys = {
            "extraction": "prompts_procedures",
            "development": "development_procedure",
            "context": "context_questions",
        }
        sections = {item["key"]: item for item in overview["sections"]}
        procedures = {item["document_key"]: item for item in overview.get("procedures", [])}
        steps = []
        for item in overview["execution"].get("model_steps", []):
            if item.get("step") not in section_keys:
                continue
            section = sections.get(section_keys.get(item.get("step")), {})
            procedure = section.get("procedure") or procedures.get(section_keys.get(item.get("step")), {})
            profile = item.get("model_profile") or {}
            current = procedure.get("current_version") or {}
            task_text = item.get("editable_text") or section.get("editable_text")
            if item.get("step") == "extraction":
                task_text = procedure.get("task_text") or task_text
            elif item.get("step") == "context":
                task_text = section.get("editable_text") or task_text
            schema = procedure.get("schema") or current.get("schema") or {}
            input_settings = {
                "max_input_tokens": profile.get("max_input_tokens"),
                "max_output_tokens": profile.get("max_output_tokens"),
                "max_reasoning_tokens": profile.get("max_reasoning_tokens"),
                "timeout_seconds": profile.get("timeout_seconds"),
                "max_retries": profile.get("max_retries"),
                "provider_slug": profile.get("provider_slug"),
                "provider_allow_fallbacks": profile.get("provider_allow_fallbacks"),
            }
            prompt_variants = []
            if item.get("step") == "context":
                task_profiles = schema.get("task_profiles", {}) if isinstance(schema, dict) else {}
                for collection in overview.get("context_question_settings", {}).get("collections", []):
                    context_type = collection.get("context_type")
                    task_profile = task_profiles.get(context_type, {}) if isinstance(task_profiles, dict) else {}
                    prompt_variants.append({
                        "label": collection.get("label"),
                        "task_profile": task_profile.get("text"),
                        "questions": [
                            {
                                "text": question.get("current", {}).get("text"),
                                "version": question.get("current", {}).get("version_number"),
                                "active": question.get("current", {}).get("is_active"),
                            }
                            for question in collection.get("questions", [])
                            if question.get("current", {}).get("executable")
                        ],
                    })
            steps.append({
                "step": item.get("step"),
                "label": item.get("label"),
                "status": item.get("status"),
                "procedure_key": item.get("procedure_key") or procedure.get("procedure_key"),
                "prompt_version": item.get("prompt_version_number") or section.get("version_number"),
                "procedure_version": item.get("procedure_version_number"),
                "task_text": task_text,
                "prompt_variants": prompt_variants,
                "fixed_instructions": item.get("fixed_instructions") or procedure.get("fixed_instructions") or current.get("fixed_instructions"),
                "schema_version": item.get("schema_version") or procedure.get("schema_version"),
                "schema_required_fields": schema.get("required", []),
                "evidence_validation": item.get("evidence_validation") or procedure.get("evidence_validation") or current.get("evidence_validation") or {},
                "allowed_tools": item.get("allowed_tools") or procedure.get("allowed_tools") or current.get("allowed_tools") or [],
                "model_id": profile.get("model_id"),
                "model_status": profile.get("status"),
                "configuration_version": profile.get("configuration_version"),
                "provider": profile.get("provider"),
                "provider_route": profile.get("provider_route"),
                "settings": input_settings,
                "cost_settings": {
                    "input_price_eur_per_million": profile.get("input_price_eur_per_million"),
                    "output_price_eur_per_million": profile.get("output_price_eur_per_million"),
                    "reasoning_price_eur_per_million": profile.get("reasoning_price_eur_per_million"),
                    "currency_rate_eur": profile.get("currency_rate_eur"),
                    "surcharge_ratio": profile.get("surcharge_ratio"),
                },
                "fixed_settings": {
                    "temperature": 0,
                    "response_format": "JSON-object / schema contract",
                    "provider_require_parameters": True,
                },
            })
        context_step = next((step for step in steps if step["step"] == "context"), None)
        # Het ontwikkelingscodeboek: eerst definiëren (ontdekken), dan signalen indelen op ankers.
        development_step = next((step for step in steps if step["step"] == "development"), None)
        if context_step:
            steps.append({
                **context_step,
                "step": "codeboek-indelen",
                "label": "Signalen indelen onder ontwikkelingen (codeboek)",
                "procedure_key": PLACEMENT_PROCEDURE,
                "prompt_version": CODEBOOK_VERSION,
                "procedure_version": PLACEMENT_PROCEDURE,
                "task_text": PLACEMENT_TASK,
                "prompt_variants": [],
                "fixed_instructions": PLACEMENT_INSTRUCTIONS,
                "schema_version": PLACEMENT_PROCEDURE,
                "schema_required_fields": ["plaatsingen"],
                "evidence_validation": {"anker": "alleen een anker van de gekozen ontwikkeling", "bronpassage": "letterlijk in de passages van het signaal",
                                        "zekerheid": "minstens 60%", "menselijk oordeel": "nooit overschreven; weggehaald telt als tegenvoorbeeld"},
                "allowed_tools": [],
            })
            steps.append({
                **(development_step or context_step),
                "step": "codeboek-ontdekken",
                "label": "Nieuwe ontwikkelingen ontdekken (codeboek)",
                "procedure_key": DISCOVERY_PROCEDURE,
                "prompt_version": CODEBOOK_VERSION,
                "procedure_version": DISCOVERY_PROCEDURE,
                "task_text": PATTERN_TASK,
                "prompt_variants": [],
                "fixed_instructions": DISCOVERY_INSTRUCTIONS,
                "schema_version": DISCOVERY_PROCEDURE,
                "schema_required_fields": ["ontwikkelingen"],
                "evidence_validation": {"definitie": "object, verandering en minstens één anker", "kernsignalen": "minstens 2 uit 2 bronnen",
                                        "indeling": "alleen via de toets; drempel 2 meldingen (bak) of 4 (baseline) uit 2 bronnen"},
                "allowed_tools": [],
            })
        return {"status": "ready", "steps": steps}

    def create_server(self) -> ThreadingHTTPServer:
        application = self

        router = register_routes(Router(), application)

        class RadarRequestHandler(BaseHTTPRequestHandler):
            def _trusted_origin(self) -> bool:
                origin = self.headers.get("Origin")
                if not origin:
                    return True
                local_port = self.server.server_address[1]
                return origin in {
                    PUBLIC_SITE_ORIGIN,
                    PRIVATE_APP_ORIGIN,
                    f"http://127.0.0.1:{local_port}",
                    f"http://localhost:{local_port}",
                }

            def _valid_api_access(self) -> bool:
                if not getattr(application.config, "require_proxy_signature", False) or not self.path.startswith("/api/"):
                    return True
                return _valid_proxy_signature(
                    self.headers.get(PROXY_SIGN_HEADER),
                    application.config.public_proxy_secret,
                )

            def _send(self, status: int, payload: object, content_type: str = "application/json", *, cache_control: str | None = None) -> None:
                body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", content_type + ("; charset=utf-8" if content_type.startswith("text/") or content_type == "application/json" else ""))
                if self.headers.get("Origin") == PUBLIC_SITE_ORIGIN:
                    self.send_header("Access-Control-Allow-Origin", PUBLIC_SITE_ORIGIN)
                    self.send_header("Vary", "Origin")
                if cache_control:
                    self.send_header("Cache-Control", cache_control)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _error(self, status: int, message: str) -> None:
                self._send(status, {"status": "blocked_request", "error": message}, cache_control="no-store")

            def _send_error_for(self, error: Exception) -> None:
                response = error_response(error)
                if response is None:
                    incident = uuid4().hex[:12]
                    log.exception("Onverwachte fout bij %s %s (incident %s)", self.command, urlparse(self.path).path, incident)
                    response = 500, {"status": "server_error", "error": f"Er ging iets mis op de server. Incident: {incident}."}
                elif response[0] >= 500:
                    log.error("Fout %s bij %s %s: %s", response[0], self.command, urlparse(self.path).path, error, exc_info=error)
                status, payload = response
                self._send(status, payload, cache_control="no-store")

            def _json_body(self) -> dict:
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0 or length > 1_000_000:
                        raise ValueError("JSON-invoer ontbreekt of is te groot.")
                    value = json.loads(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(value, dict):
                        raise ValueError("JSON-invoer moet een object zijn.")
                    return value
                except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as error:
                    raise ValueError("Ongeldige JSON-invoer.") from error

            def _initialize(self) -> None:
                application.store.initialize()

            def do_OPTIONS(self) -> None:  # noqa: N802 - stdlib handler API
                if self.headers.get("Origin") != PUBLIC_SITE_ORIGIN or not self._valid_api_access():
                    self._error(403, "Deze webpagina mag de onderzoeksserver niet benaderen.")
                    return
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", PUBLIC_SITE_ORIGIN)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                if self.headers.get("Access-Control-Request-Private-Network") == "true":
                    self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Vary", "Origin, Access-Control-Request-Private-Network")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
                if not self._valid_api_access():
                    self._error(403, "Deze API-aanvraag is niet via de vertrouwde publieke proxy verzonden.")
                    return
                parsed = urlparse(self.path)
                request = Request(self, parsed.path, parsed.query)
                prepare = self._initialize if parsed.path.startswith("/api/") else None
                try:
                    if not router.dispatch("GET", request, prepare):
                        self._error(404, "Route niet gevonden.")
                except Exception as error:  # noqa: BLE001 - één vertaling naar HTTP
                    self._send_error_for(error)

            def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
                secret = application.config.public_proxy_secret
                token = PUBLIC_REQUEST.set(bool(secret) and hmac.compare_digest(
                    self.headers.get("X-Radar-Public-Request", ""), secret or ""))
                try:
                    self._post()
                finally:
                    PUBLIC_REQUEST.reset(token)

            def _post(self) -> None:
                if not self._trusted_origin() or not self._valid_api_access():
                    self._error(403, "Deze webpagina mag de onderzoeksserver niet benaderen.")
                    return
                parsed = urlparse(self.path)
                try:
                    self._initialize()
                    request = Request(self, parsed.path, parsed.query, payload=self._json_body())
                    if not router.dispatch("POST", request):
                        self._error(404, "Route niet gevonden.")
                except Exception as error:  # noqa: BLE001 - één vertaling naar HTTP
                    self._send_error_for(error)

            def parse_request(self) -> bool:
                self._started = time.monotonic()
                return super().parse_request()

            def handle_one_request(self) -> None:
                # Een kapotte verzoekregel wordt gelogd vóór `parse_request`; dan mag de log niets van het vorige verzoek lezen.
                self._started, self.path = None, ""
                super().handle_one_request()

            def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
                path = urlparse(self.path).path
                if self._started is not None and path.startswith("/api/"):
                    log.info("%s %s %s %d ms", self.command, path, code, (time.monotonic() - self._started) * 1000)

            def log_message(self, _format: str, *_args) -> None:
                return

        server = ThreadingHTTPServer((self.config.host, self.config.port), RadarRequestHandler)
        server.daemon_threads = True
        return server

    def initialize(self) -> None:
        self.store.initialize()
