"""Atomische back-up en herstel van het onderzoeksgeheugen.

De mixin gebruikt de verbinding en schrijverslock van ResearchStore.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .context_management import QUESTION_PLACEHOLDER
from .storage_core import StorageError, StorageValidationError, _json_value, _serializable
from .storage_placements import vul_oude_uitkomsten


# Expliciete kolommen en JSON-posities voor bron- en batchherstel.
SOURCE_BACKUP_TABLES = {
    "source_inventory_runs": ("run_id source_database_id source_database_path observed_at population_count source_identity summary created_at", {5, 6}),
    "source_sync_runs": ("sync_run_id source_kind status started_at finished_at inventory_run_id last_source_version_id found_count new_versions changed_records error created_at", set()),
    "source_records": ("record_id record_key source_id source_raw_id source_item_id current_version_id created_at", set()),
    "source_record_versions": ("version_id record_id version_number source_version content_hash metadata_hash scope_hash payload inventory_run_id created_at", {7}),
    "source_inventory_members": ("run_id version_id", set()),
    "source_duplicate_links": ("duplicate_id version_id duplicate_of_version_id duplicate_kind reason created_at", set()),
    "source_scope_configs": ("scope_config_id source_database_id config_version status payload provenance created_at", {4, 5}),
    "source_trial_manifests": ("manifest_id run_id selection_basis source_version_ids requested_size created_at", {3}),
    "source_reassessment_marks": ("mark_id previous_source_version_id source_version_id target_type target_id reason status created_at", set()),
}

TRIAL_BACKUP_TABLES = {
    "chain_trial_runs": ("trial_id manifest_id selection frozen_protocol steps status error created_at updated_at", {2, 3, 4}),
}

CORPUS_BACKUP_TABLES = {
    "full_corpus_runs": ("corpus_run_id inventory_run_id manifest frozen_protocol estimate steps status error created_at updated_at", {2, 3, 4, 5}),
}

BATCH_BACKUP_TABLES = {
    "signal_card_responses": ("attempt_id raw_response created_at", {1}),
    "article_batches": ("batch_id manifest status created_at updated_at", {1}),
    "article_batch_items": ("batch_id position source_version_id frozen_input status reason run_id", {3}),
}

ENTITY_BACKUP_TABLES = {
    "entity_identities": ("identity_id object_type created_at", set()),
    "entity_identity_versions": ("identity_version_id identity_id version_number preferred_name meaning provenance previous_version_id created_at", {5}),
    "event_mentions": ("event_mention_id signal_card_id source_version_id payload created_at", {3}),
    "entity_mentions": ("mention_id signal_card_id source_version_id object_type original_text event_mention_id role role_evidence_refs evidence_refs created_at", {7, 8}),
    "entity_identity_aliases": ("alias_id identity_id alias normalized_alias rationale evidence_refs provenance source_mention_id created_at", {5, 6}),
    "entity_identity_link_versions": ("link_id mention_id identity_id identity_version_id link_version status candidate_label rationale evidence_refs decision_source created_at", {8}),
    "entity_identity_reviews": ("review_id mention_id link_id decision reason created_at", set()),
    "identity_corrections": ("correction_id action old_identity_ids new_identity_ids affected_mention_ids reason created_at", {2, 3, 4}),
    "identity_reassessment_marks": ("mark_id correction_id mention_id target_type target_id reason status created_at", set()),
}

EVENT_BACKUP_TABLES = {
    "canonical_events": ("canonical_event_id created_at", set()),
    "canonical_event_versions": ("canonical_event_version_id canonical_event_id version_number payload provenance source_dependency_status source_dependency_basis change_reason previous_version_id created_at", {3, 4, 6}),
    "canonical_event_membership_versions": ("membership_version_id canonical_event_id event_mention_id membership_version status decision match_basis differences created_at", {6, 7}),
    "event_linking_runs": ("linking_run_id selection rule_version investigated_event_mention_ids investigated_pair_count not_investigated_count coverage_status created_at", {1, 3}),
    "event_link_proposals": ("proposal_id left_event_mention_id right_event_mention_id pair_key decision similarities differences selection status created_at", {5, 6, 7}),
    "event_corrections": ("correction_id action old_event_ids new_event_ids affected_event_mention_ids reason created_at", {2, 3, 4}),
    "event_reassessment_marks": ("mark_id correction_id target_type target_id reason status created_at", set()),
}

REVIEW_BACKUP_TABLES = {
    "review_records": ("review_id subject_type subject_id reviewed_version_id original_version_id review_revision decision original_ai_version original_content source_passage_refs correction missing_information corrected_version_id previous_review_id created_at", {7, 8, 9, 10}),
    "review_subject_versions": ("review_version_id subject_type subject_id version_number based_on_version_id content provenance review_id created_at", {5, 6}),
    "review_reassessment_marks": ("mark_id review_id target_type target_id reason status created_at", set()),
}

DEVELOPMENT_BACKUP_TABLES = {
    "development_batches": ("batch_id extraction_fingerprint selection frozen_input status result_payload raw_response error created_at updated_at", {2, 3, 5, 6}),
    "development_attempts": ("attempt_id batch_id attempt_number status reserved_eur actual_cost_eur cost_status raw_response error created_at updated_at", {7}),
    "development_responses": ("attempt_id raw_response created_at", {1}),
    "development_proposals": ("proposal_id batch_id proposal_number proposal_kind development_object_key development_version_id original_ai_version payload created_at", {6, 7}),
    "development_cycles": ("cycle_id selection discovery_run_id comparison_run_id maintenance_run_id status error created_at updated_at", {1}),
}

CONTEXT_BACKUP_TABLES = {
    "context_cards": ("context_card_id card_key context_type created_at", set()),
    "context_card_versions": ("context_card_version_id context_card_id version_number title administrator reference_date validity_area status local_concept content source_refs previous_version_id is_frozen created_at", {9, 10}),
    "context_card_current": ("context_card_id context_card_version_id", set()),
    "context_questions": ("question_id question_key context_type slot_number created_at", set()),
    "context_question_versions": ("question_version_id question_id version_number text status is_active is_frozen previous_version_id changed_by created_at", set()),
    "context_question_current": ("question_id question_version_id", set()),
    "context_change_history": ("change_id subject_type subject_id action previous_version_id current_version_id changed_by reason created_at", set()),
    "context_downstream_dependencies": ("dependency_id context_card_version_id question_version_id target_type target_id target_version_id created_at", set()),
    "context_reassessment_marks": ("mark_id dependency_id changed_type previous_version_id current_version_id target_type target_id target_version_id reason status created_at", set()),
}

TRANSITION_RESEARCH_BACKUP_TABLES = {
    "context_selection_batches": ("batch_id selection created_at", {1}),
    "transition_research_runs": ("run_id signal_card_id subject_type subject_id reuse_fingerprint frozen_input status result_payload raw_response error created_at updated_at selection_batch_id", {5, 7, 8}),
    "transition_research_attempts": ("attempt_id run_id attempt_number status reserved_eur actual_cost_eur cost_status raw_response error created_at updated_at", {7}),
    "transition_research_responses": ("attempt_id raw_response created_at", {1}),
    "transition_research_results": ("proposal_id run_id proposal_number original_ai_version payload signal_version_id subject_type subject_id context_version_ids created_at", {3, 4, 8}),
    "context_research_inputs": ("input_id reuse_fingerprint frozen_input existing_run_id created_at", {2}),
    "context_selection_items": ("batch_id position input_id error", set()),
}

PROTOTYPE_BACKUP_TABLES = {
    "signal_triage_trials": ("trial_id name card_ids selection_basis created_at", {2, 3}),
    "signal_triage_runs": ("run_id signal_card_id card_version_id reuse_fingerprint catalog_version procedure_version model_id status frozen_input result_payload raw_response usage cost_usd error trial_id created_at updated_at", {8, 9, 10, 11}),
    "signal_triage_labels": ("label_id signal_card_id card_version_id label_kind outcome context_ids note reviewer triage_run_id trial_id created_at", {5}),
    "baseline_synthesis_runs": ("run_id status frozen_input result_payload raw_response usage cost_eur error created_at updated_at", {2, 3, 4, 5}),
    "baseline_developments": ("baseline_id created_at", set()),
    "baseline_development_versions": ("version_id baseline_id version_number status origin content synthesis_run_id changed_by reason created_at", {5}),
    "briefing_editions": ("edition_id title period_from period_to selection created_at", {4}),
    "briefing_summary_runs": ("run_id edition_id status frozen_input result_payload raw_response usage cost_eur error created_at updated_at", {3, 4, 5, 6}),
    "briefing_edition_versions": ("version_id edition_id version_number kind content summary_run_id based_on_version_id author created_at", {4}),
    "development_duiding_runs": ("run_id subject_type subject_key lens status frozen_input result_payload raw_response usage cost_eur error created_at updated_at variant reuse_fingerprint", {5, 6, 7, 8}),
    "duiding_link_reviews": ("review_id run_id question_id ref judgement note reviewer created_at", set()),
    "duiding_settings": ("setting_id variant reason changed_by created_at", set()),
    "benchmark_trials": ("trial_id name manifest steps created_at updated_at", {2, 3}),
    "benchmark_labels": ("label_id trial_id signal_card_id outcome baseline_id role note labeler created_at", set()),
    "source_scope_observations": ("record_key details_hash raw_status observation first_inventory_run_id first_seen_at last_seen_at", {3}),
    "source_scope_jev_runs": ("run_id record_key source_version_id reuse_fingerprint procedure_version model_id status frozen_input result_payload raw_response usage cost_usd error created_at updated_at", {7, 8, 9, 10}),
    "source_scope_labels": ("label_id record_key source_version_id domain_label note reviewer jev_run_id created_at", set()),
    "daily_intake_runs": ("run_id trigger status intake_date inventory_run_id limits selected carded triaged failed note error started_at finished_at", {5, 6, 7, 8, 9}),
    "signal_placement_runs": ("run_id status frozen_input result_payload raw_response usage cost_eur error created_at updated_at", {2, 3, 4, 5}),
    "signal_inhoud_runs": ("run_id status frozen_input result_payload raw_response usage cost_eur error created_at updated_at", {2, 3, 4, 5}),
    "signal_placements": ("placement_id signal_card_id version_number status baseline_id role rationale passage confidence origin run_id changed_by reason created_at knelpuntsoort uitkomst", set()),
    "signal_groups": ("version_id group_key version_number soort naam deelopgave signal_card_ids status baseline_id changed_by reason created_at", {6}),
    "radar_oordelen": ("version_id subject_key version_number oordeel changed_by created_at", set()),
    "beleid_indeling": ("version_id kernpunt kop version_number lijn schuurt herkomst kansen verslag changed_by created_at keuze_uit knelpunt rol", {7, 8}),
    "own_intake_runs": ("run_id trigger status feeds totals error started_at finished_at", {3, 4}),
    "own_intake_articles": ("article_key source_id external_id url title content clean_content published_at text_hash scope extraction first_run_id last_run_id first_fetched_at last_fetched_at", {9, 10}),
}

def _restore_pipeline_tables(cursor, tables: dict, definitions: dict) -> None:
    for table, (column_text, json_positions) in definitions.items():
        columns = column_text.split()
        placeholders = ["%s::jsonb" if index in json_positions else "%s" for index in range(len(columns))]
        rows = tables.get(table, [])
        if table == "entity_identity_versions":
            rows = sorted(rows, key=lambda row: (str(row[1]), int(row[2])))
        if table == "canonical_event_versions":
            rows = sorted(rows, key=lambda row: (str(row[1]), int(row[2])))
        if table == "canonical_event_membership_versions":
            rows = sorted(rows, key=lambda row: (str(row[2]), int(row[3])))
        if table == "review_records":
            rows = sorted(rows, key=lambda row: (str(row[1]), str(row[2]), int(row[5])))
        if table == "review_subject_versions":
            rows = sorted(rows, key=lambda row: (str(row[1]), str(row[2]), int(row[3])))
        if table == "context_card_versions":
            rows = sorted(rows, key=lambda row: (str(row[1]), int(row[2])))
        if table == "context_question_versions":
            rows = sorted(rows, key=lambda row: (str(row[1]), int(row[2])))
        for row in rows:
            if table == "transition_research_runs" and len(row) == len(columns) - 1:
                row = [*row, None]  # Back-ups tot schema 0017 hebben geen selectiebatch.
            if table == "context_question_versions" and len(row) == len(columns) - 1:
                # Oude back-ups hadden nog geen afzonderlijke actieve status.
                row = [*row[:5], row[4] == "available", *row[5:]]
            if table == "source_sync_runs" and len(row) == len(columns) - 1:
                row = [*row[:6], None, *row[6:]]
            if table == "signal_placements" and len(row) < len(columns):
                row = [*row, *[None] * (len(columns) - len(row))]  # Van vóór 0038 zonder soort knelpunt, van vóór 0043 zonder uitkomst.
            if table == "beleid_indeling" and len(row) == len(columns) - 3:
                row = [*row, "lijn", None, None]  # Back-ups van vóór schema 0042 kozen een beleidslijn.
            if table == "development_duiding_runs" and len(row) == len(columns) - 2:
                row = [*row, "A", None]  # Back-ups van vóór schema 0035 hebben geen variant; die runs waren altijd A.
            values = [json.dumps(value, ensure_ascii=False) if index in json_positions else value for index, value in enumerate(row)]
            cursor.execute(f"INSERT INTO {table}({', '.join(columns)}) VALUES ({', '.join(placeholders)}) ON CONFLICT DO NOTHING", values)


class StorageBackupMixin:
    """Back-up en herstel via de verbinding en schrijverslock van ResearchStore."""

    def backup(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                tables = {
                    "research_objects": "SELECT object_id, object_key, object_type, created_at FROM research_objects ORDER BY object_key",
                    "research_object_versions": "SELECT version_id, object_id, version_number, payload, provenance, previous_version_id, created_at FROM research_object_versions ORDER BY object_id, version_number",
                    "admin_documents": "SELECT document_id, document_key, created_at FROM admin_documents ORDER BY document_key",
                    "admin_document_versions": "SELECT version_id, document_id, version_number, status, fixed_procedure, editable_text, created_at FROM admin_document_versions ORDER BY document_id, version_number",
                    "admin_document_current": "SELECT document_id, version_id FROM admin_document_current ORDER BY document_id",
                    "admin_procedures": "SELECT procedure_id, procedure_key, document_key, label, created_at FROM admin_procedures ORDER BY document_key",
                    "admin_procedure_versions": "SELECT procedure_version_id, procedure_id, version_number, status, prompt_version_id, fixed_instructions, schema_version, schema_definition, allowed_tools, evidence_validation, model_profile, batch_size, max_retries, created_at FROM admin_procedure_versions ORDER BY procedure_id, version_number",
                    "admin_procedure_current": "SELECT procedure_id, procedure_version_id FROM admin_procedure_current ORDER BY procedure_id",
                    "extraction_budget_register": "SELECT budget_key, limit_eur, reserved_eur, spent_eur, unknown_eur, updated_at FROM extraction_budget_register ORDER BY budget_key",
                    "signal_card_runs": "SELECT run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload, raw_response, error, created_at, updated_at FROM signal_card_runs ORDER BY created_at, run_id",
                    "signal_card_attempts": "SELECT attempt_id, run_id, attempt_number, status, reserved_eur, actual_cost_eur, cost_status, raw_response, error, created_at, updated_at, chunk_index FROM signal_card_attempts ORDER BY run_id, attempt_number",
                    "signal_card_versions": "SELECT signal_card_id, run_id, source_version_id, extraction_fingerprint, version_number, payload, created_at FROM signal_card_versions ORDER BY signal_card_id",
                    "extraction_proposals": "SELECT proposal_id, signal_card_id, proposal_type, original_ai_version, payload, created_at FROM extraction_proposals ORDER BY proposal_id",
                }
                for table, (columns, _) in {**SOURCE_BACKUP_TABLES, **TRIAL_BACKUP_TABLES, **CORPUS_BACKUP_TABLES, **BATCH_BACKUP_TABLES, **ENTITY_BACKUP_TABLES, **EVENT_BACKUP_TABLES, **REVIEW_BACKUP_TABLES, **DEVELOPMENT_BACKUP_TABLES, **CONTEXT_BACKUP_TABLES, **TRANSITION_RESEARCH_BACKUP_TABLES, **PROTOTYPE_BACKUP_TABLES}.items():
                    tables[table] = f"SELECT {', '.join(columns.split())} FROM {table}"
                snapshot = {"schema_version": "0035-duiding-variants", "tables": {}}
                for table, query in tables.items():
                    cursor.execute(query)
                    snapshot["tables"][table] = [
                        [_serializable(value) for value in row] for row in cursor.fetchall()
                    ]
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, prefix=".radar-backup-", suffix=".tmp") as handle:
                temporary = Path(handle.name)
                json.dump(snapshot, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        except StorageError:
            raise
        except Exception as error:
            if "temporary" in locals():
                temporary.unlink(missing_ok=True)
            raise StorageError("De onderzoeksopslag kon niet worden geback-upt.") from error

    def restore(self, path: Path) -> None:
        try:
            snapshot = json.loads(path.read_text(encoding="utf-8"))
            tables = snapshot["tables"]
            if snapshot["schema_version"] not in {"0001-minimal-research-storage", "0003-signal-card-extraction", "0004-admin-procedures", "0005-article-batches", "0006-entity-resolution", "0007-canonical-events", "0008-versioned-reviews", "0009-development-forming", "0010-development-review", "0011-source-follow-up", "0012-chain-trial", "0013-full-corpus-processing", "0014-context-management", "0015-transition-research", "0016-context-research-profiles", "0017-development-context-research", "0018-context-selection-batches", "0019-context-question-activation", "0020-source-sync-history", "0021-source-sync-last-version", "0022-bounded-source-chunks", "0022-development-cycles", "0023-combined-release", "0024-triage-baseline-briefing", "0025-development-duiding", "0026-benchmark-trial", "0027-intake-scope", "0028-daily-intake", "0028-signal-report", "0029-signal-report", "0030-signal-placement", "0031-baseline-from-signals", "0032-own-intake", "0033-development-codebook", "0035-duiding-variants"}:
                raise ValueError("Onbekende back-upversie.")
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise StorageError("De back-up is ongeldig of niet leesbaar.") from error
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    for saved_input in tables.get("context_research_inputs", []):
                        cursor.execute("SELECT input_id FROM context_research_inputs WHERE reuse_fingerprint = %s", (saved_input[1],))
                        existing_input = cursor.fetchone()
                        if existing_input is not None and str(existing_input[0]) != str(saved_input[0]):
                            raise StorageValidationError("Herstelconflict: dezelfde contextinvoer heeft hier een ander ID. Gebruik een lege herstelopslag.")
                    object_ids: dict[str, str] = {}
                    for row in tables.get("research_objects", []):
                        cursor.execute(
                            """
                            INSERT INTO research_objects(object_id, object_key, object_type, created_at)
                            VALUES (%s, %s, %s, %s)
                            ON CONFLICT (object_key) DO UPDATE SET object_key = EXCLUDED.object_key
                            RETURNING object_id
                            """,
                            tuple(row),
                        )
                        object_ids[str(row[0])] = str(cursor.fetchone()[0])
                    object_version_ids: dict[str, str] = {}
                    for row in tables.get("research_object_versions", []):
                        target_object_id = object_ids.get(str(row[1]), row[1])
                        cursor.execute(
                            "SELECT version_id, payload, provenance, previous_version_id FROM research_object_versions WHERE object_id = %s AND version_number = %s",
                            (target_object_id, row[2]),
                        )
                        existing = cursor.fetchone()
                        if existing is not None:
                            if (
                                _json_value(existing[1]) != row[3]
                                or _json_value(existing[2]) != row[4]
                                or str(existing[3]) != str(row[5])
                            ):
                                raise StorageError(
                                    "De bestaande onderzoeksversie wijkt af; herstel naar een lege of passende tijdelijke opslag."
                                )
                            object_version_ids[str(row[0])] = str(existing[0])
                            continue
                        cursor.execute(
                            "INSERT INTO research_object_versions(version_id, object_id, version_number, payload, provenance, previous_version_id, created_at) VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s) ON CONFLICT DO NOTHING",
                            (
                                row[0],
                                target_object_id,
                                row[2],
                                json.dumps(row[3], ensure_ascii=False),
                                json.dumps(row[4], ensure_ascii=False),
                                object_version_ids.get(str(row[5]), row[5]),
                                row[6],
                            ),
                        )
                        object_version_ids[str(row[0])] = str(row[0])
                    document_ids: dict[str, str] = {}
                    for row in tables.get("admin_documents", []):
                        cursor.execute(
                            """
                            INSERT INTO admin_documents(document_id, document_key, created_at)
                            VALUES (%s, %s, %s)
                            ON CONFLICT (document_key) DO UPDATE SET document_key = EXCLUDED.document_key
                            RETURNING document_id
                            """,
                            tuple(row),
                        )
                        document_ids[str(row[0])] = str(cursor.fetchone()[0])
                    version_ids: dict[str, str] = {}
                    for row in tables.get("admin_document_versions", []):
                        target_document_id = document_ids.get(str(row[1]), row[1])
                        cursor.execute(
                            """
                            SELECT version_id, status, fixed_procedure, editable_text
                            FROM admin_document_versions
                            WHERE document_id = %s AND version_number = %s
                            """,
                            (target_document_id, row[2]),
                        )
                        existing = cursor.fetchone()
                        if existing is not None:
                            if tuple(existing[1:]) != tuple(row[3:6]):
                                raise StorageError(
                                    "De bestaande beheerhistorie wijkt af; herstel naar een lege of passende tijdelijke opslag."
                                )
                            version_ids[str(row[0])] = str(existing[0])
                            continue
                        cursor.execute(
                            "INSERT INTO admin_document_versions(version_id, document_id, version_number, status, fixed_procedure, editable_text, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                            (row[0], target_document_id, *row[2:]),
                        )
                        version_ids[str(row[0])] = str(row[0])
                    for row in tables.get("admin_document_current", []):
                        cursor.execute(
                            "INSERT INTO admin_document_current(document_id, version_id) VALUES (%s, %s) ON CONFLICT (document_id) DO UPDATE SET version_id = EXCLUDED.version_id",
                            (document_ids.get(str(row[0]), row[0]), version_ids.get(str(row[1]), row[1])),
                        )
                    procedure_ids: dict[str, str] = {}
                    for row in tables.get("admin_procedures", []):
                        target_document_key = row[2]
                        cursor.execute(
                            """
                            INSERT INTO admin_procedures(procedure_id, procedure_key, document_key, label, created_at)
                            VALUES (%s, %s, %s, %s, %s)
                            ON CONFLICT (document_key) DO UPDATE SET document_key = EXCLUDED.document_key
                            RETURNING procedure_id
                            """,
                            (row[0], row[1], target_document_key, row[3], row[4]),
                        )
                        procedure_ids[str(row[0])] = str(cursor.fetchone()[0])
                    procedure_version_ids: dict[str, str] = {}
                    for row in tables.get("admin_procedure_versions", []):
                        target_procedure_id = procedure_ids.get(str(row[1]), row[1])
                        cursor.execute(
                            """
                            SELECT procedure_version_id, status, prompt_version_id, fixed_instructions,
                                   schema_version, schema_definition, allowed_tools, evidence_validation,
                                   model_profile, batch_size, max_retries
                            FROM admin_procedure_versions
                            WHERE procedure_id = %s AND version_number = %s
                            """,
                            (target_procedure_id, row[2]),
                        )
                        existing = cursor.fetchone()
                        if existing is not None:
                            if (
                                existing[1] != row[3]
                                or str(existing[2]) != str(version_ids.get(str(row[4]), row[4]))
                                or existing[3] != row[5]
                                or existing[4] != row[6]
                                or _json_value(existing[5]) != row[7]
                                or _json_value(existing[6]) != row[8]
                                or _json_value(existing[7]) != row[9]
                                or _json_value(existing[8]) != row[10]
                                or existing[9] != row[11]
                                or existing[10] != row[12]
                            ):
                                raise StorageError(
                                    "De bestaande procedurehistorie wijkt af; herstel naar een lege of passende tijdelijke opslag."
                                )
                            procedure_version_ids[str(row[0])] = str(existing[0])
                            continue
                        cursor.execute(
                            """
                            INSERT INTO admin_procedure_versions(
                                procedure_version_id, procedure_id, version_number, status, prompt_version_id,
                                fixed_instructions, schema_version, schema_definition, allowed_tools,
                                evidence_validation, model_profile, batch_size, max_retries, created_at
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s)
                            ON CONFLICT DO NOTHING
                            """,
                            (
                                row[0],
                                target_procedure_id,
                                row[2],
                                row[3],
                                version_ids.get(str(row[4]), row[4]) if row[4] is not None else None,
                                row[5],
                                row[6],
                                json.dumps(row[7], ensure_ascii=False),
                                json.dumps(row[8], ensure_ascii=False),
                                json.dumps(row[9], ensure_ascii=False),
                                json.dumps(row[10], ensure_ascii=False),
                                row[11],
                                row[12],
                                row[13],
                            ),
                        )
                        procedure_version_ids[str(row[0])] = str(row[0])
                    for row in tables.get("admin_procedure_current", []):
                        cursor.execute(
                            "INSERT INTO admin_procedure_current(procedure_id, procedure_version_id) VALUES (%s, %s) ON CONFLICT (procedure_id) DO UPDATE SET procedure_version_id = EXCLUDED.procedure_version_id",
                            (procedure_ids.get(str(row[0]), row[0]), procedure_version_ids.get(str(row[1]), row[1])),
                        )
                    _restore_pipeline_tables(cursor, tables, SOURCE_BACKUP_TABLES)
                    _restore_pipeline_tables(cursor, tables, TRIAL_BACKUP_TABLES)
                    _restore_pipeline_tables(cursor, tables, CORPUS_BACKUP_TABLES)
                    for row in tables.get("extraction_budget_register", []):
                        cursor.execute(
                            """
                            INSERT INTO extraction_budget_register(budget_key, limit_eur, reserved_eur, spent_eur, unknown_eur, updated_at)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            ON CONFLICT (budget_key) DO UPDATE SET limit_eur = EXCLUDED.limit_eur,
                                reserved_eur = EXCLUDED.reserved_eur, spent_eur = EXCLUDED.spent_eur,
                                unknown_eur = EXCLUDED.unknown_eur, updated_at = EXCLUDED.updated_at
                            """,
                            tuple(row),
                        )
                    for row in tables.get("signal_card_runs", []):
                        cursor.execute(
                            """
                            INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload, raw_response, error, created_at, updated_at)
                            VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s)
                            ON CONFLICT (run_id) DO NOTHING
                            """,
                            (row[0], row[1], row[2], row[3], json.dumps(row[4], ensure_ascii=False), json.dumps(row[5], ensure_ascii=False) if row[5] is not None else None, json.dumps(row[6], ensure_ascii=False) if row[6] is not None else None, row[7], row[8], row[9]),
                        )
                    for row in tables.get("signal_card_attempts", []):
                        cursor.execute(
                            """
                            INSERT INTO signal_card_attempts(attempt_id, run_id, attempt_number, status, reserved_eur, actual_cost_eur, cost_status, raw_response, error, created_at, updated_at, chunk_index)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
                            ON CONFLICT (attempt_id) DO NOTHING
                            """,
                            (row[0], row[1], row[2], row[3], row[4], row[5], row[6], json.dumps(row[7], ensure_ascii=False) if row[7] is not None else None, row[8], row[9], row[10], row[11] if len(row) > 11 else None),
                        )
                    for row in tables.get("signal_card_versions", []):
                        cursor.execute(
                            """
                            INSERT INTO signal_card_versions(signal_card_id, run_id, source_version_id, extraction_fingerprint, version_number, payload, created_at)
                            VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)
                            ON CONFLICT (signal_card_id) DO NOTHING
                            """,
                            (row[0], row[1], row[2], row[3], row[4], json.dumps(row[5], ensure_ascii=False), row[6]),
                        )
                    for row in tables.get("extraction_proposals", []):
                        cursor.execute(
                            """
                            INSERT INTO extraction_proposals(proposal_id, signal_card_id, proposal_type, original_ai_version, payload, created_at)
                            VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s)
                            ON CONFLICT (proposal_id) DO NOTHING
                            """,
                            (row[0], row[1], row[2], json.dumps(row[3], ensure_ascii=False), json.dumps(row[4], ensure_ascii=False), row[5]),
                        )
                    _restore_pipeline_tables(cursor, tables, BATCH_BACKUP_TABLES)
                    _restore_pipeline_tables(cursor, tables, ENTITY_BACKUP_TABLES)
                    _restore_pipeline_tables(cursor, tables, EVENT_BACKUP_TABLES)
                    _restore_pipeline_tables(cursor, tables, REVIEW_BACKUP_TABLES)
                    _restore_pipeline_tables(cursor, tables, DEVELOPMENT_BACKUP_TABLES)
                    # Een nieuw geïnitialiseerde herstelopslag heeft alleen lege
                    # systeemvraagplaatsen met willekeurige IDs. Vervang uitsluitend
                    # die ongebruikte placeholders door de exacte back-upidentiteiten.
                    for question in tables.get("context_questions", []):
                        cursor.execute("SELECT question_id FROM context_questions WHERE question_key = %s FOR UPDATE", (question[1],))
                        existing = cursor.fetchone()
                        if existing is None or str(existing[0]) == str(question[0]):
                            continue
                        cursor.execute("""SELECT question_version_id, version_number, text, status, is_active, changed_by, is_frozen
                                          FROM context_question_versions WHERE question_id = %s""", (existing[0],))
                        versions = cursor.fetchall()
                        system_seeded = bool(versions) and all(row[5] == "systeembeheer" for row in versions)
                        placeholder = len(versions) == 1 and tuple(versions[0][1:]) == (1, QUESTION_PLACEHOLDER, "not_filled", False, "systeembeheer", False)
                        if not system_seeded and not placeholder:
                            raise StorageValidationError("Herstel vereist lege contextvraagplaatsen; bestaande vraaginhoud wordt niet overschreven.")
                        cursor.execute("SELECT 1 FROM context_downstream_dependencies WHERE question_version_id = %s", (versions[0][0],))
                        if cursor.fetchone() is not None:
                            raise StorageValidationError("Een gebruikte contextvraagplaats kan niet door herstel worden vervangen.")
                        cursor.execute("SELECT 1 FROM context_change_history WHERE subject_type = 'question' AND subject_id = %s", (existing[0],))
                        if cursor.fetchone() is not None:
                            raise StorageValidationError("Een beheerde contextvraagplaats kan niet door herstel worden vervangen.")
                        cursor.execute("DELETE FROM context_question_current WHERE question_id = %s", (existing[0],))
                        cursor.execute("DELETE FROM context_question_versions WHERE question_id = %s", (existing[0],))
                        cursor.execute("DELETE FROM context_questions WHERE question_id = %s", (existing[0],))
                    _restore_pipeline_tables(cursor, tables, CONTEXT_BACKUP_TABLES)
                    _restore_pipeline_tables(cursor, tables, TRANSITION_RESEARCH_BACKUP_TABLES)
                    _restore_pipeline_tables(cursor, tables, PROTOTYPE_BACKUP_TABLES)
                    vul_oude_uitkomsten(cursor)
            except (StorageError, StorageValidationError):
                raise
            except Exception as error:
                raise StorageError("De back-up kon niet worden teruggezet.") from error
