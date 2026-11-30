"""Achtergrondtaken staan in de database: één actieve taak per soort, ook tussen processen, en de status overleeft een herstart."""

import time
import unittest
from threading import Event
from uuid import uuid4

from _storage_extra_support import IsolatedStoreCase

from src.radar_app.server import RadarApplication
from src.radar_app.statussen import JobStatus
from src.radar_app.storage import ResearchStore
from src.radar_app.storage_jobs import INTERRUPTED_ERROR, STALE_SECONDS


def wait_for(read, done, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = read()
        if done(value):
            return value
        time.sleep(0.05)
    raise AssertionError(f"Niet op tijd klaar: {value}")


class JobStoreTest(IsolatedStoreCase):
    def kind(self) -> str:
        return "test-" + uuid4().hex

    def test_one_active_job_per_kind(self):
        kind = self.kind()
        self.assertEqual(self.store.claim_job("a-" + kind, kind), "claimed")
        self.assertEqual(self.store.claim_job("b-" + kind, kind), "busy")
        self.assertEqual(self.store.claim_job("a-" + kind, kind), "active")
        self.store.finish_job("a-" + kind, JobStatus.SUCCEEDED, result={"n": 1})
        self.assertEqual(self.store.claim_job("b-" + kind, kind), "claimed")

    def test_finished_job_can_be_claimed_again_with_a_clean_state(self):
        kind = self.kind()
        self.store.claim_job(kind, kind)
        self.store.finish_job(kind, JobStatus.FAILED, error="kapot")
        self.assertEqual(self.store.claim_job(kind, kind), "claimed")
        self.assertEqual(self.store.get_job(kind)["status"], "queued")
        self.assertIsNone(self.store.get_job(kind)["error"])

    def test_state_survives_a_new_store_instance(self):
        kind = self.kind()
        self.store.claim_job(kind, kind)
        self.store.update_job(kind, status=JobStatus.RUNNING, progress={"done": 2, "total": 5, "failed": 0})
        state = ResearchStore(self.config).get_job(kind)
        self.assertEqual((state["status"], state["progress"]["done"]), ("running", 2))

    def test_job_without_heartbeat_is_released(self):
        kind = self.kind()
        self.store.claim_job("oud-" + kind, kind)
        with self.store._connect() as connection:
            connection.execute("UPDATE background_jobs SET heartbeat_at = heartbeat_at - make_interval(secs => %s) WHERE job_id = %s",
                               (STALE_SECONDS + 1, "oud-" + kind))
        self.assertEqual(self.store.claim_job("nieuw-" + kind, kind), "claimed")
        stale = self.store.get_job("oud-" + kind)
        self.assertEqual((stale["status"], stale["error"]), ("failed", INTERRUPTED_ERROR))

    def test_job_cannot_finish_as_running(self):
        with self.assertRaises(ValueError):
            self.store.finish_job("x", JobStatus.RUNNING)


class ApplicationJobTest(IsolatedStoreCase):
    def setUp(self):
        self.app = RadarApplication(self.config, store=self.store)

    def test_job_runs_and_reports_progress_and_result(self):
        def operation(progress):
            progress(1, 1)
            return {"klaar": True}
        started = self.app.start_job("test-" + uuid4().hex, operation)
        job = wait_for(lambda: self.app.job_state(started["job_id"]), lambda job: job["status"] == "succeeded")
        self.assertEqual((job["result"], job["progress"]["done"]), ({"klaar": True}, 1))

    def test_second_job_of_the_same_kind_is_busy(self):
        kind, release = "test-" + uuid4().hex, Event()
        first = self.app.start_job(kind, lambda progress: release.wait(5))
        try:
            self.assertEqual(self.app.start_job(kind, lambda progress: None)["status"], "busy")
        finally:
            release.set()
        wait_for(lambda: self.app.job_state(first["job_id"]), lambda job: job["status"] == "succeeded")

    def test_failed_job_keeps_its_error(self):
        def operation(progress):
            raise RuntimeError("bron weg")
        started = self.app.start_job("test-" + uuid4().hex, operation)
        job = wait_for(lambda: self.app.job_state(started["job_id"]), lambda job: job["status"] == "failed")
        self.assertEqual(job["error"], "bron weg")


if __name__ == "__main__":
    unittest.main()
