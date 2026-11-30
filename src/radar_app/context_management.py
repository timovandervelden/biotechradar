"""Domeinregels voor versieerbaar contextbeheer.

Deze module bevat geen modelaanroep. Context is beheerde kennis en blijft
zichtbaar gescheiden van bronkaarten, events en instrumenthypotheses.
"""

from __future__ import annotations

from typing import Any


CONTEXT_TYPES = ("transition", "bottleneck", "instrument")
QUESTION_SLOTS = (1, 2, 3)
ACTIVE_QUESTION_SLOTS = {
    "transition": (1, 2, 3),
    "bottleneck": (1, 2),
    "instrument": (1, 2, 3),
}
DEFAULT_CONTEXT_QUESTIONS = {
    "transition": {
        1: "Aan welk doel van de voedseltransitie kan dit signaal bijdragen?",
        2: "Hoe kan de beschreven toepassing bijdragen aan het onderzochte transitiedoel?",
        3: "Wat kan de mogelijke bijdrage aan de voedseltransitie beperken?",
    },
    "bottleneck": {
        1: "Welk knelpunt blijkt uit dit signaal?",
        2: "Welke partijen ondervinden het beschreven knelpunt?",
    },
    "instrument": {
        1: "Welke instrumenten ondersteunen de beschreven activiteit mogelijk?",
        2: "Welke voorwaarden gelden voor de geselecteerde instrumenten?",
        3: "Welke informatie ontbreekt om de mogelijke aansluiting te beoordelen?",
    },
}
CONTEXT_LABELS = {
    "transition": "Transitie",
    "bottleneck": "Knelpunten",
    "instrument": "Instrumenten",
}
CONTEXT_EDITABLE_INSTRUCTIONS = (
    "Onderzoek de gekozen contextsoort binnen de bevroren bron- en contextversies. Houd bronfeit, afgeleide relatie, "
    "AI-hypothese, onbekenden, gaten en tegenbewijs afzonderlijk zichtbaar. Gebruik alleen informatie uit de invoer. "
    "Bij instrumentduiding beschrijft een beleidsdoel, oproep, fondsverzoek of wens om productie te stimuleren op "
    "zichzelf geen concrete activiteit van een bedrijf of project. Verbind bron en instrumentkaart alleen als een "
    "exacte bronpassage de activiteit of tussenstap van een actor noemt en de kaart die activiteit beschrijft. Vul een "
    "ontbrekende activiteit niet in met een veronderstelde R&D, pilot of project. Ontbreekt concrete bronactiviteit, "
    "geef results als lege lijst en maak geen mogelijke relatie. Bij een genoemde activiteit met een ontbrekende "
    "schakel benoem je die schakel als onbekend of gat en laat je bewijs ervoor ontbreken. Gebruik alleen de "
    "geselecteerde kaart en bronpassages."
)
CONTEXT_STATUS = ("available", "preliminary", "outdated", "missing")
QUESTION_PLACEHOLDER = "Nog in te vullen"


