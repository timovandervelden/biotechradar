"""Beheer: procedures, prompts, modelprofielen en uitvoeringsinstellingen.

Deel van `ResearchStore`; gebruikt de verbinding en het schrijfslot daarvan.
"""

from __future__ import annotations

import json
from copy import deepcopy
from decimal import Decimal
from typing import Any
from uuid import uuid4

from . import storage_budget
from .storage_core import StorageError, StorageValidationError, _json_value, _serializable
from .model_profiles import (
    MODEL_PROFILE_FIELDS,
    MODEL_STEP_DEFINITIONS,
    model_profile_block_reason,
    normalise_model_profile,
    normalise_model_step,
)
from .signaalkaart_contract import extraction_contract_definition
from .storage_definitions import ADMIN_SECTIONS


class AdminStoreMixin:
    def list_admin(self) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT d.document_key, v.version_id, v.version_number, v.status,
                           v.fixed_procedure, v.editable_text, v.created_at,
                           (c.version_id = v.version_id) AS is_current
                    FROM admin_documents AS d
                    JOIN admin_document_versions AS v ON v.document_id = d.document_id
                    LEFT JOIN admin_document_current AS c ON c.document_id = d.document_id
                    ORDER BY d.document_key, v.version_number
                    """
                )
                records: dict[str, dict[str, Any]] = {}
                for row in cursor.fetchall():
                    record = records.setdefault(
                        row[0],
                        {
                            "document_key": row[0],
                            "versions": [],
                        },
                    )
                    version = {
                        "version_id": str(row[1]),
                        "version_number": row[2],
                        "status": row[3],
                        "fixed_procedure": row[4],
                        "editable_text": row[5],
                        "created_at": _serializable(row[6]),
                        "is_current": row[7],
                    }
                    record["versions"].append(version)
                    if row[7]:
                        record.update({key: value for key, value in version.items() if key != "is_current"})
                return list(records.values())
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De beheeropslag kon niet worden gelezen.") from error

    def list_admin_procedures(self) -> list[dict[str, Any]]:
        """Lees procedure-identiteiten en alle onveranderlijke versies terug."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT p.procedure_key, p.document_key, p.procedure_id, p.label,
                           v.procedure_version_id, v.version_number, v.status, v.prompt_version_id,
                           v.fixed_instructions, v.schema_version, v.schema_definition,
                           v.allowed_tools, v.evidence_validation, v.model_profile,
                           v.batch_size, v.max_retries, v.created_at,
                           (c.procedure_version_id = v.procedure_version_id) AS is_current
                    FROM admin_procedures AS p
                    JOIN admin_procedure_versions AS v ON v.procedure_id = p.procedure_id
                    LEFT JOIN admin_procedure_current AS c ON c.procedure_id = p.procedure_id
                    ORDER BY p.document_key, v.version_number
                    """
                )
                records: dict[str, dict[str, Any]] = {}
                for row in cursor.fetchall():
                    record = records.setdefault(
                        row[0],
                        {
                            "procedure_key": row[0],
                            "document_key": row[1],
                            "procedure_id": str(row[2]),
                            "label": row[3],
                            "versions": [],
                        },
                    )
                    contract = None
                    if row[1] == "prompts_procedures" and row[9] in {"signal-card-v1", "signal-card-v2"}:
                        contract = extraction_contract_definition(row[9])
                    version = {
                        "procedure_version_id": str(row[4]),
                        "version_number": row[5],
                        "status": row[6],
                        "prompt_version_id": str(row[7]) if row[7] is not None else None,
                        "procedure_version": contract["procedure_version"] if contract else None,
                        "task_text": contract["task_text"] if contract else None,
                        "fixed_instructions": row[8],
                        "schema_version": row[9],
                        "schema": _json_value(row[10]),
                        "allowed_tools": _json_value(row[11]),
                        "evidence_validation": _json_value(row[12]),
                        "model_profile": _json_value(row[13]),
                        "batch_size": row[14],
                        "max_retries": row[15],
                        "created_at": _serializable(row[16]),
                        "is_current": row[17],
                    }
                    record["versions"].append(version)
                    if row[17]:
                        record.update({key: value for key, value in version.items() if key != "is_current"})
                return list(records.values())
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De procedureversies konden niet worden gelezen.") from error

    def get_current_model_profile(self, step: str) -> dict[str, Any] | None:
        """Read the active, credential-free model profile for one AI step."""
        canonical_step = normalise_model_step(step)
        document_key = MODEL_STEP_DEFINITIONS[canonical_step]["document_key"]
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT v.model_profile
                    FROM admin_procedures AS p
                    JOIN admin_procedure_current AS c ON c.procedure_id = p.procedure_id
                    JOIN admin_procedure_versions AS v ON v.procedure_version_id = c.procedure_version_id
                    WHERE p.document_key = %s
                    """,
                    (document_key,),
                )
                row = cursor.fetchone()
                if row is None or row[0] is None:
                    return None
                value = _json_value(row[0])
                return deepcopy(value) if isinstance(value, dict) else None
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De actuele modelconfiguratie kon niet worden gelezen.") from error

    def list_model_profiles(self) -> list[dict[str, Any]]:
        """Return configurable AI profiles, including their active procedure versions."""
        procedures = {item["document_key"]: item for item in self.list_admin_procedures()}
        documents = {item["document_key"]: item for item in self.list_admin()}
        result = []
        for step, definition in MODEL_STEP_DEFINITIONS.items():
            procedure = procedures.get(definition["document_key"], {})
            prompt_document = documents.get(definition["document_key"], {})
            current_prompt = next(
                (version for version in prompt_document.get("versions", []) if version.get("version_id") == procedure.get("prompt_version_id")),
                {},
            )
            profile = deepcopy(procedure.get("model_profile") or {"status": "not_configured"})
            profile_status = "not_configured" if not profile.get("model_id") else "configured"
            if profile.get("managed") and model_profile_block_reason(profile):
                profile_status = "blocked"
            result.append(
                {
                    "step": step,
                    "label": definition["label"],
                    "status": profile_status,
                    "document_key": definition["document_key"],
                    "procedure_key": definition["procedure_key"],
                    "procedure_id": procedure.get("procedure_id"),
                    "procedure_version_id": procedure.get("procedure_version_id"),
                    "procedure_version_number": procedure.get("version_number"),
                    "prompt_version_id": procedure.get("prompt_version_id"),
                    "prompt_version_number": (
                        current_prompt.get("version_number")
                        if current_prompt.get("version_id") == procedure.get("prompt_version_id")
                        else None
                    ),
                    "editable_text": (
                        current_prompt.get("editable_text")
                        if current_prompt.get("version_id") == procedure.get("prompt_version_id")
                        else None
                    ),
                    "fixed_instructions": procedure.get("fixed_instructions"),
                    "schema_version": procedure.get("schema_version"),
                    "schema": deepcopy(procedure.get("schema") or {}),
                    "allowed_tools": deepcopy(procedure.get("allowed_tools") or []),
                    "evidence_validation": deepcopy(procedure.get("evidence_validation") or {}),
                    "model_profile": profile,
                    "history": [
                        {
                            "procedure_version_id": version["procedure_version_id"],
                            "version_number": version["version_number"],
                            "model_profile": version.get("model_profile") or {"status": "not_configured"},
                            "created_at": version.get("created_at"),
                            "is_current": version.get("is_current"),
                        }
                        for version in procedure.get("versions", [])
                    ],
                }
            )
        return result

    def save_model_profile(self, step: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Create one immutable procedure version without starting any work."""
        canonical_step = normalise_model_step(step)
        document_key = MODEL_STEP_DEFINITIONS[canonical_step]["document_key"]
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT p.procedure_id, v.version_number, v.status, v.prompt_version_id,
                               v.fixed_instructions, v.schema_version, v.schema_definition,
                               v.allowed_tools, v.evidence_validation, v.model_profile,
                               v.batch_size, v.max_retries
                        FROM admin_procedures AS p
                        JOIN admin_procedure_current AS c ON c.procedure_id = p.procedure_id
                        JOIN admin_procedure_versions AS v ON v.procedure_version_id = c.procedure_version_id
                        WHERE p.document_key = %s
                        FOR UPDATE
                        """,
                        (document_key,),
                    )
                    current = cursor.fetchone()
                    if current is None:
                        raise StorageError("De AI-procedure bestaat niet.")
                    next_version = current[1] + 1
                    profile = normalise_model_profile(payload, configuration_version=f"{canonical_step}-model-v{next_version}")
                    version_id = str(uuid4())
                    cursor.execute(
                        """
                        INSERT INTO admin_procedure_versions(
                            procedure_version_id, procedure_id, version_number, status, prompt_version_id,
                            fixed_instructions, schema_version, schema_definition, allowed_tools,
                            evidence_validation, model_profile, batch_size, max_retries
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
                        """,
                        (
                            version_id,
                            current[0],
                            next_version,
                            current[2],
                            current[3],
                            current[4],
                            current[5],
                            json.dumps(_json_value(current[6]), ensure_ascii=False),
                            json.dumps(_json_value(current[7]), ensure_ascii=False),
                            json.dumps(_json_value(current[8]), ensure_ascii=False),
                            json.dumps(profile, ensure_ascii=False),
                            current[10],
                            profile["max_retries"],
                        ),
                    )
                    cursor.execute(
                        "UPDATE admin_procedure_current SET procedure_version_id = %s WHERE procedure_id = %s",
                        (version_id, current[0]),
                    )
                    return {
                        "step": canonical_step,
                        "document_key": document_key,
                        "procedure_version_id": version_id,
                        "procedure_version_number": next_version,
                        "model_profile": profile,
                        "model_call_started": False,
                        "budget_reservation_created": False,
                    }
            except StorageValidationError:
                raise
            except ValueError as error:
                raise StorageValidationError(str(error)) from error
            except StorageError:
                raise
            except Exception as error:
                raise StorageError("De nieuwe modelconfiguratie kon niet atomair worden opgeslagen.") from error

    def restore_extraction_provider_route(self, broken_version: str = "extraction-model-v22") -> dict[str, Any] | None:
        """Eenmalige correctie van 9 oktober 2026.

        Profiel extraction-model-v22 is opgeslagen zonder vaste provider en met terugval aan. OpenRouter stuurde de
        extractie daarna naar een provider waarvan geen enkele kaart de controle haalde. De andere AI-stappen en
        CURRENT_STATE gebruiken DeepInfra zonder terugval. Deze correctie slaat een nieuwe profielversie op met die
        route. Zij werkt alleen op precies die versie zonder provider; een latere keuze in Beheer blijft staan."""
        profile = self.get_current_model_profile("extraction")
        if not profile or profile.get("configuration_version") != broken_version or profile.get("provider_slug"):
            return None
        payload = {key: value for key, value in profile.items() if key in MODEL_PROFILE_FIELDS and key != "configuration_version"}
        payload.update(provider_slug="deepinfra", provider_allow_fallbacks=False)
        return self.save_model_profile("extraction", payload)

    def get_execution_overview(self) -> dict[str, Any]:
        """Return safe runtime, budget and run data for the central beheerroute."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT v.procedure_version_id, v.version_number, v.batch_size, v.max_retries
                    FROM admin_procedures AS p
                    JOIN admin_procedure_current AS c ON c.procedure_id = p.procedure_id
                    JOIN admin_procedure_versions AS v ON v.procedure_version_id = c.procedure_version_id
                    WHERE p.document_key = 'execution'
                    """
                )
                settings_row = cursor.fetchone()
                if settings_row is None:
                    raise StorageError("De actuele uitvoeringsinstellingen ontbreken.")
                budget = storage_budget.snapshot(cursor)
                available = budget["limit_eur"] - budget["reserved_eur"] - budget["spent_eur"] - budget["unknown_eur"]
                cursor.execute(
                    """
                    SELECT status, COUNT(*)
                    FROM signal_card_runs
                    GROUP BY status
                    ORDER BY status
                    """
                )
                by_status = {row[0]: row[1] for row in cursor.fetchall()}
                cursor.execute(
                    """
                    SELECT run_id, status, source_version_id, created_at, updated_at
                    FROM signal_card_runs
                    ORDER BY created_at DESC
                    LIMIT 10
                    """
                )
                latest = [
                    {
                        "run_id": str(row[0]),
                        "status": row[1],
                        "source_version_id": str(row[2]),
                        "created_at": _serializable(row[3]),
                        "updated_at": _serializable(row[4]),
                    }
                    for row in cursor.fetchall()
                ]
                return {
                    "settings": {
                        "version_id": str(settings_row[0]),
                        "version_number": settings_row[1],
                        "batch_size": settings_row[2],
                        "max_retries": settings_row[3],
                    },
                    "supported_settings": {
                        "batch_size": {"min": 1, "max": 50},
                        "max_retries": {"min": 0, "max": 1},
                    },
                    "budget": {
                        "budget_key": budget["budget_key"],
                        "limit_eur": str(budget["limit_eur"]),
                        "reserved_eur": str(budget["reserved_eur"]),
                        "spent_eur": str(budget["spent_eur"]),
                        "unknown_eur": str(budget["unknown_eur"]),
                        "available_eur": str(max(Decimal("0"), available)),
                        "updated_at": _serializable(budget["updated_at"]),
                    },
                    "runs": {"total": sum(by_status.values()), "by_status": by_status, "latest": latest},
                    "model_steps": self.list_model_profiles(),
                }
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("Het uitvoeringsoverzicht kon niet worden gelezen.") from error

    @staticmethod
    def _validate_execution_setting(name: str, value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise StorageValidationError(f"{name} moet een heel getal zijn.")
        lower, upper = (1, 50) if name == "batch_size" else (0, 1)
        if not lower <= value <= upper:
            raise StorageValidationError(f"{name} moet tussen {lower} en {upper} liggen.")
        return value

    def save_execution_settings(self, batch_size: Any, max_retries: Any) -> dict[str, Any]:
        """Store only the supported operational limits as a new procedure version."""
        batch_size = self._validate_execution_setting("batch_size", batch_size)
        max_retries = self._validate_execution_setting("max_retries", max_retries)
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT p.procedure_id, v.version_number, v.status, v.prompt_version_id,
                               v.fixed_instructions, v.schema_version, v.schema_definition,
                               v.allowed_tools, v.evidence_validation, v.model_profile
                        FROM admin_procedures AS p
                        JOIN admin_procedure_current AS c ON c.procedure_id = p.procedure_id
                        JOIN admin_procedure_versions AS v ON v.procedure_version_id = c.procedure_version_id
                        WHERE p.document_key = 'execution'
                        FOR UPDATE
                        """
                    )
                    current = cursor.fetchone()
                    if current is None:
                        raise StorageError("De uitvoeringsprocedure bestaat niet.")
                    version_id = str(uuid4())
                    next_version = current[1] + 1
                    cursor.execute(
                        """
                        INSERT INTO admin_procedure_versions(
                            procedure_version_id, procedure_id, version_number, status, prompt_version_id,
                            fixed_instructions, schema_version, schema_definition, allowed_tools,
                            evidence_validation, model_profile, batch_size, max_retries
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
                        """,
                        (
                            version_id,
                            current[0],
                            next_version,
                            current[2],
                            current[3],
                            current[4],
                            current[5],
                            json.dumps(_json_value(current[6]), ensure_ascii=False),
                            json.dumps(_json_value(current[7]), ensure_ascii=False),
                            json.dumps(_json_value(current[8]), ensure_ascii=False),
                            json.dumps(_json_value(current[9]), ensure_ascii=False),
                            batch_size,
                            max_retries,
                        ),
                    )
                    cursor.execute(
                        "UPDATE admin_procedure_current SET procedure_version_id = %s WHERE procedure_id = %s",
                        (version_id, current[0]),
                    )
                    return {"procedure_version_id": version_id, "version_id": version_id, "version_number": next_version, "batch_size": batch_size, "max_retries": max_retries}
            except StorageValidationError:
                raise
            except StorageError:
                raise
            except Exception as error:
                raise StorageError("De nieuwe uitvoeringsversie kon niet atomair worden opgeslagen.") from error

    def save_admin_version(
        self, document_key: str, editable_text: str, contract_version: str | None = None
    ) -> dict[str, Any]:
        if document_key not in {key for key, _label in ADMIN_SECTIONS}:
            raise StorageValidationError("Onbekend beheeronderdeel.")
        if not editable_text.strip():
            raise StorageValidationError("Bewerkbare tekst mag niet leeg zijn.")
        if contract_version is not None and document_key != "prompts_procedures":
            raise StorageValidationError("Een extractiecontract kan alleen bij Prompts en procedures worden gekozen.")
        if contract_version is not None:
            try:
                selected_contract = extraction_contract_definition(contract_version)
            except ValueError as error:
                raise StorageValidationError(str(error)) from error
        else:
            selected_contract = None
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT document_id FROM admin_documents WHERE document_key = %s FOR UPDATE",
                        (document_key,),
                    )
                    document = cursor.fetchone()
                    if document is None:
                        raise StorageError("Beheeronderdeel bestaat niet.")
                    cursor.execute(
                        """
                        SELECT v.version_number, v.fixed_procedure, v.status
                        FROM admin_document_current AS c
                        JOIN admin_document_versions AS v ON v.version_id = c.version_id
                        WHERE c.document_id = %s
                        FOR UPDATE
                        """,
                        (document[0],),
                    )
                    current = cursor.fetchone()
                    if current is None:
                        raise StorageError("De huidige beheerversie ontbreekt.")
                    next_version = current[0] + 1
                    version_id = str(uuid4())
                    fixed_procedure = selected_contract["fixed_instructions"] if selected_contract else current[1]
                    cursor.execute(
                        """
                        INSERT INTO admin_document_versions(
                            version_id, document_id, version_number, status, fixed_procedure, editable_text
                        ) VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            version_id,
                            document[0],
                            next_version,
                            current[2],
                            fixed_procedure,
                            editable_text,
                        ),
                    )
                    cursor.execute(
                        "UPDATE admin_document_current SET version_id = %s WHERE document_id = %s",
                        (version_id, document[0]),
                    )
                    cursor.execute(
                        """
                        SELECT p.procedure_id, v.version_number, v.status, v.fixed_instructions,
                               v.schema_version, v.schema_definition, v.allowed_tools,
                               v.evidence_validation, v.model_profile, v.batch_size, v.max_retries
                        FROM admin_procedures AS p
                        JOIN admin_procedure_current AS c ON c.procedure_id = p.procedure_id
                        JOIN admin_procedure_versions AS v ON v.procedure_version_id = c.procedure_version_id
                        WHERE p.document_key = %s
                        FOR UPDATE
                        """,
                        (document_key,),
                    )
                    procedure = cursor.fetchone()
                    procedure_version_id = None
                    procedure_version_number = None
                    if procedure is not None:
                        if selected_contract is not None:
                            procedure_fixed_instructions = selected_contract["fixed_instructions"]
                            procedure_schema_version = selected_contract["schema_version"]
                            procedure_schema = selected_contract["schema"]
                            procedure_allowed_tools = selected_contract["allowed_tools"]
                            procedure_evidence_validation = selected_contract["evidence_validation"]
                        else:
                            procedure_fixed_instructions = procedure[3]
                            procedure_schema_version = procedure[4]
                            procedure_schema = _json_value(procedure[5])
                            procedure_allowed_tools = _json_value(procedure[6])
                            procedure_evidence_validation = _json_value(procedure[7])
                        procedure_version_id = str(uuid4())
                        procedure_version_number = procedure[1] + 1
                        cursor.execute(
                            """
                            INSERT INTO admin_procedure_versions(
                                procedure_version_id, procedure_id, version_number, status, prompt_version_id,
                                fixed_instructions, schema_version, schema_definition, allowed_tools,
                                evidence_validation, model_profile, batch_size, max_retries
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
                            """,
                            (
                                procedure_version_id,
                                procedure[0],
                                procedure_version_number,
                                procedure[2],
                                version_id if document_key in {"prompts_procedures", "context_questions", "development_procedure"} else None,
                                procedure_fixed_instructions,
                                procedure_schema_version,
                                json.dumps(procedure_schema, ensure_ascii=False),
                                json.dumps(procedure_allowed_tools, ensure_ascii=False),
                                json.dumps(procedure_evidence_validation, ensure_ascii=False),
                                json.dumps(_json_value(procedure[8]), ensure_ascii=False),
                                procedure[9],
                                procedure[10],
                            ),
                        )
                        cursor.execute(
                            "UPDATE admin_procedure_current SET procedure_version_id = %s WHERE procedure_id = %s",
                            (procedure_version_id, procedure[0]),
                        )
                    return {
                        "document_key": document_key,
                        "version_id": version_id,
                        "version_number": next_version,
                        "procedure_version_id": procedure_version_id,
                        "procedure_version_number": procedure_version_number,
                        "schema_version": procedure_schema_version if procedure is not None else None,
                        "procedure_version": selected_contract["procedure_version"] if selected_contract else None,
                    }
            except StorageValidationError:
                raise
            except StorageError:
                raise
            except Exception as error:
                raise StorageError("De nieuwe beheerversie kon niet atomair worden opgeslagen.") from error

    def get_current_extraction_prompt(self) -> dict[str, Any] | None:
        """Lees alleen de actuele bewerkbare extractietaaktekst uit Beheer."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT v.version_id, v.version_number, v.fixed_procedure, v.editable_text,
                           p.procedure_id, p.procedure_key,
                           pv.procedure_version_id, pv.version_number, pv.fixed_instructions,
                           pv.schema_version, pv.schema_definition, pv.allowed_tools,
                           pv.evidence_validation, pv.model_profile, pv.batch_size, pv.max_retries
                    FROM admin_documents AS d
                    JOIN admin_document_current AS c ON c.document_id = d.document_id
                    JOIN admin_document_versions AS v ON v.version_id = c.version_id
                    LEFT JOIN admin_procedures AS p ON p.document_key = d.document_key
                    LEFT JOIN admin_procedure_current AS pc ON pc.procedure_id = p.procedure_id
                    LEFT JOIN admin_procedure_versions AS pv ON pv.procedure_version_id = pc.procedure_version_id
                    WHERE d.document_key = 'prompts_procedures'
                    """,
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                contract = extraction_contract_definition(row[9]) if row[9] in {"signal-card-v1", "signal-card-v2"} else None
                return {
                    "version_id": str(row[0]),
                    "version_number": row[1],
                    "fixed_procedure": contract["fixed_instructions"] if contract else row[2],
                    "editable_text": row[3],
                    "procedure_id": str(row[4]) if row[4] is not None else None,
                    "procedure_key": row[5],
                    "procedure_version_id": str(row[6]) if row[6] is not None else None,
                    "procedure_version_number": row[7],
                    "procedure_version": contract["procedure_version"] if contract else None,
                    "task_text": contract["task_text"] if contract else None,
                    "fixed_instructions": row[8],
                    "schema_version": row[9],
                    "schema": _json_value(row[10]) if row[10] is not None else {},
                    "allowed_tools": _json_value(row[11]) if row[11] is not None else [],
                    "evidence_validation": _json_value(row[12]) if row[12] is not None else {},
                    "model_profile": _json_value(row[13]) if row[13] is not None else {},
                    "batch_size": row[14],
                    "max_retries": row[15],
                }
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De actuele extractieprompt kon niet worden gelezen.") from error

    def set_model_budget_limit(self, limit_eur: Decimal) -> dict[str, Any]:
        """Verhoog of verlaag de gezamenlijke modelbudgetgrens. Bestede en gereserveerde bedragen blijven staan."""
        if not isinstance(limit_eur, Decimal) or limit_eur < 0:
            raise StorageValidationError("Kies een budgetgrens van 0 euro of meer.")
        with self._writer_lock, self._connect() as connection:
            connection.execute("UPDATE extraction_budget_register SET limit_eur = %s, updated_at = CURRENT_TIMESTAMP WHERE budget_key = 'first-model-trial'", (str(limit_eur),))
        return self.get_execution_overview()["budget"]
