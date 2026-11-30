"""De velden die een versie van een ontwikkeling in `content` mag dragen.

De opslag bewaart alleen deze velden. Een nieuw veld hoort hier, bij de kern, en niet in de opslag.
"""

from __future__ import annotations

BASELINE_CONTENT_KEYS = ("title", "change_sentence", "kind", "member_development_keys", "rationale", "definitie", "kern", "knelpunt", "fase", "innovatie",
                         "beschrijving", "duiding", "bakscore", "samengevoegd_met", "opgaven", "opgaven_afgewezen", "opgaven_jev", "beleid_jev", "briefing_jev")
