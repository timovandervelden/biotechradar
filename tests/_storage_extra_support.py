"""Gedeelde hulpmiddelen voor de aanvullende opslagtests (foutpaden en randgevallen).

Elke testklasse krijgt een eigen wegwerpdatabase op de expliciet gekozen lokale testserver.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.storage import ResearchStore

DATABASE_URL = os.environ.get("RADAR_TEST_DATABASE_URL")
ENABLED = bool(DATABASE_URL) and os.environ.get("RADAR_TEST_DATABASE_ISOLATED") == "1"
SKIP_REASON = "RADAR_TEST_DATABASE_URL en RADAR_TEST_DATABASE_ISOLATED=1 ontbreken"
SCHEMA = Path(__file__).parents[1] / "src/radar_app/schema.sql"


class IsolatedStoreCase(unittest.TestCase):
    """Eén wegwerpdatabase per testklasse; tests voegen alleen eigen records toe met unieke sleutels."""

    store: ResearchStore

    @classmethod
    def setUpClass(cls):
        if not ENABLED:
            raise unittest.SkipTest(SKIP_REASON)
        import psycopg
        from psycopg import sql

        parts = urlsplit(DATABASE_URL)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            raise unittest.SkipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        cls._admin_url = DATABASE_URL
        cls._database_name = "radar_extra_test_" + uuid4().hex
        with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(cls._database_name)))
        cls._backup_dir = tempfile.mkdtemp(prefix="radar-extra-backup-")
        cls.database_url = urlunsplit(parts._replace(path="/" + cls._database_name))
        cls.config = RadarConfig(cls.database_url, None, "127.0.0.1", 0, SCHEMA, Path(cls._backup_dir))
        cls.store = ResearchStore(cls.config)
        try:
            cls.store.initialize()
        except Exception:
            cls._drop_database()
            raise

    @classmethod
    def _drop_database(cls):
        import psycopg
        from psycopg import sql

        with psycopg.connect(cls._admin_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(cls._database_name)))

    @classmethod
    def tearDownClass(cls):
        cls._drop_database()

    def broken_connection(self):
        """Laat elke databaseverbinding mislukken, zodat de nette opslagfout zichtbaar wordt."""
        return patch.object(self.store, "_connect", side_effect=RuntimeError("verbinding verbroken"))

    def unreachable_database(self):
        """Zoals in de praktijk: het openen van de verbinding zelf geeft een StorageError."""
        from src.radar_app.storage_core import StorageError

        return patch.object(self.store, "_open_connection", side_effect=StorageError("De eigen PostgreSQL-onderzoeksopslag is niet bereikbaar."))

    @classmethod
    def count(cls, table, where="", params=()):
        import psycopg

        with psycopg.connect(cls.database_url) as connection:
            return connection.execute(f"SELECT count(*) FROM {table} {where}", params).fetchone()[0]

    @classmethod
    def insert_extraction_run(cls, version_id, status="succeeded"):
        """Leg een (eerdere) extractierun vast, zodat de bron als verwerkt telt."""
        run_id = str(uuid4())
        cls.execute(
            """INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input)
               VALUES (%s, %s, %s, %s, '{}'::jsonb)""",
            (run_id, version_id, "fp-" + run_id, status))
        return run_id

    @classmethod
    def execute(cls, query, params=()):
        import psycopg

        with psycopg.connect(cls.database_url) as connection:  # commit bij het verlaten van de context
            cursor = connection.execute(query, params)
            return cursor.fetchall() if cursor.description else None


def source_record(key, *, source_version=None, content_hash=None, scope="in_scope", text="available",
                  publisher="uitgever-a", published="2026-01-15", url=None, title=None, **extra):
    """Eén bronregel in de vorm die `save_source_inventory` verwacht."""
    return {
        "record_key": key,
        "source_id": publisher,
        "source_raw_id": key,
        "source_version": source_version or f"sha256:{key}",
        "content_hash": content_hash or f"sha256:tekst-{key}",
        "metadata_hash": f"sha256:meta-{key}",
        "scope_hash": f"sha256:scope-{key}",
        "scope_status": scope,
        "text_status": text,
        "publisher": publisher,
        "published_at": published,
        "url": url or f"https://{publisher}.example/{key}",
        "title": title or f"Titel {key}",
        "content": f"Brontekst bij {key}.",
        **extra,
    }


def source_inventory(records, **extra):
    return {"source": {"database_id": "test-bron", "database_path": "/tmp/test.db", "read_only": True},
            "records": list(records), **extra}


def spread_records(prefix, count):
    """Records met genoeg spreiding (uitgevers, perioden, tekststatus) voor een expliciet proefmanifest."""
    records = []
    for index in range(count):
        records.append(source_record(
            f"{prefix}-{index:03d}",
            publisher=("uitgever-a", "uitgever-b", "uitgever-c")[index % 3],
            published=("2026-01-15", "2026-02-15", "2026-03-15")[index % 3],
            text=("available", "limited", "missing")[index % 3],
            selection_bucket=f"bucket-{index % 2}",
        ))
    return records
