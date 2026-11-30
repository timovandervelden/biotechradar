/*
 * End-to-end test van de volledige gebruikersroute in de browser.
 *
 * Route: bron → signaalkaart → kandidaatontwikkeling → beoordeling
 * → contextonderzoek → briefing. Iedere stap controleert ook vaste regels:
 * geen scriptfout, geen consolefout, geen HTTP 5xx, de pagina springt niet
 * weg en de actieve menuknop klopt met de pagina.
 *
 * Een test met `todo` legt een bekende bug vast. Hij faalt nu en telt niet
 * als fout. Haal `todo` weg zodra de bug is opgelost.
 *
 * Starten: zie tests/e2e/README.md.
 *   RADAR_E2E_URL=http://127.0.0.1:8130/ node --test tests/e2e/gebruikersflow.e2e.cjs
 */
const {test, before, after, beforeEach, afterEach} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {openBrowser, BASE, goNav} = require('./harness.cjs');

let browser, page, watch;
before(async () => {
  // De stappen veranderen de database. Zet haar vóór iedere run terug naar de startset.
  if (process.env.RADAR_E2E_RESET_CMD) require('node:child_process').execSync(process.env.RADAR_E2E_RESET_CMD, {stdio: 'inherit'});
  browser = await openBrowser();
});
after(async () => { await browser?.close(); });
beforeEach(async () => {
  ({page, watch} = await browser.freshPage());
  await page.goto(BASE);
  await page.waitForLoadState('networkidle');
});
afterEach(async () => { watch.assertClean(); await page.context().close(); });

const view = () => page.evaluate(() => document.body.dataset.view);
const activeNav = () => page.evaluate(() => { const el = document.querySelector('[data-view-nav][aria-current="page"]'); return el ? (el.getAttribute('aria-label') || el.textContent.trim()) : null; });
const loading = () => page.evaluate(() => [...document.querySelectorAll('[role=status],[aria-live]')]
  .filter(e => e.offsetParent && /laden\.\.\.|^\s*(kaart|ontwikkelingen) laden/i.test(e.textContent)).map(e => e.id || e.textContent.trim().slice(0, 40)));
// Wacht tot de pagina klaar is met laden. Na 6 seconden geldt de pagina als vastgelopen.
const settle = async () => {
  await page.waitForLoadState('networkidle');
  for (let i = 0; i < 30 && (await loading()).length; i++) await page.waitForTimeout(200);
};
// Signalen is een lijst. Een klik op een rij opent de volledige kaart in het signaalpaneel (#signal-drawer).
// De demodata heeft vaste publicatiedata; kies daarom alle perioden, zodat de stappen niet van de datum afhangen.
// De radar opent op Start. De signaalstappen gaan eerst naar Signalen; de lijst laadt pas daar.
const opSignalen = async () => { if (await view() !== 'cards') await go('Signalen'); };
const showAllPeriods = async () => {
  await opSignalen();
  if (await page.locator('#feed-period').inputValue() === 'all') return;
  await page.locator('#feed-period').selectOption('all');
  await page.locator('#signal-card-catalog .feed-row').first().waitFor();
  await settle();
};
const openRow = async (index = 0) => {
  await showAllPeriods();
  const row = page.locator('#signal-card-catalog .feed-row').nth(index);
  await row.locator('.feed-toggle').click();
  const drawer = page.locator('#signal-drawer');
  // Wacht op de kaart zelf; de laadmelding "Kaart laden" is ook een kop.
  await drawer.locator('#signal-card-detail .signal-card-detail h2').first().waitFor();
  await settle();
  // Wacht op het laatste onderdeel van de volledige kaart.
  await drawer.locator('#signal-card-detail .signal-depth').waitFor();
  return drawer;
};
const openFullCard = openRow;
const go = async (label) => {
  await goNav(page, label);
  await settle();
};
// Ontwikkelingen: een klik op de rij opent de korte kaart in het paneel; daaruit opent de hele ontwikkelkaart met Werk eronder.
const rijVan = titel => page.locator('#dev-kaart-root tr[data-dk-rij]').filter({hasText: titel}).first();
const openKaart = async titel => {
  await rijVan(titel).click();
  await page.locator('#dev-kaart-root [data-dk-vak="paneel"] [data-dk-open]').click();
  await page.locator('#dev-dossier h2').filter({hasText: titel}).waitFor();
};

test('1. start op Start; Signalen opent met geladen kaarten', async () => {
  assert.equal(await view(), 'start');
  assert.equal(await activeNav(), 'Start');
  await page.locator('#start-root .st-lijst, #start-root .st-leeg').first().waitFor();
  await go('Signalen');
  assert.equal(await view(), 'cards');
  assert.equal(await activeNav(), 'Signalen');
  assert.equal(await page.locator('#feed-period').inputValue(), '30', 'Signalen start niet op de afgelopen 30 dagen');
  assert.equal(await page.locator('#signal-region').inputValue(), 'nl', 'Signalen start niet op regio Nederland');
  // De chips verschijnen pas als de lijst is geladen; de lijst laadt sinds de startpagina pas bij het openen van Signalen.
  await page.locator('#triage-chips [aria-pressed="true"]').first().waitFor();
  const pressed = await page.locator('#triage-chips [aria-pressed="true"]').allTextContents();
  assert.deepEqual(pressed.map(t => t.replace(/^\d+\s*/, '').trim()), ['Relevant', 'Twijfel', 'Nog toetsen'], 'standaard uitkomsten');
  await showAllPeriods();
  await page.locator('[data-signal-card-run]').first().waitFor();
  assert.ok(await page.locator('[data-signal-card-run]').count() > 0, 'geen signaalkaarten in de lijst');
});

test('2. ieder menu-item opent de eigen pagina zonder fout', async () => {
  const expected = {Start: 'start', Database: 'bronnen', Signalen: 'cards', 'Onder de radar': 'beoordelen', 'Alle ontwikkelingen': 'developments', Transitieradar: 'radar', Summary: 'summary', Beheer: 'admin'};
  for (const [label, route] of Object.entries(expected)) {
    await go(label);
    assert.equal(await view(), route, `${label} opent ${await view()}`);
    assert.equal(await activeNav(), label, `actieve menuknop bij ${label}`);
    assert.deepEqual(await loading(), [], `${label} blijft laden`);
  }
});

