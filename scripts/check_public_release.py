"""Herhaalbare, alleen-lezen controle van de openbare Cloudflare Pages-route.

Foutgevallen: statische oude pagina, ontbrekende API, afwijkende versies,
geen echte kaarten, openbaar beheer of ongetekende toegang tot de VPS.
Gebruik: python scripts/check_public_release.py [--site URL] [--artifact PATH] [--markdown PATH]
"""
import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


# Cloudflare weigert de standaardnaam Python-urllib met 403; gebruik een eigen naam.
USER_AGENT = 'Mozilla/5.0 (compatible; biotechradar-release-check/1.0)'


def get(url):
    """Geeft (status, body, content-type, meting). De meting bevat de duur in ms en de Server-Timing van de Function."""
    started = time.monotonic()
    try:
        with urlopen(Request(url, headers={'Cache-Control': 'no-cache', 'User-Agent': USER_AGENT}), timeout=20) as r:
            body = r.read()
            return r.status, body, r.headers.get('Content-Type', ''), measure(started, r.headers, body)
    except HTTPError as e:
        body = e.read()
        return e.code, body, e.headers.get('Content-Type', ''), measure(started, e.headers, body)
    except (URLError, OSError):
        return 0, b'', '', measure(started, {}, b'')


def measure(started, headers, body):
    return {'ms': round((time.monotonic() - started) * 1000), 'kb': round(len(body) / 1024, 1),
            'server_timing': headers.get('Server-Timing') if headers else None}


# Wat een 403 of 503 op de API betekent en wat je eraan doet. De sleutel is de `reden` uit de VPS-ingang.
PROXY_HINTS = {
    'geheim_wijkt_af': 'Het geheim in Cloudflare is niet hetzelfde als op de VPS. Draai op de VPS "python3 scripts/proxy_secret.py show" en zet die waarde in Cloudflare (Production, naam RADAR_PUBLIC_PROXY_SECRET). Start daarna een nieuwe build.',
    'handtekening_ontbreekt': 'De pagina stuurt geen handtekening mee. Controleer de Function en de build (functions/api/[[path]].js).',
    'verlopen_klok_wijkt_af': 'De klok van de VPS loopt meer dan een minuut af van Cloudflare. Controleer de tijdsynchronisatie op de VPS (timedatectl).',
    'uitgever_onbekend': 'De handtekening heeft een andere uitgever dan de VPS verwacht. Publiceer de pagina opnieuw vanaf main.',
    'te_lang_geldig': 'De handtekening is langer geldig dan 5 minuten. Publiceer de pagina opnieuw vanaf main.',
    'handtekening_onleesbaar': 'De VPS kan de handtekening niet lezen. Publiceer de pagina opnieuw vanaf main.',
    'geen_geheim_op_server': 'De VPS heeft geen geheim. Draai op de VPS "python3 scripts/proxy_secret.py rotate".',
    'meerdere_handtekeningen': 'Het verzoek bevat meer dan één handtekening. Controleer of een proxy een header toevoegt.',
}
SLOW_MS = 8000


def timing_ms(server_timing, name):
    """Lees één waarde uit een Server-Timing-header, bijvoorbeeld 'app;dur=125, vps;dur=300'."""
    match = re.search(rf'(?:^|,)\s*{name};dur=(\d+)', server_timing or '')
    return int(match.group(1)) if match else None


def render_markdown(result):
    """Korte samenvatting voor de GitHub-run: wat niet klopt, met advies, en waar de laadtijd blijft."""
    ok = result['passed']
    lines = [f"## Openbare route: {'in orde' if ok else 'STORING'}", f"{result['site']} · {result['checked_at']}", '']
    bad = [c for c in result['checks'] if not c['passed']]
    if bad:
        lines.append('### Wat niet klopt')
        for c in bad:
            cause = f" ({c['cause']})" if c.get('cause') else ''
            lines.append(f"- **{c['name']}**{cause}{': ' + c['hint'] if c.get('hint') else ''}")
        lines.append('')
    lines += ['### Laadtijd', '- Totaal: gemeten vanaf de controle. VPS: Cloudflare naar de VPS en terug. App: tijd in de toepassing zelf.',
              '', '| Aanvraag | Totaal (ms) | VPS (ms) | App (ms) | Grootte (kB) |', '|---|---|---|---|---|']
    for path, m in result.get('timings', {}).items():
        if path.startswith('/api/admin'):
            continue
        cells = [m['ms'], timing_ms(m.get('server_timing'), 'vps'), timing_ms(m.get('server_timing'), 'app'), m['kb']]
        lines.append(f"| `{path.split('?')[0]}` | " + ' | '.join('-' if cell is None else str(cell) for cell in cells) + ' |')
    return '\n'.join(lines) + '\n'


