import json
import unittest
from contextlib import contextmanager
from decimal import Decimal
from copy import deepcopy
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread

from src.radar_app.configuration import RadarConfig
from src.radar_app.server import RadarApplication
from src.radar_app.signal_extraction import ExtractionSettings, SignalExtractionError
from src.radar_app.signaalkaart_contract import extraction_contract_definition, extraction_fingerprint
from src.radar_app.storage import ResearchStore


class FakeExtractionStore:
    def __init__(self, source_record, prompt_text="Maak een brongebonden signaalkaart.", schema_version=None):
        self.source_record = source_record
        self.prompt_text = prompt_text
        self.schema_version = schema_version
        self.prompt_version_id = "prompt-v1"
        self.prompt_version_number = 1
        self.runs = {}
        self.chunk_attempts = {}
        self.cards = {}
        self.calls = {"start": 0, "finish": 0}
        self.budget = {"limit_eur": Decimal("5.00"), "reserved_eur": Decimal("0.0"), "spent_eur": Decimal("0.0"), "unknown_eur": Decimal("0.0")}

    def initialize(self):
        return None

    @contextmanager
    def processing_lock(self):
        yield

    def get_current_model_profile(self, step):
        return None

    def get_execution_overview(self):
        return {}

    def find_signal_card_run(self, frozen_input):
        fingerprint = extraction_fingerprint(frozen_input)
        runs = sorted((run for run in self.runs.values() if run["fingerprint"] == fingerprint), key=lambda run: run["status"] != "succeeded")
        if not runs:
            return None
        return {"run_id": runs[0]["run_id"], "status": runs[0]["status"], "card": runs[0].get("result"), "error": runs[0].get("error")}

    def finish_revalidated_signal_card_run(self, run_id, attempt_id, *, result, raw_response):
        return self.finish_signal_card_run(run_id, attempt_id, status="succeeded", result=result, raw_response=raw_response)

    def get_source_version(self, version_id):
        if version_id != self.source_record["version_id"]:
            return None
        return self.source_record

    def get_current_extraction_prompt(self):
        prompt = {
            "version_id": self.prompt_version_id,
            "version_number": self.prompt_version_number,
            "editable_text": self.prompt_text,
            "fixed_procedure": extraction_contract_definition("signal-card-v1")["fixed_instructions"],
        }
        if self.schema_version:
            contract = extraction_contract_definition(self.schema_version)
            prompt.update({
                "schema_version": self.schema_version,
                "procedure_version": contract["procedure_version"],
                "procedure_version_id": "procedure-v2",
                "fixed_procedure": contract["fixed_instructions"],
                "fixed_instructions": contract["fixed_instructions"],
                "allowed_tools": contract["allowed_tools"],
                "evidence_validation": contract["evidence_validation"],
                "schema": contract["schema"],
            })
        return prompt

    def save_admin_version(self, document_key, editable_text, contract_version=None):
        if document_key != "prompts_procedures":
            raise ValueError("Onbekend beheeronderdeel.")
        if contract_version not in {None, "signal-card-v1", "signal-card-v2", "signal-card-v3"}:
            raise ValueError("Onbekende extractiecontractversie.")
        self.prompt_text = editable_text
        self.prompt_version_id = "prompt-v2"
        self.prompt_version_number = 2
        if contract_version == "signal-card-v2":
            self.schema_version = "signal-card-v2"
        if contract_version == "signal-card-v3":
            self.schema_version = "signal-card-v3"
        return {
            "document_key": document_key,
            "version_id": self.prompt_version_id,
            "version_number": self.prompt_version_number,
            "procedure_version_id": "procedure-v2",
            "procedure_version_number": 2,
        }

    def get_successful_signal_card(self, fingerprint):
        return self.cards.get(fingerprint)

    def start_signal_card_run(self, frozen_input, fingerprint, reservation_eur, *, chunk_index=None):
        self.calls["start"] += 1
        for existing in self.runs.values():
            if existing["fingerprint"] == fingerprint:
                if existing["status"] == "running":
                    return {"status": "running", "run_id": existing["run_id"]}
                return {"status": existing["status"], "run_id": existing["run_id"]}
        run_id = f"run-{len(self.runs) + 1}"
        attempt_id = f"attempt-{len(self.runs) + 1}"
        self.budget["reserved_eur"] += reservation_eur
        self.runs[run_id] = {
            "run_id": run_id,
            "attempt_id": attempt_id,
            "fingerprint": fingerprint,
            "frozen_input": frozen_input,
            "status": "running",
            "reservation_eur": reservation_eur,
            "attempt_number": 1,
            "attempts": [{"attempt_id": attempt_id, "chunk_index": chunk_index, "status": "running",
                          "reserved_eur": reservation_eur, "raw_response": None}],
        }
        self.chunk_attempts[run_id] = self.runs[run_id]["attempts"]
        return {"status": "started", "run_id": run_id, "attempt_id": attempt_id}

    def retry_signal_card_run(self, run_id, reservation_eur, max_retries):
        run = self.runs[run_id]
        if run["status"] == "running":
            return {"status": "running", "run_id": run_id}
        if run["attempt_number"] >= max_retries + 1:
            return {"status": "blocked", "run_id": run_id}
        self.budget["reserved_eur"] += reservation_eur
        run["status"] = "running"
        run["attempt_number"] += 1
        run["attempt_id"] = f"attempt-{run_id}-retry"
        run["reservation_eur"] = reservation_eur
        return {"status": "started", "run_id": run_id, "attempt_id": run["attempt_id"]}

    def finish_signal_card_run(self, run_id, attempt_id, **values):
        self.calls["finish"] += 1
        run = self.runs[run_id]
        run.update(values)
        attempt = next((item for item in self.chunk_attempts.get(run_id, []) if item["attempt_id"] == attempt_id), None)
        reserved = attempt["reserved_eur"] if attempt else run["reservation_eur"]
        if values.get("status") != "uncertain":
            self.budget["reserved_eur"] -= reserved
        if attempt:
            attempt.update(status=values.get("status"), raw_response=values.get("raw_response"), error=values.get("error"))
        if values.get("actual_cost_eur") is not None:
            self.budget["spent_eur"] += values["actual_cost_eur"]
        elif values.get("cost_status") == "unknown":
            self.budget["unknown_eur"] += reserved
        if values.get("status") == "succeeded":
            result = {"run_id": run_id, "card": values["result"]}
            self.cards[run["fingerprint"]] = result
        return {"run_id": run_id, **run}

    def set_signal_card_chunk_index(self, run_id, attempt_id, chunk_index):
        next(item for item in self.chunk_attempts[run_id] if item["attempt_id"] == attempt_id)["chunk_index"] = chunk_index

    def get_signal_card_chunk_attempts(self, run_id):
        return [dict(item) for item in self.chunk_attempts[run_id] if item["chunk_index"] is not None]

    def get_signal_card_attempt_response(self, attempt_id):
        for attempts in self.chunk_attempts.values():
            for item in attempts:
                if item["attempt_id"] == attempt_id:
                    return item.get("raw_response")
        return None

    def save_signal_card_response(self, attempt_id, response):
        for attempts in self.chunk_attempts.values():
            for item in attempts:
                if item["attempt_id"] == attempt_id:
                    item["raw_response"] = response
                    return

    def start_signal_card_chunk_attempt(self, run_id, chunk_index, reservation_eur, max_retries):
        attempts = [item for item in self.chunk_attempts[run_id] if item["chunk_index"] == chunk_index]
        if any(item["status"] == "succeeded" for item in attempts):
            return {"status": "succeeded", "run_id": run_id}
        if len(attempts) >= max_retries + 1:
            return {"status": "blocked", "run_id": run_id}
        attempt_id = f"attempt-{run_id}-{len(self.chunk_attempts[run_id]) + 1}"
        self.budget["reserved_eur"] += reservation_eur
        self.chunk_attempts[run_id].append({"attempt_id": attempt_id, "chunk_index": chunk_index,
                                            "status": "running", "reserved_eur": reservation_eur,
                                            "raw_response": None})
        self.runs[run_id]["status"] = "running"
        return {"status": "started", "run_id": run_id, "attempt_id": attempt_id}

    def finish_signal_card_chunk_attempt(self, run_id, attempt_id, *, status, raw_response=None,
                                         actual_cost_eur=None, cost_status="unknown", error=None):
        attempt = next(item for item in self.chunk_attempts[run_id] if item["attempt_id"] == attempt_id)
        attempt.update(status=status, raw_response=raw_response, error=error)
        if status != "uncertain":
            self.budget["reserved_eur"] -= attempt["reserved_eur"]
        if actual_cost_eur is not None:
            self.budget["spent_eur"] += actual_cost_eur
        elif status != "uncertain" and cost_status == "unknown":
            self.budget["unknown_eur"] += attempt["reserved_eur"]
        if status != "succeeded":
            self.runs[run_id]["status"] = status

    def update_signal_card_run_frozen_input(self, run_id, frozen_input):
        self.runs[run_id]["frozen_input"] = frozen_input

    def get_signal_card_run(self, run_id):
        return self.runs.get(run_id)


