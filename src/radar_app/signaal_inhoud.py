"""De inhoud van een signaal: een lopende samenvatting van het hele artikel en de inhoudsvelden, met bewijs per alinea.

De extractie legt vooral gebeurtenissen vast. Deze stap vraagt het extractiemodel om de inhoud van het artikel: een
lopende samenvatting, de innovatie, probleem en waarde volgens de bron, de soort partij, de innovatiefase, wat de partij
nodig heeft, samenwerking, de volgende stap en genoemde instrumenten. Opdracht, velden, keuzelijsten en ruisregels staan
in de kaart `inhoud`; keuzelijsten die al in een andere kaart staan, komen daar vandaan.

- Het artikel komt uit de bewaarde passages van de signaalkaart. De code knipt het in alinea's: eerst op lege regels,
  dan vóór een kop, dan op een zinsgrens. Iedere alinea is een letterlijk stuk van de bewaarde tekst. Alinea's die op
  websiteruis lijken (menu, cookies, nieuwsbrief), gaan niet mee.
- Iedere waarde noemt de alinea's waarop zij steunt. Een waarde zonder bekende alinea of met een onbekende keuze valt weg.
- De opgeslagen signaalkaart verandert niet. De run staat in `signal_inhoud_runs`; `inhoud_op_kaart.met_inhoud` zet de
  nieuwste uitkomst op de kaart voor iedere lezer.
- De dagelijkse verwerking draait deze stap na de extractie en vóór de triage. Beheer kan haar draaien over een periode.
"""

from __future__ import annotations

import re
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import copy_context
from decimal import Decimal
from itertools import islice
from typing import Any, Callable
from uuid import uuid4

import yaml

from .kaart_context import huidige_kaartenset
from .kaartenset import pad
from .ontwikkelingen.kern import kaart as transitiekaart
from .taalmodel import InputTooLarge, TaalmodelFout, build_frozen, estimated_input_tokens, resolve_profile, run_recorded

KAART = yaml.safe_load(pad("inhoud").read_text(encoding="utf-8"))
PROCEDURE: str = KAART["procedure"]
VELDEN: tuple[dict[str, Any], ...] = tuple(KAART["velden"])
RUIS: dict[str, Any] = KAART["ruis"]
RUN_TABLE = "signal_inhoud_runs"
GELIJKTIJDIG = 6  # modelaanroepen tegelijk; de provider verwerkt ze parallel
FOUTEN_OP_RIJ = 10
ANDERS = "anders"
TEKST_MAX = 600
ZIN_MAX = 400
LIJST_MAX = 8
_KOP = re.compile(r"(?=\s#{1,6}\s)")
_ZINSGRENS = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][”\"’']))\s+")
_LINK = re.compile(r'!?\[[^\]]*\]\([^)\s]*(?:\s+"[^"]*")?\)?')


def _heeft_kenmerk(tekst: str) -> bool:
    klein = tekst.lower()
    return any(kenmerk in klein for kenmerk in RUIS["kenmerken"])


def _vooral_links(tekst: str) -> bool:
    if len(tekst) < int(RUIS["min_tekens_voor_linkaandeel"]):
        return False
    return sum(len(m) for m in _LINK.findall(tekst)) / len(tekst) > float(RUIS["max_linkaandeel"])


def is_ruis(tekst: str) -> bool:
    """Lijkt deze alinea op websiteruis: een kenmerk uit de kaart, of vooral links?"""
    return _heeft_kenmerk(tekst) or _vooral_links(tekst)


def alineas(tekst: str, max_tekens: int = int(KAART["alinea_max_tekens"])) -> tuple[list[dict[str, str]], int]:
    """Knip het artikel in alinea's en laat ruis weg. Ieder stuk is letterlijk. Geeft de alinea's en het aantal weggelaten."""
    stukken: list[str] = []
    for blok in re.split(r"\n\s*\n", tekst):
        for deel in _KOP.split(blok):
            stukken.extend(_op_zinsgrens(deel, max_tekens))
    stukken = [s.strip() for s in stukken if s.strip()]
    artikel = [schoon for s in stukken if (schoon := _zonder_ruis(s))]
    return [{"id": f"a{nummer}", "tekst": stuk} for nummer, stuk in enumerate(artikel, 1)], len(stukken) - len(artikel)


def _zonder_ruis(alinea: str) -> str:
    """De alinea zonder ruis. Een kenmerk uit de kaart maakt de hele alinea ruis. Begint een alinea met artikeltekst
    en eindigt zij in een lijst met links, dan blijft het begin."""
    if _heeft_kenmerk(alinea):
        return ""
    if not _vooral_links(alinea):
        return alinea
    einde = 0
    for grens in _ZINSGRENS.finditer(alinea):
        if _vooral_links(alinea[:grens.start()]):
            break
        einde = grens.start()
    return alinea[:einde]


def _op_zinsgrens(deel: str, max_tekens: int) -> list[str]:
    stukken, huidig = [], ""
    for zin in _ZINSGRENS.split(deel):
        if huidig and len(huidig) + 1 + len(zin) > max_tekens:
            stukken.append(huidig)
            huidig = zin
        else:
            huidig = f"{huidig} {zin}" if huidig else zin
    return [*stukken, huidig] if huidig else stukken


