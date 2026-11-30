"""De duidingstekst van een ontwikkeling: wat zij betekent in de transitie en voor RVO, in de onderdelen van de duidingskaart
(kaart `beschrijving`, deel `duiding`), als zinnen met verwijzingen.
- Ieder onderdeel noemt in de kaart uit welke blokken van de ontwikkelkaart het put; de invoer zijn al die blokken samen
  (`BLOKKEN`), dezelfde blokken die de briefing leest, zonder periode. De kern bouwt die blokken niet zelf; de dienst krijgt een
  invoerbouwer mee (`briefing_lab.duiding_invoer`). Zo is er één bron voor de duiding en importeert de kern geen briefing-code.
- Eén vastgelegde modelaanroep. Iedere zin noemt refs: signaalnummers of kaartverwijzingen uit de invoer. Een zin zonder bekende
  ref valt weg; een signaalnummer wordt opgeslagen als signaal-id, zodat de ontwikkelkaart er een noot van maakt.
- De uitkomst is een nieuwe versie van de ontwikkeling (veld `duiding`). De briefing kopieert haar; zij schrijft die onderdelen niet.
- Opnieuw schrijven als er geen duiding is, de kaart een nieuwe procedure heeft, of de beschrijving of een Jev-antwoord
  (briefing_jev, bakscore, opgaven_jev, beleid_jev) jonger is dan de duiding.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable
from uuid import uuid4

from .herkomst import door_mens
from ..taalmodel import InputTooLarge, TaalmodelFout, build_frozen, estimated_input_tokens, run_recorded
from .beschrijving import KAART, RUN_TABLE, ZIN_MAX

DUIDING = KAART["duiding"]
DUIDING_PROCEDURE: str = DUIDING["procedure"]
ONDERDELEN = tuple(DUIDING["onderdelen"])
MAX_PER_ONDERDEEL = {o["id"]: int(o["max_zinnen"]) for o in ONDERDELEN}
# De blokken van de ontwikkelkaart die de duiding voedt: alles wat een onderdeel noemt.
BLOKKEN = frozenset(b for o in ONDERDELEN for b in o["blokken"])
_ZIN = {"zin": "één zin in normaal Nederlands, zonder codes", "refs": ["signaalnummers (getal) of kaartverwijzingen (tekst) uit de invoer"]}
DUIDING_SCHEMA = {"schema_version": DUIDING_PROCEDURE, "type": "object", "required": [], **{o["id"]: [_ZIN] for o in ONDERDELEN}}
DUIDING_INSTRUCTIES = " ".join([DUIDING["inleiding"]] + [f"{o['id']} (blokken {', '.join(o['blokken'])}): {o['opdracht']}" for o in ONDERDELEN]
                               + DUIDING["regels"])
# Welke velden van de ontwikkeling de duiding verouderen als zij jonger zijn: de beschrijving en de antwoorden van Jev.
VOEDING = (("beschrijving", "geschreven_op"), ("briefing_jev", "bepaald_op"), ("bakscore", "bepaald_op"), ("opgaven_jev", "bepaald_op"),
           ("beleid_jev", "bepaald_op"))



def _zinnen(items: Any, signalen: dict[str, str], kaart_refs: set[str], *, limiet: int) -> list[dict[str, Any]]:
    uit: list[dict[str, Any]] = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        zin = str(item.get("zin") or "").strip()
        refs = [str(r) for r in (item.get("refs") or [])]
        ids = sorted({signalen[r] for r in refs if r in signalen})
        kaart = sorted({r for r in refs if r in kaart_refs})
        if zin and (ids or kaart):
            uit.append({"zin": zin[:ZIN_MAX], "signaal_ids": ids, "kaart": kaart})
        if len(uit) >= limiet:
            break
    return uit


def normalise_duiding(output: Any, verwijzingen: dict[str, Any]) -> dict[str, Any]:
    """Houd per onderdeel alleen zinnen met een bekende verwijzing. Zonder één zin is het antwoord ongeldig."""
    if not isinstance(output, dict):
        raise TaalmodelFout("De duiding is geen JSON-object.")
    signalen = {str(nr): s["signal_card_id"] for nr, s in (verwijzingen.get("signalen") or {}).items()}
    kaart_refs = set(verwijzingen.get("kaart") or {})
    onderdelen = [{"id": o["id"], "kop": o["kop"], **({"label": o["label"]} if o.get("label") else {}),
                   "zinnen": _zinnen(output.get(o["id"]), signalen, kaart_refs, limiet=MAX_PER_ONDERDEEL[o["id"]])} for o in ONDERDELEN]
    if not any(o["zinnen"] for o in onderdelen):
        raise TaalmodelFout("De duiding heeft geen zin met een bekende verwijzing.")
    return {"onderdelen": onderdelen}


def schrijf_duiding(store: Any, transport: Callable[[dict[str, Any]], Any] | None, profile: dict[str, Any],
                    view: dict[str, Any], model_input: dict[str, Any]) -> dict[str, Any]:
    """Eén vastgelegde modelaanroep. `model_input` is `{"ontwikkeling", "blokken", "verwijzingen"}` van de invoerbouwer.
    Geeft de duiding als inhoud voor een nieuwe versie van de ontwikkeling."""
    if transport is None:
        raise TaalmodelFout("Het taalmodel is niet ingesteld; de duiding kan niet worden geschreven.")
    if not any("inhoud" in b for b in model_input["blokken"]):
        raise TaalmodelFout("Geen duidingsblokken met inhoud; eerst opgaven bepalen en de briefing voorbereiden.")
    frozen = build_frozen(profile, procedure_key=DUIDING_PROCEDURE, instructions=DUIDING_INSTRUCTIES, task=DUIDING["taak"],
                          schema=DUIDING_SCHEMA, model_input=model_input)
    limit = profile.get("max_input_tokens")
    if isinstance(limit, int) and estimated_input_tokens(transport, frozen) > limit:
        raise InputTooLarge(f"De modelinvoer past niet binnen {limit} tokens.")
    run_id = str(uuid4())
    store.start_ai_run(RUN_TABLE, run_id, frozen)
    content, _usage, cost = run_recorded(store, RUN_TABLE, run_id, transport, frozen, lambda parsed: normalise_duiding(parsed, model_input["verwijzingen"]),
                                         stored=lambda inhoud: {"duiding": inhoud})
    return {**content, "herkomst": "ai", "run_id": run_id, "procedure": DUIDING_PROCEDURE, "voeding": voeding(view),
            "geschreven_op": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kosten_eur": str(cost) if cost is not None else None}


def voeding(view: dict[str, Any]) -> dict[str, str | None]:
    """Wanneer de bronnen van de duiding voor het laatst veranderden, per veld. De duiding bewaart dit; een jongere bron maakt haar oud."""
    return {veld: (view.get(veld) or {}).get(tijd) if isinstance(view.get(veld), dict) else None for veld, tijd in VOEDING}


def duiding_nodig(view: dict[str, Any]) -> bool:
    """Wel als er nog geen duiding is, als zij een oudere procedure heeft, of als de beschrijving of een Jev-antwoord
    sindsdien veranderde. Nooit over tekst van een medewerker; nooit zonder beschrijving."""
    if not view.get("beschrijving"):
        return False
    d = view.get("duiding")
    if not d:
        return True
    if door_mens(d):
        return False
    return d.get("procedure") != DUIDING_PROCEDURE or voeding(view) != (d.get("voeding") or {})
