/* Graph-lab: knopen en lijnen uit de API, getekend met een eenvoudige krachtlayout op SVG. Alleen lezen, geen modelaanroep.
   De vraag is de enige keuze: iedere vraag bepaalt welke relaties in beeld zijn. Alle inhoud (soorten, relaties, gaten,
   vragen en teksten) komt uit de kaart via de API. */
(() => {
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const SVG = 'http://www.w3.org/2000/svg';
  const MAX_BUREN = 60;
  const url = new URLSearchParams(location.search);
  const graaf = url.get('graaf') === 'nieuwkomers' ? 'nieuwkomers' : 'relaties';
  const KEUZE = '{keuze}';
  // In een frame (tabblad Graaf onder Database) is de radar zelf de omlijsting: alleen de graafkeuze blijft in de kop.
  document.body.classList.toggle('ingebed', window.self !== window.top);
  const state = {data: null, byId: new Map(), buren: new Map(), vraag: null, aan: new Set(), keten: null, focus: null, diepte: 1, ruis: true, gekozen: null, lijn: null,
                 keuze: null, dagen: url.get('dagen'), pos: new Map(), view: {knopen: [], lijnen: []}, alpha: 0, frame: 0, zoom: {k: 1, x: 0, y: 0}};

  const tekst = key => state.data.kaart.teksten?.[key] ?? '';
  const soort = id => state.data.kaart.soorten.find(s => s.id === id);
  const soortLabel = id => soort(id)?.label ?? id;
  const relatie = id => state.data.relaties.find(r => r.id === id);
  const kleur = id => relatie(id)?.kleur || '#9fb1c1';
  const lijnZin = l => `${state.byId.get(l.van).label} · ${relatie(l.relatie).lijntekst} · ${state.byId.get(l.naar).label}`;
  const kort = label => label.length > 32 ? `${label.slice(0, 30)}…` : label;
  const straal = n => Math.min(22, 4 + Math.sqrt(n.gewicht || 0) * 1.8);
  const stip = n => `<span class="stip ${esc(n.soort)}"${n.info?.kleur ? ` style="background:${esc(n.info.kleur)}"` : ''}></span>`;
  const staal = r => `<span class="stijl ${esc(r.herkomst)}" style="border-top-color:${esc(r.kleur)}"></span>`;

  const laad = async () => {
    const adres = graaf === 'nieuwkomers' ? `/api/research/graph-lab/nieuwkomers${state.dagen ? `?dagen=${encodeURIComponent(state.dagen)}` : ''}` : '/api/research/graph-lab';
    const response = await fetch(adres, {cache: 'no-store'});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `Fout ${response.status}.`);
    return data;
  };

  const index = data => {
    state.byId = new Map(data.knopen.map(n => [n.id, n]));
    state.buren = new Map(data.knopen.map(n => [n.id, []]));
    data.lijnen.forEach(l => {
      state.buren.get(l.van).push({lijn: l, ander: l.naar, uit: true});
      state.buren.get(l.naar).push({lijn: l, ander: l.van, uit: false});
    });
  };

  // ------------------------------------------------------------------ bovenkant: titel, periode, vragen
  const renderKop = () => {
    const {kaart, periode} = state.data;
    $('titel').textContent = kaart.titel;
    document.title = `${kaart.titel} | RVO Radar`;
    $('intro').textContent = kaart.intro;
    $('meta').textContent = `Kaart ${kaart.versie} · ${kaart.review_status} · herkomst ${kaart.herkomst}`;
    const link = (href, label, actief) => `<a href="${esc(href)}" aria-current="${actief ? 'page' : 'false'}">${esc(label)}</a>`;
    $('graafkeuze').innerHTML = (kaart.grafen || []).map(g => link(g.id === 'relaties' ? '/graph-lab' : `/graph-lab?graaf=${g.id}`, g.label, g.id === graaf)).join('');
    $('periode').hidden = !periode;
    if (periode) $('periode').innerHTML = `<span>${esc(tekst('periode'))} ${esc(periode.vanaf)}</span>` +
      periode.keuzes.map(d => `<button type="button" data-dagen="${esc(d)}" aria-pressed="${d === periode.dagen}">${esc(d)} ${esc(tekst('dagen'))}</button>`).join('');
    const keuze = state.data.keuze;
    $('keuze').hidden = !keuze;
    if (keuze) $('keuze').innerHTML = `<span>${esc(keuze.label)}</span><select id="keuze-lijst">${keuze.opties.map(o =>
      `<option value="${esc(o.id)}"${o.id === state.keuze ? ' selected' : ''}>${esc(o.label)} (${esc(o.aantal)})</option>`).join('')}</select>`;
    $('zoek').placeholder = tekst('zoek');
    $('knopenlijst').innerHTML = state.data.knopen.map(n => `<option value="${esc(n.label)}">${esc(soortLabel(n.soort))}</option>`).join('');
  };

  const renderVragen = () => {
    $('vragen').setAttribute('aria-label', tekst('voorbeelden'));
    $('vragen').innerHTML = state.data.voorbeelden.map((v, i) => `<button type="button" class="vraag" data-vraag="${i}" aria-pressed="${state.vraag === i}"${v.beschikbaar ? '' : ` disabled title="${esc(tekst('niet_beschikbaar'))}"`}>
      <small>${esc(i + 1)}</small><strong>${esc(v.titel)}</strong></button>`).join('');
    const v = state.vraag !== null && state.data.voorbeelden[state.vraag];
    $('vraag-tekst').textContent = v ? v.vraag : '';
  };

  // ------------------------------------------------------------------ welke knopen en lijnen zichtbaar zijn
  const zichtbaar = () => {
    const verborgen = new Set(state.ruis ? state.data.knopen.filter(n => n.info?.ruis).map(n => n.id) : []);
    const actief = state.data.lijnen.filter(l => state.aan.has(l.relatie) && !verborgen.has(l.van) && !verborgen.has(l.naar));
    const ids = new Set();
    if (state.focus && state.byId.has(state.focus)) {
      // Met een keten volgt stap d alleen de d-de relatie van de vraag; zonder keten alle actieve relaties.
      const buren = new Map();
      actief.forEach(l => { for (const [a, b] of [[l.van, l.naar], [l.naar, l.van]]) (buren.get(a) || buren.set(a, []).get(a)).push({id: b, relatie: l.relatie}); });
      let rand = [state.focus];
      ids.add(state.focus);
      const stappen = state.keten ? state.keten.length : state.diepte;
      for (let d = 0; d < stappen; d++) {
        rand = rand.flatMap(id => (buren.get(id) || []).filter(b => !state.keten || b.relatie === state.keten[d]).map(b => b.id)).filter(id => !ids.has(id));
        rand.forEach(id => ids.add(id));
      }
    } else {
      actief.forEach(l => { ids.add(l.van); ids.add(l.naar); });
    }
    return {knopen: [...ids].map(id => state.byId.get(id)), lijnen: actief.filter(l => ids.has(l.van) && ids.has(l.naar))};
  };

  // ------------------------------------------------------------------ krachtlayout
  const plaats = view => {
    const geplaatst = new Set();
    view.knopen.forEach(n => { if (state.pos.has(n.id)) geplaatst.add(n.id); });
    view.knopen.forEach((n, i) => {
      if (geplaatst.has(n.id)) return;
      const buur = view.lijnen.map(l => l.van === n.id ? l.naar : l.naar === n.id ? l.van : null).find(id => id && geplaatst.has(id));
      const basis = buur ? state.pos.get(buur) : {x: 0, y: 0};
      const hoek = i * 2.399, r = buur ? 40 : 30 + 12 * Math.sqrt(i);
      state.pos.set(n.id, {x: basis.x + Math.cos(hoek) * r, y: basis.y + Math.sin(hoek) * r, vx: 0, vy: 0, vast: false});
      geplaatst.add(n.id);
    });
    if (state.focus && state.pos.has(state.focus)) Object.assign(state.pos.get(state.focus), {x: 0, y: 0, vast: true});
  };

  const stap = () => {
    const {knopen, lijnen} = state.view;
    const p = knopen.map(n => state.pos.get(n.id));
    const a = state.alpha;
    const afstand = knopen.length > 120 ? 55 : 80;
    for (let i = 0; i < p.length; i++) {
      for (let j = i + 1; j < p.length; j++) {
        let dx = p[j].x - p[i].x, dy = p[j].y - p[i].y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 1) { dx = Math.random() - .5; dy = Math.random() - .5; d2 = 1; }
        if (d2 > 160000) continue;
        const f = 900 * a / d2;
        p[i].vx -= dx * f; p[i].vy -= dy * f; p[j].vx += dx * f; p[j].vy += dy * f;
      }
    }
    lijnen.forEach(l => {
      const s = state.pos.get(l.van), t = state.pos.get(l.naar);
      const dx = t.x - s.x, dy = t.y - s.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
      const f = (d - afstand) / d * .06 * a;
      s.vx += dx * f; s.vy += dy * f; t.vx -= dx * f; t.vy -= dy * f;
    });
    p.forEach(q => {
      q.vx -= q.x * .03 * a; q.vy -= q.y * .03 * a;
      if (q.vast) { q.vx = q.vy = 0; return; }
      q.vx *= .6; q.vy *= .6;
      q.x += Math.max(-30, Math.min(30, q.vx)); q.y += Math.max(-30, Math.min(30, q.vy));
    });
    state.alpha *= .985;
  };

  const loop = () => {
    for (let i = 0; i < 4 && state.alpha > .01; i++) stap();
    teken();
    state.frame = state.alpha > .01 ? requestAnimationFrame(loop) : 0;
  };
  const verwarm = (alpha = 1) => {
    state.alpha = Math.max(state.alpha, alpha);
    if (!state.frame) state.frame = requestAnimationFrame(loop);
  };

  // ------------------------------------------------------------------ tekenen
  const el = (naam, attrs) => { const e = document.createElementNS(SVG, naam); Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v)); return e; };
  let elementen = {lijnen: [], raak: [], lijnlabels: [], knopen: [], labels: []};
  const ALLE_LIJNLABELS = 15;

  const renderLegenda = () => {
    const soorten = new Set(state.view.knopen.map(n => n.soort));
    $('legenda').innerHTML = state.data.kaart.soorten.filter(s => soorten.has(s.id)).map(s => `<span><span class="stip ${esc(s.id)}"></span>${esc(s.label)}</span>`).join('');
  };

  const metLabel = view => {
    if (view.knopen.length <= 70) return new Set(view.knopen.map(n => n.id));
    const top = [...view.knopen].sort((a, b) => b.gewicht - a.gewicht).slice(0, 25).map(n => n.id);
    return new Set([...top, state.focus, state.gekozen].filter(Boolean));
  };

  const bouwBeeld = () => {
    const view = state.view;
    ['lijnen', 'lijnlabels', 'raak', 'knopen', 'labels'].forEach(g => $(g).replaceChildren());
    const labels = metLabel(view);
    elementen = {
      lijnen: view.lijnen.map(l => $('lijnen').appendChild(el('line', {class: `l ${l.herkomst}`, stroke: kleur(l.relatie), 'stroke-width': Math.min(4, 1 + Math.log2(l.gewicht || 1)),
        ...(l.relatie === 'financiert' ? {'marker-end': 'url(#pijl)'} : {})}))),
      raak: view.lijnen.map((l, i) => {
        const r = $('raak').appendChild(el('line', {class: 'raak', 'data-lijn': i}));
        r.appendChild(el('title', {})).textContent = `${lijnZin(l)} (${l.signalen.length || l.gewicht} ${(l.signalen.length || l.gewicht) === 1 ? 'signaal' : 'signalen'})`;
        return r;
      }),
      lijnlabels: view.lijnen.map(l => $('lijnlabels').appendChild(Object.assign(el('text', {'text-anchor': 'middle', dy: -2, fill: kleur(l.relatie)}), {textContent: relatie(l.relatie).lijntekst}))),
      knopen: view.knopen.map(n => {
        const c = $('knopen').appendChild(el('circle', {class: `n ${n.soort}${n.info?.beoordeeld === false ? ' voorstel' : ''}${n.info?.ruis ? ' ruis' : ''}`, r: straal(n), 'data-id': n.id,
          ...(n.info?.kleur ? {style: `fill:${n.info.kleur}`} : {})}));
        c.appendChild(el('title', {})).textContent = `${n.label} (${soortLabel(n.soort)})`;
        return c;
      }),
      labels: view.knopen.map(n => labels.has(n.id) ? $('labels').appendChild(Object.assign(el('text', {class: 't', dy: -straal(n) - 3, 'text-anchor': 'middle'}), {textContent: kort(n.label)})) : null),
    };
    markeer();
  };

  const teken = () => {
    const {knopen, lijnen} = state.view;
    lijnen.forEach((l, i) => {
      const s = state.pos.get(l.van), t = state.pos.get(l.naar), e = elementen.lijnen[i];
      let x2 = t.x, y2 = t.y;
      if (l.relatie === 'financiert') {
        const dx = t.x - s.x, dy = t.y - s.y, d = Math.sqrt(dx * dx + dy * dy) || 1, r = straal(state.byId.get(l.naar)) + 2;
        x2 = t.x - dx / d * r; y2 = t.y - dy / d * r;
      }
      e.setAttribute('x1', s.x); e.setAttribute('y1', s.y); e.setAttribute('x2', x2); e.setAttribute('y2', y2);
      const r = elementen.raak[i];
      r.setAttribute('x1', s.x); r.setAttribute('y1', s.y); r.setAttribute('x2', t.x); r.setAttribute('y2', t.y);
      const tl = elementen.lijnlabels[i];
      tl.setAttribute('x', (s.x + t.x) / 2); tl.setAttribute('y', (s.y + t.y) / 2);
    });
    knopen.forEach((n, i) => {
      const q = state.pos.get(n.id);
      elementen.knopen[i].setAttribute('cx', q.x); elementen.knopen[i].setAttribute('cy', q.y);
      if (elementen.labels[i]) { elementen.labels[i].setAttribute('x', q.x); elementen.labels[i].setAttribute('y', q.y); }
    });
  };

  const markeer = () => {
    const kies = state.gekozen === state.focus ? null : state.gekozen;
    const buren = new Set(kies ? state.view.lijnen.flatMap(l => l.van === kies ? [l.naar] : l.naar === kies ? [l.van] : []) : []);
    if (kies) buren.add(kies);
    state.view.knopen.forEach((n, i) => {
      const c = elementen.knopen[i];
      c.classList.toggle('focus', n.id === state.focus);
      c.classList.toggle('gekozen', n.id === kies);
      c.classList.toggle('dim', Boolean(kies) && !buren.has(n.id));
      elementen.labels[i]?.classList.toggle('dim', Boolean(kies) && !buren.has(n.id));
    });
    state.view.lijnen.forEach((l, i) => {
      const raakt = kies && (l.van === kies || l.naar === kies);
      elementen.lijnen[i].classList.toggle('hl', Boolean(raakt));
      elementen.lijnen[i].classList.toggle('dim', Boolean(kies) && !raakt);
      elementen.lijnen[i].classList.toggle('gekozen', l === state.lijn);
      elementen.lijnlabels[i].classList.toggle('verborgen', !(raakt || l === state.lijn || (!kies && state.view.lijnen.length <= ALLE_LIJNLABELS)));
    });
  };

  const zet = () => {
    $('beeld').setAttribute('transform', `translate(${state.zoom.x},${state.zoom.y}) scale(${state.zoom.k})`);
    $('labels').style.fontSize = `${Math.min(16, 11 / state.zoom.k)}px`;
    $('labels').style.strokeWidth = `${Math.min(4, 3 / state.zoom.k)}px`;
  };
  const pasIn = () => {
    const box = $('svg').getBoundingClientRect();
    const ps = state.view.knopen.map(n => state.pos.get(n.id));
    if (!ps.length || !box.width) { state.zoom = {k: 1, x: box.width / 2, y: box.height / 2}; zet(); return; }
    const xs = ps.map(p => p.x), ys = ps.map(p => p.y);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const k = Math.min(2, (box.width - 180) / Math.max(1, x1 - x0), (box.height - 110) / Math.max(1, y1 - y0));
    state.zoom = {k, x: box.width / 2 - (x0 + x1) / 2 * k, y: box.height / 2 + 14 - (y0 + y1) / 2 * k};
    zet();
  };

  const inBeeld = () => {
    const v = state.vraag !== null && state.data.voorbeelden[state.vraag];
    const telt = (v && v.telt) || state.data.kaart.hoofdsoort;
    const n = state.view.knopen.filter(k => k.soort === telt).length;
    return tekst('in_beeld').replace('{n}', n).replace('{totaal}', state.data.tellingen.knopen[telt] ?? 0).replace('{wat}', soort(telt)?.meervoud ?? telt);
  };

  const toon = ({opnieuw = true} = {}) => {
    state.view = zichtbaar();
    plaats(state.view);
    bouwBeeld();
    renderVragen();
    renderLegenda();
    const focus = state.focus && state.byId.get(state.focus);
    $('graaf-kop').innerHTML = `<strong>${esc(inBeeld())}</strong>${focus ? ` · ${esc(soortLabel(focus.soort))} <strong>${esc(focus.label)}</strong> <button type="button" class="knop" data-alles>${esc(tekst('alles'))}</button>` : ''}`;
    $('leeg').hidden = state.view.knopen.length > 0;
    $('leeg').textContent = state.view.knopen.length ? '' : tekst('leeg');
    if (!opnieuw) return;
    for (let i = 0; i < 120; i++) { state.alpha = Math.max(state.alpha, .9 - i * .006); stap(); }
    teken();
    pasIn();
    verwarm(.15);
  };

  // ------------------------------------------------------------------ paneel rechts: uitleg van de vraag, of detail van een knoop of lijn
  const waarde = v => {
    if (Array.isArray(v)) return v.map(x => typeof x === 'object' ? `${x.label} (${x.aantal})` : x).join(', ');
    return String(v);
  };
  const dl = info => {
    const rijen = Object.entries(info || {}).filter(([k, v]) => k !== 'kleur' && v !== null && v !== undefined && v !== '' && !(Array.isArray(v) && !v.length));
    return rijen.length ? `<dl>${rijen.map(([k, v]) => `<dt>${esc(k.replace(/_/g, ' '))}</dt><dd>${esc(waarde(v))}</dd>`).join('')}</dl>` : '';
  };
  const signalen = lijn => lijn.signalen.length
    ? `<details><summary>${esc(lijn.signalen.length)} ${lijn.signalen.length === 1 ? 'signaal' : 'signalen'}</summary><ul>${lijn.signalen.map(s =>
        `<li>${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>` : esc(s.title)} <span class="muted">${esc(s.date)}</span></li>`).join('')}</ul></details>`
    : `<p class="muted small">${esc(tekst('geen_signalen'))}</p>`;
  const gat = g => `<div class="gat"><span class="getal">${esc(g.aantal)} <span>van ${esc(g.totaal)}</span></span>${g.label ? `<span class="badge">${esc(g.label)}</span> ` : ''}${esc(g.tekst)}
    ${g.voorbeelden.length ? `<div class="chips">${g.voorbeelden.map((v, i) => `<button type="button" class="chip" data-knoop="${esc(g.knopen[i])}">${esc(v)}</button>`).join('')}</div>` : ''}</div>`;

  const uitleg = () => {
    const v = state.vraag !== null && state.data.voorbeelden[state.vraag];
    const soorten = state.data.kaart.soorten.filter(s => state.view.knopen.some(n => n.soort === s.id));
    const relaties = state.keten ? state.keten.map(relatie) : state.data.relaties.filter(r => state.aan.has(r.id));
    const eigen = new Set(v?.gaten || []);
    const gaten = state.data.gaten.filter(g => eigen.has(g.id)), rest = state.data.gaten.filter(g => !eigen.has(g.id));
    return `<h3>${esc(tekst('wat_je_ziet'))}</h3><p>${esc(v?.uitleg || '')}</p><p class="muted small">${esc(tekst('klik'))}</p>
      <h4>${esc(tekst('bolletjes'))}</h4><ul>${soorten.map(s => `<li><span class="stip ${esc(s.id)}"></span><span><b>${esc(s.label)}</b><span class="wat">${esc(s.uitleg)}</span></span></li>`).join('')}</ul>
      <h4>${esc(tekst('lijnen'))}</h4><ul>${relaties.map(r => `<li>${staal(r)}<span><b>${esc(r.lijntekst)}</b><span class="wat">${esc(r.uitleg)}</span></span></li>`).join('')}</ul>
      ${gaten.length ? `<h4>${esc(tekst('gaten'))}</h4>${gaten.map(gat).join('')}` : ''}
      ${rest.length ? `<details class="alle"><summary>${esc(tekst('alle_gaten'))} (${esc(rest.length)})</summary>${rest.map(gat).join('')}</details>` : ''}`;
  };

  const lijnDetail = l => {
    const r = relatie(l.relatie);
    return `<p class="terug"><button type="button" class="link" data-terug>← ${esc(tekst('terug'))}</button></p><h3>${esc(tekst('lijn_kop'))}</h3>
      <p><button type="button" class="link" data-kies="${esc(l.van)}">${esc(state.byId.get(l.van).label)}</button> · ${esc(r.lijntekst)} ·
        <button type="button" class="link" data-kies="${esc(l.naar)}">${esc(state.byId.get(l.naar).label)}</button></p>
      <p class="small">${staal(r)}<strong>${esc(r.label)}</strong> · ${esc(state.data.kaart.herkomsten[r.herkomst])}</p><p>${esc(r.uitleg)}</p>
      <p class="muted small">Gewicht ${esc(l.gewicht)}</p>${dl(l.info)}${r.herkomst === 'bron' ? signalen(l) : ''}`;
  };

  const knoopDetail = n => {
    const groepen = state.data.relaties.map(r => [r, state.buren.get(n.id).filter(b => b.lijn.relatie === r.id)]).filter(([, b]) => b.length);
    return `<p class="terug"><button type="button" class="link" data-terug>← ${esc(tekst('terug'))}</button></p>
      <h3>${esc(n.label)}</h3><p class="muted small">${stip(n)}${esc(soortLabel(n.soort))}</p><p class="small">${esc(soort(n.soort)?.uitleg || '')}</p>${dl(n.info)}
      <div class="acties">${n.id !== state.focus ? `<button type="button" class="knop" data-focus="${esc(n.id)}">${esc(tekst('midden'))}</button>` : ''}</div>
      ${groepen.map(([r, buren]) => `<h4>${staal(r)}${esc(r.lijntekst)} (${esc(buren.length)})</h4>
        ${[...buren].sort((a, b) => b.lijn.gewicht - a.lijn.gewicht).slice(0, MAX_BUREN).map(b => `<div class="buur">
          ${r.id === 'financiert' ? (b.uit ? '→ ' : '← ') : ''}<button type="button" class="link" data-kies="${esc(b.ander)}">${esc(state.byId.get(b.ander).label)}</button>
          <span class="muted small">× ${esc(b.lijn.gewicht)}</span>${dl(b.lijn.info)}${r.herkomst === 'bron' ? signalen(b.lijn) : ''}</div>`).join('')}
        ${buren.length > MAX_BUREN ? `<p class="muted small">en ${esc(buren.length - MAX_BUREN)} meer</p>` : ''}`).join('')}`;
  };

  const renderPaneel = () => {
    const n = state.gekozen && state.byId.get(state.gekozen);
    $('paneel').innerHTML = state.lijn ? lijnDetail(state.lijn) : n ? knoopDetail(n) : uitleg();
    if (state.lijn || n) $('paneel').scrollTop = 0;
  };

  const kies = id => { Object.assign(state, {gekozen: id, lijn: null}); markeer(); renderPaneel(); };
  const kiesLijn = l => { Object.assign(state, {lijn: l, gekozen: null}); markeer(); renderPaneel(); };
  const centreer = id => { Object.assign(state, {focus: id, gekozen: id, lijn: null}); toon(); renderPaneel(); };
  const vraag = i => {
    const v = state.data.voorbeelden[i];
    if (!v?.beschikbaar) return;
    Object.assign(state, {vraag: i, aan: new Set(v.relaties), keten: v.keten ? v.relaties : null, focus: v.focus === KEUZE ? state.keuze : v.focus,
                          gekozen: null, lijn: null, diepte: v.diepte, ruis: !v.toon_ruis});
    toon();
    renderPaneel();
  };
  const start = () => {
    index(state.data);
    const keuze = state.data.keuze;
    if (keuze && !keuze.opties.some(o => o.id === state.keuze)) state.keuze = keuze.standaard;
    renderKop();
    const gevraagd = state.vraag ?? url.get('vraag');
    const eerste = state.data.voorbeelden.findIndex(v => v.beschikbaar);
    const i = gevraagd !== null && state.data.voorbeelden[Number(gevraagd)]?.beschikbaar ? Number(gevraagd) : eerste;
    if (i >= 0) vraag(i);
    else { state.aan = new Set(state.data.relaties.filter(r => r.standaard_aan).map(r => r.id)); toon(); renderPaneel(); }
  };

  // ------------------------------------------------------------------ bediening
  $('vragen').addEventListener('click', e => { const b = e.target.closest('[data-vraag]'); if (b) vraag(Number(b.dataset.vraag)); });
  $('periode').addEventListener('click', async e => {
    const b = e.target.closest('[data-dagen]');
    if (!b) return;
    state.dagen = b.dataset.dagen;
    try { state.data = await laad(); state.pos.clear(); start(); } catch (error) { $('intro').innerHTML = `<span class="fout">${esc(error.message)}</span>`; }
  });
  $('keuze').addEventListener('change', e => {
    state.keuze = e.target.value;
    if (state.vraag !== null) vraag(state.vraag);
  });
  $('zoek').addEventListener('change', e => {
    const q = e.target.value.trim().toLowerCase();
    const n = state.data.knopen.find(k => k.label.toLowerCase() === q) || state.data.knopen.find(k => k.label.toLowerCase().includes(q));
    if (q && n) centreer(n.id);
  });
  $('graaf-kop').addEventListener('click', e => { if (e.target.closest('[data-alles]')) { state.focus = null; state.gekozen = null; toon(); renderPaneel(); } });
  $('paneel').addEventListener('click', e => {
    const k = e.target.closest('[data-kies]'), f = e.target.closest('[data-focus]'), g = e.target.closest('[data-knoop]');
    if (e.target.closest('[data-terug]')) kies(null);
    else if (f) centreer(f.dataset.focus);
    else if (g) centreer(g.dataset.knoop);
    else if (k) { if (state.view.knopen.some(n => n.id === k.dataset.kies)) kies(k.dataset.kies); else centreer(k.dataset.kies); }
  });

  const svg = $('svg');
  let sleep = null;
  const punt = e => { const box = svg.getBoundingClientRect(); return {x: (e.clientX - box.left - state.zoom.x) / state.zoom.k, y: (e.clientY - box.top - state.zoom.y) / state.zoom.k}; };
  svg.addEventListener('pointerdown', e => {
    const id = e.target.dataset?.id, lijn = e.target.dataset?.lijn;
    sleep = {id, lijn, x: e.clientX, y: e.clientY, zx: state.zoom.x, zy: state.zoom.y, bewogen: false};
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener('pointermove', e => {
    if (!sleep) return;
    if (Math.abs(e.clientX - sleep.x) + Math.abs(e.clientY - sleep.y) > 3) sleep.bewogen = true;
    if (!sleep.bewogen) return;
    if (sleep.id) {
      const q = state.pos.get(sleep.id), p = punt(e);
      Object.assign(q, {x: p.x, y: p.y, vast: true});
      teken();
      verwarm(.08);
    } else {
      state.zoom.x = sleep.zx + e.clientX - sleep.x; state.zoom.y = sleep.zy + e.clientY - sleep.y; zet();
    }
  });
  svg.addEventListener('pointerup', () => {
    if (sleep && !sleep.bewogen) { if (sleep.lijn !== undefined) kiesLijn(state.view.lijnen[Number(sleep.lijn)]); else kies(sleep.id || null); }
    sleep = null;
  });
  svg.addEventListener('dblclick', e => { const id = e.target.dataset?.id; if (id) centreer(id); });
  const zoomOm = (factor, cx, cy) => {
    const k = Math.max(.15, Math.min(6, state.zoom.k * factor));
    state.zoom.x = cx - (cx - state.zoom.x) * k / state.zoom.k; state.zoom.y = cy - (cy - state.zoom.y) * k / state.zoom.k; state.zoom.k = k; zet();
  };
  svg.addEventListener('wheel', e => { e.preventDefault(); const box = svg.getBoundingClientRect(); zoomOm(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - box.left, e.clientY - box.top); }, {passive: false});
  const midden = f => { const box = svg.getBoundingClientRect(); zoomOm(f, box.width / 2, box.height / 2); };
  $('in').addEventListener('click', () => midden(1.25));
  $('uit').addEventListener('click', () => midden(.8));
  $('pas').addEventListener('click', pasIn);

  (async () => {
    try { state.data = await laad(); start(); } catch (error) { $('intro').innerHTML = `<span class="fout">${esc(error.message)}</span>`; }
  })();
})();
