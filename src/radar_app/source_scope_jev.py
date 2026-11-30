"""Tweede scope-oordeel bij inname: Jev beoordeelt het domein van een artikel.

De actieve scope blijft de V3-regelbeslissing. Jev draait in schaduwmodus: het
oordeel wordt apart bewaard en getoond naast de V3-regel, maar verandert niet
welke artikelen de keten verwerkt. Code bepaalt de uitkomst met vaste,
versieerbare drempels; Jev geeft alleen een keuze en kansen, geen uitleg.

Wat binnen het domein valt en welk buurdomein ('rood') erbuiten valt, staat in
de scopevragen van het domein (`scopevragen` in de kaartenset).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable
from uuid import uuid4

from .step_errors import StepError, StepValidationError
from .jev_client import JEV_MODEL_ID
from .taalmodel import budgeted_call
from .signal_triage import JEV_RESERVATION_EUR, _probability, jev_cost
from .storage_core import StorageBudgetError
from .source_scope_regel import DEFAULT_THRESHOLDS, DOMAIN_LABELS, DOMAIN_LABEL_IDS, SCOPE, decide, domain_labels


PROCEDURE_VERSION = "source-scope-jev-v1"
MAX_TEXT_CHARS = 1_500
MAX_BATCH = 500


class SourceScopeError(StepError):
    """Het Jev-scopeoordeel kon niet veilig worden uitgevoerd."""


class SourceScopeValidationError(StepValidationError):
    """De invoer of het modelantwoord voldoet niet aan het contract."""


def _text(value: Any, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def article_state(record: dict[str, Any], feed: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Maak een compacte modeltoestand: titel, bron en het begin van de tekst."""
    if not isinstance(record, dict):
        raise SourceScopeValidationError("Het bronartikel ontbreekt.")
    content = record.get("content") if isinstance(record.get("content"), str) else ""
    content = " ".join(content.split())
    title = _text(record.get("title"), 300)
    if not title and not content:
        raise SourceScopeValidationError("Het artikel heeft geen titel en geen tekst.")
    state = {
        "titel": title,
        "bron": _text((feed or {}).get("name"), 120) or _text(record.get("publisher"), 120) or "onbekend",
        "tekst_begin": content[:MAX_TEXT_CHARS],
    }
    coverage = {
        "text_status": record.get("text_status") or "UNKNOWN",
        "chars_total": len(content),
        "chars_sent": len(state["tekst_begin"]),
        "complete": len(content) <= MAX_TEXT_CHARS,
    }
    return state, coverage


def questions(scope: dict[str, Any] = SCOPE) -> dict[str, Any]:
    noul = {vraag: {"type": "noul", "instructions": scope[vraag]["vraag"], "criteria": {"true": scope[vraag]["ja_als"], "false": scope[vraag]["nee_als"]}}
            for vraag in ("rood_aandeel", "nl_relevantie")}
    return {
        "domein": {"type": "choice", "instructions": scope["domein_vraag"]["vraag"],
                   "criteria": {label: item["criteria"] for label, item in domain_labels(scope).items()}},
        **noul,
    }


def decision_request(state: dict[str, Any]) -> dict[str, Any]:
    return {"model": JEV_MODEL_ID, "state": {"artikel": state}, "questions": questions()}


def normalise_response(response: Any) -> dict[str, Any]:
    if not isinstance(response, dict) or not isinstance(response.get("answers"), dict):
        raise SourceScopeValidationError("Jev gaf geen herkenbaar Decisions-antwoord terug.")
    answers = response["answers"]
    domain = answers.get("domein")
    if not isinstance(domain, dict):
        raise SourceScopeValidationError("Jev gaf geen domeinkeuze terug.")
    label = domain.get("choice", domain.get("answer"))
    if label not in DOMAIN_LABEL_IDS:
        raise SourceScopeValidationError("Jev koos een domein dat niet in de vraag stond.")
    raw_probabilities = domain.get("probabilities")
    probabilities: dict[str, float] = {}
    if isinstance(raw_probabilities, dict):
        for key, value in raw_probabilities.items():
            if key in DOMAIN_LABEL_IDS and isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1:
                probabilities[key] = float(value)
    confidence = domain.get("confidence")
    return {
        "domain_label": label,
        "domain_probabilities": probabilities,
        "domain_probability": probabilities.get(label),
        "domain_confidence": float(confidence) if isinstance(confidence, (int, float)) and not isinstance(confidence, bool) else None,
        "red_share": _probability(answers.get("rood_aandeel")),
        "nl_relevance": _probability(answers.get("nl_relevantie")),
    }


