"""Basistests voor de Jev-client.

Alle tests draaien zonder netwerk en zonder modelprovider: ``urlopen`` wordt
vervangen door een nepantwoord.
"""

from __future__ import annotations

import json
import unittest
from email.message import Message
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from src.radar_app.jev_client import (JEV_DECISIONS_ENDPOINT, JEV_MODEL_ID, OpenRouterJevTransport, openrouter_jev_from_environment)
from src.radar_app.openrouter_transport import OpenRouterTransportError


TARGET = "src.radar_app.openrouter_transport.urlopen"
SLEEP = "src.radar_app.openrouter_transport.time.sleep"


class FakeResponse:
    """Minimaal antwoordobject dat als contextmanager werkt."""

    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def frozen_request(**overrides):
    frozen = {
        "model": {"model_id": JEV_MODEL_ID, "provider_route": "alpha_decisions"},
        "request": {"model": JEV_MODEL_ID, "state": {}, "questions": {}},
    }
    frozen.update(overrides)
    return frozen


def http_error(code):
    return HTTPError(JEV_DECISIONS_ENDPOINT, code, "fout", Message(), BytesIO(b"geheime providertekst"))


class TransportInitialisationTest(unittest.TestCase):
    def test_lege_sleutel_wordt_geweigerd(self):
        for sleutel in ("", "   "):
            with self.subTest(sleutel=sleutel), self.assertRaisesRegex(ValueError, "sleutel ontbreekt"):
                OpenRouterJevTransport(sleutel)

    def test_standaardwaarden(self):
        transport = OpenRouterJevTransport("sleutel")
        self.assertEqual((transport.timeout_seconds, transport.endpoint), (90, JEV_DECISIONS_ENDPOINT))

    def test_omgeving_met_sleutel_geeft_transport(self):
        transport = openrouter_jev_from_environment({"OPENROUTER_API_KEY": "  sleutel  "})
        self.assertIsInstance(transport, OpenRouterJevTransport)

    def test_omgeving_zonder_of_met_lege_sleutel_geeft_none(self):
        self.assertIsNone(openrouter_jev_from_environment({}))
        self.assertIsNone(openrouter_jev_from_environment({"OPENROUTER_API_KEY": "   "}))

    def test_standaardomgeving_komt_uit_os_environ(self):
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "sleutel"}):
            self.assertIsNotNone(openrouter_jev_from_environment())
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(openrouter_jev_from_environment())


class TransportValidationTest(unittest.TestCase):
    """Een ongeldige bevroren aanvraag mag nooit tot een netwerkaanroep leiden."""

    def setUp(self):
        self.transport = OpenRouterJevTransport("sleutel")

    def assert_no_call(self, frozen, pattern):
        with patch(TARGET, side_effect=AssertionError("Er mag geen netwerkaanroep zijn")) as mocked:
            with self.assertRaisesRegex(ValueError, pattern):
                self.transport(frozen)
        mocked.assert_not_called()

    def test_verkeerd_profiel(self):
        self.assert_no_call(frozen_request(model={"model_id": "ander/model", "provider_route": "alpha_decisions"}), "Jev 1.13")
        self.assert_no_call(frozen_request(model={"model_id": JEV_MODEL_ID, "provider_route": "chat"}), "Jev 1.13")

    def test_profiel_ontbreekt_of_is_geen_woordenboek(self):
        self.assert_no_call({"request": {"model": JEV_MODEL_ID}}, "Jev 1.13")
        self.assert_no_call(frozen_request(model="tekst"), "Jev 1.13")

    def test_aanvraag_ontbreekt_of_gebruikt_ander_model(self):
        self.assert_no_call(frozen_request(request=None), "ontbreekt of gebruikt een ander model")
        self.assert_no_call(frozen_request(request=[]), "ontbreekt of gebruikt een ander model")
        self.assert_no_call(frozen_request(request={"model": "ander/model"}), "ontbreekt of gebruikt een ander model")
        self.assert_no_call(frozen_request(request={}), "ontbreekt of gebruikt een ander model")


