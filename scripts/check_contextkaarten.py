"""Controleer de contextkaarten (contextkaart-v1) en hun onderlinge verwijzingen."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.radar_app.context_cards import (  # noqa: E402
    CARD_LISTS,
    DEFAULT_CARD_DIRECTORY,
    load_context_cards,
    validate_cards,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, default=DEFAULT_CARD_DIRECTORY, help="Map met de YAML-kaarten.")
    parser.add_argument("--streng", action="store_true", help="Tel waarschuwingen ook als fout.")
    args = parser.parse_args(argv)

    cards = load_context_cards(args.map)
    if not cards:
        print(f"Geen kaarten gevonden in {args.map}.")
        return 1
    report = validate_cards(cards)
    for kind, data in cards.items():
        items = (data or {}).get(CARD_LISTS[kind]) or [] if isinstance(data, dict) else []
        print(f"- {kind}: {len(items)} objecten")
    for message in report.errors:
        print(f"FOUT     {message}")
    for message in report.warnings:
        print(f"LET OP   {message}")
    print(f"Uitslag: {len(report.errors)} fouten, {len(report.warnings)} waarschuwingen.")
    return 1 if report.errors or (args.streng and report.warnings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
