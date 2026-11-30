"""Start de nieuwe Radar-runtime met eigen PostgreSQL-opslag."""

from __future__ import annotations

import sys
import logging
import os
import subprocess
from decimal import Decimal
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.radar_app.configuration import RadarConfig, ConfigurationError
from src.radar_app.jev_client import openrouter_jev_from_environment
from src.radar_app.openrouter_transport import build_openrouter_runtime
from src.radar_app.server import RadarApplication, _proxy_signature_problem, _valid_proxy_signature
from src.radar_app.public_model_budget import PublicModelBudget
from src.radar_app.storage import StorageError


def create_application(config: RadarConfig) -> RadarApplication:
    extraction_settings, model_transport = build_openrouter_runtime()
    if os.environ.get("RADAR_PUBLIC_PORT"):
        if not config.public_proxy_secret:
            raise ConfigurationError("De openbare ingang vereist RADAR_PUBLIC_PROXY_SECRET.")
        if config.require_proxy_signature:
            raise ConfigurationError("De openbare ingang controleert handtekeningen; houd de interne listener besloten zonder deze extra eis.")
        if model_transport is not None:
            state = Path(os.environ.get("RADAR_PUBLIC_STATE_DIR", str(Path.home() / '.local/share/biotech-radar-v5a-new/public')))
            model_transport = PublicModelBudget(model_transport, state / 'model-budget.sqlite3', Decimal('5'))
    return RadarApplication(
        config,
        model_transport=model_transport,
        extraction_settings=extraction_settings,
        jev_transport=openrouter_jev_from_environment(),
    )


def public_port() -> int | None:
    """Lees RADAR_PUBLIC_PORT. Zonder waarde is er geen openbare ingang."""
    raw = os.environ.get("RADAR_PUBLIC_PORT", "")
    if not raw:
        return None
    try:
        port = int(raw)
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise ConfigurationError("RADAR_PUBLIC_PORT moet een poortnummer van 1 tot 65535 zijn.")
    return port


def main() -> int:
    # Naar stderr; systemd zet het in het journaal (journalctl -u <dienst>).
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        config = RadarConfig.from_environment()
        port = public_port()
        application = create_application(config)
        application.initialize()
    except (ConfigurationError, StorageError) as error:
        print(f"Radar-runtime kan niet starten: {error}")
        return 2
    server = application.create_server()
    # Een herstart (bijvoorbeeld bij een uitrol) breekt lopende runs af; ruim die op en haal daarna achterstand in.
    application.recover_interrupted_runs()
    application.start_intake_catch_up()
    public_server = None
    if port is not None:
        from src.radar_app.public_gateway import create_public_gateway
        state = Path(os.environ.get("RADAR_PUBLIC_STATE_DIR", str(Path.home() / '.local/share/biotech-radar-v5a-new/public')))
        revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        public_server = create_public_gateway(
            address=('127.0.0.1', port),
            upstream=('127.0.0.1', server.server_address[1]),
            secret=config.public_proxy_secret,
            state_path=state / 'requests.sqlite3',
            signature_validator=_valid_proxy_signature,
            signature_problem=_proxy_signature_problem,
            revision=revision,
            direct=os.environ.get("RADAR_PUBLIC_DIRECT", "").strip().lower() in {"1", "true", "yes"},
        )
        Thread(target=public_server.serve_forever, name='public-ingress', daemon=True).start()
    print(f"Radar-runtime: http://{config.host}:{server.server_address[1]}/")
    print("Opslag: eigen PostgreSQL; bronroute: alleen-lezen; geen modelcall bij openen.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        if public_server:
            public_server.shutdown()
            public_server.server_close()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