test('3. bron: klik op een bronsoort blijft op Database', async () => {
  await go('Database');
  await page.locator('#bronnen-root button').first().waitFor();
  await page.locator('#bronnen-root button:visible').first().click();
  await page.waitForLoadState('networkidle');
  assert.equal(await view(), 'bronnen');
});

test('3b. database: bedrijven zoeken, openen en terug naar de lijst', async () => {
  await go('Database');
  await page.click('[data-db-tab="bedrijven"]');
  await page.locator('#companies-root [data-company]').first().waitFor();
  assert.ok(await page.locator('#companies-root [data-company]').count() > 1, 'lijst met Nederlandse bedrijven');
  await page.fill('#company-q', 'flevo');
  await page.waitForFunction(() => document.querySelectorAll('#companies-root [data-company]').length === 1);
  await page.locator('#companies-root [data-company]').first().click();
  await page.locator('#companies-root [data-company-back]').first().waitFor();
  assert.match(await page.locator('#companies-root h3').first().textContent(), /Flevo Campus/);
  assert.ok(await page.locator('#companies-root .proto-list li').count() >= 1, 'tijdlijn met signalen');
  await page.click('#companies-root [data-company-back]');
  assert.equal(await page.inputValue('#company-q'), 'flevo', 'zoekterm blijft staan');
  assert.equal(await view(), 'bronnen');
});

test('3c. database: netwerk per bedrijf en technologie met TRL', async () => {
  await go('Database');
  await page.click('[data-db-tab="bedrijven"]');
  await page.fill('#company-q', 'nopalm');
  await page.waitForFunction(() => document.querySelectorAll('#companies-root [data-company]').length === 1);
  await page.locator('#companies-root [data-company]').first().click();
  await page.locator('#companies-root .company-network').waitFor();
  assert.ok(await page.locator('[data-net-node]').count() >= 2, 'netwerk met organisaties en technologie');
  await page.locator('[data-net-node][aria-label^="Technologie"] rect').first().click();
  assert.match(await page.locator('#net-caption').textContent(), /TRL 5/);
  await page.locator('#net-caption [data-technology]').click();
  await page.locator('#technologies-root [data-technology-back]').waitFor();
  assert.ok(await page.locator('#db-panel-technologie').isVisible(), 'tab Technologie is open');
  assert.match(await page.locator('#technologies-root h3').textContent(), /fermentatie/);
  assert.ok(await page.locator('#technologies-root [data-company]').count() >= 2, 'bedrijven bij de technologie');
  await page.click('#technologies-root [data-technology-back]');
  await page.locator('#technologies-root [data-technology]').first().waitFor();
  assert.ok(await page.locator('#technologies-root [data-technology]').count() >= 2, 'lijst met technologie');
});

test('4. signaal: kaart openen toont dezelfde titel in het detail', async () => {
  await showAllPeriods();
  const title = (await page.locator('#signal-card-catalog .feed-title').nth(2).textContent()).trim();
  await openFullCard(2);
  const detail = await page.locator('#signal-card-detail .signal-card-detail h2').first().textContent();
  assert.equal(detail.trim(), title);
  assert.equal(await view(), 'cards');
});

test('4b. signaal: het paneel bladert met volgende en vorige en heeft een eigen adres', async () => {
  const drawer = await openRow(1);
  const titles = (await page.locator('#signal-card-catalog .feed-title').allTextContents()).map(t => t.trim());
  assert.match(await drawer.locator('[data-drawer-pos]').textContent(), /^Signaal 2 van \d+$/);
  assert.match(await page.evaluate(() => location.pathname), /^\/signalen\/signal-/);
  await drawer.locator('[data-drawer-next]').click();
  await drawer.locator('[data-drawer-pos]').filter({hasText: /^Signaal 3 van/}).waitFor();
  await page.waitForLoadState('networkidle');
  await page.keyboard.press('ArrowLeft');
  await drawer.locator('[data-drawer-pos]').filter({hasText: /^Signaal 2 van/}).waitFor();
  await page.waitForLoadState('networkidle');
  assert.equal(await page.locator('#signal-card-catalog .feed-row.selected .feed-title').textContent(), titles[1]);
  await page.keyboard.press('Escape');
  assert.equal(await drawer.isHidden(), true);
  assert.equal(await page.evaluate(() => location.pathname), '/signalen');
});

test('4c. signaal: regio staat in de lijst en filtert op Nederland', async () => {
  await showAllPeriods();
  assert.deepEqual(await page.locator('.feed-head span').allTextContents(), ['Datum', 'Signaal', 'Regio', 'Bron', 'Relevant?']);
  assert.equal(await page.locator('#signal-card-catalog .triage-id').count(), 0, 'de lijst toont geen opgavecodes');
  await page.locator('#triage-chips [data-feed-outcome=""]').click();
  await settle();
  const nl = page.locator('#signal-region option[value="nl"]');
  await page.waitForFunction(() => /\(\d+\)/.test(document.querySelector('#signal-region option[value="nl"]').textContent));
  const count = Number((await nl.textContent()).match(/\((\d+)\)/)[1]);
  assert.ok(count > 0, 'de demodata bevat Nederlandse signalen');
  assert.equal(await page.locator('#signal-region').inputValue(), 'nl');
  // De regio telt signalen; de lijst toont één regel per nieuwsfeit met de andere bronnen eronder.
  await page.waitForFunction(n => [...document.querySelectorAll('#signal-card-catalog .feed-row')]
    .reduce((som, row) => som + 1 + Number(row.dataset.feedRelated || 0), 0) === n, count);
  const rows = await page.locator('#signal-card-catalog .feed-row').count();
  assert.equal(await page.locator('#signal-card-catalog .feed-row .region-chip.nl').count(), rows);
  await page.locator('#signal-region').selectOption('');
  await page.waitForFunction(n => document.querySelectorAll('#signal-card-catalog .feed-row').length > n, rows);
});