CONTEXT_PROCEDURE_CONTRACT = {
    "procedure_key": "context-research",
    "label": "Handmatig contextonderzoek",
    "fixed_instructions": (
        "Schrijf kort en in normaal Nederlands. Context is geen eventbewijs, bronclaim of instrumentfit. Gebruik alleen de "
        "bevroren bron- en contextversies, houd UNKNOWN, gaten en tegenbewijs zichtbaar "
        "en geef geen RVO-, beleids- of subsidieadvies. Houd bronverwijzingen gescheiden: evidence_refs bevat alleen "
        "ID's uit subject.passages; context_refs bevat alleen passage-ID's uit context.cards[].passages of de exacte "
        "version_id van een geselecteerde kaart. Gebruik nooit een instrument-ID, canonieke kaart-ID of kaarttitel "
        "als passageverwijzing."
    ),
    "schema_version": "context-research-v1",
    "schema": {
        "type": "object",
        "required": ["status", "evidence_refs", "context_refs", "unknowns", "gaps", "counterevidence"],
        "task_profiles": {
            "bottleneck": {
                "id": "context-bottleneck-profile-v3",
                "max_input_tokens": 10000,
                "text": (
                    "Koppel hoogstens drie mogelijke knelpunten aan de gekozen kaart en exacte bronpassages. "
                    "Benoem actor, belemmerde activiteit, mechanisme en richting alleen bij bewijs. Houd "
                    "bronclaim, afgeleide relatie, UNKNOWN, gaten en tegenbewijs apart. Gebruik geen andere "
                    "kennis of contextsoort. Zet bronpassages alleen in evidence_refs en knelpuntkaartpassages "
                    "alleen in context_refs. Gebruik de exacte ID's die bij passages staan."
                ),
            },
            "instrument": {
                "id": "context-instrument-profile-v3",
                "max_input_tokens": 16000,
                "text": (
                    "Gebruik alleen de gekozen kaart, bronpassages en geselecteerde instrumentkaarten. Geef "
                    "hoogstens drie relaties. Koppel een activiteit of tussenstap aan doel en bestaande "
                    "instrument-ID; onderwerpsovereenkomst volstaat niet. Verwijs naar kaartpassages. Houd "
                    "bronfeit, hypothese, voorwaarden, tegenbewijs, gaten en UNKNOWN apart. NGF is alleen "
                    "projectcontext, geen aanvraagloket. Beantwoord gewone vragen alleen uit de gekozen "
                    "kaarten; meld ontbrekende informatie. Zet bronpassages alleen in evidence_refs en "
                    "instrumentkaartpassages alleen in context_refs. Gebruik exacte passage-ID's; gebruik geen "
                    "instrument-ID of kaarttitel als passageverwijzing. Geen geschiktheids-, subsidie- of RVO-advies."
                ),
            },
            "transition": {
                "id": "context-transition-profile-v3",
                "max_input_tokens": 14000,
                "text": (
                    "Verbind de gekozen kaart en exacte bronpassages met de geselecteerde transitiekaart. "
                    "Beschrijf hoogstens drie relaties en behoud de identiteit van ieder ontwerpprincipe "
                    "en de biotechvraag. Koppel waarneming, actor of toepassing via een benoemd mechanisme "
                    "aan doel of opgave. Houd voorwaarden, richting, tegenbewijs, gaten en UNKNOWN apart. "
                    "Een aankondiging bewijst geen realisatie of transitie-impact. Beantwoord gewone vragen "
                    "alleen uit de gekozen kaart; meld ontbrekende informatie. Zet bronpassages alleen in "
                    "evidence_refs en transitiekaartpassages alleen in context_refs. Gebruik exacte passage-ID's."
                ),
            },
        },
        "properties": {
            "status": {"enum": ["source_bound_answer", "hypothesis", "insufficient_context", "no_supported_link"]},
            "evidence_refs": {"type": "array"},
            "context_refs": {"type": "array"},
            "unknowns": {"type": "array"},
            "gaps": {"type": "array"},
            "counterevidence": {"type": "array"},
        },
    },
    "allowed_tools": [],
    "evidence_validation": {
        "exact_source_passages_required": True,
        "context_version_ids_must_exist": True,
        "unknowns_gaps_and_counterevidence_visible": True,
        "instrument_fit_or_policy_advice_forbidden": True,
    },
    "model_profile": {"source": "runtime configuration", "secrets_excluded": True},
    "budget": {"budget_key": "first-model-trial", "limit_eur": "5.000000", "shared": True},
    "batch_size": 1,
    "max_retries": 1,
}
CONTEXT_TASK_PROFILES = CONTEXT_PROCEDURE_CONTRACT["schema"]["task_profiles"]


def question_id(context_type: str, slot_number: int) -> str:
    validate_context_type(context_type)
    if slot_number not in QUESTION_SLOTS:
        raise ValueError("Een contextsoort heeft precies vraagplaats 1, 2 en 3.")
    return f"{context_type}-question-{slot_number}"


def validate_context_type(context_type: Any) -> str:
    if not isinstance(context_type, str) or context_type not in CONTEXT_TYPES:
        raise ValueError("Contextsoort moet transitie, knelpunt of instrument zijn.")
    return context_type


def context_question_status(text: Any) -> str:
    if not isinstance(text, str) or not text.strip() or text.strip().casefold() == QUESTION_PLACEHOLDER.casefold():
        return "not_filled"
    return "available"


def context_question_default(context_type: str, slot_number: int) -> tuple[str, bool]:
    validate_context_type(context_type)
    if slot_number not in QUESTION_SLOTS:
        raise ValueError("Een contextsoort heeft precies vraagplaats 1, 2 en 3.")
    text = DEFAULT_CONTEXT_QUESTIONS.get(context_type, {}).get(slot_number, QUESTION_PLACEHOLDER)
    return text, slot_number in ACTIVE_QUESTION_SLOTS[context_type]


def context_type_label(context_type: str) -> str:
    return CONTEXT_LABELS[validate_context_type(context_type)]
