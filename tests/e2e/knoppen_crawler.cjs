/*
 * Knoppencrawler: klik iedere zichtbare knop per pagina, telkens vanaf een schone start.
 *
 * Meldt per knop:
 * - SPRINGT: de knop opent een andere hoofdpagina;
 * - SCROLLT: de pagina schuift meer dan 1,5 scherm weg;
 * - GEEN EFFECT: geen API-aanroep en geen tekstwijziging;
 * - fouten: scriptfout, consolefout, HTTP ≥ 400, dialoogvenster;
 * - BLIJFT LADEN: een statusregel staat na de klik nog op "laden...".
 *
 * Gebruik:
 *   RADAR_E2E_URL=http://127.0.0.1:8130/ RADAR_E2E_RESET_CMD=tests/e2e/reset_db.sh \
 *     node tests/e2e/knoppen_crawler.cjs [pagina ...]
 * Pagina's: bronnen cards beoordelen developments summary admin.
 * Rapport: .scratch/e2e-knoppen.md
 */
const fs = require('node:fs');
const path = require('node:path');
const {execSync} = require('node:child_process');
const {openBrowser, BASE} = require('./harness.cjs');

const ALL = ['bronnen', 'cards', 'beoordelen', 'developments', 'summary', 'admin'];
const views = process.argv.slice(2).length ? process.argv.slice(2) : ALL;
const reset = () => process.env.RADAR_E2E_RESET_CMD && execSync(process.env.RADAR_E2E_RESET_CMD, {stdio: 'ignore'});

const snapshot = page => page.evaluate(() => ({
  view: document.body.dataset.view,
  title: document.getElementById('runtime-title')?.textContent,
  y: scrollY,
  text: document.body.innerText.length,
  stuck: [...document.querySelectorAll('[role=status],[aria-live]')].filter(e => e.offsetParent && /laden\.\.\./i.test(e.textContent)).map(e => e.id || e.textContent.trim().slice(0, 40)),
}));

// Eén regel per unieke knop: id, anders de tekst. Herhaalde rijknoppen tellen één keer.
const listButtons = page => page.$$eval('button', elements => {
  const seen = new Set();
  return elements.filter(e => e.offsetParent && !e.disabled && !e.hasAttribute('data-view-nav')).map(e => ({id: e.id, text: (e.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 60)}))
    .filter(b => { const key = b.id || b.text; if (!key || seen.has(key)) return false; seen.add(key); return true; });
});

(async () => {
  const browser = await openBrowser();
  const rows = [];
  for (const view of views) {
    const nav = `[data-view-nav="${view}"]`;
    const {page, watch} = await browser.freshPage();
    const open = async () => {
      reset();
      await page.goto(BASE); await page.waitForLoadState('networkidle');
      await page.locator(nav).dispatchEvent('click'); await page.waitForLoadState('networkidle'); await page.waitForTimeout(200);
    };
    await open();
    const buttons = await listButtons(page);
    for (const button of buttons) {
      await open();
      const target = button.id ? page.locator(`[id="${button.id}"]`) : page.locator('button:visible:not([data-view-nav])').filter({hasText: button.text}).first();
      if (!(await target.isVisible().catch(() => false))) continue;
      watch.problems.length = 0;
      const requests = [];
      const onRequest = request => request.url().includes('/api/') && requests.push(request.url());
      const onResponse = response => response.status() >= 400 && response.status() < 500 && watch.problems.push(`HTTP ${response.status()}: ${new URL(response.url()).pathname}`);
      page.on('request', onRequest); page.on('response', onResponse);
      await target.scrollIntoViewIfNeeded().catch(() => {});
      const before = await snapshot(page);
      const flags = [];
      try { await target.click({timeout: 1500}); } catch (error) { flags.push('KLIK MISLUKT: ' + error.message.split('\n')[0]); }
      await page.waitForTimeout(700); await page.waitForLoadState('networkidle').catch(() => {});
      const after = await snapshot(page);
      page.off('request', onRequest); page.off('response', onResponse);
      if (after.view !== before.view) flags.push(`SPRINGT: ${before.view} → ${after.view} (${after.title})`);
      if (Math.abs(after.y - before.y) > 1.5 * 900) flags.push(`SCROLLT ${before.y} → ${after.y}px`);
      if (!requests.length && Math.abs(after.text - before.text) < 5 && !watch.problems.length) flags.push('GEEN EFFECT');
      if (after.stuck.length) flags.push('BLIJFT LADEN: ' + after.stuck.join(', '));
      flags.push(...watch.problems.splice(0));
      rows.push({view, button: button.id ? `#${button.id}` : button.text, flags});
      process.stderr.write(`${view} ${button.id || button.text}: ${flags.join(' | ') || 'ok'}\n`);
    }
    await page.context().close();
  }
  await browser.close();
  const flagged = rows.filter(row => row.flags.length);
  const lines = ['# Knoppencrawler', '', `- Adres: ${BASE}`, `- Moment: ${new Date().toISOString()}`, `- Geklikt: ${rows.length} knoppen, ${flagged.length} met een melding`, '', '| Pagina | Knop | Melding |', '|---|---|---|',
    ...flagged.map(row => `| ${row.view} | ${row.button.replace(/\|/g, '/')} | ${row.flags.join('<br>').replace(/\|/g, '/')} |`)];
  const out = path.join(__dirname, '../../.scratch/e2e-knoppen.md');
  fs.mkdirSync(path.dirname(out), {recursive: true});
  fs.writeFileSync(out, lines.join('\n') + '\n');
  console.log(`Rapport: ${out}`);
})();
