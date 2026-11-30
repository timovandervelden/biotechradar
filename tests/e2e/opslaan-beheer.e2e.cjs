/*
 * End-to-end test: iedere handmatige opslag in Beheer blijft bewaard.
 *
 * Iedere test doet één handeling in de browser, herlaadt de pagina en
 * controleert twee dingen: de pagina toont de opgeslagen waarde en de server
 * geeft exact die waarde terug via de route die de pagina leest.
 *
 * Starten: zie tests/e2e/README.md.
 *   RADAR_E2E_URL=http://127.0.0.1:8130/ RADAR_E2E_RESET_CMD=tests/e2e/reset_db.sh node --test tests/e2e/opslaan-beheer.e2e.cjs
 */
const {test, before, after, beforeEach, afterEach} = require('node:test');
const assert = require('node:assert/strict');
const {openBrowser, BASE, apiGet, resetDb, goNav} = require('./harness.cjs');

let browser, page, watch;
before(async () => {
  resetDb();
  browser = await openBrowser();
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
const go = async (label) => {
  await goNav(page, label);
  await settle();
};
// Beheer: ieder onderdeel is ingeklapt. Klap het onderdeel open dat dit element bevat.
const expandAdmin = async selector => {
  const toggle = page.locator('section.admin-card', {has: page.locator(selector)}).locator('.admin-toggle');
  if (await toggle.getAttribute('aria-expanded') === 'false') await toggle.click();
};
// Open Beheer met het onderdeel dat dit element bevat. Wacht tot het onderdeel geladen is.
const openAdmin = async (selector, ready = selector) => {
  await go('Beheer');
  await expandAdmin(selector);
  // Sommige velden staan in een ingeklapt blok; wacht daarom tot ze in de pagina staan, niet tot ze zichtbaar zijn.
  await page.locator(ready).first().waitFor({state: 'attached'});
};
// Herlaad en ga terug naar hetzelfde onderdeel van Beheer.
const reloadAdmin = async (selector, ready = selector) => {
  await page.reload();
  await page.waitForLoadState('networkidle');
  await openAdmin(selector, ready);
};
// Wacht tot een statusregel de verwachte tekst toont. De pagina tekent sommige regels opnieuw; lees daarom steeds via de locator.
const statusShows = async (locator, pattern) => {
  for (let i = 0; i < 40 && !pattern.test(await locator.textContent()); i++) await page.waitForTimeout(200);
  assert.match(await locator.textContent(), pattern);
};
const section = (admin, key) => admin.sections.find(item => item.key === key);

const saveTaskText = async (key, text) => {
  await page.fill(`#admin-${key}`, text);
  const button = page.locator(`[data-save-admin="${key}"]`);
  await button.click();
  await statusShows(button.locator('xpath=following-sibling::span[1]'), /Opgeslagen als versie \d+/);
};
const saveExecution = async (batchSize, retries) => {
  await page.fill('#admin-batch-size', String(batchSize));
  await page.fill('#admin-max-retries', String(retries));
  await page.click('#save-execution-settings');
  await statusShows(page.locator('#execution-save-status'), /Opgeslagen als procedureversie \d+/);
};
const saveModelProfile = async (step, modelId) => {
  const card = page.locator('#admin details.card', {has: page.locator(`[data-save-model-profile="${step}"]`)});
  if (!await card.evaluate(el => el.open)) await card.locator('summary').first().click();
  await page.fill(`[data-model-field="${step}-model_id"]`, modelId);
  await page.selectOption(`[data-model-field="${step}-compatibility_status"]`, 'compatible');
  await page.click(`[data-save-model-profile="${step}"]`);
  // Na opslaan tekent de pagina Beheer opnieuw; de nieuwe kaart toont het gekozen model.
  await page.locator(`#admin details.card summary`, {hasText: modelId}).waitFor();
};

test('1. taaktekst: "Bewaar nieuwe taaktekstversie" blijft bewaard', async () => {
  const text = 'E2E-W5 extractietaak: lees alleen de bronpassage.';
  await openAdmin('#admin', '#admin-prompts_procedures');
  await saveTaskText('prompts_procedures', text);

  await reloadAdmin('#admin', '#admin-prompts_procedures');
  assert.equal(await page.inputValue('#admin-prompts_procedures'), text);
  assert.equal(section(await apiGet('/api/admin'), 'prompts_procedures').editable_text, text);
});

test('2. taaktekst met gewone woorden als "risk-analyse" wordt niet als geheim geweigerd', async () => {
  const text = 'E2E-W5 maak een risk-analyse per task-stap.';
  await openAdmin('#admin', '#admin-prompts_procedures');
  await saveTaskText('prompts_procedures', text);

  await reloadAdmin('#admin', '#admin-prompts_procedures');
  assert.equal(await page.inputValue('#admin-prompts_procedures'), text);
  assert.equal(section(await apiGet('/api/admin'), 'prompts_procedures').editable_text, text);
});

test('3. uitvoering: "Bewaar uitvoeringsinstellingen" blijft bewaard', async () => {
  await openAdmin('#admin', '#admin-batch-size');
  await saveExecution(7, 0);

  await reloadAdmin('#admin', '#admin-batch-size');
  assert.equal(await page.inputValue('#admin-batch-size'), '7');
  assert.equal(await page.inputValue('#admin-max-retries'), '0');
  const {settings} = (await apiGet('/api/admin')).execution;
  assert.deepEqual([settings.batch_size, settings.max_retries], [7, 0]);
});

test('4. modelinstellingen: "Bewaar nieuwe modelversie" blijft per AI-stap bewaard', async () => {
  await openAdmin('#admin', '[data-save-model-profile]');
  const steps = await page.locator('[data-save-model-profile]').evaluateAll(buttons => buttons.map(b => b.dataset.saveModelProfile));
  assert.ok(steps.length >= 1, 'geen AI-stappen in Beheer');
  for (const step of steps) await saveModelProfile(step, `e2e-w5/model-${step}`);

  await reloadAdmin('#admin', '[data-save-model-profile]');
  const admin = await apiGet('/api/admin');
  for (const step of steps) {
    assert.equal(await page.inputValue(`[data-model-field="${step}-model_id"]`), `e2e-w5/model-${step}`, `veld na herladen bij ${step}`);
    const profile = admin.execution.model_steps.find(item => item.step === step).model_profile;
    assert.equal(profile.model_id, `e2e-w5/model-${step}`, `opgeslagen model bij ${step}`);
    assert.equal(profile.compatibility_status, 'compatible', `compatibiliteit bij ${step}`);
  }
});

test('5. na een opgeslagen modelversie werken de andere Bewaar-knoppen zonder herladen', async () => {
  const text = 'E2E-W5 taaktekst na modelversie.';
  await openAdmin('#admin', '[data-save-model-profile]');
  await saveModelProfile('extraction', 'e2e-w5/na-herteken');
  await saveTaskText('prompts_procedures', text);
  await saveExecution(9, 1);

  await reloadAdmin('#admin', '#admin-prompts_procedures');
  assert.equal(await page.inputValue('#admin-prompts_procedures'), text);
  assert.equal(await page.inputValue('#admin-batch-size'), '9');
  const admin = await apiGet('/api/admin');
  assert.equal(section(admin, 'prompts_procedures').editable_text, text);
  assert.deepEqual([admin.execution.settings.batch_size, admin.execution.settings.max_retries], [9, 1]);
});
