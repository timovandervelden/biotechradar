"""Tests voor de routetabel en de centrale foutvertaling."""

from __future__ import annotations

import itertools
import re
import unittest
from types import SimpleNamespace

from src.radar_app.http_routes import NEXT, Request, Router
from src.radar_app.server import error_response
from src.radar_app.server_routes import register_routes
from src.radar_app.step_errors import StepBudgetError, StepError, StepTransportUncertain, StepValidationError
from src.radar_app.storage_core import ProcessingBusyError, StorageBudgetError, StorageConflictError, StorageError, StorageValidationError


def request(path: str, query: str = "") -> Request:
    return Request(handler=None, path=path, raw_query=query)


_PARAMETER = re.compile(r"\{\w+(\*?)\}")


def proefpaden(patronen: list[str]) -> set[str]:
    """Paden die overlap tussen routes laten zien.

    Een parameter krijgt de waarde `x` en iedere vaste tekst die een ander patroon op die plek heeft.
    """
    alle = [patroon.strip("/").split("/") for patroon in patronen]
    vast = lambda deel: _PARAMETER.sub("x", deel)  # noqa: E731
    paden: set[str] = set()
    for delen in alle:
        keuzes = []
        for plek, deel in enumerate(delen):
            parameter = _PARAMETER.fullmatch(deel)
            if parameter is None:
                keuzes.append({vast(deel)})
            elif parameter.group(1):
                tot = len(delen) - plek - 1
                keuzes.append({"x", "x/y"} | {"/".join(map(vast, ander[plek:len(ander) - tot])) for ander in alle if ander[plek:len(ander) - tot]})
            else:
                keuzes.append({"x"} | {vast(ander[plek]) for ander in alle if len(ander) > plek})
        paden |= {"/" + "/".join(keuze) for keuze in itertools.product(*keuzes)}
    return paden


class RouterTest(unittest.TestCase):
    def test_segment_matches_one_non_empty_segment(self):
        router, seen = Router(), []
        router.get("/a/{id}/b")(lambda r: seen.append(r.arg("id")))
        self.assertTrue(router.dispatch("GET", request("/a/x%20y/b")))
        self.assertFalse(router.dispatch("GET", request("/a//b")))
        self.assertFalse(router.dispatch("GET", request("/a/x/y/b")))
        self.assertEqual(seen, ["x y"])

    def test_rest_matches_empty_and_slashes(self):
        router, seen = Router(), []
        router.get("/a/{rest*}")(lambda r: seen.append(r.params["rest"]))
        for path in ("/a/", "/a/x/y", "/a/x%2Fy"):
            router.dispatch("GET", request(path))
        self.assertEqual(seen, ["", "x/y", "x%2Fy"])

    def test_first_registered_route_wins_and_next_falls_through(self):
        router, seen = Router(), []
        router.get("/a/{id}")(lambda r: NEXT if r.params["id"] == "skip" else seen.append("first"))
        router.get("/a/{rest*}")(lambda r: seen.append("second"))
        router.dispatch("GET", request("/a/one"))
        router.dispatch("GET", request("/a/skip"))
        self.assertEqual(seen, ["first", "second"])

    def test_method_is_part_of_the_match(self):
        router = Router()
        router.post("/a")(lambda r: None)
        self.assertFalse(router.dispatch("GET", request("/a")))

    def test_before_runs_once_and_only_on_a_match(self):
        router, calls = Router(), []
        router.get("/a")(lambda r: None)
        router.dispatch("GET", request("/b"), lambda: calls.append(1))
        router.dispatch("GET", request("/a"), lambda: calls.append(1))
        self.assertEqual(calls, [1])

    def test_route_table_registers_without_duplicates(self):
        router = register_routes(Router(), SimpleNamespace())
        keys = [(route.method, route.pattern) for route in router.routes]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertGreater(len(keys), 100)

    def test_specific_route_precedes_generic_prefix(self):
        router = register_routes(Router(), SimpleNamespace())
        first = lambda method, path: next(route.pattern for route, _ in router.matches(method, path))
        self.assertEqual(first("POST", "/api/admin/context/questions/transition/1/versions"), "/api/admin/context/questions/{rest*}")
        self.assertEqual(first("POST", "/api/admin/execution/versions"), "/api/admin/{key*}/versions")

    def test_de_proefpaden_vinden_overlap(self):
        self.assertIn("/a/c/b", proefpaden(["/a/{x}/b", "/a/c/{y}"]))
        self.assertIn("/a/b/c/d", proefpaden(["/a/{rest*}/d", "/a/b/c/{y}"]))

    def test_routes_uit_twee_modules_passen_nooit_op_hetzelfde_pad(self):
        router = register_routes(Router(), SimpleNamespace())
        for methode in ("GET", "POST"):
            routes = [route for route in router.routes if route.method == methode]
            for pad in sorted(proefpaden([route.pattern for route in routes])):
                modules = {route.handler.__module__ for route in routes if route.regex.match(pad)}
                self.assertLessEqual(len(modules), 1, f"{methode} {pad} past op routes uit {sorted(modules)}. "
                                                      "Zet die routes in één module; daar bepaalt de volgorde welke wint.")

    def test_page_paths_serve_the_radar(self):
        router = register_routes(Router(), SimpleNamespace())
        sent = []
        handler = SimpleNamespace(_send=lambda status, body, content_type, **kw: sent.append((status, content_type, b'src="/radar.js"' in body)))
        for path in ("/", "/signalen/signal-1", "/ontwikkelingen/transitieradar", "/summary/3-9-november-2026-a1b2c3", "/data/graaf", "/beheer"):
            with self.subTest(path=path):
                self.assertTrue(router.dispatch("GET", Request(handler=handler, path=path, raw_query="")))
        self.assertEqual(set(sent), {(200, "text/html", True)})
        self.assertFalse(router.dispatch("GET", request("/onbekend")))


class ErrorResponseTest(unittest.TestCase):
    def status(self, error):
        response = error_response(error)
        return None if response is None else response[0]

    def test_family_maps_to_status(self):
        self.assertEqual(self.status(StepValidationError("x")), 400)
        self.assertEqual(self.status(StorageValidationError("x")), 400)
        self.assertEqual(self.status(ValueError("x")), 400)
        self.assertEqual(self.status(StepBudgetError("x")), 409)
        self.assertEqual(self.status(StorageBudgetError("x")), 409)
        self.assertEqual(self.status(StorageConflictError("x")), 409)
        self.assertEqual(self.status(ProcessingBusyError("x")), 409)
        self.assertEqual(self.status(StepError("x")), 503)
        self.assertEqual(self.status(StorageError("x")), 503)
        self.assertEqual(self.status(OSError("x")), 500)
        self.assertIsNone(error_response(KeyError("x")))

    def test_uncertain_transport_keeps_run_and_diagnosis(self):
        status, payload = error_response(StepTransportUncertain("onzeker", "run-1", {"category": "transport_error"}))
        self.assertEqual(status, 502)
        self.assertEqual(payload, {"status": "uncertain", "run_id": "run-1", "error": "onzeker", "provider_diagnosis": {"category": "transport_error"}})


if __name__ == "__main__":
    unittest.main()
