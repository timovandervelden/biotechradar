"""Tests voor scripts/radar_storage.py: init, back-up en herstel via een nep-opslag."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "radar_storage.py"
spec = importlib.util.spec_from_file_location("radar_storage_under_test", SCRIPT)
radar_storage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(radar_storage)


class RadarStorageCliTests(unittest.TestCase):
    def run_main(self, argv, store=None, config_error=None):
        store = store or mock.MagicMock()
        store.config.backup_dir = Path("/standaard/backups")
        out, err = io.StringIO(), io.StringIO()
        config = mock.patch.object(radar_storage.RadarConfig, "from_environment", side_effect=config_error, return_value="config")
        with config, mock.patch.object(radar_storage, "ResearchStore", return_value=store) as store_class, \
                mock.patch("sys.argv", ["radar_storage.py", *argv]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = radar_storage.main()
            except SystemExit as exit_:
                code = exit_.code
        return code, out.getvalue(), err.getvalue(), store, store_class

    def test_init_initializes_store(self):
        code, out, _, store, store_class = self.run_main(["init"])
        self.assertEqual(code, 0)
        self.assertIn("Opslagactie geslaagd.", out)
        store.initialize.assert_called_once_with()
        store.backup.assert_not_called()
        store.restore.assert_not_called()
        store_class.assert_called_once_with("config")

    def test_backup_uses_explicit_path(self):
        code, _, _, store, _ = self.run_main(["backup", "--path", "/tmp/eigen.json"])
        self.assertEqual(code, 0)
        store.backup.assert_called_once_with(Path("/tmp/eigen.json"))

    def test_backup_defaults_to_configured_backup_dir(self):
        code, _, _, store, _ = self.run_main(["backup"])
        self.assertEqual(code, 0)
        store.backup.assert_called_once_with(Path("/standaard/backups/radar-storage.json"))

    def test_restore_uses_path(self):
        code, out, _, store, _ = self.run_main(["restore", "--path", "/tmp/oud.json"])
        self.assertEqual(code, 0)
        self.assertIn("Opslagactie geslaagd.", out)
        store.restore.assert_called_once_with(Path("/tmp/oud.json"))

    def test_restore_without_path_exits_two_and_restores_nothing(self):
        code, out, err, store, _ = self.run_main(["restore"])
        self.assertEqual(code, 2)
        self.assertIn("restore vereist --path", err)
        self.assertNotIn("geslaagd", out)
        store.restore.assert_not_called()

    def test_unknown_action_exits_two(self):
        code, _, err, _, store_class = self.run_main(["verwijder"])
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)
        store_class.assert_not_called()

    def test_missing_action_exits_two(self):
        code, _, _, _, store_class = self.run_main([])
        self.assertEqual(code, 2)
        store_class.assert_not_called()

    def test_configuration_error_gives_exit_two_and_message(self):
        code, out, _, _, store_class = self.run_main(["init"], config_error=radar_storage.ConfigurationError("RADAR_RESEARCH_DATABASE_URL ontbreekt."))
        self.assertEqual(code, 2)
        self.assertEqual(out, "Opslagactie mislukt: RADAR_RESEARCH_DATABASE_URL ontbreekt.\n")
        store_class.assert_not_called()

    def test_storage_error_gives_exit_two_without_success_message(self):
        store = mock.MagicMock()
        store.restore.side_effect = radar_storage.StorageError("back-up is onleesbaar")
        code, out, _, _, _ = self.run_main(["restore", "--path", "x.json"], store=store)
        self.assertEqual(code, 2)
        self.assertIn("Opslagactie mislukt: back-up is onleesbaar", out)
        self.assertNotIn("geslaagd", out)

    def test_unexpected_error_is_not_hidden(self):
        store = mock.MagicMock()
        store.initialize.side_effect = OSError("schijf vol")
        with self.assertRaises(OSError):
            self.run_main(["init"], store=store)

    def test_real_config_without_database_url_gives_dutch_error(self):
        """Zonder nep: een lege omgeving geeft de Nederlandse melding en exitcode 2."""
        out = io.StringIO()
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch("sys.argv", ["radar_storage.py", "init"]), contextlib.redirect_stdout(out):
            code = radar_storage.main()
        self.assertEqual(code, 2)
        self.assertIn("RADAR_RESEARCH_DATABASE_URL ontbreekt", out.getvalue())


if __name__ == "__main__":
    unittest.main()
