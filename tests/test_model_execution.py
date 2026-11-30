import unittest
from decimal import Decimal

from src.radar_app.model_execution import (
    ModelExecutionBudgetError,
    SharedModelExecution,
    actual_cost_for_profile,
    reservation_for_profile,
)
from src.radar_app.openrouter_transport import OpenRouterTransport
from src.radar_app.signal_extraction import ExtractionSettings, SignalCardExtractor, SignalExtractionBudgetError
from tests.test_signal_extraction import FakeExtractionStore, source_record


def profile(**overrides):
    result = {
        "model_id": "test-model",
        "input_price_eur_per_million": "1",
        "output_price_eur_per_million": "2",
        "reasoning_price_eur_per_million": "3",
        "max_input_tokens": 4000,
        "max_output_tokens": 1000,
        "max_reasoning_tokens": 200,
        "currency_rate_eur": "1",
        "surcharge_ratio": "0.1",
    }
    result.update(overrides)
    return result


class SharedModelExecutionTest(unittest.TestCase):
    def test_reservation_and_actual_cost_use_the_same_profile_formula(self):
        reserved = reservation_for_profile(profile())
        actual = actual_cost_for_profile(profile(), {"input_tokens": 100, "output_tokens": 50, "reasoning_tokens": 10})
        self.assertEqual(reserved, Decimal("0.007260"))
        self.assertEqual(actual, Decimal("0.000253"))

    def test_fractional_provider_token_usage_is_rejected_as_invalid(self):
        for usage in (
            {"input_tokens": 1.5, "output_tokens": 1, "reasoning_tokens": 0},
            {"input_tokens": 1, "output_tokens": 1, "reasoning_tokens": Decimal("0.5")},
        ):
            with self.subTest(usage=usage), self.assertRaisesRegex(ValueError, "geheel aantal"):
                actual_cost_for_profile(profile(), usage)

    def test_integral_decimal_provider_usage_is_checked_without_truncation(self):
        usage = {"input_tokens": 1.0, "output_tokens": 1, "reasoning_tokens": 0}
        self.assertIsNotNone(actual_cost_for_profile(profile(max_input_tokens=1), usage))
        with self.assertRaisesRegex(ValueError, "overschrijdt"):
            actual_cost_for_profile(profile(max_input_tokens=1), {**usage, "input_tokens": 2})

    def test_prepare_rejects_full_request_before_any_storage_method(self):
        frozen = {"model": profile(max_input_tokens=10), "configuration": {"max_retries": 1}, "model_input": {"text": "x" * 100}}
        with self.assertRaises(ModelExecutionBudgetError):
            SharedModelExecution().prepare(frozen)

    def test_same_preparation_is_used_for_start_and_retry(self):
        frozen = {"model": profile(), "configuration": {"max_retries": 1}, "model_input": {"text": "small"}}
        execution = SharedModelExecution()
        preparation = execution.prepare(frozen)
        calls = []

        def start_method(*args):
            calls.append(("start", args[2]))
            return {"status": "started"}

        def retry_method(*args):
            calls.append(("retry", args[1], args[2]))
            return {"status": "started"}

        execution.start(start_method, frozen, "fingerprint", preparation)
        execution.retry(retry_method, "run-1", preparation)
        self.assertEqual(calls, [("start", preparation.reservation_eur), ("retry", preparation.reservation_eur, 1)])


class ExtractionPreflightTest(unittest.TestCase):
    def test_freeze_records_the_exact_openrouter_payload_preflight(self):
        store = FakeExtractionStore(source_record())
        transport = OpenRouterTransport(api_key="test", model_id="test-model")
        settings = ExtractionSettings(
            model_id="test-model",
            input_price_eur_per_million=Decimal("1"),
            output_price_eur_per_million=Decimal("2"),
            reasoning_price_eur_per_million=Decimal("3"),
            max_input_tokens=4000,
            max_output_tokens=1000,
            max_reasoning_tokens=200,
        )
        frozen = SignalCardExtractor(store, transport, settings).freeze("source-v1", source_record())
        self.assertEqual(frozen["input_preflight"]["status"], "ok")
        self.assertGreater(frozen["input_preflight"]["request_bytes"], 0)
        self.assertIn("dezelfde JSON-providerpayload", frozen["input_preflight"]["basis"])

    def test_oversized_payload_is_blocked_before_run_or_transport(self):
        store = FakeExtractionStore(source_record())
        calls = []

        def transport(request):
            calls.append(request)
            return {}

        settings = ExtractionSettings(
            model_id="test-model",
            input_price_eur_per_million=Decimal("1"),
            output_price_eur_per_million=Decimal("2"),
            max_input_tokens=10,
            max_output_tokens=100,
        )
        extractor = SignalCardExtractor(store, transport, settings)
        with self.assertRaises(SignalExtractionBudgetError):
            extractor.start("source-v1")
        self.assertEqual(calls, [])
        self.assertEqual(store.runs, {})


if __name__ == "__main__":
    unittest.main()