class TransportCallTest(unittest.TestCase):
    def setUp(self):
        self.transport = OpenRouterJevTransport("geheime-sleutel", timeout_seconds=7, endpoint="https://example.test/decisions")
        self.sleep = patch(SLEEP).start()
        self.addCleanup(patch.stopall)

    def test_normaal_antwoord_en_opbouw_van_de_aanvraag(self):
        antwoord = {"answers": {"object_0": {"type": "choice", "choice": "x"}}, "model": JEV_MODEL_ID,
                    "usage": {"input_tokens": 11, "output_tokens": 3, "cost": 0.5}}
        with patch(TARGET, return_value=FakeResponse(antwoord)) as mocked:
            result = self.transport(frozen_request())
        request = mocked.call_args.args[0]
        self.assertEqual(mocked.call_args.kwargs["timeout"], 7)
        self.assertEqual(request.full_url, "https://example.test/decisions")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer geheime-sleutel")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(json.loads(request.data)["model"], JEV_MODEL_ID)
        self.assertEqual(result["answers"], antwoord["answers"])
        self.assertEqual(result["usage"], {"input_tokens": 11, "output_tokens": 3}, "alleen tokens, geen kosten of extra velden")

    def test_niet_ascii_tekst_blijft_leesbaar_in_de_aanvraag(self):
        frozen = frozen_request(request={"model": JEV_MODEL_ID, "state": {"tekst": "microbiële fermentatie"}})
        with patch(TARGET, return_value=FakeResponse({"answers": {}})) as mocked:
            self.transport(frozen)
        self.assertIn("microbiële".encode("utf-8"), mocked.call_args.args[0].data)

    def test_ontbrekende_usage_geeft_lege_tokenvelden(self):
        for usage in (None, "tekst", []):
            with self.subTest(usage=usage), patch(TARGET, return_value=FakeResponse({"answers": {}, "usage": usage})):
                self.assertEqual(self.transport(frozen_request())["usage"], {"input_tokens": None, "output_tokens": None})

    def test_leeg_answers_object_is_geldig_antwoord(self):
        with patch(TARGET, return_value=FakeResponse({"answers": {}})):
            self.assertEqual(self.transport(frozen_request())["answers"], {})

    def test_http_fout_krijgt_veilige_code_zonder_providertekst(self):
        verwacht = {429: "rate_limited", 500: "provider_error", 502: "provider_bad_gateway",
                    503: "provider_unavailable", 504: "provider_timeout", 418: "provider_http_error"}
        for status, code in verwacht.items():
            with self.subTest(status=status), patch(TARGET, side_effect=http_error(status)):
                with self.assertRaises(OpenRouterTransportError) as caught:
                    self.transport(frozen_request())
                error = caught.exception
                self.assertEqual((error.http_status, error.provider_code, error.category), (status, code, "provider_http_error"))
                self.assertIn(f"HTTP {status}", str(error))
                self.assertNotIn("geheime", str(error))
                self.assertNotIn("geheime-sleutel", str(error))

    def test_een_429_wordt_herhaald_en_daarna_telt_het_antwoord(self):
        antwoord = {"answers": {"object_0": {"type": "choice", "choice": "x"}}}
        with patch(TARGET, side_effect=[http_error(429), FakeResponse(antwoord)]) as mocked:
            result = self.transport(frozen_request())
        self.assertEqual((mocked.call_count, self.sleep.call_count), (2, 1))
        self.assertEqual(result["answers"], antwoord["answers"])

    def test_een_blijvende_429_geeft_na_twee_herhalingen_de_fout(self):
        with patch(TARGET, side_effect=[http_error(429) for _ in range(3)]) as mocked:
            with self.assertRaises(OpenRouterTransportError) as caught:
                self.transport(frozen_request())
        self.assertEqual((mocked.call_count, caught.exception.http_status), (3, 429))
        self.assertLessEqual(sum(call.args[0] for call in self.sleep.call_args_list), 30, "een mens wacht op dit antwoord")

    def test_een_lange_retry_after_wacht_niet_langer_dan_de_langste_wachttijd(self):
        druk = HTTPError(JEV_DECISIONS_ENDPOINT, 429, "fout", {"Retry-After": "60"}, BytesIO(b""))
        with patch(TARGET, side_effect=[druk, FakeResponse({"answers": {}})]):
            self.transport(frozen_request())
        self.sleep.assert_called_once_with(15.0)

    def test_http_401_en_402_zijn_provider_fouten_met_status(self):
        for status in (401, 402, 403):
            with self.subTest(status=status), patch(TARGET, side_effect=http_error(status)):
                with self.assertRaises(OpenRouterTransportError) as caught:
                    self.transport(frozen_request())
                self.assertEqual(caught.exception.http_status, status)

    def test_http_fout_wordt_niet_als_antwoord_teruggegeven(self):
        with patch(TARGET, side_effect=http_error(500)):
            with self.assertRaises(OpenRouterTransportError):
                self.transport(frozen_request())

    def test_time_out(self):
        with patch(TARGET, side_effect=TimeoutError("traag")):
            with self.assertRaises(OpenRouterTransportError) as caught:
                self.transport(frozen_request())
        self.assertEqual(caught.exception.provider_code, "timeout")
        self.assertIn("onzeker", str(caught.exception))

    def test_time_out_tijdens_het_lezen_van_het_antwoord(self):
        class Traag(FakeResponse):
            def read(self):
                raise TimeoutError("leesfout")
        with patch(TARGET, return_value=Traag(b"")):
            with self.assertRaises(OpenRouterTransportError) as caught:
                self.transport(frozen_request())
        self.assertEqual(caught.exception.provider_code, "timeout")

    def test_niet_bereikbaar(self):
        with patch(TARGET, side_effect=URLError("geen route")):
            with self.assertRaises(OpenRouterTransportError) as caught:
                self.transport(frozen_request())
        self.assertEqual(caught.exception.provider_code, "provider_unreachable")
        self.assertIsNone(caught.exception.http_status)

    def test_urlerror_met_time_out_als_reden_telt_als_onbereikbaar(self):
        # Huidig gedrag: alleen een rechtstreekse TimeoutError krijgt code "timeout".
        with patch(TARGET, side_effect=URLError(TimeoutError("timed out"))):
            with self.assertRaises(OpenRouterTransportError) as caught:
                self.transport(frozen_request())
        self.assertEqual(caught.exception.provider_code, "provider_unreachable")

    def test_ongeldige_json(self):
        for body in (b"dit is geen json", b"", b"{\"answers\": ", b"\xff\xfe\xfa"):
            with self.subTest(body=body), patch(TARGET, return_value=FakeResponse(body)):
                with self.assertRaises(OpenRouterTransportError) as caught:
                    self.transport(frozen_request())
                self.assertEqual((caught.exception.provider_code, caught.exception.category), ("invalid_response", "invalid_response"))
                self.assertIn("geen geldige Jev-JSON", str(caught.exception))

    def test_geldige_json_zonder_decisions_antwoord(self):
        for body in ([], "tekst", 5, None, {}, {"answers": []}, {"answers": None}, {"choices": [{"message": {}}]}):
            with self.subTest(body=body), patch(TARGET, return_value=FakeResponse(body)):
                with self.assertRaises(OpenRouterTransportError) as caught:
                    self.transport(frozen_request())
                self.assertEqual(caught.exception.provider_code, "invalid_response")
                self.assertIn("geen Decisions-antwoord", str(caught.exception))

    def test_providerfout_in_json_met_http_200_is_geen_succes(self):
        with patch(TARGET, return_value=FakeResponse({"error": {"message": "limiet bereikt", "code": 429}})):
            with self.assertRaises(OpenRouterTransportError):
                self.transport(frozen_request())

    def test_verbindingsfout_tijdens_lezen_wordt_een_transportfout(self):
        # Een verbroken verbinding tijdens ``read()`` geeft een OpenRouterTransportError
        # (vroeger ontsnapte ConnectionResetError, een OSError maar geen URLError, ongewijzigd).
        class Verbroken(FakeResponse):
            def read(self):
                raise ConnectionResetError("verbroken")
        with patch(TARGET, return_value=Verbroken(b"")):
            with self.assertRaises(OpenRouterTransportError):
                self.transport(frozen_request())


if __name__ == "__main__":
    unittest.main()
