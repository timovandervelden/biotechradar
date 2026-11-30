CREATE TABLE IF NOT EXISTS radar_schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS research_objects (
    object_id UUID PRIMARY KEY,
    object_key TEXT NOT NULL UNIQUE,
    object_type TEXT NOT NULL CHECK (object_type IN ('signal', 'organization', 'technology', 'development')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS research_object_versions (
    version_id UUID PRIMARY KEY,
    object_id UUID NOT NULL REFERENCES research_objects(object_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    payload JSONB NOT NULL,
    provenance JSONB NOT NULL,
    previous_version_id UUID REFERENCES research_object_versions(version_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (object_id, version_number)
);

CREATE TABLE IF NOT EXISTS admin_documents (
    document_id UUID PRIMARY KEY,
    document_key TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS admin_document_versions (
    version_id UUID PRIMARY KEY,
    document_id UUID NOT NULL REFERENCES admin_documents(document_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    status TEXT NOT NULL CHECK (status IN ('available', 'not_connected')),
    fixed_procedure TEXT NOT NULL,
    editable_text TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (document_id, version_number)
);

CREATE TABLE IF NOT EXISTS admin_document_current (
    document_id UUID PRIMARY KEY REFERENCES admin_documents(document_id),
    version_id UUID NOT NULL UNIQUE REFERENCES admin_document_versions(version_id)
);

-- RADAR-05: afzonderlijke procedure-identiteiten naast de historische beheerleesroute.
CREATE TABLE IF NOT EXISTS admin_procedures (
    procedure_id UUID PRIMARY KEY,
    procedure_key TEXT NOT NULL UNIQUE,
    document_key TEXT NOT NULL UNIQUE REFERENCES admin_documents(document_key),
    label TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS admin_procedure_versions (
    procedure_version_id UUID PRIMARY KEY,
    procedure_id UUID NOT NULL REFERENCES admin_procedures(procedure_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    status TEXT NOT NULL CHECK (status IN ('available', 'not_connected')),
    prompt_version_id UUID REFERENCES admin_document_versions(version_id),
    fixed_instructions TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    schema_definition JSONB NOT NULL,
    allowed_tools JSONB NOT NULL,
    evidence_validation JSONB NOT NULL,
    model_profile JSONB NOT NULL,
    batch_size INTEGER NOT NULL CHECK (batch_size BETWEEN 1 AND 50),
    max_retries INTEGER NOT NULL CHECK (max_retries BETWEEN 0 AND 1),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (procedure_id, version_number)
);

CREATE TABLE IF NOT EXISTS admin_procedure_current (
    procedure_id UUID PRIMARY KEY REFERENCES admin_procedures(procedure_id),
    procedure_version_id UUID NOT NULL UNIQUE REFERENCES admin_procedure_versions(procedure_version_id)
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0001-minimal-research-storage')
ON CONFLICT (version) DO NOTHING;

-- RADAR-01: source-bound V3 inventory.  The payload is immutable evidence;
-- no legacy score, claim, event or dossier tables are copied into this store.
CREATE TABLE IF NOT EXISTS source_inventory_runs (
    run_id UUID PRIMARY KEY,
    source_database_id TEXT NOT NULL,
    source_database_path TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    population_count INTEGER NOT NULL CHECK (population_count >= 0),
    source_identity JSONB NOT NULL,
    summary JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Ticket 06: de bron-sync heeft een eigen operationeel journaal. De
-- inventaris blijft de inhoudelijke bronversie; dit journaal bewaart alleen
-- de uitvoering en haar uitkomst.
CREATE TABLE IF NOT EXISTS source_sync_runs (
    sync_run_id UUID PRIMARY KEY,
    source_kind TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMPTZ,
    inventory_run_id UUID REFERENCES source_inventory_runs(run_id),
    last_source_version_id UUID,
    found_count INTEGER CHECK (found_count IS NULL OR found_count >= 0),
    new_versions INTEGER CHECK (new_versions IS NULL OR new_versions >= 0),
    changed_records INTEGER CHECK (changed_records IS NULL OR changed_records >= 0),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE source_sync_runs ADD COLUMN IF NOT EXISTS last_source_version_id UUID;

CREATE INDEX IF NOT EXISTS source_sync_runs_status_lookup
    ON source_sync_runs(status, started_at DESC);

CREATE TABLE IF NOT EXISTS source_records (
    record_id UUID PRIMARY KEY,
    record_key TEXT NOT NULL UNIQUE,
    source_id TEXT NOT NULL,
    source_raw_id TEXT NOT NULL,
    source_item_id TEXT,
    current_version_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS source_record_versions (
    version_id UUID PRIMARY KEY,
    record_id UUID NOT NULL REFERENCES source_records(record_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    source_version TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    metadata_hash TEXT NOT NULL,
    scope_hash TEXT NOT NULL,
    payload JSONB NOT NULL,
    inventory_run_id UUID NOT NULL REFERENCES source_inventory_runs(run_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (record_id, source_version)
);

-- De bronvelden zonder artikeltekst, en de lengte van die tekst. Lijsten en tellingen lezen dit in plaats van de hele payload.
ALTER TABLE source_record_versions ADD COLUMN IF NOT EXISTS meta JSONB
    GENERATED ALWAYS AS (payload - 'content' - 'clean_content' - 'rss_content' - 'scope_details') STORED;
ALTER TABLE source_record_versions ADD COLUMN IF NOT EXISTS content_chars INTEGER
    GENERATED ALWAYS AS (COALESCE(length(payload ->> 'content'), 0)) STORED;

CREATE TABLE IF NOT EXISTS source_inventory_members (
    run_id UUID NOT NULL REFERENCES source_inventory_runs(run_id),
    version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    PRIMARY KEY (run_id, version_id)
);

CREATE TABLE IF NOT EXISTS source_duplicate_links (
    duplicate_id UUID PRIMARY KEY,
    version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    duplicate_of_version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    duplicate_kind TEXT NOT NULL CHECK (duplicate_kind IN ('same_publication', 'same_text_different_source', 'same_url_different_text')),
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (version_id, duplicate_of_version_id, duplicate_kind)
);

CREATE TABLE IF NOT EXISTS source_scope_configs (
    scope_config_id UUID PRIMARY KEY,
    source_database_id TEXT NOT NULL,
    config_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('available', 'unknown')),
    payload JSONB NOT NULL,
    provenance JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS source_trial_manifests (
    manifest_id UUID PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES source_inventory_runs(run_id),
    selection_basis TEXT NOT NULL,
    source_version_ids JSONB NOT NULL,
    requested_size INTEGER NOT NULL CHECK (requested_size BETWEEN 1 AND 50),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0002-source-inventory')
ON CONFLICT (version) DO NOTHING;

-- RADAR-02: één bevroren bronversie naar één brongebonden signaalkaart.
CREATE TABLE IF NOT EXISTS extraction_budget_register (
    budget_key TEXT PRIMARY KEY,
    limit_eur NUMERIC(12, 6) NOT NULL CHECK (limit_eur >= 0),
    reserved_eur NUMERIC(12, 6) NOT NULL DEFAULT 0 CHECK (reserved_eur >= 0),
    spent_eur NUMERIC(12, 6) NOT NULL DEFAULT 0 CHECK (spent_eur >= 0),
    unknown_eur NUMERIC(12, 6) NOT NULL DEFAULT 0 CHECK (unknown_eur >= 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO extraction_budget_register(budget_key, limit_eur)
VALUES ('first-model-trial', 5.000000)
ON CONFLICT (budget_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS signal_card_runs (
    run_id UUID PRIMARY KEY,
    source_version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    extraction_fingerprint TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    frozen_input JSONB NOT NULL,
    result_payload JSONB,
    raw_response JSONB,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS signal_card_runs_source_version ON signal_card_runs (source_version_id, status);

CREATE TABLE IF NOT EXISTS signal_card_attempts (
    attempt_id UUID PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES signal_card_runs(run_id),
    attempt_number INTEGER NOT NULL CHECK (attempt_number > 0),
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    reserved_eur NUMERIC(12, 6) NOT NULL CHECK (reserved_eur >= 0),
    actual_cost_eur NUMERIC(12, 6),
    cost_status TEXT NOT NULL CHECK (cost_status IN ('known', 'unknown', 'not_started')),
    raw_response JSONB,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (run_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS signal_card_versions (
    signal_card_id TEXT PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES signal_card_runs(run_id),
    source_version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    extraction_fingerprint TEXT NOT NULL UNIQUE,
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS extraction_proposals (
    proposal_id TEXT PRIMARY KEY,
    signal_card_id TEXT NOT NULL REFERENCES signal_card_versions(signal_card_id),
    proposal_type TEXT NOT NULL CHECK (proposal_type IN ('claim', 'event_mention', 'object_mention')),
    original_ai_version JSONB NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0003-signal-card-extraction')
ON CONFLICT (version) DO NOTHING;

INSERT INTO radar_schema_migrations(version)
VALUES ('0004-admin-procedures')
ON CONFLICT (version) DO NOTHING;

-- Ticket 06: selectie en alle invoer worden vóór verwerking bewaard.
CREATE TABLE IF NOT EXISTS article_batches (
    batch_id UUID PRIMARY KEY,
    manifest JSONB NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'partial')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS article_batch_items (
    batch_id UUID NOT NULL REFERENCES article_batches(batch_id),
    position INTEGER NOT NULL CHECK (position >= 0),
    source_version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    frozen_input JSONB,
    status TEXT NOT NULL CHECK (status IN ('not_processed', 'succeeded', 'error', 'insufficient_text', 'deferred')),
    reason TEXT NOT NULL,
    run_id UUID REFERENCES signal_card_runs(run_id),
    PRIMARY KEY (batch_id, source_version_id),
    UNIQUE (batch_id, position)
);

CREATE TABLE IF NOT EXISTS signal_card_responses (
    attempt_id UUID PRIMARY KEY REFERENCES signal_card_attempts(attempt_id),
    raw_response JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0005-article-batches')
ON CONFLICT (version) DO NOTHING;

-- Ticket 14: durable piece-by-piece source extraction within one logical card run.
ALTER TABLE signal_card_attempts ADD COLUMN IF NOT EXISTS chunk_index INTEGER;
CREATE INDEX IF NOT EXISTS signal_card_attempts_run_chunk
    ON signal_card_attempts(run_id, chunk_index, attempt_number);
INSERT INTO radar_schema_migrations(version)
VALUES ('0022-bounded-source-chunks')
ON CONFLICT (version) DO NOTHING;

-- RADAR-07: brongebonden organisatie- en technologie-identiteiten.
-- Identiteitstoewijzing blijft losstaan van extractievoorstellen en eventkoppeling.
CREATE TABLE IF NOT EXISTS entity_identities (
    identity_id UUID PRIMARY KEY,
    object_type TEXT NOT NULL CHECK (object_type IN ('organization', 'technology')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS entity_identity_versions (
    identity_version_id UUID PRIMARY KEY,
    identity_id UUID NOT NULL REFERENCES entity_identities(identity_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    preferred_name TEXT NOT NULL,
    meaning TEXT NOT NULL,
    provenance JSONB NOT NULL,
    previous_version_id UUID REFERENCES entity_identity_versions(identity_version_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (identity_id, version_number)
);

CREATE TABLE IF NOT EXISTS event_mentions (
    event_mention_id TEXT PRIMARY KEY,
    signal_card_id TEXT NOT NULL REFERENCES signal_card_versions(signal_card_id),
    source_version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS entity_mentions (
    mention_id TEXT PRIMARY KEY,
    signal_card_id TEXT NOT NULL REFERENCES signal_card_versions(signal_card_id),
    source_version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    object_type TEXT NOT NULL CHECK (object_type IN ('organization', 'technology')),
    original_text TEXT NOT NULL,
    event_mention_id TEXT REFERENCES event_mentions(event_mention_id),
    role TEXT,
    role_evidence_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    evidence_refs JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS entity_mentions_identity_lookup
    ON entity_mentions(object_type, event_mention_id);

CREATE TABLE IF NOT EXISTS entity_identity_aliases (
    alias_id UUID PRIMARY KEY,
    identity_id UUID NOT NULL REFERENCES entity_identities(identity_id),
    alias TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    rationale TEXT NOT NULL,
    evidence_refs JSONB NOT NULL,
    provenance JSONB NOT NULL,
    source_mention_id TEXT REFERENCES entity_mentions(mention_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (identity_id, normalized_alias)
);

CREATE TABLE IF NOT EXISTS entity_identity_link_versions (
    link_id UUID PRIMARY KEY,
    mention_id TEXT NOT NULL REFERENCES entity_mentions(mention_id),
    identity_id UUID REFERENCES entity_identities(identity_id),
    identity_version_id UUID REFERENCES entity_identity_versions(identity_version_id),
    link_version INTEGER NOT NULL CHECK (link_version > 0),
    status TEXT NOT NULL CHECK (status IN ('unresolved', 'candidate', 'confirmed', 'detached', 'rejected')),
    candidate_label TEXT,
    rationale TEXT NOT NULL,
    evidence_refs JSONB NOT NULL,
    decision_source TEXT NOT NULL CHECK (decision_source IN ('extractie', 'regel', 'menselijke_correctie')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (mention_id, link_version)
);

CREATE INDEX IF NOT EXISTS entity_identity_link_current_lookup
    ON entity_identity_link_versions(mention_id, link_version DESC);

CREATE TABLE IF NOT EXISTS entity_identity_reviews (
    review_id UUID PRIMARY KEY,
    mention_id TEXT NOT NULL REFERENCES entity_mentions(mention_id),
    link_id UUID NOT NULL REFERENCES entity_identity_link_versions(link_id),
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS identity_corrections (
    correction_id UUID PRIMARY KEY,
    action TEXT NOT NULL CHECK (action IN ('confirm', 'detach', 'merge', 'split', 'reject')),
    old_identity_ids JSONB NOT NULL,
    new_identity_ids JSONB NOT NULL,
    affected_mention_ids JSONB NOT NULL,
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS identity_reassessment_marks (
    mark_id UUID PRIMARY KEY,
    correction_id UUID NOT NULL REFERENCES identity_corrections(correction_id),
    mention_id TEXT NOT NULL REFERENCES entity_mentions(mention_id),
    target_type TEXT NOT NULL CHECK (target_type IN ('signal_card', 'event_mention', 'development')),
    target_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'reviewed')) DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0006-entity-resolution')
ON CONFLICT (version) DO NOTHING;

-- RADAR-03: canonieke events blijven los van technische publicatieduplicaten
-- en van de brongebonden eventvermeldingen.
CREATE TABLE IF NOT EXISTS canonical_events (
    canonical_event_id UUID PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS canonical_event_versions (
    canonical_event_version_id UUID PRIMARY KEY,
    canonical_event_id UUID NOT NULL REFERENCES canonical_events(canonical_event_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    payload JSONB NOT NULL,
    provenance JSONB NOT NULL,
    source_dependency_status TEXT NOT NULL CHECK (source_dependency_status IN ('established_dependent', 'possible_dependent', 'unknown')),
    source_dependency_basis JSONB NOT NULL,
    change_reason TEXT NOT NULL,
    previous_version_id UUID REFERENCES canonical_event_versions(canonical_event_version_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (canonical_event_id, version_number)
);

CREATE TABLE IF NOT EXISTS canonical_event_membership_versions (
    membership_version_id UUID PRIMARY KEY,
    canonical_event_id UUID NOT NULL REFERENCES canonical_events(canonical_event_id),
    event_mention_id TEXT NOT NULL REFERENCES event_mentions(event_mention_id),
    membership_version INTEGER NOT NULL CHECK (membership_version > 0),
    status TEXT NOT NULL CHECK (status IN ('included', 'reassigned', 'excluded')),
    decision TEXT NOT NULL CHECK (decision IN ('auto_merged', 'manual_merged', 'review_proposed', 'separate', 'split')),
    match_basis JSONB NOT NULL,
    differences JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (event_mention_id, membership_version)
);

CREATE INDEX IF NOT EXISTS canonical_event_membership_current_lookup
    ON canonical_event_membership_versions(event_mention_id, membership_version DESC);

CREATE TABLE IF NOT EXISTS event_linking_runs (
    linking_run_id UUID PRIMARY KEY,
    selection JSONB NOT NULL,
    rule_version TEXT NOT NULL,
    investigated_event_mention_ids JSONB NOT NULL,
    investigated_pair_count INTEGER NOT NULL CHECK (investigated_pair_count >= 0),
    not_investigated_count INTEGER NOT NULL CHECK (not_investigated_count >= 0),
    coverage_status TEXT NOT NULL CHECK (coverage_status IN ('complete_for_selection', 'partial', 'unknown')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS event_link_proposals (
    proposal_id UUID PRIMARY KEY,
    left_event_mention_id TEXT NOT NULL REFERENCES event_mentions(event_mention_id),
    right_event_mention_id TEXT NOT NULL REFERENCES event_mentions(event_mention_id),
    pair_key TEXT NOT NULL UNIQUE,
    decision TEXT NOT NULL CHECK (decision IN ('review', 'separate')),
    similarities JSONB NOT NULL,
    differences JSONB NOT NULL,
    selection JSONB NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'accepted', 'rejected', 'superseded')) DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS event_corrections (
    correction_id UUID PRIMARY KEY,
    action TEXT NOT NULL CHECK (action IN ('merge', 'split', 'reassess')),
    old_event_ids JSONB NOT NULL,
    new_event_ids JSONB NOT NULL,
    affected_event_mention_ids JSONB NOT NULL,
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS event_reassessment_marks (
    mark_id UUID PRIMARY KEY,
    correction_id UUID NOT NULL REFERENCES event_corrections(correction_id),
    target_type TEXT NOT NULL CHECK (target_type IN ('canonical_event', 'event_mention', 'development')),
    target_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'reviewed')) DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0007-canonical-events')
ON CONFLICT (version) DO NOTHING;

-- RADAR-04/09: één append-only reviewcontract voor kaart- en eventversies.
-- De oorspronkelijke AI-inhoud blijft in de bronobjecten staan; correcties
-- krijgen een eigen inhoudsversie en worden nooit over het origineel heen
-- geschreven.
CREATE TABLE IF NOT EXISTS review_records (
    review_id UUID PRIMARY KEY,
    subject_type TEXT NOT NULL CHECK (subject_type IN ('signal_card', 'event_mention', 'canonical_event')),
    subject_id TEXT NOT NULL,
    reviewed_version_id TEXT NOT NULL,
    original_version_id TEXT NOT NULL,
    review_revision INTEGER NOT NULL CHECK (review_revision > 0),
    decision TEXT NOT NULL CHECK (decision IN ('correct', 'correction_needed', 'not_assessable')),
    original_ai_version JSONB NOT NULL,
    original_content JSONB NOT NULL,
    source_passage_refs JSONB NOT NULL,
    correction JSONB,
    missing_information TEXT,
    corrected_version_id UUID,
    previous_review_id UUID REFERENCES review_records(review_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (subject_type, subject_id, review_revision)
);

CREATE INDEX IF NOT EXISTS review_records_subject_lookup
    ON review_records(subject_type, subject_id, review_revision DESC);

CREATE TABLE IF NOT EXISTS review_subject_versions (
    review_version_id UUID PRIMARY KEY,
    subject_type TEXT NOT NULL CHECK (subject_type IN ('signal_card', 'event_mention', 'canonical_event')),
    subject_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number > 1),
    based_on_version_id TEXT NOT NULL,
    content JSONB NOT NULL,
    provenance JSONB NOT NULL,
    review_id UUID NOT NULL REFERENCES review_records(review_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (subject_type, subject_id, version_number)
);

CREATE INDEX IF NOT EXISTS review_subject_versions_current_lookup
    ON review_subject_versions(subject_type, subject_id, version_number DESC);

CREATE TABLE IF NOT EXISTS review_reassessment_marks (
    mark_id UUID PRIMARY KEY,
    review_id UUID NOT NULL REFERENCES review_records(review_id),
    target_type TEXT NOT NULL CHECK (target_type IN ('signal_card', 'event_mention', 'canonical_event', 'entity_mention', 'development')),
    target_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'reviewed')) DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS review_reassessment_lookup
    ON review_reassessment_marks(target_type, target_id, status);

INSERT INTO radar_schema_migrations(version)
VALUES ('0008-versioned-reviews')
ON CONFLICT (version) DO NOTHING;

-- RADAR-04/ticket 10: expliciet gestarte ontwikkelingsvorming. De batch,
-- pogingen en voorstellen blijven los van de bronkaarten en reviews van
-- latere tickets; een kandidaat wordt als eigen versieerbaar onderzoeksobject
-- opgeslagen.
CREATE TABLE IF NOT EXISTS development_batches (
    batch_id UUID PRIMARY KEY,
    extraction_fingerprint TEXT NOT NULL UNIQUE,
    selection JSONB NOT NULL,
    frozen_input JSONB NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'invalid', 'uncertain', 'blocked')),
    result_payload JSONB,
    raw_response JSONB,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS development_attempts (
    attempt_id UUID PRIMARY KEY,
    batch_id UUID NOT NULL REFERENCES development_batches(batch_id),
    attempt_number INTEGER NOT NULL CHECK (attempt_number > 0),
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    reserved_eur NUMERIC(12, 6) NOT NULL CHECK (reserved_eur >= 0),
    actual_cost_eur NUMERIC(12, 6),
    cost_status TEXT NOT NULL CHECK (cost_status IN ('known', 'unknown', 'not_started')),
    raw_response JSONB,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (batch_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS development_responses (
    attempt_id UUID PRIMARY KEY REFERENCES development_attempts(attempt_id),
    raw_response JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS development_proposals (
    proposal_id TEXT PRIMARY KEY,
    batch_id UUID NOT NULL REFERENCES development_batches(batch_id),
    proposal_number INTEGER NOT NULL CHECK (proposal_number > 0),
    proposal_kind TEXT NOT NULL CHECK (proposal_kind IN ('new_candidate', 'dossier_change', 'no_relation', 'insufficient_evidence', 'deferred')),
    development_object_key TEXT,
    development_version_id UUID,
    original_ai_version JSONB NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (batch_id, proposal_number)
);

CREATE INDEX IF NOT EXISTS development_proposals_development_lookup
    ON development_proposals(development_object_key, created_at);

INSERT INTO radar_schema_migrations(version)
VALUES ('0009-development-forming')
ON CONFLICT (version) DO NOTHING;

-- Ticket 11: dezelfde reviewhistorie, nu per oorspronkelijk voorstel-ID.
ALTER TABLE review_records DROP CONSTRAINT IF EXISTS review_records_subject_type_check;
ALTER TABLE review_records ADD CONSTRAINT review_records_subject_type_check
    CHECK (subject_type IN ('signal_card', 'event_mention', 'canonical_event', 'development_proposal', 'transition_result', 'context_result'));
ALTER TABLE review_subject_versions DROP CONSTRAINT IF EXISTS review_subject_versions_subject_type_check;
ALTER TABLE review_subject_versions ADD CONSTRAINT review_subject_versions_subject_type_check
    CHECK (subject_type IN ('signal_card', 'event_mention', 'canonical_event', 'development_proposal', 'transition_result', 'context_result'));
INSERT INTO radar_schema_migrations(version)
VALUES ('0010-development-review') ON CONFLICT (version) DO NOTHING;

-- Ticket 13: gewijzigde bronversies markeren de werkelijk geraakte onderbouwing.
-- Een broncorrectie maakt geen bestaand object ongedaan en start geen verwerking.
CREATE TABLE IF NOT EXISTS source_reassessment_marks (
    mark_id UUID PRIMARY KEY,
    previous_source_version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    source_version_id UUID NOT NULL REFERENCES source_record_versions(version_id),
    target_type TEXT NOT NULL CHECK (target_type IN ('signal_card', 'event_mention', 'canonical_event', 'entity_mention', 'development', 'development_proposal', 'transition_result', 'context_result')),
    target_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'reviewed', 'deferred')) DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (previous_source_version_id, source_version_id, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS source_reassessment_lookup
    ON source_reassessment_marks(status, source_version_id, target_type);

INSERT INTO radar_schema_migrations(version)
VALUES ('0011-source-follow-up') ON CONFLICT (version) DO NOTHING;

-- Ticket 14: inspecteerbare, begrensde ketenproef bovenop de bestaande records.
CREATE TABLE IF NOT EXISTS chain_trial_runs (
    trial_id UUID PRIMARY KEY,
    manifest_id UUID NOT NULL REFERENCES source_trial_manifests(manifest_id),
    selection JSONB NOT NULL,
    frozen_protocol JSONB NOT NULL,
    steps JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'partial', 'failed')),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS chain_trial_runs_manifest_lookup
    ON chain_trial_runs(manifest_id, created_at);

INSERT INTO radar_schema_migrations(version)
VALUES ('0012-chain-trial') ON CONFLICT (version) DO NOTHING;

-- Ticket 15: volledige corpusopdracht met bevroren noemer en hervatbare stappen.
CREATE TABLE IF NOT EXISTS full_corpus_runs (
    corpus_run_id UUID PRIMARY KEY,
    inventory_run_id UUID NOT NULL REFERENCES source_inventory_runs(run_id),
    manifest JSONB NOT NULL,
    frozen_protocol JSONB NOT NULL,
    estimate JSONB NOT NULL,
    steps JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL CHECK (status IN ('ready', 'running', 'completed', 'partial', 'failed')),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS full_corpus_runs_inventory_lookup
    ON full_corpus_runs(inventory_run_id, created_at);

INSERT INTO radar_schema_migrations(version)
VALUES ('0013-full-corpus-processing') ON CONFLICT (version) DO NOTHING;

-- Ticket 16: contextbibliotheek, drie vraagplaatsen en versiegebonden
-- afhankelijkheden. Context is beheerde kennis en geen bronbewijs.
CREATE TABLE IF NOT EXISTS context_cards (
    context_card_id UUID PRIMARY KEY,
    card_key TEXT NOT NULL UNIQUE,
    context_type TEXT NOT NULL CHECK (context_type IN ('transition', 'bottleneck', 'instrument')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS context_card_versions (
    context_card_version_id UUID PRIMARY KEY,
    context_card_id UUID NOT NULL REFERENCES context_cards(context_card_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    title TEXT NOT NULL,
    administrator TEXT NOT NULL,
    reference_date DATE NOT NULL,
    validity_area TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('available', 'preliminary', 'outdated', 'missing')),
    local_concept BOOLEAN NOT NULL DEFAULT TRUE,
    content JSONB NOT NULL,
    source_refs JSONB NOT NULL,
    previous_version_id UUID REFERENCES context_card_versions(context_card_version_id),
    is_frozen BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (context_card_id, version_number)
);

CREATE TABLE IF NOT EXISTS context_card_current (
    context_card_id UUID PRIMARY KEY REFERENCES context_cards(context_card_id),
    context_card_version_id UUID NOT NULL UNIQUE REFERENCES context_card_versions(context_card_version_id)
);

CREATE TABLE IF NOT EXISTS context_questions (
    question_id UUID PRIMARY KEY,
    question_key TEXT NOT NULL UNIQUE,
    context_type TEXT NOT NULL CHECK (context_type IN ('transition', 'bottleneck', 'instrument')),
    slot_number INTEGER NOT NULL CHECK (slot_number BETWEEN 1 AND 3),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (context_type, slot_number)
);

CREATE TABLE IF NOT EXISTS context_question_versions (
    question_version_id UUID PRIMARY KEY,
    question_id UUID NOT NULL REFERENCES context_questions(question_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    text TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('available', 'not_filled')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_frozen BOOLEAN NOT NULL DEFAULT FALSE,
    previous_version_id UUID REFERENCES context_question_versions(question_version_id),
    changed_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (question_id, version_number)
);

CREATE TABLE IF NOT EXISTS context_question_current (
    question_id UUID PRIMARY KEY REFERENCES context_questions(question_id),
    question_version_id UUID NOT NULL UNIQUE REFERENCES context_question_versions(question_version_id)
);

CREATE TABLE IF NOT EXISTS context_change_history (
    change_id UUID PRIMARY KEY,
    subject_type TEXT NOT NULL CHECK (subject_type IN ('card', 'question')),
    subject_id UUID NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('create', 'edit', 'freeze', 'rollback')),
    previous_version_id UUID,
    current_version_id UUID NOT NULL,
    changed_by TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS context_downstream_dependencies (
    dependency_id UUID PRIMARY KEY,
    context_card_version_id UUID REFERENCES context_card_versions(context_card_version_id),
    question_version_id UUID REFERENCES context_question_versions(question_version_id),
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    target_version_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (context_card_version_id IS NOT NULL OR question_version_id IS NOT NULL),
    UNIQUE (context_card_version_id, question_version_id, target_type, target_id, target_version_id)
);

CREATE TABLE IF NOT EXISTS context_reassessment_marks (
    mark_id UUID PRIMARY KEY,
    dependency_id UUID NOT NULL REFERENCES context_downstream_dependencies(dependency_id),
    changed_type TEXT NOT NULL CHECK (changed_type IN ('card', 'question')),
    previous_version_id UUID NOT NULL,
    current_version_id UUID NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    target_version_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'reviewed', 'deferred')) DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (dependency_id, changed_type, previous_version_id, current_version_id)
);

CREATE INDEX IF NOT EXISTS context_reassessment_lookup
    ON context_reassessment_marks(status, target_type, target_id);

INSERT INTO radar_schema_migrations(version)
VALUES ('0014-context-management') ON CONFLICT (version) DO NOTHING;

-- Ticket 17: één expliciet gestart, versieerbaar transitieonderzoek bij een
-- signaal. Resultaatkaarten blijven los van bronfeiten en contextkaarten.
CREATE TABLE IF NOT EXISTS transition_research_runs (
    run_id UUID PRIMARY KEY,
    signal_card_id TEXT REFERENCES signal_card_versions(signal_card_id),
    subject_type TEXT NOT NULL DEFAULT 'signal' CHECK (subject_type IN ('signal', 'development')),
    subject_id TEXT NOT NULL,
    reuse_fingerprint TEXT NOT NULL UNIQUE,
    frozen_input JSONB NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    result_payload JSONB,
    raw_response JSONB,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transition_research_attempts (
    attempt_id UUID PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES transition_research_runs(run_id),
    attempt_number INTEGER NOT NULL CHECK (attempt_number > 0),
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    reserved_eur NUMERIC(12, 6) NOT NULL CHECK (reserved_eur >= 0),
    actual_cost_eur NUMERIC(12, 6),
    cost_status TEXT NOT NULL CHECK (cost_status IN ('known', 'unknown', 'not_started')),
    raw_response JSONB,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (run_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS transition_research_responses (
    attempt_id UUID PRIMARY KEY REFERENCES transition_research_attempts(attempt_id),
    raw_response JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transition_research_results (
    proposal_id TEXT PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES transition_research_runs(run_id),
    proposal_number INTEGER NOT NULL CHECK (proposal_number > 0),
    original_ai_version JSONB NOT NULL,
    payload JSONB NOT NULL,
    signal_version_id TEXT NOT NULL,
    subject_type TEXT NOT NULL DEFAULT 'signal' CHECK (subject_type IN ('signal', 'development')),
    subject_id TEXT NOT NULL,
    context_version_ids JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (run_id, proposal_number)
);

CREATE INDEX IF NOT EXISTS transition_research_results_run_lookup
    ON transition_research_results(run_id, created_at);

INSERT INTO radar_schema_migrations(version)
VALUES ('0015-transition-research') ON CONFLICT (version) DO NOTHING;

ALTER TABLE review_records DROP CONSTRAINT IF EXISTS review_records_subject_type_check;
ALTER TABLE review_records ADD CONSTRAINT review_records_subject_type_check
    CHECK (subject_type IN ('signal_card', 'event_mention', 'canonical_event', 'development_proposal', 'transition_result', 'context_result'));
ALTER TABLE review_subject_versions DROP CONSTRAINT IF EXISTS review_subject_versions_subject_type_check;
ALTER TABLE review_subject_versions ADD CONSTRAINT review_subject_versions_subject_type_check
    CHECK (subject_type IN ('signal_card', 'event_mention', 'canonical_event', 'development_proposal', 'transition_result', 'context_result'));
ALTER TABLE review_reassessment_marks DROP CONSTRAINT IF EXISTS review_reassessment_marks_target_type_check;
ALTER TABLE review_reassessment_marks ADD CONSTRAINT review_reassessment_marks_target_type_check
    CHECK (target_type IN ('signal_card', 'event_mention', 'canonical_event', 'entity_mention', 'development', 'transition_result', 'context_result'));
ALTER TABLE source_reassessment_marks DROP CONSTRAINT IF EXISTS source_reassessment_marks_target_type_check;
ALTER TABLE source_reassessment_marks ADD CONSTRAINT source_reassessment_marks_target_type_check
    CHECK (target_type IN ('signal_card', 'event_mention', 'canonical_event', 'entity_mention', 'development', 'development_proposal', 'transition_result', 'context_result'));

INSERT INTO radar_schema_migrations(version)
VALUES ('0016-context-research-profiles') ON CONFLICT (version) DO NOTHING;

-- Ticket 20: dezelfde contextonderzoekroute kan ook een expliciet gekozen
-- ontwikkelingsversie dragen. Bestaande signaalruns blijven leesbaar.
ALTER TABLE transition_research_runs ALTER COLUMN signal_card_id DROP NOT NULL;
ALTER TABLE transition_research_runs ADD COLUMN IF NOT EXISTS subject_type TEXT NOT NULL DEFAULT 'signal';
ALTER TABLE transition_research_runs ADD COLUMN IF NOT EXISTS subject_id TEXT;
UPDATE transition_research_runs SET subject_id = signal_card_id WHERE subject_id IS NULL;
ALTER TABLE transition_research_runs ALTER COLUMN subject_id SET NOT NULL;
ALTER TABLE transition_research_runs DROP CONSTRAINT IF EXISTS transition_research_runs_subject_check;
ALTER TABLE transition_research_runs ADD CONSTRAINT transition_research_runs_subject_check CHECK (
    (subject_type = 'signal' AND signal_card_id IS NOT NULL AND subject_id = signal_card_id)
    OR (subject_type = 'development' AND signal_card_id IS NULL)
);

ALTER TABLE transition_research_results ADD COLUMN IF NOT EXISTS subject_type TEXT NOT NULL DEFAULT 'signal';
ALTER TABLE transition_research_results ADD COLUMN IF NOT EXISTS subject_id TEXT;
UPDATE transition_research_results r
SET subject_type = t.subject_type, subject_id = t.subject_id
FROM transition_research_runs t
WHERE r.run_id = t.run_id AND r.subject_id IS NULL;
ALTER TABLE transition_research_results ALTER COLUMN subject_id SET NOT NULL;
ALTER TABLE transition_research_results DROP CONSTRAINT IF EXISTS transition_research_results_subject_check;
ALTER TABLE transition_research_results ADD CONSTRAINT transition_research_results_subject_check CHECK (subject_type IN ('signal', 'development'));

INSERT INTO radar_schema_migrations(version)
VALUES ('0017-development-context-research') ON CONFLICT (version) DO NOTHING;

-- Ticket 21: selectie en verwijzingen blijven los van de individuele inhoud.
CREATE TABLE IF NOT EXISTS context_research_inputs (
    input_id UUID PRIMARY KEY,
    reuse_fingerprint TEXT NOT NULL UNIQUE,
    frozen_input JSONB NOT NULL,
    existing_run_id UUID REFERENCES transition_research_runs(run_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS context_selection_batches (
    batch_id UUID PRIMARY KEY,
    selection JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE transition_research_runs ADD COLUMN IF NOT EXISTS selection_batch_id UUID
    REFERENCES context_selection_batches(batch_id);

CREATE TABLE IF NOT EXISTS context_selection_items (
    batch_id UUID NOT NULL REFERENCES context_selection_batches(batch_id),
    position INTEGER NOT NULL CHECK (position >= 0),
    input_id UUID NOT NULL REFERENCES context_research_inputs(input_id),
    error TEXT,
    PRIMARY KEY (batch_id, position),
    UNIQUE (batch_id, input_id)
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0018-context-selection-batches') ON CONFLICT (version) DO NOTHING;

-- Ticket 16: actieve vraagversies en hun historische wijzigingen zijn
-- append-only; deze marker maakt de bestaande activatievelden expliciet.
INSERT INTO radar_schema_migrations(version)
VALUES ('0019-context-question-activation') ON CONFLICT (version) DO NOTHING;

INSERT INTO radar_schema_migrations(version)
VALUES ('0020-source-sync-history') ON CONFLICT (version) DO NOTHING;

INSERT INTO radar_schema_migrations(version)
VALUES ('0021-source-sync-last-version') ON CONFLICT (version) DO NOTHING;

CREATE TABLE IF NOT EXISTS development_cycles (
    cycle_id UUID PRIMARY KEY,
    selection JSONB NOT NULL,
    discovery_run_id UUID NOT NULL,
    comparison_run_id UUID,
    maintenance_run_id UUID,
    status TEXT NOT NULL CHECK (status IN ('running', 'partial', 'succeeded')),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0022-development-cycles')
ON CONFLICT (version) DO NOTHING;

-- 0024 prototype: signaaltriage met Jev, baseline-ontwikkelingen en briefingedities.
-- Alle tabellen zijn append-only. Een menselijk oordeel staat altijd naast het
-- modelvoorstel en overschrijft het niet.
CREATE TABLE IF NOT EXISTS signal_triage_trials (
    trial_id UUID PRIMARY KEY,
    name TEXT NOT NULL,
    card_ids JSONB NOT NULL,
    selection_basis JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS signal_triage_runs (
    run_id UUID PRIMARY KEY,
    signal_card_id TEXT NOT NULL,
    card_version_id TEXT NOT NULL,
    reuse_fingerprint TEXT NOT NULL,
    catalog_version TEXT NOT NULL,
    procedure_version TEXT NOT NULL,
    model_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    frozen_input JSONB NOT NULL,
    result_payload JSONB,
    raw_response JSONB,
    usage JSONB,
    cost_usd NUMERIC(14, 8),
    error TEXT,
    trial_id UUID REFERENCES signal_triage_trials(trial_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS signal_triage_runs_card_lookup
    ON signal_triage_runs(signal_card_id, created_at DESC);

CREATE TABLE IF NOT EXISTS signal_triage_labels (
    label_id UUID PRIMARY KEY,
    signal_card_id TEXT NOT NULL,
    card_version_id TEXT NOT NULL,
    label_kind TEXT NOT NULL CHECK (label_kind IN ('reference', 'review')),
    outcome TEXT NOT NULL CHECK (outcome IN ('haakt_aan', 'geen_aansluiting_aangetoond', 'onvoldoende_informatie')),
    context_ids JSONB NOT NULL,
    note TEXT,
    reviewer TEXT,
    triage_run_id UUID REFERENCES signal_triage_runs(run_id),
    trial_id UUID REFERENCES signal_triage_trials(trial_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS signal_triage_labels_card_lookup
    ON signal_triage_labels(signal_card_id, label_kind, created_at DESC);

CREATE TABLE IF NOT EXISTS baseline_synthesis_runs (
    run_id UUID PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    frozen_input JSONB NOT NULL,
    result_payload JSONB,
    raw_response JSONB,
    usage JSONB,
    cost_eur NUMERIC(14, 8),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS baseline_developments (
    baseline_id TEXT PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS baseline_development_versions (
    version_id UUID PRIMARY KEY,
    baseline_id TEXT NOT NULL REFERENCES baseline_developments(baseline_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    status TEXT NOT NULL CHECK (status IN ('proposed', 'accepted', 'rejected', 'retired')),
    origin TEXT NOT NULL CHECK (origin IN ('demo', 'ai_synthesis', 'manual')),
    content JSONB NOT NULL,
    synthesis_run_id UUID REFERENCES baseline_synthesis_runs(run_id),
    changed_by TEXT,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (baseline_id, version_number)
);

CREATE TABLE IF NOT EXISTS briefing_editions (
    edition_id UUID PRIMARY KEY,
    title TEXT NOT NULL,
    period_from DATE NOT NULL,
    period_to DATE NOT NULL,
    selection JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS briefing_summary_runs (
    run_id UUID PRIMARY KEY,
    edition_id UUID NOT NULL REFERENCES briefing_editions(edition_id),
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    frozen_input JSONB NOT NULL,
    result_payload JSONB,
    raw_response JSONB,
    usage JSONB,
    cost_eur NUMERIC(14, 8),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS briefing_edition_versions (
    version_id UUID PRIMARY KEY,
    edition_id UUID NOT NULL REFERENCES briefing_editions(edition_id),
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    kind TEXT NOT NULL CHECK (kind IN ('ai_summary', 'human_edit')),
    content JSONB NOT NULL,
    summary_run_id UUID REFERENCES briefing_summary_runs(run_id),
    based_on_version_id UUID,
    author TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (edition_id, version_number)
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0024-triage-baseline-briefing') ON CONFLICT (version) DO NOTHING;

CREATE TABLE IF NOT EXISTS development_duiding_runs (
    run_id UUID PRIMARY KEY,
    subject_type TEXT NOT NULL CHECK (subject_type IN ('baseline', 'development')),
    subject_key TEXT NOT NULL,
    lens TEXT NOT NULL CHECK (lens IN ('knelpunten', 'instrumenten', 'open')),
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    frozen_input JSONB NOT NULL,
    result_payload JSONB,
    raw_response JSONB,
    usage JSONB,
    cost_eur NUMERIC(14, 8),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS development_duiding_runs_subject
    ON development_duiding_runs(subject_type, subject_key, lens, created_at DESC);

INSERT INTO radar_schema_migrations(version)
VALUES ('0025-development-duiding') ON CONFLICT (version) DO NOTHING;

-- 0026 benchmarkproef: referentieset, toetsset, stappen en blinde labels.
-- Labels zijn append-only; het laatste label per signaal telt.
CREATE TABLE IF NOT EXISTS benchmark_trials (
    trial_id UUID PRIMARY KEY,
    name TEXT NOT NULL,
    manifest JSONB NOT NULL,
    steps JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS benchmark_labels (
    label_id UUID PRIMARY KEY,
    trial_id UUID NOT NULL REFERENCES benchmark_trials(trial_id),
    signal_card_id TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('benchmark', 'nieuw', 'backlog')),
    baseline_id TEXT,
    role TEXT CHECK (role IS NULL OR role IN ('supporting', 'contradicting', 'nuancing')),
    note TEXT,
    labeler TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK ((outcome = 'benchmark') = (baseline_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS benchmark_labels_lookup ON benchmark_labels(trial_id, signal_card_id, created_at);

INSERT INTO radar_schema_migrations(version)
VALUES ('0026-benchmark-trial') ON CONFLICT (version) DO NOTHING;

-- Inname en scope: V3-uitleg per artikel, Jev als tweede oordeel en menselijke labels.
-- Jev draait in schaduwmodus: deze tabellen veranderen de actieve V3-scope niet.
CREATE TABLE IF NOT EXISTS source_scope_observations (
    record_key TEXT NOT NULL,
    details_hash TEXT NOT NULL,
    raw_status TEXT NOT NULL,
    observation JSONB NOT NULL,
    first_inventory_run_id UUID,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (record_key, details_hash)
);

CREATE INDEX IF NOT EXISTS source_scope_observations_latest
    ON source_scope_observations(record_key, last_seen_at DESC);

CREATE TABLE IF NOT EXISTS source_scope_jev_runs (
    run_id UUID PRIMARY KEY,
    record_key TEXT NOT NULL,
    source_version_id UUID NOT NULL,
    reuse_fingerprint TEXT NOT NULL,
    procedure_version TEXT NOT NULL,
    model_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    frozen_input JSONB NOT NULL,
    result_payload JSONB,
    raw_response JSONB,
    usage JSONB,
    cost_usd NUMERIC(14, 8),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS source_scope_jev_runs_record
    ON source_scope_jev_runs(record_key, created_at DESC);
CREATE INDEX IF NOT EXISTS source_scope_jev_runs_reuse
    ON source_scope_jev_runs(reuse_fingerprint);

CREATE TABLE IF NOT EXISTS source_scope_labels (
    label_id UUID PRIMARY KEY,
    record_key TEXT NOT NULL,
    source_version_id UUID NOT NULL,
    domain_label TEXT NOT NULL CHECK (domain_label IN ('groen_wit_voedsel_biobased', 'rood_medisch', 'biotech_overig', 'geen_biotech', 'onvoldoende_informatie')),
    note TEXT,
    reviewer TEXT,
    jev_run_id UUID REFERENCES source_scope_jev_runs(run_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS source_scope_labels_record
    ON source_scope_labels(record_key, created_at DESC);

INSERT INTO radar_schema_migrations(version)
VALUES ('0027-intake-scope') ON CONFLICT (version) DO NOTHING;

-- Dagelijkse verwerking: nieuwe bronnen binnen scope → signaalkaart → triage.
-- Eén journaalregel per run; de daggrens telt de geselecteerde bronnen per kalenderdag.
CREATE TABLE IF NOT EXISTS daily_intake_runs (
    run_id UUID PRIMARY KEY,
    trigger TEXT NOT NULL CHECK (trigger IN ('manual', 'auto')),
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'partial', 'budget_stop', 'limit_reached', 'nothing_new', 'failed')),
    intake_date DATE NOT NULL,
    inventory_run_id UUID,
    limits JSONB NOT NULL,
    selected JSONB NOT NULL DEFAULT '[]'::jsonb,
    carded JSONB NOT NULL DEFAULT '[]'::jsonb,
    triaged JSONB NOT NULL DEFAULT '[]'::jsonb,
    failed JSONB NOT NULL DEFAULT '[]'::jsonb,
    note TEXT,
    error TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS daily_intake_runs_date ON daily_intake_runs(intake_date, started_at DESC);

INSERT INTO radar_schema_migrations(version)
VALUES ('0028-daily-intake') ON CONFLICT (version) DO NOTHING;

-- 0029 briefing: duiding ook voor een los signaal en met de transitielens.
ALTER TABLE development_duiding_runs DROP CONSTRAINT IF EXISTS development_duiding_runs_subject_type_check;
ALTER TABLE development_duiding_runs ADD CONSTRAINT development_duiding_runs_subject_type_check
    CHECK (subject_type IN ('baseline', 'development', 'signal'));
ALTER TABLE development_duiding_runs DROP CONSTRAINT IF EXISTS development_duiding_runs_lens_check;
ALTER TABLE development_duiding_runs ADD CONSTRAINT development_duiding_runs_lens_check
    CHECK (lens IN ('transitie', 'knelpunten', 'instrumenten', 'open'));

INSERT INTO radar_schema_migrations(version)
VALUES ('0029-signal-report') ON CONFLICT (version) DO NOTHING;

-- 0030 plaatsing: ieder relevant signaal wordt getoetst tegen de te volgen ontwikkelingen (baselines).
-- Append-only: de laatste versie per signaal is de actuele plaatsing. Een mens accepteert, verplaatst of haalt weg.
CREATE TABLE IF NOT EXISTS signal_placement_runs (
    run_id UUID PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    frozen_input JSONB NOT NULL,
    result_payload JSONB,
    raw_response JSONB,
    usage JSONB,
    cost_eur NUMERIC(14, 8),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- De inhoud van een signaal (kaart `inhoud`): alinea's, lopende samenvatting en inhoudsvelden met bewijs.
-- De nieuwste geslaagde run per kaart staat op de kaart (inhoud_op_kaart.met_inhoud); oudere runs blijven bewaard.
CREATE TABLE IF NOT EXISTS signal_inhoud_runs (
    run_id UUID PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'invalid', 'uncertain', 'blocked')),
    frozen_input JSONB NOT NULL,
    signal_card_id TEXT GENERATED ALWAYS AS (frozen_input -> 'model_input' ->> 'signal_card_id') STORED,
    result_payload JSONB,
    raw_response JSONB,
    usage JSONB,
    cost_eur NUMERIC(14, 8),
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS signal_inhoud_runs_card ON signal_inhoud_runs (signal_card_id, created_at DESC) WHERE status = 'succeeded';

CREATE TABLE IF NOT EXISTS signal_placements (
    placement_id UUID PRIMARY KEY,
    signal_card_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    status TEXT NOT NULL CHECK (status IN ('voorstel', 'akkoord', 'bak', 'niet_relevant')),
    baseline_id TEXT REFERENCES baseline_developments(baseline_id),
    role TEXT CHECK (role IS NULL OR role IN ('supporting', 'contradicting', 'nuancing')),
    rationale TEXT,
    passage TEXT,
    confidence NUMERIC(4, 3),
    origin TEXT NOT NULL CHECK (origin IN ('ai', 'ai_patroon', 'mens', 'kandidaatroute')),
    run_id UUID REFERENCES signal_placement_runs(run_id),
    changed_by TEXT,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (signal_card_id, version_number),
    CHECK ((status IN ('voorstel', 'akkoord')) = (baseline_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS signal_placements_latest ON signal_placements(signal_card_id, version_number DESC);
CREATE INDEX IF NOT EXISTS signal_placements_baseline ON signal_placements(baseline_id);

ALTER TABLE baseline_development_versions DROP CONSTRAINT IF EXISTS baseline_development_versions_origin_check;
-- Het schema draait bij iedere start opnieuw. Houd deze lijst gelijk aan de nieuwste (0031), anders faalt de start
-- zodra er een rij met een nieuwere herkomst bestaat.
ALTER TABLE baseline_development_versions ADD CONSTRAINT baseline_development_versions_origin_check
    CHECK (origin IN ('demo', 'ai_synthesis', 'manual', 'ai_pattern', 'ai_baseline'));

INSERT INTO radar_schema_migrations(version)
VALUES ('0030-signal-placement') ON CONFLICT (version) DO NOTHING;

-- 0031 baseline uit signalen: een door AI voorgestelde baseline die een mens valideert.
ALTER TABLE baseline_development_versions DROP CONSTRAINT IF EXISTS baseline_development_versions_origin_check;
ALTER TABLE baseline_development_versions ADD CONSTRAINT baseline_development_versions_origin_check
    CHECK (origin IN ('demo', 'ai_synthesis', 'manual', 'ai_pattern', 'ai_baseline'));

INSERT INTO radar_schema_migrations(version)
VALUES ('0031-baseline-from-signals') ON CONFLICT (version) DO NOTHING;

-- 0032 eigen inname (route 1): V5 haalt zelf feeds op die V3 niet ophaalt.
-- Scope met dezelfde regels als V3 (scope_engine + kaarten/domeinen/biotech/scope.json).
-- De artikelen gaan bij iedere bronsynchronisatie mee in de gewone bronvoorraad.
CREATE TABLE IF NOT EXISTS own_intake_runs (
    run_id UUID PRIMARY KEY,
    trigger TEXT NOT NULL CHECK (trigger IN ('manual', 'auto')),
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'partial', 'failed', 'nothing_to_do')),
    feeds JSONB NOT NULL DEFAULT '[]'::jsonb,
    totals JSONB NOT NULL DEFAULT '{}'::jsonb,
    error TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS own_intake_runs_started ON own_intake_runs(started_at DESC);

CREATE TABLE IF NOT EXISTS own_intake_articles (
    article_key TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    url TEXT,
    title TEXT,
    content TEXT,
    clean_content TEXT,
    published_at TEXT,
    text_hash TEXT NOT NULL,
    scope JSONB NOT NULL,
    extraction JSONB NOT NULL DEFAULT '{}'::jsonb,
    first_run_id UUID REFERENCES own_intake_runs(run_id),
    last_run_id UUID REFERENCES own_intake_runs(run_id),
    first_fetched_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_fetched_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS own_intake_articles_source ON own_intake_articles(source_id);

INSERT INTO radar_schema_migrations(version)
VALUES ('0032-own-intake') ON CONFLICT (version) DO NOTHING;

-- 0033 ontwikkelingscodeboek: een relevant signaal kan buiten iedere ontwikkeling vallen (geen concrete stap,
-- of een toestand of knelpunt). Die status is geen bak: de AI toetst het signaal niet steeds opnieuw.
-- Het schema draait bij iedere start opnieuw. Houd deze lijst gelijk aan de nieuwste statuslijst.
ALTER TABLE signal_placements DROP CONSTRAINT IF EXISTS signal_placements_status_check;
ALTER TABLE signal_placements ADD CONSTRAINT signal_placements_status_check
    CHECK (status IN ('voorstel', 'akkoord', 'bak', 'niet_relevant', 'geen_ontwikkeling'));

INSERT INTO radar_schema_migrations(version)
VALUES ('0033-development-codebook') ON CONFLICT (version) DO NOTHING;

-- 0035 duiding: varianten voor de proef, hergebruik bij gelijke invoer, review per koppeling en een
-- schakelaar in Beheer (stappenplan duiding, stap 3). Alles is aanvullend; bestaande runs krijgen variant A.
ALTER TABLE development_duiding_runs ADD COLUMN IF NOT EXISTS variant TEXT NOT NULL DEFAULT 'A';
ALTER TABLE development_duiding_runs ADD COLUMN IF NOT EXISTS reuse_fingerprint TEXT;
CREATE INDEX IF NOT EXISTS development_duiding_runs_reuse
    ON development_duiding_runs(reuse_fingerprint) WHERE reuse_fingerprint IS NOT NULL;

-- Een oordeel per koppeling: juist, fout, of een ontbrekende koppeling. Nieuwe oordelen komen erbij; niets wordt overschreven.
CREATE TABLE IF NOT EXISTS duiding_link_reviews (
    review_id UUID PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES development_duiding_runs(run_id),
    question_id TEXT NOT NULL,
    ref TEXT NOT NULL,
    judgement TEXT NOT NULL CHECK (judgement IN ('juist', 'fout', 'ontbreekt')),
    note TEXT,
    reviewer TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS duiding_link_reviews_run ON duiding_link_reviews(run_id, created_at DESC);

-- Welke duiding de app gebruikt. De nieuwste rij geldt; zonder rij geldt A.
CREATE TABLE IF NOT EXISTS duiding_settings (
    setting_id UUID PRIMARY KEY,
    variant TEXT NOT NULL CHECK (variant IN ('A', 'A2', 'B', 'C')),
    reason TEXT,
    changed_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0035-duiding-variants') ON CONFLICT (version) DO NOTHING;

-- Onder de radar, strook 3 (stap 4): het menselijke besluit per signaalgroep, met versies. De groep zelf wordt uit de signalen berekend.
CREATE TABLE IF NOT EXISTS signal_groups (
    version_id UUID PRIMARY KEY,
    group_key TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    soort TEXT NOT NULL CHECK (soort IN ('bedrijf', 'technologie', 'trend', 'beleid')),
    naam TEXT NOT NULL,
    deelopgave TEXT,
    signal_card_ids JSONB NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'geparkeerd', 'voorgesteld', 'onder_bekende', 'afgewezen')),
    baseline_id TEXT REFERENCES baseline_developments(baseline_id),
    changed_by TEXT,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (group_key, version_number)
);
CREATE INDEX IF NOT EXISTS signal_groups_latest ON signal_groups(group_key, version_number DESC);

INSERT INTO radar_schema_migrations(version)
VALUES ('0036-signal-groups') ON CONFLICT (version) DO NOTHING;

-- Achtergrondtaken: de status overleeft een herstart en één soort taak loopt nooit dubbel, ook niet tussen processen.
CREATE TABLE IF NOT EXISTS background_jobs (
    job_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    progress JSONB NOT NULL DEFAULT '{"done": 0, "total": 0, "failed": 0}'::jsonb,
    result JSONB,
    error TEXT,
    heartbeat_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS background_jobs_one_active ON background_jobs(kind) WHERE status IN ('queued', 'running');

INSERT INTO radar_schema_migrations(version)
VALUES ('0037-background-jobs') ON CONFLICT (version) DO NOTHING;

-- 0038 knelpunttrend: Jev kiest bij een knelpuntsignaal in de bak de soort knelpunt (knelpunt.soorten in de kaart).
-- Dezelfde soort bij meer organisaties vormt een groep van de soort knelpunt op Onder de radar.
ALTER TABLE signal_placements ADD COLUMN IF NOT EXISTS knelpuntsoort TEXT;
ALTER TABLE signal_groups DROP CONSTRAINT IF EXISTS signal_groups_soort_check;
ALTER TABLE signal_groups ADD CONSTRAINT signal_groups_soort_check
    CHECK (soort IN ('bedrijf', 'technologie', 'trend', 'beleid', 'knelpunt'));

INSERT INTO radar_schema_migrations(version)
VALUES ('0038-knelpunttrend') ON CONFLICT (version) DO NOTHING;

-- 0039 oordeel Onder de radar: per kaartje (signaal of onderwerp) zegt de specialist nieuw, bekend of ruis. NULL trekt het in.
CREATE TABLE IF NOT EXISTS radar_oordelen (
    version_id UUID PRIMARY KEY,
    subject_key TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    oordeel TEXT CHECK (oordeel IN ('nieuw', 'bekend', 'ruis')),
    changed_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (subject_key, version_number)
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0039-radar-oordelen') ON CONFLICT (version) DO NOTHING;

-- 0040 innovatie van een ontwikkeling: de bevestigde innovatie heet content.innovatie {ids, herkomst}. TF-ids zijn innovatie-ids.
UPDATE baseline_development_versions
   SET content = (content - 'technologie') || jsonb_build_object('innovatie', content -> 'technologie')
 WHERE content ? 'technologie' AND NOT content ? 'innovatie';

INSERT INTO radar_schema_migrations(version)
VALUES ('0040-innovatie') ON CONFLICT (version) DO NOTHING;

-- 0041 pagina Beleid: per kernpunt van de beleidsankers de beleidslijn, met versies. Jev stelt voor; de mens gaat voor.
-- kernpunt is de ref "{anker}-{plaats}"; kop is de kop van toen. Een versie met een andere kop dan de kaart telt niet meer.
CREATE TABLE IF NOT EXISTS beleid_indeling (
    version_id UUID PRIMARY KEY,
    kernpunt TEXT NOT NULL,
    kop TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    lijn TEXT,
    schuurt BOOLEAN NOT NULL DEFAULT FALSE,
    herkomst TEXT NOT NULL CHECK (herkomst IN ('jev', 'mens')),
    kansen JSONB,
    verslag JSONB,
    changed_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (kernpunt, version_number)
);

INSERT INTO radar_schema_migrations(version)
VALUES ('0041-beleid-indeling') ON CONFLICT (version) DO NOTHING;

-- 0042 pagina Beleid per knelpunt: een indeling kiest een knelpunt uit de knelpuntenkaart (NULL: geen knelpunt) en eventueel een rol.
-- keuze_uit zegt waaruit de versie koos. Alleen versies met keuze_uit 'knelpunt' tellen (beleid.geldend); de andere blijven als geschiedenis.
ALTER TABLE beleid_indeling ADD COLUMN IF NOT EXISTS keuze_uit TEXT NOT NULL DEFAULT 'lijn' CHECK (keuze_uit IN ('lijn', 'knelpunt'));
ALTER TABLE beleid_indeling ALTER COLUMN keuze_uit SET DEFAULT 'knelpunt';
ALTER TABLE beleid_indeling ADD COLUMN IF NOT EXISTS knelpunt TEXT;
ALTER TABLE beleid_indeling ADD COLUMN IF NOT EXISTS rol TEXT;

INSERT INTO radar_schema_migrations(version)
VALUES ('0042-beleid-per-knelpunt') ON CONFLICT (version) DO NOTHING;

-- 0043 uitkomst van een plaatsing: wat de AI-toets zei (storage_placements.PLAATSING_UITKOMSTEN). NULL bij een besluit van een mens.
-- Oude plaatsingen krijgen hun uitkomst uit het begin van de reden (storage_placements.vul_oude_uitkomsten).
ALTER TABLE signal_placements ADD COLUMN IF NOT EXISTS uitkomst TEXT;
ALTER TABLE signal_placements DROP CONSTRAINT IF EXISTS signal_placements_uitkomst_check;
ALTER TABLE signal_placements ADD CONSTRAINT signal_placements_uitkomst_check
    CHECK (uitkomst IN ('past', 'past_nergens', 'onvoldoende_info', 'toestand', 'geen_verandering'));

INSERT INTO radar_schema_migrations(version)
VALUES ('0043-plaatsing-uitkomst') ON CONFLICT (version) DO NOTHING;
