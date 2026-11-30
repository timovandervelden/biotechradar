import unittest
from decimal import Decimal
from types import SimpleNamespace

from src.radar_app.model_profiles import (
    MODEL_STEP_DEFINITIONS,
    model_profile_block_reason,
    normalise_model_profile,
    resolve_model_profile,
)
from src.radar_app.signal_extraction import ExtractionSettings, SignalCardExtractor
from src.radar_app.signaalkaart_contract import SignalExtractionValidationError, extraction_fingerprint


def valid_profile(**overrides):
    profile = {
        "provider": "OpenRouter",
        "provider_route": "chat_completions",
        "model_id": "deepseek/deepseek-v4-flash-0731",
        "compatibility_status": "compatible",
        "supports_json_object": True,
        "supports_temperature": True,
        "supports_max_tokens": True,
        "supports_provider_require_parameters": True,
        "input_price_eur_per_million": "0.10",
        "output_price_eur_per_million": "0.20",
        "reasoning_price_eur_per_million": "0",
        "max_input_tokens": 4000,
        "max_output_tokens": 1000,
        "max_reasoning_tokens": 0,
        "currency_rate_eur": "1",
        "surcharge_ratio": "0",
        "timeout_seconds": 90,
        "max_retries": 1,
    }
    profile.update(overrides)
    return profile


