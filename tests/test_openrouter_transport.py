import json
import os
import unittest
from io import BytesIO
from urllib.error import HTTPError
from unittest.mock import patch

from scripts import start_radar
from src.radar_app.openrouter_transport import (
    OpenRouterTransport,
    OpenRouterTransportError,
    RATE_LIMIT_RETRY_DELAYS_SECONDS,
    build_openrouter_runtime,
)
from src.radar_app.signal_extraction import SignalExtractionBudgetError
from src.radar_app.signaalkaart_contract import signal_card_schema


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class OpenRouterTransportTest(unittest.TestCase):
    def frozen_input(self):
        return {
            "schema_version": "signal-card-v1",
            "model": {"model_id": "provider/test-model", "max_output_tokens": 321},
            "prompt": {"editable_text": "Maak een brongebonden kaart."},
            "procedure": {"fixed_instructions": "Gebruik uitsluitend passages."},
            "schema": {"type": "object", "required": ["title"]},
            "model_input": {"source_is_data": True, "task": "Maak een kaart.", "passages": [{"id": "p1", "text": "Bronpassage."}]},
        }

    def test_rejected_answer_is_sent_back_as_last_message(self):
        frozen = self.frozen_input()
        plain = OpenRouterTransport.build_request_payload(frozen, model_id="m", max_output_tokens=10)
        payload = OpenRouterTransport.build_request_payload({**frozen, "repair_feedback": "Rol 2 is ongeldig."}, model_id="m", max_output_tokens=10)
        self.assertEqual(payload["messages"][:2], plain["messages"])
        self.assertEqual(payload["messages"][2]["role"], "user")
        self.assertIn("Rol 2 is ongeldig.", payload["messages"][2]["content"])

    def test_call_uses_openrouter_chat_completions_and_normalises_usage(self):
        transport = OpenRouterTransport(
            api_key="secret-key",
            model_id="provider/test-model",
            timeout_seconds=12,
            site_url="https://example.test",
            app_name="Radar test",
        )
        response = FakeResponse({
            "id": "chat-1",
            "model": "provider/test-model",
            "choices": [{"message": {"content": '{"title":"Kaart"}'}, "finish_reason": "stop"}],
            "usage": {
                "prompt_tokens": 11,
                "completion_tokens": 7,
                "completion_tokens_details": {"reasoning_tokens": 2},
            },
        })
        with patch("src.radar_app.openrouter_transport.urlopen", return_value=response) as opener:
            result = transport(self.frozen_input())

        request = opener.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(request.headers["Authorization"], "Bearer secret-key")
        self.assertEqual(payload["model"], "provider/test-model")
        self.assertEqual(payload["max_tokens"], 321)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(payload["stream"], False)
        self.assertIn("Bronpassage.", payload["messages"][1]["content"])
        self.assertEqual(result["content"], '{"title":"Kaart"}')
        self.assertEqual(result["usage"], {"input_tokens": 11, "output_tokens": 7, "reasoning_tokens": 2})
        self.assertEqual(result["provider"]["finish_reason"], "stop")
        self.assertNotIn("secret-key", json.dumps(result))

    def test_system_prompt_contains_shared_writing_rules(self):
        from src.radar_app.writing_rules import WRITING_RULES

        payload = OpenRouterTransport(api_key="secret-key", model_id="provider/test-model").build_preflight_payload(self.frozen_input())
        system = payload["messages"][0]["content"]
        self.assertIn(WRITING_RULES, system)
        self.assertIn("De bron geeft hierover geen informatie.", system)
        self.assertLess(system.index(WRITING_RULES), system.index("Vaste instructies:"))

    def test_output_cut_off_at_limit_is_reported_as_truncated(self):
        from src.radar_app.transport_errors import OUTPUT_TRUNCATED_MESSAGE, safe_transport_message

        transport = OpenRouterTransport(api_key="secret-key", model_id="provider/test-model")
        response = FakeResponse({
            "id": "chat-2",
            "choices": [{"message": {"content": '{"title":"Kaa'}, "finish_reason": "length"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 321},
        })
        with patch("src.radar_app.openrouter_transport.urlopen", return_value=response):
            with self.assertRaises(OpenRouterTransportError) as caught:
                transport(self.frozen_input())

        self.assertEqual(caught.exception.provider_code, "output_truncated")
        message, diagnosis = safe_transport_message(caught.exception, "standaard")
        self.assertEqual(message, OUTPUT_TRUNCATED_MESSAGE)
        self.assertEqual(diagnosis["provider_code"], "output_truncated")


    def test_managed_provider_route_is_sent_without_silent_fallback(self):
        transport = OpenRouterTransport(
            api_key="secret-key",
            model_id="deepseek/deepseek-v4-flash-0731",
            timeout_seconds=12,
        )
        response = FakeResponse({
            "id": "chat-provider-route",
            "model": "deepseek/deepseek-v4-flash-0731",
            "choices": [{"message": {"content": '{"probe":"ok"}'}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        })
        managed_model = {
            "provider": "OpenRouter",
            "provider_route": "chat_completions",
            "provider_slug": "deepinfra",
            "provider_allow_fallbacks": False,
            "model_id": "deepseek/deepseek-v4-flash-0731",
            "compatibility_status": "compatible",
            "supports_json_object": True,
            "supports_temperature": True,
            "supports_max_tokens": True,
            "supports_provider_require_parameters": True,
            "input_price_eur_per_million": "0.052356",
            "output_price_eur_per_million": "0.157068",
            "reasoning_price_eur_per_million": "0",
            "max_input_tokens": 4000,
            "max_output_tokens": 1000,
            "max_reasoning_tokens": 0,
            "currency_rate_eur": "0.8726",
            "surcharge_ratio": "0",
            "timeout_seconds": 12,
            "max_retries": 1,
            "configuration_version": "extraction-model-v4",
            "managed": True,
        }
        frozen = self.frozen_input()
        frozen["model"] = managed_model
        with patch("src.radar_app.openrouter_transport.urlopen", return_value=response) as opener:
            transport(frozen)

        payload = json.loads(opener.call_args.args[0].data)
        self.assertEqual(
            payload["provider"],
            {"only": ["deepinfra"], "allow_fallbacks": False, "require_parameters": True},
        )
        self.assertEqual(payload["reasoning_effort"], "none")

    def test_http_error_exposes_only_typed_safe_provider_diagnosis(self):
        transport = OpenRouterTransport(api_key="secret-key", model_id="provider/test-model")
        for status, provider_code in ((401, "authentication_failed"), (503, "provider_unavailable")):
            with self.subTest(status=status):
                upstream_body = b'{"error":{"message":"secret provider body","code":"raw-provider-code"}}'
                http_error = HTTPError("https://openrouter.ai", status, "Provider error", {}, BytesIO(upstream_body))
                with patch("src.radar_app.openrouter_transport.urlopen", side_effect=http_error):
                    with self.assertRaises(OpenRouterTransportError) as raised:
                        transport(self.frozen_input())

                error = raised.exception
                self.assertEqual(error.http_status, status)
                self.assertEqual(error.provider_code, provider_code)
                self.assertEqual(error.category, "provider_http_error")
                self.assertNotIn("secret provider body", str(error))
                self.assertNotIn("raw-provider-code", str(error))
                self.assertNotIn("secret-key", str(error))

    def test_rate_limit_is_retried_before_failing(self):
        transport = OpenRouterTransport(api_key="secret-key", model_id="provider/test-model")
        rate_limited = HTTPError("https://openrouter.ai", 429, "Too Many Requests", {"Retry-After": "1"}, BytesIO(b"{}"))
        response = FakeResponse({"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]})
        with patch("src.radar_app.openrouter_transport.time.sleep") as sleep:
            with patch("src.radar_app.openrouter_transport.urlopen", side_effect=[rate_limited, response]) as opener:
                result = transport(self.frozen_input())
        self.assertEqual(result["content"], "{}")
        self.assertEqual(opener.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_persistent_rate_limit_gives_clear_message(self):
        transport = OpenRouterTransport(api_key="secret-key", model_id="provider/test-model")
        tries = len(RATE_LIMIT_RETRY_DELAYS_SECONDS) + 1
        errors = [HTTPError("https://openrouter.ai", 429, "Too Many Requests", {}, BytesIO(b"{}")) for _ in range(tries)]
        with patch("src.radar_app.openrouter_transport.time.sleep") as sleep:
            with patch("src.radar_app.openrouter_transport.urlopen", side_effect=errors) as opener:
                with self.assertRaises(OpenRouterTransportError) as raised:
                    transport(self.frozen_input())
        self.assertEqual(opener.call_count, tries)
        self.assertEqual(sleep.call_count, tries - 1)
        self.assertGreaterEqual(sum(call.args[0] for call in sleep.call_args_list), 120)  # ruim twee minuten wachten voor we opgeven
        self.assertEqual(raised.exception.provider_code, "rate_limited")
        self.assertIn("te veel aanvragen", str(raised.exception))

    def managed_frozen_input(self):
        frozen = self.frozen_input()
        frozen["model"] = {
            "provider": "OpenRouter",
            "provider_route": "chat_completions",
            "provider_slug": "deepinfra",
            "provider_allow_fallbacks": False,
            "model_id": "deepseek/deepseek-v4-flash-0731",
            "compatibility_status": "compatible",
            "supports_json_object": True,
            "supports_temperature": True,
            "supports_max_tokens": True,
            "supports_provider_require_parameters": True,
            "input_price_eur_per_million": "0.052356",
            "output_price_eur_per_million": "0.157068",
            "reasoning_price_eur_per_million": "0",
            "max_input_tokens": 4000,
            "max_output_tokens": 1000,
            "max_reasoning_tokens": 0,
            "currency_rate_eur": "0.8726",
            "surcharge_ratio": "0",
            "timeout_seconds": 12,
            "max_retries": 1,
            "configuration_version": "extraction-model-v4",
            "managed": True,
        }
        return frozen

    @staticmethod
    def rate_limited():
        return HTTPError("https://openrouter.ai", 429, "Too Many Requests", {}, BytesIO(b"{}"))

    def test_pinned_provider_rate_limit_falls_back_to_other_provider_within_price(self):
        transport = OpenRouterTransport(api_key="secret-key", model_id="deepseek/deepseek-v4-flash-0731")
        response = FakeResponse({
            "model": "deepseek/deepseek-v4-flash-0731",
            "provider": "Novita",
            "choices": [{"message": {"content": '{"title_parts": {}}'}, "finish_reason": "stop"}],
        })
        side_effect = [self.rate_limited() for _ in range(len(RATE_LIMIT_RETRY_DELAYS_SECONDS) + 1)] + [response]
        with patch("src.radar_app.openrouter_transport.time.sleep"):
            with patch("src.radar_app.openrouter_transport.urlopen", side_effect=side_effect) as opener:
                result = transport(self.managed_frozen_input())

        self.assertEqual(opener.call_count, len(RATE_LIMIT_RETRY_DELAYS_SECONDS) + 2)
        first = json.loads(opener.call_args_list[0].args[0].data)
        last = json.loads(opener.call_args_list[-1].args[0].data)
        self.assertEqual(first["provider"]["only"], ["deepinfra"])
        self.assertEqual(last["model"], "deepseek/deepseek-v4-flash-0731")
        self.assertEqual(last["provider"], {
            "order": ["deepinfra"],
            "allow_fallbacks": True,
            "require_parameters": True,
            "ignore": ["OpenInference"],  # levert in de praktijk geen kaart die de controle haalt
            "max_price": {"prompt": 0.06, "completion": 0.18},
        })
        self.assertTrue(result["provider"]["rate_limit_fallback"])
        self.assertEqual(result["provider"]["upstream_provider"], "Novita")

    @staticmethod
    def answer(content, provider, output_tokens):
        return FakeResponse({
            "model": "deepseek/deepseek-v4-flash-0731", "provider": provider,
            "usage": {"prompt_tokens": 8000, "completion_tokens": output_tokens},
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        })

    def test_empty_answer_from_pinned_provider_is_retried_once_at_another_provider(self):
        transport = OpenRouterTransport(api_key="secret-key", model_id="deepseek/deepseek-v4-flash-0731")
        side_effect = [self.answer("{}", "DeepInfra", 2), self.answer('{"title_parts": {}}', "Relace", 900)]
        with patch("src.radar_app.openrouter_transport.urlopen", side_effect=side_effect) as opener:
            result = transport(self.managed_frozen_input())

        self.assertEqual(opener.call_count, 2)
        second = json.loads(opener.call_args_list[1].args[0].data)
        self.assertEqual(second["provider"], {
            "allow_fallbacks": True,
            "require_parameters": True,
            "ignore": ["OpenInference", "deepinfra"],
            "max_price": {"prompt": 0.06, "completion": 0.18},
        })
        self.assertEqual(result["content"], '{"title_parts": {}}')
        self.assertTrue(result["provider"]["empty_output_fallback"])
        self.assertEqual(result["provider"]["upstream_provider"], "Relace")
        self.assertEqual(result["usage"], {"input_tokens": 16000, "output_tokens": 902})

    def test_empty_answer_stays_empty_when_no_other_provider_answers(self):
        transport = OpenRouterTransport(api_key="secret-key", model_id="deepseek/deepseek-v4-flash-0731")
        no_endpoint = HTTPError("https://openrouter.ai", 404, "Not Found", {}, BytesIO(b"{}"))
        with patch("src.radar_app.openrouter_transport.urlopen", side_effect=[self.answer(" {} ", "DeepInfra", 2), no_endpoint]):
            result = transport(self.managed_frozen_input())
        self.assertEqual(result["content"], " {} ")
        self.assertFalse(result["provider"]["empty_output_fallback"])
        self.assertEqual(result["usage"], {"input_tokens": 8000, "output_tokens": 2})

    def test_unpinned_route_keeps_empty_answer_without_extra_call(self):
        transport = OpenRouterTransport(api_key="secret-key", model_id="provider/test-model")
        with patch("src.radar_app.openrouter_transport.urlopen", side_effect=[self.answer("{}", "X", 2)]) as opener:
            result = transport(self.frozen_input())
        self.assertEqual(opener.call_count, 1)
        self.assertEqual(result["content"], "{}")

    def test_fallback_without_cheaper_provider_keeps_rate_limit_message(self):
        transport = OpenRouterTransport(api_key="secret-key", model_id="deepseek/deepseek-v4-flash-0731")
        no_endpoint = HTTPError("https://openrouter.ai", 404, "Not Found", {}, BytesIO(b"{}"))
        side_effect = [self.rate_limited() for _ in range(len(RATE_LIMIT_RETRY_DELAYS_SECONDS) + 1)] + [no_endpoint]
        with patch("src.radar_app.openrouter_transport.time.sleep"):
            with patch("src.radar_app.openrouter_transport.urlopen", side_effect=side_effect):
                with self.assertRaises(OpenRouterTransportError) as raised:
                    transport(self.managed_frozen_input())
        self.assertEqual(raised.exception.http_status, 429)
        self.assertIn("te veel aanvragen", str(raised.exception))

    def test_unpinned_route_does_not_add_fallback_call(self):
        transport = OpenRouterTransport(api_key="secret-key", model_id="provider/test-model")
        with patch("src.radar_app.openrouter_transport.time.sleep"):
            with patch("src.radar_app.openrouter_transport.urlopen", side_effect=[self.rate_limited() for _ in range(len(RATE_LIMIT_RETRY_DELAYS_SECONDS) + 1)]) as opener:
                with self.assertRaises(OpenRouterTransportError):
                    transport(self.frozen_input())
        self.assertEqual(opener.call_count, len(RATE_LIMIT_RETRY_DELAYS_SECONDS) + 1)

    def test_signal_card_prompt_describes_evidence_bound_output_shapes(self):
        prompt = OpenRouterTransport._system_prompt({
            "schema": signal_card_schema(),
            "prompt": {"editable_text": "Maak een brongebonden kaart."},
            "procedure": {"fixed_instructions": "Gebruik uitsluitend passages."},
        })

        self.assertIn('"field_contract"', prompt)
        self.assertIn('"claim_type"', prompt)
        self.assertIn('"read_passage_ids"', prompt)
        self.assertIn("Gebruik voor title en summary altijd een object met value en evidence_refs", prompt)

    def test_runtime_keeps_provider_disconnected_without_key_or_model(self):
        with patch.dict(os.environ, {}, clear=True):
            settings, transport = build_openrouter_runtime()

        self.assertIsNone(transport)
        self.assertIsNone(settings.model_id)
        with self.assertRaises(SignalExtractionBudgetError):
            settings.profile()

    def test_runtime_reuses_existing_openrouter_model_name(self):
        values = {
            "OPENROUTER_MODEL": "provider/test-model",
            "OPENROUTER_API_KEY": "test-only",
            "RADAR_MODEL_INPUT_PRICE_EUR_PER_MILLION": "0.2",
            "RADAR_MODEL_OUTPUT_PRICE_EUR_PER_MILLION": "0.4",
            "RADAR_MODEL_MAX_INPUT_TOKENS": "4000",
            "RADAR_MODEL_MAX_OUTPUT_TOKENS": "1000",
        }
        with patch.dict(os.environ, values, clear=True):
            settings, transport = build_openrouter_runtime()

        self.assertIsInstance(transport, OpenRouterTransport)
        self.assertEqual(settings.profile()["model_id"], "provider/test-model")
        self.assertEqual(settings.profile()["input_price_eur_per_million"], "0.2")

    def test_startup_injects_the_configured_transport_into_new_application(self):
        settings = object()
        transport = object()
        jev = object()
        with patch("scripts.start_radar.build_openrouter_runtime", return_value=(settings, transport)), patch("scripts.start_radar.openrouter_jev_from_environment", return_value=jev), patch("scripts.start_radar.RadarApplication") as application_class:
            start_radar.create_application("config")

        application_class.assert_called_once_with("config", model_transport=transport, extraction_settings=settings, jev_transport=jev)


if __name__ == "__main__":
    unittest.main()
