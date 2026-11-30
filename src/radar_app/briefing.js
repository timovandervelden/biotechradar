/* De briefing. Links de opzet: periode, opgave en de inhoudsopgave als keuze. Bij de delen per ontwikkeling staat het voorstel
   van de radar; × haalt weg, + opent een paneel met zoeken om toe te voegen. Onderaan de knop en, ingeklapt, de eerdere briefings
   en de instellingen. Rechts het document met PDF en Markdown.
   Alle zichtbare tekst komt uit de kaart briefing. Lezen start geen modelaanroep; alleen "Maak summary" doet dat. */
(() => {
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const vul = (tekst, waarden) => String(tekst).replace(/\{(\w+)\}/g, (_, k) => waarden[k] ?? '');
  const tel = (n, [een, meer]) => `${n} ${n === 1 ? een : meer}`;
  const getal = n => Number(n).toLocaleString('nl-NL');
  const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const dag = value => new Date(`${String(value).slice(0, 10)}T00:00:00`);
  const datum = value => dag(value).toLocaleDateString('nl-NL', {day: 'numeric', month: 'short', year: 'numeric'});
  const datumLang = value => dag(value).toLocaleDateString('nl-NL', {day: 'numeric', month: 'long', year: 'numeric'});
  const periodeTekst = periode => `${datum(periode.van)} tot en met ${datum(periode.tot)}`;
  const periodeLang = periode => `${datumLang(periode.van)} tot en met ${datumLang(periode.tot)}`;
  const host = url => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; } };

  // Zonder JSON antwoordt de radar niet zelf, bijvoorbeeld tijdens een herstart na een uitrol: een lezing probeert het dan nog twee keer.
  const ONBEREIKBAAR = new Set([502, 503, 504]);
  const api = async (path, body, poging = 0) => {
    const response = await fetch(path, body === undefined ? {cache: 'no-store'} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const data = await response.json().catch(() => null);
    if (data && response.ok) return data;
    if (!data && body === undefined && ONBEREIKBAAR.has(response.status) && poging < 2) {
      await new Promise(resolve => setTimeout(resolve, 2000 * (poging + 1)));
      return api(path, body, poging + 1);
    }
    const onbereikbaar = lab.kaart?.pagina.keuze.onbereikbaar;
    throw new Error(data?.error || (onbereikbaar ? vul(onbereikbaar, {status: response.status}) : `Fout ${response.status}.`));
  };
  const pollJob = (jobId, onTick) => window.wachtOpTaak(api, jobId, onTick);

  /* ------------------------------------------------------------------ stap 1 tot 3 */
  const lab = {kaart: null, overzicht: null, periode: null, periodeKeuze: '', opgave: '', bekend: new Set(), onder: new Set(), alleenNederland: false,
    paneel: null, zoek: '',
    schatting: null, schatVraag: 0, schatKlok: null, bezig: false, runs: [], vergelijk: [], bijlage: null, bijlageUit: new Set()};
  const tekst = () => lab.kaart.pagina;
  const bewegingLabel = id => lab.kaart.beweging.find(b => b.id === id)?.label || id;
  const bewegingBadge = id => `<span class="badge b-${esc(id)}">${esc(bewegingLabel(id))}</span>`;
  const badge = (soort, inhoud = soort) => `<span class="badge h-${esc(soort)}">${esc(inhoud)}</span>`;

  const vandaagPeriode = dagen => {
    const tot = new Date();
    const van = new Date(tot);
    van.setDate(van.getDate() - (dagen - 1));
    return {van: iso(van), tot: iso(tot)};
  };
  const renderPeriodeKnoppen = () => {
    $('periodes').innerHTML = tekst().periode.keuzes.map(p => `<button type="button" data-periode="${esc(p.id)}" aria-pressed="${p.id === lab.periodeKeuze}" aria-label="${esc(p.naam)}" title="${esc(p.naam)}">${esc(p.label)}</button>`).join('');
    $('eigen').hidden = lab.periodeKeuze !== 'eigen';
  };
  const kiesPeriode = id => {
    lab.periodeKeuze = id;
    renderPeriodeKnoppen();
    const keuze = tekst().periode.keuzes.find(p => p.id === id);
    if (keuze?.dagen) laadOverzicht(vandaagPeriode(keuze.dagen));
    else if (lab.periode) { $('van').value = lab.periode.van; $('tot').value = lab.periode.tot; }
  };

  const zetTeksten = () => {
    const p = tekst();
    $('uitleg').textContent = p.uitleg;
    $('periode-kop').textContent = p.periode.kop;
    $('opgave-kop').textContent = p.opgave.kop;
    $('opgave').title = p.opgave.uitleg;
    $('inhoud-kop').textContent = p.inhoud.kop;
    $('inhoud-uitleg').textContent = p.inhoud.uitleg;
    $('bekend-uitleg').textContent = p.keuze.bekend_uitleg;
    $('alleen-nederland-tekst').textContent = p.keuze.alleen_nederland;
    $('onder-uitleg').textContent = p.keuze.onder_uitleg;
    $('zoek').placeholder = p.paneel.zoek;
    $('zoek').setAttribute('aria-label', p.paneel.zoek);
    $('paneel-klaar').textContent = p.paneel.klaar;
    $('hoe-kop').textContent = p.keuze.hoe;
    $('maak-briefing').textContent = p.maak.kop;
    $('maak-uitleg').textContent = p.maak.uitleg;
    $('instellingen-kop').textContent = p.onder.instellingen;
    $('eerdere-kop').textContent = p.onder.runs;
    $('eerdere-uitleg').textContent = p.onder.runs_uitleg;
    $('leeg-kop').textContent = p.leeg.kop;
    $('leeg-tekst').textContent = p.leeg.tekst;
  };

  // Een rij uit de lijst bekend of onder de radar; `wat` is de data-sleutel van het vinkje.
  const keuzeRij = (b, set, wat) => {
    const aan = set.has(b.baseline_id);
    const meta = b.te_kiezen ? `${b.waarom} ${vul(tekst().keuze.nederland, b.nederland)}.` : tekst().keuze.stil;
    const tags = [bewegingBadge(b.beweging), b.beweging === 'nieuw' && b.richting !== 'stil' ? bewegingBadge(b.richting) : '',
      b.voorstel_radar ? `<span class="badge h-voorstel">${esc(tekst().keuze.voorstel)}</span>` : ''].join('');
    return `<li class="rij${aan ? ' gekozen' : ''}${b.te_kiezen ? '' : ' stil'}">
      <input type="checkbox" id="kies-${esc(b.baseline_id)}" data-${wat}="${esc(b.baseline_id)}"${aan ? ' checked' : ''}${b.te_kiezen ? '' : ' disabled'}>
      <div><label for="kies-${esc(b.baseline_id)}">${esc(b.titel)}</label><div class="rij-tags">${tags}</div></div>
      <div class="rij-meta" title="${esc(meta)}">${esc(meta)}</div></li>`;
  };
  // Per deel van de briefing: de lijst uit het overzicht en de set met wat gekozen is.
  const DELEN = {ontwikkeling: 'bekend', voorgesteld: 'onder'};
  const svg = pad => `<svg viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">${pad}</svg>`;
  const ICOON = {weg: svg('<path d="M4 4l8 8M12 4l-8 8"/>'), plus: svg('<path d="M8 3v10M3 8h10"/>')};
  const lijstVan = wat => wat === 'bekend' ? lab.overzicht.ontwikkelingen : lab.overzicht.voorgesteld;
  const setVan = wat => wat === 'bekend' ? lab.bekend : lab.onder;

  const renderOpgaven = () => {
    const p = tekst().opgave;
    $('opgave').innerHTML = `<option value="">${esc(p.alle)}</option>` + lab.overzicht.opgaven.map(o =>
      `<option value="${esc(o.id)}"${o.id === lab.opgave ? ' selected' : ''}>${esc(vul(p.aantal, {naam: o.naam, aantal: o.bekend + o.onder_de_radar}))}</option>`).join('');
  };
  // De inhoudsopgave: de delen uit de kaart in hun volgorde. Vaste delen achter elkaar staan op één regel.
  const renderInhoud = () => {
    const p = tekst().inhoud;
    const regels = [];
    let vast = [];
    const sluitVast = () => { if (vast.length) regels.push(`<p class="toc-vast">${vast.map(esc).join(' · ')}</p>`); vast = []; };
    for (const deel of lab.kaart.delen) {
      const wat = DELEN[deel.per];
      if (!wat) { vast.push(deel.kop); continue; }
      sluitVast();
      const set = setVan(wat);
      const gekozen = lijstVan(wat).filter(b => set.has(b.baseline_id));
      const erbij = lijstVan(wat).filter(b => b.te_kiezen && !set.has(b.baseline_id)).length;
      const items = gekozen.map(b => `<li class="toc-item"><span class="toc-naam" title="${esc(b.titel)}">${esc(b.titel)}</span>${bewegingBadge(b.beweging)}
        <button type="button" class="weg" data-weg-${wat}="${esc(b.baseline_id)}" aria-label="${esc(vul(p.weg, {naam: b.titel}))}" title="${esc(vul(p.weg, {naam: b.titel}))}">${ICOON.weg}</button></li>`).join('');
      regels.push(`<div class="toc-deel" id="inhoud-${wat}"><h3 class="toc-lbl"><span>${esc(deel.kop)}</span><span class="toc-n">${gekozen.length}</span></h3>
        ${items ? `<ul class="toc-items">${items}</ul>` : `<p class="toc-niets">${esc(p.niets)}</p>`}
        <button type="button" class="toc-plus" data-open="${wat}" aria-expanded="${lab.paneel === wat}" aria-controls="paneel">${ICOON.plus}${esc(vul(p.toevoegen[wat], {aantal: erbij}))}</button></div>`);
    }
    vast.push(...p.vast);
    sluitVast();
    $('inhoud').innerHTML = regels.join('');
  };
  const renderPaneel = () => {
    const o = lab.overzicht;
    const k = tekst().keuze;
    const zoek = lab.zoek.trim().toLowerCase();
    const past = b => !zoek || String(b.titel).toLowerCase().includes(zoek);
    // Een gekozen ontwikkeling blijft zichtbaar bij het filter Nederland, zodat het filter niets verbergt wat in de briefing gaat.
    const bekend = o.ontwikkelingen.filter(b => past(b) && (!lab.alleenNederland || b.nederland.nederlands > 0 || lab.bekend.has(b.baseline_id)));
    const onder = o.voorgesteld.filter(past);
    const leeg = woord => `<li class="rij-leeg">${esc(zoek ? tekst().paneel.geen_treffer : vul(k.geen, {wat: woord}))}</li>`;
    $('lijst-bekend').innerHTML = bekend.length ? bekend.map(b => keuzeRij(b, lab.bekend, 'bekend')).join('') : leeg(k.telwoorden.ontwikkelingen[1]);
    $('lijst-onder').innerHTML = onder.length ? onder.map(b => keuzeRij(b, lab.onder, 'onder')).join('') : leeg(k.telwoorden.voorgesteld[1]);
  };
  const renderLijsten = () => {
    const o = lab.overzicht;
    const k = tekst().keuze;
    renderOpgaven();
    renderInhoud();
    renderPaneel();
    $('beleid-hint').textContent = vul(k.beleid, {aantal: tel(o.beleid.kandidaten, k.telwoorden.beleid)});
    $('keuzelogica').innerHTML = o.keuzelogica.map(regel => `<li>${esc(regel)}</li>`).join('');
    renderTeller();
  };
  const openPaneel = wat => {
    lab.paneel = wat;
    lab.zoek = '';
    $('zoek').value = '';
    $('paneel').dataset.lijst = wat;
    $('paneel-kop').textContent = tekst().paneel.kop[wat];
    $('paneel').hidden = false;
    renderPaneel();
    renderInhoud();
    renderTeller();
    $('zoek').focus();
  };
  const sluitPaneel = () => {
    if (!lab.paneel) return;
    const wat = lab.paneel;
    lab.paneel = null;
    $('paneel').hidden = true;
    renderInhoud();
    document.querySelector(`[data-open="${wat}"]`)?.focus();
  };

  const grens = wat => lab.kaart.grenzen[wat];
  const keuzeFout = () => {
    const k = tekst().keuze;
    for (const [wat, set, woord] of [['bekend', lab.bekend, k.telwoorden.ontwikkelingen], ['onder_de_radar', lab.onder, k.telwoorden.voorgesteld]]) {
      const [min, max] = grens(wat);
      if (set.size > max) return vul(k.te_veel, {max, wat: woord[max === 1 ? 0 : 1]});
      if (set.size < min) return vul(k.te_weinig, {min, wat: woord[min === 1 ? 0 : 1]});
    }
    return '';
  };
  const renderTeller = () => {
    const k = tekst().keuze;
    $('teller').textContent = vul(k.teller, {bekend: tel(lab.bekend.size, k.telwoorden.ontwikkelingen), onder: tel(lab.onder.size, k.telwoorden.voorgesteld)});
    const [, maxBekend] = grens('bekend');
    const [, maxOnder] = grens('onder_de_radar');
    for (const [lijst, set, wat, max] of [[lab.overzicht.ontwikkelingen, lab.bekend, 'bekend', maxBekend], [lab.overzicht.voorgesteld, lab.onder, 'onder', maxOnder]]) {
      document.querySelectorAll(`#lijst-${wat} input[data-${wat}]`).forEach(i => {
        const rij = lijst.find(b => b.baseline_id === i.dataset[wat]);
        i.disabled = !rij?.te_kiezen || (!i.checked && set.size >= max);
      });
    }
    const fout = keuzeFout();
    const s = lab.schatting;
    const meter = $('meter');
    if (fout) {
      $('schatting').innerHTML = `<span class="fout">${esc(fout)}</span>`;
    } else if (s?.grens) {
      const te_groot = s.invoer_tokens > s.grens;
      // Alleen een te grote invoer staat als tekst bij de knop; anders draagt de meter de schatting.
      $('schatting').innerHTML = te_groot ? `<span class="fout">${esc(vul(k.te_groot, {tokens: getal(s.invoer_tokens), grens: getal(s.grens)}))}</span>` : '';
      meter.title = vul(k.schatting, {tokens: getal(s.invoer_tokens), grens: getal(s.grens)});
      meter.firstElementChild.style.width = `${Math.min(100, Math.round(100 * s.invoer_tokens / s.grens))}%`;
      meter.classList.toggle('vol', te_groot);
    } else if (s?.fout) {
      $('schatting').innerHTML = `<span class="fout">${esc(s.fout)}</span>`;
    } else {
      $('schatting').textContent = '';
    }
    meter.hidden = !s?.grens || Boolean(fout);
    $('maak-briefing').disabled = lab.bezig || Boolean(fout) || !lab.overzicht || Boolean(s?.grens && s.invoer_tokens > s.grens);
  };

  const keuzePayload = () => ({...lab.periode, ...(lab.opgave ? {opgave: lab.opgave} : {}), ...afwijkingen(),
    ontwikkelingen: lab.overzicht.ontwikkelingen.filter(b => lab.bekend.has(b.baseline_id)).map(b => b.baseline_id),
    voorgesteld: lab.overzicht.voorgesteld.filter(b => lab.onder.has(b.baseline_id)).map(b => b.baseline_id)});
  const schat = () => {
    clearTimeout(lab.schatKlok);
    lab.schatting = null;
    renderTeller();
    if (!lab.overzicht || keuzeFout()) return;
    lab.schatKlok = setTimeout(async () => {
      const vraag = ++lab.schatVraag;
      try {
        const data = await api('/api/research/briefing-lab/briefing/schatting', keuzePayload());
        if (vraag === lab.schatVraag) lab.schatting = data;
      } catch (error) { if (vraag === lab.schatVraag) lab.schatting = {fout: error.message}; }
      if (vraag === lab.schatVraag) renderTeller();
    }, 350);
  };

  // De bijlage onder de radar: de code kiest de onderwerpen, de specialist vinkt aan wat meegaat. Geen model.
  const gekozenBijlage = () => (lab.bijlage?.onderwerpen || []).filter(o => !lab.bijlageUit.has(o.sleutel));
  const renderBijlageTeller = () => {
    const n = gekozenBijlage().length;
    $('bijlage-teller').textContent = n ? `${n} van ${lab.bijlage.onderwerpen.length}` : lab.kaart.bijlage.geen;
    $('maak-bijlage').disabled = !n;
  };
  // Per onderwerp: het bedrijf, de technologie en de opgave, op de pagina en in het document gelijk.
  const bijlageTech = o => o.technologie.map(t => t.naam).join(', ');
  const bijlageBron = o => [o.publisher, o.published_at ? datum(o.published_at) : ''].filter(Boolean).join(' · ');
  const laadBijlage = async periode => {
    const opgave = lab.opgave;
    lab.bijlage = null;
    lab.bijlageUit = new Set();
    $('bijlage').innerHTML = '';
    $('bijlage-kiezen').hidden = $('bijlage-maak').hidden = true;
    $('bijlage-status').textContent = lab.kaart?.bijlage?.laden || '';
    const actueel = () => lab.periode === periode && lab.opgave === opgave;
    try {
      const data = await api(`/api/research/briefing-lab/bijlage?${new URLSearchParams({...periode, ...(opgave ? {opgave} : {})})}`);
      if (!actueel()) return;
      lab.bijlage = data;
      $('bijlage-kop').textContent = data.naam;
      $('bijlage-uitleg').textContent = data.uitleg;
      $('bijlage-status').textContent = data.onderwerpen.length ? '' : data.leeg;
      $('bijlage-kiezen').textContent = lab.kaart.bijlage.kiezen;
      $('maak-bijlage').textContent = lab.kaart.bijlage.knop;
      $('bijlage-kiezen').hidden = $('bijlage-maak').hidden = !data.onderwerpen.length;
      $('bijlage').innerHTML = data.onderwerpen.map(o => `<li><label class="kies"><input type="checkbox" data-bijlage="${esc(o.sleutel)}" checked>
        <span><span class="naam">${esc(o.bedrijven.join(', '))}</span><span class="tech">${esc(o.soort)} · ${esc(bijlageTech(o))}</span></span></label>
        <p class="waarom">${esc(o.relevantie)}</p>
        <p class="bron"><a href="${esc(o.url || '#')}" target="_blank" rel="noopener">${esc(o.title || o.sleutel)}</a> <span class="muted">${esc(bijlageBron(o))}</span></p></li>`).join('');
      renderBijlageTeller();
    } catch (error) {
      if (actueel()) $('bijlage-status').textContent = error.message;
    }
  };

  const laadOverzicht = async periode => {
    lab.periode = periode;
    laadBijlage(periode);
    $('periode-tekst').textContent = periodeTekst(periode);
    // De radar telt alle ontwikkelingen en signalen: dat duurt enkele seconden. De teller laat zien dat het ophalen loopt.
    const begin = Date.now();
    const meld = () => { if (lab.periode === periode) $('overzicht-status').textContent = vul(tekst().keuze.laden, {seconden: Math.round((Date.now() - begin) / 1000)}); };
    meld();
    const klok = setInterval(meld, 1000);
    try {
      const opgave = lab.opgave;
      const data = await api(`/api/research/briefing-lab/overzicht?${new URLSearchParams({...periode, ...(opgave ? {opgave} : {})})}`);
      if (lab.periode !== periode || lab.opgave !== opgave) return;
      lab.overzicht = data;
      lab.bekend = new Set(data.ontwikkelingen.filter(b => b.voorstel_radar).map(b => b.baseline_id));
      lab.onder = new Set(data.voorgesteld.filter(b => b.voorstel_radar).map(b => b.baseline_id));
      $('overzicht-status').textContent = '';
      renderLijsten();
      schat();
    } catch (error) {
      if (lab.periode !== periode) return;
      $('overzicht-status').innerHTML = `${esc(error.message)}<button type="button" class="secondary opnieuw" data-opnieuw>${esc(tekst().keuze.opnieuw)}</button>`;
    } finally {
      clearInterval(klok);
    }
  };

  /* ------------------------------------------------------------------ het document */
  const nieuweBronnen = () => {
    const nummers = new Map();
    const lijst = [];
    return {
      lijst,
      nummer: r => {
        const sleutel = r.signal_card_id || String(r.nr);
        if (!nummers.has(sleutel)) { lijst.push(r); nummers.set(sleutel, lijst.length); }
        return nummers.get(sleutel);
      },
      kaart: new Map(),
    };
  };
  const refsHtml = (refs, bronnen, id) => {
    const signalen = refs.filter(r => r.nr !== undefined);
    const kaart = refs.filter(r => r.kaart);
    kaart.forEach(r => bronnen.kaart.set(r.kaart, r.tekst));
    const nummers = [...new Set(signalen.map(r => bronnen.nummer(r)))].sort((a, b) => a - b);
    const voorstel = new Set(signalen.filter(r => r.plaatsing === 'voorstel').map(r => bronnen.nummer(r)));
    // Een kaartverwijzing staat niet als code in de tekst: wat zij betekent, staat onderaan onder de kaarten.
    return nummers.length ? `<sup class="bron">${nummers.map(n => `<a href="#${id}-bron-${n}"${voorstel.has(n) ? ' class="voorstel" title="voorstel"' : ''}>${n}</a>`).join(',')}</sup>` : '';
  };
  const zinnenHtml = (zinnen, bronnen, id) => zinnen.map(z => `${esc(z.text)}${refsHtml(z.refs, bronnen, id)}`).join(' ');
  const labelBadge = label => label ? `<span class="badge b-${esc(label)}">${esc(label)}</span>` : '';

  // Een onderdeel met alinea's is lopende tekst: één alinea per item, zonder tussenkoppen.
  const alineaHtml = (deel, bronnen, id) => `<section class="samenvatting"><h2>${esc(deel.kop)}</h2>${deel.zinnen.map(z => `<p>${zinnenHtml([z], bronnen, id)}</p>`).join('')}</section>`;
  const kortHtml = (deel, bronnen, id) => {
    const secties = deel.secties.filter(s => s.zinnen.length);
    return secties.length ? `<h2>${esc(deel.kop)}</h2><ul class="kort">${secties.map(s => `<li class="${s.label ? esc(s.label) : ''}">
      <span class="label">${esc(s.kop)}${labelBadge(s.label)}</span>${zinnenHtml(s.zinnen, bronnen, id)}</li>`).join('')}</ul>` : '';
  };
  // Welke ontwikkeling zien we: de stand uit de ontwikkelkaart, letterlijk. De definitie staat niet nog eens apart; de kop zegt het al.
  const basisHtml = basis => {
    const t = lab.kaart.document.basis;
    const wat = basis?.wat?.length ? esc(basis.wat.join(' ')) : `<span class="leeg">${esc(t.stand_onbekend)}</span>`;
    return `<p class="basis">${wat}</p>`;
  };
  // De technologie uit de ontwikkelkaart, als eerste regel onder de kop van het onderdeel dat de kaart noemt (basis.onderdeel).
  const technologieHtml = basis => (basis?.technologie || []).map(tech => {
    const t = lab.kaart.document.basis;
    return `<p>${esc(vul(t.technologie, {naam: tech.naam}))}${tech.mechanismen?.length ? ` ${esc(vul(t.mechanismen, {mechanismen: tech.mechanismen.join(', ')}))}` : ''}</p>`;
  }).join('');
  // De duidingsonderdelen uit de ontwikkelkaart, letterlijk: dezelfde koppen en zinnen, met dezelfde noten.
  const duidingHtml = (duiding, ids, bronnen, id) => (duiding?.onderdelen || []).filter(o => o.zinnen.length && ids.includes(o.id))
    .map(o => `<div class="${o.label ? esc(o.label) : ''}"><h4>${esc(o.kop)}${labelBadge(o.label)}</h4><p>${zinnenHtml(o.zinnen, bronnen, id)}</p></div>`).join('');
  const duidingStand = duiding => {
    const t = lab.kaart.document.duiding;
    if (!duiding) return `<p class="leeg">${esc(t.onbekend)}</p>`;
    return `<p class="muted small">${esc(vul(duiding.herkomst === 'mens' ? t.stand_mens : t.stand, {datum: duiding.geschreven_op ? datum(duiding.geschreven_op) : '?'}))}</p>`;
  };
  // De kern direct onder de beschrijving: wat de ontwikkeling betekent voor de transitie en voor de doelen, in één vlak.
  const kernHtml = (duiding, ids, bronnen, id) => {
    const delen = (duiding?.onderdelen || []).filter(o => o.zinnen.length && ids.includes(o.id));
    return delen.length ? `<div class="kern"><p class="kern-kop">${esc(lab.kaart.document.delen.kern)}</p>${delen.map(o => `<p><b>${esc(o.kop)}.</b> ${zinnenHtml(o.zinnen, bronnen, id)}</p>`).join('')}</div>` : '';
  };
  // Per ontwikkeling een genummerde kaart op de route: kop, wat de ontwikkeling is, de kern (betekenis en doelen), dan twee delen
  // onder elkaar: wat er in de periode gebeurde (model) en wat het verder betekent (duiding uit de ontwikkelkaart).
  const ontwikkelingHtml = (item, info, bronnen, id) => {
    const doc = lab.kaart.document;
    const eerst = doc.duiding.eerst || [];
    const rest = (info?.duiding?.onderdelen || []).map(o => o.id).filter(o => !eerst.includes(o));
    const sectieHtml = s => `<div class="${s.label ? esc(s.label) : ''}"><h4>${esc(s.kop)}${labelBadge(s.label)}</h4>${s.id === doc.basis.onderdeel ? technologieHtml(info?.basis) : ''}${s.zinnen.length
      ? `<p>${zinnenHtml(s.zinnen, bronnen, id)}</p>` : `<p class="leeg">${esc(doc.niet_vastgesteld)}</p>`}</div>`;
    const secties = item.secties.some(s => s.zinnen.length) ? item.secties.map(sectieHtml).join('') : `<p class="leeg">${esc(doc.leeg)}</p>`;
    const deel = (kop, inhoud) => `<div class="deel"><p class="deel-kop">${esc(kop)}</p>${inhoud}</div>`;
    return `<section class="ontw" id="${id}-${esc(item.ref)}"><h3>${esc(item.kop || item.naam)}</h3>` +
      basisHtml(info?.basis) + kernHtml(info?.duiding, eerst, bronnen, id) +
      deel(doc.delen.gebeurde, secties) + deel(doc.delen.betekent, duidingHtml(info?.duiding, rest, bronnen, id) + duidingStand(info?.duiding)) + '</section>';
  };
  const voorgesteldHtml = (item, bronnen, id) => {
    const zinnen = item.secties.flatMap(s => s.zinnen);
    return `<div class="nieuw-item">${item.kop ? `<p class="nieuw-naam">${esc(item.naam)}</p>` : ''}<h3>${esc(item.kop || item.naam)}</h3>
      <p>${zinnen.length ? zinnenHtml(zinnen, bronnen, id) : `<span class="leeg">${esc(lab.kaart.document.leeg)}</span>`}</p></div>`;
  };
  const nietGezienHtml = (deel, result, bronnen, id) => {
    const regels = [...(deel?.zinnen || []).map(z => `${esc(z.text)}${refsHtml(z.refs, bronnen, id)}`), ...(result.overzicht?.niet_gezien || []).map(esc)];
    return regels.length ? `<h2>${esc(deel?.kop || '')}</h2><ul class="niet-gezien">${regels.map(r => `<li>${r}</li>`).join('')}</ul>` : '';
  };
  const keuzeTekst = run => {
    const v = lab.kaart.document.verantwoording;
    const keuze = run.opdracht?.keuze;
    if (keuze?.door !== 'specialist') return esc(v.door_radar);
    const namen = soort => Object.values(keuze.anders).flatMap(a => a[soort]).map(x => x.naam).join(', ');
    return [v.door_specialist, namen('erbij') && vul(v.erbij, {namen: namen('erbij')}), namen('eruit') && vul(v.eruit, {namen: namen('eruit')})].filter(Boolean).map(esc).join(' ');
  };
  const woorden = result => [result.kop, ...result.delen.flatMap(d => [d.kop, ...(d.zinnen || []), ...(d.secties || []).flatMap(s => s.zinnen),
    ...(d.items || []).flatMap(i => [i.kop, ...i.secties.flatMap(s => s.zinnen)])])]
    .map(x => typeof x === 'string' ? x : x?.text || '').join(' ').split(/\s+/).filter(Boolean).length;
  const omvangTekst = result => {
    const {max_woorden: max, woorden_per_a4: perA4} = lab.kaart.document.omvang;
    const v = lab.kaart.document.verantwoording;
    const n = woorden(result);
    return esc(vul(v.omvang_tekst, {woorden: n, a4: (Math.ceil(n / perA4 * 2) / 2).toLocaleString('nl-NL')})) + (n > max ? ` ${esc(vul(v.te_lang, {max}))}` : '');
  };
  const verantwoordingHtml = (run, result) => {
    const v = lab.kaart.document.verantwoording;
    const periode = result.overzicht?.periode || run.opdracht?.periode;
    const rij = (kop, inhoud) => `<dt>${esc(kop)}</dt><dd>${inhoud}</dd>`;
    const b = result.overzicht?.beleid;
    const beleid = b ? (b.getoetst ? vul(v.beleid_tekst, {gehouden: b.gehouden, kandidaten: b.kandidaten.length, drempel: getal(b.drempel)}) : v.beleid_niet) : '';
    return `<section class="verantwoording"><h2>${esc(v.kop)}</h2><dl>` +
      (periode ? rij(v.periode, esc(periodeLang(periode))) : '') + rij(v.keuze, keuzeTekst(run)) + rij(v.omvang, omvangTekst(result)) +
      (beleid ? rij(v.beleid, esc(beleid)) : '') +
      rij(v.herkomst, esc(v.herkomst_tekst)) + rij(v.kosten, esc(euro(run.cost_eur))) +
      (run.created_at ? rij(v.gemaakt, esc(when(run.created_at))) : '') + `</dl><p class="slot">${esc(v.slot)}</p></section>`;
  };
  const bronnenHtml = (bronnen, id) => {
    const doc = lab.kaart.document;
    return (bronnen.lijst.length ? `<h2>${esc(doc.bronnen)}</h2><ol class="bronnen">${bronnen.lijst.map((r, n) => `<li id="${id}-bron-${n + 1}">
      <a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.titel)}</a> · ${esc(r.bron || host(r.url))}${r.datum ? ` · ${esc(datum(r.datum))}` : ''}${r.plaatsing === 'voorstel' ? ' · voorstel' : ''}
      ${r.url ? `<span class="url"> ${esc(r.url)}</span>` : ''}</li>`).join('')}</ol>` : '') +
      (bronnen.kaart.size ? `<h2>${esc(doc.kaart)}</h2><ul class="kaartrefs">${[...new Set(bronnen.kaart.values())].map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : '');
  };
  const weggelatenHtml = weggelaten => weggelaten.length ? `<details class="weggelaten"><summary>${esc(weggelaten.length)} ${weggelaten.length === 1 ? 'zin' : 'zinnen'} weggelaten</summary>
    <ul class="compact">${weggelaten.map(w => `<li>${esc(w.sectie)} (${esc(w.reden)}): ${esc(w.text)} <span class="muted">refs ${esc(JSON.stringify(w.refs))}</span></li>`).join('')}</ul></details>` : '';

  // De bijlage als eigen document: per bedrijf de soort vernieuwing, de technologie, de samenvatting, de relevantie en de bron.
  const bijlageHtml = onderwerpen => `<section class="bijlage-doc">
    <div class="route">${onderwerpen.map(o => `<div class="ontw inno"><p class="nieuw-naam">${esc(o.soort)} · ${esc(bijlageTech(o))}</p>
      <h3>${esc(o.bedrijven.join(', '))}</h3>${o.summary ? `<p>${esc(o.summary)}</p>` : ''}
      <div class="inno-reden"><p class="kern-kop">${esc(lab.bijlage.relevantie)}</p><p>${esc(o.relevantie)}</p></div>
      <p class="inno-bron">${esc(lab.kaart.bijlage.bron)}: <a href="${esc(o.url || '#')}" target="_blank" rel="noopener">${esc(o.title || o.sleutel)}</a>${bijlageBron(o) ? ` · ${esc(bijlageBron(o))}` : ''}</p></div>`).join('')}</div></section>`;
  const bijlageDocHtml = onderwerpen => {
    const doc = lab.kaart.document;
    return `<article class="doc" data-periode="${esc(periodeLang(lab.bijlage.periode))}">
      <div class="kop-band"><p class="doc-merk">${esc(doc.titel)}</p><h1>${esc(lab.bijlage.naam)}</h1>
      <p class="doc-meta">${esc(periodeLang(lab.bijlage.periode))}</p><p class="doc-keuze">${esc(lab.bijlage.uitleg)}</p></div>
      ${bijlageHtml(onderwerpen)}</article>`;
  };

  const docHtml = run => {
    const result = run.result;
    const id = `d${String(run.run_id || 'x').slice(0, 8)}`;
    const bronnen = nieuweBronnen();
    const doc = lab.kaart.document;
    const deel = idDeel => result.delen.find(d => d.id === idDeel);
    const info = Object.fromEntries([...(result.overzicht?.ontwikkelingen || []), ...(result.overzicht?.voorgesteld || [])].map(x => [x.id, x]));
    const periode = result.overzicht?.periode || run.opdracht?.periode;
    const lezer = tekst().periode.lezers[0];
    const opgave = result.overzicht?.opgave;
    const kop = vul(doc.kop.tekst, {domein: doc.kop.domein, opgave: opgave ? vul(doc.kop.opgave, {naam: opgave.naam}) : doc.kop.alle_opgaven});
    let lichaam = '';
    for (const d of result.delen) {
      if (d.id === 'wat_we_niet_zien') continue;
      if (d.per === 'ontwikkeling') {
        lichaam += `<h2>${esc(d.kop)}</h2><div class="route">${d.items.map(i => ontwikkelingHtml(i, info[i.id], bronnen, id)).join('')}</div>`;
      } else if (d.per) {
        if (d.items.length) lichaam += `<h2>${esc(d.kop)}</h2>` + d.items.map(i => voorgesteldHtml(i, bronnen, id)).join('');
      } else if (d.secties) {
        lichaam += kortHtml(d, bronnen, id);
      } else if (d.zinnen.length && d.alinea) {
        lichaam += alineaHtml(d, bronnen, id);
      } else if (d.zinnen.length) {
        lichaam += `<h2>${esc(d.kop)}</h2><p>${zinnenHtml(d.zinnen, bronnen, id)}</p>`;
      }
    }
    lichaam += nietGezienHtml(deel('wat_we_niet_zien'), result, bronnen, id);
    return `<article class="doc" data-periode="${esc(periode ? periodeLang(periode) : '')}">
      <div class="doc-acties"><span class="muted small">${run.created_at ? esc(when(run.created_at)) : ''}</span></div>
      <div class="kop-band"><p class="doc-merk">${esc(doc.titel)}</p><h1>${esc(kop)}</h1>${result.kop ? `<p class="doc-kern">${esc(result.kop)}</p>` : ''}
      <p class="doc-meta">${esc(lezer.voor)}${opgave ? ` · ${esc(opgave.naam)}` : ''}${periode ? ` · ${esc(periodeLang(periode))}` : ''}</p>
      <p class="doc-keuze">${esc(doc.inleiding)}</p></div>` +
      lichaam + verantwoordingHtml(run, result) + bronnenHtml(bronnen, id) + weggelatenHtml(result.weggelaten || []) + '</article>';
  };
  // De naam van het bestand bij een download: de datum van de briefing (jaar maand dag) en de vaste naam uit de kaart.
  const bestandsnaam = run => {
    const dag = new Date(run?.created_at || Date.now());
    const datum = [dag.getFullYear(), String(dag.getMonth() + 1).padStart(2, '0'), String(dag.getDate()).padStart(2, '0')].join(' ');
    return vul(run?.bijlage_los ? lab.kaart.bijlage.bestandsnaam : lab.kaart.document.bestandsnaam, {datum}).replace(/[\\/:*?"<>|]/g, '').replace(/\s+/g, ' ').trim();
  };
  /* Iedere summary heeft een eigen adres in de radar: /summary/<periode>-<opgave>-<begin van het run-id>,
     bijvoorbeeld /summary/3-9-november-2026-duurzame-consumptie-a1b2c3. Alleen het id aan het eind kiest de summary. */
  const ID_LENGTE = 6;
  const slug = tekst => String(tekst).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const periodeSlug = ({van, tot}) => {
    const [a, b] = [dag(van), dag(tot)];
    const maand = d => d.toLocaleDateString('nl-NL', {month: 'long'});
    if (a.getFullYear() !== b.getFullYear()) return `${datumLang(van)} ${datumLang(tot)}`;
    if (a.getMonth() !== b.getMonth()) return `${a.getDate()} ${maand(a)} ${b.getDate()} ${maand(b)} ${b.getFullYear()}`;
    return `${a.getDate()} ${b.getDate()} ${maand(b)} ${b.getFullYear()}`;
  };
  const summaryAdres = run => {
    const periode = run.result?.overzicht?.periode || run.opdracht?.periode;
    const opgave = run.result?.overzicht?.opgave?.naam;
    return slug([periode ? periodeSlug(periode) : '', opgave || '', run.run_id.slice(0, ID_LENGTE)].join(' '));
  };
  // De summary staat in een frame van de radar. Los geopend (/briefing) is er geen adres om bij te houden.
  const radar = window.parent !== window && window.parent.radarSetSub ? window.parent : null;
  const toonBriefing = run => {
    toonDoc(run, docHtml(run));
    radar?.radarSetSub('summary', summaryAdres(run));
  };
  const runVanAdres = () => {
    const id = radar?.radarSub().split('-').pop();
    return id && id.length === ID_LENGTE ? (lab.runs || []).find(r => r.result && r.run_id.startsWith(id)) : null;
  };
  window.toonVanAdres = () => {
    const run = runVanAdres();
    if (run && run !== lab.getoond) toonBriefing(run);
  };
  const maakBijlage = () => {
    const onderwerpen = gekozenBijlage();
    if (!onderwerpen.length) return;
    toonDoc({bijlage_los: true, created_at: new Date().toISOString()}, bijlageDocHtml(onderwerpen));
    $('briefing-doc').scrollIntoView({behavior: 'smooth', block: 'start'});
  };
  const toonDoc = (run, html) => {
    lab.getoond = run;
    $('briefing-doc').innerHTML = html;
    const {pdf, markdown} = lab.kaart.document.download;
    $('export').querySelector('[data-pdf]').textContent = pdf;
    $('export').querySelector('[data-markdown]').textContent = markdown;
    $('export').hidden = false;
    const periode = $('briefing-doc').querySelector('.doc')?.dataset.periode || '';
    const kop = `${lab.kaart.document.titel}${periode ? ` · ${periode}` : ''}`;
    $('print-kop').textContent = `@page { @top-left { content: "${kop.replace(/["\\]/g, '')}"; font: 8pt 'Instrument Sans', system-ui, sans-serif; color: #566a7c; } } @page :first { @top-left { content: none; } }`;
  };
  const downloadPdf = () => {
    const titel = document.title;
    document.title = bestandsnaam(lab.getoond);
    window.print();
    document.title = titel;
  };

  // Markdown uit het document zoals het op de pagina staat: koppen, alinea's, lijsten, tabellen en links.
  // Bronnummers worden [1,2], labels *voorstel*. Knoppen en weggelaten zinnen gaan niet mee.
  const MD_BLOK = new Set(['H1', 'H2', 'H3', 'H4', 'P', 'UL', 'OL', 'TABLE', 'SECTION', 'DIV', 'DL', 'ARTICLE']);
  const mdRegel = node => {
    if (node.nodeType === Node.TEXT_NODE) return node.textContent.replace(/\s+/g, ' ');
    if (node.nodeType !== Node.ELEMENT_NODE) return '';
    const binnen = () => [...node.childNodes].map(mdRegel).join('');
    const tekst = node.textContent.replace(/\s+/g, ' ').trim();
    const cls = node.classList;
    if (node.tagName === 'SUP') return `[${[...node.querySelectorAll('a')].map(a => a.textContent).join(',')}]`;
    if (cls.contains('url') || node.tagName === 'BUTTON') return '';
    if (cls.contains('regel')) return ` – ${tekst}`;
    if (cls.contains('badge')) return ` *${tekst}*`;
    if (cls.contains('label')) return `**${binnen().trim()}** `;
    if (node.tagName === 'STRONG') return `**${tekst}** `;
    if (cls.contains('sans')) return `_${tekst}_ `;
    if (node.tagName === 'A') return node.getAttribute('href')?.startsWith('#') ? binnen() : `[${tekst}](${node.getAttribute('href')})`;
    return binnen();
  };
  const mdBlokken = node => {
    if (node.matches('.doc-acties, details, button, script, style')) return [];
    const regel = () => mdRegel(node).replace(/ +/g, ' ').trim();
    const kop = node.tagName.match(/^H([1-4])$/);
    if (kop) return [`${'#'.repeat(Number(kop[1]))} ${regel()}`];
    if (node.tagName === 'UL' || node.tagName === 'OL') {
      return [[...node.children].map((li, n) => `${node.tagName === 'OL' ? `${n + 1}.` : '-'} ${mdRegel(li).replace(/ +/g, ' ').trim()}`).join('\n')];
    }
    if (node.tagName === 'TABLE') {
      const rijen = [...node.querySelectorAll('tr')].map(tr => `| ${[...tr.children].map(c => mdRegel(c).replace(/ +/g, ' ').trim().replace(/\|/g, '\\|')).join(' | ')} |`);
      return rijen.length ? [[rijen[0], `|${' --- |'.repeat(node.querySelector('tr').children.length)}`, ...rijen.slice(1)].join('\n')] : [];
    }
    if (node.tagName === 'DL') return [[...node.querySelectorAll('dt')].map(dt => `- **${dt.textContent.trim()}:** ${mdRegel(dt.nextElementSibling).replace(/ +/g, ' ').trim()}`).join('\n')];
    if ([...node.children].some(c => MD_BLOK.has(c.tagName))) return [...node.children].flatMap(mdBlokken);
    const tekst = regel();
    return tekst ? [tekst] : [];
  };
  const downloadMarkdown = () => {
    const doc = $('briefing-doc').querySelector('.doc');
    if (!doc) return;
    const md = `${mdBlokken(doc).join('\n\n')}\n`;
    const link = Object.assign(document.createElement('a'), {href: URL.createObjectURL(new Blob([md], {type: 'text/markdown;charset=utf-8'})),
                                                             download: `${bestandsnaam(lab.getoond)}.md`});
    link.click();
    URL.revokeObjectURL(link.href);
  };

  /* ------------------------------------------------------------------ maken */
  const maakBriefing = async () => {
    if (!lab.overzicht || keuzeFout()) return;
    lab.bezig = true;
    renderTeller();
    $('voortgang').hidden = false;
    const begin = Date.now();
    const meld = job => {
      const m = tekst().maak;
      const stap = job?.progress?.total ? ` ${vul(m.stap, job.progress)}` : '';
      $('briefing-status').textContent = `${vul(m.bezig, {seconden: Math.round((Date.now() - begin) / 1000)})}${stap}`;
    };
    meld();
    const klok = setInterval(meld, 1000);
    try {
      const started = await api('/api/research/briefing-lab/briefing', keuzePayload());
      if (started.status === 'busy') throw new Error(started.message);
      const result = await pollJob(started.job_id, meld);
      $('briefing-status').textContent = '';
      await laadKaart();
      const run = lab.runs.find(r => r.run_id === result.run_id) || {run_id: result.run_id, result: result.uitvoer, cost_eur: result.cost_eur, usage: result.usage, status: 'succeeded'};
      toonBriefing(run);
      $('briefing-doc').scrollIntoView({behavior: 'smooth', block: 'start'});
    } catch (error) {
      $('briefing-status').textContent = error.message;
      await laadKaart().catch(() => {});
    } finally {
      clearInterval(klok);
      $('voortgang').hidden = true;
      lab.bezig = false;
      renderTeller();
    }
  };

  /* ------------------------------------------------------------------ instellingen voor de proef */
  const kopVan = (lijst, id) => lijst.find(x => x.id === id)?.kop || id;
  const lengteKop = l => l.deel ? `${l.deel}: ${l.kop}` : l.kop;
  const knopWaarden = () => ({
    blokken: [...document.querySelectorAll('#knop-blokken input:checked')].map(i => i.value),
    lengte: Object.fromEntries([...document.querySelectorAll('#knop-lengte input')].map(i => [i.dataset.id, Number(i.value)])),
    signalen: Number($('knop-signalen').value), bronfragmenten: Number($('knop-bronfragmenten').value), instructie: $('knop-instructie').value.trim(),
  });
  const afwijkingen = () => {
    const std = lab.kaart.standaard, w = knopWaarden(), uit = {};
    if (w.blokken.join() !== std.blokken.join()) uit.blokken = w.blokken;
    const lengte = Object.fromEntries(Object.entries(w.lengte).filter(([id, n]) => n !== std.lengte[id]));
    if (Object.keys(lengte).length) uit.lengte = lengte;
    if (w.signalen !== std.signalen) uit.signalen = w.signalen;
    if (w.bronfragmenten !== std.bronfragmenten) uit.bronfragmenten = w.bronfragmenten;
    if (w.instructie !== std.instructie.trim()) uit.instructie = w.instructie;
    return uit;
  };
  const markeerKnoppen = () => {
    const std = lab.kaart.standaard;
    document.querySelectorAll('#knop-blokken input').forEach(i => i.parentElement.classList.toggle('anders', i.checked !== std.blokken.includes(i.value)));
    document.querySelectorAll('#knop-lengte input').forEach(i => i.classList.toggle('anders', Number(i.value) !== std.lengte[i.dataset.id]));
    $('knop-signalen').classList.toggle('anders', Number($('knop-signalen').value) !== std.signalen);
    $('knop-bronfragmenten').classList.toggle('anders', Number($('knop-bronfragmenten').value) !== std.bronfragmenten);
    $('knop-instructie').classList.toggle('anders', $('knop-instructie').value.trim() !== std.instructie.trim());
    const n = Object.keys(afwijkingen()).length;
    $('knoppen-stand').textContent = n ? `${tel(n, ['instelling', 'instellingen'])} anders dan de kaart` : 'alles uit de kaart';
  };
  const zetKnoppen = () => {
    const {standaard: std, blokken, lengte, grenzen} = lab.kaart;
    $('knop-blokken').innerHTML = blokken.map(b => `<label><input type="checkbox" value="${esc(b.id)}"${std.blokken.includes(b.id) ? ' checked' : ''}> ${esc(b.kop)}</label>`).join('');
    $('knop-lengte').innerHTML = lengte.map(l => `<label class="getal">${esc(lengteKop(l))} <input type="number" min="0" max="${esc(grenzen.lengte)}" step="1" data-id="${esc(l.id)}" value="${esc(std.lengte[l.id])}"></label>`).join('');
    Object.assign($('knop-signalen'), {min: 1, max: grenzen.signalen, value: std.signalen});
    Object.assign($('knop-bronfragmenten'), {min: 0, max: grenzen.bronfragmenten, value: std.bronfragmenten});
    $('knop-instructie').value = std.instructie;
    markeerKnoppen();
  };

  /* ------------------------------------------------------------------ eerdere briefings */
  const euro = value => value == null ? 'kosten onbekend' : `€ ${Number(value).toFixed(4).replace('.', ',')}`;
  const when = value => new Date(value).toLocaleString('nl-NL', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
  const afwijkendTekst = a => {
    if (!a || !Object.keys(a).length) return 'alle instellingen uit de kaart';
    const k = lab.kaart;
    return [a.blokken_uit && `zonder ${a.blokken_uit.map(id => kopVan(k.blokken, id)).join(', ')}`,
      a.blokken_aan && `met ${a.blokken_aan.map(id => kopVan(k.blokken, id)).join(', ')}`,
      a.lengte && `lengte ${Object.entries(a.lengte).map(([id, n]) => `${lengteKop(k.lengte.find(l => l.id === id) || {kop: id})} ${n}`).join(', ')}`,
      a.signalen !== undefined && `${a.signalen} signalen`, a.bronfragmenten !== undefined && `${a.bronfragmenten} bronfragmenten`,
      a.instructie && 'schrijfopdracht aangepast'].filter(Boolean).join(' · ');
  };
  // Twee aangevinkte briefings staan naast elkaar op de plek van het document.
  const renderVergelijk = () => {
    const runs = lab.vergelijk.map(id => lab.runs.find(r => r.run_id === id)).filter(Boolean);
    if (runs.length === 2) $('briefing-doc').innerHTML = `<div class="vergelijk">${runs.map(docHtml).join('')}</div>`;
  };
  const renderRuns = () => {
    $('briefing-runs').innerHTML = lab.runs.length ? `<ul class="run-lijst">${lab.runs.map(r => `<li class="run">
        <div><strong>${esc(when(r.created_at))}</strong>${r.opdracht?.periode ? ` · ${esc(periodeTekst(r.opdracht.periode))}` : ''}
          <br><span class="muted">${esc(r.opdracht?.keuze?.door === 'specialist' ? 'keuze specialist' : 'keuze radar')} · ${esc(afwijkendTekst(r.opdracht?.afwijkend))} · ${esc(euro(r.cost_eur))}</span>${r.error ? `<br><span class="status">${esc(r.error)}</span>` : ''}</div>
        ${r.result ? `<div class="run-knoppen"><button type="button" class="secondary" data-toon="${esc(r.run_id)}">Toon</button>
          <label><input type="checkbox" data-vergelijk="${esc(r.run_id)}"${lab.vergelijk.includes(r.run_id) ? ' checked' : ''}> vergelijk</label></div>` : ''}</li>`).join('')}</ul>`
      : '<p class="muted">Nog geen summary gemaakt.</p>';
    renderVergelijk();
  };
  const laadKaart = async () => {
    const data = await api('/api/research/briefing-lab/briefing');
    const eerste = !lab.kaart;
    lab.kaart = data;
    lab.runs = data.runs;
    if (eerste) {
      zetTeksten();
      document.querySelectorAll('[data-uitleg]').forEach(p => { p.textContent = data.uitleg[p.dataset.uitleg] || ''; });
      zetKnoppen();
    }
    renderRuns();
  };

  /* ------------------------------------------------------------------ koppelingen */
  $('periodes').addEventListener('click', event => { const id = event.target.closest('[data-periode]')?.dataset.periode; if (id) kiesPeriode(id); });
  $('eigen').addEventListener('change', () => { if ($('van').value && $('tot').value) laadOverzicht({van: $('van').value, tot: $('tot').value}); });
  $('opgave').addEventListener('change', event => { lab.opgave = event.target.value; sluitPaneel(); if (lab.periode) laadOverzicht(lab.periode); });
  $('overzicht-status').addEventListener('click', event => { if (event.target.closest('[data-opnieuw]') && lab.periode) laadOverzicht(lab.periode); });
  $('inhoud').addEventListener('click', event => {
    const open = event.target.closest('[data-open]')?.dataset.open;
    if (open) { if (lab.paneel === open) sluitPaneel(); else openPaneel(open); return; }
    const weg = event.target.closest('.weg');
    if (!weg) return;
    const {wegBekend, wegOnder} = weg.dataset;
    setVan(wegBekend ? 'bekend' : 'onder').delete(wegBekend || wegOnder);
    renderInhoud();
    renderPaneel();
    schat();
  });
  $('paneel').addEventListener('change', event => {
    const {bekend, onder} = event.target.dataset || {};
    if (!bekend && !onder) return;
    const set = bekend ? lab.bekend : lab.onder;
    const id = bekend || onder;
    if (event.target.checked) set.add(id); else set.delete(id);
    event.target.closest('.rij')?.classList.toggle('gekozen', event.target.checked);
    renderInhoud();
    schat();
  });
  $('zoek').addEventListener('input', event => { lab.zoek = event.target.value; renderPaneel(); renderTeller(); });
  $('paneel-klaar').addEventListener('click', sluitPaneel);
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && lab.paneel) sluitPaneel(); });
  $('alleen-nederland').addEventListener('change', event => { lab.alleenNederland = event.target.checked; renderPaneel(); renderTeller(); });
  $('maak-briefing').addEventListener('click', maakBriefing);
  $('maak-bijlage').addEventListener('click', maakBijlage);
  $('bijlage').addEventListener('change', event => {
    const sleutel = event.target.dataset.bijlage;
    if (!sleutel) return;
    if (event.target.checked) lab.bijlageUit.delete(sleutel); else lab.bijlageUit.add(sleutel);
    renderBijlageTeller();
  });
  document.addEventListener('click', event => {
    if (event.target.closest('[data-pdf]')) downloadPdf();
    if (event.target.closest('[data-markdown]')) downloadMarkdown();
  });

  $('knoppen-blok').addEventListener('input', () => { markeerKnoppen(); schat(); });
  $('knoppen-herstel').addEventListener('click', () => { zetKnoppen(); schat(); });
  $('briefing-runs').addEventListener('click', event => {
    const id = event.target.dataset?.toon;
    if (!id) return;
    toonBriefing(lab.runs.find(r => r.run_id === id));
    $('briefing-doc').scrollIntoView({behavior: 'smooth', block: 'start'});
  });
  $('briefing-runs').addEventListener('change', event => {
    const id = event.target.dataset?.vergelijk;
    if (!id) return;
    lab.vergelijk = event.target.checked ? [...lab.vergelijk.filter(x => x !== id), id].slice(-2) : lab.vergelijk.filter(x => x !== id);
    renderRuns();
    if (lab.vergelijk.length === 2) $('briefing-doc').scrollIntoView({behavior: 'smooth', block: 'start'});
  });


  (async () => {
    try {
      await laadKaart();
      kiesPeriode(tekst().periode.standaard);
      window.toonVanAdres();
    } catch (error) { $('overzicht-status').textContent = error.message; }
  })();
})();
