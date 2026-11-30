/* Onder de radar, strook 2 en 3: signalen bij bekende ontwikkelingen, en wat nog zonder ontwikkeling is.
   Strook 1 (voorstellen, wachtrij en beoordelingsscherm) staat in followed.js.
   Gebruikt de gedeelde helpers uit radar.js: api, escapeHtml en setRoute.
   Openen, lezen en beoordelen starten geen modelaanroep. Alleen de knoppen met "(AI)" doen dat. */
(() => {
  const $ = id => document.getElementById(id);
  const esc = value => escapeHtml(value);
  const ROLE = {supporting: 'versterkt', contradicting: 'spreekt tegen', nuancing: 'nuanceert'};
  const MONTHS = ['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec'];
  const dateNl = value => { if (!value) return 'datum onbekend'; const d = new Date(String(value).slice(0, 10) + 'T12:00:00'); return Number.isNaN(d.getTime()) ? 'datum onbekend' : `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`; };
  const state = {data: null, groepen: null, vensters: null, opgave: '', alleVenster: new Set(), restOpen: false, tab: 'groepen', busy: false, message: '', meldingGroep: null, filter: {soort: '', deelopgave: '', q: ''}, open: new Set(), stroken: new Set()};
  const TABS = [['groepen', 'Groepen', 'groepen', 'Signalen zonder ontwikkeling, gegroepeerd per bedrijf, technologie, beleid en soort knelpunt. Vraag per groep een voorstel, hang haar onder een bekende ontwikkeling, parkeer haar of wijs haar af.'],
    ['bak', 'Past nergens', 'bin', 'Relevante signalen met een concrete stap die bij geen ontwikkeling passen. AI schrijft er nieuwe definities uit en deelt de hele bak daarna opnieuw in; een nieuw patroon wordt een voorstel in strook 1.'],
    ['nieuw', 'Nog niet getoetst', 'unchecked', 'Relevante signalen die AI nog niet tegen de ontwikkelingen heeft getoetst. De dagelijkse verwerking doet dat automatisch.']];

  const pollJob = jobId => window.wachtOpTaak(api, jobId, ({progress: p = {}}) => { if (p.total) setMessage(`Bezig: ${p.done} van ${p.total} signalen getoetst...`); });
  // Het bericht staat bovenaan en, tijdens een ronde, ook naast de knop die de ronde startte.
  const setMessage = text => { state.message = text; document.querySelectorAll('#pl-message, #placement-root [data-pl-voortgang]').forEach(line => { line.textContent = text; }); };
  const voortgang = () => `<span class="small muted" data-pl-voortgang role="status">${state.busy ? esc(state.message) : ''}</span>`;

  const groepenQuery = () => { const q = new URLSearchParams(); Object.entries(state.filter).forEach(([k, v]) => { if (v) q.set(k, v); }); const t = q.toString(); return t ? `?${t}` : ''; };
  const load = async () => {
    try {
      // De vensters laden apart: een fout daar laat strook 1 en 2 staan.
      const vensters = api('/api/research/onder-radar/vensters').catch(error => ({fout: error.message}));
      [state.data, state.groepen, state.vensters] = await Promise.all([api('/api/research/placements'), api(`/api/research/groepen${groepenQuery()}`), vensters]);
      // Eerst wat nog geen oordeel heeft. Alleen bij laden: een kaartje dat u net beoordeelde, blijft op zijn plek staan.
      Object.entries(state.vensters.vensters || {}).forEach(([id, items]) => { state.vensters.vensters[id] = [...items.filter(k => !k.oordeel), ...items.filter(k => k.oordeel)]; });
      // Open de eerste tab met werk, zolang de gebruiker zelf geen tab koos.
      if (!state.tabTouched) state.tab = state.groepen.counts.groepen ? 'groepen' : (TABS.find(([, , key]) => key !== 'groepen' && state.data.counts[key]) || TABS[0])[0];
      render();
    }
    catch (error) { $('placement-root').innerHTML = `<p class="error">Onder de radar niet geladen: ${esc(error.message)}</p>`; }
  };

  /* ---------------------------------------------------------------- onderdelen */
  const targetOptions = (exclude, includeCandidates = true, selected = null) => {
    const d = state.data;
    const follow = d.targets.filter(t => t.baseline_id !== exclude).map(t => `<option value="${esc(t.baseline_id)}" ${t.baseline_id === selected ? 'selected' : ''}>${esc(t.title)}${t.demo ? ' (demo)' : ''}</option>`).join('');
    const cands = includeCandidates ? d.candidates.filter(t => t.baseline_id !== exclude).map(t => `<option value="${esc(t.baseline_id)}">Nieuw: ${esc(t.title)}</option>`).join('') : '';
    return `<option value="">kies ontwikkeling</option>${follow ? `<optgroup label="Gevolgde ontwikkelingen">${follow}</optgroup>` : ''}${cands ? `<optgroup label="Nieuwe ontwikkelingen">${cands}</optgroup>` : ''}`;
  };
  const roleSelect = value => `<select data-pl-role aria-label="Rol van het signaal">${Object.entries(ROLE).map(([k, v]) => `<option value="${k}" ${k === (value || 'supporting') ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>`;
  const signalHead = s => `<div class="pl-title">${signalTitleLink(s.signal_card_id, s.title, s.url)}</div>
    <div class="pl-meta">${esc(dateNl(s.published_at))} · ${esc(s.publisher || 'bron onbekend')}${(s.triage_ids || []).length ? ` · ${s.triage_ids.map(id => `<span class="triage-id">${esc(id)}</span>`).join(' ')}` : ''}</div>`;
  // Signalen over dezelfde publicatie of gebeurtenis staan samen onder één regel. Een besluit geldt voor de hele groep.
  const members = s => esc(JSON.stringify((s.related || []).map(r => ({c: r.signal_card_id, p: r.placement?.placement_id || null}))));
  const relatedBlock = s => (s.related || []).length ? `<div class="pl-related"><p class="small"><strong>Ook gemeld in ${s.related.length} ${s.related.length === 1 ? 'ander signaal' : 'andere signalen'}.</strong> Een besluit op deze regel geldt voor de hele groep.</p><ul class="small">
      ${s.related.map(r => `<li>${signalTitleLink(r.signal_card_id, r.title, r.url)} · ${esc(dateNl(r.published_at))} · ${esc(r.publisher || 'bron onbekend')}<br><span class="muted">${esc(r.relation_label || '')}</span></li>`).join('')}</ul></div>` : '';
  const sameEventControl = (s, others) => others.length ? `<details class="pl-move"><summary>Zelfde gebeurtenis als...</summary><div class="pl-actions">
      <select data-pl-same-target aria-label="Signaal met dezelfde gebeurtenis">${others.map(o => `<option value="${esc(o.signal_card_id)}">${esc((cleanSignalTitle(o.title) || o.signal_card_id).slice(0, 90))}</option>`).join('')}</select>
      <button type="button" class="secondary" data-pl-same>Voeg samen</button></div></details>` : '';
  const placementFacts = p => {
    const lines = [];
    if (p.rationale) lines.push(`<li><strong>Waarom hier:</strong> ${esc(p.rationale)}</li>`);
    if (p.reason && p.origin !== 'mens') lines.push(`<li class="muted">${esc(p.reason)}</li>`);
    const origin = {ai: 'AI-voorstel', ai_patroon: 'AI-patroon', kandidaatroute: 'Overgenomen uit de kandidaatroute', mens: 'Door medewerker'}[p.origin] || p.origin;
    lines.push(`<li class="muted">${esc(origin)}${p.confidence != null ? ` · zekerheid ${Math.round(p.confidence * 100)}%` : ''}</li>`);
    return `<ul>${lines.join('')}</ul>${p.passage ? `<blockquote class="pl-quote">${esc(p.passage)}</blockquote>` : '<p class="small muted">Geen letterlijke bronpassage gevonden. Controleer het signaal zelf.</p>'}`;
  };

  // De definitie uit het codeboek: hierop toetst de AI of een signaal bij de ontwikkeling hoort.
  const definitionBlock = def => def ? `<details class="pl-move pl-definition"><summary>Definitie waarop de AI indeelt${def.herkomst === 'mens' ? '' : ' <span class="badge">AI-voorstel</span>'}</summary><ul class="small">
      <li><strong>Object:</strong> ${esc(def.object)}</li><li><strong>Verandering:</strong> ${esc(def.verandering)}</li>
      <li><strong>Ankers.</strong> Een signaal moet er één letterlijk laten zien:<ul>${(def.ankers || []).map(a => `<li>${esc(a.id)}: ${esc(a.tekst)}</li>`).join('')}</ul></li>
      ${(def.grenzen || []).length ? `<li><strong>Grenzen.</strong> Lijkt erop, maar hoort er niet bij:<ul>${def.grenzen.map(g => `<li>${esc(g)}</li>`).join('')}</ul></li>` : ''}</ul></details>` : '';

  const proposalRow = (s, others = []) => {
    const p = s.placement;
    return `<div class="pl-row" data-pl-card="${esc(s.signal_card_id)}" data-pl-placement="${esc(p.placement_id)}" data-pl-members="${members(s)}">
      <input type="checkbox" data-pl-select aria-label="Selecteer signaal">
      <div class="pl-main">${signalHead(s)}
        <p class="small"><span class="role-chip ${esc(p.role)}">${esc(ROLE[p.role] || 'versterkt')}</span></p>
        ${placementFacts(p)}
        ${relatedBlock(s)}
        <div class="pl-actions">
          <button type="button" data-pl-action="akkoord">Akkoord</button>
          <button type="button" class="secondary" data-pl-action="weghalen">Hoort hier niet</button>
          <button type="button" class="secondary" data-pl-action="niet_relevant">Niet relevant</button>
          <details class="pl-move"><summary>Verplaats</summary><div class="pl-actions">
            <select data-pl-target aria-label="Verplaats naar ontwikkeling">${targetOptions(p.baseline_id)}</select>${roleSelect(p.role)}
            <button type="button" class="secondary" data-pl-action="verplaats">Verplaats</button></div></details>
          ${sameEventControl(s, others)}
        </div></div></div>`;
  };

  const renderProposals = d => {
    if (!d.proposals.length) return `<p class="muted">Geen signalen die wachten bij een bekende ontwikkeling. ${d.counts.unchecked ? 'Toets eerst de nieuwe signalen in strook 3.' : ''}</p>`;
    const groups = new Map();
    d.proposals.forEach(s => { const key = s.placement.baseline_id; if (!groups.has(key)) groups.set(key, []); groups.get(key).push(s); });
    // Per ontwikkeling een inklapbaar blok: dicht toont titel, veranderingszin en hoeveel signalen wachten. Eén blok staat open.
    return [...groups.entries()].map(([id, items]) => {
      const target = d.targets.find(t => t.baseline_id === id) || {title: id};
      const open = groups.size === 1 || state.open.has(`ontwikkeling:${id}`);
      return `<details class="pl-group pl-ontwikkeling" data-pl-group="${esc(id)}" data-gr-open="ontwikkeling:${esc(id)}"${open ? ' open' : ''}>
        <summary><span class="pl-ontwikkeling-kop"><span class="pl-ontwikkeling-titel">${esc(target.title)}${target.demo ? ' <span class="badge">demo</span>' : ''}</span>
          <span class="odr-tel">${items.length} ${items.length === 1 ? 'signaal wacht' : 'signalen wachten'}</span>
          <span class="pl-sentence small">${esc(target.change_sentence || '')} · ${target.counts ? `${target.counts.akkoord} signalen met akkoord` : ''}</span></span></summary>
        ${definitionBlock(target.definitie)}
        <div class="pl-bar"><button type="button" class="small-button" data-pl-bulk="akkoord">Akkoord voor geselecteerde</button><button type="button" class="small-button secondary" data-pl-select-all>Selecteer alle ${items.length}</button></div>
        ${items.map(s => proposalRow(s, items.filter(o => o !== s))).join('')}</details>`;
    }).join('');
  };

  const binRow = s => `<div class="pl-row" data-pl-card="${esc(s.signal_card_id)}" data-pl-placement="${esc(s.placement?.placement_id || '')}" data-pl-members="${members(s)}">
      <span></span><div class="pl-main">${signalHead(s)}${relatedBlock(s)}
        <p class="small">${esc(s.bin_reason || '')}</p>
        ${s.placement?.rationale ? `<p class="small muted">${esc(s.placement.rationale)}</p>` : ''}
        <p class="pl-meta">${s.ai_checks || 0} keer getoetst${s.last_ai_check_at ? `, laatst op ${esc(dateNl(s.last_ai_check_at))}` : ''}${(s.removed_from || []).length ? ` · eerder door een mens weggehaald bij ${s.removed_from.length} ontwikkeling(en)` : ''}</p>
        <div class="pl-actions"><select data-pl-target aria-label="Plaats onder ontwikkeling">${targetOptions(null)}</select>${roleSelect('supporting')}
          <button type="button" data-pl-action="verplaats">Plaats hieronder</button>
          <button type="button" class="secondary" data-pl-action="niet_relevant">Niet relevant</button></div></div></div>`;

  const renderBin = d => `<div class="pl-bar"><button type="button" data-pl-run="bak" ${state.busy ? 'disabled' : ''}>Toets opnieuw en zoek patronen (AI)</button>${voortgang()}</div>
    ${d.bin.map(binRow).join('') || '<p class="muted">Geen signalen die nergens passen.</p>'}
    ${(d.no_development || []).length ? `<details class="pl-group"><summary>${d.counts.no_development} ${d.counts.no_development === 1 ? 'signaal hoort' : 'signalen horen'} niet onder een ontwikkeling</summary>
      <p class="small muted">Relevant, maar zonder concrete stap, of een toestand of knelpunt. AI toetst ze niet opnieuw. Klopt dat niet, zet het signaal dan terug of plaats het zelf.</p>
      ${d.no_development.map(s => `<div class="pl-row" data-pl-card="${esc(s.signal_card_id)}" data-pl-placement="${esc(s.placement.placement_id)}" data-pl-members="${members(s)}"><span></span><div class="pl-main">${signalHead(s)}${relatedBlock(s)}
        <p class="small">${esc(s.bin_reason || '')}</p>${s.placement.rationale ? `<p class="small muted">${esc(s.placement.rationale)}</p>` : ''}
        <div class="pl-actions"><button type="button" class="secondary" data-pl-action="terug_naar_bak">Terug naar Past nergens</button>
          <select data-pl-target aria-label="Plaats onder ontwikkeling">${targetOptions(null)}</select>${roleSelect('supporting')}
          <button type="button" class="secondary" data-pl-action="verplaats">Plaats hieronder</button></div></div></div>`).join('')}</details>` : ''}
    ${d.not_relevant.length ? `<details class="pl-group"><summary>${d.counts.not_relevant} signalen als niet relevant gemarkeerd</summary>${d.not_relevant.map(s => `<div class="pl-row" data-pl-card="${esc(s.signal_card_id)}" data-pl-placement="${esc(s.placement.placement_id)}" data-pl-members="${members(s)}"><span></span><div class="pl-main">${signalHead(s)}${relatedBlock(s)}<p class="small muted">${esc(s.placement.reason || '')}</p><div class="pl-actions"><button type="button" class="secondary" data-pl-action="terug_naar_bak">Terug naar Past nergens</button></div></div></div>`).join('')}</details>` : ''}`;

  /* Strook 3: groepen. De groep is berekend; alleen het besluit (parkeer, wijs af, voorstel, onder bekende) staat in de database. */
  const SOORT = {bedrijf: 'Bedrijf', technologie: 'Technologie', beleid: 'Beleid', knelpunt: 'Terugkerend knelpunt'};
  const GROEP_STATUS = {open: null, geparkeerd: ['geparkeerd', 'todo'], voorgesteld: ['voorstel in strook 1', 'done'], onder_bekende: ['onder bekende', 'done'], afgewezen: ['afgewezen', 'todo']};
  const groepKaart = g => {
    const o = g.onderbouwing;
    const st = GROEP_STATUS[g.status];
    const open = state.open.has(g.groep_id);
    const knelpunt = g.soort === 'knelpunt';
    const drempel = knelpunt ? `${o.drempel_signalen} uit ${o.drempel_bronnen} bronnen, ${o.drempel_organisaties} organisaties` : `${o.drempel_signalen} uit ${o.drempel_bronnen}`;
    const teDun = knelpunt ? `te dun: minder dan ${o.drempel_organisaties} organisaties of ${o.drempel_bronnen} bronnen` : `te dun: minder dan ${o.drempel_signalen} nieuwsfeiten uit ${o.drempel_bronnen} bronnen`;
    return `<article class="gr-groep ${g.status}" data-gr-id="${esc(g.groep_id)}">
      <div class="gr-kop"><span class="badge${knelpunt ? '' : ' blue'}">${esc(SOORT[g.soort] || g.soort)}</span><strong class="gr-naam">${esc(g.naam)}</strong>
        ${g.deelopgave_naam ? `<span class="small muted">${esc(g.deelopgave_naam)}</span>` : '<span class="small muted">deelopgave onbekend</span>'}
        ${g.trl_max ? `<span class="small muted">tot TRL ${g.trl_max}</span>` : ''}
        ${st ? `<span class="fd-state ${st[1]}">${esc(st[0])}</span>` : ''}${g.teruggekomen ? '<span class="fd-state check">teruggekomen: gegroeid sinds parkeren</span>' : ''}</div>
      <p class="small gr-meta">${o.nieuwsfeiten} ${o.nieuwsfeiten === 1 ? 'nieuwsfeit' : 'nieuwsfeiten'} in ${o.signalen} signalen uit ${o.bronnen} ${o.bronnen === 1 ? 'bron' : 'bronnen'} · ${esc(dateNl(g.eerste))} tot ${esc(dateNl(g.laatste))} ·
        <span class="fd-state ${o.gehaald ? 'done' : 'todo'}">${o.gehaald ? `drempel gehaald (${drempel})` : teDun}</span>
        ${g.besluit?.reason ? `<span class="muted">· ${esc(g.besluit.reason)}</span>` : ''}</p>
      ${knelpunt ? `<p class="small gr-meta">Waarneming bij ${o.organisaties} ${o.organisaties === 1 ? 'organisatie' : 'organisaties'}${g.organisaties.length ? `: ${esc(g.organisaties.join(', '))}` : ''}</p>
      <p class="small muted">Patroon van waarnemingen, nog geen structureel knelpunt.</p>` : ''}
      ${g.lijkt_op ? `<p class="small gr-meta"><strong>Lijkt op:</strong> ${esc(g.lijkt_op.title)} (${g.lijkt_op.gedeeld} gedeelde signalen)</p>` : ''}
      <details class="pl-move" ${open ? 'open' : ''} data-gr-open="${esc(g.groep_id)}"><summary>Nieuwsfeiten (${g.signals.length})</summary><ul class="small gr-signalen">${g.signals.map(s => `<li>${signalTitleLink(s.signal_card_id, s.title, s.url)} <span class="muted">· ${esc(dateNl(s.published_at))} · ${esc(s.publisher || 'bron onbekend')}</span>${(s.related || []).length ? `<br><span class="muted">Ook gemeld door ${esc([...new Set(s.related.map(r => r.publisher || 'bron onbekend'))].join(', '))}</span>` : ''}</li>`).join('')}</ul></details>
      <div class="pl-actions">
        ${g.status === 'geparkeerd' ? '<button type="button" class="secondary" data-gr-action="heropen">Heropen</button>' : `
        ${knelpunt ? '' : `<button type="button" data-gr-action="vraag" ${state.busy || !state.groepen.configured || !o.gehaald ? `disabled title="${!o.gehaald ? 'Eerst de drempel halen.' : 'Het taalmodel is niet ingesteld.'}"` : ''}>Vraag voorstel (AI)</button>`}
        ${state.data.targets.length ? `<details class="pl-move"><summary>Hang onder bekende</summary><div class="pl-actions"><select data-gr-target aria-label="Bekende ontwikkeling">${targetOptions(null, false, g.lijkt_op?.baseline_id)}</select>${roleSelect('supporting')}<button type="button" class="secondary" data-gr-action="hang">Hang eronder</button></div></details>` : ''}
        <button type="button" class="secondary" data-gr-action="parkeer">Parkeer</button>
        <button type="button" class="secondary" data-gr-action="wijs_af">Wijs af</button>`}
      </div>${g.groep_id === state.meldingGroep ? `<p class="small" data-pl-voortgang role="status">${esc(state.message)}</p>` : ''}</article>`;
  };
  const renderGroepen = () => {
    const g = state.groepen;
    if (!g) return '<p class="muted">Groepen laden...</p>';
    const c = g.counts;
    const open = g.groepen.filter(x => x.status !== 'geparkeerd');
    const geparkeerd = g.groepen.filter(x => x.status === 'geparkeerd');
    const soortKnop = (id, label) => `<button type="button" class="dev-tab gr-soort ${state.filter.soort === id ? 'active' : ''}" data-gr-soort="${esc(id)}">${esc(label)}${id ? ` (${c[id] ?? 0})` : ` (${c.groepen})`}</button>`;
    return `<div class="gr-filter">
        <div class="gr-soorten">${soortKnop('', 'Alle')}${g.soorten.map(sx => soortKnop(sx, SOORT[sx] || sx)).join('')}</div>
        <label class="small">Deelopgave <select data-gr-deel><option value="">alle deelopgaven</option>${g.deelopgaven.map(d => `<option value="${esc(d.id)}" ${state.filter.deelopgave === d.id ? 'selected' : ''}>${esc(d.naam)}</option>`).join('')}</select></label>
        <label class="small">Zoek <input type="search" data-gr-q value="${esc(state.filter.q)}" placeholder="bedrijf, term of titel" maxlength="80"></label>
      </div>
      <p class="small muted">${c.signalen_in_pool} signalen zonder ontwikkeling · ${c.groepen} groepen · ${c.drempel_gehaald} halen de drempel · ${c.los} staan in geen groep${c.geparkeerd ? ` · ${c.geparkeerd} geparkeerd` : ''}. Een groep boven de drempel kan een voorstel worden; klik op "Vraag voorstel (AI)". De AI schrijft dan een definitie uit precies deze signalen en toetst ze.</p>
      ${open.length ? open.map(groepKaart).join('') : '<p class="muted">Geen groepen met dit filter.</p>'}
      ${geparkeerd.length ? `<details class="pl-group"><summary>${geparkeerd.length} geparkeerde ${geparkeerd.length === 1 ? 'groep' : 'groepen'}: blijven staan en groeien; komen terug zodra er meer signalen zijn</summary>${geparkeerd.map(groepKaart).join('')}</details>` : ''}`;
  };

  const renderUnchecked = d => `<div class="pl-bar"><button type="button" data-pl-run="nieuw" ${state.busy || !d.unchecked.length ? 'disabled' : ''}>Toets ${d.unchecked.length} nieuwe signalen (AI)</button>${voortgang()}</div>
    ${d.unchecked.map(s => binRow({...s, bin_reason: 'Nog niet getoetst.'})).join('') || '<p class="muted">Alle relevante signalen zijn getoetst.</p>'}`;

  /* Strook 3: nieuw en nog onbekend. Drie vensters uit de transitiekaart (onder_de_radar); per kaartje het oordeel van de specialist. */
  const datumKort = value => { const d = value ? new Date(String(value).slice(0, 10) + 'T12:00:00') : null; return d && !Number.isNaN(d.getTime()) ? `${d.getDate()} ${MONTHS[d.getMonth()]}` : 'datum onbekend'; };
  const metOpgave = item => !state.opgave || item.deelopgaven.some(x => x.id === state.opgave);
  const oordeelKnoppen = item => `<div class="ov-oordeel" role="group" aria-label="Uw oordeel">${state.vensters.kaart.oordelen.map(o => {
    const aan = item.oordeel?.oordeel === o.id;
    return `<button type="button" class="ov-knop" aria-pressed="${aan}" data-ov-sleutel="${esc(item.sleutel)}" data-ov-oordeel="${esc(o.id)}">${esc(o.naam)}</button>`;
  }).join('')}</div>`;
  const labels = item => item.deelopgaven.length ? `<div class="ov-chips">${item.deelopgaven.map(x => `<span class="ov-chip">${esc(x.naam)}</span>`).join('')}</div>` : '<div class="ov-chips"><span class="ov-chip muted">opgave onbekend</span></div>';
  const bronRegel = s => `${esc(s.publisher || 'bron onbekend')} · ${esc(dateNl(s.published_at))}${s.regio?.label ? ` · ${esc(s.regio.label)}` : ''}`;
  const WAAROM = {
    stokt: k => k.knelpuntsoort ? `Knelpunt: ${k.knelpuntsoort.naam}${k.terugkerend ? ` · ${k.organisaties} organisaties` : ''}` : 'Toestand of knelpunt',
    beleid: k => `Beleid · ${k.regio?.label || 'regio onbekend'}`,
    innovatie: k => k.kaartje === 'term' ? `Eerste keer ${datumKort(k.eerste)} · ${k.aantal} ${k.aantal === 1 ? 'signaal' : 'signalen'} · ${k.bronnen} ${k.bronnen === 1 ? 'bron' : 'bronnen'}`
      : `Innovatie: ${k.innovatie_label} · ${k.innovatietype?.naam || 'type onbekend'}`,
  };
  const ovKaart = (venster, k) => `<article class="ov-kaart ${k.oordeel ? 'klaar' : ''}">
      <span class="ov-waarom">${esc(WAAROM[venster](k))}</span>
      ${k.kaartje === 'term' ? `<h4>${esc(k.term)}</h4><ul class="small ov-signalen">${k.signalen.map(s => `<li>${signalTitleLink(s.signal_card_id, s.title, s.url)} <span class="muted">· ${bronRegel(s)}</span></li>`).join('')}</ul>`
        : `<h4>${signalTitleLink(k.signal_card_id, k.title, k.url)}</h4><p class="small muted">${bronRegel(k)}</p>${(k.termen || []).length ? `<p class="small">Termen in de signaalkaart: ${esc(k.termen.join(', '))}</p>` : ''}`}
      ${labels(k)}${oordeelKnoppen(k)}${state.ovFout?.sleutel === k.sleutel ? `<p class="small error" role="status">${esc(state.ovFout.tekst)}</p>` : ''}</article>`;
  // Een signaal kan in twee vensters staan (toestand en beleid). Het totaal telt ieder kaartje één keer, binnen de gekozen opgave.
  const nogOpen = () => new Set(Object.values(state.vensters?.vensters || {}).flat().filter(k => !k.oordeel && metOpgave(k)).map(k => k.sleutel)).size;
  const renderVensters = () => {
    const v = state.vensters;
    if (!v) return '<p class="muted">Vensters laden...</p>';
    if (v.fout) return `<p class="error">Vensters niet geladen: ${esc(v.fout)}</p>`;
    const max = v.kaart.toon_per_venster;
    const open = nogOpen();
    return `<div class="ov-filter"><label class="small">Opgave <select data-ov-opgave><option value="">alle opgaven</option>${v.deelopgaven.map(x => `<option value="${esc(x.id)}" ${state.opgave === x.id ? 'selected' : ''}>${esc(x.naam)}</option>`).join('')}</select></label>
        <span class="ov-open">Nog niet beoordeeld: ${open}</span></div>
      <div class="ov-vensters">${v.kaart.vensters.map(venster => {
        const items = v.vensters[venster.id].filter(metOpgave);
        const alle = state.alleVenster.has(venster.id);
        return `<section class="ov-venster ov-${esc(venster.id)}" aria-label="${esc(venster.naam)}">
          <div class="ov-kop"><h3>${esc(venster.naam)} <span>${items.length}</span></h3><p class="small muted">${esc(venster.uitleg)}</p></div>
          ${items.slice(0, alle ? items.length : max).map(k => ovKaart(venster.id, k)).join('') || '<p class="small muted">Niets in dit venster.</p>'}
          ${items.length > max ? `<button type="button" class="link-button" data-ov-meer="${esc(venster.id)}">${alle ? 'Toon minder' : `Toon nog ${items.length - max}`}</button>` : ''}
        </section>`;
      }).join('')}</div>`;
  };

  const render = () => {
    const d = state.data;
    if (!d) return;
    const tab = state.tab;
    const count = key => key === 'groepen' ? (state.groepen?.counts.groepen ?? 0) : d.counts[key] ?? 0;
    const zonder = count('groepen') + count('bin') + count('unchecked');
    $('placement-root').innerHTML = `
      <div class="pl-bar"><span class="small muted" id="pl-message" role="status">${esc(state.message)}</span></div>
      <details class="odr-strook" data-odr-strook="2" ${state.stroken.has('2') ? 'open' : ''}><summary class="odr-kop"><span>2. Signalen bij bekende ontwikkelingen</span><span class="odr-tel">${count('proposals')} ${count('proposals') === 1 ? 'signaal wacht' : 'signalen wachten'}</span><span class="odr-uitleg">Jev zette ze onder een gevolgde ontwikkeling; u geeft akkoord, verplaatst of haalt weg.</span></summary><div>
      <p class="small muted">AI heeft deze signalen onder een gevolgde ontwikkeling gezet, met rol en zekerheid. Geef akkoord, verplaats, haal weg of markeer als niet relevant. ${count('accepted')} signalen hebben al akkoord onder ${d.targets.length} gevolgde ontwikkelingen.</p>
      ${d.targets.length ? '' : '<p class="intake-warning">We volgen nog geen ontwikkelingen. Valideer eerst een voorstel in strook 1. Tot die tijd komen relevante signalen onder Past nergens.</p>'}
      ${d.configured ? '' : '<p class="intake-warning">Het taalmodel is niet ingesteld. Beoordelen en zelf plaatsen werkt; toetsen met AI niet.</p>'}
      <div class="pl-strook2">${renderProposals(d)}</div></div></details>
      <details class="odr-strook" data-odr-strook="3" ${state.stroken.has('3') ? 'open' : ''}><summary class="odr-kop"><span>3. Nieuw en nog onbekend</span><span class="odr-tel">${nogOpen()} nog niet beoordeeld</span><span class="odr-uitleg">Signalen zonder ontwikkeling, geordend op drie vragen uit de transitiekaart. Geef per kaartje uw oordeel.</span></summary><div>
      ${renderVensters()}
      <details class="odr-rest" data-odr-rest ${state.restOpen ? 'open' : ''}><summary>Alles zonder ontwikkeling: ${count('groepen')} groepen · ${count('bin')} past nergens · ${count('unchecked')} nog niet getoetst</summary>
      <p class="small muted">Relevante signalen die bij geen gevolgde ontwikkeling passen, gegroepeerd zodat u er iets in ziet.</p>
      <div class="dev-tabs" role="tablist" aria-label="Nog zonder ontwikkeling">${TABS.map(([id, label, key]) => `<button type="button" role="tab" class="dev-tab ${tab === id ? 'active' : ''}" aria-selected="${tab === id}" data-pl-tab="${id}">${esc(label)} (${count(key)})</button>`).join('')}</div>
      <p class="small muted">${esc((TABS.find(([id]) => id === tab) || TABS[0])[3])}</p>
      <div role="tabpanel">${tab === 'nieuw' ? renderUnchecked(d) : tab === 'bak' ? renderBin(d) : renderGroepen()}</div></details></div></details>
      <details class="proto-panel info"><summary><strong>Hoe werkt dit?</strong></summary><ul class="small">
        <li>Iedere ontwikkeling heeft een definitie met object, verandering, ankers en grenzen. Samen heten die definities het codeboek. De AI toetst ieder signaal dat volgens de triage aanhaakt aan dit codeboek.</li>
        <li>De AI plaatst een signaal alleen als het een anker van de ontwikkeling laat zien, met een letterlijke bronpassage en een zekerheid van minstens 60%. Hetzelfde onderwerp of woord is niet genoeg.</li>
        <li>Meldt een relevant signaal geen concrete stap, of beschrijft het een toestand of knelpunt, dan hoort het niet onder een ontwikkeling. U vindt het onderaan Past nergens.</li>
        <li>Voor nieuwe ontwikkelingen schrijft de AI eerst definities uit de bak. Daarna deelt de toets de hele bak opnieuw in. Een nieuwe ontwikkeling blijft alleen staan met minstens 2 meldingen uit 2 verschillende bronnen.</li>
        <li>Een voorstel telt pas mee in de toets van de ontwikkeling na uw akkoord.</li>
        <li>Haalt u een signaal weg, dan stelt de AI het niet opnieuw voor bij dezelfde ontwikkeling.</li>
        <li>Past een signaal nergens, dan komt het onder Past nergens. Die signalen worden opnieuw getoetst en doorzocht op nieuwe patronen.</li>
        <li>Signalen over dezelfde publicatie of gebeurtenis staan onder één regel. De grond staat bij ieder signaal: technisch duplicaat, canoniek event, twijfel van de vaste regels, of zelfde bron met bijna gelijke titel.</li>
        <li>Met "Zelfde gebeurtenis als..." voegt u de events van twee signalen samen. Dat is een menselijk oordeel en een nieuwe versie; splitsen kan later op de eventpagina.</li>
        <li>Iedere beslissing is een nieuwe versie; eerdere versies blijven bewaard.</li></ul>
        ${(d.runs || []).length ? `<p class="small muted">Laatste AI-toetsen: ${d.runs.slice(0, 5).map(r => `${esc(r.kind)} ${esc(new Date(r.created_at).toLocaleString('nl-NL'))} (${esc(r.status)}${r.cost_eur ? `, €${Number(r.cost_eur).toFixed(4)}` : ''})`).join(' · ')}</p>` : ''}
      </details>`;
  };

  /* ---------------------------------------------------------------- acties */
  const decide = async items => {
    await api('/api/research/placements/decisions', {items});
    // Strook 1 en Ontwikkelingen lezen dezelfde plaatsingen; ververs ze mee.
    await Promise.all([load(), typeof followedRoute === 'function' ? followedRoute() : null]);
  };
  // Een besluit op een groepsregel geldt ook voor de samengevoegde signalen.
  const withMembers = (row, item) => {
    let list = [];
    try { list = JSON.parse(row.dataset.plMembers || '[]'); } catch (_) { list = []; }
    return [item, ...list.map(m => { const copy = {...item, signal_card_id: m.c}; if (m.p) copy.placement_id = m.p; else delete copy.placement_id; return copy; })];
  };
  const rowPayload = (row, action) => {
    const item = {signal_card_id: row.dataset.plCard, action};
    if (row.dataset.plPlacement) item.placement_id = row.dataset.plPlacement;
    if (action === 'verplaats') {
      const target = row.querySelector('[data-pl-target]')?.value;
      if (!target) throw new Error('Kies eerst een ontwikkeling.');
      Object.assign(item, {baseline_id: target, role: row.querySelector('[data-pl-role]')?.value || 'supporting'});
    }
    if (action === 'weghalen' || action === 'niet_relevant') {
      const reason = prompt(action === 'weghalen' ? 'Waarom hoort dit signaal hier niet? (kort, optioneel)' : 'Waarom is dit signaal niet relevant? (kort, optioneel)');
      if (reason === null) return null;
      if (reason.trim()) item.reason = reason.trim();
    }
    return item;
  };

  let zoekTimer = null;
  document.addEventListener('input', event => {
    const q = event.target.closest?.('#placement-root [data-gr-q]');
    if (!q) return;
    clearTimeout(zoekTimer);
    zoekTimer = setTimeout(() => { state.filter.q = q.value.trim(); state.groepen = null; render(); load(); }, 350);
  });
  document.addEventListener('change', event => {
    const deel = event.target.closest?.('#placement-root [data-gr-deel]');
    if (deel) { state.filter.deelopgave = deel.value; state.groepen = null; render(); load(); }
    const opgave = event.target.closest?.('#placement-root [data-ov-opgave]');
    if (opgave) { state.opgave = opgave.value; render(); }
  });
  document.addEventListener('toggle', event => {
    const strook = event.target.closest?.('#placement-root [data-odr-strook]');
    if (strook && event.target === strook) { if (strook.open) state.stroken.add(strook.dataset.odrStrook); else state.stroken.delete(strook.dataset.odrStrook); return; }
    if (event.target.matches?.('#placement-root [data-odr-rest]')) { state.restOpen = event.target.open; return; }
    const det = event.target.closest?.('#placement-root [data-gr-open]');
    if (det && event.target === det) { if (det.open) state.open.add(det.dataset.grOpen); else state.open.delete(det.dataset.grOpen); }
  }, true);
  document.addEventListener('click', async event => {
    if (!event.target.closest('#placement-root')) return;
    const tab = event.target.closest('[data-pl-tab]');
    if (tab) { state.tab = tab.dataset.plTab; state.tabTouched = true; render(); return; }
    const meer = event.target.closest('[data-ov-meer]');
    if (meer) { const id = meer.dataset.ovMeer; if (state.alleVenster.has(id)) state.alleVenster.delete(id); else state.alleVenster.add(id); render(); return; }
    const ov = event.target.closest('[data-ov-oordeel]');
    if (ov) {
      // Nog een keer op hetzelfde oordeel klikken trekt het in.
      const waarde = ov.getAttribute('aria-pressed') === 'true' ? null : ov.dataset.ovOordeel;
      ov.closest('.ov-oordeel').querySelectorAll('button').forEach(b => { b.disabled = true; });
      state.ovFout = null;
      try {
        const {oordeel} = await api('/api/research/onder-radar/oordeel', {sleutel: ov.dataset.ovSleutel, oordeel: waarde});
        Object.values(state.vensters.vensters).flat().filter(k => k.sleutel === oordeel.subject_key).forEach(k => { k.oordeel = waarde ? oordeel : null; });
      } catch (error) { state.ovFout = {sleutel: ov.dataset.ovSleutel, tekst: `Niet gelukt: ${error.message}`}; }
      render();
      return;
    }
    const soort = event.target.closest('[data-gr-soort]');
    if (soort) { state.filter.soort = soort.dataset.grSoort; state.groepen = null; render(); await load(); return; }
    // De uitkomst van een groepsknop staat ook in die groep: het bericht bovenaan valt bij een lange lijst buiten beeld.
    const knop = event.target.closest('[data-gr-action], [data-pl-action], [data-pl-same], [data-pl-bulk], [data-pl-run]');
    if (knop) state.meldingGroep = knop.closest('[data-gr-id]')?.dataset.grId ?? null;
    try {
      const gr = event.target.closest('[data-gr-action]');
      if (gr) {
        const kaart = gr.closest('[data-gr-id]');
        const id = encodeURIComponent(kaart.dataset.grId);
        const actie = gr.dataset.grAction;
        if (actie === 'vraag') {
          state.busy = true;
          state.message = 'De AI schrijft een definitie uit de signalen van deze groep en toetst ze. Dit duurt enkele minuten...';
          render();
          const started = await api(`/api/research/groepen/${id}/vraag-voorstel`, {});
          if (started.status === 'busy') { state.busy = false; state.message = started.message; render(); return; }
          const result = await pollJob(started.job_id);
          state.busy = false;
          const titels = (result.proposals || []).map(p => p.title);
          const bekend = [...new Set((result.al_bekend || []).map(a => a.baseline_title))];
          const alBekend = !bekend.length ? '' : result.placed ? `Dit zat al in ${bekend.join(', ')}; de signalen staan als voorstel onder die ontwikkeling. `
            : `Dit zat al in ${bekend.join(', ')}. Geen signaal haalde de toets; de signalen blijven in de bak. `;
          state.message = titels.length ? `${alBekend}Voorstel gemaakt: ${titels.join(', ')}. Het staat in strook 1, Voorgestelde ontwikkelingen. ${result.model_calls || 0} modelaanroepen.`
            : bekend.length ? `${alBekend}${result.model_calls || 0} modelaanroepen.`
            : `De AI vond in deze groep geen ontwikkeling die de drempel haalt.${result.message ? ` ${result.message}` : ''} ${result.model_calls || 0} modelaanroepen.`;
          if (titels.length && typeof onderRadarRoute === 'function') onderRadarRoute();
          await load();
          return;
        }
        if (actie === 'hang') {
          const target = kaart.querySelector('[data-gr-target]')?.value;
          if (!target) throw new Error('Kies eerst een ontwikkeling.');
          const reason = prompt('Waarom horen deze signalen bij die ontwikkeling? (kort, optioneel)');
          if (reason === null) return;
          gr.disabled = true;
          const result = await api(`/api/research/groepen/${id}/hang-onder`, {target_baseline_id: target, role: kaart.querySelector('[data-pl-role]')?.value || 'supporting', ...(reason.trim() ? {reason: reason.trim()} : {})});
          state.message = `${result.moved_signals} signalen staan nu als voorstel onder de bekende ontwikkeling. Bevestig ze in strook 2.`;
          await load();
          if (typeof followedRoute === 'function') followedRoute();
          return;
        }
        const vraag = {parkeer: 'Waarom parkeert u deze groep? (kort, optioneel)', wijs_af: 'Waarom zegt deze groep niets? (kort, optioneel)', heropen: null}[actie];
        let reason = '';
        if (vraag) { reason = prompt(vraag); if (reason === null) return; }
        gr.disabled = true;
        await api(`/api/research/groepen/${id}/${actie === 'wijs_af' ? 'wijs-af' : actie}`, reason.trim() ? {reason: reason.trim()} : {});
        state.message = actie === 'parkeer' ? 'Geparkeerd. De groep komt terug zodra zij groeit.' : actie === 'heropen' ? 'Groep opnieuw geopend.' : 'Groep afgewezen. De signalen blijven in de bak.';
        await load();
        return;
      }
      const action = event.target.closest('[data-pl-action]');
      if (action) {
        const row = action.closest('[data-pl-card]');
        const item = rowPayload(row, action.dataset.plAction);
        if (!item) return;
        action.disabled = true;
        const items = withMembers(row, item);
        state.message = items.length > 1 ? `Opgeslagen voor ${items.length} signalen.` : 'Opgeslagen.';
        await decide(items);
        return;
      }
      const same = event.target.closest('[data-pl-same]');
      if (same) {
        const row = same.closest('[data-pl-card]');
        const other = row.querySelector('[data-pl-same-target]')?.value;
        if (!other) { setMessage('Kies eerst een signaal.'); return; }
        const reason = prompt('Waarom gaat het om dezelfde gebeurtenis? (kort, optioneel)');
        if (reason === null) return;
        same.disabled = true;
        const result = await api('/api/research/placements/same-event', {signal_card_id: row.dataset.plCard, other_signal_card_id: other, ...(reason.trim() ? {reason: reason.trim()} : {})});
        state.message = result.status === 'already_linked' ? 'Deze signalen hoorden al bij dezelfde gebeurtenis.' : 'Samengevoegd tot één gebeurtenis.';
        await load();
        return;
      }
      const selectAll = event.target.closest('[data-pl-select-all]');
      if (selectAll) { selectAll.closest('.pl-group').querySelectorAll('[data-pl-select]').forEach(box => { box.checked = true; }); return; }
      const bulk = event.target.closest('[data-pl-bulk]');
      if (bulk) {
        const rows = [...bulk.closest('.pl-group').querySelectorAll('[data-pl-select]:checked')].map(box => box.closest('[data-pl-card]'));
        if (!rows.length) { setMessage('Selecteer eerst een of meer signalen.'); return; }
        bulk.disabled = true;
        const items = rows.flatMap(row => withMembers(row, {signal_card_id: row.dataset.plCard, placement_id: row.dataset.plPlacement, action: 'akkoord'}));
        state.message = `Akkoord gegeven voor ${items.length} signalen.`;
        await decide(items);
        return;
      }
      const run = event.target.closest('[data-pl-run]');
      if (run) {
        state.busy = true; run.disabled = true;
        setMessage(run.dataset.plRun === 'bak' ? 'Bezig: de AI zoekt nieuwe patronen in de bak en toetst daarna ieder signaal opnieuw. Dit duurt enkele minuten; u kunt de pagina open laten.' : 'De AI toetst de nieuwe signalen...');
        const started = await api('/api/research/placements/check', {scope: run.dataset.plRun});
        if (started.status === 'busy') { setMessage(started.message); state.busy = false; return; }
        const result = await pollJob(started.job_id);
        state.busy = false;
        const placed = result.placement || result;
        const patterns = result.patterns?.patterns || [];
        state.message = (`Klaar: ${placed.checked || 0} getoetst, ${placed.placed || 0} voorgesteld, ${placed.bin || 0} passen nergens${placed.no_development ? `, ${placed.no_development} horen niet onder een ontwikkeling` : ''}${placed.not_checked ? `, ${placed.not_checked} niet getoetst` : ''}${patterns.length ? `, ${patterns.length} nieuwe ontwikkeling(en)` : ''}. ${result.model_calls || 0} modelaanroepen.${placed.status === 'budget_stop' ? ' Het budget is op.' : ''}${placed.status === 'no_targets' ? ' We volgen nog geen ontwikkeling.' : ''}`);
        if (patterns.length) { state.message += ' De nieuwe voorstellen staan in strook 1.'; if (typeof onderRadarRoute === 'function') onderRadarRoute(); }
        await load();
        return;
      }
    } catch (error) {
      state.busy = false;
      state.message = `Niet gelukt: ${error.message}`;
      render();
    }
  });

  window.placementRoute = () => { load(); };
})();