def artikeltekst(card: dict[str, Any]) -> str:
    return "\n\n".join(p["text"] for p in card.get("passages") or [] if isinstance(p, dict) and isinstance(p.get("text"), str))


def keuzelijsten() -> dict[str, dict[str, str]]:
    """De keuzelijsten per naam, uit de kaarten."""
    index = huidige_kaartenset().instrumentindex
    instrumenten = {i["id"]: i["kort"] for i in index.get("instrumenten") or []}
    instrumenten |= {b["naam"]: b["naam"] for b in index.get("buiten_kaart") or []}
    return {
        "partijsoorten": dict(KAART["partijsoorten"]),
        "innovatiefasen": {fase: fase for fase in index["innovatiefase_naar_instrument"]},
        "knelpuntsoorten": {s["id"]: s["naam"] for s in transitiekaart()["knelpuntsoorten"].values()},
        "instrumenten": {**instrumenten, ANDERS: "Niet in de lijst: gebruik de naam uit het artikel."},
    }


_VORM = {
    "zinnen": [{"zin": "één zin", "bewijs": ["a1"]}],
    "tekst": {"tekst": "tekst of null", "bewijs": ["a1"]},
    "keuze": {"keuze": "één id uit de keuzelijst of null", "bewijs": ["a1"]},
    "lijst": [{"tekst": "korte tekst", "bewijs": ["a1"]}],
}


def schema() -> dict[str, Any]:
    def vorm(veld: dict[str, Any]) -> Any:
        if veld["soort"] == "lijst" and veld.get("keuze"):
            return [{"tekst": "korte tekst", "keuze": f"één id uit {veld['keuze']}", "bewijs": ["a1"]}]
        if veld["soort"] == "keuze":
            return {"keuze": f"één id uit {veld['keuze']} of null", "bewijs": ["a1"]}
        return _VORM[veld["soort"]]
    return {"schema_version": PROCEDURE, "type": "object", "required": [VELDEN[0]["id"]],
            **{veld["id"]: vorm(veld) for veld in VELDEN}, "niet_genoemd": ["veldnaam"]}


INSTRUCTIES = " ".join([KAART["inleiding"], *(f"{veld['id']}: {veld['opdracht']}" for veld in VELDEN), *KAART["regels"]])


def _bewijs(item: dict[str, Any], bekend: set[str]) -> list[str]:
    return sorted({str(i) for i in item.get("bewijs") or [] if str(i) in bekend}, key=lambda i: int(i[1:]))


def normaliseer(output: Any, bekend: set[str], lijsten: dict[str, dict[str, str]]) -> dict[str, Any]:
    """Houd per veld alleen waarden met bewijs uit een bekende alinea en een bekende keuze."""
    if not isinstance(output, dict):
        raise TaalmodelFout("Het model gaf geen inhoud terug.")
    uit: dict[str, Any] = {}
    for veld in VELDEN:
        ruw, opties = output.get(veld["id"]), lijsten.get(veld.get("keuze") or "", {})
        if veld["soort"] == "zinnen":
            items = [i for i in ruw if isinstance(i, dict)] if isinstance(ruw, list) else []
            uit[veld["id"]] = [{"zin": str(i.get("zin") or "").strip()[:ZIN_MAX], "bewijs": b} for i in items
                               if str(i.get("zin") or "").strip() and (b := _bewijs(i, bekend))][:int(veld["max_zinnen"])]
        elif veld["soort"] == "lijst":
            items = [i for i in ruw if isinstance(i, dict)] if isinstance(ruw, list) else []
            uit[veld["id"]] = [{"tekst": str(i.get("tekst") or "").strip()[:ZIN_MAX], "bewijs": b, **({"keuze": i.get("keuze")} if opties else {})}
                               for i in items if str(i.get("tekst") or "").strip() and (b := _bewijs(i, bekend))
                               and (not opties or i.get("keuze") in opties)][:LIJST_MAX]
        else:
            item, sleutel = (ruw if isinstance(ruw, dict) else {}), ("keuze" if veld["soort"] == "keuze" else "tekst")
            waarde, bewijs = item.get(sleutel), _bewijs(item, bekend)
            geldig = isinstance(waarde, str) and waarde.strip() and bewijs and (sleutel == "tekst" or waarde in opties)
            uit[veld["id"]] = {sleutel: waarde.strip()[:TEKST_MAX], "bewijs": bewijs} if geldig else None
    if len(uit[VELDEN[0]["id"]]) < int(VELDEN[0]["min_zinnen"]):
        raise TaalmodelFout(f"De samenvatting heeft minder dan {VELDEN[0]['min_zinnen']} zinnen met bewijs.")
    uit["niet_genoemd"] = [v["id"] for v in VELDEN if not uit[v["id"]]]
    return uit


def _waarde(value: Any) -> Any:
    return value.get("value") if isinstance(value, dict) else value


