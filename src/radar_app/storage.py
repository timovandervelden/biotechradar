"""PostgreSQL-opslag voor de nieuwe pipeline.

`ResearchStore` is de gevel. Dit bestand bevat verbinding, schrijfslot,
schema-initialisatie, zaaddata en het gezamenlijke budget. Elk domein staat in
een eigen bestand:

- storage_entities.py: objectidentiteiten en canonieke events
- storage_admin.py: procedures, prompts, modelprofielen en uitvoering
- storage_context.py: contextbibliotheek en contextonderzoek
- storage_sources.py: bronnen, inventaris en herbeoordeling
- storage_signal_cards.py: extractieruns en signaalkaarten
- storage_review.py: menselijke review en inspectie
- storage_batches.py: artikelbatches, proeven en corpusruns
- storage_triage.py, storage_ontwikkelingen.py, storage_ai_runs.py: triage, ontwikkelingen en de runs van AI-stappen
- storage_intake.py, storage_bronoverzicht.py, storage_backup.py: inname, bronoverzicht, back-up
"""

from __future__ import annotations

import json
from copy import deepcopy
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from threading import RLock, local
from typing import Any
from uuid import uuid4

from . import storage_budget
from .configuration import RadarConfig
from .signaalkaart_contract import signal_card_schema
from .storage_backup import StorageBackupMixin
from .storage_ai_runs import AiRunStoreMixin
from .storage_bronoverzicht import BronoverzichtStoreMixin
from .storage_ontwikkelingen import OntwikkelingStoreMixin
from .storage_triage import TriageStoreMixin
from .storage_intake import IntakeDetailStoreMixin, IntakeStoreMixin
from .storage_signal_feed import SignalFeedStoreMixin
from .storage_companies import CompanyStoreMixin
from .storage_daily_intake import DailyIntakeStoreMixin
from .storage_groepen import SignalGroupStoreMixin
from .storage_oordelen import RadarOordeelStoreMixin
from .storage_beleid import BeleidIndelingStoreMixin
from .storage_placements import PlacementStoreMixin, vul_oude_uitkomsten
from .storage_own_intake import OwnIntakeStoreMixin
from .storage_jobs import JobStoreMixin
from .storage_core import (  # noqa: F401 - StorageBudgetError en StorageConflictError worden hier ook geïmporteerd
    ProcessingBusyError,
    StorageBudgetError,
    StorageConflictError,
    StorageError,
    StorageValidationError,
    _json_value,
    _serializable,
)
from .context_management import (
    CONTEXT_EDITABLE_INSTRUCTIONS,
    CONTEXT_PROCEDURE_CONTRACT,
    CONTEXT_TYPES,
    QUESTION_PLACEHOLDER,
    QUESTION_SLOTS,
    context_question_default,
    context_question_status,
    question_id,
)
from .storage_definitions import ADMIN_SECTIONS, PROCEDURE_DEFINITIONS  # noqa: F401 - bestaande imports
from .storage_entities import EntityEventStoreMixin
from .storage_admin import AdminStoreMixin
from .storage_context import ContextStoreMixin
from .storage_sources import SourceStoreMixin
from .storage_signal_cards import SignalCardStoreMixin
from .storage_review import ReviewStoreMixin
from .storage_batches import BatchStoreMixin


