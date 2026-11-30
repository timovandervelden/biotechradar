"""Takenjournaal in het geheugen voor tests met een nep-opslag. Volgt de regels van JobStoreMixin (tests/test_background_jobs.py)."""

from threading import Lock

from src.radar_app.statussen import ACTIVE_JOB_STATUSES, JobStatus


class MemoryJobStore:
    def __init__(self):
        self._jobs_lock = Lock()
        self._jobs = {}

    def claim_job(self, job_id, kind):
        with self._jobs_lock:
            if self._jobs.get(job_id, {}).get("status") in ACTIVE_JOB_STATUSES:
                return "active"
            if any(job["kind"] == kind and job["status"] in ACTIVE_JOB_STATUSES for job in self._jobs.values()):
                return "busy"
            self._jobs[job_id] = {"job_id": job_id, "kind": kind, "status": JobStatus.QUEUED,
                                  "progress": {"done": 0, "total": 0, "failed": 0}, "result": None, "error": None}
            return "claimed"

    def update_job(self, job_id, *, status=None, progress=None):
        with self._jobs_lock:
            job = self._jobs[job_id]
            job.update({key: value for key, value in (("status", status), ("progress", progress)) if value is not None})

    def finish_job(self, job_id, status, *, progress=None, result=None, error=None):
        self.update_job(job_id, status=status, progress=progress)
        with self._jobs_lock:
            self._jobs[job_id].update(result=result, error=error)

    def get_job(self, job_id):
        with self._jobs_lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None
