"""Jev toetst per kernpunt uit de beleidsankers of een ontwikkeling in lijn loopt met het beleid. AI-hypothese met kans.

- Iedere ontwikkeling krijgt alle kernpunten. De koppeling van een kernpunt aan een opgave is te grof om op te filteren.
- Eén Jev-aanroep per ontwikkeling: per kernpunt een keuze uit `toets.beleid.opties` (in lijn, spanning, raakt niet),
  met de letterlijke passage van het kernpunt. De tekst staat in de kaart.
- Jev ziet de nieuwste `MAX_SIGNALEN` geplaatste signalen: beleid gaat over waar de ontwikkeling nu staat.
- Code beslist: in lijn of spanning telt bij een kans van minstens `DREMPEL`; anders raakt het kernpunt niet.
- Opnieuw toetsen loont als de beleidsankers of de transitiekaart (met de vraag) een andere versie hebben, of als het aantal signalen met `GROEI` is vermenigvuldigd.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from ..kaart_context import huidige_kaartenset
from ..signal_triage import _text
from .jev import read_choice, vraag_jev
from .kern import kaart

DREMPEL = 0.5
GROEI = 1.5
MAX_SIGNALEN = 20
MAX_PASSAGE = 600
TELT = ("in_lijn", "spanning")
GEEN = "raakt_niet"


def kernpunten(beleidsankers: dict[str, Any]) -> list[dict[str, Any]]:
    """Alle kernpunten in de volgorde van de kaart, met als ref het anker en de plaats van het kernpunt daarin."""
    return [{"ref": f"{anker['id']}-{index}", "document": anker.get("titel"), "kop": punt.get("kop"), "passage": punt.get("passage")}
            for anker in beleidsankers.get("ankers") or [] for index, punt in enumerate(anker.get("kernpunten") or [], start=1)]


def beleid_state(ontwikkeling: dict[str, Any], cards: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """De ontwikkeling en haar nieuwste signalen. Met `cards` krijgt ieder signaal ook de samenvatting van zijn signaalkaart."""
    definitie = ontwikkeling.get("definitie") or {}
    signalen = sorted((s for s in ontwikkeling.get("signals") or [] if s.get("placement_status") in {"akkoord", "voorstel"}),
                      key=lambda s: str(s.get("published_at") or ""), reverse=True)
    return {"ontwikkeling": {"titel": ontwikkeling.get("title"), "veranderingszin": ontwikkeling.get("change_sentence"),
                             "object": definitie.get("object"), "verandering": definitie.get("verandering")},
            "signalen": [{"id": s["signal_card_id"], "titel": s.get("title"), "datum": s.get("published_at"),
                          "passage": (s.get("passage") or "")[:MAX_PASSAGE] or None,
                          **({"samenvatting": _text((cards.get(s["signal_card_id"]) or {}).get("summary"), MAX_PASSAGE) or None}
                             if cards is not None else {})}
                         for s in signalen[:MAX_SIGNALEN]]}


def beleid_questions(punten: list[dict[str, Any]], kaartdata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Per kernpunt één keuze. Vraag, opties en noot uit de kaart (`toets.beleid`)."""
    tekst = (kaartdata or kaart())["toets"]["beleid"]
    return {f"beleid_{p['ref']}": {"type": "choice", "criteria": dict(tekst["opties"]),
                                   "instructions": f"{tekst['vraag'].format(document=p['document'], kop=p['kop'], passage=p['passage'])} {tekst['data_noot']}"}
            for p in punten}


def lees_beleid(answers: dict[str, Any], refs: list[str], opties: list[str]) -> dict[str, dict[str, Any]]:
    """Per kernpunt het oordeel en de kansen. Een onleesbaar antwoord heeft geen oordeel."""
    uit = {}
    for ref in refs:
        gelezen = read_choice(answers.get(f"beleid_{ref}"), set(opties))
        label, kansen = gelezen["label"], gelezen["kansen"]
        oordeel = None if label is None else label if label in TELT and kansen.get(label, 0) >= DREMPEL else GEEN
        uit[ref] = {"oordeel": oordeel, "kansen": {k: round(v, 3) for k, v in kansen.items()}}
    return uit


def versie() -> dict[str, Any]:
    """Waartegen getoetst is: de versie van de kernpunten en van de transitiekaart met de vraag.
    Een kaart zonder `kernpunten_versie` gebruikt haar eigen versie."""
    ankers = huidige_kaartenset().beleidsankers
    return {"beleidsversie": ankers.get("kernpunten_versie") or ankers.get("versie"), "kaartversie": kaart()["kaartversie"]}


def toets_nodig(view: dict[str, Any], tegen: dict[str, Any]) -> bool:
    """Nog nooit getoetst, getoetst tegen andere kaarten (`versie`), of sindsdien met `GROEI` meer signalen."""
    if view.get("demo") or not view.get("signals"):
        return False
    vorige = view.get("beleid_jev")
    return (not vorige or any(vorige.get(sleutel) != waarde for sleutel, waarde in tegen.items())
            or len(view["signals"]) >= GROEI * max(1, vorige.get("signalen") or 0))


def bepaal_beleid(transport: Callable[[dict[str, Any]], Any] | None, budget: Any, ontwikkeling: dict[str, Any]) -> dict[str, Any]:
    """Eén Jev-aanroep. Geeft de inhoud voor een nieuwe versie: per kernpunt het oordeel van Jev, met het verslag."""
    if transport is None:
        raise ValueError("Jev is niet ingesteld; het beleid kan niet worden getoetst.")
    ankers = huidige_kaartenset().beleidsankers
    punten = kernpunten(ankers)
    k = kaart()
    answers, record = vraag_jev(transport, budget, beleid_state(ontwikkeling), beleid_questions(punten, k))
    return {"beleid_jev": {"kernpunten": lees_beleid(answers, [p["ref"] for p in punten], list(k["toets"]["beleid"]["opties"])),
                           "drempel": DREMPEL, "signalen": len(ontwikkeling.get("signals") or []), **versie(),
                           "model": record.get("model"), "kosten_usd": record.get("kosten_usd"),
                           "bepaald_op": datetime.now(timezone.utc).isoformat(timespec="seconds")}}
