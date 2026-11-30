/*
 * End-to-end test: wat een medewerker opslaat bij ontwikkelingen, blijft bewaard.
 *
 * Pagina's: Onder de radar, strook 1 (beoordelen van een voorstel) en Ontwikkelingen (stappen en dossier).
 * Iedere test doet één handeling zoals een gebruiker: invullen en klikken. Daarna herlaadt de test de pagina
 * en controleert twee dingen: de pagina toont de opgeslagen waarde, en de server geeft precies die waarde
 * terug via GET /api/research/followed-developments (de route die de pagina leest).
 *
 * Iedere test start op een schone database (reset) en maakt zijn eigen startsituatie via de API.
 * De nepmodellen van de demo maken één voorstel: 'Nepontwikkeling rond VT-EIWIT'.
 *
 * Starten: zie tests/e2e/README.md.
 *   RADAR_E2E_URL=http://127.0.0.1:8130/ RADAR_E2E_RESET_CMD=tests/e2e/reset_db.sh node --test tests/e2e/opslaan-ontwikkelingen.e2e.cjs
 */
const {test, before, after, beforeEach, afterEach} = require('node:test');
const assert = require('node:assert/strict');
const {openBrowser, BASE, apiGet, resetDb, goNav} = require('./harness.cjs');

let browser, page, watch;
before(async () => { browser = await openBrowser(); });
after(async () => { await browser?.close(); });
beforeEach(async () => {
  resetDb();
  ({page, watch} = await browser.freshPage());
});
afterEach(async () => { watch.assertClean(); await page.context().close(); });

const OVERZICHT = 'api/research/followed-developments?since=2026-01-01';
const overzicht = () => apiGet(OVERZICHT);
const vind = async id => {
  const d = await overzicht();
  return d.followed.find(x => x.baseline_id === id) || d.proposals.find(x => x.baseline_id === id) || null;
};