class ClosedAttemptStore(FakeExtractionStore):
    """Modelleer de PostgreSQL-regel dat een afgesloten poging niet opnieuw sluit."""

    def finish_signal_card_run(self, run_id, attempt_id, **values):
        if self.runs[run_id]["status"] != "running":
            raise AssertionError("Een afgesloten poging mag niet opnieuw worden afgesloten.")
        return super().finish_signal_card_run(run_id, attempt_id, **values)

    def finish_revalidated_signal_card_run(self, run_id, attempt_id, *, result, raw_response):
        run = self.runs[run_id]
        run.update({"status": "succeeded", "card": result, "raw_response": raw_response})
        self.cards[run["fingerprint"]] = {"run_id": run_id, "card": result}
        return {"run_id": run_id, "status": "succeeded", "card": result}


def source_record():
    return {
        "record_key": "publisher:1",
        "version_id": "source-v1",
        "version_number": 1,
        "record": {
            "source_version": "sha256:article",
            "source_id": "publisher",
            "source_raw_id": "1",
            "url": "https://example.org/article",
            "title": "Alpha financiert fabriek",
            "published_at": "2026-09-18T00:00:00+00:00",
            "content": (
                "Alpha ontvangt een financiering van 2 miljoen euro van Fonds A.\n\n"
                "Alpha kondigt een fabriek in Nederland aan voor 2027.\n\n"
                "De fabriek kan alleen worden gebouwd als de vergunning rondkomt."
            ),
            "text_status": "available",
            "content_coverage": "clean_content",
        },
    }


def model_output():
    return {
        "title": {"value": "Alpha financiert een nieuwe fabriek", "evidence_refs": ["p1", "p2"]},
        "summary": {"value": "Alpha ontvangt financiering en kondigt een fabriek aan.", "evidence_refs": ["p1", "p2"]},
        "subjects": [
            {"kind": "organization", "value": "Alpha", "evidence_refs": ["p1", "p2"]},
            {"kind": "technology", "value": "precisiefermentatie", "evidence_refs": ["p2"]},
            {"kind": "geography", "value": "Nederland", "evidence_refs": ["p2"]},
        ],
        "claims": [
            {"id": "claim-1", "text": "Alpha ontvangt financiering.", "claim_type": "source_fact", "evidence_refs": ["p1"]},
            {"id": "claim-2", "text": "De fabriek is afhankelijk van een vergunning.", "claim_type": "condition", "evidence_refs": ["p3"]},
        ],
        "event_mentions": [
            {
                "id": "event-1",
                "event_type": "financing",
                "change": "Alpha ontvangt financiering.",
                "evidence_refs": ["p1"],
                "statement_status": {"value": "realized", "evidence_refs": ["p1"]},
                "event_time": "UNKNOWN",
                "place": "UNKNOWN",
                "organizations": [{"name": "Alpha", "role": {"value": "recipient", "evidence_refs": ["p1"]}, "evidence_refs": ["p1"]}, {"name": "Fonds A", "role": {"value": "investor", "evidence_refs": ["p1"]}, "evidence_refs": ["p1"]}],
                "technologies": [],
                "application": "UNKNOWN",
                "scale": "UNKNOWN",
                "attributes": {"amount": {"value": "2 miljoen euro", "evidence_refs": ["p1"]}},
                "claim_refs": ["claim-1"],
            },
            {
                "id": "event-2",
                "event_type": "facility_announcement",
                "change": "Alpha kondigt een fabriek aan.",
                "evidence_refs": ["p2"],
                "statement_status": {"value": "planned", "evidence_refs": ["p2"]},
                "event_time": {"value": "2027", "evidence_refs": ["p2"]},
                "place": {"value": "Nederland", "evidence_refs": ["p2"]},
                "organizations": [{"name": "Alpha", "role": {"value": "owner", "evidence_refs": ["p2"]}, "evidence_refs": ["p2"]}],
                "technologies": [{"term": "precisiefermentatie", "evidence_refs": ["p2"], "trl": "UNKNOWN"}],
                "application": "UNKNOWN",
                "scale": "UNKNOWN",
                "attributes": {},
                "claim_refs": [],
            },
        ],
        "coverage": {"read_passage_ids": ["p1", "p2", "p3"], "unread_passage_ids": []},
    }


