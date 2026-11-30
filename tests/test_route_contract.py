"""Schermen en routes horen bij elkaar.

Ieder `/api/`-pad dat een schermbestand noemt, heeft een route op de server.
Een scherm dat een verdwenen route aanroept, faalt hier en niet pas in de browser.
Iedere route heeft een scherm, of staat met een reden in `ZONDER_SCHERM`.
De openbare poort laat alleen paden door die een route hebben.
"""

import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from src.radar_app.http_routes import Router
from src.radar_app.public_gateway import GET_ROUTES, HUMAN_ROUTES, IDENT, POST_ROUTES
from src.radar_app.server_routes import register_routes

APP_DIR = Path(__file__).parents[1] / "src" / "radar_app"
# De openbare gateway beantwoordt dit pad zelf; het bereikt de routetabel niet.
BUITEN_DE_ROUTETABEL = {"/api/public-jobs/*"}
# Een scherm noemt dit pad alleen om te vragen of een adres bij de API hoort.
GEEN_AANROEP = {"/api/"}

EVENTS = "Events en identiteiten: de code blijft, een scherm is er niet."
SCRIPT = "Een script roept deze route aan."
TEST = "Hulp voor tests."
ONGEBRUIKT = "Geen scherm en geen script gebruikt deze route."
ZONDER_SCHERM = {
    "GET /api/health": "De uitrol en de controle van de openbare site vragen dit op.",
    "GET /api/research/signal-cards": SCRIPT,
    "POST /api/research/signal-card-runs": SCRIPT,
    "POST /api/research/source-inventory": SCRIPT,
    "POST /api/research/baselines/demo": TEST,
    "POST /api/research/test-content": TEST,
    "GET /api/research/canonical-events": EVENTS,
    "GET /api/research/canonical-events/{event_id*}": EVENTS,
    "POST /api/research/canonical-events/{event_id*}/merge": EVENTS,
    "POST /api/research/canonical-events/{event_id*}/split": EVENTS,
    "GET /api/research/entity-mentions": EVENTS,
    "POST /api/research/entity-mentions/{mention_id*}/candidate": EVENTS,
    "POST /api/research/entity-mentions/{mention_id*}/confirm": EVENTS,
    "POST /api/research/entity-mentions/{mention_id*}/detach": EVENTS,
    "GET /api/research/event-link-proposals": EVENTS,
    "POST /api/research/event-linking": EVENTS,
    "GET /api/research/event-linking-runs": EVENTS,
    "GET /api/research/event-reassessment-marks": EVENTS,
    "GET /api/research/identities": EVENTS,
    "POST /api/research/identities": EVENTS,
    "POST /api/research/identities/merge": EVENTS,
    "POST /api/research/identities/split": EVENTS,
    "GET /api/research/identities/{identity_id*}": EVENTS,
    "POST /api/research/identities/{identity_id*}/aliases": EVENTS,
    "POST /api/research/identities/{identity_id*}/versions": EVENTS,
    "GET /api/research/identity-reassessment-marks": EVENTS,
    "GET /api/research/review-reassessment-marks": EVENTS,
    "GET /api/research/objects/{key*}": EVENTS,
    "GET /api/admin/context/questions": ONGEBRUIKT,
    "POST /api/research/article-batches": ONGEBRUIKT,
    "GET /api/research/article-batches/{batch_id*}": ONGEBRUIKT,
    "POST /api/research/article-batches/{batch_id*}/resume": ONGEBRUIKT,
    "GET /api/research/briefing-lab/{baseline_id}/dossier": ONGEBRUIKT,
    "GET /api/research/briefing-lab/{baseline_id}/runs": ONGEBRUIKT,
    "POST /api/research/briefing-lab/{baseline_id}/schrijf": ONGEBRUIKT,
}
_LITERAL = re.compile(r"""(['"`])(/api/[^'"`\s?]*)""")
_INVULLING = re.compile(r"\$\{[^}]*\}")


def schermpaden() -> dict[str, set[str]]:
    """Per `/api/`-pad de schermbestanden die het noemen. Een invulling `${...}` wordt `*`.

    Een pad dat op `/` eindigt of midden in een invulling stopt, is een begin: het vervolg komt uit de code.
    """
    paden: dict[str, set[str]] = {}
    for bestand in sorted(APP_DIR.glob("*.js")) + sorted(APP_DIR.glob("*.html")):
        for _, pad in _LITERAL.findall(bestand.read_text(encoding="utf-8")):
            pad = _INVULLING.sub("*", pad).split("${")[0]
            paden.setdefault(pad, set()).add(bestand.name)
    return paden