/* ---------------------------------------------------------------- startsituatie via de API (niet de handeling die we testen) */
const post = async (path, body = {}) => {
  const response = await fetch(new URL(path, BASE), {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const json = await response.json();
  assert.ok(response.ok, `POST ${path} gaf HTTP ${response.status}: ${JSON.stringify(json)}`);
  return json;
};
const wachtOpJob = async started => {
  for (let i = 0; started.job_id && i < 120; i++) {
    const job = await apiGet(`api/research/jobs/${started.job_id}`);
    if (job.status === 'succeeded') return job.result;
    if (job.status === 'failed') throw new Error(job.error);
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  return null;
};
// Triage en daarna "Stel ontwikkelingen voor (AI)": de nep-AI maakt één voorstel met 20 signalen.
const maakVoorstel = async () => {
  await wachtOpJob(await post('api/research/signal-triage/batch', {scope: 'untriaged'}));
  await wachtOpJob(await post('api/research/followed-developments/propose'));
  const d = await overzicht();
  assert.equal(d.proposals.length, 1, 'de nep-AI maakt één voorstel');
  return d.proposals[0];
};
// Een gevolgde ontwikkeling met signalen met akkoord: het voorstel, gevalideerd.
const maakGevolgd = async () => {
  const voorstel = await maakVoorstel();
  await post(`api/research/followed-developments/${encodeURIComponent(voorstel.baseline_id)}/validate`);
  return vind(voorstel.baseline_id);
};
// Een gevolgde ontwikkeling zonder signalen. De Radar heeft daar geen route voor; het script schrijft haar in de lokale testdatabase.
const bekendeOntwikkeling = () => JSON.parse(require('node:child_process').execFileSync('python3', [require('node:path').join(__dirname, 'maak_bekende_ontwikkeling.py')]).toString());
const bewerk = (id, body) => post(`api/research/followed-developments/${encodeURIComponent(id)}/edit`, body);

/* ---------------------------------------------------------------- navigatie */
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
const start = async () => { await page.goto(BASE); await settle(); };
const herlaad = async () => { await page.reload(); await settle(); };
// Een vraag van de browser (confirm of prompt) beantwoorden zoals de gebruiker: OK, met deze tekst.
const antwoord = tekst => {
  page.removeAllListeners('dialog');
  page.on('dialog', dialog => dialog.accept(tekst).catch(() => {}));
};

// Onder de radar, strook 1: open het beoordelingsscherm van dit voorstel.
const beoordeel = async id => {
  await go('Onder de radar');
  await page.locator('section[data-route="beoordelen"] details[data-odr-strook="1"] > summary').click();
  await page.locator(`#radar-maak-root [data-fd-beoordeel="${id}"]`).click();
  const scherm = page.locator('#radar-maak-root .fd-proposal');
  await scherm.waitFor();
  return scherm;
};
const stap = (scherm, titel) => scherm.locator('.fd-step').filter({has: page.locator('h4', {hasText: titel})});
// Ontwikkelingen: open de hele ontwikkelkaart met een klik op de rij en daarna de knop in het paneel. Staat de hele kaart al open
// en is klaar te zien, dan blijft ze staan; staat een andere open, dan gaat Terug eerst naar de lijst.
const heleKaart = async (rij, klaar) => {
  await go('Alle ontwikkelingen');
  const lijst = page.locator('#dev-kaart-root');
  if (await lijst.getAttribute('data-dk-vorm') === 'kaart') {
    if (await klaar.count()) return;
    await lijst.locator('[data-dk-terug]').click();
  }
  await rij.first().click();
  await lijst.locator('[data-dk-vak="paneel"] [data-dk-open]').click();
  await klaar.waitFor();
};
// Ontwikkelingen: de hele kaart van deze ontwikkeling; haar stappen staan onder Werk aan deze ontwikkeling.
const gevolgdeKaart = async id => {
  const kaart = page.locator(`#followed-root .fd-dev[data-fd-dev="${id}"]`);
  await heleKaart(page.locator(`#dev-kaart-root tr[data-dk-rij="${id}"]`), kaart);
  // Klap alle stappen uit; standaard staat alleen een stap met werk open.
  const dicht = kaart.locator('details.fd-stap:not([open]) > summary');
  while (await dicht.count()) await dicht.first().click();
  return kaart;
};
// Ontwikkelingen: het dossier van de ontwikkeling met deze titel, bovenaan de hele kaart.
const dossier = async titel => {
  const el = page.locator('#dev-dossier');
  await heleKaart(page.locator('#dev-kaart-root tr[data-dk-rij]').filter({hasText: titel}), el.locator('h2').filter({hasText: titel}));
  return el;
};
const bericht = (selector, tekst) => page.locator(selector).filter({hasText: tekst}).waitFor({timeout: 15000});
// De geschiedenis van één ontwikkeling: de regels die de server bewaart (nieuwste eerst).
const geschiedenis = async id => (await vind(id))?.history.filter(e => e.kind === 'ontwikkeling') ?? [];
// Ontwikkelingen, tab Geschiedenis: de regels van deze ontwikkeling met deze reden.
const geschiedenisRegels = async (titel, reden) => {
  await page.locator('#followed-root [data-fd-tab="geschiedenis"]').click();
  const regels = page.locator('.fd-history-all li').filter({hasText: titel}).filter({hasText: reden});
  await regels.first().waitFor();
  return regels;
};

/* ---------------------------------------------------------------- Onder de radar, strook 1 */

test('1. voorstel: titel en veranderingszin opslaan blijft bewaard', async () => {
  const v = await maakVoorstel();
  const titel = 'E2E-W1 titel van het voorstel', zin = 'E2E-W1 veranderingszin: meer eiwit uit fermentatie.';
  await start();
  // De rij in de wachtrij toont de voorgestelde hoofdinnovatie met haar type.
  const {kaart} = await overzicht();
  const hoofd = kaart.innovaties.find(i => i.id === v.innovatie_voorstel.ids[0]);
  const type = kaart.innovatietypen.find(t => t.id === hoofd.type).naam;
  await go('Onder de radar');
  assert.deepEqual(await page.locator(`#radar-maak-root li[data-fd-dev="${v.baseline_id}"] [data-fd-innovatie]`).allTextContents(),
    [`Innovatie: ${hoofd.naam} (${type})`]);
  const scherm = await beoordeel(v.baseline_id);
  await scherm.locator('[data-fd-title]').fill(titel);
  await scherm.locator('[data-fd-sentence]').fill(zin);
  await scherm.getByRole('button', {name: 'Sla titel en veranderingszin op'}).click();
  await bericht('#fd-message', 'Opgeslagen als nieuwe versie');

  await herlaad();
  const opnieuw = await beoordeel(v.baseline_id);
  assert.equal(await opnieuw.locator('[data-fd-title]').inputValue(), titel);
  assert.equal(await opnieuw.locator('[data-fd-sentence]').inputValue(), zin);
  const opgeslagen = await vind(v.baseline_id);
  assert.equal(opgeslagen.status, 'proposed', 'opslaan valideert niet');
  assert.equal(opgeslagen.title, titel);
  assert.equal(opgeslagen.change_sentence, zin);
  assert.equal((await geschiedenis(v.baseline_id))[0].text, 'Titel of veranderingszin aangepast');
});

test('2. voorstel: "Definitie klopt" bewaart de definitie als bevestigd door een medewerker', async () => {
  const v = await maakVoorstel();
  assert.equal(v.definitie.herkomst, 'ai', 'startsituatie: een AI-definitie');
  await start();
  const scherm = await beoordeel(v.baseline_id);
  await scherm.getByRole('button', {name: 'Definitie klopt'}).click();
  await bericht('#fd-message', 'Definitie bevestigd');

  await herlaad();
  const def = stap(await beoordeel(v.baseline_id), 'Controleer de definitie');
  await def.locator('.fd-state.done', {hasText: 'definitie gecontroleerd'}).waitFor();
  assert.equal(await def.getByRole('button', {name: 'Definitie klopt'}).count(), 0, 'de knop verdwijnt na bevestigen');
  const opgeslagen = await vind(v.baseline_id);
  assert.equal(opgeslagen.definitie.herkomst, 'mens');
  // Bevestigen verandert de inhoud niet.
  assert.equal(opgeslagen.definitie.object, v.definitie.object);
  assert.equal(opgeslagen.definitie.verandering, v.definitie.verandering);
  assert.deepEqual(opgeslagen.definitie.ankers.map(a => a.tekst), v.definitie.ankers.map(a => a.tekst));
  assert.deepEqual(opgeslagen.definitie.grenzen, v.definitie.grenzen);
  assert.equal((await geschiedenis(v.baseline_id))[0].detail, 'Definitie bevestigd door medewerker.');
});

test('3. voorstel: knelpunt uit de kaart koppelen blijft bewaard', async () => {
  const v = await maakVoorstel();
  const toelichting = 'E2E-W1 toelichting bij het knelpunt';
  await start();
  const kern = stap(await beoordeel(v.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  await kern.locator('summary', {hasText: 'Koppel knelpunt'}).click();
  await kern.locator('[data-fd-knel-id]').selectOption('KO2');
  await kern.locator('[data-fd-knel-toelichting]').fill(toelichting);
  await kern.getByRole('button', {name: 'Koppel knelpunt'}).click();
  await bericht('#fd-message', 'Knelpunt gekoppeld');

  await herlaad();
  const opnieuw = stap(await beoordeel(v.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  const getoond = opnieuw.locator('p', {has: page.locator('[data-fd-knel-remove]')});
  assert.match(await getoond.textContent(), /KO2.*te weinig capaciteit.*E2E-W1 toelichting bij het knelpunt/s);
  const {knelpunt} = await vind(v.baseline_id);
  assert.equal(knelpunt.id, 'KO2');
  assert.equal(knelpunt.toelichting, toelichting);
  assert.match(knelpunt.naam, /te weinig capaciteit/);
});

test('4. voorstel: eigen knelpunt koppelen blijft bewaard', async () => {
  const v = await maakVoorstel();
  const naam = 'E2E-W1 eigen knelpunt: geen afzetmarkt';
  await start();
  const kern = stap(await beoordeel(v.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  await kern.locator('summary', {hasText: 'Koppel knelpunt'}).click();
  await kern.locator('[data-fd-knel-naam]').fill(naam);
  await kern.getByRole('button', {name: 'Koppel knelpunt'}).click();
  await bericht('#fd-message', 'Knelpunt gekoppeld');

  await herlaad();
  const opnieuw = stap(await beoordeel(v.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  await opnieuw.locator('p', {hasText: naam}).waitFor();
  const {knelpunt} = await vind(v.baseline_id);
  assert.equal(knelpunt.id, null);
  assert.equal(knelpunt.naam, naam);
});

test('5. voorstel: "Haal weg" ontkoppelt het knelpunt en dat blijft zo', async () => {
  const v = await maakVoorstel();
  await bewerk(v.baseline_id, {knelpunt: {id: 'KO1', toelichting: 'E2E-W1 weg te halen'}});
  await start();
  antwoord('');
  const kern = stap(await beoordeel(v.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  await kern.getByRole('button', {name: 'Haal weg'}).click();
  await bericht('#fd-message', 'Knelpunt weggehaald');

  await herlaad();
  const opnieuw = stap(await beoordeel(v.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  await opnieuw.getByText('Geen knelpunt gekoppeld.').waitFor();
  assert.equal(await opnieuw.locator('[data-fd-knel-remove]').count(), 0);
  assert.equal((await vind(v.baseline_id)).knelpunt, null);
  assert.equal((await geschiedenis(v.baseline_id))[0].detail, 'Knelpunt weggehaald.');
});

test('6. voorstel: "Valideer en volg" maakt er een gevolgde ontwikkeling van, met de ingevulde titel', async () => {
  const v = await maakVoorstel();
  const titel = 'E2E-W1 gevalideerde ontwikkeling';
  await start();
  antwoord('');
  const scherm = await beoordeel(v.baseline_id);
  await scherm.locator('[data-fd-title]').fill(titel);
  await scherm.locator('.fd-klaar').getByRole('button', {name: '✓ Valideer en volg'}).click();
  await page.locator('#dev-dossier h2').filter({hasText: titel}).waitFor({timeout: 15000});

  await herlaad();
  await dossier(titel);
  await go('Onder de radar');
  await page.locator('section[data-route="beoordelen"] details[data-odr-strook="1"] > summary').click();
  assert.equal(await page.locator(`#radar-maak-root [data-fd-beoordeel="${v.baseline_id}"]`).count(), 0, 'het voorstel staat niet meer in de wachtrij');
  const d = await overzicht();
  assert.equal(d.proposals.length, 0);
  const gevolgd = d.followed.find(x => x.baseline_id === v.baseline_id);
  assert.equal(gevolgd?.status, 'accepted');
  assert.equal(gevolgd.title, titel);
  assert.equal(gevolgd.change_sentence, v.change_sentence, 'de veranderingszin blijft');
  // Akkoord volgt de hoofdinnovatie: alleen een signaal met de hoofdinnovatie van de ontwikkeling krijgt akkoord; de rest wacht als voorstel.
  const anker = (gevolgd.innovatie || gevolgd.innovatie_voorstel)?.ids?.[0];
  for (const s of gevolgd.signals) {
    const item = (await apiGet(`api/research/signal-feed?signal_card_id=${encodeURIComponent(s.signal_card_id)}`)).items[0];
    const heeft = Boolean(anker) && (item?.triage?.innovatie || []).includes(anker);
    assert.equal(s.placement_status, heeft ? 'akkoord' : 'voorstel', `${s.signal_card_id}: akkoord volgt de hoofdinnovatie`);
  }
  assert.equal(gevolgd.counts.akkoord, gevolgd.signals.filter(s => s.placement_status === 'akkoord').length);
  assert.equal(gevolgd.signals.length, v.signals.length, 'geen signaal verdwijnt bij valideren');
  assert.ok(gevolgd.history.some(e => e.text === 'Gevalideerd: we volgen deze ontwikkeling' && e.title === titel), 'de validatie staat in de geschiedenis');
});

test('7. voorstel: "Wijs af" met een reden; het voorstel verdwijnt en de reden staat in de geschiedenis', async () => {
  const v = await maakVoorstel();
  const reden = 'E2E-W1 geen echte ontwikkeling';
  await start();
  antwoord(reden);
  const scherm = await beoordeel(v.baseline_id);
  await scherm.getByRole('button', {name: 'Wijs af'}).click();
  await bericht('#fd-message', 'Afgewezen');

  await herlaad();
  await go('Onder de radar');
  await page.locator('section[data-route="beoordelen"] details[data-odr-strook="1"] > summary').click();
  await page.locator('#radar-maak-root').getByText('Geen voorstellen die wachten.').waitFor();
  const d = await overzicht();
  assert.equal(d.proposals.length, 0);
  assert.equal(d.followed.length, 0);
  assert.equal(d.counts.retired, 1);
  const regel = d.history.find(e => e.baseline_id === v.baseline_id && e.kind === 'ontwikkeling');
  assert.equal(regel.text, 'Afgewezen');
  assert.equal(regel.detail, reden);
  // De signalen gaan terug naar Past nergens.
  // Een signaal over hetzelfde bericht staat onder 'related' bij het eerste signaal.
  const bak = new Set((await apiGet('api/research/placements')).bin.flatMap(s => [s, ...(s.related || [])]).map(s => s.signal_card_id));
  assert.deepEqual(v.signals.map(s => s.signal_card_id).filter(id => !bak.has(id)), [], 'alle signalen van het voorstel staan in Past nergens');
});

test('8. voorstel: "Voeg samen" zet de signalen als voorstel onder de bekende ontwikkeling', async () => {
  // Startsituatie: het voorstel en een gevolgde ontwikkeling zonder signalen.
  const v = await maakVoorstel();
  const doel = bekendeOntwikkeling();
  const reden = 'E2E-W1 dezelfde verandering';
  await start();
  antwoord(reden);
  const scherm = await beoordeel(v.baseline_id);
  await scherm.locator('summary', {hasText: 'Voeg samen met bekende'}).click();
  await scherm.locator('[data-fd-merge-target]').selectOption(doel.baseline_id);
  await scherm.getByRole('button', {name: 'Voeg samen'}).click();
  await bericht('#fd-message', 'Samengevoegd');

  await herlaad();
  const kaart = await gevolgdeKaart(doel.baseline_id);
  const d = await overzicht();
  assert.equal(d.proposals.length, 0);
  const bekend = d.followed.find(x => x.baseline_id === doel.baseline_id);
  // Hetzelfde nieuws uit meer bronnen staat als één regel; de regel draagt alle bronnen.
  const regels = kaart.locator('[data-fd-card][data-fd-status="voorstel"]');
  assert.equal(await regels.count(), bekend.nieuwsfeiten.length, 'één regel per nieuwsfeit');
  const bronnen = await regels.evaluateAll(rows => rows.flatMap(r => JSON.parse(r.dataset.fdLeden).map(([id]) => id)).sort());
  assert.deepEqual(bronnen, v.signals.map(s => s.signal_card_id).sort(), 'de signalen staan als voorstel onder de bekende ontwikkeling');
  assert.deepEqual(bekend.signals.map(s => s.signal_card_id).sort(), v.signals.map(s => s.signal_card_id).sort());
  assert.ok(bekend.signals.every(s => s.placement_status === 'voorstel'));
  const regel = d.history.find(e => e.baseline_id === v.baseline_id && e.kind === 'ontwikkeling');
  assert.equal(regel.text, 'Afgewezen');
  assert.equal(regel.detail, `Samengevoegd met ${doel.title}. ${reden}`);
});

test('9. "Trek demo-ontwikkelingen in" haalt alle demo\'s weg en dat blijft zo', async () => {
  const {created} = await post('api/research/baselines/demo');
  assert.ok(created.length > 0, 'startsituatie: demo-ontwikkelingen');
  await start();
  antwoord('');
  await go('Onder de radar');
  await page.locator('section[data-route="beoordelen"] details[data-odr-strook="1"] > summary').click();
  await page.getByRole('button', {name: `Trek ${created.length} demo-ontwikkelingen in`}).click();
  await bericht('#fd-message', `${created.length} demo-ontwikkelingen ingetrokken`);

  await herlaad();
  await go('Onder de radar');
  await page.locator('section[data-route="beoordelen"] details[data-odr-strook="1"] > summary').click();
  await page.locator('#radar-maak-root [data-fd-propose]').waitFor();
  assert.equal(await page.locator('#radar-maak-root [data-fd-retire-demo]').count(), 0, 'de knop verdwijnt: geen demo meer');
  const d = await overzicht();
  assert.equal(d.counts.demo, 0);
  assert.equal(d.followed.length, 0);
  assert.equal(d.counts.retired, created.length);
  const ingetrokken = d.history.filter(e => e.kind === 'ontwikkeling' && e.text === 'Ingetrokken');
  assert.deepEqual(ingetrokken.map(e => e.baseline_id).sort(), created.map(b => b.baseline_id).sort());
});

/* ---------------------------------------------------------------- Ontwikkelingen: stappen */

test('10. gevolgd: titel en veranderingszin als nieuwe versie; de geschiedenis toont de wijziging', async () => {
  const g = await maakGevolgd();
  const titel = 'E2E-W1 nieuwe titel', zin = 'E2E-W1 nieuwe veranderingszin.';
  await start();
  const kaart = await gevolgdeKaart(g.baseline_id);
  await kaart.locator('summary', {hasText: 'Pas titel of veranderingszin aan'}).click();
  await kaart.locator('[data-fd-title]').fill(titel);
  await kaart.locator('[data-fd-sentence]').fill(zin);
  await kaart.getByRole('button', {name: 'Sla op als nieuwe versie'}).click();
  await bericht('#fd-message-gevolgd', 'Opgeslagen als nieuwe versie');

  await herlaad();
  await gevolgdeKaart(g.baseline_id);
  assert.equal((await page.locator('#dev-dossier h2').textContent()).trim(), titel);
  assert.equal((await page.locator('#dev-dossier .dk-intro').textContent()).trim(), zin);
  await geschiedenisRegels(titel, 'Titel of veranderingszin aangepast');
  const opgeslagen = await vind(g.baseline_id);
  assert.equal(opgeslagen.title, titel);
  assert.equal(opgeslagen.change_sentence, zin);
  assert.equal(opgeslagen.version_number, g.version_number + 1);
});

test('11. gevolgd: definitie aanpassen (object, verandering, ankers, grenzen) blijft bewaard', async () => {
  const g = await maakGevolgd();
  const object = 'E2E-W1 zuiveleiwit uit precisiefermentatie';
  const verandering = 'E2E-W1 van proeffabriek naar fabrieksschaal';
  const ankers = ['E2E-W1 nieuwe fabriek voor precisiefermentatie', 'E2E-W1 eerste verkoop van zuiveleiwit uit fermentatie'];
  const grenzen = ['E2E-W1 alleen een aankondiging'];
  await start();
  const kaart = await gevolgdeKaart(g.baseline_id);
  const def = stap(kaart, 'Controleer de definitie');
  await def.locator('summary', {hasText: 'Pas definitie aan'}).click();
  await def.locator('[data-fd-def-object]').fill(object);
  await def.locator('[data-fd-def-change]').fill(verandering);
  await def.locator('[data-fd-def-anchors]').fill(ankers.join('\n'));
  await def.locator('[data-fd-def-bounds]').fill(grenzen.join('\n'));
  await def.getByRole('button', {name: 'Sla definitie op als nieuwe versie'}).click();
  await bericht('#fd-message-gevolgd', 'Definitie opgeslagen');

  await herlaad();
  const opnieuw = stap(await gevolgdeKaart(g.baseline_id), 'Controleer de definitie');
  const getoond = await opnieuw.locator('.fd-def dd').allTextContents();
  assert.ok(getoond.includes(object), `object niet getoond: ${getoond}`);
  assert.ok(getoond.includes(verandering));
  assert.deepEqual(await opnieuw.locator('.fd-def li').allTextContents(), [...ankers.map((a, i) => `A${i + 1}: ${a}`), ...grenzen]);
  const {definitie} = await vind(g.baseline_id);
  assert.equal(definitie.object, object);
  assert.equal(definitie.verandering, verandering);
  assert.deepEqual(definitie.ankers.map(a => a.tekst), ankers);
  assert.deepEqual(definitie.grenzen, grenzen);
  assert.equal(definitie.herkomst, 'mens');
  assert.equal((await geschiedenis(g.baseline_id))[0].detail, 'Definitie aangepast.');
  await geschiedenisRegels(g.title, 'Definitie aangepast.');
});

test('12. gevolgd: kern bevestigen en daarna aanpassen zonder onderwerp; beide versies blijven bewaard', async () => {
  const g = await maakGevolgd();
  await start();
  let kern = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  await kern.locator('summary', {hasText: 'Bevestig kern'}).click();
  await kern.locator('[data-fd-kern-deel]').selectOption('VT-GEZOND');
  await kern.locator('[data-fd-kern-pad]').selectOption('PAD-01');
  assert.equal(await kern.getByLabel('Onderwerp').count(), 0, 'de kern vraagt geen onderwerp; de innovatie is de derde kernwaarde');
  await kern.getByRole('button', {name: 'Bevestig kern als nieuwe versie'}).click();
  await bericht('#fd-message-gevolgd', 'Kern opgeslagen');

  await herlaad();
  kern = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  await kern.locator('.fd-state.done', {hasText: 'kern bevestigd'}).waitFor();
  const {innovatie_voorstel: voorstel} = await vind(g.baseline_id);
  const hoofd = (await overzicht()).kaart.innovaties.find(i => i.id === voorstel.ids[0]).naam;
  const weergave = await kern.locator('.fd-kern > p.small').first().textContent();
  assert.match(weergave, /Gezonde voeding.*Opbouw van duurzame productie/s);
  assert.ok(weergave.includes(`Innovatie: ${hoofd} (voorstel)`), `de kern toont de hoofdinnovatie: ${weergave}`);
  let opgeslagen = (await vind(g.baseline_id)).kern;
  assert.deepEqual([opgeslagen.deelopgave, opgeslagen.pad, opgeslagen.onderwerp, opgeslagen.herkomst], ['VT-GEZOND', 'PAD-01', null, 'mens']);

  // Tweede handeling: een bevestigde kern aanpassen is weer een nieuwe versie.
  await kern.locator('summary', {hasText: 'Pas kern aan'}).click();
  await kern.locator('[data-fd-kern-deel]').selectOption('VT-EIWIT');
  await kern.locator('[data-fd-kern-pad]').selectOption('');
  await kern.getByRole('button', {name: 'Sla kern op als nieuwe versie'}).click();
  await bericht('#fd-message-gevolgd', 'Kern opgeslagen');

  await herlaad();
  kern = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  // Zonder gekozen pad volgt het pad uit de fase en het onderdeel (kern.met_pad); de pagina toont dat pad.
  opgeslagen = (await vind(g.baseline_id)).kern;
  assert.match(await kern.locator('.fd-kern > p.small').first().textContent(), new RegExp(`Eiwittransitie.*Pad:\\s*${opgeslagen.pad_naam || 'nog geen'}`, 's'));
  assert.deepEqual([opgeslagen.deelopgave, opgeslagen.onderwerp, opgeslagen.herkomst], ['VT-EIWIT', null, 'mens']);
  const versies = (await geschiedenis(g.baseline_id)).filter(e => e.detail === 'Kern bevestigd: deelopgave, onderdeel en pad.');
  assert.equal(versies.length, 2, 'iedere bevestiging is een eigen versie');
  assert.equal(await (await geschiedenisRegels(g.title, 'Kern bevestigd')).count(), 2);
});

test('12b. gevolgd: opgave toevoegen met richting en een voorstel van Jev weghalen; beide blijven bewaard', async () => {
  const g = await maakGevolgd();
  await start();
  let stapOpgaven = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  await stapOpgaven.locator('summary', {hasText: 'Voeg opgave toe'}).click();
  await stapOpgaven.locator('[data-fd-opgave-nieuw]').selectOption('VT-ZEKERHEID');
  await stapOpgaven.locator('[data-fd-opgave-nieuw-richting]').selectOption('remt');
  await stapOpgaven.getByRole('button', {name: 'Voeg toe als nieuwe versie'}).click();
  await bericht('#fd-message-gevolgd', 'Opgave bevestigd');

  await herlaad();
  stapOpgaven = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  assert.match(await stapOpgaven.locator('[data-fd-opgave="VT-ZEKERHEID"]').textContent(), /remt.*bevestigd door medewerker/s);
  let opgeslagen = (await vind(g.baseline_id)).opgaven.find(o => o.deelopgave === 'VT-ZEKERHEID');
  assert.deepEqual([opgeslagen.richting, opgeslagen.herkomst], ['remt', 'mens']);

  const jev = (await vind(g.baseline_id)).opgaven.find(o => o.herkomst === 'ai');
  assert.ok(jev, 'Jev stelde bij valideren een opgave voor');
  stapOpgaven = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  await stapOpgaven.locator(`[data-fd-opgave="${jev.deelopgave}"] [data-fd-opgave-nee]`).click();
  await bericht('#fd-message-gevolgd', 'Opgave weggehaald');

  await herlaad();
  stapOpgaven = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig opgaven, kern en knelpunt');
  assert.equal(await stapOpgaven.locator(`[data-fd-opgave="${jev.deelopgave}"]`).count(), 0);
  assert.ok((await vind(g.baseline_id)).opgaven_afgewezen.includes(jev.deelopgave), 'de server bewaart dat de opgave niet geraakt is');
  assert.equal(await (await geschiedenisRegels(g.title, 'weggehaald door medewerker')).count(), 1);
});

test('13. gevolgd: "Stop met volgen" met een reden; de ontwikkeling verdwijnt en de reden staat in de geschiedenis', async () => {
  const g = await maakGevolgd();
  const reden = 'E2E-W1 niet meer relevant';
  await start();
  antwoord(reden);
  const kaart = await gevolgdeKaart(g.baseline_id);
  await kaart.getByRole('button', {name: 'Stop met volgen'}).click();
  // De hele kaart sluit; de uitkomst staat boven de lijst en de rij is weg.
  const lijst = page.locator('#dev-kaart-root');
  await bericht('#dev-kaart-root .dk-melding', 'We volgen deze ontwikkeling niet meer');
  assert.equal(await lijst.getAttribute('data-dk-vorm'), 'lijst');
  assert.equal(await lijst.locator(`tr[data-dk-rij="${g.baseline_id}"]`).count(), 0, 'de ontwikkeling staat niet meer in de lijst');

  await herlaad();
  await go('Alle ontwikkelingen');
  await lijst.locator('.dk-transitie').first().waitFor();
  assert.equal(await lijst.locator(`tr[data-dk-rij="${g.baseline_id}"]`).count(), 0, 'na herladen ook niet');
  const d = await overzicht();
  assert.equal(d.followed.length, 0);
  assert.equal(d.counts.retired, 1);
  const regel = d.history.find(e => e.baseline_id === g.baseline_id && e.kind === 'ontwikkeling');
  assert.deepEqual([regel.text, regel.detail], ['Ingetrokken', reden]);
});

/* ---------------------------------------------------------------- Ontwikkelingen: dossier */

test('14. opgave: een andere fase kiezen en bevestigen blijft bewaard', async () => {
  const g = await maakGevolgd();
  const hoofd = g.opgaven[0].deelopgave;
  await start();
  const rij = () => stap(page.locator(`#followed-root .fd-dev[data-fd-dev="${g.baseline_id}"]`), 'Bevestig opgaven, kern en knelpunt').locator(`[data-fd-opgave="${hoofd}"]`);
  await gevolgdeKaart(g.baseline_id);
  await rij().locator('[data-fd-opgave-fase]').selectOption('emergentie');
  await rij().locator('[data-fd-opgave-ja]').click();
  await bericht('#fd-message-gevolgd', 'Opgave bevestigd');

  await herlaad();
  await gevolgdeKaart(g.baseline_id);
  assert.equal(await rij().locator('[data-fd-opgave-fase]').inputValue(), 'emergentie');
  assert.match(await rij().textContent(), /Fase emergentie \(opbouw\) · bevestigd door medewerker/);
  const opnieuw = await dossier(g.title);
  assert.equal(await opnieuw.locator('[data-dk-fase]').getAttribute('data-dk-fase'), 'emergentie');
  const {opgaven, fase} = await vind(g.baseline_id);
  const plek = opgaven.find(o => o.deelopgave === hoofd).plek;
  assert.deepEqual([plek.fase, plek.kant, plek.herkomst], ['emergentie', 'opbouw', 'mens']);
  assert.deepEqual([fase.fase, fase.herkomst], ['emergentie', 'mens'], 'de fase van de ontwikkeling is die van de hoofdopgave');
  assert.match((await geschiedenis(g.baseline_id))[0].detail, /bevestigd door medewerker, .*fase emergentie\./);
  await geschiedenisRegels(g.title, 'fase emergentie');
});

test('15. opgave: "Klopt" bevestigt de voorgestelde fase', async () => {
  const g = await maakGevolgd();
  const hoofd = g.opgaven[0];
  const voorstel = hoofd.plek?.fase;
  assert.ok(voorstel && hoofd.plek.herkomst === 'voorstel', 'startsituatie: de signaalkaarten geven een fasevoorstel');
  await start();
  const rij = () => stap(page.locator(`#followed-root .fd-dev[data-fd-dev="${g.baseline_id}"]`), 'Bevestig opgaven, kern en knelpunt').locator(`[data-fd-opgave="${hoofd.deelopgave}"]`);
  await gevolgdeKaart(g.baseline_id);
  assert.equal(await rij().locator('[data-fd-opgave-fase]').inputValue(), voorstel, 'het voorstel staat al gekozen');
  await rij().locator('[data-fd-opgave-ja]').click();
  await bericht('#fd-message-gevolgd', 'Opgave bevestigd');

  await herlaad();
  const opnieuw = await dossier(g.title);
  assert.equal(await opnieuw.locator('[data-dk-fase]').getAttribute('data-dk-fase'), voorstel);
  assert.equal(await opnieuw.locator('[data-dk-fase]').getAttribute('data-dk-herkomst'), 'mens');
  const plek = (await vind(g.baseline_id)).opgaven.find(o => o.deelopgave === hoofd.deelopgave).plek;
  assert.deepEqual([plek.fase, plek.herkomst], [voorstel, 'mens']);
});

test('15b. te bevestigen: de knop filtert de lijst en het dossier wijst naar de stap', async () => {
  const g = await maakGevolgd();
  await start();
  await go('Alle ontwikkelingen');
  const lijst = page.locator('#dev-kaart-root');
  await lijst.locator('[data-dk-bevestigen]').click();
  const rij = lijst.locator(`tr[data-dk-rij="${g.baseline_id}"]`);
  assert.match(await rij.textContent(), /te bevestigen/);
  assert.equal(await lijst.locator('tr[data-dk-rij]').count(), await lijst.locator('tr[data-dk-rij]').filter({hasText: 'te bevestigen'}).count(), 'alleen rijen met iets te bevestigen');
  await rij.click();
  await lijst.locator(`[data-dk-vak="paneel"] [data-dk-open="${g.baseline_id}"]`).click();
  await page.locator('#dev-dossier [data-dk-naar-werk]').first().click();
  await page.locator('#dev-werk #followed-root .fd-dev').filter({has: page.locator('h4', {hasText: 'Bevestig innovatie'})}).waitFor();
  assert.equal(await page.locator('#dev-dossier [data-dk-neem-innovatie], #dev-dossier [data-fd-opgave-ja]').count(), 0, 'bevestigen gebeurt in de stappen, niet in het dossier');
});

test('15c. werk: innovatie overnemen; daarna filtert de Transitieradar op die innovatie', async () => {
  const g = await maakGevolgd();
  const {innovatie_voorstel: voorstel} = await vind(g.baseline_id);
  assert.ok(voorstel?.ids?.length, 'de nep-Jev kiest per signaal een innovatie, dus er is een voorstel');
  await start();
  const kaart = await gevolgdeKaart(g.baseline_id);
  await stap(kaart, 'Bevestig innovatie').locator(`[data-dk-neem-innovatie="${g.baseline_id}"]`).click();
  await bericht('#followed-root .dk-bericht', 'Innovatie bevestigd');

  await herlaad();
  await go('Transitieradar');
  const {innovatie} = await vind(g.baseline_id);
  assert.deepEqual([innovatie.ids, innovatie.herkomst], [voorstel.ids, 'mens']);
  assert.equal(await page.locator(`#dev-radar-root [data-dk-innovatie="zonder"]`).count(), 0, 'geen ontwikkeling zonder innovatie meer');
  await page.locator('#dev-radar-root [data-dk-innovatie-kies]').selectOption(voorstel.ids[0]);
  assert.ok(await page.locator(`#dev-radar-root [data-dk-open="${g.baseline_id}"]`).count() > 0, 'de ontwikkeling staat in het filter');
  const opnieuw = await gevolgdeKaart(g.baseline_id);
  assert.equal(await opnieuw.locator(`[data-dk-neem-innovatie="${g.baseline_id}"]`).count(), 0, 'er valt geen innovatie meer over te nemen');
});

test('15d. werk: bewust geen vaste innovatie zet het voorstel uit', async () => {
  const g = await maakGevolgd();
  await start();
  const el = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig innovatie');
  await el.locator('summary', {hasText: 'Kies zelf'}).click();
  await el.locator('input[name="geen"]').check();
  assert.ok(await el.locator('input[name="hoofd"]').first().isDisabled(), 'geen vaste innovatie zet de keuzes uit');
  await el.getByRole('button', {name: 'Bevestig innovatie'}).click();
  await bericht('#followed-root .dk-bericht', 'geen vaste innovatie');

  const {innovatie, innovatie_voorstel: voorstel} = await vind(g.baseline_id);
  assert.deepEqual([innovatie.ids, innovatie.herkomst, voorstel], [[], 'mens', null]);
  await herlaad();
  await go('Alle ontwikkelingen');
  const opnieuw = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig innovatie');
  assert.match(await opnieuw.textContent(), /Bevestigd: geen vaste innovatie/);
  assert.equal(await opnieuw.locator(`[data-dk-neem-innovatie="${g.baseline_id}"]`).count(), 0, 'er valt geen voorstel meer over te nemen');
});

test('15e. werk: hoofdinnovatie en één die zij ook raakt; de kaart toont beide', async () => {
  const g = await maakGevolgd();
  const {kaart} = await overzicht();
  const [hoofd, ook, derde, vierde] = kaart.innovaties.filter(i => !i.ondersteunend && i.type !== 'technologisch').concat(kaart.innovaties.filter(i => i.type === 'technologisch' && !i.ondersteunend));
  await start();
  const el = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig innovatie');
  await el.locator('summary', {hasText: 'Kies zelf'}).click();
  await el.locator(`input[name="hoofd"][value="${hoofd.id}"]`).check();
  assert.ok(await el.locator(`input[name="raakt_ook"][value="${hoofd.id}"]`).isDisabled(), 'de hoofdinnovatie raakt zichzelf niet ook');
  for (const i of [ook, derde]) await el.locator(`input[name="raakt_ook"][value="${i.id}"]`).check();
  assert.ok(await el.locator(`input[name="raakt_ook"][value="${vierde.id}"]`).isDisabled(), 'hoogstens twee die zij ook raakt');
  await el.locator(`input[name="raakt_ook"][value="${derde.id}"]`).uncheck();
  await el.getByRole('button', {name: 'Bevestig innovatie'}).click();
  await bericht('#followed-root .dk-bericht', 'Innovatie bevestigd');

  const {innovatie} = await vind(g.baseline_id);
  assert.deepEqual([innovatie.ids, innovatie.herkomst], [[hoofd.id, ook.id], 'mens']);
  await herlaad();
  await go('Alle ontwikkelingen');
  const opnieuw = stap(await gevolgdeKaart(g.baseline_id), 'Bevestig innovatie');
  assert.equal(await opnieuw.locator('[data-dk-innovatie-stand]').textContent(), `Bevestigd: ${hoofd.naam}. Raakt ook: ${ook.naam}.`);
  const over = page.locator('#dev-dossier [data-dk-blok="over"]');
  const anker = over.locator(`[data-dk-hoofdinnovatie="${hoofd.id}"]`);
  assert.ok((await anker.textContent()).includes(hoofd.naam), 'de hoofdinnovatie staat in het dossier');
  assert.equal(await anker.locator('.dk-ok-chip').textContent(), kaart.innovatietypen.find(t => t.id === hoofd.type).naam);
  assert.equal(await over.locator('[data-dk-raakt-ook]').textContent(), `Raakt ook: ${ook.naam}`);
  assert.equal(await over.locator('.dk-tk-raster .dk-sub', {hasText: 'Verandert in het systeem'}).count(), 0, 'geen mechanismen zonder technologie');
});

test('16. beheer: beschrijving aanpassen is een nieuwe versie van de medewerker', async () => {
  const g = await maakGevolgd();
  await post(`api/research/followed-developments/${encodeURIComponent(g.baseline_id)}/beschrijf`);
  const zinnen = ['E2E-W1 eerste zin van de beschrijving.', 'E2E-W1 tweede zin van de beschrijving.'];
  await start();
  const el = stap(await gevolgdeKaart(g.baseline_id), 'Beschrijving en score per bak');
  await el.getByRole('button', {name: 'Pas tekst aan'}).click();
  await el.locator('[data-dk-beschrijving-form] textarea').fill(zinnen.join('\n'));
  await el.getByRole('button', {name: 'Bewaar als nieuwe versie'}).click();
  await bericht('#followed-root .dk-bericht', 'Beschrijving bewaard');

  await herlaad();
  const opnieuw = await dossier(g.title);
  const tekst = await opnieuw.locator('.dk-beschrijving.mens .dk-tekst').textContent();
  for (const zin of zinnen) assert.ok(tekst.includes(zin), `"${zin}" ontbreekt in het dossier`);
  assert.match(await opnieuw.locator('.dk-beschrijving').textContent(), /aangepast door een medewerker/);
  const {beschrijving} = await vind(g.baseline_id);
  assert.equal(beschrijving.herkomst, 'mens');
  assert.deepEqual(beschrijving.zinnen.map(z => z.zin), zinnen);
  assert.equal((await geschiedenis(g.baseline_id))[0].detail, 'Beschrijving aangepast door medewerker.');
  await geschiedenisRegels(g.title, 'Beschrijving aangepast door medewerker.');
});

test('17. beheer: score per bak bevestigen en aanpassen blijft bewaard', async () => {
  const g = await maakGevolgd();
  await post(`api/research/followed-developments/${encodeURIComponent(g.baseline_id)}/bakscore`);
  const gekozen = {ecologisch: '2', sociaal: '-1', economisch: '1'};
  await start();
  const el = stap(await gevolgdeKaart(g.baseline_id), 'Beschrijving en score per bak');
  await el.getByRole('button', {name: 'Bevestig of pas aan'}).click();
  for (const [bak, waarde] of Object.entries(gekozen)) await el.locator(`[data-dk-bakscore-form] select[name="${bak}"]`).selectOption(waarde);
  await el.getByRole('button', {name: 'Bevestig score'}).click();
  await bericht('#followed-root .dk-bericht', 'Score per bak bevestigd');

  await herlaad();
  const opnieuw = stap(await gevolgdeKaart(g.baseline_id), 'Beschrijving en score per bak');
  await opnieuw.locator('.dk-bakscore.mens').waitFor();
  const chips = await opnieuw.locator('.dk-bakscore .dk-chip').allTextContents();
  assert.deepEqual(chips.map(c => c.trim()), ['Ecologisch: +2 helpt sterk', 'Sociaal-ethisch: -1 remt', 'Economisch: +1 helpt']);
  const {bakscore} = await vind(g.baseline_id);
  assert.equal(bakscore.herkomst, 'mens');
  assert.deepEqual(Object.fromEntries(Object.entries(bakscore.scores).map(([k, s]) => [k, String(s.score)])), gekozen);
  assert.equal((await geschiedenis(g.baseline_id))[0].detail, 'Score per bak bevestigd door medewerker.');
  await geschiedenisRegels(g.title, 'Score per bak bevestigd door medewerker.');
});

test('18. beheer: de rondes voor ontwikkelingen staan in Beheer, niet op Ontwikkelingen', async () => {
  await maakGevolgd();
  await start();
  await go('Alle ontwikkelingen');
  assert.equal(await page.locator('#followed-root [data-fd-opgaven-alle], #followed-root [data-fd-beleid-alle], #followed-root [data-fd-briefing-alle]').count(), 0, 'geen rondeknoppen op Ontwikkelingen');
  await go('Beheer');
  const paneel = page.locator('#jev-rondes-panel');
  if (await paneel.locator('.admin-toggle[aria-expanded="false"]').count()) await paneel.locator('.admin-toggle').click();
  for (const knop of ['Schrijf beschrijving en duiding (AI)', 'Bepaal opgaven (Jev)', 'Toets beleid (Jev)', 'Bereid briefing voor (Jev)']) await paneel.getByRole('button', {name: knop}).waitFor();
  assert.match(await paneel.locator('.fd-rondes').textContent(), /wacht/);
});

test('19. beoordelen: bovenaan staat of het voorstel klaar is om te volgen', async () => {
  const v = await maakVoorstel();
  await start();
  const scherm = await beoordeel(v.baseline_id);
  const klaar = scherm.locator('.fd-klaar');
  await klaar.waitFor();
  assert.ok(await klaar.getByRole('button', {name: '✓ Valideer en volg'}).isEnabled(), 'de knop staat ook bovenaan');
  assert.match(await klaar.textContent(), v.signals.some(s => s.placement_status === 'voorstel') ? /nog te controleren/ : /Klaar om te volgen/);
});

test('20. beheer: de AI schrijft beschrijving en duiding van een ontwikkeling zonder tekst, in één ronde', async () => {
  const g = await maakGevolgd();
  assert.equal((await vind(g.baseline_id)).beschrijving, null, 'startsituatie: nog geen beschrijving');
  await start();
  await go('Beheer');
  const paneel = page.locator('#jev-rondes-panel');
  if (await paneel.locator('.admin-toggle[aria-expanded="false"]').count()) await paneel.locator('.admin-toggle').click();
  await paneel.getByRole('button', {name: 'Schrijf beschrijving en duiding (AI)'}).click();
  await paneel.locator('[data-fd-message]').filter({hasText: /beschrijving.* geschreven/}).waitFor({timeout: 30000});
  const {beschrijving, duiding} = await vind(g.baseline_id);
  assert.equal(beschrijving?.herkomst, 'ai');
  assert.equal(duiding?.herkomst, 'ai', 'de duiding staat bij de ontwikkeling');
  assert.ok(duiding.onderdelen.some(o => o.zinnen.length), 'de duiding heeft zinnen');
});

test('21. dossier: de regio per signaal staat bij het bewijs, en Alle signalen filtert op regio', async () => {
  const g = await maakGevolgd();
  const signalen = (await vind(g.baseline_id)).signals.filter(s => s.placement_status === 'akkoord');
  assert.ok(signalen.length && signalen.every(s => s.regio), 'startsituatie: ieder signaal met akkoord heeft een regio');
  await start();
  const el = await dossier(g.title);
  assert.ok(await el.locator('.dk-ev [data-dk-regio-van]').count() > 0, 'de laatste signalen tonen hun regio');
  await el.locator('.dk-bewijs-klap summary').click();
  const scope = signalen[0].regio;
  await el.locator(`[data-dk-regio="${scope}"]`).click();
  const zichtbaar = page.locator('#dev-dossier .dk-bewijs li:not([hidden])');
  assert.equal(await zichtbaar.count(), signalen.filter(s => s.regio === scope).length, 'alleen signalen uit die regio');
  assert.equal(await zichtbaar.locator(`[data-dk-regio-van="${scope}"]`).count(), await zichtbaar.count());
  await page.locator('#dev-dossier [data-dk-regio=""]').click();
  assert.equal(await page.locator('#dev-dossier .dk-bewijs li:not([hidden])').count(), signalen.length, 'Alle toont alles');
});