def v2_model_output():
    return {
        "title_parts": {
            "subject": {"value": "Alpha", "availability": "present", "evidence_refs": ["p1"]},
            "description": {"value": "kondigt een fabriek aan", "availability": "present", "evidence_refs": ["p2"]},
            "event_ref": "event-2",
            "statement_status": {"value": "planned", "availability": "present", "evidence_refs": ["p2"]},
        },
        "summary_sentences": [
            {"text": "Alpha ontvangt financiering.", "evidence_refs": ["p1"]},
            {"text": "Alpha kondigt een fabriek in Nederland aan voor 2027.", "evidence_refs": ["p2"]},
        ],
        "subjects": [
            {"kind": "organization", "value": "Alpha", "evidence_refs": ["p1"]},
            {"kind": "technology", "value": "precisiefermentatie", "evidence_refs": ["p2"]},
        ],
        "claims": [
            {"id": "claim-1", "text": "Alpha ontvangt financiering.", "claim_type": "event", "speaker": {"value": "Alpha", "availability": "present", "evidence_refs": ["p1"]}, "evidence_refs": ["p1"]},
            {"id": "claim-2", "text": "De fabriek is afhankelijk van een vergunning.", "claim_type": "condition", "evidence_refs": ["p3"]},
            {"id": "claim-3", "text": "Alpha kondigt een fabriek aan.", "claim_type": "event", "evidence_refs": ["p2"]},
        ],
        "event_mentions": [
            {
                "id": "event-1",
                "event_type": "financing",
                "change": {"value": "Alpha ontvangt financiering.", "availability": "present", "evidence_refs": ["p1"]},
                "claim_refs": ["claim-1"],
                "statement_status": {"value": "realized", "availability": "present", "evidence_refs": ["p1"]},
                "direction": {"value": "start", "availability": "present", "evidence_refs": ["p1"]},
                "mechanism": [{"kind": "money", "cause": {"value": "financiering", "availability": "present", "evidence_refs": ["p1"]}, "evidence_refs": ["p1"]}],
                "event_time": {"value": None, "availability": "unknown", "evidence_refs": []},
                "organizations": [{"name": "Alpha", "role": {"value": "recipient", "availability": "present", "evidence_refs": ["p1"]}, "evidence_refs": ["p1"], "actor_jurisdiction": {"value": "UNKNOWN", "availability": "unknown", "evidence_refs": []}, "dutch_involvement": {"value": None, "availability": "unknown", "evidence_refs": []}}],
                "technologies": [],
                "products": [{"id": "product-1", "name": {"value": "fermenteerbaar ingrediënt", "availability": "present", "evidence_refs": ["p2"]}, "function": {"value": "grondstof", "availability": "present", "evidence_refs": ["p2"]}}],
                "applications": [{"use": {"value": "voedselproductie", "availability": "present", "evidence_refs": ["p2"]}, "product_ref": "product-1"}],
                "customers": {"value": None, "availability": "unknown", "evidence_refs": []},
                "chain_stage": {"value": None, "availability": "unknown", "evidence_refs": []},
                "magnitudes": [{"value": "2 miljoen", "unit": "euro", "kind": "amount", "nature": "realized", "evidence_refs": ["p1"]}],
                "event_location": {"value": None, "availability": "unknown", "evidence_refs": []},
                "validity_area": {"value": None, "availability": "unknown", "evidence_refs": []},
            },
            {
                "id": "event-2",
                "event_type": "facility_announcement",
                "change": {"value": "Alpha kondigt een fabriek aan.", "availability": "present", "evidence_refs": ["p2"]},
                "claim_refs": ["claim-3"],
                "statement_status": {"value": "planned", "availability": "present", "evidence_refs": ["p2"]},
                "direction": {"value": "start", "availability": "present", "evidence_refs": ["p2"]},
                "event_time": {"value": "2027", "availability": "present", "precision": "year", "evidence_refs": ["p2"]},
                "organizations": [{"name": "Alpha", "role": {"value": "owner", "availability": "present", "evidence_refs": ["p2"]}, "evidence_refs": ["p2"]}],
                "technologies": [{"term": "precisiefermentatie", "explanation": {"value": None, "availability": "unknown", "evidence_refs": []}, "trl": {"value": None, "availability": "unknown", "evidence_refs": []}, "evidence_refs": ["p2"]}],
                "products": [],
                "applications": [],
                "event_location": {"value": "Nederland", "availability": "present", "evidence_refs": ["p2"]},
                "validity_area": {"value": None, "availability": "unknown", "evidence_refs": []},
            },
        ],
        "missing_fields": [
            {"target": "event_mentions[0].event_time", "reason": "De bron noemt geen tijdstip.", "impact": "De datum van de financiering blijft onbekend."},
            {"target": "event_mentions[1].technologies[0].explanation", "reason": "De bron legt de techniek niet uit.", "impact": "De werking kan niet uit dit artikel worden afgeleid."},
            {"target": "event_mentions[0].organizations[0].actor_jurisdiction", "reason": "De bron noemt geen rechtsgebied van Alpha.", "impact": "De vestigingsstatus van de actor blijft onbekend."},
            {"target": "event_mentions[0].organizations[0].dutch_involvement", "reason": "De bron beschrijft geen Nederlandse betrokkenheid van Alpha.", "impact": "Nederlandse betrokkenheid blijft onbekend."},
            {"target": "event_mentions[0].customers", "reason": "De bron noemt geen afnemers.", "impact": "De afnemerscontext blijft onbekend."},
            {"target": "event_mentions[0].chain_stage", "reason": "De bron noemt geen ketenfase.", "impact": "De positie in de keten blijft onbekend."},
            {"target": "event_mentions[0].event_location", "reason": "De bron noemt geen activiteitlocatie van de financiering.", "impact": "De locatie van het event blijft onbekend."},
            {"target": "event_mentions[0].validity_area", "reason": "De bron noemt geen geldigheidsgebied.", "impact": "Het geldigheidsgebied blijft onbekend."},
            {"target": "event_mentions[1].technologies[0].trl", "reason": "De bron noemt geen TRL.", "impact": "Technologische rijpheid blijft onbekend."},
            {"target": "event_mentions[1].validity_area", "reason": "De bron noemt geen geldigheidsgebied.", "impact": "Het geldigheidsgebied blijft onbekend."},
        ],
        "coverage": {"read_passage_ids": ["p1", "p2", "p3"], "unread_passage_ids": []},
    }


def v3_model_output():
    output = v2_model_output()
    output["source_assessment"] = {
        "document_type": {"value": "news_article", "evidence_refs": ["p1"]},
        "content_types": [
            {"type": "policy_regulation", "evidence_refs": ["p1"]},
            {"type": "company_news", "evidence_refs": ["p2"]},
        ],
        "original_sources": [
            {"name": "Persbericht van Alpha", "type": "press_release", "evidence_refs": ["p2"]},
        ],
    }
    return output


def request(server, method, path, payload=None):
    connection = HTTPConnection(server.server_address[0], server.server_address[1], timeout=5)
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    connection.request(method, path, body=body, headers={"Content-Type": "application/json"} if body else {})
    response = connection.getresponse()
    result = json.loads(response.read().decode("utf-8"))
    connection.close()
    return response.status, result


class RecordingTransport:
    def __init__(self, output):
        self.output = output
        self.calls = []

    def __call__(self, request):
        self.calls.append(request)
        return {"content": json.dumps(self.output, ensure_ascii=False), "usage": {"input_tokens": 100, "output_tokens": 200}}


class TimeoutTransport(RecordingTransport):
    def __call__(self, request):
        self.calls.append(request)
        raise TimeoutError("provider reageerde niet")


class SequenceTransport(RecordingTransport):
    def __init__(self, responses):
        super().__init__(None)
        self.responses = list(responses)

    def __call__(self, request):
        self.calls.append(request)
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return {"content": json.dumps(response, ensure_ascii=False), "usage": {"input_tokens": 100, "output_tokens": 200}}


