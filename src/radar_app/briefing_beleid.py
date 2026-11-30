"""Beleid in de periode, voor de briefing: signalen met een regelgevende gebeurtenis, getoetst door Jev. AI-hypothese met kans.

- Kandidaten (code): relevante signalen uit de periode met een gebeurtenis van een soort uit `beleid_periode.gebeurtenis`,
  één per gebeurtenis. Eerst de regio's uit `beleid_periode.regio` in die volgorde, dan de rest; binnen een regio het nieuwste.
  Hoogstens `beleid_periode.kandidaten`.
- Jev (één aanroep): per kandidaat een Noul. Is het een besluit, regel, toelating of plan van een overheid of toezichthouder?
  De vraag staat in de transitiekaart (`toets.briefing.beleid_periode`).
- Code beslist: een kandidaat telt vanaf `beleid_periode.drempel`. De briefing krijgt hoogstens `beleid_periode.getoond`,
  in de volgorde van de kandidaten.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from .briefing_keuze import Periode, per_gebeurtenis
from .kaartenset import KaartensetError
from .ontdubbelen import signal_relations
from .ontwikkelingen.jev import vraag_jev
from .ontwikkelingen.kern import kaart
from .ontwikkelingen.plaatsing import RELEVANT_OUTCOME
from .regio import SCOPES
from .signal_triage import _probability

GETALLEN = ("kandidaten", "getoond")


def regels(briefingkaart: dict[str, Any]) -> dict[str, Any]:
    """`beleid_periode` uit de kaart `briefing`, gecontroleerd."""
    r = briefingkaart.get("beleid_periode")
    if not isinstance(r, dict) or not all(isinstance(r.get(k), int) and not isinstance(r.get(k), bool) and r[k] >= 1 for k in GETALLEN):
        raise KaartensetError(f"Briefing-lab: beleid_periode heeft {' en '.join(GETALLEN)} als positieve gehele getallen.")
    if r["getoond"] > r["kandidaten"]:
        raise KaartensetError("Briefing-lab: beleid_periode.getoond is hoogstens beleid_periode.kandidaten.")
    if not isinstance(r.get("drempel"), (int, float)) or isinstance(r.get("drempel"), bool) or not 0 < r["drempel"] <= 1:
        raise KaartensetError("Briefing-lab: beleid_periode.drempel is een kans van meer dan 0 tot en met 1.")
    if not isinstance(r.get("regio"), list) or set(r["regio"]) - set(SCOPES) or not r.get("gebeurtenis"):
        raise KaartensetError(f"Briefing-lab: beleid_periode noemt regio's uit {', '.join(SCOPES)} en minstens één soort gebeurtenis.")
    return r


def regelgevend(rijen: list[dict[str, Any]], per: Periode, r: dict[str, Any]) -> list[dict[str, Any]]:
    """De relevante signalen uit de periode met een gebeurtenis van een soort uit `beleid_periode.gebeurtenis`. `rijen` zijn
    de signalen met hun triage, zoals de plaatsing ze leest."""
    soorten = {str(s).lower() for s in r["gebeurtenis"]}
    return [rij for rij in rijen if rij["triage"]["outcome"] == RELEVANT_OUTCOME and per.bevat(rij.get("published_at"))
            and any(str(e.get("type") or "").lower() in soorten for e in rij.get("events") or [])]


def kandidaten(signalen: list[dict[str, Any]], sel: dict[str, Any], r: dict[str, Any], paren: list[tuple[str, str, str]] = ()) -> list[dict[str, Any]]:
    """Eén signaal per gebeurtenis uit `regelgevend`, eerst de regio's uit de kaart, dan het nieuwste, hoogstens `kandidaten`.
    `paren` zijn de opgeslagen relaties; alleen de bevestigde soorten uit `selectie.samenvoegen` voegen samen."""
    relaties = {k: v for k, v in signal_relations(signalen, [p for p in paren if p[2] in sel["samenvoegen"]]).items() if v in sel["samenvoegen"]}
    rang = {scope: n for n, scope in enumerate(r["regio"])}
    uniek = sorted(per_gebeurtenis(signalen, relaties, sel), key=lambda s: str(s.get("published_at") or ""), reverse=True)
    uniek.sort(key=lambda s: rang.get((s.get("region") or {}).get("scope"), len(rang)))
    return uniek[:r["kandidaten"]]


def tekst() -> dict[str, Any]:
    """De vraag voor Jev uit de transitiekaart."""
    vraag = kaart()["toets"]["briefing"].get("beleid_periode")
    if not isinstance(vraag, dict) or not all(isinstance(vraag.get(k), str) and vraag[k] for k in ("vraag", "ja_als", "nee_als")):
        raise KaartensetError("Transitiekaart: toets.briefing.beleid_periode heeft een vraag, ja_als en nee_als.")
    return vraag


def toets(transport: Callable[[dict[str, Any]], Any], budget: Any, signalen: list[dict[str, Any]]) -> dict[str, Any]:
    """Eén Jev-aanroep over de kandidaten. Geeft per signaal de kans dat het beleid is, met het verslag."""
    k = kaart()
    vraag, noot = tekst(), k["toets"]["briefing"]["data_noot"]
    state = {"signalen": [{"id": s["signal_card_id"], "titel": s.get("title"), "samenvatting": s.get("summary") or None, "bron": s.get("publisher"),
                           "datum": s.get("published_at"), "gebeurtenissen": [e for e in s.get("events") or [] if isinstance(e, dict)]}
                          for s in signalen]}
    questions = {f"beleid_{n}": {"type": "noul", "instructions": f"{vraag['vraag'].format(titel=s.get('title') or s['signal_card_id'])} {noot}",
                                 "criteria": {"true": vraag["ja_als"], "false": vraag["nee_als"]}}
                 for n, s in enumerate(signalen, start=1)}
    answers, record = vraag_jev(transport, budget, state, questions)
    kansen = {}
    for n, s in enumerate(signalen, start=1):
        kans = _probability(answers.get(f"beleid_{n}"))
        kansen[s["signal_card_id"]] = round(kans, 3) if kans is not None else None
    return {"kansen": kansen, "kaartversie": k["kaartversie"], "model": record.get("model"), "kosten_usd": record.get("kosten_usd"),
            "bepaald_op": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def gehouden(signalen: list[dict[str, Any]], kansen: dict[str, float | None], r: dict[str, Any]) -> list[dict[str, Any]]:
    """De kandidaten die Jev als beleid herkent: vanaf de drempel, in hun volgorde, hoogstens `getoond`. Zonder kans: niet."""
    return [s for s in signalen if (kansen.get(s["signal_card_id"]) or 0) >= r["drempel"]][:r["getoond"]]
