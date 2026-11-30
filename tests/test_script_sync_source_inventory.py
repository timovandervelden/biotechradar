"""Tests voor scripts/sync_source_inventory.py: synchronisatie-aanroep, eigen inname en samenvatting, zonder netwerk."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import runpy
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError, URLError

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sync_source_inventory.py"
spec = importlib.util.spec_from_file_location("sync_source_inventory_under_test", SCRIPT)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class FakeResponse:
    def __init__(self, body, status=200):
        self._body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(code, body=b"fout"):
    import io as _io
    return HTTPError("http://x", code, "msg", {}, _io.BytesIO(body))


class SyncSourceInventoryTests(unittest.TestCase):
    def call(self, response=None, error=None, **kwargs):
        patched = mock.patch.object(sync, "urlopen", side_effect=error) if error else mock.patch.object(sync, "urlopen", return_value=response)
        with patched as opener, mock.patch.dict("os.environ", kwargs.pop("env", {}), clear=True):
            return sync.sync_source_inventory(**kwargs), opener

    def test_posts_empty_json_to_default_endpoint(self):
        result, opener = self.call(FakeResponse({"status": "stored", "run_id": "r"}))
        self.assertEqual(result["run_id"], "r")
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, sync.DEFAULT_ENDPOINT)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.data, b"{}")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(opener.call_args.kwargs["timeout"], 300)

    def test_endpoint_priority_argument_then_environment_then_default(self):
        env = {"RADAR_NEW_PIPELINE_SOURCE_SYNC_URL": "http://env.example/api/research/source-inventory"}
        _, opener = self.call(FakeResponse({"status": "stored"}), env=env)
        self.assertEqual(opener.call_args.args[0].full_url, env["RADAR_NEW_PIPELINE_SOURCE_SYNC_URL"])
        _, opener = self.call(FakeResponse({"status": "stored"}), env=env, endpoint="http://arg.example/x", timeout_seconds=9)
        self.assertEqual(opener.call_args.args[0].full_url, "http://arg.example/x")
        self.assertEqual(opener.call_args.kwargs["timeout"], 9)

    def test_blank_endpoint_in_environment_falls_back_to_default(self):
        # Een lege variabele telt als niet gezet.
        _, opener = self.call(FakeResponse({"status": "stored"}), env={"RADAR_NEW_PIPELINE_SOURCE_SYNC_URL": ""})
        self.assertEqual(opener.call_args.args[0].full_url, sync.DEFAULT_ENDPOINT)

    def test_whitespace_endpoint_raises_value_error(self):
        with self.assertRaises(ValueError) as caught:
            self.call(FakeResponse({"status": "stored"}), endpoint="   ")
        self.assertIn("mag niet leeg zijn", str(caught.exception))

    def test_status_201_is_accepted(self):
        result, _ = self.call(FakeResponse({"status": "stored"}, status=201))
        self.assertEqual(result["status"], "stored")

    def test_other_http_status_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "geen opgeslagen resultaat"):
            self.call(FakeResponse({"status": "stored"}, status=202))

    def test_status_other_than_stored_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "geen opgeslagen resultaat"):
            self.call(FakeResponse({"status": "queued"}))

    def test_non_dict_json_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "geen opgeslagen resultaat"):
            self.call(FakeResponse([1, 2]))

    def test_invalid_json_is_reported(self):
        with self.assertRaisesRegex(RuntimeError, "geen geldige JSON"):
            self.call(FakeResponse(b"<html>"))

    def test_http_error_includes_code_and_truncated_detail(self):
        with self.assertRaises(RuntimeError) as caught:
            self.call(error=http_error(500, b"x" * 2000))
        message = str(caught.exception)
        self.assertIn("HTTP 500", message)
        self.assertLess(len(message), 900)

    def test_connection_errors_are_reported_as_unreachable(self):
        for error in (URLError("refused"), TimeoutError("traag")):
            with self.assertRaisesRegex(RuntimeError, "niet bereiken"):
                self.call(error=error)

    def test_invalid_utf8_response_does_not_crash_decoding(self):
        with self.assertRaisesRegex(RuntimeError, "geen geldige JSON"):
            self.call(FakeResponse(b"\xff\xfe"))


class PostAndGetJsonTests(unittest.TestCase):
    def test_post_json_sends_payload(self):
        with mock.patch.object(sync, "urlopen", return_value=FakeResponse({"ok": 1})) as opener:
            self.assertEqual(sync._post_json("http://x/y", {"then_sync": False}, 30), {"ok": 1})
        request = opener.call_args.args[0]
        self.assertEqual(json.loads(request.data), {"then_sync": False})
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(opener.call_args.kwargs["timeout"], 30)

    def test_get_json_uses_get(self):
        with mock.patch.object(sync, "urlopen", return_value=FakeResponse({"ok": 2})) as opener:
            self.assertEqual(sync._get_json("http://x/y", 5), {"ok": 2})
        self.assertEqual(opener.call_args.args[0].get_method(), "GET")
        self.assertIsNone(opener.call_args.args[0].data)


class RunOwnIntakeTests(unittest.TestCase):
    ENDPOINT = "http://h:8130/api/research/source-inventory"

    def run_intake(self, post=None, gets=None, max_wait=60, env=None, **kwargs):
        with mock.patch.object(sync, "_post_json", **({"side_effect": post} if isinstance(post, Exception) else {"return_value": post})) as post_mock, \
                mock.patch.object(sync, "_get_json", side_effect=gets or []) as get_mock, \
                mock.patch.object(sync.time, "sleep") as sleep, mock.patch.dict("os.environ", env or {}, clear=True):
            result = sync.run_own_intake(self.ENDPOINT, max_wait_seconds=max_wait, **kwargs)
        return result, post_mock, get_mock, sleep

    def test_not_queued_returns_status_and_message(self):
        result, post, get, _ = self.run_intake(post={"status": "busy", "message": "bezig"})
        self.assertEqual(result, {"status": "busy", "message": "bezig"})
        post.assert_called_once_with("http://h:8130/api/research/own-intake", {"then_sync": False}, 30)
        get.assert_not_called()

    def test_waits_for_job_to_succeed(self):
        gets = [{"status": "running"}, {"status": "running"},
                {"status": "succeeded", "result": {"intake": {"status": "done", "totals": {"new": 3}}}}]
        result, _, get, sleep = self.run_intake(post={"status": "queued", "job_id": "j1"}, gets=gets)
        self.assertEqual(result, {"status": "done", "totals": {"new": 3}})
        self.assertEqual(get.call_count, 3)
        get.assert_called_with("http://h:8130/api/research/jobs/j1", 30)
        self.assertEqual(sleep.call_count, 2)

    def test_succeeded_job_without_result_gives_empty_values(self):
        result, *_ = self.run_intake(post={"status": "queued", "job_id": "j"}, gets=[{"status": "succeeded"}])
        self.assertEqual(result, {"status": None, "totals": None})

    def test_failed_job_returns_error(self):
        result, *_ = self.run_intake(post={"status": "queued", "job_id": "j"}, gets=[{"status": "failed", "error": "feed stuk"}])
        self.assertEqual(result, {"status": "failed", "error": "feed stuk"})

    def test_times_out_when_job_never_finishes(self):
        clock = iter([0, 1, 2, 100, 100])
        with mock.patch.object(sync.time, "monotonic", side_effect=lambda: next(clock)):
            result, _, get, _ = self.run_intake(post={"status": "queued", "job_id": "j"}, gets=[{"status": "running"}] * 3, max_wait=10)
        self.assertEqual(result, {"status": "timeout"})
        self.assertLessEqual(get.call_count, 3)

    def test_zero_wait_times_out_without_polling(self):
        result, _, get, _ = self.run_intake(post={"status": "queued", "job_id": "j"}, max_wait=0)
        self.assertEqual(result, {"status": "timeout"})
        get.assert_not_called()

    def test_network_errors_become_failed_status_with_short_message(self):
        for error in (URLError("refused"), TimeoutError("t"), http_error(503), ValueError("kapotte json")):
            result, *_ = self.run_intake(post=error)
            self.assertEqual(result["status"], "failed", error)
            self.assertLessEqual(len(result["error"]), 300)

    def test_missing_job_id_becomes_failed_status(self):
        result, *_ = self.run_intake(post={"status": "queued"})
        self.assertEqual(result["status"], "failed")

    def test_long_error_message_is_truncated(self):
        result, *_ = self.run_intake(post=ValueError("x" * 1000))
        self.assertEqual(len(result["error"]), 300)

    def test_endpoint_without_api_prefix_is_used_whole_as_base(self):
        with mock.patch.object(sync, "_post_json", return_value={"status": "busy"}) as post, mock.patch.dict("os.environ", {}, clear=True):
            sync.run_own_intake("http://h:1/elders", max_wait_seconds=1)
        self.assertEqual(post.call_args.args[0], "http://h:1/elders/api/research/own-intake")

    def test_endpoint_from_environment_when_not_given(self):
        env = {"RADAR_NEW_PIPELINE_SOURCE_SYNC_URL": "http://env:9/api/research/source-inventory"}
        with mock.patch.object(sync, "_post_json", return_value={"status": "busy"}) as post, mock.patch.dict("os.environ", env, clear=True):
            sync.run_own_intake(max_wait_seconds=1)
        self.assertEqual(post.call_args.args[0], "http://env:9/api/research/own-intake")

    def test_max_wait_from_environment(self):
        clock = iter([0, 5, 5])
        with mock.patch.object(sync, "_post_json", return_value={"status": "queued", "job_id": "j"}), mock.patch.object(sync, "_get_json") as get, \
                mock.patch.object(sync.time, "monotonic", side_effect=lambda: next(clock)), \
                mock.patch.dict("os.environ", {"RADAR_OWN_INTAKE_MAX_WAIT_SECONDS": "2"}, clear=True):
            result = sync.run_own_intake(self.ENDPOINT)
        self.assertEqual(result, {"status": "timeout"})
        get.assert_not_called()

    def test_empty_max_wait_in_environment_uses_default(self):
        with mock.patch.object(sync, "_post_json", return_value={"status": "busy"}), \
                mock.patch.dict("os.environ", {"RADAR_OWN_INTAKE_MAX_WAIT_SECONDS": ""}, clear=True):
            self.assertEqual(sync.run_own_intake(self.ENDPOINT)["status"], "busy")

    def test_non_numeric_max_wait_in_environment_gives_a_failed_result_without_calling_the_server(self):
        with mock.patch.object(sync, "_post_json") as post, \
                mock.patch.dict("os.environ", {"RADAR_OWN_INTAKE_MAX_WAIT_SECONDS": "een uur"}, clear=True):
            result = sync.run_own_intake(self.ENDPOINT)
        self.assertEqual(result["status"], "failed")
        self.assertIn("RADAR_OWN_INTAKE_MAX_WAIT_SECONDS moet een geheel aantal seconden zijn", result["error"])
        post.assert_not_called()


class SafeSummaryTests(unittest.TestCase):
    def test_keeps_only_known_fields(self):
        result = {"sync_run_id": "s", "run_id": "r", "secret": "weg",
                  "source": {"source_kind": "k", "database_id": "d", "ssh_target": "geheim"},
                  "summary": {"population_count": 10, "last_source_version_id": 9, "new_versions": 1, "unchanged_versions": 8,
                              "changed_records": 1, "technical_duplicates": 0, "extra": "weg"}}
        summary = sync._safe_summary(result)
        self.assertEqual(summary["sync_run_id"], "s")
        self.assertEqual(summary["database_id"], "d")
        self.assertEqual(summary["technical_duplicates"], 0)
        self.assertNotIn("secret", summary)
        self.assertNotIn("ssh_target", summary)
        self.assertNotIn("extra", summary)

    def test_empty_or_null_blocks(self):
        summary = sync._safe_summary({"summary": None, "source": None})
        self.assertEqual(set(summary.values()), {None})
        self.assertEqual(len(summary), 10)


class MainBlockTests(unittest.TestCase):
    def test_script_run_prints_summary_to_stdout_and_intake_to_stderr(self):
        def fake_urlopen(request, timeout=None):
            url = request.full_url
            if url.endswith("/own-intake"):
                return FakeResponse({"status": "busy", "message": "al bezig"})
            return FakeResponse({"status": "stored", "sync_run_id": "s1", "summary": {"new_versions": 2}, "source": {"database_id": "db"}})

        out, err = io.StringIO(), io.StringIO()
        with mock.patch("urllib.request.urlopen", fake_urlopen), mock.patch.dict("os.environ", {}, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(json.loads(err.getvalue()), {"own_intake": {"status": "busy", "message": "al bezig"}})
        printed = json.loads(out.getvalue())
        self.assertEqual((printed["sync_run_id"], printed["new_versions"], printed["database_id"]), ("s1", 2, "db"))

    def test_script_run_fails_when_sync_is_unreachable(self):
        with mock.patch("urllib.request.urlopen", side_effect=URLError("weg")), mock.patch.dict("os.environ", {}, clear=True), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "niet bereiken"):
                runpy.run_path(str(SCRIPT), run_name="__main__")


if __name__ == "__main__":
    unittest.main()