class ModelProfileContractTest(unittest.TestCase):
    def test_active_ai_steps_have_separate_profiles(self):
        self.assertEqual(set(MODEL_STEP_DEFINITIONS), {"extraction", "development", "context"})
        self.assertNotIn("execution", MODEL_STEP_DEFINITIONS)
        self.assertNotIn("domain_scope", MODEL_STEP_DEFINITIONS)

    def test_normalise_returns_safe_runtime_profile(self):
        result = normalise_model_profile(valid_profile(), configuration_version="model-v7")

        self.assertEqual(result["model_id"], "deepseek/deepseek-v4-flash-0731")
        self.assertIsNone(result["provider_slug"])
        self.assertTrue(result["provider_allow_fallbacks"])
        self.assertEqual(result["configuration_version"], "model-v7")
        self.assertTrue(result["managed"])
        self.assertTrue(result["secrets_excluded"])
        self.assertEqual(result["max_output_tokens"], 1000)
        self.assertEqual(model_profile_block_reason(result), None)

    def test_explicit_provider_route_is_preserved_in_managed_profile(self):
        result = normalise_model_profile(
            valid_profile(provider_slug="deepinfra", provider_allow_fallbacks=False),
            configuration_version="model-v8",
        )

        self.assertEqual(result["provider_slug"], "deepinfra")
        self.assertFalse(result["provider_allow_fallbacks"])
        self.assertIsNone(model_profile_block_reason(result))

        with self.assertRaisesRegex(ValueError, "provider_slug"):
            normalise_model_profile(valid_profile(provider_slug="deep infra"), configuration_version="model-v9")

    def test_unknown_or_incompatible_capability_is_saved_but_blocks_before_call(self):
        unknown = normalise_model_profile(valid_profile(compatibility_status="unknown"), configuration_version="model-v1")
        incompatible = normalise_model_profile(valid_profile(supports_json_object=False), configuration_version="model-v2")

        self.assertIn("compatibiliteit", model_profile_block_reason(unknown))
        self.assertIn("JSON-object", model_profile_block_reason(incompatible))

    def test_unsupported_fields_and_secret_values_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "onbekende modelinstelling"):
            normalise_model_profile(valid_profile(unexpected_setting=True), configuration_version="model-v1")
        with self.assertRaisesRegex(ValueError, "secret"):
            normalise_model_profile(valid_profile(api_key="do-not-store"), configuration_version="model-v1")

    def test_api_key_values_are_rejected_but_ordinary_hyphenated_words_are_kept(self):
        with self.assertRaisesRegex(ValueError, "secret"):
            normalise_model_profile(valid_profile(model_id="sk-proj-0123456789abcdefABCDEF0123"), configuration_version="model-v1")
        result = normalise_model_profile(valid_profile(model_id="lab/risk-task-model", provider_slug="task-route"), configuration_version="model-v1")
        self.assertEqual((result["model_id"], result["provider_slug"]), ("lab/risk-task-model", "task-route"))

    def test_invalid_cost_and_limits_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "max_output_tokens"):
            normalise_model_profile(valid_profile(max_output_tokens=0), configuration_version="model-v1")
        with self.assertRaisesRegex(ValueError, "prijs"):
            normalise_model_profile(valid_profile(output_price_eur_per_million="unknown"), configuration_version="model-v1")

    def test_strict_runtime_does_not_fallback_to_environment_profile(self):
        class Store:
            def get_current_model_profile(self, _step):
                return {"status": "not_configured", "source": "beheerkeuze vereist"}

            def get_current_extraction_prompt(self):
                return {"version_id": "prompt-v1", "editable_text": "Maak een signaalkaart."}

            def get_execution_overview(self):
                return {"settings": {"max_retries": 1}}

        settings = ExtractionSettings(
            model_id="environment-only",
            input_price_eur_per_million=Decimal("0"),
            output_price_eur_per_million=Decimal("0"),
            max_input_tokens=1000,
            max_output_tokens=1000,
            admin_profile_required=True,
        )
        with self.assertRaisesRegex(SignalExtractionValidationError, "modelconfiguratie ontbreekt"):
            SignalCardExtractor(Store(), lambda _payload: None, settings).freeze(
                "source-v1",
                {"record": {"record_key": "article-1", "content": "Een bewaarde passage."}},
            )

    def test_model_choice_is_frozen_and_changes_reuse_fingerprint(self):
        profile = normalise_model_profile(valid_profile(), configuration_version="model-v1")

        class Store:
            def __init__(self):
                self.profile = profile

            def get_current_model_profile(self, _step):
                return self.profile

            def get_current_extraction_prompt(self):
                return {"version_id": "prompt-v1", "editable_text": "Maak een signaalkaart."}

            def get_execution_overview(self):
                return {"settings": {"max_retries": 1}}

        settings = ExtractionSettings(admin_profile_required=True)
        store = Store()
        extractor = SignalCardExtractor(store, lambda _payload: None, settings)
        source = {"record": {"record_key": "article-1", "content": "Een bewaarde passage."}}
        first = extractor.freeze("source-v1", source)
        first_fingerprint = extraction_fingerprint(first)
        self.assertEqual(first["model"]["model_id"], "deepseek/deepseek-v4-flash-0731")
        store.profile = {**profile, "model_id": "deepseek/ander-model", "configuration_version": "model-v2"}
        second = extractor.freeze("source-v1", source)
        self.assertNotEqual(first_fingerprint, extraction_fingerprint(second))

        frozen_again = extractor.freeze("source-v1", source, execution={"model": profile, "settings": {"max_retries": 1}})
        self.assertEqual(frozen_again["model"]["configuration_version"], "model-v1")
        self.assertEqual(extraction_fingerprint(frozen_again), first_fingerprint)

        with self.assertRaisesRegex(SignalExtractionValidationError, "beheerde versie"):
            extractor.freeze("source-v1", source, execution={"model": valid_profile(), "settings": {"max_retries": 1}})

    def test_retry_limits_do_not_change_extraction_reuse_fingerprint(self):
        frozen = {
            "source_version_id": "source-v1",
            "model": {"model_id": "test-model", "max_retries": 1, "configuration_version": "model-v1"},
            "configuration": {"budget_key": "first-model-trial", "budget_limit_eur": "5", "max_retries": 1},
            "max_retries": 1,
            "model_input": {"passages": [{"id": "p1", "text": "Bronpassage."}]},
        }
        changed_retry_policy = {
            **frozen,
            "configuration": {**frozen["configuration"], "max_retries": 0},
            "max_retries": 0,
        }

        self.assertEqual(extraction_fingerprint(frozen), extraction_fingerprint(changed_retry_policy))

    def test_non_strict_resolver_keeps_controlled_legacy_profile_usable(self):
        legacy = {"max_input_tokens": 100, "max_output_tokens": 100, "input_price_eur_per_million": "0", "output_price_eur_per_million": "0", "reasoning_price_eur_per_million": "0", "max_reasoning_tokens": 0, "currency_rate_eur": "1", "surcharge_ratio": "0"}
        store = SimpleNamespace(get_current_model_profile=lambda step: None)
        self.assertIs(resolve_model_profile(store, "context", legacy), legacy)


if __name__ == "__main__":
    unittest.main()