test('4d. signaal: uitkomsten zijn meervoudig te kiezen en "Niet relevant" heet zo', async () => {
  await showAllPeriods();
  const chip = key => page.locator(`#triage-chips [data-feed-outcome="${key}"]`);
  // De knoppen worden na iedere lading opnieuw getekend. Wacht op de verwachte stand.
  const pressed = async expected => page.waitForFunction(want => Object.entries(want).every(([key, value]) =>
    document.querySelector(`#triage-chips [data-feed-outcome="${key}"]`)?.getAttribute('aria-pressed') === String(value)), expected);
  assert.match(await chip('geen_aansluiting_aangetoond').textContent(), /Niet relevant$/);
  await pressed({haakt_aan: true, onvoldoende_informatie: true, niet_getrieerd: true, geen_aansluiting_aangetoond: false, '': false});
  await chip('geen_aansluiting_aangetoond').click();
  // Een tweede keuze wist de eerste niet. Alle vier aan is hetzelfde als Alle.
  await pressed({haakt_aan: true, niet_getrieerd: true, geen_aansluiting_aangetoond: true, '': true});
  await chip('niet_getrieerd').click();
  await pressed({niet_getrieerd: false, geen_aansluiting_aangetoond: true, '': false});
});

test('5. signaal: titel is nooit de ruwe waarde UNKNOWN', {todo: 'B5: kaarttitel toont "UNKNOWN"'}, async () => {
  const titles = await page.locator('#signal-card-catalog .feed-title').allTextContents();
  assert.ok(!titles.some(t => t.trim() === 'UNKNOWN'), 'een kaart heet UNKNOWN');
});

test('6. signaal: de kaart toont inhoud, relevantie en bron in vaste volgorde', async () => {
  const row = await openRow(0);
  const order = await (await page.waitForFunction(() => {
    const el = document.querySelector('#signal-card-detail');
    if (!el) return false;
    const positions = ['.signal-tiles', '.signal-relevance', '.signal-depth'].map(sel => el.querySelector(sel)).map(node => node ? [...el.querySelectorAll('*')].indexOf(node) : -1);
    return positions.every(i => i >= 0) ? positions : false;
  })).jsonValue();
  assert.ok(order.every(i => i >= 0) && order.every((v, i) => !i || v > order[i - 1]), `volgorde inhoud → relevantie → bron: ${order}`);
  assert.equal(await row.locator('.signal-relevance').getAttribute('open'), null, 'relevantie staat standaard dicht');
  assert.equal(await view(), 'cards');
});

test('7. signaal: "Check met Jev" geeft een oordeel zonder fout', async () => {
  const row = await openFullCard(0);
  await row.locator('.signal-relevance > summary').click();
  await row.locator('.signal-subfold > summary').click();
  await page.getByRole('button', {name: 'Check met Jev'}).first().click();
  await page.waitForLoadState('networkidle');
  await page.getByRole('button', {name: 'Opnieuw checken'}).first().waitFor({timeout: 10000});
  assert.equal(await view(), 'cards');
});

test('13. briefing: eigen pagina in de radar, met periode en een lege plek voor het document', async () => {
  // De triage hoort eerder in de keten (inname). In de demo start zij hier via de API.
  const started = await (await page.request.post(new URL('api/research/signal-triage/batch', BASE).href, {data: {scope: 'untriaged'}})).json();
  for (let i = 0; i < 60; i++) {
    const job = await (await page.request.get(new URL(`api/research/jobs/${started.job_id}`, BASE).href)).json();
    if (!['queued', 'running'].includes(job.status)) break;
    await page.waitForTimeout(500);
  }
  await go('Summary');
  // De briefing is een eigen pagina in een frame: zonder eigen balk, onder de navigatie van de radar.
  const frame = page.frameLocator('#briefing-frame');
  await frame.locator('.leeg-staat').waitFor();
  assert.equal(await frame.locator('.topbalk').isVisible(), false);
  assert.equal(await frame.locator('#periodes [aria-pressed="true"]').count(), 1, 'er staat precies één periode aan');
  await frame.getByRole('button', {name: 'Eigen periode'}).click();
  assert.ok(await frame.locator('#van').isVisible());
  assert.equal(await view(), 'summary');
});

test('14. de terugknop van de browser gaat naar de vorige pagina', async () => {
  await go('Summary');
  await go('Alle ontwikkelingen');
  await page.goBack().catch(() => {});
  assert.equal(await view().catch(() => null), 'summary');
});

test('15. herladen houdt de gekozen pagina vast', async () => {
  await go('Summary');
  await page.reload();
  await page.waitForLoadState('networkidle');
  assert.equal(await view(), 'summary');
});

test('16. mobiel (390 px): geen horizontale scroll op iedere pagina', async () => {
  await page.setViewportSize({width: 390, height: 844});
  for (const label of ['Database', 'Signalen', 'Onder de radar', 'Alle ontwikkelingen', 'Transitieradar', 'Summary', 'Beheer']) {
    await go(label);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.ok(overflow <= 1, `${label}: ${overflow}px te breed`);
  }
});

test('17. Beheer is overzichtelijk: pagina korter dan 8 schermen', async () => {
  await go('Beheer');
  const screens = await page.evaluate(() => document.documentElement.scrollHeight / innerHeight);
  assert.ok(screens < 8, `Beheer is ${screens.toFixed(1)} schermen lang`);
});

