"""Levensloop van een ontwikkeling: de statussen en de overgangen die mogen.

Een voorstel wordt gevolgd of afgewezen. Een gevolgde ontwikkeling kan worden ingetrokken. Afgewezen en ingetrokken
zijn eindstatussen. Een nieuwe versie met dezelfde status is altijd toegestaan: zo past een mens de inhoud aan.
De opslag weigert iedere andere overgang.
"""

from __future__ import annotations

from enum import StrEnum


class OntwikkelingStatus(StrEnum):
    VOORGESTELD = "proposed"
    GEVOLGD = "accepted"
    AFGEWEZEN = "rejected"
    INGETROKKEN = "retired"


OVERGANGEN: dict[OntwikkelingStatus, frozenset[OntwikkelingStatus]] = {
    OntwikkelingStatus.VOORGESTELD: frozenset({OntwikkelingStatus.GEVOLGD, OntwikkelingStatus.AFGEWEZEN}),
    OntwikkelingStatus.GEVOLGD: frozenset({OntwikkelingStatus.INGETROKKEN}),
    OntwikkelingStatus.AFGEWEZEN: frozenset(),
    OntwikkelingStatus.INGETROKKEN: frozenset(),
}

# "Stop met volgen" op een voorstel is afwijzen, op een gevolgde ontwikkeling intrekken.
STOPPEN: dict[OntwikkelingStatus, OntwikkelingStatus] = {
    OntwikkelingStatus.VOORGESTELD: OntwikkelingStatus.AFGEWEZEN,
    OntwikkelingStatus.GEVOLGD: OntwikkelingStatus.INGETROKKEN,
}


def mag_overgaan(van: str, naar: str) -> bool:
    return van == naar or naar in OVERGANGEN[OntwikkelingStatus(van)]


def is_gestopt(status: str) -> bool:
    """Afgewezen of ingetrokken: een eindstatus."""
    return not OVERGANGEN[OntwikkelingStatus(status)]
