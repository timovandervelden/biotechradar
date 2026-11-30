"""Zet één gevolgde ontwikkeling zonder signalen in de lokale E2E-database en druk haar af als JSON.

De Radar heeft geen route om zo'n ontwikkeling met de hand te maken; bestaande data heeft ze wel.
De test "Voeg samen" heeft er één nodig als doel. Het script weigert een database die niet lokaal staat.

Gebruik:
    RADAR_E2E_PGPORT=55432 python3 tests/e2e/maak_bekende_ontwikkeling.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.radar_app.configuration import RadarConfig  # noqa: E402
from src.radar_app.storage import ResearchStore  # noqa: E402


def main() -> int:
    url = f"postgresql://postgres@127.0.0.1:{os.environ.get('RADAR_E2E_PGPORT', '55432')}/radar_e2e"
    config = RadarConfig.from_environment({**os.environ, "RADAR_RESEARCH_DATABASE_URL": url})
    if urlsplit(config.research_database_url).hostname not in {"127.0.0.1", "localhost"}:
        print("Geweigerd: de database is niet lokaal.", file=sys.stderr)
        return 2
    saved = ResearchStore(config).save_baseline(
        None, {"title": "E2E bekende ontwikkeling", "change_sentence": "E2E bekende zin.", "kind": "ontwikkeling", "member_development_keys": []},
        status="accepted", origin="manual", changed_by="e2e", reason="Startsituatie van een E2E-test.")
    print(json.dumps({"baseline_id": saved["baseline_id"], "title": saved["content"]["title"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