test('20. onder de radar, strook 2 en 3: nieuw signaal toetsen, akkoord geven en zien onder de ontwikkeling', async () => {
  // Startset: triage (nep-Jev) en de demo-ontwikkelingen als te volgen ontwikkelingen.
  const post = async (path, body = {}) => (await page.request.post(new URL(path, BASE).href, {data: body})).json();
  const job = await post('/api/research/signal-triage/batch', {scope: 'untriaged'});
  for (let i = 0; job.job_id && i < 40; i++) {
    const state = await (await page.request.get(new URL(`/api/research/jobs/${job.job_id}`, BASE).href)).json();
    if (state.status !== 'queued' && state.status !== 'running') break;
    await page.waitForTimeout(250);
  }
  await post('/api/research/baselines/demo');
  await go('Onder de radar');
  assert.equal(await view(), 'beoordelen');
  // Drie stroken, standaard ingeklapt: voorstellen (wachtrij), signalen bij bekende ontwikkelingen, nog zonder ontwikkeling.
  await page.locator('#placement-root [data-odr-strook="3"]').waitFor();
  assert.equal(await page.locator('section[data-route="beoordelen"] details[data-odr-strook]').count(), 3);
  assert.equal(await page.locator('section[data-route="beoordelen"] details[data-odr-strook][open]').count(), 0, 'alle stroken staan dicht');
  await page.locator('#placement-root [data-odr-strook="3"] > summary').click();
  // Strook 3 toont eerst de drie vensters; de oude lijst met tabbladen staat ingeklapt eronder.
  assert.equal(await page.locator('#placement-root .ov-venster').count(), 3);
  await page.locator('#placement-root [data-odr-rest] > summary').click();
  await page.locator('[data-pl-tab="nieuw"]').click();
  await page.locator('[data-pl-run="nieuw"]').click();
  await page.locator('#pl-message').filter({hasText: /Klaar:/}).waitFor({timeout: 30000});
  await page.locator('#placement-root [data-odr-strook="2"] > summary').click();
  // Ieder blok per ontwikkeling is inklapbaar; met meer dan één blok staan ze dicht.
  const blok = page.locator('#placement-root details.pl-ontwikkeling').first();
  if (await blok.getAttribute('open') === null) await blok.locator('> summary').click();
  const before = await page.locator('#placement-root [data-odr-strook="2"] [data-pl-card]').count();
  assert.ok(before > 0, 'de nep-AI moet signalen onder een ontwikkeling voorstellen');
  const title = (await page.locator('#placement-root [data-pl-card] .pl-title a').first().textContent()).trim();
  // De titel opent het signaal in het signaalpaneel op dezelfde pagina. Ctrl-klik opent nog een nieuw tabblad (target blijft _blank).
  const link = page.locator('#placement-root [data-pl-card] .pl-title a').first();
  assert.equal(await link.getAttribute('target'), '_blank');
  await link.click();
  const heading = page.locator('#signal-drawer .signal-card-detail h2');
  await heading.waitFor({timeout: 15000});
  assert.equal((await heading.textContent()).trim(), title);
  assert.equal(await view(), 'beoordelen', 'het paneel opent zonder paginawissel');
  await page.locator('#signal-drawer [data-drawer-close]').click();
  assert.equal(await page.locator('#signal-drawer').isHidden(), true);
  await page.locator('#placement-root [data-pl-card] [data-pl-action="akkoord"]').first().click();
  await page.locator('#pl-message').filter({hasText: 'Opgeslagen.'}).waitFor();
  assert.equal(await page.locator('#placement-root [data-odr-strook="2"] [data-pl-card]').count(), before - 1);
  // Strook 3: groepen zonder ontwikkeling (code, geen model), met filter per soort; "Vraag voorstel (AI)" maakt een voorstel in strook 1.
  await page.locator('#placement-root [data-pl-tab="groepen"]').click();
  await page.locator('#placement-root .gr-groep').first().waitFor();
  await page.locator('#placement-root [data-gr-soort="technologie"]').click();
  await page.locator('#placement-root .gr-groep').first().waitFor();
  assert.ok(await page.locator('#placement-root .gr-groep .badge').filter({hasText: 'Technologie'}).count() > 0, 'het filter toont technologiegroepen');
  const groep = page.locator('#placement-root .gr-groep').filter({has: page.locator('[data-gr-action="vraag"]:not([disabled])')}).first();
  await groep.waitFor();
  await groep.locator('[data-gr-action="vraag"]').click();
  await page.locator('#pl-message').filter({hasText: /Voorstel gemaakt/}).waitFor({timeout: 30000});
  await page.locator('section[data-route="beoordelen"] details[data-odr-strook="1"] > summary').click();
  const patroon = page.locator('#radar-maak-root .fd-wachtrij li').filter({hasText: 'patroon in de bak'});
  await patroon.first().waitFor();
  assert.ok(await patroon.count() > 0, 'het voorstel uit de groep staat in strook 1 met herkomst patroon');
  await go('Alle ontwikkelingen');
  // Alleen de gekozen ontwikkeling toont haar stappen: open de hele kaart van iedere gevolgde ontwikkeling tot het signaal er staat.
  const placed = page.locator('#followed-root .fd-dev [data-fd-card]').filter({hasText: title}).filter({has: page.locator('.pl-status-akkoord')});
  const gevolgd = await page.locator('#dev-kaart-root tr[data-dk-rij]:not(.is-voorstel) .dk-rij-titel').allTextContents();
  assert.ok(gevolgd.length > 0, 'de lijst toont de gevolgde ontwikkelingen');
  for (const titel of new Set(gevolgd.map(t => t.trim()))) {
    await openKaart(titel);
    if (await placed.count()) break;
    await page.locator('#dev-dossier [data-dk-terug]').click();
  }
  assert.ok(await placed.count() > 0, 'het signaal met akkoord staat onder de ontwikkeling');
});

