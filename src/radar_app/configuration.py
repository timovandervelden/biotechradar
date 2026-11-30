"""Environmentconfiguratie voor de nieuwe Radar-runtime."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from functools import lru_cache
from urllib.parse import urlsplit


class ConfigurationError(ValueError):
    """De runtime kan niet veilig starten met de gegeven configuratie."""


def _database_identity(value: str) -> tuple[str, str, int, str]:
    parts = urlsplit(value)
    if parts.scheme not in {"postgres", "postgresql"}:
        raise ConfigurationError("De onderzoeksdatabase moet een PostgreSQL-URL zijn.")
    if not parts.hostname or not parts.path.strip("/"):
        raise ConfigurationError("De onderzoeksdatabase-URL mist host of databasenaam.")
    try:
        port = parts.port or 5432
    except ValueError as error:
        raise ConfigurationError("De PostgreSQL-poort is ongeldig.") from error
    host = parts.hostname.lower()
    if host == "localhost":
        host = "127.0.0.1"
    return "postgresql", host, port, parts.path.strip("/")


@dataclass(frozen=True)
class RadarConfig:
    """Validated runtime settings; secrets stay only in the connection URL."""

    research_database_url: str = field(repr=False)
    source_database_url: str | None = field(repr=False)
    host: str
    port: int
    schema_path: Path
    backup_dir: Path
    test_content_route_enabled: bool = False
    public_proxy_secret: str | None = field(default=None, repr=False)
    require_proxy_signature: bool = False

    @classmethod
    def from_environment(cls, environ: dict[str, str] | None = None) -> "RadarConfig":
        values = os.environ if environ is None else environ
        research_url = values.get("RADAR_RESEARCH_DATABASE_URL", "").strip()
        if not research_url:
            raise ConfigurationError(
                "RADAR_RESEARCH_DATABASE_URL ontbreekt. Configureer een eigen PostgreSQL-database."
            )
        target_identity = _database_identity(research_url)
        source_url = values.get("RADAR_SOURCE_DATABASE_URL", "").strip() or None
        if source_url and _database_identity(source_url) == target_identity:
            raise ConfigurationError(
                "De bron en de onderzoeksopslag mogen niet dezelfde database zijn."
            )
        try:
            port = int(values.get("RADAR_APP_PORT", "8130"))
        except ValueError as error:
            raise ConfigurationError("RADAR_APP_PORT moet een getal zijn.") from error
        if not 1 <= port <= 65535:
            raise ConfigurationError("RADAR_APP_PORT moet tussen 1 en 65535 liggen.")
        root = Path(__file__).resolve().parents[2]
        backup_dir = Path(
            values.get(
                "RADAR_BACKUP_DIR",
                str(Path.home() / ".local" / "share" / "biotech-radar-v5a-new" / "backups"),
            )
        )
        # The RADAR_NETLIFY_* names are older names for the same settings; they keep an existing VPS env file working.
        require_signature = (values.get("RADAR_REQUIRE_PROXY_SIGNATURE") or values.get("RADAR_REQUIRE_NETLIFY_PROXY_SIGNATURE") or "").strip().lower() in {"1", "true", "yes"}
        public_proxy_secret = (values.get("RADAR_PUBLIC_PROXY_SECRET") or values.get("RADAR_NETLIFY_PROXY_SECRET") or "").strip() or None
        if require_signature and not public_proxy_secret:
            raise ConfigurationError("RADAR_PUBLIC_PROXY_SECRET is vereist wanneer proxyhandtekeningen verplicht zijn.")
        return cls(
            research_database_url=research_url,
            source_database_url=source_url,
            host=values.get("RADAR_APP_HOST", "127.0.0.1").strip() or "127.0.0.1",
            port=port,
            schema_path=root / "src" / "radar_app" / "schema.sql",
            backup_dir=backup_dir,
            test_content_route_enabled=values.get("RADAR_TEST_CONTENT_ROUTE_ENABLED", "").strip().lower() in {"1", "true", "yes"},
            public_proxy_secret=public_proxy_secret,
            require_proxy_signature=require_signature,
        )

    def public_settings(self) -> dict[str, object]:
        """Return settings that are safe to show in the beheerroute."""
        return {
            "commit": deployed_commit(str(Path(self.schema_path).resolve().parents[2])),
            "storage": "postgresql",
            "research_database_configured": True,
            "source_database_configured": bool(self.source_database_url),
            "source_access": "read_only",
            "host": self.host,
            "port": self.port,
            "proxy_signature_required": self.require_proxy_signature,
        }


@lru_cache(maxsize=4)
def deployed_commit(root: str) -> str | None:
    """Git-commit van de draaiende checkout, zonder git aan te roepen.

    Laat zien welke versie op een server draait (via `/api/health`). Onbekend
    geeft `None`; dat blokkeert niets.
    """
    git = Path(root) / ".git"
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head[:12] or None
        ref = head.split(":", 1)[1].strip()
        ref_file = git / ref
        if ref_file.exists():
            return ref_file.read_text(encoding="utf-8").strip()[:12] or None
        for line in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + ref):
                return line.split(" ", 1)[0][:12]
    except OSError:
        return None
    return None