class SignaalInhoud:
    """Legt de inhoud van een signaal vast met het extractiemodel. Eén run per kaart; een nieuwe run vervangt de vorige op de kaart."""

    def __init__(self, store: Any, transport: Callable[[dict[str, Any]], Any] | None, fallback_profile: Any, *, require_managed: bool):
        self.store = store
        self.transport = transport
        self.fallback_profile = fallback_profile
        self.require_managed = require_managed

    def zonder_inhoud(self, card_ids: list[str]) -> list[str]:
        """De kaarten zonder inhoud van de huidige kaartversie."""
        bestaand = self.store.signal_inhoud_for_cards(card_ids)
        return [c for c in card_ids if (bestaand.get(c) or {}).get("kaartversie") != KAART["versie"]]

    def vul(self, card_ids: list[str], progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Leg de inhoud vast voor deze kaarten, GELIJKTIJDIG tegelijk.

        Een fout bij één kaart stopt de rest niet. Na FOUTEN_OP_RIJ fouten achter elkaar stopt de stap: dan faalt het model
        of de provider, niet de kaart. Een budgetfout of een onverwachte fout stopt ook; lopende kaarten ronden eerst af.
        """
        if self.transport is None:
            raise TaalmodelFout("Het taalmodel is niet ingesteld; de inhoud kan niet worden vastgelegd.")
        profile = resolve_profile(self.store, self.fallback_profile, require_managed=self.require_managed, step="extraction")
        lijsten, gelukt, fouten, kosten = keuzelijsten(), [], [], Decimal(0)
        wachtrij, op_rij, stop = iter(card_ids), 0, None
        if progress:
            progress(0, len(card_ids), 0)
        with ThreadPoolExecutor(max_workers=GELIJKTIJDIG, thread_name_prefix="inhoud") as pool:
            def start(aantal: int) -> dict[Any, str]:
                return {pool.submit(copy_context().run, self._een, card_id, profile, lijsten): card_id for card_id in islice(wachtrij, aantal)}
            lopend = start(GELIJKTIJDIG)
            while lopend:
                klaar, _ = wait(lopend, return_when=FIRST_COMPLETED)
                for taak in klaar:
                    card_id = lopend.pop(taak)
                    try:
                        kosten += taak.result() or 0
                        gelukt.append(card_id)
                        op_rij = 0
                    except TaalmodelFout as fout:
                        fouten.append({"signal_card_id": card_id, "fout": str(fout)[:300]})
                        op_rij += 1
                    except Exception as fout:  # noqa: BLE001 - budget of opslag: stop na de lopende kaarten en geef de fout door
                        stop = stop or fout
                if progress:
                    progress(len(gelukt) + len(fouten), len(card_ids), len(fouten))
                if stop is None and op_rij < FOUTEN_OP_RIJ:
                    lopend.update(start(len(klaar)))
        if stop is not None:
            raise stop
        uitkomst = {"gelukt": gelukt, "fouten": fouten, "kosten_eur": str(kosten), "model_calls": len(gelukt) + len(fouten)}
        if op_rij >= FOUTEN_OP_RIJ:
            uitkomst["gestopt"] = f"Gestopt na {op_rij} fouten achter elkaar. Laatste fout: {fouten[-1]['fout']}"
            uitkomst["overgeslagen"] = len(card_ids) - len(gelukt) - len(fouten)
        return uitkomst

    def _een(self, card_id: str, profile: dict[str, Any], lijsten: dict[str, dict[str, str]]) -> Decimal | None:
        gevonden = self.store.get_signal_card_for_triage(card_id)
        if not gevonden:
            raise TaalmodelFout("De signaalkaart is niet gevonden.")
        card = gevonden["card"]
        stukken, weggelaten = alineas(artikeltekst(card))
        if not stukken:
            raise TaalmodelFout("De signaalkaart heeft geen bewaarde artikeltekst.")
        bron = card.get("source") or {}
        model_input = {"signal_card_id": card_id,
                       "signaal": {"titel": _waarde(card.get("title")), "bron": bron.get("publisher"), "datum": _waarde(bron.get("published_at"))},
                       "alineas": stukken, "keuzelijsten": lijsten}
        frozen = build_frozen(profile, procedure_key=PROCEDURE, instructions=INSTRUCTIES, task=KAART["taak"], schema=schema(), model_input=model_input)
        limit = profile.get("max_input_tokens")
        if isinstance(limit, int) and estimated_input_tokens(self.transport, frozen) > limit:
            raise InputTooLarge(f"De modelinvoer past niet binnen {limit} tokens.")
        run_id = str(uuid4())
        self.store.start_ai_run(RUN_TABLE, run_id, frozen)
        bekend = {a["id"] for a in stukken}
        _inhoud, _usage, cost = run_recorded(self.store, RUN_TABLE, run_id, self.transport, frozen,
                                             lambda parsed: normaliseer(parsed, bekend, lijsten),
                                             stored=lambda inhoud: {"signal_card_id": card_id, "card_version_id": gevonden.get("card_version_id"),
                                                                    "alineas": stukken, "weggelaten": weggelaten, "inhoud": inhoud,
                                                                    "kaartversie": KAART["versie"]})
        return cost
