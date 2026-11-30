// Cloudflare Pages Function: /api/* → publieke ingang op de VPS (Tailscale Funnel /api → 127.0.0.1:8131).
// Ieder verzoek krijgt een HS256-handtekening die de VPS controleert (src/radar_app/server.py).
// Het geheim staat alleen in Cloudflare en in de VPS-omgeving, nooit in Git of in de browser.
const ORIGIN = 'https://radar-vps.voorbeeld.ts.net';
const ISSUER = 'radar-public-proxy';
const SIGN_HEADER = 'X-Radar-Proxy-Sign';
const encoder = new TextEncoder();

const base64url = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes)))
  .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

export async function signProxyRequest(secret, now = Date.now()) {
  const header = base64url(encoder.encode(JSON.stringify({alg: 'HS256', typ: 'JWT'})));
  const payload = base64url(encoder.encode(JSON.stringify({iss: ISSUER, exp: Math.floor(now / 1000) + 60})));
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret), {name: 'HMAC', hash: 'SHA-256'}, false, ['sign']);
  const signature = await crypto.subtle.sign('HMAC', key, encoder.encode(`${header}.${payload}`));
  return `${header}.${payload}.${base64url(signature)}`;
}

const answer = (status, error) => new Response(JSON.stringify({error}), {
  status, headers: {'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store'},
});

export async function onRequest({request, env}) {
  const url = new URL(request.url);
  if (url.pathname === '/api/admin' || url.pathname.startsWith('/api/admin/')) {
    return answer(401, 'Beheer is alleen beschikbaar op de besloten link.');
  }
  if (request.method !== 'GET' && request.method !== 'POST') return answer(405, 'Aanvraag niet toegestaan.');
  // Zelfde volgorde als de VPS (src/radar_app/configuration.py): de oude naam blijft werken tot Cloudflare is hernoemd.
  // trim(): een regeleinde of spatie uit het plakken van het geheim mag de handtekening niet breken (de VPS knipt ook).
  const secret = String(env.RADAR_PUBLIC_PROXY_SECRET || env.RADAR_NETLIFY_PROXY_SECRET || '').trim();
  if (!secret) return answer(503, 'De koppeling met de onderzoeksserver is niet ingesteld.');
  // Stuur alleen de headers door die de publieke ingang gebruikt; cookies en andere headers blijven hier.
  const headers = new Headers({[SIGN_HEADER]: await signProxyRequest(secret), Accept: 'application/json'});
  for (const name of ['Content-Type', 'X-Radar-Request-Id']) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const body = request.method === 'POST' ? await request.arrayBuffer() : undefined;
  let upstream;
  const started = Date.now();
  try {
    upstream = await fetch((env.RADAR_ORIGIN || ORIGIN) + url.pathname + url.search, {method: request.method, headers, body, redirect: 'manual'});
  } catch {
    return answer(502, 'De onderzoeksserver is nu niet bereikbaar. Probeer later opnieuw.');
  }
  // Server-Timing laat zien waar de tijd blijft: vps = hele weg naar de VPS en terug tot de eerste bytes,
  // app = tijd die de VPS zelf nodig had. Het verschil is netwerk (Funnel) en opzetten van de verbinding.
  const timing = [upstream.headers.get('Server-Timing'), `vps;dur=${Date.now() - started}`].filter(Boolean).join(', ');
  return new Response(upstream.body, {status: upstream.status, headers: {
    'Content-Type': upstream.headers.get('Content-Type') || 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Server-Timing': timing,
  }});
}
