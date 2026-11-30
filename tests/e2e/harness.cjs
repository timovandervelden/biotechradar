/* Gedeelde browserhulp voor de E2E-tests en de knoppencrawler. */
const assert = require('node:assert/strict');

const BASE = process.env.RADAR_E2E_URL || 'http://127.0.0.1:8130/';

function loadPlaywright() {
  try { return require('playwright'); } catch { /* globale installatie */ }
  const path = require('node:path');
  try { return require(path.join(path.dirname(process.execPath), '../lib/node_modules/playwright')); } catch { /* via npm */ }
  const {execSync} = require('node:child_process');
  const root = execSync('npm root -g').toString().trim();
  return require(`${root}/playwright`);
}

// Meldingen die geen bug zijn. Houd deze lijst kort en leg iedere regel uit.
const IGNORE = [
  /favicon\.ico/,
];

function watchPage(page) {
  const problems = [];
  const keep = text => !IGNORE.some(rule => rule.test(text));
  page.on('pageerror', error => keep(error.message) && problems.push(`scriptfout: ${error.message}`));
  page.on('console', message => message.type() === 'error' && keep(message.text()) && problems.push(`consolefout: ${message.text()}`));
  page.on('response', response => response.status() >= 500 && keep(response.url()) && problems.push(`HTTP ${response.status()}: ${response.request().method()} ${response.url()}`));
  page.on('dialog', dialog => { problems.push(`onverwachte dialoog: ${dialog.message()}`); dialog.dismiss().catch(() => {}); });
  return {
    problems,
    assertClean() { assert.deepEqual(problems, [], 'fouten tijdens de stap'); },
  };
}

async function openBrowser() {
  const {chromium} = loadPlaywright();
  const browser = await chromium.launch();
  browser.freshPage = async ({width = 1366, height = 900} = {}) => {
    const context = await browser.newContext({viewport: {width, height}, locale: 'nl-NL'});
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    return {page, watch: watchPage(page)};
  };
  return browser;
}

// Lees de opgeslagen toestand rechtstreeks van de server, zoals de pagina die na herladen ophaalt.
async function apiGet(path) {
  const response = await fetch(new URL(path, BASE), {cache: 'no-store'});
  assert.equal(response.status, 200, `GET ${path} gaf HTTP ${response.status}`);
  return response.json();
}

// Zet de database terug naar de startset. De opslagtests veranderen data.
function resetDb() {
  if (process.env.RADAR_E2E_RESET_CMD) require('node:child_process').execSync(process.env.RADAR_E2E_RESET_CMD, {stdio: 'inherit'});
}

// Een menu-item kan in een uitklapmenu staan (Ontwikkelingen, Data). Klap dat menu eerst open.
async function goNav(page, label) {
  const nav = page.getByRole('navigation', {name: 'Hoofdnavigatie'});
  const item = () => page.getByRole('button', {name: label, exact: true, includeHidden: true});
  const group = nav.locator('.nav-group').filter({has: item()});
  if (await group.count() && await group.locator('.nav-menu').isHidden()) await group.locator('.nav-group-toggle').click();
  await nav.getByRole('button', {name: label, exact: true}).click();
}

module.exports = {BASE, openBrowser, watchPage, apiGet, resetDb, goNav};