def proxy_diagnosis(status, body):
    """Vertaal het antwoord van /api/public-info naar een oorzaak en een advies. None als de koppeling werkt."""
    if status == 200:
        return None
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        data = {}
    if status == 503 and 'niet ingesteld' in str(data.get('error', '')):
        return {'cause': 'geen_geheim_in_cloudflare', 'hint': 'Cloudflare mist het geheim onder Production. Zet RADAR_PUBLIC_PROXY_SECRET (waarde: "python3 scripts/proxy_secret.py show" op de VPS) en start een nieuwe build.'}
    if status == 403 and data.get('reden'):
        return {'cause': data['reden'], 'hint': PROXY_HINTS.get(data['reden'], 'Onbekende reden van de VPS.')}
    if status == 403:
        return {'cause': 'handtekening_geweigerd', 'hint': 'De VPS weigert de handtekening zonder reden (oude versie). Wacht op de VPS-update of draai op de VPS "python3 scripts/proxy_secret.py check".'}
    if status == 502:
        return {'cause': 'vps_onbereikbaar', 'hint': 'De VPS of de Funnel /api staat uit. Zie "Storingen" in docs/agents/publiek-stappenplan.md.'}
    return {'cause': f'http_{status}', 'hint': 'Onverwachte HTTP-status van de openbare API.'}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--site', default='https://biotechradar.pages.dev')
    p.add_argument('--expect', help='verwachte Git-SHA')
    p.add_argument('--artifact', type=Path)
    p.add_argument('--markdown', type=Path, help='schrijf een samenvatting in Markdown, bijvoorbeeld naar $GITHUB_STEP_SUMMARY')
    args = p.parse_args()
    checks = []
    def check(name, passed, **details):
        checks.append(dict(name=name, passed=bool(passed), **details))
    status, body, _, _ = get(args.site + '/')
    check('current_interactive_frontend', status == 200 and b'public-access.js' in body
          and b'RADAR_PUBLIC_ENTRY = true' in body, status=status)
    # Een paginapad (/data/bronnen) geeft dezelfde radar; Cloudflare Pages valt voor onbekende paden terug op index.html.
    status, body, _, _ = get(args.site + '/data/bronnen')
    check('page_path_serves_frontend', status == 200 and b'RADAR_PUBLIC_ENTRY = true' in body, status=status)
    versions, timings = {}, {}
    # De laatste twee zijn de aanvragen die de pagina Signalen bij het openen doet; hun duur is de wachttijd van de gebruiker.
    for path in ['/release.json', '/api/public-info', '/api/research/signal-cards?limit=100',
                 '/api/research/signal-triage/catalog', '/api/research/signal-feed?basis=published&sort=nl_first&limit=50&offset=0',
                 '/api/admin', '/api/admin/execution/versions']:
        status, body, content_type, timing = get(args.site + path)
        timings[path] = timing
        if path.startswith('/api/admin'):
            check('admin_denied_' + path, status in (401, 403), status=status)
            continue
        try:
            data = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            data = {}
        check('json_' + path, status == 200 and 'json' in content_type, status=status)
        if path == '/api/public-info':
            diagnosis = proxy_diagnosis(status, body)
            check('proxy_signature_accepted', diagnosis is None, status=status, **(diagnosis or {}))
        if path.endswith('info') or path.endswith('.json'):
            versions[path] = data.get('revision')
        elif 'signal-cards' in path:
            check('database_cards_present', bool(data.get('cards')), count=len(data.get('cards') or []))
        elif 'signal-feed' in path:
            check('signal_feed_fast_enough', status == 200 and timing['ms'] <= SLOW_MS, ms=timing['ms'], limit_ms=SLOW_MS, items=len(data.get('items') or []))
    check('frontend_backend_same_commit', bool(versions.get('/release.json')) and
          versions.get('/release.json') == versions.get('/api/public-info'), revisions=versions)
    if args.expect:
        check('expected_commit', versions.get('/api/public-info') == args.expect, expected=args.expect)
    if 'ts.net' not in args.site:
        status, _, _, _ = get('https://radar-vps.voorbeeld.ts.net/api/health')
        check('unsigned_origin_denied', status == 403, status=status,
              **({} if status == 403 else {'hint': 'De VPS-ingang is niet bereikbaar via de Funnel.' if status == 0 else
                 'De VPS accepteert verzoeken zonder handtekening. Volg stap 5 in docs/agents/publiek-stappenplan.md (public.conf).'}))
    result = dict(checked_at=datetime.now(timezone.utc).isoformat(), site=args.site,
                  passed=all(c['passed'] for c in checks), checks=checks, timings=timings)
    encoded = json.dumps(result, indent=2, ensure_ascii=False)
    print(encoded)
    if args.markdown:
        with args.markdown.open('a', encoding='utf-8') as handle:
            handle.write(render_markdown(result))
    if args.artifact:
        args.artifact.parent.mkdir(parents=True, exist_ok=True)
        args.artifact.write_text(encoded + '\n', encoding='utf-8')
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