test('21. onder de radar, strook 1: voorstel beoordelen in vijf stappen en valideren; de ontwikkeling opent als dossier', async () => {
  const post = async (path, body = {}) => (await page.request.post(new URL(path, BASE).href, {data: body})).json();
  const job = await post('/api/research/signal-triage/batch', {scope: 'untriaged'});
  for (let i = 0; job.job_id && i < 40; i++) {
    const state = await (await page.request.get(new URL(`/api/research/jobs/${job.job_id}`, BASE).href)).json();
    if (state.status !== 'queued' && state.status !== 'running') break;
    await page.waitForTimeout(250);
  }
  page.removeAllListeners('dialog');
  page.on('dialog', dialog => dialog.accept().catch(() => {}));
  await go('Onder de radar');
  assert.equal(await view(), 'beoordelen');
  await page.locator('section[data-route="beoordelen"] details[data-odr-strook="1"] > summary').click();
  await page.locator('#radar-maak-root [data-fd-propose]').click();
  await page.locator('#fd-message').filter({hasText: /voorgesteld uit/}).waitFor({timeout: 30000});
  // De wachtrij: één regel per voorstel met statuschips; Beoordeel opent het beoordelingsscherm en schuift de rest weg.
  const rij = page.locator('#radar-maak-root .fd-wachtrij li').filter({hasNot: page.locator('.fd-state', {hasText: 'te weinig signalen'})}).first();
  await rij.waitFor();
  assert.ok(await rij.locator('.fd-state').count() >= 4, 'de wachtrijregel toont de statuschips per stap');
  await rij.locator('[data-fd-beoordeel]').click();
  const proposal = page.locator('#radar-maak-root .fd-proposal');
  await proposal.waitFor();
  assert.equal(await page.locator('#placement-root').isVisible(), false, 'het beoordelingsscherm schuift strook 2 en 3 weg');
  const stappen = await proposal.locator('.fd-step h4').allTextContents();
  assert.deepEqual(stappen.map(t => t.trim()), ['Controleer titel en veranderingszin', 'Controleer de definitie', 'Bevestig opgaven, kern en knelpunt', 'Controleer de signalen', 'Valideer of wijs af']);
  await proposal.locator('[data-fd-title]').fill('E2E: gevalideerde baseline');
  await proposal.locator('.fd-klaar [data-fd-validate]').click();
  // Na Valideer opent de ontwikkeling als dossier op Ontwikkelingen, met de feiten uit de kaarten en de beschrijving die de AI meteen schreef.
  await page.locator('#dev-dossier h2').filter({hasText: 'E2E: gevalideerde baseline'}).waitFor();
  assert.equal(await view(), 'developments');
  await page.locator('#dev-dossier .dk-beschrijving.ai').first().waitFor({timeout: 15000});
  assert.ok(await page.locator('#dev-dossier .dk-beschrijving .dk-sectie').count() >= 2, 'de beschrijving heeft secties');
  // Het bewijs staat ingeklapt; openen toont de signalen met akkoord.
  assert.equal(await page.locator('#dev-dossier .dk-bewijs-klap[open]').count(), 0, 'het bewijs staat dicht');
  await page.locator('#dev-dossier .dk-bewijs-klap > summary').click();
  await page.reload();
  await page.waitForLoadState('networkidle');
  await go('Alle ontwikkelingen');
  // De lijst: de gevalideerde ontwikkeling staat als rij bij haar opgave; de rij opent het paneel, het paneel de hele kaart met bewijs.
  await openKaart('E2E: gevalideerde baseline');
  assert.ok(await page.locator('#dev-dossier .dk-bewijs li').count() >= 2, 'het dossier toont de signalen met akkoord als bewijs');
  // Onder het dossier staan de stappen van dezelfde ontwikkeling.
  const gevalideerd = () => page.locator('#dev-werk #followed-root .fd-dev').first();
  await gevalideerd().locator('.fd-opgaven [data-fd-opgaven-jev]').click();
  await page.locator('#fd-message-gevolgd').filter({hasText: /Opgaven getoetst door Jev/}).waitFor({timeout: 30000});
  const rijen = gevalideerd().locator('.fd-opgaven [data-fd-opgave]');
  assert.ok(await rijen.filter({hasText: 'voorstel van Jev'}).count() >= 1, 'Jev stelt minstens één opgave voor, met kans');
  const eiwit = gevalideerd().locator('.fd-opgaven [data-fd-opgave="VT-EIWIT"]');
  // Richting en fase per opgave bevestigen is een nieuwe versie; de fase in het dossier en de kaartkolom volgen.
  await eiwit.locator('[data-fd-opgave-richting]').selectOption('versterkt');
  await eiwit.locator('[data-fd-opgave-fase]').selectOption('versnellen');
  await eiwit.locator('[data-fd-opgave-ja]').click();
  await gevalideerd().locator('.fd-opgaven [data-fd-opgave="VT-EIWIT"]').filter({hasText: 'bevestigd door medewerker'}).waitFor();
  await page.locator('#dev-dossier [data-dk-fase="versnellen"]').waitFor();
  assert.match(await page.locator('#dev-dossier [data-dk-fase-uitleg]').textContent(), /pilot/, 'de fase staat er met de betekenis uit de kaart');
  await gevalideerd().locator('.fd-opgaven [data-fd-opgave="VT-GEZOND"] [data-fd-opgave-nee]').click();
  await gevalideerd().locator('.fd-opgaven').filter({hasText: 'Raakt niet, volgens een medewerker: Gezonde voeding'}).waitFor();
  const blok = gevalideerd().locator('.fd-opgaven');
  await blok.locator('summary', {hasText: 'Voeg opgave toe'}).click();
  await blok.locator('[data-fd-opgave-nieuw]').selectOption('VT-ZEKERHEID');
  await blok.locator('[data-fd-opgave-nieuw-richting]').selectOption('remt');
  await blok.locator('[data-fd-opgave-voeg]').click();
  await gevalideerd().locator('.fd-opgaven [data-fd-opgave="VT-ZEKERHEID"]').filter({hasText: 'bevestigd door medewerker'}).waitFor();
  // Zet het door: zes haakjes en een oordeel volgens de regels van de ontwikkelkaart.
  assert.equal(await page.locator('#dev-dossier [data-dk-haak]').count(), 6, 'het dossier toont zes haakjes');
  await page.locator('#dev-dossier [data-dk-oordeel]').waitFor();
  // Ieder blok klapt in met een klik op de kop. Een dicht blok blijft dicht als het dossier opnieuw tekent.
  assert.equal(await page.locator('#dev-dossier details[data-dk-klap][open]').count(), 7, 'de zeven blokken staan open');
  const zetDoor = page.locator('#dev-dossier details[data-dk-klap="beweging"]');
  await zetDoor.locator(':scope > summary').click();
  assert.equal(await zetDoor.getAttribute('open'), null, 'het blok staat dicht');
  await page.locator('#dev-dossier [data-dk-terug]').click();
  await page.locator('#dev-kaart-root [data-dk-vak="paneel"] [data-dk-open]').click();
  await page.locator('#dev-dossier details[data-dk-klap="beweging"]').waitFor();
  assert.equal(await zetDoor.getAttribute('open'), null, 'het blok blijft dicht na terug en opnieuw openen');
  await zetDoor.locator(':scope > summary').click();
  await page.locator('#dev-dossier details[data-dk-klap="beweging"][open]').waitFor();
  // Transitieradar: ordening uit de transitiekaart, per opgave een fasebord. Kies een opgave: alleen die opgave, met haar deelopgaven per fase.
  await go('Transitieradar');
  const radar = page.locator('#dev-radar-root');
  await radar.locator('.dk-kruimel').filter({hasText: 'Landbouw en voedsel'}).waitFor();
  await radar.locator('[data-dk-opgave-blok="LV-01"] [data-dk-band="opbouw"] .dk-kaartje[data-dk-fase="versnellen"]').first().waitFor();
  await radar.locator('.dk-opgave-kop[data-dk-opgave="LV-01"]').click();
  await radar.locator('.dk-kruimel strong').filter({hasText: 'Duurzame landbouw en voedselzekerheid'}).waitFor();
  assert.equal(await radar.locator('[data-dk-opgave-blok]').count(), 1, 'alleen de gekozen opgave staat er');
  for (const deel of ['VT-EIWIT', 'VT-ZEKERHEID']) {
    assert.ok(await radar.locator(`.dk-deelopgaven [data-dk-deel="${deel}"]:not(.leeg)`).count() > 0, `de ontwikkeling staat bij ${deel}`);
  }
  assert.ok(await radar.locator('.dk-kaartje[data-dk-fase="versnellen"]').filter({hasText: 'E2E: gevalideerde baseline'}).count() > 0, 'de ontwikkeling staat in de fase versnellen');
  // Opbouw en afbouw staan als eigen band, ook als afbouw leeg is; een fasenaam toont de betekenis; de legenda noemt de onderdelen.
  assert.equal(await radar.locator('[data-dk-opgave-blok="LV-01"] [data-dk-band]').count(), 2, 'een band voor opbouw en een voor afbouw');
  assert.match(await radar.locator('[data-dk-band="opbouw"] [data-dk-bord-fase="emergentie"] .dk-tip').textContent(), /commerciële productie/);
  for (const onderdeel of ['productie', 'consumptie', 'keten']) await radar.locator('.dk-legenda').filter({hasText: onderdeel}).waitFor();
  assert.equal(await radar.locator('.dk-fase-legenda').getAttribute('open'), null, 'de uitleg staat dicht');
  await radar.locator('.dk-fase-legenda > summary').click();
  await radar.locator('.dk-fase-legenda [data-dk-legenda-fase="emergentie"]').filter({hasText: /commerciële productie/}).waitFor();
  assert.equal(await radar.locator('.dk-fase-legenda [data-dk-legenda-fase]').count(), 10, 'vijf fasen opbouw en vijf afbouw');
  await radar.locator('.dk-kruimel [data-dk-opgave=""]').first().click();
  // Een kaartje op de Transitieradar opent de hele ontwikkelkaart op Ontwikkelingen.
  await radar.locator('.dk-kaartje').filter({hasText: 'E2E: gevalideerde baseline'}).first().click();
  await page.locator('#dev-dossier h2').filter({hasText: 'E2E: gevalideerde baseline'}).waitFor();
  assert.equal(await view(), 'developments');
  assert.equal(await page.locator('#dev-dossier .dk-vraag').count(), 0, 'de vragen van Jev staan niet in het dossier');
  const stapJev = gevalideerd().locator('.fd-step', {has: page.locator('h4', {hasText: 'Wat Jev toetst'})});
  assert.ok(await stapJev.locator('.dk-vraag').count() >= 4, 'Werk aan deze ontwikkeling toont de vragen die Jev krijgt');
  // Het dossier is om te lezen: geen knoppen voor beschrijving of score. Die staan bij Werk aan deze ontwikkeling.
  assert.equal(await page.locator('#dev-dossier [data-dk-beschrijf], #dev-dossier [data-dk-bakscore], #dev-dossier [data-dk-controleer]').count(), 0, 'het dossier heeft geen beheerknoppen');
  const beheer = gevalideerd().locator('.fd-stap', {has: page.locator('h4', {hasText: 'Beschrijving en score per bak'})});
  if (await beheer.getAttribute('open') === null) await beheer.locator(':scope > summary').click();
  // Beschrijving opnieuw (AI) met noten naar Alle signalen: een nieuwe versie, herkomst AI; de mens past de tekst aan (herkomst medewerker).
  await beheer.locator('[data-dk-beschrijf]').click();
  await page.locator('#followed-root .dk-bericht').filter({hasText: /Beschrijving geschreven door AI/}).first().waitFor({timeout: 15000});
  await page.locator('#dev-dossier .dk-beschrijving.ai').first().waitFor();
  assert.ok(await page.locator('#dev-dossier .dk-beschrijving .dk-noot').count() >= 2, 'de beschrijving draagt noten naar de signalen');
  await beheer.locator('[data-dk-beschrijving-bewerk]').click();
  await beheer.locator('[data-dk-beschrijving-form] textarea').fill('E2E eerste zin.\nE2E tweede zin.');
  await beheer.locator('[data-dk-beschrijving-form] button[type="submit"]').click();
  await page.locator('#dev-dossier .dk-beschrijving.mens').filter({hasText: 'E2E eerste zin.'}).waitFor();
  // Score per bak (Jev) als voorstel met kans; bevestigen maakt haar menselijk. De score staat bij Werk aan deze ontwikkeling.
  await beheer.locator('[data-dk-bakscore]').click();
  await beheer.locator('.dk-bakscore.ai').waitFor();
  assert.ok(await beheer.locator('.dk-bakscore .dk-chip').filter({hasText: '%'}).count() >= 1, 'de Jev-score toont een kans');
  await beheer.locator('[data-dk-bakscore-bewerk]').click();
  await beheer.locator('[data-dk-bakscore-form] select[name="sociaal"]').selectOption('1');
  await beheer.locator('[data-dk-bakscore-form] button[type="submit"]').click();
  await beheer.locator('.dk-bakscore.mens').waitFor();
  const dev = gevalideerd();
  await dev.waitFor();
  assert.ok(await dev.locator('.pl-status-akkoord').count() >= 2, 'de gevalideerde ontwikkeling draagt minstens 2 signalen met akkoord');
  await page.locator('#followed-root [data-fd-tab="geschiedenis"]').click();
  const log = page.locator('.fd-history-all li').filter({hasText: 'E2E: gevalideerde baseline'});
  assert.ok(await log.filter({hasText: 'Gevalideerd'}).count() > 0, 'de validatie staat met tijdstip in de geschiedenis');
  assert.ok(await log.locator('time').count() > 0);
});

