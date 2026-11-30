"""Tests voor scripts/start_radar.py: opbouw van de applicatie en het opstartpad, zonder echte server of database."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import types
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "start_radar.py"
spec = importlib.util.spec_from_file_location("start_radar_under_test", SCRIPT)
start = importlib.util.module_from_spec(spec)
spec.loader.exec_module(start)


def config(**values):
    base = {"public_proxy_secret": "geheim", "require_proxy_signature": False, "host": "127.0.0.1"}
    return types.SimpleNamespace(**{**base, **values})


class CreateApplicationTests(unittest.TestCase):
    def create(self, cfg, env=None, transport="transport"):
        with mock.patch.object(start, "build_openrouter_runtime", return_value=("settings", transport)), \
                mock.patch.object(start, "openrouter_jev_from_environment", return_value="jev"), \
                mock.patch.object(start, "RadarApplication") as application_class, \
                mock.patch.object(start, "PublicModelBudget") as budget_class, \
                mock.patch.dict("os.environ", env or {}, clear=True):
            result = start.create_application(cfg)
        return result, application_class, budget_class

    def test_without_public_port_transport_is_passed_unwrapped(self):
        result, application_class, budget_class = self.create(config())
        budget_class.assert_not_called()
        application_class.assert_called_once()
        self.assertEqual(application_class.call_args.kwargs["model_transport"], "transport")
        self.assertEqual(application_class.call_args.kwargs["extraction_settings"], "settings")
        self.assertIs(result, application_class.return_value)

    def test_public_port_wraps_transport_in_budget_of_five_euro(self):
        env = {"RADAR_PUBLIC_PORT": "9000", "RADAR_PUBLIC_STATE_DIR": "/staat/openbaar"}
        _, application_class, budget_class = self.create(config(), env)
        budget_class.assert_called_once_with("transport", Path("/staat/openbaar/model-budget.sqlite3"), Decimal("5"))
        self.assertIs(application_class.call_args.kwargs["model_transport"], budget_class.return_value)

    def test_public_port_default_state_dir_is_under_home(self):
        _, _, budget_class = self.create(config(), {"RADAR_PUBLIC_PORT": "9000"})
        path = budget_class.call_args.args[1]
        self.assertEqual(path.name, "model-budget.sqlite3")
        self.assertEqual(path.parent, Path.home() / ".local/share/biotech-radar-v5a-new/public")

    def test_public_port_without_model_transport_skips_budget(self):
        _, application_class, budget_class = self.create(config(), {"RADAR_PUBLIC_PORT": "9000"}, transport=None)
        budget_class.assert_not_called()
        self.assertIsNone(application_class.call_args.kwargs["model_transport"])

    def test_public_port_requires_proxy_secret(self):
        for secret in (None, ""):
            with self.assertRaisesRegex(start.ConfigurationError, "RADAR_PUBLIC_PROXY_SECRET"):
                self.create(config(public_proxy_secret=secret), {"RADAR_PUBLIC_PORT": "9000"})

    def test_public_port_refuses_signature_check_on_internal_listener(self):
        with self.assertRaisesRegex(start.ConfigurationError, "handtekeningen"):
            self.create(config(require_proxy_signature=True), {"RADAR_PUBLIC_PORT": "9000"})

    def test_missing_secret_is_fine_without_public_port(self):
        _, application_class, _ = self.create(config(public_proxy_secret=None))
        application_class.assert_called_once()

    def test_empty_public_port_counts_as_not_set(self):
        _, _, budget_class = self.create(config(public_proxy_secret=None), {"RADAR_PUBLIC_PORT": ""})
        budget_class.assert_not_called()


class MainTests(unittest.TestCase):
    def setup_main(self, *, env=None, serve=None, config_error=None, init_error=None):
        server = mock.MagicMock()
        server.server_address = ("127.0.0.1", 8130)
        server.serve_forever.side_effect = serve
        application = mock.MagicMock()
        application.create_server.return_value = server
        application.initialize.side_effect = init_error
        patches = {
            "from_environment": mock.patch.object(start.RadarConfig, "from_environment", side_effect=config_error, return_value=config()),
            "create_application": mock.patch.object(start, "create_application", return_value=application),
            "environ": mock.patch.dict("os.environ", env or {}, clear=True),
        }
        return server, application, patches

    def run_main(self, **kwargs):
        server, application, patches = self.setup_main(**kwargs)
        out = io.StringIO()
        with patches["from_environment"], patches["create_application"] as create, patches["environ"], contextlib.redirect_stdout(out):
            code = start.main()
        return code, out.getvalue(), server, application, create

    def test_normal_start_recovers_runs_and_closes_server(self):
        code, out, server, application, _ = self.run_main()
        self.assertEqual(code, 0)
        application.initialize.assert_called_once_with()
        application.recover_interrupted_runs.assert_called_once_with()
        application.start_intake_catch_up.assert_called_once_with()
        server.serve_forever.assert_called_once_with()
        server.server_close.assert_called_once_with()
        self.assertIn("Radar-runtime: http://127.0.0.1:8130/", out)
        self.assertIn("geen modelcall bij openen", out)

    def test_recovery_happens_after_server_is_created_and_before_serving(self):
        server, application, patches = self.setup_main()
        order = mock.Mock()
        order.attach_mock(application.create_server, "create_server")
        order.attach_mock(application.recover_interrupted_runs, "recover")
        order.attach_mock(application.start_intake_catch_up, "catch_up")
        order.attach_mock(server.serve_forever, "serve")
        with patches["from_environment"], patches["create_application"], patches["environ"], contextlib.redirect_stdout(io.StringIO()):
            start.main()
        self.assertEqual([c[0] for c in order.mock_calls][:4], ["create_server", "recover", "catch_up", "serve"])

    def test_configuration_error_returns_two_without_application(self):
        code, out, _, _, create = self.run_main(config_error=start.ConfigurationError("RADAR_RESEARCH_DATABASE_URL ontbreekt."))
        self.assertEqual(code, 2)
        self.assertEqual(out, "Radar-runtime kan niet starten: RADAR_RESEARCH_DATABASE_URL ontbreekt.\n")
        create.assert_not_called()

    def test_storage_error_during_initialize_returns_two_and_never_serves(self):
        code, out, server, application, _ = self.run_main(init_error=start.StorageError("schema ontbreekt"))
        self.assertEqual(code, 2)
        self.assertIn("kan niet starten: schema ontbreekt", out)
        application.create_server.assert_not_called()
        server.serve_forever.assert_not_called()

    def test_keyboard_interrupt_stops_cleanly_with_zero(self):
        code, _, server, _, _ = self.run_main(serve=KeyboardInterrupt())
        self.assertEqual(code, 0)
        server.server_close.assert_called_once_with()

    def test_unexpected_server_error_still_closes_server(self):
        server, application, patches = self.setup_main(serve=RuntimeError("poort bezet"))
        with patches["from_environment"], patches["create_application"], patches["environ"], contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                start.main()
        server.server_close.assert_called_once_with()

    def test_public_gateway_is_started_and_stopped(self):
        env = {"RADAR_PUBLIC_PORT": "9100", "RADAR_PUBLIC_STATE_DIR": "/staat/openbaar", "RADAR_PUBLIC_DIRECT": " TRUE "}
        server, application, patches = self.setup_main(env=env)
        gateway = mock.MagicMock()
        with patches["from_environment"], patches["create_application"], patches["environ"], contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(start.subprocess, "check_output", return_value="abc123\n") as git, \
                mock.patch.object(start, "Thread") as thread, \
                mock.patch("src.radar_app.public_gateway.create_public_gateway", return_value=gateway) as create_gateway:
            code = start.main()
        self.assertEqual(code, 0)
        kwargs = create_gateway.call_args.kwargs
        self.assertEqual(kwargs["address"], ("127.0.0.1", 9100))
        self.assertEqual(kwargs["upstream"], ("127.0.0.1", 8130))
        self.assertEqual(kwargs["secret"], "geheim")
        self.assertEqual(kwargs["state_path"], Path("/staat/openbaar/requests.sqlite3"))
        self.assertEqual(kwargs["revision"], "abc123")
        self.assertIs(kwargs["direct"], True)
        self.assertEqual(git.call_args.args[0], ["git", "rev-parse", "HEAD"])
        thread.assert_called_once()
        thread.return_value.start.assert_called_once_with()
        gateway.shutdown.assert_called_once_with()
        gateway.server_close.assert_called_once_with()

    def test_public_direct_flag_values(self):
        for value, expected in (("1", True), ("yes", True), ("true", True), ("", False), ("0", False), ("nee", False)):
            env = {"RADAR_PUBLIC_PORT": "9100", "RADAR_PUBLIC_DIRECT": value}
            server, application, patches = self.setup_main(env=env)
            with patches["from_environment"], patches["create_application"], patches["environ"], contextlib.redirect_stdout(io.StringIO()), \
                    mock.patch.object(start.subprocess, "check_output", return_value="r"), mock.patch.object(start, "Thread"), \
                    mock.patch("src.radar_app.public_gateway.create_public_gateway") as create_gateway:
                start.main()
            self.assertIs(create_gateway.call_args.kwargs["direct"], expected, value)

    def test_public_gateway_is_closed_even_when_server_crashes(self):
        env = {"RADAR_PUBLIC_PORT": "9100"}
        server, application, patches = self.setup_main(env=env, serve=RuntimeError("stuk"))
        gateway = mock.MagicMock()
        with patches["from_environment"], patches["create_application"], patches["environ"], contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(start.subprocess, "check_output", return_value="r"), mock.patch.object(start, "Thread"), \
                mock.patch("src.radar_app.public_gateway.create_public_gateway", return_value=gateway):
            with self.assertRaises(RuntimeError):
                start.main()
        gateway.shutdown.assert_called_once_with()
        server.server_close.assert_called_once_with()

    def test_invalid_public_port_stops_the_start_with_a_dutch_message(self):
        for value in ("poort", "0", "70000", "-1", "80.5"):
            with self.subTest(value=value):
                server, application, patches = self.setup_main(env={"RADAR_PUBLIC_PORT": value})
                out = io.StringIO()
                with patches["from_environment"], patches["create_application"], patches["environ"], contextlib.redirect_stdout(out), \
                        mock.patch("src.radar_app.public_gateway.create_public_gateway") as create_gateway:
                    code = start.main()
                self.assertEqual(code, 2)
                self.assertIn("RADAR_PUBLIC_PORT moet een poortnummer van 1 tot 65535 zijn", out.getvalue())
                create_gateway.assert_not_called()
                server.serve_forever.assert_not_called()

    def test_public_port_reads_valid_values_and_none_when_empty(self):
        for env, expected in (({}, None), ({"RADAR_PUBLIC_PORT": ""}, None), ({"RADAR_PUBLIC_PORT": "1"}, 1), ({"RADAR_PUBLIC_PORT": "65535"}, 65535), ({"RADAR_PUBLIC_PORT": " 9100 "}, 9100)):
            with self.subTest(env=env), mock.patch.dict("os.environ", env, clear=True):
                self.assertEqual(start.public_port(), expected)

    def test_no_public_gateway_without_public_port(self):
        server, application, patches = self.setup_main()
        with patches["from_environment"], patches["create_application"], patches["environ"], contextlib.redirect_stdout(io.StringIO()), \
                mock.patch("src.radar_app.public_gateway.create_public_gateway") as create_gateway, mock.patch.object(start.subprocess, "check_output") as git:
            start.main()
        create_gateway.assert_not_called()
        git.assert_not_called()


if __name__ == "__main__":
    unittest.main()