class ResearchStore(
    EntityEventStoreMixin,
    AdminStoreMixin,
    ContextStoreMixin,
    SourceStoreMixin,
    SignalCardStoreMixin,
    ReviewStoreMixin,
    BatchStoreMixin,
    BronoverzichtStoreMixin,
    TriageStoreMixin,
    OntwikkelingStoreMixin,
    AiRunStoreMixin,
    IntakeStoreMixin,
    IntakeDetailStoreMixin,
    SignalFeedStoreMixin,
    CompanyStoreMixin,
    DailyIntakeStoreMixin,
    PlacementStoreMixin,
    SignalGroupStoreMixin,
    RadarOordeelStoreMixin,
    BeleidIndelingStoreMixin,
    OwnIntakeStoreMixin,
    JobStoreMixin,
    StorageBackupMixin,
):
    """One-writer PostgreSQL store with append-only content versions."""

    _writer_lock = RLock()

    def __init__(self, config: RadarConfig):
        self.config = config
        self._processing = local()
        self._initialized = False

    def _open_connection(self):
        try:
            import psycopg
        except ImportError as error:
            raise StorageError(
                "De PostgreSQL-driver ontbreekt. Installeer requirements-new-pipeline.txt."
            ) from error
        try:
            return psycopg.connect(self.config.research_database_url, connect_timeout=5)
        except Exception as error:  # psycopg exposes several operational subclasses
            raise StorageError(
                "De eigen PostgreSQL-onderzoeksopslag is niet bereikbaar. Controleer de omgeving en database-URL."
            ) from error

    @contextmanager
    def _connect(self):
        # Alle transacties binnen een verwerking gebruiken dezelfde slotsessie.
        # Verlies van die verbinding mag geen nieuwe schrijfsessie openen.
        active = getattr(self._processing, "connection", None)
        if active is not None:
            with active.transaction():
                yield active
        else:
            with self._open_connection() as connection:
                yield connection

    @contextmanager
    def processing_lock(self):
        """Eén actieve verwerking per onderzoeksdatabase, ook tussen processen."""
        active = getattr(self._processing, "connection", None)
        if active is not None:
            active.execute("SELECT 1")
            yield
            return
        with self._open_connection() as connection:
            connection.autocommit = True
            acquired = connection.execute("SELECT pg_try_advisory_lock(724106, 1)").fetchone()[0]
            if not acquired:
                raise ProcessingBusyError("Er loopt al een verwerking. Bekijk de voortgang en hervat later zelf.")
            self._processing.connection = connection
            try:
                yield
            finally:
                self._processing.connection = None
                # Sluiten geeft het sessieslot ook na fouten vrij.

    def ping(self) -> None:
        """Controleer dat de database nu antwoordt. Gooit StorageError als dat niet zo is."""
        try:
            with self._open_connection() as connection:
                connection.execute("select 1")
        except StorageError:
            raise
        except Exception as error:  # psycopg exposes several operational subclasses
            raise StorageError("De eigen PostgreSQL-onderzoeksopslag antwoordt niet.") from error

    def initialize(self) -> None:
        if self._initialized:
            return
        with self._writer_lock:
            if self._initialized:
                return
            try:
                schema = self.config.schema_path.read_text(encoding="utf-8")
                with self._connect() as connection:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_advisory_xact_lock(724106, 2)")
                        cursor.execute(schema)
                        # De bestaande VPS-opslag kan al vóór de vraagactivatie bestaan.
                        # Deze idempotente schema-aanvulling bewaart die inhoud en maakt
                        # de nieuwe versievelden beschikbaar vóór de beheerseed draait.
                        cursor.execute(
                            "ALTER TABLE context_question_versions "
                            "ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE"
                        )
                        vul_oude_uitkomsten(cursor)
                        self._seed_admin(cursor)
                        self._seed_procedures(cursor)
                        self._ensure_context_procedure_seed(cursor)
                        self._seed_context_questions(cursor)
                self._initialized = True
            except StorageError:
                raise
            except Exception as error:
                raise StorageError("De minimale onderzoeksopslag kon niet worden aangemaakt.") from error

    @staticmethod
    def _seed_admin(cursor) -> None:
        for document_key, _label in ADMIN_SECTIONS:
            document_id = str(uuid4())
            cursor.execute(
                """
                INSERT INTO admin_documents(document_id, document_key)
                VALUES (%s, %s)
                ON CONFLICT (document_key) DO NOTHING
                """,
                (document_id, document_key),
            )
            cursor.execute(
                "SELECT document_id FROM admin_documents WHERE document_key = %s",
                (document_key,),
            )
            row = cursor.fetchone()
            if row is None:
                raise StorageError("Beheeronderdeel kon niet worden aangemaakt.")
            cursor.execute(
                "SELECT version_id FROM admin_document_versions WHERE document_id = %s LIMIT 1",
                (row[0],),
            )
            if cursor.fetchone() is not None:
                continue
            version_id = str(uuid4())
            fixed_procedure = (
                "V3-scope wordt alleen-lezen overgenomen; lokale tekst is een concept en heeft geen effect op V3, intake of modelinvoer."
                if document_key == "domain_scope"
                else CONTEXT_PROCEDURE_CONTRACT["fixed_instructions"]
                if document_key == "context_questions"
                else "Vaste proceduregrens blijft zichtbaar; koppeling volgt in een vervolgticket."
            )
            editable_text = (
                "Nog geen V3-scopeconfiguratie ingelezen; lokale wijzigingen blijven concept."
                if document_key == "domain_scope"
                else CONTEXT_EDITABLE_INSTRUCTIONS
                if document_key == "context_questions"
                else "Vorm een korte brongebonden kandidaatontwikkeling uit de geselecteerde eventversies en relevante kaartclaims. Benoem ondersteuning, tegenspraak, nuancering, herhaling, onbekenden en dekking."
                if document_key == "development_procedure"
                else "Nog niet aangesloten in ticket 02."
            )
            cursor.execute(
                """
                INSERT INTO admin_document_versions(
                    version_id, document_id, version_number, status, fixed_procedure, editable_text
                ) VALUES (%s, %s, 1, %s, %s, %s)
                """,
                (
                    version_id,
                    row[0],
                    "available" if document_key in {"context_questions", "development_procedure"} else "not_connected",
                    fixed_procedure,
                    editable_text,
                ),
            )
            cursor.execute(
                """
                INSERT INTO admin_document_current(document_id, version_id)
                VALUES (%s, %s)
                """,
                (row[0], version_id),
            )

    @staticmethod
    def _seed_procedures(cursor) -> None:
        """Create fixed procedure identities and append code-owned schema upgrades."""
        for document_key, _label in ADMIN_SECTIONS:
            definition = PROCEDURE_DEFINITIONS[document_key]
            procedure_id = str(uuid4())
            cursor.execute(
                """
                INSERT INTO admin_procedures(procedure_id, procedure_key, document_key, label)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (document_key) DO NOTHING
                """,
                (procedure_id, definition["procedure_key"], document_key, definition["label"]),
            )
            cursor.execute(
                "SELECT procedure_id FROM admin_procedures WHERE document_key = %s",
                (document_key,),
            )
            procedure = cursor.fetchone()
            if procedure is None:
                raise StorageError("Procedure-identiteit kon niet worden aangemaakt.")
            cursor.execute(
                "SELECT procedure_version_id FROM admin_procedure_versions WHERE procedure_id = %s LIMIT 1",
                (procedure[0],),
            )
            if cursor.fetchone() is not None:
                continue
            cursor.execute(
                "SELECT version_id FROM admin_document_versions WHERE document_id = (SELECT document_id FROM admin_documents WHERE document_key = %s) ORDER BY version_number LIMIT 1",
                (document_key,),
            )
            prompt_row = cursor.fetchone()
            prompt_version_id = prompt_row[0] if document_key in {"prompts_procedures", "context_questions", "development_procedure"} and prompt_row else None
            schema_definition: dict[str, Any] = {}
            if document_key == "prompts_procedures":
                schema_definition = signal_card_schema()
            elif document_key == "context_questions":
                schema_definition = deepcopy(CONTEXT_PROCEDURE_CONTRACT["schema"])
            version_id = str(uuid4())
            cursor.execute(
                """
                INSERT INTO admin_procedure_versions(
                    procedure_version_id, procedure_id, version_number, status, prompt_version_id,
                    fixed_instructions, schema_version, schema_definition, allowed_tools,
                    evidence_validation, model_profile, batch_size, max_retries
                ) VALUES (%s, %s, 1, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
                """,
                (
                    version_id,
                    procedure[0],
                    definition["status"],
                    prompt_version_id,
                    definition["fixed_instructions"],
                    definition["schema_version"],
                    json.dumps(schema_definition, ensure_ascii=False),
                    json.dumps(definition["allowed_tools"], ensure_ascii=False),
                    json.dumps(definition["evidence_validation"], ensure_ascii=False),
                    json.dumps(definition["model_profile"], ensure_ascii=False),
                    definition["batch_size"],
                    definition["max_retries"],
                ),
            )
            cursor.execute(
                "INSERT INTO admin_procedure_current(procedure_id, procedure_version_id) VALUES (%s, %s)",
                (procedure[0], version_id),
            )

    @staticmethod
    def _seed_context_questions(cursor) -> None:
        """Maak de vaste vraagplaatsen en voeg gekozen standaardteksten append-only toe."""
        for context_type in CONTEXT_TYPES:
            for slot_number in QUESTION_SLOTS:
                key = question_id(context_type, slot_number)
                default_text, default_active = context_question_default(context_type, slot_number)
                question_uuid = str(uuid4())
                cursor.execute(
                    """
                    INSERT INTO context_questions(question_id, question_key, context_type, slot_number)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (context_type, slot_number) DO NOTHING
                    """,
                    (question_uuid, key, context_type, slot_number),
                )
                cursor.execute(
                    "SELECT question_id FROM context_questions WHERE context_type = %s AND slot_number = %s",
                    (context_type, slot_number),
                )
                question = cursor.fetchone()
                if question is None:
                    raise StorageError("Een contextvraagplaats kon niet worden aangemaakt.")
                cursor.execute(
                    """
                    SELECT v.question_version_id, v.version_number, v.text, v.is_active, v.changed_by
                    FROM context_question_versions AS v
                    JOIN context_question_current AS c ON c.question_version_id = v.question_version_id
                    WHERE v.question_id = %s
                    """,
                    (question[0],),
                )
                current = cursor.fetchone()
                if current is None:
                    version_uuid = str(uuid4())
                    cursor.execute(
                        """
                        INSERT INTO context_question_versions(
                            question_version_id, question_id, version_number, text, status,
                            is_active, is_frozen, changed_by
                        ) VALUES (%s, %s, 1, %s, %s, %s, FALSE, %s)
                        """,
                        (version_uuid, question[0], default_text, context_question_status(default_text), default_active, "systeembeheer"),
                    )
                    cursor.execute(
                        """
                        INSERT INTO context_question_current(question_id, question_version_id)
                        VALUES (%s, %s)
                        """,
                        (question[0], version_uuid),
                    )
                elif (
                    current[1] == 1
                    and current[2] == QUESTION_PLACEHOLDER
                    and current[4] == "systeembeheer"
                    and default_text != QUESTION_PLACEHOLDER
                ):
                    cursor.execute(
                        "SELECT version_number FROM context_question_versions WHERE question_id = %s ORDER BY version_number DESC LIMIT 1 FOR UPDATE",
                        (question[0],),
                    )
                    highest_version = cursor.fetchone()
                    if highest_version is None:
                        raise StorageError("De contextvraag heeft geen versiehistorie.")
                    if highest_version[0] != current[1]:
                        continue
                    version_uuid = str(uuid4())
                    cursor.execute(
                        """
                        INSERT INTO context_question_versions(
                            question_version_id, question_id, version_number, text, status,
                            is_active, is_frozen, previous_version_id, changed_by
                        ) VALUES (%s, %s, %s, %s, %s, %s, FALSE, %s, %s)
                        """,
                        (version_uuid, question[0], highest_version[0] + 1, default_text, context_question_status(default_text), default_active, current[0], "systeembeheer"),
                    )
                    cursor.execute("UPDATE context_question_current SET question_version_id = %s WHERE question_id = %s", (version_uuid, question[0]))

    @staticmethod
    def _ensure_context_procedure_seed(cursor) -> None:
        """Upgrade the old not-connected context placeholder append-only."""
        cursor.execute(
            """
            SELECT d.document_id, v.version_id, v.version_number, v.fixed_procedure, v.editable_text
            FROM admin_documents AS d
            JOIN admin_document_current AS c ON c.document_id = d.document_id
            JOIN admin_document_versions AS v ON v.version_id = c.version_id
            WHERE d.document_key = 'context_questions'
            FOR UPDATE
            """
        )
        document = cursor.fetchone()
        if document is None:
            raise StorageError("Het beheeronderdeel Context en vragen ontbreekt.")
        fixed = CONTEXT_PROCEDURE_CONTRACT["fixed_instructions"]
        editable = "Onderzoek de gekozen contextsoort binnen de bevroren bron- en contextversies. Houd bronfeit, afgeleide relatie, AI-hypothese, onbekenden, gaten en tegenbewijs afzonderlijk zichtbaar."
        prompt_version_id = document[1]
        legacy_fixed = "Vaste proceduregrens blijft zichtbaar; koppeling volgt in een vervolgticket."
        legacy_editable = "Nog niet aangesloten in ticket 02."
        is_first_not_connected_placeholder = (
            document[2] == 1
            and document[3] == legacy_fixed
            and document[4] == legacy_editable
        )
        if is_first_not_connected_placeholder:
            prompt_version_id = str(uuid4())
            cursor.execute(
                "INSERT INTO admin_document_versions(version_id, document_id, version_number, status, fixed_procedure, editable_text) VALUES (%s, %s, %s, 'available', %s, %s)",
                (prompt_version_id, document[0], document[2] + 1, fixed, editable),
            )
            cursor.execute("UPDATE admin_document_current SET version_id = %s WHERE document_id = %s", (prompt_version_id, document[0]))
        cursor.execute(
            """
            SELECT p.procedure_id, v.procedure_version_id, v.version_number, v.status,
                   v.prompt_version_id, v.fixed_instructions, v.schema_version,
                   v.schema_definition, v.allowed_tools, v.evidence_validation,
                   v.model_profile, v.batch_size, v.max_retries
            FROM admin_procedures AS p
            JOIN admin_procedure_current AS c ON c.procedure_id = p.procedure_id
            JOIN admin_procedure_versions AS v ON v.procedure_version_id = c.procedure_version_id
            WHERE p.document_key = 'context_questions'
            FOR UPDATE
            """
        )
        procedure = cursor.fetchone()
        if procedure is None:
            raise StorageError("De contextprocedure ontbreekt.")
        if (
            procedure[3] != "available"
            or str(procedure[4]) != str(prompt_version_id)
            or procedure[5] != fixed
            or procedure[6] != CONTEXT_PROCEDURE_CONTRACT["schema_version"]
            or procedure[7] != CONTEXT_PROCEDURE_CONTRACT["schema"]
        ):
            existing_model_profile = _json_value(procedure[10])
            if existing_model_profile is None:
                existing_model_profile = CONTEXT_PROCEDURE_CONTRACT["model_profile"]
            existing_batch_size = procedure[11] if procedure[11] is not None else CONTEXT_PROCEDURE_CONTRACT["batch_size"]
            existing_max_retries = procedure[12] if procedure[12] is not None else CONTEXT_PROCEDURE_CONTRACT["max_retries"]
            procedure_version_id = str(uuid4())
            cursor.execute(
                """
                INSERT INTO admin_procedure_versions(
                    procedure_version_id, procedure_id, version_number, status, prompt_version_id,
                    fixed_instructions, schema_version, schema_definition, allowed_tools,
                    evidence_validation, model_profile, batch_size, max_retries
                ) VALUES (%s, %s, %s, 'available', %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
                """,
                (
                    procedure_version_id, procedure[0], procedure[2] + 1, prompt_version_id,
                    fixed, CONTEXT_PROCEDURE_CONTRACT["schema_version"],
                    json.dumps(CONTEXT_PROCEDURE_CONTRACT["schema"], ensure_ascii=False),
                    json.dumps(CONTEXT_PROCEDURE_CONTRACT["allowed_tools"], ensure_ascii=False),
                    json.dumps(CONTEXT_PROCEDURE_CONTRACT["evidence_validation"], ensure_ascii=False),
                    json.dumps(existing_model_profile, ensure_ascii=False),
                    existing_batch_size, existing_max_retries,
                ),
            )
            cursor.execute("UPDATE admin_procedure_current SET procedure_version_id = %s WHERE procedure_id = %s", (procedure_version_id, procedure[0]))

    def save_test_content(
        self, object_key: str, object_type: str, content: dict[str, Any], provenance: dict[str, Any]
    ) -> dict[str, Any]:
        if not object_key.strip() or object_type not in {"signal", "organization", "technology", "development"}:
            raise StorageValidationError("Testinhoud mist een geldige object-sleutel of objectsoort.")
        if not isinstance(content, dict) or not isinstance(provenance, dict):
            raise StorageValidationError("Testinhoud en herkomst moeten JSON-objecten zijn.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT object_id, object_type FROM research_objects WHERE object_key = %s FOR UPDATE",
                        (object_key,),
                    )
                    row = cursor.fetchone()
                    if row is None:
                        object_id = str(uuid4())
                        cursor.execute(
                            """
                            INSERT INTO research_objects(object_id, object_key, object_type)
                            VALUES (%s, %s, %s)
                            """,
                            (object_id, object_key, object_type),
                        )
                        previous_id = None
                        version_number = 1
                    else:
                        if row[1] != object_type:
                            raise StorageValidationError(
                                "Een bestaande onderzoeksidentiteit mag niet van objectsoort veranderen."
                            )
                        object_id = row[0]
                        cursor.execute(
                            """
                            SELECT version_id, version_number
                            FROM research_object_versions
                            WHERE object_id = %s
                            ORDER BY version_number DESC
                            LIMIT 1
                            FOR UPDATE
                            """,
                            (object_id,),
                        )
                        previous = cursor.fetchone()
                        previous_id = previous[0] if previous else None
                        version_number = (previous[1] + 1) if previous else 1
                    version_id = str(uuid4())
                    cursor.execute(
                        """
                        INSERT INTO research_object_versions(
                            version_id, object_id, version_number, payload, provenance, previous_version_id
                        ) VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s)
                        RETURNING created_at
                        """,
                        (
                            version_id,
                            object_id,
                            version_number,
                            json.dumps(content, ensure_ascii=False),
                            json.dumps(provenance, ensure_ascii=False),
                            previous_id,
                        ),
                    )
                    created_at = cursor.fetchone()[0]
                    return {
                        "object_id": str(object_id),
                        "object_key": object_key,
                        "object_type": object_type,
                        "version_id": version_id,
                        "version_number": version_number,
                        "content": content,
                        "provenance": provenance,
                        "created_at": _serializable(created_at),
                    }
            except StorageValidationError:
                raise
            except StorageError:
                raise
            except Exception as error:
                raise StorageError("Testinhoud kon atomair worden opgeslagen.") from error

    def get_object(self, object_key: str) -> dict[str, Any] | None:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT o.object_id, o.object_key, o.object_type,
                           v.version_id, v.version_number, v.payload, v.provenance, v.created_at
                    FROM research_objects AS o
                    JOIN research_object_versions AS v ON v.object_id = o.object_id
                    WHERE o.object_key = %s
                    ORDER BY v.version_number DESC
                    LIMIT 1
                    """,
                    (object_key,),
                )

                row = cursor.fetchone()
                if row is None:
                    return None
                return {
                    "object_id": str(row[0]),
                    "object_key": row[1],
                    "object_type": row[2],
                    "version_id": str(row[3]),
                    "version_number": row[4],
                    "content": _json_value(row[5]),
                    "provenance": _json_value(row[6]),
                    "created_at": _serializable(row[7]),
                }
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De onderzoeksopslag kon niet worden gelezen.") from error

    # RADAR-07: identiteiten en brongebonden vermeldingen. Deze route gebruikt
    # geen modeltransport. Alle wijzigingen zijn append-only behalve de keuze
    # welke laatste linkversie de actuele leesroute oplevert.
    def reserve_model_budget(self, reservation_eur: Decimal, message: str = "De reservering voor deze modelaanroep past niet binnen het resterende gezamenlijke budget van €5.") -> dict[str, Any]:
        """Reserveer budget voor een modelaanroep zonder eigen pogingentabel."""
        try:
            reservation_eur = Decimal(str(reservation_eur))
        except (InvalidOperation, TypeError, ValueError) as error:
            raise StorageValidationError("De tijdelijke budgetreservering is ongeldig.") from error
        if not reservation_eur.is_finite() or reservation_eur < 0:
            raise StorageValidationError("De tijdelijke budgetreservering moet eindig en niet-negatief zijn.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    storage_budget.reserve(cursor, reservation_eur, message)
                    return {"status": "reserved", "reservation_eur": str(reservation_eur)}
            except (StorageValidationError, StorageError):
                raise
            except Exception as error:
                raise StorageError("De tijdelijke budgetreservering kon niet worden vastgelegd.") from error

    def settle_model_budget(self, reservation_eur: Decimal, **values: Any) -> dict[str, Any]:
        """Geef een reservering vrij en boek werkelijk of onbekend verbruik."""
        status = values.get("status")
        if status not in {"succeeded", "invalid", "uncertain", "blocked"}:
            raise StorageValidationError("Ongeldige status voor de tijdelijke open vraag.")
        cost_status = values.get("cost_status") or "unknown"
        if cost_status not in {"known", "unknown", "not_started"}:
            raise StorageValidationError("Ongeldige kostenstatus voor de tijdelijke open vraag.")
        try:
            reservation_eur = Decimal(str(reservation_eur))
            actual = Decimal(str(values["actual_cost_eur"])) if values.get("actual_cost_eur") is not None else None
        except (InvalidOperation, TypeError, ValueError) as error:
            raise StorageValidationError("De tijdelijke kostenmetadata is ongeldig.") from error
        if not reservation_eur.is_finite() or reservation_eur < 0 or (actual is not None and (not actual.is_finite() or actual < 0)):
            raise StorageValidationError("De tijdelijke kostenmetadata moet eindig en niet-negatief zijn.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    storage_budget.settle(cursor, reservation_eur, actual, cost_status)
                    return {"status": status, "cost_status": cost_status, "actual_cost_eur": str(actual) if actual is not None else None}
            except (StorageValidationError, StorageError):
                raise
            except Exception as error:
                raise StorageError("De tijdelijke kostenmetadata kon niet worden bijgewerkt.") from error