test('21b. ontwikkelingen: één lijst per transitie en opgave; sorteren, filteren, inklappen, paneel, hele kaart en Transitieradar', async () => {
  // Drie gevolgde ontwikkelingen in één deelopgave, met andere aantallen signalen en fasen: de gevalideerde baseline en twee kopieën.
  const BASIS = 'E2E: gevalideerde baseline', WEINIG = 'E2E: kopie met weinig signalen', ZONDER = 'E2E: kopie zonder fase';
  await page.route(/\/api\/research\/followed-developments\?/, async route => {
    const response = await route.fetch();
    const data = await response.json();
    const basis = data.followed.find(o => o.title === BASIS);
    const kopie = (title, akkoord, fase, i) => ({...structuredClone(basis), baseline_id: `${basis.baseline_id}-kopie-${i}`, title,
      counts: {...basis.counts, akkoord}, fase: fase ? {...basis.fase, fase} : null, fase_voorstel: null, dossier: {...structuredClone(basis.dossier), kop: {...basis.dossier.kop, titel: title}}});
    data.followed.push(kopie(WEINIG, 1, 'experimenteren', 1), kopie(ZONDER, basis.counts.akkoord + 10, null, 2));
    await route.fulfill({response, json: data});
  });
  try {
    await lijstEnRadar(BASIS, WEINIG, ZONDER);
  } finally {
    await page.unrouteAll({behavior: 'ignoreErrors'});
  }
});

