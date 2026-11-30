"""Expliciet gestarte, begrensde artikelbatches met bevroren invoer."""

from uuid import UUID

from .signal_extraction import SignalExtractionBudgetError, SignalExtractionError, source_text
from .signaalkaart_contract import SignalExtractionValidationError
from .storage import StorageBudgetError, StorageValidationError


def validate_id(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as error:
        raise StorageValidationError("Gebruik een geldig opgeslagen batch- of bronversie-ID.") from error


class ArticleBatches:
    def __init__(self, store, extractor):
        self.store = store
        self.extractor = extractor

    def start(
        self,
        batch_id: str,
        source_version_ids: list[str],
        manifest_extra: dict | None = None,
        *,
        frozen_prompt: dict | None = None,
        frozen_execution: dict | None = None,
    ) -> dict:
        batch_id = validate_id(batch_id)
        if not isinstance(source_version_ids, list) or not source_version_ids or len(source_version_ids) > 50:
            raise StorageValidationError("Selecteer 1 tot 50 vastgelegde bronversies.")
        source_version_ids = [validate_id(value) for value in source_version_ids]
        if len(set(source_version_ids)) != len(source_version_ids):
            raise StorageValidationError("Selecteer iedere bronversie hoogstens één keer.")
        with self.store.processing_lock():
            existing = self.store.get_article_batch(batch_id)
            if existing:
                if existing["manifest"]["source_version_ids"] != source_version_ids:
                    raise StorageValidationError("Deze batch-ID hoort al bij een andere selectie.")
                return existing
            execution = frozen_execution or self.store.get_execution_overview()
            if len(source_version_ids) > execution["settings"]["batch_size"]:
                raise StorageValidationError("De selectie is groter dan de ingestelde batchomvang in Beheer.")
            prompt = frozen_prompt or self.store.get_current_extraction_prompt()
            items = []
            for source_id in source_version_ids:
                source = self.store.get_source_version(source_id)
                if source is None:
                    raise StorageValidationError("Een geselecteerde bronversie bestaat niet.")
                record = source["record"]
                item = {"source_version_id": source_id, "status": "not_processed", "reason": "Nog niet verwerkt."}
                try:
                    source_text(record)
                except SignalExtractionValidationError:
                    item.update(status="insufficient_text", reason="Geen bruikbare bewaarde brontekst.")
                else:
                    if record.get("scope_status") != "in_scope":
                        item.update(status="deferred", reason="Niet verwerkt: de bron valt buiten de afbakening of is nog niet beoordeeld.")
                    else:
                        try:
                            item["frozen_input"] = self.extractor.freeze(source_id, source, prompt=prompt, execution=execution)
                        except SignalExtractionBudgetError as error:
                            item.update(status="deferred", reason=f"{error} Pas Beheer aan en start daarna een nieuwe batch.")
                items.append(item)
            manifest = {"source_version_ids": source_version_ids, "selection_basis": "handmatig geselecteerde bronversies",
                        "execution": execution["settings"], "prompt": prompt,
                        "model": execution.get("model") or self.extractor.public_model_profile()}
            if manifest_extra:
                if not isinstance(manifest_extra, dict) or set(manifest_extra) - {"batch_kind", "corpus_run_id", "inventory_run_id", "observed_at", "source_version_ids", "stock_snapshot", "selection_basis"}:
                    raise StorageValidationError("De vervolgbatch bevat een ongeldig manifest.")
                manifest.update(manifest_extra)
            self.store.create_article_batch(batch_id, manifest, items)
            return self._process(batch_id)

    def resume(self, batch_id: str) -> dict:
        batch_id = validate_id(batch_id)
        with self.store.processing_lock():
            if self.store.get_article_batch(batch_id) is None:
                raise StorageValidationError("Onbekende batch.")
            return self._process(batch_id, retry=True)

    def _process(self, batch_id: str, *, retry: bool = False) -> dict:
        self.store.set_article_batch_status(batch_id, "running")
        batch = self.store.get_article_batch(batch_id)
        for item in batch["items"]:
            if item["status"] == "succeeded" or not item["frozen_input"]:
                continue
            try:
                frozen_input = item["frozen_input"]
                if ((item.get("reason") or "").startswith("De volledige modelinvoer")
                        and not frozen_input.get("chunked_execution")):
                    frozen_input = self.extractor.chunk_oversized_frozen_input(frozen_input)
                    self.store.update_article_batch_item(batch_id, item["source_version_id"], "not_processed",
                                                         "Lange bron is verdeeld in begrensde deelinvoer.", item.get("run_id"), frozen_input)
                    if item.get("run_id"):
                        self.store.update_signal_card_run_frozen_input(item["run_id"], frozen_input)
                try:
                    result = self.extractor.execute_frozen(frozen_input)
                except SignalExtractionBudgetError:
                    raise
                if retry and not frozen_input.get("chunked_execution") and result["status"] in {"invalid", "uncertain"}:
                    result = self.extractor.retry(result["run_id"])
                if result["status"] in {"succeeded", "reused"}:
                    status, reason = "succeeded", "Kaart opgeslagen of eerder opgeslagen kaart hergebruikt."
                else:
                    status, reason = "error", result.get("message", "Extractie is nog niet geslaagd.")
                self.store.update_article_batch_item(batch_id, item["source_version_id"], status, reason, result.get("run_id"))
            except StorageBudgetError as error:
                run = self.store.find_signal_card_run(item["frozen_input"])
                self.store.update_article_batch_item(batch_id, item["source_version_id"], "deferred",
                                                     str(error), run["run_id"] if run else None)
                break
            except SignalExtractionBudgetError as error:
                run = self.store.find_signal_card_run(item["frozen_input"])
                self.store.update_article_batch_item(batch_id, item["source_version_id"], "deferred", str(error), run["run_id"] if run else None)
            except SignalExtractionError as error:
                run = self.store.find_signal_card_run(item["frozen_input"])
                self.store.update_article_batch_item(batch_id, item["source_version_id"], "error", str(error), run["run_id"] if run else None)
        batch = self.store.get_article_batch(batch_id)
        self.store.set_article_batch_status(batch_id, "partial" if batch["remaining_source_version_ids"] else "completed")
        return self.store.get_article_batch(batch_id)
