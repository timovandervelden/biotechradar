"""Statussen van runs als één bron. De database-CHECK moet hier precies mee overeenkomen (zie tests/test_statussen.py)."""

from __future__ import annotations

from enum import StrEnum


class AiRunStatus(StrEnum):
    """Levenscyclus van één modelrun: start als running en eindigt in precies één eindstatus."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    INVALID = "invalid"
    UNCERTAIN = "uncertain"
    BLOCKED = "blocked"


class CostStatus(StrEnum):
    KNOWN = "known"
    UNKNOWN = "unknown"
    NOT_STARTED = "not_started"


AI_RUN_STATUS_COLUMNS = (
    "signal_card_runs.status", "signal_card_attempts.status", "development_attempts.status",
    "transition_research_runs.status", "transition_research_attempts.status", "signal_triage_runs.status",
    "baseline_synthesis_runs.status", "briefing_summary_runs.status", "development_duiding_runs.status",
    "source_scope_jev_runs.status", "signal_placement_runs.status", "signal_inhoud_runs.status",
)
COST_STATUS_COLUMNS = (
    "signal_card_attempts.cost_status", "development_attempts.cost_status", "transition_research_attempts.cost_status",
)


class JobStatus(StrEnum):
    """Levenscyclus van een achtergrondtaak (tabel background_jobs)."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


ACTIVE_JOB_STATUSES = (JobStatus.QUEUED, JobStatus.RUNNING)


# Een groep signalen zonder ontwikkeling (Onder de radar): de soort en de status van het besluit (tabel signal_groups).
GROEP_SOORTEN = ("bedrijf", "technologie", "beleid", "knelpunt")
GROEP_STATUSSEN = ("open", "geparkeerd", "voorgesteld", "onder_bekende", "afgewezen")