async function lijstEnRadar(BASIS, WEINIG, ZONDER) {
  await go('Alle ontwikkelingen');
  const lijst = page.locator('#dev-kaart-root');
  const vorm = () => lijst.getAttribute('data-dk-vorm');
  const paneelTitel = () => lijst.locator('[data-dk-vak="paneel"] h3').textContent();
  assert.equal(await vorm(), 'lijst', 'Ontwikkelingen opent als lijst, zonder paneel');
  const transitie = lijst.locator('details.dk-transitie[data-dk-klap="transitie:LV"]');
  const opgave = lijst.locator('details.dk-opg[data-dk-tabel="LV-01"]');
  await opgave.locator('tr[data-dk-rij]').filter({hasText: BASIS}).waitFor();
  // De rijen van de groep met de baseline, in de volgorde op het scherm.
  const groep = () => opgave.locator('tbody').evaluate((tbody, basis) => {
    const groepen = [[]];
    for (const tr of tbody.rows) {
      if (tr.classList.contains('dk-groep')) groepen.push([]);
      else if (tr.offsetParent) groepen[groepen.length - 1].push(tr.querySelector('.dk-rij-titel').textContent.trim());
    }
    return groepen.find(g => g.includes(basis)) || [];
  }, BASIS);
  const sorteer = kolom => opgave.locator(`[data-dk-sorteer="${kolom}"]`).click();
  const ariaSort = kolom => opgave.locator(`th:has([data-dk-sorteer="${kolom}"])`).getAttribute('aria-sort');
  assert.deepEqual(await groep(), [ZONDER, BASIS, WEINIG], 'zonder keuze: de meeste signalen met akkoord bovenaan');
  // Sorteren: een klik op een kop sorteert in haar eigen richting; nog een klik draait de richting om. Lege waarden staan achteraan.
  await sorteer('signalen');
  assert.equal(await ariaSort('signalen'), 'descending');
  await sorteer('signalen');
  assert.equal(await ariaSort('signalen'), 'ascending');
  assert.deepEqual(await groep(), [WEINIG, BASIS, ZONDER], 'Signalen oplopend: de minste signalen bovenaan');
  await sorteer('titel');
  assert.equal(await ariaSort('titel'), 'ascending');
  assert.equal(await ariaSort('signalen'), null, 'alleen de gekozen kolom heeft aria-sort');
  assert.deepEqual(await groep(), [BASIS, WEINIG, ZONDER], 'Ontwikkeling: op alfabet');
  await sorteer('fase');
  assert.deepEqual(await groep(), [WEINIG, BASIS, ZONDER], 'Fase: experimenteren voor versnellen, zonder fase achteraan');
  await sorteer('fase');
  assert.deepEqual(await groep(), [BASIS, WEINIG, ZONDER], 'Fase omgekeerd: zonder fase blijft achteraan');
  // Fasefilter: alleen de rijen van die fase.
  await opgave.locator('[data-dk-fasefilter]').selectOption('versnellen');
  const fasen = await opgave.locator('tbody tr[data-dk-rij] td:nth-child(2)').allTextContents();
  assert.ok(fasen.length > 0 && fasen.every(f => f.trim() === 'versnellen'), `alleen versnellen: ${fasen}`);
  assert.deepEqual(await groep(), [BASIS]);
  await opgave.locator('[data-dk-fasefilter]').selectOption('');
  // Zoeken: typen blijft in het zoekveld en filtert de lijst. De chip Voorgesteld toont alleen voorstellen.
  await lijst.locator('[data-dk-zoek]').click();
  await page.keyboard.type('kopie zonder');
  assert.equal(await lijst.locator('[data-dk-zoek]').inputValue(), 'kopie zonder', 'de focus blijft in het zoekveld');
  assert.deepEqual((await lijst.locator('.dk-rij-titel').allTextContents()).map(t => t.trim()), [ZONDER]);
  await lijst.locator('[data-dk-zoek]').fill('');
  await lijst.locator('[data-dk-status="voorstel"]').click();
  assert.equal(await lijst.locator('[data-dk-status="voorstel"]').getAttribute('aria-pressed'), 'true');
  const rijen = lijst.locator('tr[data-dk-rij]');
  assert.ok(await rijen.count() > 0, 'er is minstens één voorstel');
  assert.equal(await rijen.count(), await lijst.locator('tr[data-dk-rij].is-voorstel').count(), 'Voorgesteld toont alleen voorstellen');
  await lijst.locator('[data-dk-status="alle"]').click();
  // Inklappen: een dichte opgave en transitie blijven dicht als de lijst opnieuw tekent.
  await opgave.locator(':scope > summary').click();
  assert.equal(await opgave.getAttribute('open'), null, 'de opgave staat dicht');
  await transitie.locator(':scope > summary').click();
  assert.equal(await transitie.getAttribute('open'), null, 'de transitie staat dicht');
  await lijst.locator('[data-dk-status="gevolgd"]').click();
  await lijst.locator('[data-dk-status="alle"]').click();
  assert.equal(await transitie.getAttribute('open'), null, 'de transitie blijft dicht als de lijst opnieuw tekent');
  await transitie.locator(':scope > summary').click();
  assert.equal(await opgave.getAttribute('open'), null, 'de opgave blijft dicht als de lijst opnieuw tekent');
  await opgave.locator(':scope > summary').click();
  // Paneel: een klik op de rij opent de korte kaart; Sluit en Escape sluiten haar. Pijl omlaag opent de volgende rij.
  await rijVan(BASIS).click();
  assert.equal(await vorm(), 'paneel');
  assert.equal((await paneelTitel()).trim(), BASIS);
  await lijst.locator('[data-dk-sluit]').click();
  assert.equal(await vorm(), 'lijst');
  assert.equal(await lijst.locator('[data-dk-vak="paneel"]').isVisible(), false, 'het paneel is weg');
  await rijVan(BASIS).locator('.dk-rij-titel').click();
  await page.keyboard.press('Escape');
  assert.equal(await vorm(), 'lijst', 'Escape sluit het paneel');
  const zichtbaar = (await lijst.locator('.dk-rij-titel:visible').allTextContents()).map(t => t.trim());
  await rijVan(BASIS).locator('.dk-rij-titel').click();
  await page.keyboard.press('ArrowDown');
  const volgende = zichtbaar[zichtbaar.indexOf(BASIS) + 1];
  assert.equal((await paneelTitel()).trim(), volgende, 'pijl omlaag opent de volgende rij');
  assert.equal((await page.evaluate(() => document.activeElement.textContent)).trim(), volgende, 'de focus staat op de volgende rij');
  // De hele ontwikkelkaart opent uit het paneel; Terug brengt de lijst met het paneel terug.
  await rijVan(BASIS).click();
  await lijst.locator('[data-dk-vak="paneel"] [data-dk-open]').click();
  await page.locator('#dev-dossier h2').filter({hasText: BASIS}).waitFor();
  assert.equal(await vorm(), 'kaart');
  assert.equal(await lijst.locator('.dk-overzicht').isVisible(), false, 'de lijst staat niet naast de hele kaart');
  await page.locator('#dev-werk #followed-root .fd-dev').waitFor();
  const terug = page.locator('#dev-dossier [data-dk-terug]');
  assert.match(await terug.textContent(), /lijst/);
  await terug.click();
  assert.equal(await vorm(), 'paneel');
  assert.equal((await paneelTitel()).trim(), BASIS);
  // Transitieradar: een kaartje opent de hele kaart op Ontwikkelingen; Terug gaat naar de Transitieradar.
  await go('Transitieradar');
  await page.locator('#dev-radar-root .dk-kaartje').filter({hasText: BASIS}).first().click();
  await page.locator('#dev-dossier h2').filter({hasText: BASIS}).waitFor();
  assert.equal(await view(), 'developments');
  assert.equal(await activeNav(), 'Alle ontwikkelingen');
  assert.match(await terug.textContent(), /Transitieradar/);
  await terug.click();
  await settle();
  assert.equal(await view(), 'radar');
  assert.equal(await activeNav(), 'Transitieradar');
  // Een voorstel opent in het paneel met de knop naar Onder de radar; die opent daar het beoordelingsscherm van dit voorstel.
  await go('Alle ontwikkelingen');
  const voorstel = lijst.locator('tr[data-dk-rij].is-voorstel').first();
  const titel = (await voorstel.locator('.dk-rij-titel').textContent()).trim();
  await voorstel.click();
  assert.equal(await lijst.locator('[data-dk-vak="paneel"] [data-dk-open]').count(), 0, 'een voorstel heeft nog geen hele kaart');
  await lijst.locator('[data-dk-vak="paneel"] [data-dk-beoordeel]').click();
  await settle();
  assert.equal(await view(), 'beoordelen');
  await page.locator('#radar-maak-root .fd-proposal').waitFor();
  assert.equal((await page.locator('#radar-maak-root .fd-beoordeel-kop h3').textContent()).trim(), titel);
}

