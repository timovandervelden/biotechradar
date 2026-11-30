"""Routetabel voor de HTTP-laag.

- Een route is (methode, patroon, handler). Routes worden in volgorde van
  registratie geprobeerd; de eerste passende route handelt het verzoek af.
- `{naam}` past op precies één niet-leeg padsegment.
- `{naam*}` past op de rest van het pad, ook leeg en ook met `/`.
- `request.params` bevat de ruwe waarden; `request.arg(naam)` decodeert met `unquote`.
- Een handler die `NEXT` teruggeeft, laat het verzoek doorvallen naar de
  volgende passende route.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import parse_qs, unquote

NEXT = object()

_TOKEN = re.compile(r"\{(\w+)(\*?)\}")


def compile_pattern(pattern: str) -> re.Pattern[str]:
    parts, position = [], 0
    for match in _TOKEN.finditer(pattern):
        parts.append(re.escape(pattern[position:match.start()]))
        parts.append(f"(?P<{match.group(1)}>{'.*' if match.group(2) else '[^/]+'})")
        position = match.end()
    parts.append(re.escape(pattern[position:]))
    return re.compile("^" + "".join(parts) + "$")


@dataclass
class Request:
    """Wat een handler nodig heeft: parameters, query, invoer en antwoordfuncties."""

    handler: Any
    path: str
    raw_query: str
    params: dict[str, str] = field(default_factory=dict)
    payload: dict[str, Any] = field(default_factory=dict)

    @property
    def query(self) -> dict[str, list[str]]:
        return parse_qs(self.raw_query)

    def arg(self, name: str) -> str:
        return unquote(self.params[name])

    def one(self, key: str, default: Any = None) -> Any:
        return (self.query.get(key) or [default])[0]

    def send(self, status: int, payload: object, content_type: str = "application/json", *, cache_control: str | None = None) -> None:
        self.handler._send(status, payload, content_type, cache_control=cache_control)

    def error(self, status: int, message: str) -> None:
        self.handler._error(status, message)

    def found(self, record: Any, missing: str, wrap: Callable[[Any], Any] = lambda record: record, *,
              cache_control: str | None = None) -> None:
        """Stuur `wrap(record)` met 200, of 404 met `missing` als het record ontbreekt."""
        if record is None:
            self.error(404, missing)
        else:
            self.send(200, wrap(record), cache_control=cache_control)


@dataclass
class Route:
    method: str
    pattern: str
    handler: Callable[[Request], Any]
    regex: re.Pattern[str]


class Router:
    def __init__(self) -> None:
        self.routes: list[Route] = []

    def add(self, method: str, pattern: str, handler: Callable[[Request], Any]) -> Callable[[Request], Any]:
        self.routes.append(Route(method, pattern, handler, compile_pattern(pattern)))
        return handler

    def get(self, *patterns: str) -> Callable[[Callable[[Request], Any]], Callable[[Request], Any]]:
        def register(handler: Callable[[Request], Any]) -> Callable[[Request], Any]:
            for pattern in patterns:
                self.add("GET", pattern, handler)
            return handler
        return register

    def post(self, *patterns: str) -> Callable[[Callable[[Request], Any]], Callable[[Request], Any]]:
        def register(handler: Callable[[Request], Any]) -> Callable[[Request], Any]:
            for pattern in patterns:
                self.add("POST", pattern, handler)
            return handler
        return register

    def matches(self, method: str, path: str):
        for route in self.routes:
            if route.method != method:
                continue
            match = route.regex.match(path)
            if match:
                yield route, match.groupdict()

    def dispatch(self, method: str, request: Request, before: Callable[[], None] | None = None) -> bool:
        """Voer de eerste passende route uit. Geeft False als geen route het verzoek afhandelde."""
        prepared = False
        for route, params in self.matches(method, request.path):
            if before is not None and not prepared:
                before()
                prepared = True
            request.params = params
            if route.handler(request) is not NEXT:
                return True
        return False
