"""Dagelijkse verwerking: nieuwe bronnen binnen scope → signaalkaart → inhoud → triage.

Besluit productontwerper, 26 september 2026: de verwerking start automatisch na iedere
bronsynchronisatie, met een daggrens van 100 bronnen. De publicatiedatum is
leidend: nieuwste publicatie eerst, en alleen artikelen die in de laatste 30
dagen zijn gepubliceerd. Oudere artikelen blijven in de bronvoorraad; de
bronupdate op Beheer kan ze nog steeds verwerken. Een knop op Signalen
start dezelfde run met de hand.

Besluit productontwerper, 26 september 2026 (vervolg): ieder signaal dat aanhaakt, wordt
daarna getoetst tegen de te volgen ontwikkelingen. De plaatsing blijft een
voorstel tot een mens akkoord geeft.

De job kent de extractie- en triagelogica niet. Hij kiest bronnen, roept de
bestaande extractiebatch aan, legt de inhoud van iedere nieuwe kaart vast
(signaal_inhoud) en roept daarna de bestaande triage per nieuwe kaart aan.
Beide stappen reserveren zelf budget in het gezamenlijke budgetregister.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable
from uuid import uuid4

from .storage_core import StorageBudgetError, StorageError
from .storage_daily_intake import INTERRUPTED_REASON
from .transport_errors import refused_by_provider

# Aantal door de provider geweigerde bronnen (HTTP 402 of 429) in één lading waarna de ronde stopt. De rest komt de volgende ronde.
REFUSED_STOP = 2
NOT_REACHED_REASON = "Niet bereikt in deze ronde"


DEFAULT_DAILY_LIMIT = 100
# Besluit productontwerper, 26 september 2026: de publicatiedatum is leidend. Oude artikelen
# die nu pas binnenkomen, horen niet in de dagelijkse signalen of de briefing.
DEFAULT_MAX_AGE_DAYS = 30
TRIAGE_BACKLOG_DAYS = 30
PROCEDURE_VERSION = "daily-intake-v1"
HISTORY_DAYS = 14
# Waarom een kaart mislukte, in zes groepen voor het innamelog. Volgorde telt: de eerste treffer wint.
FAILURE_KINDS = (
    ("opgegeven", ("maximum aan herstelpogingen", "herstelgrens")),
    ("onvolledig", ("Modeluitvoer mist",)),
    ("afgekapt", ("uitvoerlimiet",)),
    ("tegoed", ("http_status=402",)),
    ("overbelast", ("http_status=429", "Modeltransport onderbroken")),
)


def failure_kind(reason: str) -> str:
    return next((kind for kind, marks in FAILURE_KINDS if any(mark in reason for mark in marks)), "ongeldig")


def _amsterdam_today(now: datetime | None = None) -> date:
    now = now or datetime.now(timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return now.astimezone(ZoneInfo("Europe/Amsterdam")).date()
    except Exception:  # zonder tijdzonedata: UTC is een veilige benadering
        return now.astimezone(timezone.utc).date()


def daily_limit(environ: dict[str, str] | None = None) -> int:
    values = os.environ if environ is None else environ
    try:
        value = int(values.get("RADAR_DAILY_INTAKE_MAX_ARTICLES", DEFAULT_DAILY_LIMIT))
    except ValueError:
        value = DEFAULT_DAILY_LIMIT
    return max(0, min(value, 1000))


def max_age_days(environ: dict[str, str] | None = None) -> int:
    values = os.environ if environ is None else environ
    try:
        value = int(values.get("RADAR_DAILY_INTAKE_MAX_AGE_DAYS", DEFAULT_MAX_AGE_DAYS))
    except ValueError:
        value = DEFAULT_MAX_AGE_DAYS
    return max(1, min(value, 3660))


def catch_up_enabled(environ: dict[str, str] | None = None) -> bool:
    """Inhalen na een herstart en ieder uur. Standaard aan; RADAR_DAILY_INTAKE_CATCHUP=0 zet het uit."""
    values = os.environ if environ is None else environ
    return values.get("RADAR_DAILY_INTAKE_CATCHUP", "1").strip() not in {"0", "false", "nee", "no", "off"}


def auto_enabled(environ: dict[str, str] | None = None) -> bool:
    values = os.environ if environ is None else environ
    return values.get("RADAR_DAILY_INTAKE_AUTO", "1").strip() not in {"0", "false", "nee", "no", "off"}


class DailyIntakeBusy(RuntimeError):
    """Er loopt al een dagelijkse verwerking."""


class DailyIntake:
    def __init__(self, store: Any, article_batches: Any, signal_triage: Any, *,
                 limit: int | None = None, max_age: int | None = None, today: Callable[[], date] | None = None,
                 placement: Any = None, teksten: Callable[..., dict[str, Any]] | None = None, inhoud: Any = None):
        self.store = store
        self.article_batches = article_batches
        self.signal_triage = signal_triage
        self.inhoud = inhoud
        self.placement = placement
        self.teksten = teksten
        self.limit = daily_limit() if limit is None else limit
        self.max_age = max_age_days() if max_age is None else max_age
        self.today = today or _amsterdam_today

    # ------------------------------------------------------------------ selectie
    def pending(self) -> tuple[str | None, list[dict[str, Any]]]:
        """Nieuwe en gewijzigde bronnen binnen scope met tekst en een recente publicatiedatum, nieuwste publicatie eerst."""
        inventory_run_id, items, _ = self._pending_with_skipped()
        return inventory_run_id, items

    def _pending_with_skipped(self) -> tuple[str | None, list[dict[str, Any]], dict[str, int]]:
        stock = self.store.get_source_stock()
        skipped = {"too_old": 0, "no_publication_date": 0, "no_full_text": 0, "repair_exhausted": 0}
        if not stock:
            return None, [], skipped
        cutoff = (self.today() - timedelta(days=self.max_age)).isoformat()
        items = []
        for item in stock.get("items", []):
            published = str(item.get("published_at") or "")[:10]
            # Zonder genoeg tekst geen signaalkaart (text_quality). Tel recente artikelen binnen scope die hierdoor afvallen.
            if item.get("status") == "insufficient_text" and item.get("scope_status") == "in_scope" and published >= cutoff:
                skipped["no_full_text"] += 1
                continue
            if (item.get("status") not in {"new_source", "new_version"} or item.get("scope_status") != "in_scope"
                    or item.get("text_status") == "missing" or item.get("full_text") is False):
                continue
            if not published:
                skipped["no_publication_date"] += 1
            elif published < cutoff:
                skipped["too_old"] += 1
            else:
                items.append(item)
        items.sort(key=lambda item: (str(item.get("published_at") or "")[:10], item.get("received_at") or "", item.get("source_version_id") or ""), reverse=True)
        # Nieuwe bronnen eerst. Een bron met een eerdere, mislukte poging komt daarna: zij krijgt een begrensde
        # herstelpoging (_repair), maar mag nieuwe artikelen niet verdringen.
        ids = [item["source_version_id"] for item in items if item.get("source_version_id")]
        attempted = self.store.signal_card_attempted(ids)
        # Een poging die de provider weigerde (HTTP 402 of 429), heeft niets verwerkt: zo'n bron telt als nieuw en komt de volgende ronde weer aan bod.
        attempted = attempted - self.store.signal_card_rejected(ids)
        # Na de laatste herstelpoging levert een nieuwe ronde dezelfde fout op. Zo'n bron telt niet meer mee.
        exhausted = self.store.signal_card_exhausted(ids)
        skipped["repair_exhausted"] = len(exhausted)
        items = [item for item in items if item.get("source_version_id") not in exhausted]
        items.sort(key=lambda item: item.get("source_version_id") in attempted)
        for item in items:
            item["attempted_before"] = item.get("source_version_id") in attempted
        return stock.get("inventory_run_id"), items, skipped

    def fresh_pending(self) -> list[dict[str, Any]]:
        """Bronnen die wachten en nog nooit een extractiepoging kregen."""
        return [item for item in self.pending()[1] if not item.get("attempted_before")]

    def status(self) -> dict[str, Any]:
        self.store.mark_stale_daily_intake_runs()
        today = self.today()
        used = self.store.daily_intake_used(today)
        _, pending, skipped = self._pending_with_skipped()
        return {
            "status": "ready",
            "procedure_version": PROCEDURE_VERSION,
            "auto": auto_enabled(),
            "limit": self.limit,
            "today": today.isoformat(),
            "used_today": used,
            "remaining_today": max(0, self.limit - used),
            "pending": len(pending),
            "fresh_pending": sum(1 for item in pending if not item.get("attempted_before")),
            "max_age_days": self.max_age,
            "skipped": skipped,
            "running": self.store.daily_intake_running(),
            "triage_configured": getattr(self.signal_triage, "transport", None) is not None,
            "runs": self.store.list_daily_intake_runs(10),
            "progress": self.store.daily_intake_progress(),
            "history": self.history(today),
            "failures": self.failures(),
            "model_calls": 0,
        }

    def failures(self) -> list[dict[str, Any]]:
        """Artikelen zonder signaalkaart binnen de leeftijdsgrens, met foutgroep. Zo is per artikel te zien waarom het afviel."""
        return [{**item, "kind": failure_kind(str(item.get("error") or ""))} for item in self.store.signal_card_failures(self.max_age)]

    def history(self, today: date) -> list[dict[str, Any]]:
        """Innamelog per dag, nieuwste eerst: draaide de radar, hoeveel artikelen kwamen binnen, hoeveel signalen ontstonden.

        Een bron die op één dag in meer runs mislukt, telt één keer. Bronnen die niet aan de beurt kwamen, tellen niet als mislukt."""
        days = [today - timedelta(days=offset) for offset in range(HISTORY_DAYS)]
        raw = self.store.daily_intake_history(days[-1])
        log = {day.isoformat(): {"day": day.isoformat(), "runs": 0, "auto_runs": 0, "last_status": None, "last_run_at": None,
                                 "articles": 0, "articles_in_scope": 0, "signals": 0, "relevant": 0, "failed": 0,
                                 "failure_kinds": {}} for day in days}
        cards: dict[str, set[str]] = {}
        carded_versions: dict[str, set[str]] = {}
        failed: dict[str, dict[str, str]] = {}
        for run in raw["runs"]:
            entry = log.get(run["intake_date"])
            if entry is None:
                continue
            entry["runs"] += 1
            entry["auto_runs"] += run["trigger"] == "auto"
            entry["last_status"], entry["last_run_at"] = run["status"], run["started_at"]
            carded = run["carded"] or []
            cards.setdefault(entry["day"], set()).update(item["signal_card_id"] for item in carded if item.get("signal_card_id"))
            carded_versions.setdefault(entry["day"], set()).update(str(item.get("source_version_id")) for item in carded)
            for item in run["failed"] or []:
                reason = str(item.get("reason") or "")
                if item.get("step") == "kaart" and not reason.startswith(NOT_REACHED_REASON):
                    failed.setdefault(entry["day"], {})[str(item.get("source_version_id"))] = failure_kind(reason)
        states = self.store.triage_state_for_cards(sorted(set().union(*cards.values()))) if cards else {}
        for day, entry in log.items():
            entry.update({"articles": raw["articles"].get(day, {}).get("articles", 0),
                          "articles_in_scope": raw["articles"].get(day, {}).get("in_scope", 0)})
            day_cards = cards.get(day, set())
            entry["signals"] = len(day_cards)
            entry["relevant"] = sum(1 for card in day_cards if (states.get(card) or {}).get("outcome") == "haakt_aan")
            # Een bron die later op de dag alsnog een kaart kreeg, is niet mislukt.
            kinds = [kind for version, kind in failed.get(day, {}).items() if version not in carded_versions.get(day, set())]
            entry["failed"] = len(kinds)
            entry["failure_kinds"] = {kind: kinds.count(kind) for kind in sorted(set(kinds))}
        return list(log.values())

    # ------------------------------------------------------------------ uitvoering
    def run(self, trigger: str = "manual", progress: Callable[..., None] | None = None) -> dict[str, Any]:
        progress = progress or (lambda *args, **kwargs: None)
        self.store.mark_stale_daily_intake_runs()
        if self.store.daily_intake_running():
            raise DailyIntakeBusy("Er loopt al een dagelijkse verwerking. Wacht tot die klaar is.")
        today = self.today()
        used = self.store.daily_intake_used(today)
        remaining = max(0, self.limit - used)
        inventory_run_id, pending, skipped = self._pending_with_skipped()
        selected = [item["source_version_id"] for item in pending[:remaining]]
        limits = {"daily_limit": self.limit, "max_age_days": self.max_age, "used_before": used, "remaining_before": remaining,
                  "pending_before": len(pending), "skipped_before": skipped, "procedure_version": PROCEDURE_VERSION,
                  "order": "nieuwe bronnen eerst, daarna eerder mislukte; binnen elke groep publicatiedatum, nieuwste eerst"}
        run_id = str(uuid4())
        self.store.start_daily_intake_run(run_id, trigger, today, inventory_run_id, limits, selected)
        try:
            uitkomst = self._stappen(run_id, inventory_run_id, selected, len(pending), remaining, progress)
        except Exception as error:
            # Een run die op "running" blijft staan, houdt iedere volgende run tegen tot hij als verlopen geldt.
            self.store.finish_daily_intake_run(run_id, "failed", error=(
                f"{INTERRUPTED_REASON} door een fout ({type(error).__name__}: {str(error)[:300]}). Onverwerkte bronnen komen in de volgende run."))
            raise
        return self.store.finish_daily_intake_run(run_id, **uitkomst)

    def _stappen(self, run_id: str, inventory_run_id: str | None, selected: list[str], wachtend: int, remaining: int, progress) -> dict[str, Any]:
        """Kaart, inhoud, triage, plaatsing en teksten. Geeft de eindstatus en het verslag voor het journaal."""
        status, note = "succeeded", None
        if not selected:
            status = "limit_reached" if wachtend and not remaining else "nothing_new"
            note = (f"Daggrens van {self.limit} bronnen bereikt; {wachtend} bronnen wachten tot morgen."
                    if status == "limit_reached" else "Geen nieuwe bronnen binnen scope.")
            carded, triaged, failed, budget_stop = [], [], [], False
        else:
            carded, failed, budget_stop = self._extract(run_id, inventory_run_id, selected, progress)
        inhoud_failed, inhoud_budget_stop = ([], False) if budget_stop else self._inhoud(carded, progress)
        triaged, triage_failed, triage_note, triage_budget_stop = ([], [], None, False) if inhoud_budget_stop else self._triage(carded, progress)
        failed = failed + inhoud_failed + triage_failed
        budget_stop = budget_stop or inhoud_budget_stop or triage_budget_stop
        placement_note = None if budget_stop else self._place(progress)
        if not (budget_stop or (placement_note or "").startswith("Budget")):
            placement_note = " ".join(part for part in (placement_note, self._teksten(progress)) if part) or None
        if budget_stop or (placement_note or "").startswith("Budget"):
            status = "budget_stop"
        elif selected:
            status = "partial" if failed else "succeeded"
        note = " ".join(part for part in (note, triage_note, placement_note) if part) or None
        return {"status": status, "carded": carded, "triaged": triaged, "failed": failed, "note": note}

    def _extract(self, run_id: str, inventory_run_id: str | None, selected: list[str], progress) -> tuple[list[dict], list[dict], bool]:
        execution = self.store.get_execution_overview()
        size = max(1, min(int((execution.get("settings") or {}).get("batch_size") or 5), 50))
        carded, failed, budget_stop = [], [], False
        run_ids: list[str] = []
        done = 0
        for start in range(0, len(selected), size):
            chunk = selected[start:start + size]
            try:
                batch = self.article_batches.start(str(uuid4()), chunk, {
                    "batch_kind": "daily_intake",
                    "inventory_run_id": inventory_run_id,
                    "selection_basis": f"dagelijkse verwerking {run_id}: nieuwe bronnen binnen scope, gepubliceerd in de laatste {self.max_age} dagen, nieuwste publicatie eerst",
                })
            except StorageBudgetError as error:
                failed.extend({"source_version_id": v, "step": "kaart", "reason": str(error)[:300]} for v in chunk)
                budget_stop = True
                break
            except Exception as error:  # een fout in één batch stopt de rest niet
                failed.extend({"source_version_id": v, "step": "kaart", "reason": str(error)[:300]} for v in chunk)
                continue
            batch = self._repair(batch)
            refused = 0
            for item in batch.get("items", []):
                if item.get("status") == "succeeded" and item.get("run_id"):
                    run_ids.append(str(item["run_id"]))
                    carded.append({"source_version_id": item["source_version_id"], "run_id": str(item["run_id"])})
                else:
                    failed.append({"source_version_id": item.get("source_version_id"), "step": "kaart",
                                   "status": item.get("status"), "reason": (item.get("reason") or "")[:300]})
                    if item.get("status") == "deferred" and "budget" in (item.get("reason") or "").lower():
                        budget_stop = True
                    if refused_by_provider(item.get("reason")):
                        refused += 1
            done += len(chunk)
            progress(done, len(selected), len(failed))
            if budget_stop:
                break
            if refused >= REFUSED_STOP:
                # De provider weigert aanvragen (te druk of tegoed op). Verder gaan levert alleen weigeringen op. De rest wacht tot de volgende ronde en telt niet mee voor de daglimiet.
                failed.extend({"source_version_id": version, "step": "kaart", "reason": NOT_REACHED_REASON + ": de provider weigerde de aanvragen."}
                              for version in selected[start + size:])
                break
        card_ids = self.store.signal_card_ids_for_runs(run_ids)
        for entry in carded:
            entry["signal_card_id"] = card_ids.get(entry["run_id"])
        return carded, failed, budget_stop

    def _repair(self, batch: dict[str, Any]) -> dict[str, Any]:
        """Eén begrensde herstelpoging voor kaarten die mislukten: eerst hercontrole van het opgeslagen antwoord,
        daarna hoogstens het vastgelegde aantal nieuwe modelaanroepen. Zonder deze stap kreeg een eerder mislukte bron
        iedere ronde alleen de oude foutmelding terug en vulde zij de daggrens. Als de provider weigert (HTTP 402 of 429),
        wacht het herstel op de volgende ronde."""
        items = batch.get("items", [])
        if not any(item.get("status") == "error" for item in items) or any(refused_by_provider(item.get("reason")) for item in items):
            return batch
        try:
            return self.article_batches.resume(batch["batch_id"])
        except StorageBudgetError:
            raise
        except Exception:  # het herstel is een extra kans; de oorspronkelijke uitkomst blijft staan
            return batch

    def _inhoud(self, carded: list[dict], progress) -> tuple[list[dict], bool]:
        """Leg de inhoud van iedere nieuwe kaart vast, zodat de triage haar meeleest. Zonder model: overslaan."""
        card_ids = [entry["signal_card_id"] for entry in carded if entry.get("signal_card_id")]
        if not card_ids or getattr(self.inhoud, "transport", None) is None:
            return [], False
        try:
            uitkomst = self.inhoud.vul(card_ids, progress)
        except StorageBudgetError as error:
            return [{"signal_card_id": card_id, "step": "inhoud", "reason": str(error)[:300]} for card_id in card_ids], True
        return [{"signal_card_id": fout["signal_card_id"], "step": "inhoud", "reason": fout["fout"]} for fout in uitkomst["fouten"]], False

    def _triage(self, carded: list[dict], progress) -> tuple[list[dict], list[dict], str | None, bool]:
        if getattr(self.signal_triage, "transport", None) is None:
            return [], [], "Triage overgeslagen: Jev is niet ingesteld op de server.", False
        card_ids = [entry["signal_card_id"] for entry in carded if entry.get("signal_card_id")]
        # Ook oudere kaarten van de laatste 30 dagen, binnen dezelfde daggrens: eerst
        # kaarten zonder triage, daarna kaarten met een modeluitkomst van een oudere
        # triageversie. Een menselijk oordeel blijft staan en wordt niet opnieuw getoetst.
        current = getattr(self.signal_triage, "procedure_version", None)
        try:
            recent = self.store.signal_feed({
                "limit": "200", "basis": "published",
                "date_from": (self.today() - timedelta(days=TRIAGE_BACKLOG_DAYS)).isoformat(),
            }, per_nieuwsfeit=False)["items"]
        except StorageError:
            recent = []
        untriaged = [item for item in recent if item["triage"]["outcome"] == "niet_getrieerd"]
        outdated = [item for item in recent if current and item["triage"].get("source") == "model"
                    and ((item["triage"].get("model") or {}).get("procedure_version") or current) != current]
        for item in untriaged + outdated:
            if item["signal_card_id"] not in card_ids and len(card_ids) < self.limit:
                card_ids.append(item["signal_card_id"])
        triaged, failed = [], []
        for index, card_id in enumerate(card_ids, start=1):
            try:
                run = self.signal_triage.run(card_id)
                triaged.append({"signal_card_id": card_id, "outcome": (run.get("result") or {}).get("outcome"), "reused": bool(run.get("reused"))})
            except StorageBudgetError as error:
                failed.append({"signal_card_id": card_id, "step": "triage", "reason": str(error)[:300]})
                return triaged, failed, None, True
            except Exception as error:
                failed.append({"signal_card_id": card_id, "step": "triage", "reason": str(error)[:300]})
            progress(index, len(card_ids), len(failed))
        return triaged, failed, None, False

    def _teksten(self, progress) -> str | None:
        """Beschrijving en duiding van gevolgde ontwikkelingen bijwerken (ontwikkelingen/teksten.py). Een fout stopt de inname niet."""
        if self.teksten is None:
            return None
        try:
            result = self.teksten(progress)
        except StorageBudgetError:
            return None
        except Exception as error:  # noqa: BLE001 - de inname zelf is geslaagd
            return f"Teksten bijwerken mislukt: {str(error)[:200]}"
        if not result.get("model_calls"):
            return None
        return f"Teksten: {len(result['beschreven'])} beschrijving(en) en {len(result['geduid'])} duiding(en) geschreven."

    def _place(self, progress) -> str | None:
        """Toets nieuwe relevante signalen tegen de te volgen ontwikkelingen. Een fout stopt de inname niet."""
        if self.placement is None or getattr(self.placement, "transport", None) is None:
            return None
        try:
            result = self.placement.daily(progress)
        except StorageBudgetError:
            return "Budget op tijdens de plaatsing; de rest volgt bij de volgende run."
        except Exception as error:  # noqa: BLE001 - de inname zelf is geslaagd
            return f"Plaatsing mislukt: {str(error)[:200]}"
        new = result.get("new") or {}
        parts = [f"Plaatsing: {new.get('checked', 0)} signalen getoetst, {new.get('placed', 0)} onder een ontwikkeling voorgesteld, {new.get('bin', 0)} in de bak."]
        if (result.get("patterns") or {}).get("patterns"):
            parts.append(f"{len(result['patterns']['patterns'])} nieuwe kandidaat-ontwikkeling(en) uit de bak.")
        if new.get("status") == "budget_stop" or (result.get("bin") or {}).get("status") == "budget_stop":
            return "Budget op tijdens de plaatsing. " + " ".join(parts)
        return " ".join(parts)