class SignalExtractionRouteTest(unittest.TestCase):
    def make_app(self, store, transport):
        return RadarApplication(
            RadarConfig("postgresql://app@localhost:5432/research", None, "127.0.0.1", 0, Path("schema.sql"), Path(".tmp")),
            store=store,
            model_transport=transport,
            extraction_settings=ExtractionSettings(
                model_id="controlled-test-model",
                input_price_eur_per_million=0.1,
                output_price_eur_per_million=0.1,
                max_input_tokens=6000,
                max_output_tokens=1000,
            ),
        )

    def test_v2_contract_describes_inline_missing_metadata_and_legacy_form(self):
        contract = extraction_contract_definition("signal-card-v2")
        bound = contract["schema"]["field_contract"]["title_parts"]["subject"]
        self.assertIn("reason", bound)
        self.assertIn("impact", bound)
        self.assertIn("missing_fields-pad", contract["fixed_instructions"])
        self.assertIn("top-level missing_fields-vorm blijft geldig", contract["fixed_instructions"])
        self.assertIn("titels, samenvattingen, claims, eventbeschrijvingen en redenen in normaal Nederlands", contract["fixed_instructions"])

    def test_v2_contract_spells_out_allowed_mechanism_kinds(self):
        contract = extraction_contract_definition("signal-card-v2")
        instructions = contract["fixed_instructions"]
        self.assertIn("Gebruik nooit other als mechanisme", instructions)
        self.assertIn("kies unknown", instructions)
        for kind in contract["schema"]["mechanism_kinds"]:
            self.assertIn(kind, instructions)

    def test_v3_route_keeps_document_type_content_types_and_original_source_distinct(self):
        source = deepcopy(source_record())
        source["record"].update({
            "publisher": "example.org",
            "publisher_provenance": "url.host",
            "source_family": "vakmedia",
        })
        store = FakeExtractionStore(source, schema_version="signal-card-v3")
        app = self.make_app(store, RecordingTransport(v3_model_output()))
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)

        self.assertEqual(status, 201)
        card = result["card"]
        self.assertEqual(card["source"]["publisher"], "example.org")
        self.assertEqual(card["source"]["publisher_provenance"], "url.host")
        self.assertEqual(card["source_assessment"]["document_type"]["value"], "news_article")
        self.assertEqual({item["type"] for item in card["source_assessment"]["content_types"]}, {"policy_regulation", "company_news"})
        self.assertEqual(card["source_assessment"]["original_sources"][0]["name"], "Persbericht van Alpha")
        self.assertEqual(card["source_assessment"]["status"], "ai_hypothesis_waiting_for_review")

    def test_long_article_freeze_splits_oversized_input_with_contiguous_source_offsets(self):
        source = deepcopy(source_record())
        content = " ".join(["De bron beschrijft een concrete verandering."] * 1600)
        source["record"]["content"] = content
        store = FakeExtractionStore(source)
        app = self.make_app(store, RecordingTransport(model_output()))

        frozen = app.signal_extractor.freeze("source-v1", source)

        chunks = frozen["chunked_execution"]["chunks"]
        self.assertGreater(len(chunks), 1)
        passages = [passage for chunk in chunks for passage in chunk["passages"]]
        self.assertEqual("".join(passage["text"] for passage in passages), content)
        self.assertEqual(passages[0]["start"], 0)
        self.assertEqual(passages[-1]["end"], len(content))
        self.assertTrue(all(left["end"] == right["start"] for left, right in zip(passages, passages[1:])))
        self.assertTrue(all(chunk["input_preflight"]["conservative_input_tokens"] <= 6000 for chunk in chunks))

    def test_old_oversize_marker_is_rechecked_before_splitting(self):
        source = deepcopy(source_record())
        store = FakeExtractionStore(source)
        transport = RecordingTransport(model_output())
        app = self.make_app(store, transport)
        frozen = app.signal_extractor.freeze("source-v1", source)
        frozen["input_preflight"] = {"status": "blocked_oversize", "max_input_tokens": 4000}

        upgraded = app.signal_extractor.chunk_oversized_frozen_input(frozen)

        self.assertNotIn("chunked_execution", upgraded)
        self.assertEqual(upgraded["input_preflight"]["status"], "ok")
        self.assertEqual(upgraded["passages"], frozen["passages"])
        self.assertEqual(transport.calls, [])

    def test_saved_provider_payload_keeps_its_retry_limit(self):
        app = self.make_app(FakeExtractionStore(source_record()), RecordingTransport(model_output()))
        frozen_chunk = {
            "input_preflight": {"status": "ok"},
            "reservation_eur": "0.000100",
            "max_retries": 1,
            "model": app.signal_extractor.settings.profile(),
        }

        preparation = app.signal_extractor._preparation(frozen_chunk)

        self.assertEqual(preparation.max_retries, 1)

    def test_long_article_chunks_resume_without_repeating_completed_piece_and_store_one_card(self):
        source = deepcopy(source_record())
        content = " ".join(["Alpha kondigt een fabriek aan in Nederland."] * 900)
        source["record"]["content"] = content
        source["record"]["content_coverage"] = "limited"
        store = FakeExtractionStore(source, schema_version="signal-card-v2")
        calls = []

        def bind_output(output, passage_id):
            if isinstance(output, dict):
                return {key: ([passage_id] if key == "evidence_refs" else bind_output(value, passage_id))
                        for key, value in output.items()}
            if isinstance(output, list):
                return [bind_output(value, passage_id) for value in output]
            return output

        def transport(request):
            calls.append(request)
            if len(calls) == 2:
                raise TimeoutError("simulated restart boundary")
            passage_id = request["passages"][0]["id"]
            output = bind_output(v2_model_output(), passage_id)
            output["coverage"]["read_passage_ids"] = [passage["id"] for passage in request["passages"]]
            return {"content": output, "usage": {"input_tokens": 100, "output_tokens": 100}}

        app = self.make_app(store, transport)
        frozen = app.signal_extractor.freeze("source-v1", source)
        first = app.signal_extractor.execute_frozen(frozen)
        self.assertEqual(first["status"], "uncertain")
        first_call_count = len(calls)
        self.assertGreaterEqual(first_call_count, 2)

        resumed = app.signal_extractor.execute_frozen(frozen)
        self.assertEqual(resumed["status"], "succeeded")
        self.assertEqual(len(calls), first_call_count + len(frozen["chunked_execution"]["chunks"]) - 1)
        self.assertEqual(len(store.cards), 1)
        card = resumed["card"]
        self.assertEqual("".join(passage["text"] for passage in card["passages"]), content)
        self.assertEqual(len(card["event_mentions"]), 2 * len(frozen["chunked_execution"]["chunks"]))
        self.assertEqual(card["coverage"]["status"], "partial")
        self.assertEqual(store.runs[resumed["run_id"]]["status"], "succeeded")
        call_count = len(calls)
        reused = app.signal_extractor.execute_frozen(frozen)
        self.assertEqual(reused["status"], "reused")
        self.assertEqual(len(calls), call_count)

    def test_v2_accepts_mechanism_evidence_refs_from_bound_cause(self):
        output = v2_model_output()
        output["event_mentions"][0]["mechanism"][0].pop("evidence_refs")
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(result["card"]["event_mentions"][0]["mechanism"][0]["evidence_refs"], ["p1"])

    def test_button_started_one_source_returns_readable_card_with_separate_events_and_passages(self):
        store = FakeExtractionStore(source_record())
        transport = RecordingTransport(model_output())
        app = self.make_app(store, transport)
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["card"]["title"]["value"], "Alpha financiert een nieuwe fabriek")
        self.assertEqual([event["event_type"] for event in result["card"]["event_mentions"]], ["financing", "facility_announcement"])
        self.assertEqual(result["card"]["event_mentions"][1]["statement_status"], "planned")
        self.assertEqual(result["card"]["event_mentions"][1]["technologies"][0]["trl"]["value"], "UNKNOWN")
        self.assertTrue(result["card"]["event_mentions"][0]["organizations"][0]["mention_id"])
        self.assertIsNone(result["card"]["event_mentions"][0]["organizations"][0]["identity_id"])
        self.assertEqual(result["card"]["claims"][1]["claim_type"], "condition")
        self.assertEqual(result["card"]["coverage"]["unread_passage_ids"], [])
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(transport.calls[0]["selection"]["source_version_ids"], ["source-v1"])
        self.assertEqual(transport.calls[0]["schema_version"], "signal-card-v1")

    def test_identical_successful_input_is_reused_without_new_call_or_proposals(self):
        store = FakeExtractionStore(source_record())
        transport = RecordingTransport(model_output())
        app = self.make_app(store, transport)
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            first_status, first = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
            second_status, second = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual((first_status, second_status), (201, 201))
        self.assertEqual(second["status"], "reused")
        self.assertTrue(second["reused"])
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(first["card"]["signal_card_id"], second["card"]["signal_card_id"])
        self.assertEqual(
            [event["proposal_id"] for event in first["card"]["event_mentions"]],
            [event["proposal_id"] for event in second["card"]["event_mentions"]],
        )

    def test_new_prompt_version_is_used_only_by_a_new_run_and_old_run_stays_frozen(self):
        store = FakeExtractionStore(source_record())
        transport = SequenceTransport([model_output(), model_output()])
        app = self.make_app(store, transport)
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            first_status, first = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
            store.prompt_version_id = "prompt-v2"
            store.prompt_version_number = 2
            store.prompt_text = "Maak een nieuwe brongebonden signaalkaart met expliciete onbekenden."
            second_status, second = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual((first_status, second_status), (201, 201))
        self.assertEqual(store.runs[first["run_id"]]["frozen_input"]["prompt"]["version_id"], "prompt-v1")
        self.assertEqual(store.runs[second["run_id"]]["frozen_input"]["prompt"]["version_id"], "prompt-v2")
        self.assertEqual(store.runs[first["run_id"]]["frozen_input"]["prompt"]["editable_text"], "Maak een brongebonden signaalkaart.")
        self.assertEqual(len(transport.calls), 2)

    def test_management_selects_v2_for_new_run_while_old_v1_run_stays_frozen(self):
        store = FakeExtractionStore(source_record())
        transport = SequenceTransport([model_output(), v2_model_output()])
        app = self.make_app(store, transport)
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            first_status, first = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
            save_status, saved = request(
                server,
                "POST",
                "/api/admin/prompts_procedures/versions",
                {"editable_text": "Lees de bron volgens het v2-contract.", "contract_version": "signal-card-v2"},
            )
            second_status, second = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual((first_status, save_status, second_status), (201, 201, 201))
        self.assertEqual(saved["procedure_version_number"], 2)
        self.assertEqual(store.runs[first["run_id"]]["frozen_input"]["schema_version"], "signal-card-v1")
        self.assertEqual(store.runs[second["run_id"]]["frozen_input"]["schema_version"], "signal-card-v2")
        self.assertEqual(transport.calls[0]["schema_version"], "signal-card-v1")
        self.assertEqual(transport.calls[1]["schema_version"], "signal-card-v2")

    def test_execution_retry_setting_is_frozen_for_a_new_run(self):
        store = FakeExtractionStore(source_record())
        app = self.make_app(store, RecordingTransport(model_output()))
        frozen = app.signal_extractor.freeze("source-v1", source_record(), execution={"settings": {"max_retries": 0}})
        self.assertEqual(frozen["configuration"]["max_retries"], 0)

    def test_saved_plain_text_response_starts_a_real_retry(self):
        store = FakeExtractionStore(source_record())
        transport = SequenceTransport(["Dit is geen JSON-antwoord.", model_output()])
        app = self.make_app(store, transport)
        with self.assertRaises(SignalExtractionError):
            app.signal_extractor.start("source-v1")
        run_id = next(iter(store.runs))
        store.runs[run_id]["response_saved"] = True
        result = app.signal_extractor.retry(run_id)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(len(transport.calls), 2)

    def test_retry_after_rejected_answer_sends_the_rejection_to_the_model(self):
        store = FakeExtractionStore(source_record())
        transport = SequenceTransport(["Dit is geen JSON-antwoord.", model_output()])
        app = self.make_app(store, transport)
        with self.assertRaises(SignalExtractionError):
            app.signal_extractor.start("source-v1")
        run_id = next(iter(store.runs))
        rejection = store.runs[run_id]["error"]
        result = app.signal_extractor.retry(run_id)
        self.assertEqual(result["status"], "succeeded")
        self.assertNotIn("repair_feedback", transport.calls[0])
        self.assertEqual(transport.calls[1]["repair_feedback"], rejection)
        self.assertNotIn("repair_feedback", store.runs[run_id]["frozen_input"])

    def test_incompatible_schema_and_procedure_versions_are_rejected_before_call(self):
        store = FakeExtractionStore(source_record())
        app = self.make_app(store, RecordingTransport(v2_model_output()))
        with self.assertRaisesRegex(ValueError, "niet bij elkaar"):
            app.signal_extractor.freeze(
                "source-v1",
                source_record(),
                prompt={
                    "version_id": "prompt-incompatible",
                    "editable_text": "Ongeldige contractkeuze.",
                    "schema_version": "signal-card-v2",
                    "procedure_version": "article-to-signal-card-v1",
                },
            )

    def test_incompatible_fixed_contract_parts_are_rejected_before_call(self):
        store = FakeExtractionStore(source_record())
        app = self.make_app(store, RecordingTransport(v2_model_output()))
        contract = extraction_contract_definition("signal-card-v2")
        with self.assertRaisesRegex(ValueError, "vaste procedure-instructies"):
            app.signal_extractor.freeze(
                "source-v1",
                source_record(),
                prompt={
                    "version_id": "prompt-incompatible-fixed",
                    "editable_text": contract["task_text"],
                    "schema_version": "signal-card-v2",
                    "procedure_version": contract["procedure_version"],
                    "fixed_instructions": extraction_contract_definition("signal-card-v1")["fixed_instructions"],
                    "schema": contract["schema"],
                    "allowed_tools": contract["allowed_tools"],
                    "evidence_validation": contract["evidence_validation"],
                },
            )
        self.assertEqual(store.calls["start"], 0)
        self.assertEqual(app.signal_extractor.transport.calls, [])

    def test_reflection_can_be_stored_with_zero_events(self):
        output = deepcopy(model_output())
        output["event_mentions"] = []
        output["claims"] = [{"id": "claim-reflection", "text": "De fabriek is afhankelijk van een vergunning.", "claim_type": "condition", "evidence_refs": ["p3"]}]
        store = FakeExtractionStore(source_record())
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(result["card"]["event_mentions"], [])
        self.assertEqual(result["card"]["non_event_claims"][0]["claim_type"], "condition")

    def test_non_literal_quote_is_a_visible_invalid_result(self):
        output = deepcopy(model_output())
        output["title"]["evidence"] = [{"passage_id": "p1", "quote": "Deze zin staat niet in de bron."}]
        store = FakeExtractionStore(source_record())
        transport = RecordingTransport(output)
        app = self.make_app(store, transport)
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("niet-letterlijk", result["error"])
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(next(iter(store.runs.values()))["status"], "invalid")

    def test_unknown_passage_reference_is_a_visible_invalid_result(self):
        output = deepcopy(model_output())
        output["claims"][0]["evidence_refs"] = ["p99"]
        store = FakeExtractionStore(source_record())
        transport = RecordingTransport(output)
        app = self.make_app(store, transport)
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("onbekende passage", result["error"])
        self.assertEqual(next(iter(store.runs.values()))["status"], "invalid")

    def test_denied_event_status_remains_visible_as_a_source_bound_value(self):
        output = deepcopy(model_output())
        output["event_mentions"][1]["statement_status"] = {"value": "denied", "evidence_refs": ["p2"]}
        store = FakeExtractionStore(source_record())
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(result["card"]["event_mentions"][1]["statement_status"], "denied")

    def test_unknown_price_or_budget_limit_blocks_call_before_transport(self):
        store = FakeExtractionStore(source_record())
        transport = RecordingTransport(model_output())
        app = RadarApplication(
            RadarConfig("postgresql://app@localhost:5432/research", None, "127.0.0.1", 0, Path("schema.sql"), Path(".tmp")),
            store=store,
            model_transport=transport,
            extraction_settings=ExtractionSettings(model_id="m", max_input_tokens=4000, max_output_tokens=1000),
        )
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 409)
        self.assertIn("prijzen", result["error"])
        self.assertEqual(transport.calls, [])
        expensive_store = FakeExtractionStore(source_record())
        expensive_transport = RecordingTransport(model_output())
        expensive_app = RadarApplication(
            RadarConfig("postgresql://app@localhost:5432/research", None, "127.0.0.1", 0, Path("schema.sql"), Path(".tmp")),
            store=expensive_store,
            model_transport=expensive_transport,
            extraction_settings=ExtractionSettings(model_id="m", input_price_eur_per_million=2000, output_price_eur_per_million=2000, max_input_tokens=4000, max_output_tokens=1000),
        )
        server = expensive_app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 409)
        self.assertIn("€5", result["error"])
        self.assertEqual(expensive_transport.calls, [])

    def test_timeout_keeps_reservation_and_exposes_uncertain_run(self):
        store = FakeExtractionStore(source_record())
        transport = TimeoutTransport(model_output())
        app = self.make_app(store, transport)
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 502)
        self.assertEqual(result["status"], "uncertain")
        self.assertEqual(next(iter(store.runs.values()))["status"], "uncertain")
        self.assertGreater(store.budget["reserved_eur"], Decimal("0"))
        self.assertEqual(store.budget["spent_eur"], Decimal("0"))

    def test_provider_rejection_is_not_started_and_keeps_no_reservation_flag(self):
        """HTTP 429: de provider weigerde vóór verwerking. De poging is niet gestart en kost niets."""
        from src.radar_app.openrouter_transport import OpenRouterTransportError

        class RejectedTransport:
            def __call__(self, frozen):
                raise OpenRouterTransportError("OpenRouter gaf HTTP 429.", http_status=429, provider_code="rate_limited", category="provider_http_error")
        store = FakeExtractionStore(source_record())
        app = self.make_app(store, RejectedTransport())
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        run = next(iter(store.runs.values()))
        self.assertEqual((status, run["status"], run["cost_status"]), (502, "uncertain", "not_started"))

    def test_timeout_can_be_retried_once_with_frozen_input_and_old_reservation(self):
        store = FakeExtractionStore(source_record())
        transport = SequenceTransport([TimeoutError("provider reageerde niet"), model_output()])
        app = self.make_app(store, transport)
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            first_status, first = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
            retry_status, retry = request(server, "POST", f"/api/research/signal-card-runs/{first['run_id']}/retry", {})
            duplicate_status, duplicate = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(first_status, 502)
        self.assertEqual(retry_status, 201)
        self.assertEqual(retry["status"], "succeeded")
        self.assertEqual(duplicate_status, 201)
        self.assertEqual(duplicate["status"], "reused")
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(transport.calls[0]["source_version_id"], transport.calls[1]["source_version_id"])
        self.assertEqual(transport.calls[0]["prompt"], transport.calls[1]["prompt"])
        self.assertGreater(store.budget["unknown_eur"], Decimal("0"))

    def test_v2_route_keeps_status_bound_fields_and_event_specific_participants(self):
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        transport = RecordingTransport(v2_model_output())
        app = self.make_app(store, transport)
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(transport.calls[0]["schema_version"], "signal-card-v2")
        card = result["card"]
        self.assertEqual(card["title_parts"]["statement_status"]["value"], "planned")
        self.assertEqual(len(card["summary_sentences"]), 2)
        self.assertEqual(card["summary_sentences"][1]["evidence_refs"], ["p2"])
        self.assertEqual(card["event_mentions"][0]["direction"]["value"], "start")
        self.assertEqual(card["event_mentions"][0]["mechanism"][0]["kind"], "money")
        self.assertEqual(card["event_mentions"][1]["event_location"]["value"], "Nederland")
        self.assertEqual(card["event_mentions"][0]["applications"][0]["product_ref"], card["event_mentions"][0]["products"][0]["product_id"])
        self.assertEqual(card["event_mentions"][0]["organizations"][0]["event_mention_id"], card["event_mentions"][0]["event_mention_id"])
        self.assertIsNone(card["event_mentions"][0]["organizations"][0]["identity_id"])
        self.assertEqual(card["missing_fields"][0]["target"], "event_mentions[0].event_time")
        self.assertEqual(card["event_mentions"][0]["publication_time"]["value"], "2026-09-18T00:00:00+00:00")
        self.assertEqual(card["event_mentions"][0]["publication_time"]["evidence_refs"], [])
        self.assertEqual(card["event_mentions"][0]["publication_time"]["provenance"], "source_metadata")
        self.assertNotIn("event_mentions[0].publication_time", {item["target"] for item in card["missing_fields"]})
        self.assertEqual(card["coverage"]["original_publication"]["availability"], "unknown")
        self.assertNotIn("transition", card)

    def test_v2_replaces_unbound_model_publication_time_with_source_metadata(self):
        output = v2_model_output()
        output["event_mentions"][0]["publication_time"] = {"value": "2026-01-01", "availability": "present", "evidence_refs": []}
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(result["card"]["event_mentions"][0]["publication_time"]["value"], "2026-09-18T00:00:00+00:00")

    def test_v2_keeps_missing_publication_metadata_visible(self):
        output = v2_model_output()
        record = deepcopy(source_record())
        record["record"]["published_at"] = None
        store = FakeExtractionStore(record, schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        publication = result["card"]["event_mentions"][0]["publication_time"]
        self.assertEqual(publication["availability"], "unknown")
        self.assertIn("event_mentions[0].publication_time", {item["target"] for item in result["card"]["missing_fields"]})

    def test_v2_preserves_a_denied_event_status_in_title_and_event(self):
        output = v2_model_output()
        denied = {"value": "denied", "availability": "present", "evidence_refs": ["p2"]}
        output["event_mentions"][1]["statement_status"] = denied
        output["title_parts"]["statement_status"] = deepcopy(denied)
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(result["card"]["title_parts"]["statement_status"]["value"], "denied")
        self.assertEqual(result["card"]["event_mentions"][1]["statement_status"]["value"], "denied")
        self.assertIn("(denied)", result["card"]["title"]["value"])

    def test_v2_rejects_a_non_literal_quote_as_visible_invalid_result(self):
        output = v2_model_output()
        output["title_parts"]["subject"]["quotes"] = {"p1": "Deze zin staat niet in de bron."}
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("niet-letterlijk", result["error"])
        self.assertEqual(next(iter(store.runs.values()))["status"], "invalid")

    def test_v2_rejects_an_unknown_passage_reference_as_visible_invalid_result(self):
        output = v2_model_output()
        output["summary_sentences"][0]["evidence_refs"] = ["p99"]
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("onbekende passage", result["error"])
        self.assertEqual(next(iter(store.runs.values()))["status"], "invalid")

    def test_v2_reuse_keeps_new_fields_intact(self):
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        transport = RecordingTransport(v2_model_output())
        app = self.make_app(store, transport)
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            first_status, first = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
            second_status, second = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual((first_status, second_status), (201, 201))
        self.assertEqual(second["status"], "reused")
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(second["card"]["event_mentions"][0]["mechanism"][0]["kind"], "money")
        self.assertEqual(store.runs[first["run_id"]]["result"]["event_mentions"][1]["event_location"]["value"], "Nederland")
        self.assertEqual(store.runs[first["run_id"]]["result"]["summary_sentences"][1]["evidence_refs"], ["p2"])

    def test_v2_retry_uses_frozen_contract_and_keeps_new_fields(self):
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        transport = SequenceTransport([TimeoutError("provider reageerde niet"), v2_model_output()])
        app = self.make_app(store, transport)
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            first_status, first = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
            store.schema_version = "signal-card-v1"
            retry_status, retry = request(server, "POST", f"/api/research/signal-card-runs/{first['run_id']}/retry", {})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual((first_status, retry_status), (502, 201))
        self.assertEqual(retry["status"], "succeeded")
        self.assertEqual(store.runs[first["run_id"]]["frozen_input"]["schema_version"], "signal-card-v2")
        self.assertEqual(transport.calls[1]["schema_version"], "signal-card-v2")
        self.assertEqual(retry["card"]["event_mentions"][0]["mechanism"][0]["kind"], "money")
        self.assertEqual(retry["card"]["event_mentions"][1]["event_location"]["value"], "Nederland")

    def test_v2_task_text_names_the_new_source_bound_fields(self):
        contract = extraction_contract_definition("signal-card-v2")
        task_text = contract["task_text"].lower()
        for term in ("richting", "mechanisme", "actorjurisdictie", "gebeurtenislocatie", "geldigheidsgebied", "omvang", "ontbrekende informatie"):
            self.assertIn(term, task_text)
        self.assertIn("uitsluitend investor, recipient, owner, producer, partner, researcher, regulator, other of unknown", task_text)
        self.assertIn("geen juridische rol zoals plaintiff of defendant", task_text)

    def test_v2_keeps_an_omitted_mechanism_visible_as_missing_information(self):
        output = v2_model_output()
        output["event_mentions"][0].pop("mechanism")
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(result["card"]["event_mentions"][0]["mechanism"], [])
        targets = {item["target"] for item in result["card"]["missing_fields"]}
        self.assertIn("event_mentions[0].mechanism", targets)

    def test_v2_rejects_a_model_supplied_identity_on_a_card_subject(self):
        output = v2_model_output()
        output["subjects"][0]["identity_id"] = "organisation-1"
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("vaste identiteiten", result["error"].lower())

    def test_v2_rejects_a_present_magnitude_without_evidence(self):
        output = v2_model_output()
        output["event_mentions"][0]["magnitudes"][0]["evidence_refs"] = []
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("Omvang", result["error"])

    def test_v2_keeps_actor_jurisdiction_and_event_geography_separate(self):
        output = v2_model_output()
        organization = output["event_mentions"][1]["organizations"][0]
        organization["actor_jurisdiction"] = {
            "value": "Nederland",
            "availability": "present",
            "kind": "legal_establishment",
            "evidence_refs": ["p2"],
        }
        output["event_mentions"][1]["event_location"] = {
            "value": "Flevoland",
            "availability": "present",
            "evidence_refs": ["p2"],
        }
        output["event_mentions"][1]["validity_area"] = {
            "value": "Europese Unie",
            "availability": "present",
            "evidence_refs": ["p2"],
        }
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        event = result["card"]["event_mentions"][1]
        self.assertEqual(event["organizations"][0]["actor_jurisdiction"]["value"], "Nederland")
        self.assertEqual(event["event_location"]["value"], "Flevoland")
        self.assertEqual(event["validity_area"]["value"], "Europese Unie")

    def test_v2_collects_inline_reasons_for_nested_claim_event_and_organization_fields(self):
        output = v2_model_output()
        output["claims"][1]["speaker"] = {
            "value": None,
            "availability": "unknown",
            "evidence_refs": [],
            "reason": "De bron noemt geen spreker.",
            "impact": "De uitspraak kan niet aan een spreker worden toegeschreven.",
        }
        output["event_mentions"][0]["event_time"].update({
            "reason": "De bron noemt geen tijdstip.",
            "impact": "De datum van de financiering blijft onbekend.",
        })
        output["event_mentions"][0]["organizations"][0]["dutch_involvement"].update({
            "reason": "De bron beschrijft geen Nederlandse betrokkenheid van Alpha.",
            "impact": "Nederlandse betrokkenheid blijft onbekend.",
        })
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        missing = {item["target"]: item for item in result["card"]["missing_fields"]}
        self.assertEqual(len([item for item in result["card"]["missing_fields"] if item["target"] == "event_mentions[0].event_time"]), 1)
        self.assertEqual(len([item for item in result["card"]["missing_fields"] if item["target"] == "event_mentions[0].organizations[0].dutch_involvement"]), 1)
        self.assertEqual(missing["claims[1].speaker"]["reason"], "De bron noemt geen spreker.")
        self.assertNotIn("reason", result["card"]["claims"][1]["speaker"])

    def test_v2_rejects_conflicting_inline_and_toplevel_reasons(self):
        output = v2_model_output()
        output["event_mentions"][0]["event_time"].update({
            "reason": "Een andere reden.",
            "impact": "De datum van de financiering blijft onbekend.",
        })
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("tegenstrijdige redenen", result["error"])
        self.assertEqual(next(iter(store.runs.values()))["status"], "invalid")

    def test_v2_keeps_explicit_toplevel_reason_over_generated_optional_field_fallback(self):
        output = v2_model_output()
        output["missing_fields"].append({
            "target": "event_mentions[0].baseline",
            "reason": "De bron noemt geen vergelijkingsbasis.",
            "impact": "De verandering kan niet tegen een nulsituatie worden afgezet.",
        })
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        baseline_items = [item for item in result["card"]["missing_fields"] if item["target"] == "event_mentions[0].baseline"]
        self.assertEqual(len(baseline_items), 1)
        self.assertEqual(baseline_items[0]["reason"], "De bron noemt geen vergelijkingsbasis.")

    def test_v2_route_allows_zero_events_without_inventing_subjects(self):
        output = v2_model_output()
        output["event_mentions"] = []
        output["title_parts"] = {
            "subject": {"value": "De vergunning voor de fabriek", "availability": "present", "evidence_refs": ["p3"]},
            "description": {"value": "blijft een voorwaarde", "availability": "present", "evidence_refs": ["p3"]},
            "event_ref": None,
            "claim_ref": "claim-2",
            "statement_status": {"value": "unknown", "availability": "unknown", "evidence_refs": []},
        }
        output["subjects"] = []
        output["missing_fields"].append({"target": "title_parts.statement_status", "reason": "Er is geen event in deze kaart.", "impact": "De titelstatus blijft neutraal onbekend."})
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(result["card"]["event_mentions"], [])
        self.assertEqual(result["card"]["subjects"], [])
        self.assertEqual(result["card"]["title_parts"]["claim_proposal_id"], result["card"]["claims"][1]["proposal_id"])
        self.assertEqual(result["card"]["coverage"]["provided_passages"], "complete")
        self.assertEqual(result["card"]["coverage"]["original_publication"]["value"], None)

    def test_v2_marks_a_cited_unread_passage_as_read(self):
        output = v2_model_output()
        output["coverage"] = {"read_passage_ids": ["p1", "p2"], "unread_passage_ids": ["p3"]}
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 201)
        self.assertEqual(result["card"]["coverage"]["unread_passage_ids"], [])
        self.assertIn("p3", result["card"]["coverage"]["read_passage_ids"])
        self.assertIn("coverage.read_passage_ids", {item["field"] for item in result["card"]["system_adjustments"]})

    def test_v2_rejects_non_list_event_fields_as_visible_invalid_output(self):
        output = v2_model_output()
        output["event_mentions"][0]["organizations"] = None
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("moet een lijst zijn", result["error"])
        self.assertEqual(next(iter(store.runs.values()))["status"], "invalid")

    def test_v2_requires_a_reason_for_explicit_unknown_fields(self):
        output = v2_model_output()
        output["missing_fields"] = [item for item in output["missing_fields"] if item["target"] != "event_mentions[0].event_time"]
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("mist een reden", result["error"])
        self.assertEqual(next(iter(store.runs.values()))["status"], "invalid")

    def test_v2_requires_a_reason_when_unknown_evidence_refs_are_omitted(self):
        output = v2_model_output()
        output["event_mentions"][0]["event_time"].pop("evidence_refs")
        output["missing_fields"] = [item for item in output["missing_fields"] if item["target"] != "event_mentions[0].event_time"]
        store = FakeExtractionStore(source_record(), schema_version="signal-card-v2")
        app = self.make_app(store, RecordingTransport(output))
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            status, result = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(status, 503)
        self.assertIn("mist een reden", result["error"])
        self.assertEqual(next(iter(store.runs.values()))["status"], "invalid")

    def test_saved_invalid_response_is_revalidated_before_any_retry_call(self):
        store = ClosedAttemptStore(source_record())
        transport = RecordingTransport(model_output())
        app = self.make_app(store, transport)
        frozen = app.signal_extractor.freeze("source-v1", source_record())
        run = store.start_signal_card_run(frozen, "fingerprint", Decimal("0.01"))
        stored = store.runs[run["run_id"]]
        stored.update({"status": "invalid", "raw_response": model_output(), "response_saved": True, "attempt": {"attempt_id": stored["attempt_id"]}})
        result = app.signal_extractor.retry(run["run_id"])
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(transport.calls, [])

    def test_v1_frozen_retry_keeps_legacy_contract_after_new_contract_is_available(self):
        store = FakeExtractionStore(source_record())
        transport = SequenceTransport([TimeoutError("provider reageerde niet"), model_output()])
        app = self.make_app(store, transport)
        server = app.create_server(); thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            first_status, first = request(server, "POST", "/api/research/signal-card-runs", {"source_version_id": "source-v1"})
            store.schema_version = "signal-card-v2"
            retry_status, retry = request(server, "POST", f"/api/research/signal-card-runs/{first['run_id']}/retry", {})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(first_status, 502)
        self.assertEqual(retry_status, 201)
        self.assertEqual(retry["status"], "succeeded")
        self.assertEqual(store.runs[first["run_id"]]["frozen_input"]["schema_version"], "signal-card-v1")
        self.assertEqual(transport.calls[1]["schema_version"], "signal-card-v1")
        self.assertIn("summary", retry["card"])
        self.assertNotIn("summary_sentences", retry["card"])

    def test_event_inspection_keeps_legacy_and_nested_evidence_keys(self):
        refs = ResearchStore._event_passage_refs({
            "change_evidence_refs": ["p1"],
            "statement_status_evidence_refs": ["p2"],
            "organizations": [{"role_evidence_refs": ["p3"], "actor_jurisdiction": {"evidence_refs": ["p4"]}}],
            "magnitudes": [{"evidence_refs": ["p5"]}],
        })
        self.assertEqual(refs, {"p1", "p2", "p3", "p4", "p5"})


