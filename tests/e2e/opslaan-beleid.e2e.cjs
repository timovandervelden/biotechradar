/*
 * End-to-end test: de pagina Beleid. Een kernpunt krijgt een knelpunt en wordt een dossier; "Schuurt" zet het oordeel.
 * Iedere keuze is een nieuwe versie die na herladen blijft staan, op de pagina en in de route die de pagina leest.
 *
 * Starten: zie tests/e2e/README.md.
 *   RADAR_E2E_URL=http://127.0.0.1:8130/ RADAR_E2E_RESET_CMD=tests/e2e/reset_db.sh node --test tests/e2e/opslaan-beleid.e2e.cjs
 */
const {test, before, after, beforeEach, afterEach} = require('node:test');
const assert = require('node:assert/strict');
const {openBrowser, BASE, apiGet, resetDb} = require('./harness.cjs');

let browser, page, watch;
before(async () => {
  resetDb();
  browser = await openBrowser();
});
after(async () => { await browser?.close(); });
beforeEach(async () => { ({page, watch} = await browser.freshPage()); });
afterEach(async () => { watch.assertClean(); await page.context().close(); });

const open = async pad => {
  await page.goto(new URL(pad, BASE).href);
  await page.locator('#beleid-root .bl-sectie').first().waitFor();
};
const punt = ref => page.locator(`#beleid-root [data-bl-ref="${ref}"]`).first();

test('een kernpunt met een knelpunt wordt een dossier en Schuurt zet het oordeel, ook na herladen', async () => {
  const voor = await apiGet('api/research/beleid');
  const regel = voor.zonder_knelpunt.find(p => p.regel && p.regel.stand === 'voorstel');
  await open('beleid');
  assert.equal(await page.locator('#beleid-root .bl-dos').count(), voor.dossiers.length);

  await punt(regel.ref).locator('[data-bl-kies]').selectOption('KG2');
  const dossier = page.locator('#dossier-KG2');
  await dossier.waitFor();
  assert.match(await dossier.locator('.bl-stap').nth(2).textContent(), new RegExp(regel.kop.slice(0, 20).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));

  assert.equal(await dossier.evaluate(el => el.open), false, 'een dossier is ingeklapt');
  await dossier.locator('.bl-dhead').click();
  await dossier.locator('details.bl-kernpunten > summary').click();
  await punt(regel.ref).locator('[data-bl-schuurt]').check();
  await page.locator('#dossier-KG2 .bl-dhead .bl-pil', {hasText: 'Schuurt'}).waitFor();

  await open('beleid/KG2');
  assert.equal(await page.locator('details#dossier-KG2[open]').count(), 1, '/beleid/KG2 opent het dossier');
  assert.equal(await punt(regel.ref).locator('[data-bl-schuurt]').isChecked(), true);
  const na = await apiGet('api/research/beleid');
  const kg2 = na.dossiers.find(d => d.id === 'KG2');
  assert.equal(kg2.oordeel, 'schuurt');
  assert.deepEqual(kg2.stappen.regel.map(p => [p.ref, p.indeling.herkomst, p.indeling.version_number]), [[regel.ref, 'mens', 2]]);
  assert.equal(na.model_calls, 0);
});

test('een open dossier toont per stap hoogstens max_per_stap blokjes; Lees meer toont de rest', async () => {
  const voor = await apiGet('api/research/beleid');
  const max = voor.pagina.max_per_stap;
  const regels = voor.zonder_knelpunt.filter(p => p.regel).slice(0, max + 1);
  assert.equal(regels.length, max + 1, 'de startset heeft genoeg regels zonder knelpunt');
  await open('beleid');
  for (const r of regels) {
    await punt(r.ref).locator('[data-bl-kies]').selectOption('KG1');
    await page.locator(`#dossier-KG1 [data-bl-ref="${r.ref}"]`).waitFor({state: 'attached'});
  }
  const dossier = page.locator('#dossier-KG1');
  await dossier.locator('.bl-dhead').click();
  assert.equal(await dossier.locator('.bl-stap').nth(2).locator('.bl-item').count(), max);
  await dossier.locator('[data-bl-meer]').click();
  assert.equal(await dossier.locator('.bl-stap').nth(2).locator('.bl-item').count(), max + 1);
  assert.equal(await dossier.evaluate(el => el.open), true, 'Lees meer laat het dossier open');
});
