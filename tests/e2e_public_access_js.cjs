/* Isolated browser-adapter contract. Run: node --test tests/e2e_public_access_js.cjs */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const sourcePath = path.join(__dirname, '../src/radar_app/public_access.js');
const json = (body, status = 202) => new Response(JSON.stringify(body), {status, headers: {'Content-Type': 'application/json'}});
function setup({hostname = 'biotechradar.pages.dev', publicEntry = true, responses = [], storage = new Map(), timeout = false} = {}) {
  const calls = [], listeners = {}, elements = [];
  const element = tag => ({tag, children: [], style: {}, dataset: {}, textContent: '', setAttribute() {}, append(...nodes) { this.children.push(...nodes); }, prepend(...nodes) { this.children.unshift(...nodes); }, replaceChildren(...nodes) { this.children = nodes; }, addEventListener(name, fn) { this[name] = fn; }});
  const document = {readyState: 'loading', head: element('head'), body: element('body'), getElementById(id) { return elements.find(e => e.id === id); }, createElement(tag) { const e = element(tag); elements.push(e); return e; }, addEventListener(name, fn) { listeners[name] = fn; }};
  const original = async (...args) => { calls.push(args); const result = responses.shift(); if (typeof result === 'function') return result(...args); if (result instanceof Error) throw result; if (!result) throw new Error('Unexpected request'); return result; };
  const context = {location: {hostname, origin: `https://${hostname}`, href: `https://${hostname}/`}, document, fetch: original, URL, Request, Response, Headers, AbortController, crypto: require('node:crypto').webcrypto, sessionStorage: {getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value)}, setTimeout: (fn, ms) => setTimeout(fn, ms >= 900000 ? (timeout ? 5 : 10000) : 0), clearTimeout, Date, console};
  context.window = context;
  if (publicEntry) context.RADAR_PUBLIC_ENTRY = true;
  vm.runInNewContext(fs.readFileSync(sourcePath, 'utf8'), context);
  return {context, original, calls, storage, elements, ready: () => listeners.DOMContentLoaded?.()};
}
test('pages without the public flag leave fetch and DOM untouched', () => {
  for (const hostname of ['localhost', 'biotechradar.pages.dev', 'radar-vps.voorbeeld.ts.net']) {
    const s = setup({hostname, publicEntry: false}); assert.equal(s.context.fetch, s.original); assert.equal(s.elements.length, 0);
  }
});
test('GET including admin denial is untouched; later core GET works', async () => {
  const denied = json({error: 'Verboden'}, 403), core = json({cards: []}, 200);
  const s = setup({responses: [denied, core]}); const opts = {cache: 'no-store'};
  assert.equal(await s.context.fetch('/api/admin', opts), denied);
  assert.deepEqual(s.calls[0], ['/api/admin', opts]);
  assert.equal(await s.context.fetch('/api/research/signal-cards'), core);
});
test('POST polls gateway only, retains body/headers and returns original terminal response', async () => {
  const end = new Response('backend payload', {status: 201, headers: {'X-Test': 'kept'}});
  const s = setup({responses: [json({public_job_id: 'a/b', status: 'running'}), json({public_job_id: 'a/b', status: 'running'}), end]});
  assert.equal(await s.context.fetch('/api/research/action', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{"x":1}'}), end);
  const req = s.calls[0][0]; assert.equal(req.method, 'POST'); assert.equal(await req.text(), '{"x":1}');
  assert.match(req.headers.get('X-Radar-Request-Id'), /^[0-9a-f-]{36}$/);
  assert.equal(req.headers.get('Content-Type'), 'application/json');
  assert.equal(s.calls[1][0], '/api/public-jobs/a%2Fb'); assert.equal(s.calls.length, 3);
  assert.equal(end.status, 201); assert.equal(await end.text(), 'backend payload');
});
test('backend 202 with job_id passes through both directly and after gateway', async () => {
  for (const gateway of [false, true]) {
    const end = json({job_id: 'backend', status: 'running'});
    const s = setup({responses: [...(gateway ? [json({public_job_id: 'gateway', status: 'running'})] : []), end]});
    assert.equal(await s.context.fetch('/api/run', {method: 'POST'}), end); assert.equal(s.calls.length, gateway ? 2 : 1);
    assert.equal((await end.json()).job_id, 'backend');
  }
});
test('backend failure status and body pass through without retry', async () => {
  const end = json({error: 'Budget op'}, 429);
  const s = setup({responses: [json({public_job_id: 'g', status: 'running'}), end]});
  assert.equal(await s.context.fetch('/api/run', {method: 'POST'}), end); assert.equal(s.calls.length, 2);
});
test('network interruption never replays POST and retains recoverable id and path', async () => {
  const s = setup({responses: [json({public_job_id: 'recover', status: 'running'}), new Error('offline')]});
  await assert.rejects(s.context.fetch('/api/run', {method: 'POST'}), /onderbroken/i);
  assert.equal(s.calls.length, 2); assert.match([...s.storage.values()].join(''), /recover/); assert.match([...s.storage.values()].join(''), /\/api\/run/);
  const reload = setup({storage: s.storage, responses: [json({result: 'done'}, 200)]});
  reload.ready();
  const button = reload.elements.find(e => e.tag === 'button' && /status/i.test(e.textContent));
  assert.ok(button); await button.click(); assert.equal(reload.calls.length, 1); assert.equal(reload.calls[0][0], '/api/public-jobs/recover');
});
test('failed initial POST is sent once', async () => {
  const s = setup({responses: [new Error('offline')]});
  await assert.rejects(s.context.fetch('/api/run', {method: 'POST'}), /onderbroken/i); assert.equal(s.calls.length, 1);
});
test('15 minute deadline aborts a hung fetch', async () => {
  const s = setup({timeout: true, responses: [req => new Promise((resolve, reject) => req.signal.addEventListener('abort', () => reject(new Error('aborted'))))]});
  await assert.rejects(s.context.fetch('/api/run', {method: 'POST'}), /15 minuten/); assert.equal(s.calls.length, 1);
});
test('Request input supports caller cancellation without retry', async () => {
  const abort = new AbortController();
  const s = setup({responses: [req => { abort.abort(); return Promise.reject(new Error('aborted')); }]});
  await assert.rejects(s.context.fetch(new Request('https://biotechradar.pages.dev/api/run', {method: 'POST', signal: abort.signal})), /onderbroken/i); assert.equal(s.calls.length, 1);
});
test('cross-origin POST is untouched', async () => {
  const end = json({}, 200), s = setup({responses: [end]}), opts = {method: 'POST'};
  assert.equal(await s.context.fetch('https://other.test/api/run', opts), end); assert.deepEqual(s.calls[0], ['https://other.test/api/run', opts]);
});
test('blocking adapter script precedes the application script', () => {
  const html = fs.readFileSync(path.join(__dirname, '../src/radar_app/index.html'), 'utf8');
  assert.ok(html.indexOf('<script src="/public-access.js"></script>') >= 0);
  assert.ok(html.indexOf('<script src="/public-access.js"></script>') < html.indexOf('<script src="/radar.js"></script>'));
});
test('public UI keeps source reads and core routes, hides dynamic triage runs and shows test notice', () => {
  const s = setup(); s.ready();
  const css = s.elements.find(e => e.tag === 'style').textContent;
  assert.match(css, /\[data-run-triage\]/);
  for (const route of ['bronnen', 'cards', 'developments', 'summary']) assert.ok(!css.includes(`[data-view-nav="${route}"]`));
  const copy = s.elements.map(e => e.textContent).join(' ');
  assert.ok(copy.includes('Openbare testversie zonder login. Je werkt met gedeelde testgegevens. AI-uitkomsten zijn voorstellen.'));
});
