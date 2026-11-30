"""Alle HTTP-routes van de onderzoeksserver. Iedere pagina heeft een eigen module `routes_<pagina>`.

- Een nieuwe route hoort in de module van haar pagina.
- De volgorde van de modules heeft geen betekenis: routes uit twee modules passen nooit op hetzelfde pad
  (`tests/test_http_routes.py`). Binnen één module wint de eerst geregistreerde route.
- Foutvertaling naar HTTP-status staat in `server.error_response`.
"""

from __future__ import annotations

from typing import Any

from . import (routes_algemeen, routes_beheer, routes_beleid, routes_data, routes_events, routes_ontwikkelingen, routes_signalen,
               routes_summary)
from .http_routes import Router

PAGINAS = (routes_algemeen, routes_signalen, routes_ontwikkelingen, routes_beleid, routes_summary, routes_data, routes_beheer, routes_events)


def register_routes(router: Router, application: Any) -> Router:
    for pagina in PAGINAS:
        pagina.registreer(router, application)
    return router