if __name__ == "__main__":
    unittest.main()


class ModelOutputRepairTest(unittest.TestCase):
    """Kleine vormfouten worden hersteld en zichtbaar vastgelegd; bronfeiten blijven gelijk."""

    def normalise(self, output):
        from src.radar_app.signal_extraction import build_passages, normalise_model_output
        from src.radar_app.signaalkaart_contract import signal_card_schema
        source = source_record()
        return normalise_model_output(output, source, "source-v1", build_passages(source["record"], "source-v1"),
                                      schema_version="signal-card-v3", schema_definition=signal_card_schema("signal-card-v3"))

    def test_organisation_role_outside_the_list_and_missing_availability_are_repaired(self):
        output = v3_model_output()
        organisation = output["event_mentions"][0]["organizations"][0]
        organisation["role"]["value"] = "developer"
        organisation["actor_jurisdiction"] = {"value": None, "evidence_refs": []}
        organisation["dutch_involvement"] = {"value": "Alpha werkt met een Nederlandse partner.", "evidence_refs": ["p1"]}
        card = self.normalise(output)
        mention = card["event_mentions"][0]["organizations"][0]
        self.assertEqual(mention["role"], "other")
        self.assertEqual(mention["actor_jurisdiction"]["availability"], "unknown")
        self.assertEqual(mention["dutch_involvement"]["availability"], "present")
        adjustments = {item["field"]: item for item in card["system_adjustments"]}
        self.assertEqual(adjustments["event_mentions[0].organizations[0].role"]["original_value"], "developer")
        self.assertIn("event_mentions[0].organizations[0].actor_jurisdiction", adjustments)
        self.assertIn("event_mentions[0].organizations[0].dutch_involvement", adjustments)

    def test_small_form_errors_are_repaired_and_recorded(self):
        output = v3_model_output()
        output["claims"][0]["speaker"].update({"reason": "Alpha spreekt.", "impact": "Geen."})
        output["claims"][1]["claim_type"] = "prediction"
        output["event_mentions"][0]["organizations"].append({"name": "UNKNOWN", "evidence_refs": []})
        output["title_parts"].pop("event_ref")
        output["title_parts"]["claim_ref"] = "claim-3"
        output["source_assessment"]["original_sources"][0]["type"] = "blog"
        card = self.normalise(output)
        fields = {item["field"] for item in card["system_adjustments"]}
        self.assertIn("claims[0].speaker", fields)
        self.assertIn("claims[1].claim_type", fields)
        self.assertIn("event_mentions[0].organizations", fields)
        self.assertIn("title_parts.event_ref", fields)
        self.assertEqual(card["claims"][1]["claim_type"], "expectation")
        self.assertNotIn("reason", card["claims"][0]["speaker"])
        self.assertEqual([m["original_name"] for m in card["event_mentions"][0]["organizations"]], ["Alpha"])
        self.assertEqual(card["title_parts"]["event_mention_id"], card["event_mentions"][1]["event_mention_id"])
        self.assertEqual(card["source_assessment"]["original_sources"][0]["type"], "other")
        self.assertEqual(card["source_assessment"]["system_adjustments"][0]["original_value"], "blog")
        self.assertEqual(card["claims"][0]["text"], "Alpha ontvangt financiering.")

    def test_title_without_matching_event_gets_first_event_and_its_status(self):
        output = v3_model_output()
        output["title_parts"].pop("event_ref")
        card = self.normalise(output)
        self.assertEqual(card["title_parts"]["event_mention_id"], card["event_mentions"][0]["event_mention_id"])
        self.assertEqual(card["title_parts"]["statement_status"]["value"], "realized")
        reasons = " ".join(item["reason"] for item in card["system_adjustments"])
        self.assertIn("eerste event", reasons)
        self.assertIn("Titelstatus", reasons)

    def test_present_field_without_value_becomes_unknown_with_reason(self):
        output = v3_model_output()
        output["event_mentions"][0]["statement_status"] = {"value": "unknown", "availability": "present", "evidence_refs": ["p1"]}
        output["title_parts"]["event_ref"] = "event-1"
        output["title_parts"]["statement_status"] = {"value": "unknown", "availability": "present", "evidence_refs": ["p1"]}
        card = self.normalise(output)
        status = card["event_mentions"][0]["statement_status"]
        self.assertEqual((status["availability"], status["value"]), ("unknown", None))
        self.assertIn("event_mentions[0].statement_status", {item["field"] for item in card["system_adjustments"]})
        self.assertIn("event_mentions[0].statement_status", {item["target"] for item in card["missing_fields"]})

    def test_missing_source_assessment_becomes_visible_unknown(self):
        output = v3_model_output()
        output.pop("source_assessment")
        card = self.normalise(output)
        self.assertEqual(card["source_assessment"]["document_type"]["value"], "unknown")
        self.assertEqual(card["source_assessment"]["content_types"], [])
        self.assertEqual(card["system_adjustments"][0]["field"], "source_assessment")

    def test_source_assessment_citing_unread_passage_marks_it_read(self):
        output = v3_model_output()
        output["coverage"] = {"read_passage_ids": ["p2", "p3"], "unread_passage_ids": ["p1"]}
        card = self.normalise(output)
        self.assertNotIn("p1", card["coverage"]["unread_passage_ids"])
        self.assertIn("coverage.read_passage_ids", {item["field"] for item in card["system_adjustments"]})

    def test_source_assessment_with_unknown_passage_becomes_unknown_instead_of_failing(self):
        """Gezien op de VPS (8 en 9 oktober): één verkeerde verwijzing in de bronbeoordeling keurde de hele kaart af."""
        output = v3_model_output()
        output["source_assessment"]["document_type"]["evidence_refs"] = ["p99"]
        output["source_assessment"]["content_types"][0]["evidence_refs"] = ["p42"]
        output["source_assessment"]["content_types"][1]["evidence_refs"] = ["p2", "p77"]
        card = self.normalise(output)
        assessment = card["source_assessment"]
        self.assertEqual(assessment["document_type"], {"value": "unknown", "evidence_refs": []})
        self.assertEqual(assessment["content_types"], [{"type": "company_news", "evidence_refs": ["p2"]}])
        fields = {item["field"] for item in card["system_adjustments"]}
        self.assertTrue({"source_assessment.document_type", "source_assessment.content_types[0]",
                         "source_assessment.content_types[1].evidence_refs"} <= fields)
        dropped = next(item for item in card["system_adjustments"] if item["field"] == "source_assessment.document_type.evidence_refs")
        self.assertEqual(dropped["original_value"], ["p99"])
        self.assertEqual(card["claims"][0]["text"], "Alpha ontvangt financiering.")  # bronfeiten blijven gelijk

    def test_document_type_without_any_evidence_becomes_unknown(self):
        output = v3_model_output()
        output["source_assessment"]["document_type"]["evidence_refs"] = []
        card = self.normalise(output)
        self.assertEqual(card["source_assessment"]["document_type"]["value"], "unknown")

    def test_valid_output_has_no_adjustments_and_real_errors_still_fail(self):
        from src.radar_app.signaalkaart_contract import SignalExtractionValidationError
        self.assertEqual(self.normalise(v3_model_output())["system_adjustments"], [])
        output = v3_model_output()
        output["claims"][0]["evidence_refs"] = ["p99"]
        with self.assertRaises(SignalExtractionValidationError):
            self.normalise(output)

    def test_model_json_in_a_code_block_or_with_a_sentence_is_read(self):
        from src.radar_app.signal_extraction import SignalCardExtractor as SignalExtractor
        from src.radar_app.signaalkaart_contract import SignalExtractionValidationError
        body = json.dumps({"a": 1, "b": {"c": [1, 2]}})
        for text in (body, f"```json\n{body}\n```", f"```\n{body}\n```", f"Hier is de kaart:\n{body}\nKlaar.", f"<think>Eerst {{denken}}.</think>\n{body}"):
            self.assertEqual(SignalExtractor._response({"content": text})[0], {"a": 1, "b": {"c": [1, 2]}})
        for text in ("geen json", body[:-3], f"{body}\n{body}"):
            with self.assertRaises(SignalExtractionValidationError):
                SignalExtractor._response({"content": text})
        self.assertTrue(SignalExtractor._can_revalidate_saved_response({"content": f"```json\n{body}\n```"}))

    def test_source_assessment_refs_are_cleaned_without_coverage(self):
        from src.radar_app.signal_extraction import _repair_source_assessment_refs
        output = v3_model_output()
        output.pop("coverage")
        output["source_assessment"]["document_type"]["evidence_refs"] = ["p99"]
        notes = []
        _repair_source_assessment_refs(output, {"p1", "p2"}, lambda *args: notes.append(args))
        self.assertEqual(output["source_assessment"]["document_type"], {"value": "unknown", "evidence_refs": []})
        self.assertTrue(notes)

    def test_card_wrapped_in_one_extra_object_is_unwrapped_and_recorded(self):
        from src.radar_app.signaalkaart_contract import SignalExtractionValidationError
        plain = self.normalise(v3_model_output())
        card = self.normalise({"signal_card": v3_model_output()})
        strip = lambda claims: [{k: v for k, v in claim.items() if k != "proposal_id"} for claim in claims]
        self.assertEqual(strip(card["claims"]), strip(plain["claims"]))
        self.assertIn("signal_card", {item["field"] for item in card["system_adjustments"]})
        # Twee objecten of al een verplicht veld buiten: niets uitpakken, de fout blijft zichtbaar.
        with self.assertRaises(SignalExtractionValidationError):
            self.normalise({"a": v3_model_output(), "b": v3_model_output()})
