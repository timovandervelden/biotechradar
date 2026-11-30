"""Routes van de pagina Signalen: de signalenlijst, de signaalkaart en haar extractie, de triage met Jev en de beoordeling door een mens.

Beheer start hier de triage en de inhoud over een periode.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import unquote

from .http_routes import Router
from .inhoud_op_kaart import met_feitenblad
from .taalmodel import TaalmodelFout
from .signal_triage import TRIAGE_PROCEDURE_VERSION, SignalTriageError, evaluate_trial, propose_trial_cards
from .triage_regel import (DEFAULT_THRESHOLDS, GEEN_INNOVATIE, INNOVATIES, INNOVATIETYPEN, NIEUWE_INNOVATIE, OPGAVE_CATALOG, OPGAVEFILTER,
                           TRIAGE_CATALOG, TRIAGE_CATALOG_VERSION, TRIAGE_VRAGEN)
from .routes_invoer import require_empty, single_filters


# Hoogstens zoveel kaarten per triagebatch over een periode (een jaar is circa 500 tot 1.000 kaarten).
TRIAGE_PERIOD_MAX = 2000


def registreer(router: Router, app: Any) -> None:
    store = lambda: app.store  # noqa: E731 - tests vervangen de opslag na het maken van de server
    get, post = router.get, router.post

    @get("/api/research/signal-triage/catalog")
    def _(r):
        r.send(200, {"status": "ready", "catalog_version": TRIAGE_CATALOG_VERSION, "catalog": TRIAGE_CATALOG,
                     "opgaven": [{"id": o["id"], "name": o["name"]} for o in OPGAVE_CATALOG], "opgavefilter": OPGAVEFILTER,
                     "soort": [{"id": o["id"], "naam": o["naam"]} for o in TRIAGE_VRAGEN["soortvraag"]["opties"]],
                     "innovatietypen": [{"id": t["id"], "naam": t["naam"]} for t in INNOVATIETYPEN],
                     "innovaties": [{"id": i["id"], "naam": i["naam"], "type": i["type"]} for i in INNOVATIES],
                     "innovatie_keuzes": {k: TRIAGE_VRAGEN["innovatievraag"]["naam"][k]["tekst"] for k in (NIEUWE_INNOVATIE, GEEN_INNOVATIE)},
                     "thresholds": DEFAULT_THRESHOLDS, "configured": app.signal_triage.transport is not None, "model_calls": 0})

    get("/api/research/signal-triage/trials")(lambda r: r.send(200, {"status": "ready", "trials": store().list_triage_trials(), "model_calls": 0}))

    @get("/api/research/signal-triage/trials/{rest*}")
    def _(r):
        parts = r.params["rest"].split("/")
        if len(parts) == 2 and parts[1] == "evaluation":
            entries = store().triage_trial_entries_for_evaluation(unquote(parts[0]))
            r.send(200, {"status": "ready", **evaluate_trial(entries), "model_calls": 0}, cache_control="no-store")
            return
        r.found(store().get_triage_trial(unquote(parts[0])), "Proef niet gevonden.",
                lambda trial: {"status": "ready", **trial, "model_calls": 0}, cache_control="no-store")

    @get("/api/research/inspections/{rest*}")
    def _(r):
        parts = r.params["rest"].split("/", 1)
        if len(parts) != 2 or not all(parts):
            raise ValueError("Een inspectie verwacht soort en object-ID.")
        subject_type, subject_id = unquote(parts[0]), unquote(parts[1])
        record = (store().get_signal_card_run_inspection(subject_id) if subject_type == "signal_card_run"
                  else store().get_review_inspection(subject_type, subject_id))
        r.found(record, "Het te inspecteren object is niet gevonden.")

    get("/api/research/reviews")(lambda r: r.send(200, {"status": "ready", "reviews": store().list_reviews(r.one("subject_type"), r.one("subject_id"))}))

    @get("/api/research/signal-cards")
    def _(r):
        filters = single_filters(r, {"limit"}, "Gebruik alleen de optionele limiet voor signaalkaarten.")
        cards = store().list_signal_cards(int(filters.get("limit", [50])[0]))
        ids = [(c.get("card") or {}).get("signal_card_id") for c in cards if (c.get("card") or {}).get("signal_card_id")]
        states = store().triage_state_for_cards(ids)
        relevance = {"haakt_aan": "relevant", "geen_aansluiting_aangetoond": "not_relevant", "onvoldoende_informatie": "insufficient"}
        for item in cards:
            state = states.get((item.get("card") or {}).get("signal_card_id"))
            item["triage"] = state
            item["relevance_status"] = relevance.get((state or {}).get("outcome"), "unknown")
        r.send(200, {"status": "ready", "cards": cards, "count": len(cards), "model_calls": 0}, cache_control="no-store")

    @get("/api/research/signal-feed")
    def _(r):
        filters = single_filters(r, {"date_from", "date_to", "basis", "outcome", "opgave", "mechanisme", "source", "topic", "region", "q",
                                      "sort", "signal_card_id", "limit", "offset"}, "Onbekend of dubbel filter voor de signalenlijst.")
        r.send(200, store().signal_feed({key: values[0] for key, values in filters.items()}), cache_control="no-store")

    get("/api/research/signal-card-runs/{run_id*}")(
        lambda r: r.found(store().get_signal_card_run(r.arg("run_id")), "Extractierun niet gevonden.",
                          lambda record: {"status": "ready", **record, "card": met_feitenblad(record["card"]), "current_input": met_feitenblad(record["current_input"])}))

    @post("/api/research/signals/{signal_id*}/triage")
    def _(r):
        if set(r.payload) - {"trial_id", "force"}:
            raise ValueError("Stuur optioneel trial_id en force.")
        r.send(200, app.signal_triage.run(r.arg("signal_id"), trial_id=r.payload.get("trial_id"), force=bool(r.payload.get("force"))))

    def _triage_card_ids(payload: dict) -> list[str]:
        if payload.get("trial_id"):
            trial = store().get_triage_trial(str(payload["trial_id"]))
            if trial is None:
                raise ValueError("Proef niet gevonden.")
            return [e["signal_card_id"] for e in trial["entries"]]
        if isinstance(payload.get("card_ids"), list):
            return [str(c) for c in payload["card_ids"]][:500]
        if payload.get("since"):
            # Alle kaarten vanaf deze publicatiedatum, niet alleen de nieuwste 100.
            ids = store().signal_card_ids_since(date.fromisoformat(str(payload["since"])))[:TRIAGE_PERIOD_MAX]
        else:
            ids = [i for i in ((c.get("card") or {}).get("signal_card_id") for c in store().list_signal_cards(100)) if i]
        if payload.get("scope", "untriaged") == "untriaged":
            # Niet getrieerd: geen run, of een run met andere vragen dan de huidige procedure.
            states = store().triage_state_for_cards(ids)
            ids = [i for i in ids if (states.get(i, {}).get("model") or {}).get("procedure_version") != TRIAGE_PROCEDURE_VERSION]
        return ids

    @post("/api/research/signal-triage/batch")
    def _(r):
        payload = r.payload
        if set(payload) - {"card_ids", "scope", "trial_id", "force", "since"}:
            raise ValueError("Stuur card_ids, scope of since, en optioneel trial_id en force.")
        card_ids = _triage_card_ids(payload)
        if app.signal_triage.transport is None:
            raise SignalTriageError("Jev is niet geconfigureerd: OPENROUTER_API_KEY ontbreekt op de server.")
        trial_id, force = payload.get("trial_id"), bool(payload.get("force"))
        r.send(202, {**app.start_job("signal-triage", lambda progress: app.run_triage_batch(card_ids, trial_id, force, progress)), "cards": len(card_ids)})

    @post("/api/research/signal-triage/recompute")
    def _(r):
        """Herbereken de uitkomst met de huidige regel en drempels uit opgeslagen Jev-kansen. Geen modelaanroep."""
        payload = r.payload
        if set(payload) - {"since", "trial_id", "card_ids"}:
            raise ValueError("Stuur optioneel since, trial_id of card_ids.")
        card_ids = _triage_card_ids({**payload, "scope": "all"})
        states = store().triage_state_for_cards(card_ids)
        card_ids = [i for i in card_ids if states.get(i, {}).get("model")]
        r.send(202, {**app.start_job("signal-triage-recompute",
                                     lambda progress: app.run_triage_batch(card_ids, payload.get("trial_id"), False, progress, allow_model=False)),
                     "cards": len(card_ids)})

    post("/api/research/signal-triage/labels")(lambda r: r.send(201, store().save_triage_label(r.payload)))

    @post("/api/research/signal-triage/trials")
    def _(r):
        if set(r.payload) - {"name", "size", "since"}:
            raise ValueError("Stuur optioneel name, size en since.")
        size = int(r.payload.get("size", 20))
        if not 5 <= size <= 50:
            raise ValueError("Kies een proef van 5 tot 50 kaarten.")
        since = date.fromisoformat(str(r.payload["since"])) if r.payload.get("since") else None
        cards = store().trial_candidates_since(since) if since else store().list_signal_cards(100)
        proposal = propose_trial_cards(cards, size)
        name = str(r.payload.get("name") or f"Jev-proef {date.today().isoformat()}{f' vanaf {since.isoformat()}' if since else ''}")
        r.send(201, store().create_triage_trial(name, proposal))

    @post("/api/research/signaal-inhoud/batch")
    def _(r):
        """Leg de inhoud vast voor de signalen vanaf `since` (publicatiedatum); optioneel daarna de triage opnieuw met Jev."""
        payload = r.payload
        if set(payload) - {"since", "scope", "opnieuw_triage"} or not payload.get("since"):
            raise ValueError("Stuur since, en optioneel scope (zonder_inhoud of alle) en opnieuw_triage.")
        ids = store().signal_card_ids_since(date.fromisoformat(str(payload["since"])))[:TRIAGE_PERIOD_MAX]
        if payload.get("scope", "zonder_inhoud") == "zonder_inhoud":
            ids = app.inhoud.zonder_inhoud(ids)
        if app.inhoud.transport is None:
            raise TaalmodelFout("Het taalmodel is niet ingesteld; de inhoud kan niet worden vastgelegd.")

        def draai(progress):
            uitkomst = app.inhoud.vul(ids, progress)
            if payload.get("opnieuw_triage") and uitkomst["gelukt"]:
                uitkomst["triage"] = app.run_triage_batch(uitkomst["gelukt"], None, True, progress)
            return uitkomst
        r.send(202, {**app.start_job("signaal-inhoud", draai), "cards": len(ids)})

    @post("/api/research/reviews")
    def _(r):
        payload = r.payload
        allowed = {"subject_type", "subject_id", "subject_version_id", "expected_revision", "decision", "correction", "missing_information"}
        if set(payload) - allowed or not {"subject_type", "subject_id", "subject_version_id", "decision"}.issubset(payload):
            raise ValueError("Stuur subject_type, subject_id, subject_version_id en decision.")
        r.send(201, store().save_review(
            str(payload["subject_type"]), str(payload["subject_id"]), str(payload["subject_version_id"]),
            payload.get("expected_revision", 0), str(payload["decision"]), payload.get("correction"), payload.get("missing_information"),
        ))

    @post("/api/research/signal-card-runs/{run_id*}/retry")
    def _(r):
        require_empty(r.payload, "Een technische herstelpoging gebruikt geen nieuwe inhoud.")
        r.send(201, app.signal_extractor.retry(r.arg("run_id")))

    @post("/api/research/signal-card-runs")
    def _(r):
        if set(r.payload) != {"source_version_id"}:
            raise ValueError("Start een extractie met precies één vastgelegde source_version_id.")
        r.send(201, app.signal_extractor.start(str(r.payload["source_version_id"])))