_KEUZE = re.compile(r"\(\?:([^()]*)\)(\??)")


def toegelaten(regel: str) -> set[str]:
    """Ieder pad dat een regel van de openbare lijst toelaat, met `x` voor een id."""
    klaar, werk = set(), {regel.replace(IDENT, "x")}
    while werk:
        tekst = werk.pop()
        keuze = _KEUZE.search(tekst)
        if keuze is None:
            klaar.add(tekst)
        else:
            werk |= {tekst[:keuze.start()] + optie + tekst[keuze.end():] for optie in keuze.group(1).split("|") + ([""] if keuze.group(2) else [])}
    return klaar


def past(routepatroon: str, pad: str) -> bool:
    """Kan dit pad van een scherm bij deze route uitkomen? Vergelijkt per segment; `*` en `{naam}` passen op alles."""
    delen, routedelen = pad.strip("/").split("/"), routepatroon.strip("/").split("/")
    for positie, routedeel in enumerate(routedelen):
        if positie >= len(delen):
            return pad.endswith("/")
        if routedeel.endswith("*}"):
            return True
        if "{" not in routedeel and not re.fullmatch(re.escape(delen[positie]).replace(r"\*", ".*"), routedeel):
            return False
    return len(delen) == len(routedelen)


class RouteContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        router = register_routes(Router(), SimpleNamespace())
        cls.router = router
        cls.routes = sorted({route.pattern for route in router.routes})
        cls.aanroepen = sorted({f"{route.method} {route.pattern}" for route in router.routes if route.pattern.startswith("/api/")})
        cls.paden = schermpaden()

    def test_de_schermen_noemen_api_paden(self):
        self.assertGreater(len(self.paden), 50)

    def test_een_pad_past_alleen_op_zijn_eigen_route(self):
        self.assertTrue(past("/api/research/signals/{signal_id}/duiding", "/api/research/signals/*/duiding"))
        self.assertTrue(past("/api/research/groepen", "/api/research/groepen*"))
        self.assertTrue(past("/api/research/baselines/{key*}", "/api/research/baselines/"))
        self.assertFalse(past("/api/research/signals/{signal_id}/duiding", "/api/research/signals/*/triage"))
        self.assertFalse(past("/api/research/groepen", "/api/research/groepen/*"))
        self.assertFalse(past("/api/research/baselines/{key*}", "/api/research/baselines"))

    def test_ieder_pad_van_een_scherm_heeft_een_route(self):
        zonder = {pad: sorted(bestanden) for pad, bestanden in self.paden.items()
                  if pad not in BUITEN_DE_ROUTETABEL and not any(past(route, pad) for route in self.routes)}
        self.assertEqual(zonder, {})

    def test_iedere_route_heeft_een_scherm_of_een_reden(self):
        paden = [pad for pad in self.paden if pad not in GEEN_AANROEP]
        zonder = {aanroep for aanroep in self.aanroepen if not any(past(aanroep.split(" ", 1)[1], pad) for pad in paden)}
        self.assertEqual(zonder - set(ZONDER_SCHERM), set(),
                         "Deze route heeft geen scherm. Sluit haar aan, haal haar weg, of zet haar met een reden in ZONDER_SCHERM.")
        self.assertEqual(set(ZONDER_SCHERM) - zonder, set(),
                         "Deze route heeft nu een scherm of bestaat niet meer. Haal haar uit ZONDER_SCHERM.")

    def test_een_regel_van_de_openbare_lijst_laat_ieder_pad_toe(self):
        self.assertEqual(toegelaten(rf"/api/(?:a|b/(?:c|d))/{IDENT}(?:/e)?"), {"/api/a/x", "/api/a/x/e", "/api/b/c/x", "/api/b/c/x/e", "/api/b/d/x", "/api/b/d/x/e"})

    def test_de_openbare_poort_laat_alleen_paden_met_een_route_door(self):
        zonder = sorted(f"{methode} {pad}" for methode, lijst in (("GET", GET_ROUTES), ("POST", POST_ROUTES), ("POST", HUMAN_ROUTES))
                        for regel in lijst for pad in toegelaten(regel) if not any(self.router.matches(methode, pad)))
        self.assertEqual(zonder, [], "De openbare lijst in public_gateway.py noemt een pad zonder route. Haal het daar weg.")

    def test_een_besluit_van_een_mens_staat_ook_in_de_openbare_lijst(self):
        post = {pad for regel in POST_ROUTES for pad in toegelaten(regel)}
        self.assertEqual({pad for regel in HUMAN_ROUTES for pad in toegelaten(regel)} - post, set())


if __name__ == "__main__":
    unittest.main()
