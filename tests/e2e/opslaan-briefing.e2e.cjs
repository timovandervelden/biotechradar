/*
 * End-to-end test: wat de mens instelt op Briefing, staat na herladen nog in de database.
 *
 * Iedere test doet één handeling via de pagina, herlaadt de pagina, controleert wat de pagina toont
 * en leest daarna dezelfde opgeslagen waarde via de API die de pagina gebruikt.
 * De verwachte waarde komt uit wat de test invulde, niet uit het antwoord van de server.
 *
 * Starten: zie tests/e2e/README.md.
 *   RADAR_E2E_URL=http://127.0.0.1:8130/ RADAR_E2E_RESET_CMD=tests/e2e/reset_db.sh node --test tests/e2e/opslaan-briefing.e2e.cjs
 */
const {test, before, after, beforeEach, afterEach} = require('node:test');
const assert = require('node:assert/strict');
const {openBrowser, BASE, apiGet, resetDb} = require('./harness.cjs');

const post = async (path, body = {}) => {
  const response = await fetch(new URL(path, BASE), {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  assert.ok(response.ok, `POST ${path} gaf HTTP ${response.status}`);
  return response.json();
};
const waitJob = async started => {
  for (let i = 0; started.job_id && i < 120; i++) {
    const job = await apiGet(`api/research/jobs/${started.job_id}`);
    if (job.status === 'succeeded') return job.result;
    assert.notEqual(job.status, 'failed', `taak mislukt: ${job.error}`);
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  return null;
};

let browser, page, watch, labId;
before(async () => {
  // De tests veranderen de database. Start vanaf de startset.
  resetDb();
  // Startset voor de briefing: triage (nep-Jev) en de demo-ontwikkelingen als gevolgde ontwikkelingen.
  // Dit hoort eerder in de keten en is geen handeling die hier wordt getest.
  await waitJob(await post('api/research/signal-triage/batch', {scope: 'untriaged'}));
  await post('api/research/baselines/demo');
  // De briefing toont alleen gevalideerde ontwikkelingen (geen demo). Maak er één uit het AI-voorstel.
  await waitJob(await post('api/research/followed-developments/propose'));
  const {proposals} = await apiGet('api/research/followed-developments');
  labId = proposals[0].baseline_id;
  await post(`api/research/followed-developments/${encodeURIComponent(labId)}/validate`, {title: 'E2E-W4 lab-ontwikkeling', change_sentence: proposals[0].change_sentence});
  browser = await openBrowser();
});
after(async () => { await browser?.close(); });
beforeEach(async () => {
  ({page, watch} = await browser.freshPage());
  await page.goto(BASE);
  await page.waitForLoadState('networkidle');
});
afterEach(async () => { watch.assertClean(); await page.context().close(); });

/* ---------------------------------------------------------------- Briefing */
// De demodata heeft vaste publicatiedata: kies het hele jaar 2026, zoals test 13 en 22 van de gebruikersflow.
const kiesJaar = async () => {
  await page.getByRole('button', {name: 'Eigen periode'}).click();
  await page.fill('#van', '2026-01-01');
  await page.fill('#tot', '2026-12-31');
  await page.locator('#tot').dispatchEvent('change');
  await page.locator(`#lijst-bekend input[data-bekend="${labId}"]`).waitFor({state: 'attached'});
};

test('1. briefing: een eigen schrijfopdracht staat na herladen bij de eerdere briefings', async () => {
  const opdracht = 'E2E-W4 schrijf kort voor de opgavemanager.\nGeef alleen JSON volgens het schema.';
  await page.goto(new URL('briefing', BASE).href);
  await kiesJaar();
  await page.locator('#instellingen > summary').click();
  await page.fill('#knop-instructie', opdracht);
  await page.locator('#maak-briefing:not([disabled])').waitFor();
  await page.locator('#maak-briefing').click();
  await page.locator('#briefing-doc article.doc h1').waitFor({timeout: 90000});
  assert.equal(await page.locator('#briefing-status').textContent(), '', 'het maken gaf geen foutmelding');
  await page.reload();
  await page.locator('#eerdere > summary').click();
  const run = page.locator('#briefing-runs .run').first();
  await run.waitFor();
  assert.match(await run.textContent(), /schrijfopdracht aangepast/);
  await run.locator('[data-toon]').click();
  await page.locator('#briefing-doc article.doc h1').waitFor();
  const {runs} = await apiGet('api/research/briefing-lab/briefing');
  assert.equal(runs[0].status, 'succeeded');
  assert.equal(runs[0].opdracht.afwijkend.instructie, 'aangepast');
});
