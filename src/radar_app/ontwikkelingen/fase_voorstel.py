"""Voorstel voor de plek van een ontwikkeling op de X-curve van één deelopgave: kant, pad en fase. Code telt; de mens bevestigt.

- Jev kiest in de triage per signaal een fase uit `toets.triage.fasevraag` van de transitiekaart. Een keuze telt als
  stem vanaf kans `MIN_KANS`; `niet_te_zeggen` telt niet.
- Per deelopgave tellen de geplaatste signalen (voorstel en akkoord) die die deelopgave volgens de triage raken. Alleen
  de nieuwste `RECENT` stemmen tellen, zodat de plek meeschuift met de ontwikkeling.
- De kant (een groep van de as fase in de kaart) is die van de meeste stemmen. De fase is de meest gekozen fase aan
  die kant; bij gelijke stand de vroegste fase op de curve. Het pad volgt uit de kant en het onderdeel van de kern.
- Onder `MIN_SIGNALEN` stemmen of `MIN_BRONNEN` bronnen, of bij gelijke stand tussen de kanten, is er geen fase.
  De basis blijft staan, zodat de lezer ziet waarom.
- Met `tot` tellen alleen de signalen die op of voor die datum verschenen. Zo toont de kaart waar de ontwikkeling
  `EERDER_DAGEN` geleden stond.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from .kern import kaart, pad_van

MIN_KANS = 0.5
MIN_SIGNALEN = 3
MIN_BRONNEN = 2
RECENT = 12
EERDER_DAGEN = 90


def signaal_fase(triage: dict[str, Any] | None) -> str | None:
    """De fase die Jev voor één signaal koos, als de kans hoog genoeg is. None zonder bruikbare keuze."""
    poort = (triage or {}).get("poort") or {}
    label, kans = poort.get("fase"), poort.get("fase_kans")
    if not any(label in lijst for lijst in kaart()["fasen"].values()):
        return None
    return label if kans is None or kans >= MIN_KANS else None


def plek_voorstel(deelopgave: str, points: list[dict[str, Any]], triage: dict[str, dict[str, Any]], tot: date | None = None,
                  onderdeel: str | None = None) -> dict[str, Any]:
    """Kant, pad en fase van een ontwikkeling bij één deelopgave, met de stemmen als basis. `tot`: alleen signalen tot die datum.
    `onderdeel`: het onderdeel van de kern, voor het pad."""
    fasen = kaart()["fasen"]
    if tot is not None:
        points = [p for p in points if "" < str(p.get("published_at") or "")[:10] <= tot.isoformat()]
    raakt = [p for p in points if deelopgave in ((triage.get(p["signal_card_id"]) or {}).get("matched_ids") or [])]
    stemmen = [(p, fase) for p in raakt if (fase := signaal_fase(triage.get(p["signal_card_id"])))]
    stemmen.sort(key=lambda s: str(s[0].get("published_at") or ""), reverse=True)
    recent = stemmen[:RECENT]
    telling = Counter(fase for _, fase in recent)
    per_kant = {kant: sum(telling[f] for f in lijst) for kant, lijst in fasen.items()}
    bronnen = {p.get("publisher") for p, _ in recent if p.get("publisher")}
    basis = {"stemmen": dict(telling), "signalen": len(recent), "akkoord": sum(1 for p, _ in recent if p.get("placement_status") == "akkoord"),
             "bronnen": len(bronnen), "zonder_fase": len(raakt) - len(stemmen)}
    leeg = {"deelopgave": deelopgave, "kant": None, "pad": None, "fase": None, "herkomst": "voorstel", "basis": basis}
    hoogste = max(per_kant.values(), default=0)
    if len(recent) < MIN_SIGNALEN or len(bronnen) < MIN_BRONNEN or sum(1 for n in per_kant.values() if n == hoogste) != 1:
        return leeg
    kant = max(per_kant, key=per_kant.__getitem__)
    fase = max(fasen[kant], key=lambda f: (telling[f], -fasen[kant].index(f)))
    return {**leeg, "kant": kant, "pad": pad_van(onderdeel, kant), "fase": fase}
