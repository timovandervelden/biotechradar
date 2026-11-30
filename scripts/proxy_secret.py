"""Beheer het gedeelde proxygeheim tussen Cloudflare Pages en de VPS. Alleen standaardbibliotheek.

Draai dit op de VPS. De omgevingsfile van de service is de bron van het geheim:
Cloudflare bewaart een kopie. Gaan die twee uit elkaar lopen, dan meldt de pagina dat de beveiligde koppeling niet werkt (HTTP 403).

  python3 scripts/proxy_secret.py check    # test de VPS-kant: een zelf ondertekend verzoek moet lukken, een ongetekend niet
  python3 scripts/proxy_secret.py show     # druk alleen de waarde af, om in Cloudflare te plakken
  python3 scripts/proxy_secret.py rotate   # maak een nieuw geheim, sla het op, herstart de service

Opties: --env-file PAD (standaard ~/.config/biotech-radar-v5a-new-pipeline.env), --port N (standaard RADAR_PUBLIC_PORT of 8131).
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
from http.client import HTTPConnection
from pathlib import Path

ISSUER = "radar-public-proxy"
SIGN_HEADER = "X-Radar-Proxy-Sign"
SERVICE = "biotech-radar-v5a-new-pipeline.service"
NEW_NAME, OLD_NAME = "RADAR_PUBLIC_PROXY_SECRET", "RADAR_NETLIFY_PROXY_SECRET"
DEFAULT_ENV = Path.home() / ".config" / "biotech-radar-v5a-new-pipeline.env"


def parse_env(text):
    """Leest KEY=waarde zoals systemd EnvironmentFile: commentaarregels weg, omringende aanhalingstekens weg."""
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in "#;" or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def read_secret(env_file):
    """Zelfde volgorde als src/radar_app/configuration.py: de nieuwe naam gaat voor, dan de oude."""
    values = parse_env(Path(env_file).read_text(encoding="utf-8"))
    for name in (NEW_NAME, OLD_NAME):
        value = values.get(name, "").strip()
        if value:
            return name, value
    return None, None


def sign(secret, now=None):
    """Zelfde token als functions/api/[[path]].js: HS256, uitgever radar-public-proxy, 60 seconden geldig."""
    b64 = lambda raw: base64.urlsafe_b64encode(raw).decode().rstrip("=")
    header = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = b64(json.dumps({"iss": ISSUER, "exp": int(time.time() if now is None else now) + 60}, separators=(",", ":")).encode())
    digest = hmac.new(secret.encode("utf-8"), f"{header}.{payload}".encode("ascii"), hashlib.sha256).digest()
    return f"{header}.{payload}.{b64(digest)}"


def request(port, path, token=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("GET", path, headers={SIGN_HEADER: token} if token else {})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def check(env_file, port):
    name, secret = read_secret(env_file)
    if not secret:
        print(f"FOUT: {env_file} bevat geen {NEW_NAME} en geen {OLD_NAME}. Draai 'rotate'.")
        return 1
    print(f"Geheim gelezen uit {env_file} ({name}, {len(secret)} tekens).")
    try:
        signed, body = request(port, "/api/public-info", sign(secret))
        unsigned, _ = request(port, "/api/public-info")
    except OSError as error:
        print(f"FOUT: de openbare ingang op 127.0.0.1:{port} antwoordt niet ({error}).")
        print(f"      Controleer: systemctl --user status {SERVICE}")
        return 1
    ok = True
    if signed == 200:
        print(f"OK: een ondertekend verzoek wordt geaccepteerd (commit {json.loads(body).get('revision', '?')[:7]}).")
    else:
        ok = False
        reason = json.loads(body).get("reden") if body[:1] == b"{" else None
        print(f"FOUT: een ondertekend verzoek geeft {signed}{f' ({reason})' if reason else ''}. De service draait met een ander geheim dan dit bestand. Herstart de service.")
    if unsigned == 403:
        print("OK: een verzoek zonder handtekening wordt geweigerd.")
    else:
        ok = False
        print(f"FOUT: een verzoek zonder handtekening geeft {unsigned} in plaats van 403. Staat RADAR_PUBLIC_DIRECT op true? Zie stap 5 in docs/agents/publiek-stappenplan.md.")
    if ok:
        print("De VPS-kant klopt. Geeft de pagina toch 403, dan staat in Cloudflare een andere waarde. Draai 'show' en zet die in Cloudflare.")
    return 0 if ok else 1


def show(env_file):
    name, secret = read_secret(env_file)
    if not secret:
        print(f"FOUT: {env_file} bevat geen {NEW_NAME} en geen {OLD_NAME}.", file=sys.stderr)
        return 1
    print(f"Naam in dit bestand: {name}. Zet in Cloudflare de waarde hieronder, zonder de naam en zonder aanhalingstekens.", file=sys.stderr)
    print(secret)
    return 0


def rotate(env_file, restart):
    path = Path(env_file)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    kept = [line for line in lines if line.split("=", 1)[0].strip() not in (NEW_NAME, OLD_NAME)]
    secret = secrets.token_urlsafe(32)
    kept.append(f"{NEW_NAME}={secret}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".nieuw")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write("\n".join(kept) + "\n")
    os.replace(temporary, path)
    print(f"Nieuw geheim opgeslagen in {path} als {NEW_NAME}. De oude naam is verwijderd.")
    if restart:
        result = subprocess.run(["systemctl", "--user", "restart", SERVICE], capture_output=True, text=True)
        if result.returncode:
            print(f"FOUT: herstarten mislukt: {result.stderr.strip()}\n      Herstart met de hand: systemctl --user restart {SERVICE}")
            return 1
        print(f"Service herstart: {SERVICE}.")
    print("\nZet nu in Cloudflare (biotechradar → Settings → Variables and Secrets → Production):")
    print(f"  {NEW_NAME} = {secret}")
    print(f"  Verwijder {OLD_NAME} als die er nog staat. Start daarna een nieuwe build (Deployments → Retry deployment).")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("check", "show", "rotate"))
    parser.add_argument("--env-file", default=str(DEFAULT_ENV))
    parser.add_argument("--port", type=int, default=int(os.environ.get("RADAR_PUBLIC_PORT") or 8131))
    parser.add_argument("--no-restart", action="store_true", help="rotate: herstart de service niet")
    args = parser.parse_args(argv)
    if args.command == "check":
        return check(args.env_file, args.port)
    if args.command == "show":
        return show(args.env_file)
    return rotate(args.env_file, not args.no_restart)


if __name__ == "__main__":
    raise SystemExit(main())
