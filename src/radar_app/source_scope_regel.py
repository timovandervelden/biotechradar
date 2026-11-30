"""De regel achter het tweede scope-oordeel bij inname: van het antwoord van Jev naar in scope, twijfel of buiten scope.

Zuivere regels zonder opslag of model. De labels en de redenen komen uit de scopevragen van het domein in de kaartenset.
De aanroep van Jev staat in `source_scope_jev.py`.
"""

from __future__ import annotations

from typing import Any

from .kaart_context import huidige_kaartenset

DEFAULT_THRESHOLDS = {"version": "scope-drempels-v1-voorlopig", "domain": 0.70, "red_share": 0.50}

# Domeinvraag, labels en criteria komen uit de scopevragen van het domein in de kaartenset; de code houdt drempels en regels.
SCOPE = huidige_kaartenset().scopevragen


def domain_labels(scope: dict[str, Any] = SCOPE) -> dict[str, dict[str, str]]:
    return {label["id"]: {"name": label["naam"], "criteria": label["tekst"], "scope": label["scope"]} for label in scope["domein_vraag"]["labels"]}


DOMAIN_LABELS = domain_labels()
IN_SCOPE_LABEL = next(label for label, item in DOMAIN_LABELS.items() if item["scope"] == "in_scope")
RED_LABEL = next((label["id"] for label in SCOPE["domein_vraag"]["labels"] if label.get("rood")), None)
DOMAIN_LABEL_IDS = tuple(DOMAIN_LABELS)
SCOPE_STATUSES = ("in_scope", "borderline", "out_of_scope")


def decide(answer: dict[str, Any], thresholds: dict[str, Any] | None = None) -> dict[str, Any]:
    """Bepaal de scope in code. Twijfel wordt 'borderline', nooit stil in- of uitgesloten."""
    limits = thresholds or DEFAULT_THRESHOLDS
    domain_at, red_at = float(limits["domain"]), float(limits["red_share"])
    label = answer["domain_label"]
    probability = answer.get("domain_probability")
    red = answer.get("red_share")
    if probability is None:
        status, reason = "borderline", "Jev gaf geen kans bij de gekozen domeinkeuze."
    elif label == IN_SCOPE_LABEL and red is not None and red >= red_at:
        status, reason = "borderline", SCOPE["redenen"]["ook_rood"]
    elif label == IN_SCOPE_LABEL and probability >= domain_at:
        status, reason = "in_scope", SCOPE["redenen"]["in_scope"]
    elif DOMAIN_LABELS[label]["scope"] == "out_of_scope" and probability >= domain_at:
        status, reason = "out_of_scope", f"Buiten het domein: {DOMAIN_LABELS[label]['name'].lower()}."
    else:
        status, reason = "borderline", "De kans ligt onder de drempel of de informatie is onvoldoende."
    nl = answer.get("nl_relevance")
    return {
        "scope_status": status,
        "reason": reason,
        **answer,
        "domain_name": DOMAIN_LABELS[label]["name"],
        "nl_relevant": None if nl is None else nl >= 0.5,
        "thresholds": {"version": limits.get("version"), "domain": domain_at, "red_share": red_at},
        "label": "Modeloordeel van Jev in schaduwmodus. De actieve scope blijft de V3-regel.",
    }


def v3_scope(raw_status: str | None) -> str:
    """Breng de V3-status terug tot in, twijfel of buiten."""
    if raw_status == "in_scope":
        return "in_scope"
    if raw_status == "out_of_scope":
        return "out_of_scope"
    if raw_status in {"borderline", "needs_enrichment"}:
        return "borderline"
    return "unknown"


def combined_scope(v3_status: str | None, jev: dict[str, Any] | None) -> str:
    """Route B uit de analyse: V3 blijft leidend, Jev beslist twijfel en haalt rood uit in_scope."""
    rule = v3_scope(v3_status)
    if not jev:
        return rule
    if rule == "in_scope":
        red = jev.get("red_share")
        if jev.get("domain_label") == RED_LABEL:
            return jev.get("scope_status") or "borderline"
        if red is not None and red >= DEFAULT_THRESHOLDS["red_share"]:
            return "borderline"
        return "in_scope"
    if rule in {"borderline", "unknown"}:
        return jev.get("scope_status") or rule
    return rule


def label_scope(domain_label: str) -> str:
    return DOMAIN_LABELS[domain_label]["scope"]


def evaluate(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Vergelijk V3-regel, Jev en route B met menselijke labels.

    Iedere entry heeft `label` (domeinlabel), `v3_status` en optioneel `jev` (beslist resultaat).
    """
    methods = {"v3_regel": [], "jev": [], "route_b": []}
    for entry in entries:
        if entry.get("label") not in DOMAIN_LABEL_IDS:
            continue
        expected = label_scope(entry["label"])
        methods["v3_regel"].append((entry, expected, v3_scope(entry.get("v3_status"))))
        if entry.get("jev"):
            methods["jev"].append((entry, expected, entry["jev"].get("scope_status")))
            methods["route_b"].append((entry, expected, combined_scope(entry.get("v3_status"), entry["jev"])))

    def summary(rows: list[tuple[dict[str, Any], str, str]]) -> dict[str, Any]:
        confusion = {e: {p: 0 for p in (*SCOPE_STATUSES, "unknown")} for e in SCOPE_STATUSES}
        red_admitted = green_missed = agree = borderline = 0
        for entry, expected, predicted in rows:
            confusion[expected][predicted if predicted in confusion[expected] else "unknown"] += 1
            agree += expected == predicted
            borderline += predicted == "borderline"
            if entry["label"] == RED_LABEL and predicted == "in_scope":
                red_admitted += 1
            if entry["label"] == IN_SCOPE_LABEL and predicted == "out_of_scope":
                green_missed += 1
        n = len(rows)
        return {
            "articles": n,
            "agreement": round(agree / n, 3) if n else None,
            "red_admitted": red_admitted,
            "green_missed": green_missed,
            "borderline": borderline,
            "confusion": confusion,
        }

    labelled = [e for e in entries if e.get("label") in DOMAIN_LABEL_IDS]
    return {
        "labelled_articles": len(labelled),
        "with_jev": sum(1 for e in labelled if e.get("jev")),
        "methods": {name: summary(rows) for name, rows in methods.items()},
        "note": (
            "Vergelijking op de gelabelde artikelen. Rood binnen = rood label maar in_scope. "
            "Groen gemist = groen/wit label maar out_of_scope. Twijfel vraagt menselijke beoordeling. "
            "Een kleine set geeft geen algemene foutkans."
        ),
    }
