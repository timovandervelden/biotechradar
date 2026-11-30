import unittest
from uuid import UUID

from src.radar_app import storage_intake, storage_triage
from src.radar_app.storage_core import StorageValidationError, parse_uuid

VALID = "0A1B2C3D-0000-4000-8000-123456789ABC"
CANONICAL = "0a1b2c3d-0000-4000-8000-123456789abc"
INVALID = ("", "geen-uuid", None, 12, [], {}, "0a1b2c3d")


class ParseUuidTest(unittest.TestCase):
    def test_valid_values_give_the_canonical_text(self):
        for value in (VALID, CANONICAL, UUID(CANONICAL), "{" + CANONICAL + "}", CANONICAL.replace("-", "")):
            with self.subTest(value=value):
                self.assertEqual(parse_uuid(value, "fout"), CANONICAL)

    def test_invalid_values_raise_the_given_message(self):
        for value in INVALID:
            with self.subTest(value=value):
                with self.assertRaises(StorageValidationError) as caught:
                    parse_uuid(value, "Eigen melding.")
                self.assertEqual(str(caught.exception), "Eigen melding.")
                self.assertIsInstance(caught.exception.__cause__, (ValueError, TypeError, AttributeError))


class UuidWrappersKeepTheirMessageTest(unittest.TestCase):
    """Elke module houdt haar eigen melding; dit was het gedrag vóór de gedeelde helper."""

    def test_storage_modules_name_the_field_in_front(self):
        for module in (storage_intake, storage_triage):
            with self.subTest(module=module.__name__):
                self.assertEqual(module._uuid(VALID, "Run-ID"), CANONICAL)
                with self.assertRaises(StorageValidationError) as caught:
                    module._uuid("geen-uuid", "Run-ID")
                self.assertEqual(str(caught.exception), "Run-ID is geen geldige ID.")


if __name__ == "__main__":
    unittest.main()
