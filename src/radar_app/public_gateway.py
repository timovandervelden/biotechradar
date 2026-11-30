"""Loopback-only public transport. One active server owns each SQLite ledger.

The injected validator accepts (x_nf_sign, secret). Upstream is a (host, port)
pair or an http:// origin.
The ledger never replays a request whose upstream outcome is uncertain.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
import hmac
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
import threading
import logging
import time
from urllib.parse import unquote, urlsplit
from uuid import UUID, uuid4

from .pages import LOSSE_PAGINAS, SCRIPTS, is_page

log = logging.getLogger(__name__)

BODY_LIMIT, RESPONSE_LIMIT = 1024 * 1024, 8 * 1024 * 1024
IDENT = r"[A-Za-z0-9_:-]+"
GET_ROUTES = (
    r"/api/(?:health|ai-overview|transitiekaart)",
    r"/api/research/(?:source-overview|source-articles|signal-cards|reviews|review-reassessment-marks|"
    r"canonical-events|signal-triage/catalog|"
    r"identities|entity-mentions|event-link-proposals|event-linking-runs|event-reassessment-marks)",
    rf"/api/research/(?:signal-card-runs|objects|jobs|canonical-events|identities)/{IDENT}",
    rf"/api/research/inspections/(?:signal_card|event_mention)/{IDENT}",
    r"/api/research/(?:intake-overview|intake-articles|intake/scope-procedure|intake/feed|intake/article|signal-feed|daily-intake)",
    rf"/api/research/intake/jev-runs/{IDENT}",
    r"/api/research/placements",
    r"/api/research/groepen",
    r"/api/research/onder-radar/vensters",
    r"/api/research/beleid",
    r"/api/research/followed-developments",
    r"/api/research/briefing-lab/(?:overzicht|briefing|bijlage)",
    r"/api/research/companies",
    rf"/api/research/companies/{IDENT}",
    r"/api/research/technologies",
    rf"/api/research/technologies/{IDENT}",
    r"/api/research/graph-lab(?:/nieuwkomers)?",
)
POST_ROUTES = (
    r"/api/research/(?:reviews|signal-triage/labels)",
    r"/api/research/placements/(?:check|decisions|same-event)",
    rf"/api/research/groepen/{IDENT}/(?:vraag-voorstel|hang-onder|parkeer|heropen|wijs-af)",
    r"/api/research/onder-radar/oordeel",
    r"/api/research/beleid/deel-in",
    rf"/api/research/beleid/{IDENT}/oordeel",
    r"/api/research/followed-developments/(?:propose|retire-demo|define-missing|bepaal-opgaven|bepaal-beleid|bereid-briefing)",
    rf"/api/research/followed-developments/{IDENT}/(?:validate|edit|retire|voeg-samen|beschrijf|bakscore|bepaal-opgaven)",
    r"/api/research/briefing-lab/briefing(?:/schatting)?",
)
# Human decisions without a model call. They get their own, wider limit so clicks never wait for model runs.
HUMAN_ROUTES = (
    r"/api/research/(?:reviews|signal-triage/labels|placements/(?:decisions|same-event))",
    rf"/api/research/groepen/{IDENT}/(?:hang-onder|parkeer|heropen|wijs-af)",
    r"/api/research/onder-radar/oordeel",
    rf"/api/research/beleid/{IDENT}/oordeel",
    rf"/api/research/followed-developments/{IDENT}/(?:validate|edit|retire|voeg-samen)",
    r"/api/research/briefing-lab/briefing/schatting",  # telt de invoer, geen modelaanroep
)
LIMITS = {True: (2, 30), False: (8, 300)}  # model route: (running, per hour)
# Direct mode: the gateway also serves the public UI from this checkout, so page and API share one SHA.
UI_PAGES = {"/": "index.html", **LOSSE_PAGINAS}
UI_DIR = Path(__file__).resolve().parent
UI_MARKER = b'<script src="/public-access.js"></script>'
UI_FLAG = b'<script>window.RADAR_PUBLIC_ENTRY = true;</script>' + UI_MARKER
UNCERTAIN = {"status": "uncertain", "error":
             "De uitkomst is niet beschikbaar of onzeker. Controleer de backend; geen automatische herhaling."}


def _json(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def create_public_gateway(*, address, upstream, secret, state_path, signature_validator, revision="unknown", direct=False,
                          signature_problem=None):
    """Create a server; caller owns serve_forever(), shutdown() and server_close().

    direct=True: no proxy in front (Tailscale Funnel or a tunnel). No proxy signature;
    the gateway serves the public UI itself. Route list and limits stay the same.
    signature_problem(token, secret) is optional: it returns a short cause code (never the secret) that a 403 shows as `reden`.
    """
    if address[0] != "127.0.0.1" or not secret or not (direct or callable(signature_validator)):
        raise ValueError("Gebruik 127.0.0.1, een geheim en een handtekeningcontrole.")
    if isinstance(upstream, str):
        origin = urlsplit(upstream)
        if origin.scheme != "http" or not origin.hostname or origin.path not in ("", "/") or origin.query or origin.fragment or origin.username:
            raise ValueError("Upstream moet een HTTP-origin zonder pad zijn.")
        upstream = (origin.hostname, origin.port or 80)
    lock = threading.RLock()
    get_slots = threading.BoundedSemaphore(16)
    post_slots = {model: threading.BoundedSemaphore(running) for model, (running, _hourly) in LIMITS.items()}
    Path(state_path).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def ledger():
        with lock, closing(sqlite3.connect(state_path, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA secure_delete=ON")
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS public_jobs (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, "
                           "created REAL NOT NULL, status TEXT NOT NULL, ephemeral INTEGER NOT NULL, code INTEGER, response BLOB, "
                           "model INTEGER NOT NULL DEFAULT 1)")
                if "model" not in {row[1] for row in db.execute("PRAGMA table_info(public_jobs)")}:
                    db.execute("ALTER TABLE public_jobs ADD COLUMN model INTEGER NOT NULL DEFAULT 1")
                db.execute("UPDATE public_jobs SET status='uncertain',code=NULL,response=NULL "
                           "WHERE status!='uncertain' AND created<?", (time.time() - 86400,))
                yield db

    with ledger() as db:
        db.execute("UPDATE public_jobs SET status='uncertain', code=NULL, response=NULL "
                   "WHERE status='running' OR ephemeral=1")

    def forward(method, path, body=None):
        connection = HTTPConnection(*upstream, timeout=15 if method == "GET" else 600)
        try:
            connection.request(method, path, body=body, headers={
                "X-Radar-Public-Request": secret, "Origin": "https://biotechradar.pages.dev",
                "Content-Type": "application/json", "Accept": "application/json"})
            response = connection.getresponse()
            data = response.read(RESPONSE_LIMIT + 1)
            if len(data) > RESPONSE_LIMIT:
                raise ValueError("Antwoord te groot")
            expected = response.getheader("Content-Length")
            if expected is not None and int(expected) != len(data):
                raise ValueError("Onvolledig antwoord")
            json.loads(data)
            return response.status, data
        finally:
            connection.close()

    def work(key, path, body, slot):
        code, data, status = 503, _json(UNCERTAIN), "uncertain"
        try:
            code, data = forward("POST", path, body)
            status = "done"
        except (OSError, HTTPException, ValueError):
            pass
        except Exception:
            log.exception("Publieke taak %s faalde onverwacht", key)
        try:
            with ledger() as db:
                db.execute("UPDATE public_jobs SET status=?,code=?,response=? WHERE id=? AND status='running'",
                           (status, code, data, key))
        finally:
            slot.release()

    def saved(row):
        if row["status"] == "running":
            return 202, _json({"public_job_id": row["id"], "status": "running"})
        if row["status"] == "uncertain":
            return 503, _json(UNCERTAIN)
        return row["code"], row["response"]

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, *args):
            pass  # Request URLs and headers may contain private context.

        def send(self, code, data, content_type="application/json; charset=utf-8", cache="no-store", timing=None):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", cache)
            if timing is not None:
                self.send_header("Server-Timing", f"app;dur={timing}")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                self.wfile.write(data)
            except OSError:
                pass  # Accepted work survives a disconnected public client.

        def error(self, code, message):
            self.send(code, _json({"error": message}))

        def send_error(self, code, message=None, explain=None):
            self.error(405 if code == 501 else code, "Aanvraag niet toegestaan.")

        def do_GET(self):
            self.handle_request()

        def do_POST(self):
            self.handle_request()

        def handle_request(self):
            try:
                self.dispatch()
            except (OSError, HTTPException, sqlite3.Error):
                self.send(503, _json(UNCERTAIN))
            except ValueError:
                self.error(400, "Ongeldige aanvraag.")

        def static(self, path):
            if path == "/release.json":
                return self.send(200, _json({"revision": revision}))
            page = UI_PAGES.get(path) or ("index.html" if is_page(path) else None)
            if page:
                html = (UI_DIR / page).read_bytes()
                if html.count(UI_MARKER) != 1:
                    return self.error(503, "Publieke pagina niet beschikbaar.")
                return self.send(200, html.replace(UI_MARKER, UI_FLAG), "text/html; charset=utf-8", "no-cache")
            return self.send(200, (UI_DIR / SCRIPTS[path]).read_bytes(), "text/javascript; charset=utf-8", "no-cache")

        def dispatch(self):
            parsed = urlsplit(self.path)
            path = unquote(parsed.path)
            if (direct and self.command == "GET" and not parsed.scheme and not parsed.netloc
                    and (parsed.path in {"/release.json", *UI_PAGES, *SCRIPTS} or is_page(parsed.path))):
                return self.static(parsed.path)
            if (parsed.scheme or parsed.netloc or parsed.fragment or not self.path.startswith("/api/")
                    or any(ord(c) < 33 for c in self.path) or "%" in path or "\\" in path
                    or any(part in (".", "..", "") for part in path.split("/")[1:])
                    or re.search(r"%2f|%5c", parsed.path, re.I)):
                return self.error(403, "Pad niet toegestaan.")
            tokens = self.headers.get_all("X-Radar-Proxy-Sign", [])
            try:
                valid = direct or (len(tokens) == 1 and signature_validator(tokens[0], secret))
            except Exception:
                log.exception("Controle van de proxyhandtekening faalde onverwacht")
                valid = False
            if not valid:
                reason = None
                if len(tokens) > 1:
                    reason = "meerdere_handtekeningen"
                elif signature_problem:
                    try:
                        reason = signature_problem(tokens[0] if tokens else None, secret)
                    except Exception:
                        log.exception("Reden van een afgewezen proxyhandtekening onbekend")
                        reason = None
                return self.send(403, _json({"error": "De beveiligde koppeling met de onderzoeksserver werkt nu niet. Probeer het later opnieuw.", "reden": reason}))
            if self.command == "GET" and path == "/api/public-info":
                return self.send(200, _json({"revision": revision}))
            if self.command == "GET" and path.startswith("/api/public-jobs/"):
                try:
                    key = str(UUID(path.removeprefix("/api/public-jobs/")))
                except ValueError:
                    return self.error(404, "Taak niet gevonden.")
                with ledger() as db:
                    row = db.execute("SELECT * FROM public_jobs WHERE id=?", (key,)).fetchone()
                    result = saved(row) if row else (404, _json({"error": "Taak niet gevonden."}))
                return self.send(*result)
            routes = GET_ROUTES if self.command == "GET" else POST_ROUTES
            if not any(re.fullmatch(route, path) for route in routes):
                return self.error(403, "Route niet beschikbaar voor publieke toegang.")
            if self.command == "GET":
                if not get_slots.acquire(blocking=False):
                    return self.error(429, "Maximaal 16 gelijktijdige leesaanvragen.")
                started = time.monotonic()
                try:
                    result = forward("GET", self.path)
                except (OSError, HTTPException, ValueError):
                    result = 503, _json(UNCERTAIN)
                finally:
                    get_slots.release()
                return self.send(*result, timing=round((time.monotonic() - started) * 1000))
            lengths = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or not lengths[0].isdigit():
                return self.error(400, "Eén geldige Content-Length vereist.")
            length = int(lengths[0])
            if length > BODY_LIMIT:
                return self.error(413, "Aanvraag groter dan 1 MB.")
            body = self.rfile.read(length)
            try:
                payload = json.loads(body)
                if len(body) != length or not isinstance(payload, dict):
                    raise ValueError()
            except ValueError:
                return self.error(400, "Stuur een volledig JSON-object.")
            keys = self.headers.get_all("X-Radar-Request-Id", [])
            try:
                if len(keys) > 1:
                    raise ValueError()
                key = str(UUID(keys[0])) if keys else str(uuid4())
            except ValueError:
                return self.error(400, "X-Radar-Request-Id moet een UUID zijn.")
            model = not any(re.fullmatch(route, path) for route in HUMAN_ROUTES)
            running_limit, hourly_limit = LIMITS[model]
            slot = post_slots[model]
            fingerprint = hmac.new(secret.encode(), self.path.encode() + b"\0" + body, sha256).hexdigest()
            with ledger() as db:
                row = db.execute("SELECT * FROM public_jobs WHERE id=?", (key,)).fetchone()
                if row:
                    result = saved(row) if row["fingerprint"] == fingerprint else (409, _json({"error": "Taak-ID heeft andere invoer of route."}))
                elif (db.execute("SELECT count(*) FROM public_jobs WHERE status='running' AND model=?", (int(model),)).fetchone()[0] >= running_limit
                      or db.execute("SELECT count(*) FROM public_jobs WHERE created>? AND model=?",
                                    (time.time() - 3600, int(model))).fetchone()[0] >= hourly_limit
                      or not slot.acquire(blocking=False)):
                    result = 429, _json({"error": "Publieke limiet bereikt. Probeer later opnieuw."})
                else:
                    db.execute("INSERT INTO public_jobs (id, fingerprint, created, status, ephemeral, model) VALUES (?,?,?,'running',0,?)",
                               (key, fingerprint, time.time(), int(model)))
                    result = None
            if result is not None:
                return self.send(*result)
            threading.Thread(target=work, args=(key, self.path, body, slot), daemon=True).start()
            self.send(202, _json({"public_job_id": key, "status": "running"}))

    return ThreadingHTTPServer(address, Handler)
