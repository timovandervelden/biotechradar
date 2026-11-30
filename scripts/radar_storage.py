"""Initialiseer, back-up of herstel de eigen Radar-onderzoeksopslag."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.radar_app.configuration import RadarConfig, ConfigurationError
from src.radar_app.storage import ResearchStore, StorageError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "backup", "restore"))
    parser.add_argument("--path", type=Path)
    args = parser.parse_args()
    try:
        store = ResearchStore(RadarConfig.from_environment())
        if args.action == "init":
            store.initialize()
        elif args.action == "backup":
            store.backup(args.path or store.config.backup_dir / "radar-storage.json")
        else:
            if args.path is None:
                parser.error("restore vereist --path")
            store.restore(args.path)
    except (ConfigurationError, StorageError) as error:
        print(f"Opslagactie mislukt: {error}")
        return 2
    print("Opslagactie geslaagd.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
