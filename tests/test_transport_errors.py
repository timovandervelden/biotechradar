import unittest

from src.radar_app.transport_errors import provider_diagnosis, safe_transport_message


class ProviderDiagnosisTest(unittest.TestCase):
    def test_typed_diagnosis_does_not_include_provider_body(self):
        error = RuntimeError("secret provider body")
        error.category = "provider_http_error"
        error.provider_code = "invalid_request"
        error.http_status = 400

        message, diagnosis = safe_transport_message(error, "fallback")

        self.assertEqual(
            diagnosis,
            {"category": "provider_http_error", "provider_code": "invalid_request", "http_status": 400},
        )
        self.assertIn("provider_code=invalid_request", message)
        self.assertNotIn("secret provider body", message)

    def test_unknown_exception_keeps_generic_message(self):
        message, diagnosis = safe_transport_message(RuntimeError("secret"), "fallback")
        self.assertEqual(message, "fallback")
        self.assertIsNone(diagnosis)
        self.assertIsNone(provider_diagnosis(RuntimeError("secret")))


if __name__ == "__main__":
    unittest.main()