test('22. briefing: alleen de gevolgde ontwikkelingen, voorstel aangevinkt, één knop, document met PDF en Markdown', async () => {
  const followed = await (await page.request.get(new URL('api/research/followed-developments', BASE).href)).json();
  const titles = new Set(followed.followed.map(d => d.title));
  assert.ok(titles.has('E2E: gevalideerde baseline'));
  await go('Summary');
  const frame = page.frameLocator('#briefing-frame');
  await frame.getByRole('button', {name: 'Eigen periode'}).click();
  await frame.locator('#van').fill('2026-01-01');
  await frame.locator('#tot').fill('2026-12-31');
  await frame.locator('#tot').dispatchEvent('change');
  // De inhoudsopgave is de keuze: het voorstel van de radar staat bij Bekende ontwikkelingen.
  await frame.locator('#inhoud-bekend .toc-naam').first().waitFor({timeout: 10000});
  const gekozen = await frame.locator('#inhoud-bekend .toc-naam').allTextContents();
  for (const title of gekozen) assert.ok(titles.has(title.trim()), `${title} staat niet onder Gevolgd`);
  // Toevoegen opent het paneel met alle bekende ontwikkelingen; daar staat het voorstel aangevinkt.
  await frame.locator('[data-open="bekend"]').click();
  await frame.locator('#lijst-bekend .rij label').first().waitFor();
  const shown = await frame.locator('#lijst-bekend .rij label').allTextContents();
  for (const title of shown) assert.ok(titles.has(title.trim()), `${title} staat niet onder Gevolgd`);
  assert.equal(await frame.locator('#lijst-bekend input[data-bekend]:checked').count(), gekozen.length, 'het paneel vinkt aan wat in de inhoud staat');
  await frame.locator('#paneel-klaar').click();
  assert.equal(await frame.locator('#paneel').isVisible(), false);
  await frame.locator('#maak-briefing:not([disabled])').waitFor();
  await frame.locator('#maak-briefing').click();
  await frame.locator('#briefing-doc article.doc h1').waitFor({timeout: 90000});
  assert.ok((await frame.locator('#briefing-doc article.doc h1').textContent()).trim());
  assert.equal(await frame.locator('#export:not([hidden]) [data-pdf]').count(), 1);
  assert.equal(await frame.locator('#export:not([hidden]) [data-markdown]').count(), 1);
});
