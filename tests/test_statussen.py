"""De statussen in Python en de CHECK-constraints in PostgreSQL moeten gelijk blijven."""

import re
import unittest

from _storage_extra_support import IsolatedStoreCase

from src.radar_app.statussen import AI_RUN_STATUS_COLUMNS, COST_STATUS_COLUMNS, GROEP_STATUSSEN, AiRunStatus, CostStatus, JobStatus
from src.radar_app.storage import StorageValidationError
from src.radar_app.storage_daily_intake import DAILY_STATUSES
from src.radar_app.storage_own_intake import OWN_INTAKE_STATUSES
from src.radar_app.storage_placements import PLACEMENT_STATUSES, PLAATSING_UITKOMSTEN
from src.radar_app.storage_ontwikkelingen import BASELINE_STATUSES

EXPECTED = {
    **{column: set(AiRunStatus) for column in AI_RUN_STATUS_COLUMNS},
    **{column: set(CostStatus) for column in COST_STATUS_COLUMNS},
    "signal_placements.status": PLACEMENT_STATUSES,
    "signal_placements.uitkomst": PLAATSING_UITKOMSTEN,
    "baseline_development_versions.status": BASELINE_STATUSES,
    "own_intake_runs.status": OWN_INTAKE_STATUSES | {"running"},
    "daily_intake_runs.status": DAILY_STATUSES | {"running"},
    "background_jobs.status": set(JobStatus),
    "signal_groups.status": set(GROEP_STATUSSEN),
}


class StatusConstraintTest(IsolatedStoreCase):
    def allowed_values(self, table: str, column: str) -> set[str]:
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
                   WHERE c.contype = 'c' AND t.relname = %s AND c.conname = %s""",
                (table, f"{table}_{column}_check"),
            )
            definitions = [row[0] for row in cursor.fetchall()]
        self.assertEqual(len(definitions), 1, f"{table}.{column}: verwacht één CHECK, gevonden {definitions}")
        return set(re.findall(r"'([^']*)'::text", definitions[0]))

    def test_python_statuses_match_database_checks(self):
        for column, expected in EXPECTED.items():
            with self.subTest(column=column):
                self.assertEqual(self.allowed_values(*column.split(".")), {str(value) for value in expected})

    def test_ai_run_cannot_finish_as_running(self):
        with self.assertRaises(StorageValidationError):
            self.store.finish_ai_run("signal_placement_runs", "00000000-0000-0000-0000-000000000000", AiRunStatus.RUNNING)


if __name__ == "__main__":
    unittest.main()
