/*
 * Opslaan op Onder de radar (strook 2 en 3) en bij de signalen van een gevolgde ontwikkeling.
 *
 * Iedere test doet één handmatige stap in de browser, laadt de pagina opnieuw en
 * controleert twee dingen: de pagina toont de opgeslagen waarde, en de server
 * geeft die waarde terug via dezelfde GET-route die de pagina leest.
 *
 * Startset per test: de database gaat terug naar de demodata; daarna triage
 * (nep-Jev), de demo-ontwikkelingen als gevolgde ontwikkelingen en één toets
 * (nep-AI). Zo hangt geen test af van een andere.
 *
 * Starten: zie tests/e2e/README.md.
 *   RADAR_E2E_URL=http://127.0.0.1:8130/ RADAR_E2E_RESET_CMD=tests/e2e/reset_db.sh node --test tests/e2e/opslaan-onder-de-radar.e2e.cjs
 */
const {test, before, after, beforeEach, afterEach} = require('node:test');
const assert = require('node:assert/strict');
const {openBrowser, BASE, apiGet, resetDb, goNav} = require('./harness.cjs');

const post = async (path, body = {}) => {
  const response = await fetch(new URL(path, BASE), {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const data = await response.json();
  assert.ok(response.ok, `POST ${path} gaf HTTP ${response.status}: ${data.error || ''}`);
  return data;
};
const waitJob = async ({job_id: id}) => {
  for (let i = 0; id && i < 200; i++) {
    const job = await apiGet(`/api/research/jobs/${id}`);
    if (job.status === 'succeeded') return job.result;
    assert.notEqual(job.status, 'failed', job.error);
    await new Promise(resolve => setTimeout(resolve, 150));
  }
  assert.fail('de taak is niet klaar');
};
const prepare = async () => {
  resetDb();
  await waitJob(await post('/api/research/signal-triage/batch', {scope: 'untriaged'}));
  await post('/api/research/baselines/demo');
  await waitJob(await post('/api/research/placements/check', {scope: 'nieuw'}));
};

let browser, page, watch;
before(async () => { browser = await openBrowser(); });
after(async () => { await browser?.close(); });
beforeEach(async () => {
  await prepare();
  ({page, watch} = await browser.freshPage());
  await page.goto(BASE);
  await page.waitForLoadState('networkidle');
});
afterEach(async () => { watch.assertClean(); await page.context().close(); });

const loading = () => page.evaluate(() => [...document.querySelectorAll('[role=status],[aria-live]')]
  .filter(e => e.offsetParent && /laden\.\.\.|^\s*(kaart|ontwikkelingen) laden/i.test(e.textContent)).map(e => e.id || e.textContent.trim().slice(0, 40)));
const settle = async () => {
  await page.waitForLoadState('networkidle');
  for (let i = 0; i < 30 && (await loading()).length; i++) await page.waitForTimeout(200);
};
const go = async label => {
  await goNav(page, label);
  await settle();
};
const reload = async () => { await page.reload(); await settle(); };
// Een vraag om een reden (prompt) beantwoordt de test met deze tekst. Iedere andere dialoog blijft een fout.
const answerPrompts = text => {
  page.removeAllListeners('dialog');
  page.on('dialog', dialog => {
    if (dialog.type() === 'prompt') return dialog.accept(text).catch(() => {});
    watch.problems.push(`onverwachte dialoog: ${dialog.message()}`);
    return dialog.dismiss().catch(() => {});
  });
};

// Onder de radar: open strook 2 of 3. Na herladen staan de stroken weer dicht.
const pl = '#placement-root';
const openStrook = async n => {
  if (await view() !== 'beoordelen') await go('Onder de radar');
  const strook = page.locator(`${pl} [data-odr-strook="${n}"]`);
  await strook.waitFor();
  if (await strook.getAttribute('open') === null) await strook.locator('> summary').click();
  // Strook 2: ieder blok per ontwikkeling staat dicht; open ze allemaal.
  const dicht = strook.locator('details.pl-ontwikkeling:not([open]) > summary');
  while (await dicht.count()) await dicht.first().click();
  return strook;
};
const view = () => page.evaluate(() => document.body.dataset.view);
const openTab = async tab => {
  const strook = await openStrook(3);
  const rest = strook.locator('[data-odr-rest]');
  if (await rest.getAttribute('open') === null) await rest.locator('> summary').click();
  await strook.locator(`[data-pl-tab="${tab}"]`).click();
  return strook;
};
const message = () => page.locator('#pl-message');
const savedMessage = async pattern => {
  await message().filter({hasText: pattern}).waitFor();
  assert.doesNotMatch(await message().textContent(), /Niet gelukt/);
};

// Ontwikkelingen: de signalen van een gevolgde ontwikkeling, onder de hele ontwikkelkaart. De rij in de lijst opent het paneel;
// de knop daar opent de hele kaart. Staat een andere hele kaart open, dan gaat Terug eerst naar de lijst.
const devCard = async baselineId => {
  if (await view() !== 'developments') await go('Alle ontwikkelingen');
  const lijst = page.locator('#dev-kaart-root');
  const card = page.locator(`#followed-root .fd-dev[data-fd-dev="${baselineId}"]`);
  const heel = await lijst.getAttribute('data-dk-vorm') === 'kaart';
  if (!heel || !await card.count()) {
    if (heel) await lijst.locator('[data-dk-terug]').click();
    await lijst.locator(`tr[data-dk-rij="${baselineId}"]`).click();
    await lijst.locator(`[data-dk-vak="paneel"] [data-dk-open="${baselineId}"]`).click();
  }
  await card.waitFor();
  // Klap alle stappen uit; standaard staat alleen een stap met werk open.
  const dicht = card.locator('details.fd-stap:not([open]) > summary');
  while (await dicht.count()) await dicht.first().click();
  return card;
};
// Eén signaal zichtbaar en open: kies de teller van zijn status, toon meer en klap de regel uit.
const rij = async (card, id) => {
  const row = card.locator(`[data-fd-card="${id}"]`);
  if (await row.isHidden()) await card.locator(`[data-fd-filter="${await row.getAttribute('data-fd-status')}"]`).click();
  while (await row.isHidden() && await card.locator('[data-fd-meer]').count()) await card.locator('[data-fd-meer]').click();
  const meer = row.locator('details.fd-signal-meer');
  if (await meer.count() && await meer.getAttribute('open') === null) await meer.locator('> summary').click();
  return row;
};

// Gelezen zoals de pagina's ze lezen.
const placements = () => apiGet('/api/research/placements');
const since = () => new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10);
const followed = () => apiGet(`/api/research/followed-developments?since=${since()}`);
const groepen = (query = '') => apiGet(`/api/research/groepen${query}`);
const followedSignal = async (baselineId, cardId) => (await followed()).followed.find(d => d.baseline_id === baselineId)?.signals.find(s => s.signal_card_id === cardId);
const listed = (list, cardId) => list.find(s => s.signal_card_id === cardId) || list.flatMap(s => s.related || []).find(s => s.signal_card_id === cardId);
// De ontwikkeling met de meeste voorstellen; zo blijft haar blok na één besluit staan.
const busiestTarget = async () => {
  const counts = new Map();
  (await placements()).proposals.forEach(s => counts.set(s.placement.baseline_id, (counts.get(s.placement.baseline_id) || 0) + 1));
  const [[baselineId, count]] = [...counts.entries()].sort((a, b) => b[1] - a[1]);
  assert.ok(count >= 3, 'de startset heeft een ontwikkeling met minstens 3 voorstellen');
  return baselineId;
};
const proposalsOf = async baselineId => (await placements()).proposals.filter(s => s.placement.baseline_id === baselineId);
const otherTarget = async exclude => (await placements()).targets.find(t => t.baseline_id !== exclude).baseline_id;

/* ---------------------------------------------------------------- strook 2: per signaal */

test('0. strook 2: ieder blok per ontwikkeling is dicht en noemt hoeveel signalen wachten', async () => {
  const counts = new Map();
  (await placements()).proposals.forEach(s => counts.set(s.placement.baseline_id, (counts.get(s.placement.baseline_id) || 0) + 1));
  assert.ok(counts.size > 1, 'de startset heeft voorstellen bij meer ontwikkelingen');
  if (await view() !== 'beoordelen') await go('Onder de radar');
  const strook = page.locator(`${pl} [data-odr-strook="2"]`);
  await strook.waitFor();
  if (await strook.getAttribute('open') === null) await strook.locator('> summary').click();
  assert.equal(await strook.locator('details.pl-ontwikkeling').count(), counts.size);
  assert.equal(await strook.locator('details.pl-ontwikkeling[open]').count(), 0, 'alle blokken staan dicht');
  const [id, n] = [...counts.entries()][0];
  const blok = strook.locator(`[data-pl-group="${id}"]`);
  assert.match(await blok.locator('> summary .odr-tel').textContent(), new RegExp(`^${n} (signaal wacht|signalen wachten)$`));
  assert.equal(await blok.locator('[data-pl-card]').first().isVisible(), false);
  await blok.locator('> summary').click();
  assert.equal(await blok.locator('[data-pl-card]').first().isVisible(), true);
});

test('1. strook 2: Akkoord op een voorstel', async () => {
  const target = await busiestTarget();
  const [signal] = await proposalsOf(target);
  const strook = await openStrook(2);
  await strook.locator(`[data-pl-card="${signal.signal_card_id}"] [data-pl-action="akkoord"]`).click();
  await savedMessage('Opgeslagen.');
  await reload();
  const after = await openStrook(2);
  assert.equal(await after.locator(`[data-pl-card="${signal.signal_card_id}"]`).count(), 0, 'het signaal wacht niet meer in strook 2');
  assert.match(await after.locator(`[data-pl-group="${target}"] .pl-sentence`).textContent(), /1 signalen met akkoord/);
  const saved = await followedSignal(target, signal.signal_card_id);
  assert.equal(saved?.placement_status, 'akkoord');
  assert.equal(saved.role, signal.placement.role);
  assert.notEqual(saved.placement_id, signal.placement.placement_id, 'akkoord is een nieuwe versie');
});

test('2. strook 2: Hoort hier niet, met reden', async () => {
  const [signal] = await proposalsOf(await busiestTarget());
  answerPrompts('E2E-W2 hoort hier niet');
  const strook = await openStrook(2);
  await strook.locator(`[data-pl-card="${signal.signal_card_id}"] [data-pl-action="weghalen"]`).click();
  await savedMessage('Opgeslagen.');
  await reload();
  const bak = await openTab('bak');
  await bak.locator(`[role=tabpanel] [data-pl-card="${signal.signal_card_id}"]`).filter({hasText: 'E2E-W2 hoort hier niet'}).waitFor();
  const saved = listed((await placements()).bin, signal.signal_card_id)?.placement;
  assert.equal(saved?.status, 'bak');
  assert.equal(saved.reason, 'E2E-W2 hoort hier niet');
  assert.equal(saved.origin, 'mens');
});

test('3. strook 2: Niet relevant, met reden', async () => {
  const [signal] = await proposalsOf(await busiestTarget());
  answerPrompts('E2E-W2 niet relevant');
  const strook = await openStrook(2);
  await strook.locator(`[data-pl-card="${signal.signal_card_id}"] [data-pl-action="niet_relevant"]`).click();
  await savedMessage('Opgeslagen.');
  await reload();
  const bak = await openTab('bak');
  const groep = bak.locator('details.pl-group').filter({hasText: 'als niet relevant gemarkeerd'});
  await groep.locator('> summary').click();
  await groep.locator(`[data-pl-card="${signal.signal_card_id}"]`).filter({hasText: 'E2E-W2 niet relevant'}).waitFor();
  const saved = listed((await placements()).not_relevant, signal.signal_card_id)?.placement;
  assert.equal(saved?.status, 'niet_relevant');
  assert.equal(saved.reason, 'E2E-W2 niet relevant');
});

test('4. strook 2: Verplaats naar een andere ontwikkeling met rol', async () => {
  const from = await busiestTarget();
  const [signal] = await proposalsOf(from);
  const to = await otherTarget(from);
  const row = (await openStrook(2)).locator(`[data-pl-card="${signal.signal_card_id}"]`);
  await row.locator('details.pl-move > summary', {hasText: 'Verplaats'}).click();
  await row.locator('[data-pl-target]').selectOption(to);
  await row.locator('[data-pl-role]').selectOption('nuancing');
  await row.locator('button[data-pl-action="verplaats"]').click();
  await savedMessage('Opgeslagen.');
  await reload();
  const card = await devCard(to);
  const moved = card.locator(`[data-fd-card="${signal.signal_card_id}"]`);
  assert.equal(await moved.getAttribute('data-fd-status'), 'akkoord');
  assert.match(await moved.locator('.role-chip').textContent(), /nuanceert/);
  const saved = await followedSignal(to, signal.signal_card_id);
  assert.equal(saved?.placement_status, 'akkoord');
  assert.equal(saved.role, 'nuancing');
  assert.equal(await followedSignal(from, signal.signal_card_id), undefined, 'het signaal staat niet meer onder de oude ontwikkeling');
});

test('5. strook 2: Akkoord voor geselecteerde', async () => {
  const target = await busiestTarget();
  const chosen = (await proposalsOf(target)).slice(0, 2).map(s => s.signal_card_id);
  const groep = (await openStrook(2)).locator(`[data-pl-group="${target}"]`);
  for (const id of chosen) await groep.locator(`[data-pl-card="${id}"] [data-pl-select]`).check();
  await groep.locator('[data-pl-bulk="akkoord"]').click();
  await savedMessage('Akkoord gegeven voor 2 signalen.');
  await reload();
  const after = await openStrook(2);
  assert.match(await after.locator(`[data-pl-group="${target}"] .pl-sentence`).textContent(), /2 signalen met akkoord/);
  for (const id of chosen) {
    assert.equal(await after.locator(`[data-pl-card="${id}"]`).count(), 0);
    assert.equal((await followedSignal(target, id))?.placement_status, 'akkoord', id);
  }
});

test('5b. strook 2: Akkoord voor geselecteerde slaat niets op als één signaal intussen is gewijzigd', async () => {
  const target = await busiestTarget();
  const [first, changed] = (await proposalsOf(target)).slice(0, 2).map(s => s.signal_card_id);
  const groep = (await openStrook(2)).locator(`[data-pl-group="${target}"]`);
  for (const id of [first, changed]) await groep.locator(`[data-pl-card="${id}"] [data-pl-select]`).check();
  // Een collega haalt het tweede signaal weg terwijl deze pagina openstaat.
  await post('/api/research/placements/decisions', {items: [{signal_card_id: changed, action: 'weghalen', reason: 'E2E-W2 collega'}]});
  await groep.locator('[data-pl-bulk="akkoord"]').click();
  await message().filter({hasText: 'Niet gelukt: Deze plaatsing is intussen gewijzigd.'}).waitFor();
  // De server weigert de reeks met HTTP 400; de browser meldt dat als consolefout. Dat is hier de verwachte uitkomst.
  assert.deepEqual(watch.problems.splice(0).filter(p => !/status of 400/.test(p)), []);
  await reload();
  // Alles of niets: het eerste signaal wacht nog als voorstel.
  await (await openStrook(2)).locator(`[data-pl-group="${target}"] [data-pl-card="${first}"]`).waitFor();
  const data = await placements();
  assert.equal(listed(data.proposals, first)?.placement.status, 'voorstel');
  assert.equal(listed(data.bin, changed)?.placement.reason, 'E2E-W2 collega');
  assert.equal((await followedSignal(target, first))?.placement_status, 'voorstel');
});

test('6. strook 2: Voeg samen (zelfde gebeurtenis); daarna geldt Akkoord voor beide signalen', async () => {
  // Alleen signalen met precies één event kunnen samen; zo staat het in de regel van de server.
  const cards = await apiGet('/api/research/signal-cards?limit=100');
  const events = new Map(cards.cards.map(c => [c.card.signal_card_id, (c.card.event_mentions || []).length]));
  // De ontwikkeling met de meeste voorstellen met één event; welke dat is, hangt af van de startset.
  const perTarget = new Map();
  (await placements()).proposals.filter(s => events.get(s.signal_card_id) === 1)
    .forEach(s => perTarget.set(s.placement.baseline_id, [...(perTarget.get(s.placement.baseline_id) || []), s.signal_card_id]));
  const [target, [lead, other] = []] = [...perTarget.entries()].sort((a, b) => b[1].length - a[1].length)[0] || [];
  assert.ok(lead && other, 'twee voorstellen met één event onder dezelfde ontwikkeling');
  answerPrompts('E2E-W2 zelfde gebeurtenis');
  const row = (await openStrook(2)).locator(`[data-pl-card="${lead}"]`);
  await row.locator('details.pl-move > summary', {hasText: 'Zelfde gebeurtenis als'}).click();
  await row.locator('[data-pl-same-target]').selectOption(other);
  await row.locator('[data-pl-same]').click();
  await savedMessage('Samengevoegd tot één gebeurtenis.');
  await reload();
  // De twee signalen staan nu onder één regel; het andere signaal staat bij "Ook gemeld in".
  const strook = await openStrook(2);
  const merged = strook.locator('[data-pl-card]').filter({has: page.locator('.pl-related')});
  assert.equal(await merged.count(), 1);
  const ids = [await merged.getAttribute('data-pl-card'), ...JSON.parse(await merged.getAttribute('data-pl-members')).map(m => m.c)];
  assert.deepEqual(ids.sort(), [lead, other].sort());
  const grouped = (await placements()).proposals.find(s => [lead, other].includes(s.signal_card_id) && s.related.length);
  assert.deepEqual([grouped.signal_card_id, ...grouped.related.map(r => r.signal_card_id)].sort(), [lead, other].sort());
  assert.equal(grouped.related[0].relation, 'zelfde_event');
  // Een besluit op de samengevoegde regel geldt voor beide signalen.
  await merged.locator('[data-pl-action="akkoord"]').click();
  await savedMessage('Opgeslagen voor 2 signalen.');
  await reload();
  assert.equal(await (await openStrook(2)).locator(`[data-pl-card="${lead}"], [data-pl-card="${other}"]`).count(), 0);
  for (const id of [lead, other]) assert.equal((await followedSignal(target, id))?.placement_status, 'akkoord', id);
});

/* ---------------------------------------------------------------- strook 3: Past nergens */

const binSignal = async () => (await placements()).bin[0];

test('7. Past nergens: Plaats hieronder met rol', async () => {
  const signal = await binSignal();
  const to = (await placements()).targets[0].baseline_id;
  const row = (await openTab('bak')).locator(`[role=tabpanel] [data-pl-card="${signal.signal_card_id}"]`);
  await row.locator('[data-pl-target]').selectOption(to);
  await row.locator('[data-pl-role]').selectOption('contradicting');
  await row.locator('[data-pl-action="verplaats"]').click();
  await savedMessage('Opgeslagen.');
  await reload();
  const moved = (await devCard(to)).locator(`[data-fd-card="${signal.signal_card_id}"]`);
  assert.equal(await moved.getAttribute('data-fd-status'), 'akkoord');
  assert.match(await moved.locator('.role-chip').textContent(), /spreekt tegen/);
  const saved = await followedSignal(to, signal.signal_card_id);
  assert.equal(saved?.placement_status, 'akkoord');
  assert.equal(saved.role, 'contradicting');
  assert.equal(listed((await placements()).bin, signal.signal_card_id), undefined);
});

test('8. Past nergens: Niet relevant, met reden', async () => {
  const signal = await binSignal();
  answerPrompts('E2E-W2 bak niet relevant');
  const row = (await openTab('bak')).locator(`[role=tabpanel] [data-pl-card="${signal.signal_card_id}"]`);
  await row.locator('[data-pl-action="niet_relevant"]').click();
  await savedMessage('Opgeslagen.');
  await reload();
  const groep = (await openTab('bak')).locator('details.pl-group').filter({hasText: 'als niet relevant gemarkeerd'});
  await groep.locator('> summary').click();
  await groep.locator(`[data-pl-card="${signal.signal_card_id}"]`).filter({hasText: 'E2E-W2 bak niet relevant'}).waitFor();
  const saved = listed((await placements()).not_relevant, signal.signal_card_id)?.placement;
  assert.equal(saved?.status, 'niet_relevant');
  assert.equal(saved.reason, 'E2E-W2 bak niet relevant');
});

test('9. Past nergens: Terug naar Past nergens vanuit niet relevant', async () => {
  const signal = await binSignal();
  // Startpunt: het signaal is als niet relevant gemarkeerd (zelfde route als test 8).
  await post('/api/research/placements/decisions', {items: [{signal_card_id: signal.signal_card_id, action: 'niet_relevant'}]});
  await reload();
  const groep = (await openTab('bak')).locator('details.pl-group').filter({hasText: 'als niet relevant gemarkeerd'});
  await groep.locator('> summary').click();
  await groep.locator(`[data-pl-card="${signal.signal_card_id}"] [data-pl-action="terug_naar_bak"]`).click();
  await savedMessage('Opgeslagen.');
  await reload();
  const bak = await openTab('bak');
  await bak.locator(`[role=tabpanel] > [data-pl-card="${signal.signal_card_id}"]`).waitFor();
  const data = await placements();
  assert.equal(listed(data.not_relevant, signal.signal_card_id), undefined);
  const saved = listed(data.bin, signal.signal_card_id)?.placement;
  assert.equal(saved?.status, 'bak');
  assert.equal(saved.origin, 'mens');
});

/* ---------------------------------------------------------------- strook 3: groepen */

const openGroep = async () => (await groepen()).groepen.find(g => g.status === 'open' && g.onderbouwing.gehaald);
const groepKaart = (strook, id) => strook.locator(`[data-gr-id="${id}"]`);

test('10. groepen: Parkeer, met reden', async () => {
  const groep = await openGroep();
  answerPrompts('E2E-W2 geparkeerd');
  await groepKaart(await openTab('groepen'), groep.groep_id).locator('[data-gr-action="parkeer"]').click();
  await savedMessage('Geparkeerd.');
  await reload();
  const strook = await openTab('groepen');
  const geparkeerd = strook.locator('details.pl-group').filter({hasText: 'geparkeerde'});
  await geparkeerd.locator('> summary').click();
  const kaart = groepKaart(geparkeerd, groep.groep_id);
  await kaart.filter({hasText: 'E2E-W2 geparkeerd'}).waitFor();
  assert.match(await kaart.locator('.fd-state').first().textContent(), /geparkeerd/);
  const saved = (await groepen()).groepen.find(g => g.groep_id === groep.groep_id);
  assert.equal(saved?.status, 'geparkeerd');
  assert.equal(saved.besluit.reason, 'E2E-W2 geparkeerd');
  assert.deepEqual(saved.signal_card_ids, groep.signal_card_ids);
});

test('11. groepen: Heropen een geparkeerde groep', async () => {
  const groep = await openGroep();
  // Startpunt: de groep is geparkeerd (zelfde route als test 10).
  await post(`/api/research/groepen/${encodeURIComponent(groep.groep_id)}/parkeer`, {reason: 'E2E-W2 eerst parkeren'});
  await reload();
  const strook = await openTab('groepen');
  const geparkeerd = strook.locator('details.pl-group').filter({hasText: 'geparkeerde'});
  await geparkeerd.locator('> summary').click();
  await groepKaart(geparkeerd, groep.groep_id).locator('[data-gr-action="heropen"]').click();
  await savedMessage('Groep opnieuw geopend.');
  await reload();
  const kaart = groepKaart(await openTab('groepen'), groep.groep_id);
  await kaart.locator('[data-gr-action="parkeer"]').waitFor();
  assert.equal(await strook.locator('details.pl-group').filter({hasText: 'geparkeerde'}).count(), 0);
  const saved = (await groepen()).groepen.find(g => g.groep_id === groep.groep_id);
  assert.equal(saved?.status, 'open');
  assert.equal(saved.besluit.status, 'open');
});

test('12. groepen: Wijs af, met reden', async () => {
  const groep = await openGroep();
  answerPrompts('E2E-W2 zegt niets');
  await groepKaart(await openTab('groepen'), groep.groep_id).locator('[data-gr-action="wijs_af"]').click();
  await savedMessage('Groep afgewezen.');
  await reload();
  // Een afgewezen groep staat standaard niet in de lijst.
  const strook = await openTab('groepen');
  await strook.locator('[role=tabpanel] .gr-filter').waitFor();
  assert.equal(await groepKaart(strook, groep.groep_id).count(), 0);
  assert.equal((await groepen()).groepen.find(g => g.groep_id === groep.groep_id), undefined);
  const saved = (await groepen('?status=afgewezen')).groepen.find(g => g.groep_id === groep.groep_id);
  assert.equal(saved?.besluit.status, 'afgewezen');
  assert.equal(saved.besluit.reason, 'E2E-W2 zegt niets');
});

test('13. groepen: Hang eronder (bekende ontwikkeling, rol en reden)', async () => {
  const groep = await openGroep();
  const to = (await placements()).targets[0].baseline_id;
  answerPrompts('E2E-W2 hoort bij bekende');
  const kaart = groepKaart(await openTab('groepen'), groep.groep_id);
  await kaart.locator('details.pl-move > summary', {hasText: 'Hang onder bekende'}).click();
  await kaart.locator('[data-gr-target]').selectOption(to);
  await kaart.locator('[data-pl-role]').selectOption('contradicting');
  await kaart.locator('[data-gr-action="hang"]').click();
  await savedMessage(`${groep.signal_card_ids.length} signalen staan nu als voorstel`);
  await reload();
  // De signalen wachten als voorstel in strook 2 onder de gekozen ontwikkeling.
  const strook = await openStrook(2);
  for (const id of groep.signal_card_ids) await strook.locator(`[data-pl-group="${to}"] [data-pl-card="${id}"]`).waitFor({state: 'attached'});
  const data = await placements();
  for (const id of groep.signal_card_ids) {
    const saved = listed(data.proposals, id)?.placement;
    assert.equal(saved?.baseline_id, to, id);
    assert.equal(saved.status, 'voorstel');
    assert.equal(saved.role, 'contradicting');
    assert.match(saved.reason, /E2E-W2 hoort bij bekende/);
  }
});

test('14. groepen: Vraag voorstel (AI) zet een voorstel in strook 1', async () => {
  const groep = await openGroep();
  await groepKaart(await openTab('groepen'), groep.groep_id).locator('[data-gr-action="vraag"]').click();
  await message().filter({hasText: /Voorstel gemaakt: /}).waitFor({timeout: 30000});
  const title = (await message().textContent()).match(/Voorstel gemaakt: (.+?)\. Het staat/)[1];
  await reload();
  await go('Onder de radar');
  await page.locator('section[data-route="beoordelen"] details[data-odr-strook="1"] > summary').click();
  const rij = page.locator('#radar-maak-root .fd-wachtrij li').filter({hasText: title});
  await rij.waitFor();
  const {proposals, kaart} = await followed();
  const proposal = proposals.find(p => p.title === title);
  assert.ok(proposal, 'het voorstel staat in strook 1');
  // De hoofdinnovatie komt uit de poort van de signalen, met haar type. Zonder voorstel voor de innovatie staat er geen.
  const hoofd = kaart.innovaties.find(i => i.id === proposal.innovatie_voorstel?.ids[0]);
  assert.deepEqual(await rij.locator('[data-fd-innovatie]').allTextContents(),
    hoofd ? [`Innovatie: ${hoofd.naam} (${kaart.innovatietypen.find(t => t.id === hoofd.type).naam})`] : []);
  assert.ok(proposal.signals.length > 0 && proposal.signals.every(s => groep.signal_card_ids.includes(s.signal_card_id)), 'het voorstel draagt alleen signalen uit de groep');
  // De groep is als voorgesteld vastgelegd en staat niet meer open in strook 3.
  assert.equal((await groepen()).groepen.find(g => g.groep_id === groep.groep_id && g.status === 'open'), undefined);
});

/* ---------------------------------------------------------------- gevolgde ontwikkeling: signalen */

const followedWithProposals = async (minimum = 1) => (await followed()).followed
  .filter(d => d.signals.filter(s => s.placement_status === 'voorstel').length >= minimum)
  .sort((a, b) => b.signals.length - a.signals.length)[0];

test('15. ontwikkeling: Akkoord op één signaal', async () => {
  const dev = await followedWithProposals();
  const signal = dev.signals.find(s => s.placement_status === 'voorstel');
  await (await rij(await devCard(dev.baseline_id), signal.signal_card_id)).locator('[data-fd-signal="akkoord"]').click();
  await page.locator('#fd-message-gevolgd').filter({hasText: 'Akkoord opgeslagen.'}).waitFor();
  await reload();
  const row = (await devCard(dev.baseline_id)).locator(`[data-fd-card="${signal.signal_card_id}"]`);
  assert.equal(await row.getAttribute('data-fd-status'), 'akkoord');
  assert.equal((await followedSignal(dev.baseline_id, signal.signal_card_id))?.placement_status, 'akkoord');
});

test('16. ontwikkeling: Hoort er niet bij, met reden', async () => {
  const dev = await followedWithProposals();
  const signal = dev.signals[0];
  answerPrompts('E2E-W2 hoort er niet bij');
  await (await rij(await devCard(dev.baseline_id), signal.signal_card_id)).locator('[data-fd-signal="weghalen"]').click();
  await page.locator('#fd-message-gevolgd').filter({hasText: 'Signaal weggehaald.'}).waitFor();
  await reload();
  assert.equal(await (await devCard(dev.baseline_id)).locator(`[data-fd-card="${signal.signal_card_id}"]`).count(), 0);
  assert.equal(await followedSignal(dev.baseline_id, signal.signal_card_id), undefined);
  const saved = listed((await placements()).bin, signal.signal_card_id)?.placement;
  assert.equal(saved?.status, 'bak');
  assert.equal(saved.reason, 'E2E-W2 hoort er niet bij');
});

test('17. ontwikkeling: Verplaats één signaal', async () => {
  const dev = await followedWithProposals();
  const signal = dev.signals[0];
  const to = (await followed()).followed.find(d => d.baseline_id !== dev.baseline_id).baseline_id;
  const row = await rij(await devCard(dev.baseline_id), signal.signal_card_id);
  await row.locator('details.pl-move > summary').click();
  await row.locator('[data-fd-target]').selectOption(to);
  await row.locator('[data-fd-signal="verplaats"]').click();
  await page.locator('#fd-message-gevolgd').filter({hasText: 'Signaal verplaatst.'}).waitFor();
  await reload();
  assert.equal(await (await devCard(to)).locator(`[data-fd-card="${signal.signal_card_id}"]`).getAttribute('data-fd-status'), 'akkoord');
  assert.equal((await followedSignal(to, signal.signal_card_id))?.placement_status, 'akkoord');
  assert.equal(await followedSignal(dev.baseline_id, signal.signal_card_id), undefined);
});

// De bulkbalk werkt op de zichtbare signalen: kies signalen met dezelfde status.
const selectRows = async (card, ids) => { for (const id of ids) await (await rij(card, id)).locator('[data-fd-select]').check(); };

test('18. ontwikkeling: Akkoord: hoort erbij voor geselecteerde signalen', async () => {
  const dev = await followedWithProposals(2);
  const ids = dev.signals.filter(s => s.placement_status === 'voorstel').slice(0, 2).map(s => s.signal_card_id);
  const card = await devCard(dev.baseline_id);
  await selectRows(card, ids);
  await card.locator('[data-fd-bulk="akkoord"]').click();
  await page.locator('#fd-message-gevolgd').filter({hasText: '2 signalen hebben nu akkoord.'}).waitFor();
  await reload();
  const after = await devCard(dev.baseline_id);
  for (const id of ids) {
    assert.equal(await after.locator(`[data-fd-card="${id}"]`).getAttribute('data-fd-status'), 'akkoord', id);
    assert.equal((await followedSignal(dev.baseline_id, id))?.placement_status, 'akkoord', id);
  }
});

test('19. ontwikkeling: Hoort er niet bij voor geselecteerde signalen, met reden', async () => {
  const dev = await followedWithProposals(2);
  const ids = dev.signals.filter(s => s.placement_status === 'voorstel').slice(0, 2).map(s => s.signal_card_id);
  answerPrompts('E2E-W2 samen weg');
  const card = await devCard(dev.baseline_id);
  await selectRows(card, ids);
  await card.locator('[data-fd-bulk="weghalen"]').click();
  await page.locator('#fd-message-gevolgd').filter({hasText: '2 signalen weggehaald.'}).waitFor();
  await reload();
  const after = await devCard(dev.baseline_id);
  const bin = (await placements()).bin;
  for (const id of ids) {
    assert.equal(await after.locator(`[data-fd-card="${id}"]`).count(), 0, id);
    assert.equal(listed(bin, id)?.placement.reason, 'E2E-W2 samen weg', id);
  }
});

test('20. ontwikkeling: Verplaats geselecteerde signalen', async () => {
  const dev = await followedWithProposals(2);
  const ids = dev.signals.filter(s => s.placement_status === 'voorstel').slice(0, 2).map(s => s.signal_card_id);
  const to = (await followed()).followed.find(d => d.baseline_id !== dev.baseline_id).baseline_id;
  const card = await devCard(dev.baseline_id);
  await selectRows(card, ids);
  await card.locator('[data-fd-bulk-target]').selectOption(to);
  await card.locator('[data-fd-bulk="verplaats"]').click();
  await page.locator('#fd-message-gevolgd').filter({hasText: '2 signalen verplaatst.'}).waitFor();
  await reload();
  const target = await devCard(to);
  for (const id of ids) {
    assert.equal(await target.locator(`[data-fd-card="${id}"]`).getAttribute('data-fd-status'), 'akkoord', id);
    assert.equal((await followedSignal(to, id))?.placement_status, 'akkoord', id);
    assert.equal(await followedSignal(dev.baseline_id, id), undefined, id);
  }
});

// Strook 3, de vensters: het oordeel van de specialist is een versie en blijft staan na herladen.
test('21. strook 3: Nieuw voor mij op een kaartje, en intrekken', async () => {
  const vensters = await apiGet('/api/research/onder-radar/vensters');
  const kaartje = Object.values(vensters.vensters).flat()[0];
  assert.ok(kaartje, 'de startset heeft minstens één kaartje in een venster');
  const knop = async waarde => (await openStrook(3)).locator(`[data-ov-sleutel="${kaartje.sleutel}"][data-ov-oordeel="${waarde}"]`).first();
  const venster = ['stokt', 'beleid', 'innovatie'].find(id => vensters.vensters[id].some(k => k.sleutel === kaartje.sleutel));
  if (vensters.vensters[venster].findIndex(k => k.sleutel === kaartje.sleutel) >= vensters.kaart.toon_per_venster) await page.locator(`[data-ov-meer="${venster}"]`).click();
  await (await knop('nieuw')).click();
  await page.locator(`[data-ov-sleutel="${kaartje.sleutel}"][data-ov-oordeel="nieuw"][aria-pressed="true"]`).first().waitFor();
  assert.equal(await page.locator('.ov-kaart.klaar').count() > 0, true, 'het kaartje blijft op zijn plek staan, gedimd');
  await reload();
  // Na herladen staat een beoordeeld kaartje achteraan in zijn venster.
  await openStrook(3);
  if (await page.locator(`[data-ov-meer="${venster}"]`).count()) await page.locator(`[data-ov-meer="${venster}"]`).click();
  assert.equal(await (await knop('nieuw')).getAttribute('aria-pressed'), 'true', 'het oordeel blijft na herladen');
  const na = Object.values((await apiGet('/api/research/onder-radar/vensters')).vensters).flat().find(k => k.sleutel === kaartje.sleutel);
  assert.equal(na.oordeel?.oordeel, 'nieuw');
  await (await knop('nieuw')).click();
  await page.locator(`[data-ov-sleutel="${kaartje.sleutel}"][data-ov-oordeel="nieuw"][aria-pressed="false"]`).first().waitFor();
  assert.equal(Object.values((await apiGet('/api/research/onder-radar/vensters')).vensters).flat().find(k => k.sleutel === kaartje.sleutel).oordeel, null);
});
