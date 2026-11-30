/* Pagina Beleid: bovenaan wat nieuw is, daaronder één dossier per knelpunt met de keten probleem, plan, regel en markt en het oordeel.
   Alle woorden komen uit de kaart (beleidsankers, blok beleidspagina). Lezen start geen modelaanroep.
   "Klopt", een ander knelpunt, een andere rol of "Schuurt" slaat een nieuwe versie op; eerdere versies blijven staan.
   Alleen de knop "Deel in met Jev" start een Jev-aanroep, als achtergrondtaak. /beleid/<knelpunt> opent dat dossier.
   Een dossier is ingeklapt. Open toont het per stap hoogstens `max_per_stap` blokjes; "Lees meer" toont de rest. */
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const state = {data: null, fout: '', melding: '', bezig: false, opgave: '', open: new Set(), kernpunten: new Set(), meer: new Set(), gesprongen: false};
  const $root = () => document.getElementById('beleid-root');
  const kans = k => typeof k === 'number' ? k.toLocaleString('nl-NL', {minimumFractionDigits: 2, maximumFractionDigits: 2}) : '';
  const datum = iso => iso ? new Date(String(iso).slice(0, 10) + 'T12:00:00').toLocaleDateString('nl-NL', {day: 'numeric', month: 'short', year: 'numeric'}) : '';
  const vul = (tekst, waarden) => String(tekst ?? '').replace(/\{(\w+)\}/g, (heel, naam) => naam in waarden ? String(waarden[naam] ?? '') : heel);
  const W = () => state.data.pagina.woorden;

  const knelpuntNaam = id => (state.data.knelpunten.find(k => k.id === id) || {}).naam || id;
  const rolLabel = id => (state.data.pagina.rollen.find(r => r.id === id) || {}).label || id;
  const oordeelVan = id => state.data.pagina.oordelen.find(o => o.id === id) || {id, label: id, uitleg: ''};
  const zichtbaar = opgaven => !state.opgave || opgaven.includes(state.opgave);

  const bron = p => `${esc(p.kort)}${p.bron_url ? ` · <a href="${esc(p.bron_url)}" target="_blank" rel="noopener">${esc(W().bron)}${p.pagina ? `, ${esc(vul(W().pagina, {pagina: p.pagina}))}` : ''}</a>` : ''}`;
  const jevTag = p => p.indeling?.herkomst === 'jev' ? ` <span class="bl-jev">Jev</span>` : '';
  const stand = id => `<span class="bl-stand">${esc(state.data.pagina.regelstanden[id] || id)}</span>`;
  const regelDetail = r => r.stand === 'van_kracht' || !r.geldt_vanaf
    ? (r.volgende_stap ? `${esc(datum(r.volgende_stap.datum))}: ${esc(r.volgende_stap.wat)}` : esc(r.handeling || r.procedure || ''))
    : `${esc(state.data.pagina.regelstanden.van_kracht)} ${esc(datum(r.geldt_vanaf))}`;

  const item = p => `<div class="bl-item" data-bl-item="${esc(p.ref)}"><span>${esc(p.kop)}${jevTag(p)}</span>
    ${p.regel ? `<span>${stand(p.regel.stand)} <span class="bl-src">${regelDetail(p.regel)}</span></span>` : ''}
    <span class="bl-src">${bron(p)}</span></div>`;
  const marktItem = m => `<div class="bl-item" data-bl-ontwikkeling="${esc(m.ontwikkeling)}"><span>${esc(m.titel)}</span>
    <span><span class="bl-pil bl-m-${esc(m.oordeel)}">${esc(state.data.markt_oordelen[m.oordeel] || m.oordeel)}</span>
    <span class="bl-src">${esc(state.data.pagina.markt[m.koppeling] || m.koppeling)}</span></span></div>`;
  const stap = (label, blokjes, leeg) => `<div class="bl-stap"><span class="bl-label">${esc(label)}</span>${blokjes.join('') || `<span class="bl-leeg">${esc(leeg)}</span>`}</div>`;

  const herkomst = p => {
    const ind = p.indeling;
    if (!ind) return `<span class="bl-herkomst">${esc(W().niet_ingedeeld)}</span>`;
    if (ind.herkomst === 'mens') return `<span class="bl-herkomst bl-mens">${esc(W().bevestigd)}</span>`;
    if (ind.knelpunt) return `<span class="bl-herkomst">${esc(vul(W().voorstel_jev, {kans: kans(ind.kansen[ind.knelpunt])}))}</span>`;
    const [beste, k] = Object.entries(ind.kansen || {}).sort((a, b) => b[1] - a[1])[0] || [];
    return `<span class="bl-herkomst">${esc(W().twijfel_jev)}${beste ? `: ${esc(vul(W().misschien, {naam: knelpuntNaam(beste), kans: kans(k)}))}` : ''}</span>`;
  };

  /* Eén kernpunt met passage en de knoppen van de specialist. */
  const punt = p => {
    const ind = p.indeling, knelpunt = ind?.knelpunt || '', mens = ind?.herkomst === 'mens';
    const opties = [`<option value="">${esc(W().geen_knelpunt)}</option>`,
      ...state.data.knelpunten.map(k => `<option value="${esc(k.id)}"${k.id === knelpunt ? ' selected' : ''}>${esc(k.id)} · ${esc(k.naam)}</option>`)].join('');
    const rollen = state.data.pagina.rollen.filter(r => r.id !== 'regel');
    const rol = p.regel ? '' : `<label class="bl-kies">${esc(W().rol)} <select data-bl-rol>
      <option value="">${esc(W().rol_kaart)}: ${esc(rolLabel(p.rol_kaart))}</option>
      ${rollen.map(r => `<option value="${esc(r.id)}"${ind?.rol === r.id ? ' selected' : ''}>${esc(r.label)}</option>`).join('')}</select></label>`;
    return `<li class="bl-punt" data-bl-ref="${esc(p.ref)}">
      <div class="bl-punt-tekst">
        <b>${esc(p.kop)}</b>
        <small>${esc(rolLabel(p.rol))} · ${esc(p.document)}${p.regel ? ` · ${esc(state.data.pagina.regelstanden[p.regel.stand])}` : ''} · ${bron(p)}</small>
        <details><summary>${esc(W().passage)}</summary><q>${esc(p.passage)}</q></details>
        ${herkomst(p)}
      </div>
      <div class="bl-acties">
        ${ind && !mens ? `<button type="button" class="bl-knop" data-bl-klopt>${esc(W().klopt)}</button>` : ''}
        <label class="bl-kies">${esc(W().ander_knelpunt)} <select data-bl-kies>${opties}</select></label>
        ${rol}
        <label class="bl-vink"><input type="checkbox" data-bl-schuurt${mens && ind.schuurt ? ' checked' : ''}${knelpunt ? '' : ' disabled'}> ${esc(W().schuurt)}</label>
      </div>
    </li>`;
  };

  /* Ingeklapt dossier; open toont per stap en bij de vragen de eerste `max_per_stap` blokjes, tenzij Lees meer aan staat. */
  const dossier = d => {
    const o = oordeelVan(d.oordeel), P = state.data.pagina, R = Object.fromEntries(P.rollen.map(r => [r.id, r]));
    const kernpunten = [...d.stappen.probleem, ...d.stappen.plan, ...d.stappen.regel];
    const reeksen = [...['probleem', 'plan', 'regel'].map(id => d.stappen[id]), d.markt, d.let_op];
    const verborgen = reeksen.reduce((n, r) => n + Math.max(0, r.length - P.max_per_stap), 0);
    const toon = lijst => state.meer.has(d.id) ? lijst : lijst.slice(0, P.max_per_stap);
    return `<details class="bl-dos" id="dossier-${esc(d.id)}" data-bl-dossier="${esc(d.id)}"${state.open.has(d.id) ? ' open' : ''}>
      <summary class="bl-dhead"><div><h3>${esc(d.id)} · ${esc(d.naam)}</h3><span class="bl-src">${d.opgaven.map(esc).join(' · ')}</span></div>
        <span class="bl-pil bl-o-${esc(o.id)}" title="${esc(o.uitleg)}">${esc(o.label)}</span></summary>
      <div class="bl-stappen">
        ${['probleem', 'plan', 'regel'].map(id => stap(R[id].label, toon(d.stappen[id]).map(item), R[id].leeg)).join('')}
        ${stap(P.markt.label, toon(d.markt).map(marktItem), P.markt.leeg)}
      </div>
      ${d.let_op.length ? `<div class="bl-vragen"><span class="bl-label">${esc(W().let_op)}</span>${toon(d.let_op).map(v => `<span class="bl-vraag">${esc(v.tekst)}</span>`).join('')}</div>` : ''}
      ${verborgen ? `<button type="button" class="bl-meer" data-bl-meer="${esc(d.id)}" aria-expanded="${state.meer.has(d.id)}">${esc(state.meer.has(d.id) ? W().minder : vul(W().lees_meer, {n: verborgen}))}</button>` : ''}
      <details class="bl-kernpunten" data-bl-kernpunten="${esc(d.id)}"${state.kernpunten.has(d.id) ? ' open' : ''}><summary>${esc(W().kernpunten)} (${kernpunten.length})</summary>
        <ul class="bl-punten">${kernpunten.map(punt).join('')}</ul></details>
    </details>`;
  };

  const nieuwRij = n => `<div class="bl-n"><span class="bl-d">${esc(datum(n.datum))}</span>
    <span class="bl-pil bl-s-${esc(n.soort || 'anders')}">${esc(n.label)}</span>
    <span>${n.url ? `<a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(n.tekst)}</a>` : esc(n.tekst)}${n.detail ? ` <span class="bl-src">· ${esc(n.detail)}</span>` : ''}${n.bron ? ` <span class="bl-src">· ${esc(n.bron)}</span>` : ''}</span>
    <span class="bl-src">${n.dossiers.length ? n.dossiers.map(id => `<a href="#dossier-${esc(id)}" data-bl-naar="${esc(id)}">${esc(id)}</a>`).join(' · ') : esc(W().zonder_dossier)}</span></div>`;

  const render = () => {
    const root = $root();
    if (!root) return;
    if (!state.data) { if (state.fout) root.innerHTML = `<p class="status-line error" role="alert">${esc(state.fout)}</p>`; return; }
    const d = state.data, P = d.pagina;
    state.punten = Object.fromEntries([...d.dossiers.flatMap(x => [...x.stappen.probleem, ...x.stappen.plan, ...x.stappen.regel]), ...d.richting, ...d.zonder_knelpunt].map(p => [p.ref, p]));
    const dossiers = d.dossiers.filter(x => zichtbaar(x.opgaven));
    const ids = new Set(dossiers.map(x => x.id));
    const nieuw = d.nieuw.filter(n => !state.opgave || n.dossiers.some(id => ids.has(id)));
    const richting = d.opgaven.filter(o => zichtbaar([o.id])).map(o => [o, d.richting.filter(p => p.opgaven.includes(o.id))]).filter(([, punten]) => punten.length);
    const chip = (id, label) => `<button type="button" class="bl-chip${state.opgave === id ? ' aan' : ''}" data-bl-opgave="${esc(id)}" aria-pressed="${state.opgave === id}">${esc(label)}</button>`;
    root.innerHTML = `
      <p class="bl-noot">${esc(vul(W().kaartstand, {versie: d.kaartversie, peildatum: datum(d.peildatum)}))}</p>
      <div class="bl-chips" role="group" aria-label="${esc(W().filter)}">${chip('', W().alle_opgaven)}${d.opgaven.map(o => chip(o.id, `${o.id} ${o.naam}`)).join('')}</div>
      <p class="status-line${state.fout ? ' error' : ''}" role="status">${esc(state.fout || state.melding)}</p>
      <section class="bl-sectie" aria-labelledby="bl-nieuw-kop">
        <h2 id="bl-nieuw-kop" class="bl-label">${esc(vul(W().nieuw, {dagen: P.nieuw_dagen}))}</h2>
        ${nieuw.length ? `<div class="bl-news">${nieuw.map(nieuwRij).join('')}</div>` : `<p class="bl-noot">${esc(vul(W().nieuw_geen, {dagen: P.nieuw_dagen}))}</p>`}
        <p class="bl-src">${esc(W().nieuw_uitleg)}</p>
      </section>
      <section class="bl-sectie" aria-labelledby="bl-dossiers-kop">
        <h2 id="bl-dossiers-kop" class="bl-label">${esc(W().dossiers)}</h2>
        <p class="bl-src">${esc(W().dossiers_uitleg)}</p>
        ${dossiers.length ? dossiers.map(dossier).join('') : `<p class="bl-noot">${esc(W().dossiers_geen)}</p>`}
      </section>
      ${richting.length ? `<section class="bl-sectie" aria-labelledby="bl-richting-kop">
        <h2 id="bl-richting-kop" class="bl-label">${esc(W().richting)}</h2>
        ${richting.map(([o, punten]) => `<div class="bl-richting"><b>${esc(o.id)} ${esc(o.naam)}</b><ul class="bl-punten">${punten.map(punt).join('')}</ul></div>`).join('')}
      </section>` : ''}
      <section class="bl-sectie" aria-labelledby="bl-zonder-kop">
        <header><h2 id="bl-zonder-kop" class="bl-label">${esc(W().zonder_knelpunt)} (${d.zonder_knelpunt.length})</h2>
          ${d.te_delen ? `<button type="button" data-bl-deel-in${state.bezig ? ' disabled' : ''}>${esc(vul(W().deel_in, {n: d.te_delen}))}</button>` : ''}</header>
        <p class="bl-src">${esc(W().zonder_knelpunt_uitleg)}</p>
        ${d.zonder_knelpunt.length ? `<ul class="bl-punten">${d.zonder_knelpunt.map(punt).join('')}</ul>` : ''}
      </section>
      <section class="bl-sectie" aria-labelledby="bl-oordelen-kop">
        <h2 id="bl-oordelen-kop" class="bl-label">${esc(W().oordelen)}</h2>
        <ul class="bl-oordelen">${P.oordelen.map(o => `<li><span class="bl-pil bl-o-${esc(o.id)}">${esc(o.label)}</span> <span class="bl-src">${esc(o.uitleg)}</span></li>`).join('')}</ul>
      </section>`;
    springNaarDossier();
  };

  /* /beleid/<knelpunt>: open het dossier en schuif ernaartoe, één keer per bezoek. */
  const springNaarDossier = () => {
    const id = decodeURIComponent(location.pathname.replace(/^\/beleid\/?/, ''));
    if (!id || state.gesprongen) return;
    state.gesprongen = true;
    if (!state.open.has(id)) { state.open.add(id); render(); }
    document.getElementById(`dossier-${id}`)?.scrollIntoView({block: 'start'});
  };

  const laad = async () => {
    try { state.data = await api('/api/research/beleid'); state.fout = ''; }
    catch (error) { state.fout = error.message; }
    render();
  };

  const pollJob = jobId => window.wachtOpTaak(api, jobId);

  const bewaar = async (ref, wijziging, focus) => {
    const ind = state.punten[ref]?.indeling;
    const nieuw = {knelpunt: ind?.knelpunt || null, schuurt: ind?.herkomst === 'mens' && ind.schuurt, rol: ind?.rol || null, ...wijziging};
    if (!nieuw.knelpunt) nieuw.schuurt = false;
    try {
      await api(`/api/research/beleid/${encodeURIComponent(ref)}/oordeel`, nieuw);
      state.melding = W().opgeslagen; state.fout = '';
      await laad();
    } catch (error) { state.fout = error.message; render(); }
    $root()?.querySelector(`[data-bl-ref="${CSS.escape(ref)}"] ${focus}`)?.focus();
  };

  const deelIn = async () => {
    state.bezig = true; state.fout = ''; state.melding = W().bezig; render();
    try {
      const gestart = await api('/api/research/beleid/deel-in', {});
      if (gestart.status === 'busy') { state.melding = gestart.message; return; }
      const r = await pollJob(gestart.job_id);
      state.melding = vul(W().klaar, {ingedeeld: r.ingedeeld, zonder: r.zonder_knelpunt, onleesbaar: r.onleesbaar, model_calls: r.model_calls});
      await laad();
    } catch (error) { state.fout = error.message; state.melding = ''; }
    finally { state.bezig = false; render(); }
  };

  const mount = root => {
    root.dataset.mounted = '1';
    root.addEventListener('click', event => {
      if (event.target.closest('[data-bl-deel-in]')) { deelIn(); return; }
      const opgave = event.target.closest('[data-bl-opgave]');
      if (opgave) { state.opgave = opgave.dataset.blOpgave; render(); return; }
      const naar = event.target.closest('[data-bl-naar]');
      if (naar) { event.preventDefault(); state.opgave = ''; state.open.add(naar.dataset.blNaar); render(); document.getElementById(`dossier-${naar.dataset.blNaar}`)?.scrollIntoView({block: 'start'}); return; }
      const meer = event.target.closest('[data-bl-meer]');
      if (meer) { const id = meer.dataset.blMeer; state.meer.has(id) ? state.meer.delete(id) : state.meer.add(id); render(); $root()?.querySelector(`[data-bl-meer="${CSS.escape(id)}"]`)?.focus(); return; }
      const klopt = event.target.closest('[data-bl-klopt]');
      if (klopt) bewaar(klopt.closest('[data-bl-ref]').dataset.blRef, {schuurt: false}, '[data-bl-kies]');
    });
    root.addEventListener('toggle', event => {
      const [lijst, id] = event.target.matches?.('[data-bl-kernpunten]') ? [state.kernpunten, event.target.dataset.blKernpunten]
        : event.target.matches?.('[data-bl-dossier]') ? [state.open, event.target.dataset.blDossier] : [];
      if (lijst) event.target.open ? lijst.add(id) : lijst.delete(id);
    }, true);
    root.addEventListener('change', event => {
      const li = event.target.closest('[data-bl-ref]');
      if (!li) return;
      const ref = li.dataset.blRef;
      if (event.target.matches('[data-bl-kies]')) bewaar(ref, {knelpunt: event.target.value || null}, '[data-bl-kies]');
      if (event.target.matches('[data-bl-rol]')) bewaar(ref, {rol: event.target.value || null}, '[data-bl-rol]');
      if (event.target.matches('[data-bl-schuurt]')) bewaar(ref, {schuurt: event.target.checked}, '[data-bl-schuurt]');
    });
  };

  window.beleidRoute = () => {
    const root = $root();
    if (!root) return;
    if (!root.dataset.mounted) { mount(root); render(); }
    laad();
  };
})();