def fingerprint(source_version_id: str, state: dict[str, Any], thresholds: dict[str, Any]) -> str:
    material = json.dumps({
        "source_version_id": source_version_id, "state": state, "procedure": PROCEDURE_VERSION,
        "questions": questions(), "model": JEV_MODEL_ID, "thresholds": thresholds,
    }, sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def procedure() -> dict[str, Any]:
    return {
        "procedure_version": PROCEDURE_VERSION,
        "model_id": JEV_MODEL_ID,
        "mode": "schaduw",
        "labels": [{"id": key, **value} for key, value in DOMAIN_LABELS.items()],
        "questions": questions(),
        "thresholds": DEFAULT_THRESHOLDS,
        "max_text_chars": MAX_TEXT_CHARS,
        "max_batch": MAX_BATCH,
        "rules": [
            "Groen/wit met kans ≥ drempel en geen medische toepassing: in_scope.",
            "Rood, overige biotech of geen biotech met kans ≥ drempel: out_of_scope.",
            "Groen/wit met ook een medische toepassing: borderline.",
            "Alle andere gevallen: borderline, voor menselijke beoordeling.",
            "De actieve scope blijft de V3-regel. Het Jev-oordeel verandert de verwerking niet.",
        ],
    }


class SourceScopeJev:
    """Voer het Jev-scopeoordeel uit per artikel, met hergebruik van gelijke invoer."""

    def __init__(self, store: Any, transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
                 feed_lookup: Callable[[str], dict[str, Any] | None] | None = None):
        self.store = store
        self.transport = transport
        self.feed_lookup = feed_lookup or (lambda source_id: None)

    def run(self, record_key: str, *, force: bool = False) -> dict[str, Any]:
        record = self.store.get_intake_record(record_key)
        if record is None:
            raise SourceScopeValidationError("Bronartikel niet gevonden.")
        payload = record["payload"]
        state, coverage = article_state(payload, self.feed_lookup(str(payload.get("source_id") or "")))
        thresholds = dict(DEFAULT_THRESHOLDS)
        reuse = fingerprint(record["version_id"], state, thresholds)
        if not force:
            existing = self.store.find_source_scope_jev_run(reuse)
            if existing:
                return {**existing, "reused": True, "model_calls": 0}
        if self.transport is None:
            raise SourceScopeError("Jev is niet geconfigureerd: OPENROUTER_API_KEY ontbreekt op de server.")
        frozen = {
            "model": {"model_id": JEV_MODEL_ID, "provider_route": "alpha_decisions"},
            "request": decision_request(state),
            "procedure_version": PROCEDURE_VERSION,
            "thresholds": thresholds,
            "coverage": coverage,
            "reservation_eur": str(JEV_RESERVATION_EUR),
        }
        run_id = str(uuid4())
        self.store.start_source_scope_jev_run(run_id, record_key, record["version_id"], reuse, frozen)
        try:
            response, cost = budgeted_call(self.store, JEV_RESERVATION_EUR, lambda: self.transport(frozen), jev_cost)
        except StorageBudgetError as error:
            self.store.finish_source_scope_jev_run(run_id, "blocked", error=str(error))
            raise
        except Exception as error:  # transport- en providerfouten: uitkomst en kosten onzeker
            self.store.finish_source_scope_jev_run(run_id, "uncertain", error=str(error)[:500])
            raise SourceScopeError(f"Jev gaf geen bruikbaar antwoord: {error}") from error
        usage = response.get("usage") if isinstance(response, dict) and isinstance(response.get("usage"), dict) else {}
        try:
            answer = normalise_response(response)
        except SourceScopeValidationError as error:
            self.store.finish_source_scope_jev_run(run_id, "invalid", raw_response=response, usage=usage, cost_usd=cost, error=str(error))
            raise
        result = {**decide(answer, thresholds), "coverage": coverage}
        saved = self.store.finish_source_scope_jev_run(run_id, "succeeded", result=result, raw_response=response, usage=usage, cost_usd=cost)
        return {**saved, "reused": False, "model_calls": 1}
