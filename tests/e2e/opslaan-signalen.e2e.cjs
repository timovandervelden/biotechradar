/*
 * End-to-end test: blijft wat een mens invult of beoordeelt echt bewaard?
 *
 * Iedere test doet één handeling zoals een gebruiker: klikken of invullen in de
 * browser. Daarna laadt de pagina opnieuw. De test controleert twee dingen:
 * - de pagina toont de bewaarde waarde na herladen;
 * - de server geeft via de GET-route van de pagina precies die waarde terug.
 *
 * Onderdelen: signaalpaneel, triagepaneel, Jev-proef, inname (Database)
 * en de oude kandidatenroute onder Ontwikkelingen.
 *
 * Starten: zie tests/e2e/README.md. Zet RADAR_E2E_RESET_CMD, want de tests veranderen data.
 *   RADAR_E2E_URL=http://127.0.0.1:8130/ RADAR_E2E_RESET_CMD=tests/e2e/reset_db.sh node --test tests/e2e/opslaan-signalen.e2e.cjs
 */
const {test, before, after, beforeEach, afterEach} = require('node:test');
const assert = require('node:assert/strict');
const {openBrowser, BASE, apiGet, resetDb, goNav} = require('./harness.cjs');

let browser, page, watch, cards;
before(async () => {
  resetDb();
  browser = await openBrowser();
  // Vaste volgorde van de demokaarten. Iedere test gebruikt een eigen kaart, zodat de tests elkaar niet raken.
  cards = (await apiGet('api/research/signal-feed?outcome=')).items.map(item => item.signal_card_id);
});
after(async () => { await browser?.close(); });
beforeEach(async () => {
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
const post = async (path, data) => {
  const response = await page.request.post(new URL(path, BASE).href, {data});
  assert.ok(response.ok(), `POST ${path} gaf HTTP ${response.status()}`);
  return response.json();
};
const waitJob = async jobId => {
  for (let i = 0; i < 60; i++) {
    const job = await apiGet(`api/research/jobs/${jobId}`);
    if (!['queued', 'running'].includes(job.status)) return job;
    await page.waitForTimeout(250);
  }
  assert.fail(`taak ${jobId} bleef lopen`);
};
// Een signaal heeft een eigen adres. Na herladen opent hetzelfde adres hetzelfde signaal in het paneel.
const openCard = async cardId => {
  await page.goto(new URL(`signalen/${encodeURIComponent(cardId)}`, BASE).href);
  const drawer = page.locator('#signal-drawer');
  await drawer.locator('#signal-card-detail .signal-depth').waitFor();
  await settle();
  return drawer;
};
const reopenCard = async cardId => {
  await page.reload();
  return openCard(cardId);
};
const feedItem = async cardId => (await apiGet(`api/research/signal-feed?signal_card_id=${encodeURIComponent(cardId)}`)).items[0];
// Het triagepaneel staat ingeklapt onder "Waarom ...?" → "Details van Jev en codes aanpassen".
const openTriagePanel = async drawer => {
  await drawer.locator('.signal-relevance > summary').click();
  await drawer.locator('.signal-subfold > summary').click();
  const panel = drawer.locator('.triage-panel');
  await panel.waitFor();
  return panel;
};
// De oude route gebruikt prompt(). De harness meldt iedere dialoog als fout; hier is de dialoog juist de stap.
const answerPrompt = answer => {
  page.removeAllListeners('dialog');
  page.once('dialog', dialog => (answer === null ? dialog.dismiss() : dialog.accept(answer)));
};

/* ------------------------------------------------------------ Signaalpaneel */

const verdictTest = (label, outcome, index) => test(`signaalpaneel: "${label}" blijft bewaard als menselijk oordeel`, async () => {
  const cardId = cards[index];
  let drawer = await openCard(cardId);
  const before = (await feedItem(cardId)).triage;
  await drawer.locator('[data-drawer-verdict]').getByRole('button', {name: label, exact: true}).click();
  await drawer.locator('[data-feed-label-status]').filter({hasText: 'Opgeslagen als nieuwe versie'}).waitFor();

  drawer = await reopenCard(cardId);
  assert.equal(await drawer.locator('[data-drawer-verdict]').getByRole('button', {name: label, exact: true}).getAttribute('aria-pressed'), 'true');
  assert.match(await drawer.locator('[data-feed-label-status]').textContent(), /Uw oordeel staat vast/);

  const triage = (await feedItem(cardId)).triage;
  assert.equal(triage.source, 'mens');
  assert.equal(triage.outcome, outcome);
  assert.equal(triage.review.outcome, outcome);
  assert.deepEqual(triage.review.context_ids, outcome === 'geen_aansluiting_aangetoond' ? [] : before.matched_ids);
});
verdictTest('Niet relevant', 'geen_aansluiting_aangetoond', 1);
verdictTest('Twijfel', 'onvoldoende_informatie', 2);

test('signaalpaneel: "Klopt" na een Jev-check bewaart de AI-uitkomst als menselijk oordeel', async () => {
  const cardId = cards[3];
  let drawer = await openCard(cardId);
  const panel = await openTriagePanel(drawer);
  await panel.getByRole('button', {name: 'Check met Jev'}).click();
  await drawer.locator('.triage-panel').getByRole('button', {name: 'Opnieuw checken'}).waitFor({timeout: 15000});
  await settle();
  // "Klopt" neemt de uitkomst en opgaven van Jev over. Lees die vóór de klik.
  const model = (await feedItem(cardId)).triage;
  assert.equal(model.source, 'model');
  const agree = drawer.locator('[data-drawer-verdict] [data-feed-label="agree"]');
  assert.equal(await agree.isDisabled(), false, `"Klopt" is uitgeschakeld bij uitkomst ${model.outcome}`);
  await agree.click();
  await drawer.locator('[data-feed-label-status]').filter({hasText: 'Opgeslagen als nieuwe versie'}).waitFor();

  drawer = await reopenCard(cardId);
  assert.match(await drawer.locator('[data-feed-label-status]').textContent(), /Uw oordeel staat vast/);
  assert.equal(await drawer.locator('[data-drawer-verdict] [data-feed-label="agree"]').isDisabled(), true);

  const triage = (await feedItem(cardId)).triage;
  assert.equal(triage.source, 'mens');
  assert.equal(triage.review.outcome, model.outcome);
  assert.deepEqual(triage.review.context_ids, model.matched_ids);
  assert.ok(triage.model, 'het AI-voorstel blijft bewaard naast het menselijk oordeel');
});

/* ------------------------------------------------------------ Triagepaneel */

test('triagepaneel: "Bewaar menselijk oordeel" bewaart uitkomst, opgaven en toelichting', async () => {
  const cardId = cards[4];
  const note = 'E2E-W3 passage over opschaling van precisiefermentatie';
  let drawer = await openCard(cardId);
  let panel = await openTriagePanel(drawer);
  await panel.locator('summary', {hasText: 'Oordeel vastleggen of corrigeren'}).click();
  const form = panel.locator('.triage-label-form');
  await form.locator('input[name="outcome"][value="haakt_aan"]').check();
  const boxes = form.locator('input[name="ids"]');
  const ids = [await boxes.nth(0).getAttribute('value'), await boxes.nth(2).getAttribute('value')];
  for (const id of ids) await form.locator(`input[name="ids"][value="${id}"]`).check();
  await form.locator('textarea[name="note"]').fill(note);
  await form.getByRole('button', {name: 'Bewaar menselijk oordeel'}).click();
  await page.locator('.triage-panel .review-note').filter({hasText: note}).waitFor();

  drawer = await reopenCard(cardId);
  panel = await openTriagePanel(drawer);
  assert.match(await panel.locator('.review-note').textContent(), new RegExp(`${ids.join(', ')} · ${note}`));
  await panel.locator('summary', {hasText: 'Oordeel vastleggen of corrigeren'}).click();
  const saved = panel.locator('.triage-label-form');
  assert.equal(await saved.locator('input[name="outcome"]:checked').getAttribute('value'), 'haakt_aan');
  assert.deepEqual(await saved.locator('input[name="ids"]:checked').evaluateAll(inputs => inputs.map(i => i.value)), ids);
  // Wie het oordeel corrigeert, ziet de bewaarde toelichting en overschrijft haar niet per ongeluk met leeg.
  assert.equal(await saved.locator('textarea[name="note"]').inputValue(), note);

  const review = (await feedItem(cardId)).triage.review;
  assert.equal(review.outcome, 'haakt_aan');
  assert.deepEqual(review.context_ids, ids);
  assert.equal(review.note, note);
});

test('Jev-proef: "Bewaar referentielabel" bewaart het blinde label met toelichting', async () => {
  const note = 'E2E-W3 referentie: te weinig bewijs in de passage';
  await go('Beheer');
  const toggle = page.locator('section.admin-card', {has: page.locator('#trial-details')}).locator('.admin-toggle');
  if (await toggle.getAttribute('aria-expanded') === 'false') await toggle.click();
  await page.locator('#trial-details > summary').click();
  await settle();
  await page.locator('#trial-create').click();
  await page.locator('#trial-status').filter({hasText: /Proef met \d+ kaarten gemaakt/}).waitFor();
  await page.waitForFunction(() => document.querySelector('#trial-select').value);
  const trialId = await page.locator('#trial-select').inputValue();
  const entry = page.locator('#trial-root .trial-list > li').first();
  const cardId = await entry.locator('.triage-label-form').getAttribute('data-label-card');
  await entry.locator('input[name="outcome"][value="onvoldoende_informatie"]').check();
  await entry.locator('textarea[name="note"]').fill(note);
  await entry.getByRole('button', {name: 'Bewaar referentielabel'}).click();
  await page.locator('#trial-root .trial-list > li').first().locator('.triage-badge', {hasText: 'referentie:'}).waitFor();

  await page.reload();
  await settle();
  await go('Beheer');
  if (await toggle.getAttribute('aria-expanded') === 'false') await toggle.click();
  await page.locator('#trial-details > summary').click();
  await page.locator('#trial-root .trial-list').waitFor();
  assert.equal(await page.locator('#trial-select').inputValue(), trialId);
  const first = page.locator('#trial-root .trial-list > li').first();
  assert.match(await first.locator('.triage-badge', {hasText: 'referentie:'}).textContent(), /referentie: Twijfel: onvoldoende informatie/);

  const trial = await apiGet(`api/research/signal-triage/trials/${encodeURIComponent(trialId)}`);
  const stored = trial.entries.find(e => e.signal_card_id === cardId).reference;
  assert.equal(stored.outcome, 'onvoldoende_informatie');
  assert.equal(stored.note, note);
  assert.deepEqual(stored.context_ids, []);
});

/* ------------------------------------------------------------ Database: inname */

test('inname: "Label opslaan" bewaart het domeinlabel van een artikel', async () => {
  await go('Database');
  await page.locator('#intake-articles .intake-item').first().waitFor();
  // De labels staan achter "Toon Jev-oordeel en labels".
  await page.locator('[data-intake-proef]').check();
  const item = page.locator('#intake-articles .intake-item').first();
  const recordKey = await item.getAttribute('data-record-key');
  const title = (await item.locator('.article-title').textContent()).trim();
  await item.locator('[data-intake-label-select]').selectOption('biotech_overig');
  await item.locator('[data-intake-label-save]').click();
  const row = page.locator(`#intake-articles .intake-item[data-record-key="${recordKey}"]`);
  await row.locator('.badge.human', {hasText: 'label: overige biotech'}).waitFor();

  await page.reload();
  await settle();
  await go('Database');
  await row.waitFor();
  assert.equal(await row.locator('.badge.human').textContent(), 'label: overige biotech');
  assert.equal(await row.locator('[data-intake-label-select]').inputValue(), 'biotech_overig');

  const data = await apiGet(`api/research/intake-articles?q=${encodeURIComponent(title)}`);
  const article = data.articles.find(a => a.record_key === recordKey);
  assert.equal(article.label.domain_label, 'biotech_overig');
});

test('bronnen: een artikel van een bron op de uitsluitlijst staat als "uitgesloten"', async t => {
  // Uitsluiten is configuratie (kaarten/domeinen/biotech/scope.json, source_exclusions), geen knop.
  const data = await apiGet('api/research/intake-articles?reason=uitsluiting:bronuitsluiting');
  if (!data.total) { t.skip('de demodata heeft geen artikel van een uitgesloten bron'); return; }
  await go('Database');
  const row = page.locator(`#intake-articles .intake-item[data-record-key="${data.articles[0].record_key}"]`);
  await page.locator('#intake-articles .intake-item').first().waitFor();
  await page.locator('[data-intake-filter="reason"][data-value="uitsluiting:bronuitsluiting"]').first().click();
  await row.waitFor();
  assert.match(await row.textContent(), /uitgesloten: bron staat op de uitsluitlijst/);
});

/* ------------------------------------------------------------ Filter Opgave en innovatie */
// De poort kiest opgaven (LV), de tweede aanroep deelopgaven. Het opgavefilter toont de opgaven uit de kaart, en na een keuze de deelopgaven.
test('signalen: filter Opgave kent opgaven en deelopgaven; de kaart toont de innovatie met haar type', async () => {
  await waitJob((await post('api/research/signal-triage/batch', {scope: 'untriaged'})).job_id);
  const catalogus = await apiGet('api/research/signal-triage/catalog');
  const items = (await apiGet('api/research/signal-feed?outcome=&limit=200')).items;
  const signaal = items.find(i => i.triage.outcome === 'haakt_aan' && i.triage.opgaven.length && i.triage.matched_ids.length && i.triage.innovatie.length);
  assert.ok(signaal, 'de nep-Jev kiest voor minstens één relevant signaal een opgave, een deelopgave en een innovatie');
  await page.reload();
  await go('Signalen');
  await page.locator('#feed-period').selectOption('all');
  await page.locator('#signal-region').selectOption('');
  const filter = page.locator('#opgave-filter');
  const opgaven = catalogus.opgavefilter.flatMap(t => t.opgaven);
  const knoppen = soort => filter.locator(`.opgave-knop[data-${soort}]`).evaluateAll(lijst => lijst.map(k => k.dataset.opgave ?? k.dataset.deelopgave));
  assert.deepEqual(await knoppen('opgave'), ['', ...opgaven.map(o => o.id)]);

  const opgaveVan = Object.fromEntries(opgaven.flatMap(o => o.deelopgaven.map(d => [d.id, o.id])));
  const deelopgave = signaal.triage.matched_ids[0];
  const ouder = opgaven.find(o => o.id === opgaveVan[deelopgave]);
  assert.ok(ouder.deelopgaven.length > 1, `${ouder.id} heeft meer deelopgaven, dus een tweede rij`);
  const raakt = (item, id) => item.triage.opgaven.includes(id) || item.triage.matched_ids.some(d => d === id || opgaveVan[d] === id);
  for (const [soort, id] of [['opgave', signaal.triage.opgaven[0]], ['opgave', ouder.id], ['deelopgave', deelopgave]]) {
    const met = items.filter(i => raakt(i, id)).map(i => i.run_id);
    assert.ok(met.length < items.length, `${id} filtert iets weg`);
    await filter.locator(`.opgave-knop[data-${soort}="${id}"]`).click();
    assert.equal(await filter.locator(`.opgave-knop[data-${soort}="${id}"]`).getAttribute('aria-pressed'), 'true');
    // De lijst laadt opnieuw; daarna staan er alleen signalen met deze opgave of deelopgave.
    await page.waitForFunction(toegestaan => {
      const runs = [...document.querySelectorAll('#signal-card-catalog [data-feed-run]')].map(r => r.dataset.feedRun);
      return runs.length && runs.every(run => toegestaan.includes(run));
    }, met);
    await page.locator(`#signal-card-catalog [data-feed-run="${signaal.run_id}"]`).waitFor();
  }
  const pad = await page.locator('#opgave-pad li').allTextContents();
  assert.deepEqual(pad.slice(1), [ouder.naam, ouder.deelopgaven.find(d => d.id === deelopgave).naam]);
  await page.locator('#opgave-pad button[data-opgave=""]').click();
  assert.equal(await filter.locator('.opgave-knop[data-opgave=""]').getAttribute('aria-pressed'), 'true');
  assert.equal(await filter.locator('.opgave-deel').count(), 0);

  const drawer = await openCard(signaal.signal_card_id);
  const innovatie = catalogus.innovaties.find(i => i.id === signaal.triage.innovatie[0]);
  const chip = drawer.locator(`.innovatie-chip[data-innovatie="${innovatie.id}"]`);
  assert.equal((await chip.textContent()).trim(), innovatie.naam);
  assert.match(await chip.getAttribute('title'), new RegExp(catalogus.innovatietypen.find(t => t.id === innovatie.type).naam));
  await drawer.locator('.signal-relevance > summary').click();
  const regel = drawer.locator('.feed-answers li').filter({hasText: 'Innovatie'}).filter({hasNotText: 'Innovatietype'});
  assert.match(await regel.textContent(), new RegExp(innovatie.naam.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
});
