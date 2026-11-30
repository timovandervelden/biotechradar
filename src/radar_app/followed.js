/* Ontwikkelingen: de ontwikkelingen die we volgen (baseline), met de signalen eronder.
   Zelfde opbouw als Onder de radar, strook 2 (placement.js), eigen kleur (violet).
   Gebruikt de gedeelde helpers uit radar.js: api, escapeHtml, cleanSignalTitle, signalTitleLink.
   Lezen start geen modelaanroep. Alleen "Stel baseline op uit signalen (AI)" doet dat. */
(() => {
  const $ = id => document.getElementById(id);
  const esc = value => escapeHtml(value);
  const ROLE = {supporting: 'versterkt', contradicting: 'spreekt tegen', nuancing: 'nuanceert'};
  const VERDICT = {ontwikkeling: 'ontwikkeling', onvoldoende_dekking: 'onvoldoende dekking'};
  const MONTHS = ['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec'];
  const dateNl = value => { if (!value) return 'datum onbekend'; const d = new Date(String(value).slice(0, 10) + 'T12:00:00'); return Number.isNaN(d.getTime()) ? 'datum onbekend' : `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`; };
  const whenNl = value => { const d = new Date(value); return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('nl-NL', {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'}); };
  const TABS = [
    ['gevolgd', 'Stappen', null, 'De stappen voor de gekozen ontwikkeling. Alleen signalen met akkoord tellen mee in de toets. Gevolgde ontwikkelingen gaan mee in de briefing.'],
    ['geschiedenis', 'Geschiedenis', null, 'Alle wijzigingen aan ontwikkelingen en hun signalen, nieuwste eerst. Niets wordt overschreven; iedere wijziging is een nieuwe versie.'],
  ];
  // Twee wortels, één gegevensbron: #followed-root op Ontwikkelingen, #radar-maak-root op Onder de radar.
  const ROOTS = '#followed-root, #radar-maak-root, #fd-jev-rondes-root';
  const state = {data: null, tab: null, busy: false, message: '', gekozen: null, beoordeel: null, stappen: new Map(), filter: new Map(), meer: new Map()};
  const MEER = 10;
  const sinceDate = () => { const days = Number($('dev-since')?.value || 30); return new Date(Date.now() - days * 86400000).toISOString().slice(0, 10); };
  const setMessage = text => { state.message = text; document.querySelectorAll('[data-fd-message]').forEach(line => { line.textContent = text; }); };
  const pollJob = jobId => window.wachtOpTaak(api, jobId, ({progress: p = {}}) => { if (p.total) setMessage(`Bezig: stap ${p.done} van ${p.total}...`); });

  const load = async () => {
    const root = $('followed-root') || $('radar-maak-root');
    if (!root) return;
    if (!state.data) root.innerHTML = '<p class="status-line" role="status">Gevolgde ontwikkelingen laden. Dit start geen modelaanroep.</p>';
    try {
      const data = await api(`/api/research/followed-developments?since=${sinceDate()}`);
      state.data = data;
      document.dispatchEvent(new CustomEvent('followed:loaded', {detail: data}));
      if (!state.tab) state.tab = 'gevolgd';
      render();
    } catch (error) { root.innerHTML = `<p class="error">Ontwikkelingen niet geladen: ${esc(error.message)}</p>`; }
  };

  /* ---------------------------------------------------------------- onderdelen */
  const checkChips = check => `<div class="check-chips">${(check?.checks || []).map(c => `<span class="check-chip ${c.passed ? 'ok' : 'no'}">${c.passed ? '✓' : '✕'} ${esc(c.label)} (${esc(Array.isArray(c.value) ? c.value.join(', ') : c.value)})</span>`).join('')}</div>`;
  const statusBadge = status => status === 'akkoord' ? '<span class="badge pl-status-akkoord">akkoord</span>' : '<span class="badge pl-status-voorstel">voorstel</span>';
  const moveOptions = exclude => `<option value="">kies ontwikkeling</option>${state.data.followed.filter(d => d.baseline_id !== exclude).map(d => `<option value="${esc(d.baseline_id)}">${esc(d.title)}${d.demo ? ' (demo)' : ''}</option>`).join('')}`;
  const moveTargets = dev => state.data.followed.some(d => d.baseline_id !== dev.baseline_id);
  // Hetzelfde nieuws uit meer bronnen is één regel (kaart ontdubbelen). Een knop op die regel geldt voor alle bronnen erin.
  const nieuwsfeiten = d => {
    const perId = new Map(d.signals.map(s => [s.signal_card_id, s]));
    return (d.nieuwsfeiten || d.signals.map(s => [s.signal_card_id])).map(ids => ids.map(id => perId.get(id)).filter(Boolean)).filter(leden => leden.length)
      .map(leden => ({...leden[0], leden, ook: leden.slice(1), placement_status: leden.some(s => s.placement_status === 'voorstel') ? 'voorstel' : 'akkoord'}));
  };
  const openCount = d => nieuwsfeiten(d).filter(s => s.placement_status === 'voorstel').length;
  const plural = (n, one, more) => `${n} ${n === 1 ? one : more}`;

  // Iedere stap en iedere ontwikkeling laat zien wat er nog te doen is: todo (violet), check (lichtblauw) of done (blauw).
  const stateChip = ([label, kind]) => `<span class="fd-state ${kind}">${esc(label)}</span>`;
  const definitionState = def => !def ? ['definitie ontbreekt', 'todo'] : def.herkomst === 'mens' ? ['definitie gecontroleerd', 'done'] : ['definitie: AI-voorstel', 'check'];
  const signalsState = d => { const open = openCount(d); return open ? [`${plural(open, 'signaal', 'signalen')} te controleren`, 'todo'] : d.signals.length ? ['signalen gecontroleerd', 'done'] : ['geen signalen', 'todo']; };
  // Een stap van een gevolgde ontwikkeling klapt in (fold): alleen een stap met werk staat standaard open. De keuze van de gebruiker blijft staan.
  const step = (title, status, body, fold) => {
    const head = `<h4>${esc(title)}</h4>${status ? stateChip(status) : ''}`;
    if (!fold) return `<li class="fd-step"><div class="fd-step-head">${head}</div>${body}</li>`;
    const key = `${fold.id}:${fold.key}`;
    const open = state.stappen.has(key) ? state.stappen.get(key) : fold.open;
    return `<li class="fd-step"><details class="fd-stap" data-fd-stap="${esc(key)}" ${open ? 'open' : ''}><summary class="fd-step-head">${head}</summary>${body}</details></li>`;
  };
  // Vaste uitleg staat achter één ⓘ, zodat de stap zelf kort blijft.
  const uitleg = html => `<details class="fd-uitleg"><summary title="Uitleg" aria-label="Uitleg">ⓘ</summary><div class="small muted">${html}</div></details>`;
  // Een actie die een formulier opent: een knop, geen klein uitklaplabel.
  const actionPanel = (label, body, {primary = false, cls = ''} = {}) => `<details class="fd-act ${cls}"><summary class="fd-action${primary ? ' primary' : ''}">${esc(label)}</summary><div class="fd-act-body">${body}</div></details>`;

  const signalActions = (s, dev) => { const alle = (s.leden || []).length > 1 ? ` (${s.leden.length} bronnen)` : ''; return `<div class="pl-actions">
          ${s.placement_status === 'voorstel' ? `<button type="button" class="secondary" data-fd-signal="akkoord">Akkoord${alle}</button>` : ''}
          <button type="button" class="secondary" data-fd-signal="weghalen" title="Haal dit signaal weg bij deze ontwikkeling. Het gaat naar Past nergens. De AI gebruikt het daarna als tegenvoorbeeld.">Hoort er niet bij${alle}</button>
          ${moveTargets(dev) ? `<details class="pl-move"><summary>Verplaats</summary><div class="pl-actions"><select data-fd-target aria-label="Verplaats naar ontwikkeling">${moveOptions(dev.baseline_id)}</select><button type="button" class="secondary" data-fd-signal="verplaats">Verplaats</button></div></details>` : ''}
        </div>`; };
  const signalMeta = s => `${esc(dateNl(s.published_at))} · ${esc(s.publisher || 'bron onbekend')}${(s.ook || []).length ? ` · +${plural(s.ook.length, 'bron', 'bronnen')}` : ''}`;
  const ledenAttr = leden => `data-fd-leden="${esc(JSON.stringify(leden.map(l => [l.signal_card_id, l.placement_id, l.placement_status])))}"`;
  const ookGemeld = s => !(s.ook || []).length ? '' : `<div class="fd-ook"><strong>Ook gemeld door ${plural(s.ook.length, 'bron', 'bronnen')}</strong><ul>${s.ook.map(o => `<li data-fd-bron ${ledenAttr([o])}>
          ${signalTitleLink(o.signal_card_id, o.title, o.url)} <span class="pl-meta">${esc(dateNl(o.published_at))} · ${esc(o.publisher || 'bron onbekend')}${o.placement_status === 'akkoord' ? ' · akkoord' : ''}</span>
          <button type="button" class="link-button" data-fd-signal="weghalen" title="Haal alleen deze bron weg bij deze ontwikkeling.">Hoort er niet bij</button></li>`).join('')}</ul></div>`;
  const signalDetail = (s, dev) => `<div class="pl-meta"><span class="role-chip ${esc(s.role)}">${esc(ROLE[s.role] || 'versterkt')}</span>${s.confidence != null ? ` · zekerheid ${Math.round(s.confidence * 100)}%` : ''}</div>
        ${(s.rationales || [])[0] ? `<p class="small">${esc(s.rationales[0])}</p>` : ''}
        ${s.passage ? `<blockquote class="pl-quote">${esc(s.passage)}</blockquote>` : ''}
        ${ookGemeld(s)}
        ${signalActions(s, dev)}`;
  const signalAttrs = (s, hidden) => `data-fd-card="${esc(s.signal_card_id)}" data-fd-status="${esc(s.placement_status)}" ${ledenAttr(s.leden || [s])}${hidden ? ' hidden' : ''}`;
  // De besluiten voor een regel: één per bron. Akkoord alleen voor bronnen die nog een voorstel zijn.
  const besluiten = (row, base) => JSON.parse(row.dataset.fdLeden || '[]')
    .filter(([, , status]) => base.action !== 'akkoord' || status === 'voorstel')
    .map(([signal_card_id, placement_id]) => ({...base, signal_card_id, placement_id}));
  const signalLead = s => `<div class="fd-row-lead"><input type="checkbox" data-fd-select aria-label="${esc(`Selecteer signaal: ${s.title || 'zonder titel'}`)}">${statusBadge(s.placement_status)}</div>`;
  const signalRow = (s, dev) => `<div class="pl-row fd-signal" ${signalAttrs(s, false)}>
      ${signalLead(s)}
      <div class="pl-main"><div class="pl-title">${signalTitleLink(s.signal_card_id, s.title, s.url)}</div>
        <div class="pl-meta">${signalMeta(s)}</div>
        ${signalDetail(s, dev)}</div></div>`;
  // Eén regel per signaal: titel, datum en bron. Passage, uitleg van Jev en acties staan erachter.
  const signalLine = (s, dev, hidden) => `<div class="pl-row fd-signal fd-regel" ${signalAttrs(s, hidden)}>
      ${signalLead(s)}
      <details class="fd-signal-meer"><summary><span class="pl-title">${esc(cleanSignalTitle(s.title) || 'zonder titel')}</span> <span class="pl-meta">${signalMeta(s)}</span></summary>
        <div class="pl-title small">${signalTitleLink(s.signal_card_id, s.title, s.url)}</div>
        ${signalDetail(s, dev)}</details></div>`;
  const historyList = entries => entries.length ? `<ol class="fd-history">${entries.map(e => `<li><time datetime="${esc(e.at)}">${esc(whenNl(e.at))}</time> <strong>${esc(e.text)}</strong>${e.detail ? ` · <span class="muted">${esc(e.detail)}</span>` : ''}</li>`).join('')}</ol>` : '<p class="small muted">Nog geen wijzigingen.</p>';

  /* ---------------------------------------------------------------- stappen per ontwikkeling */
  // Stap: titel en veranderingszin. Bij een voorstel staan de velden open; bij een gevolgde ontwikkeling achter een knop.
  const titleFields = d => `<label>Titel <input data-fd-title value="${esc(d.title || '')}" maxlength="160"></label>
      <label>Veranderingszin <textarea data-fd-sentence rows="2" maxlength="600">${esc(d.change_sentence || '')}</textarea></label>`;
  const toetsBestaand = t => t ? `<p class="small muted">Getoetst tegen bekende ontwikkelingen: ${esc(t.uitkomst)}.${t.dichtstbij ? ` Lijkt het meest op: ${esc(t.dichtstbij.title)} (kans ${Math.round(t.dichtstbij.kans * 100)}%).` : ''}</p>` : '';
  const proposalTitleStep = p => step('Controleer titel en veranderingszin', null, `
      <p class="small muted">Beschrijft de titel één verandering? Zegt de zin wat er verandert, bij wie en in welke richting?</p>
      <div class="pl-candidate">${titleFields(p)}</div>
      ${p.rationale ? `<p class="small"><strong>Waarom AI dit voorstelt:</strong> ${esc(p.rationale)}</p>` : ''}
      ${toetsBestaand(p.toets_bestaand)}
      ${(p.unknowns || []).length ? `<div class="small"><strong>Onbekend:</strong><ul>${p.unknowns.map(u => `<li>${esc(u)}</li>`).join('')}</ul></div>` : ''}
      <div class="pl-actions"><button type="button" class="secondary" data-fd-edit>Sla titel en veranderingszin op</button></div>`);
  const followedTitleStep = (d, fold) => step('Controleer titel en veranderingszin', null, `
      ${uitleg('Klopt de titel en de veranderingszin nog? Pas ze aan als de ontwikkeling is verschoven.')}
      <div class="fd-acts">${actionPanel('Pas titel of veranderingszin aan', `<div class="pl-candidate">${titleFields(d)}</div>
        <div class="pl-actions"><button type="button" data-fd-edit>Sla op als nieuwe versie</button></div>`)}</div>`, fold);

  // Stap: de definitie uit het codeboek. Hierop deelt de AI nieuwe signalen in. Een medewerker bevestigt of past haar aan.
  // Grenzen (MAX_ANCHORS, MAX_BOUNDARIES) en het opslaan als nieuwe versie: development_codebook.edited_definition.
  const definitionForm = d => {
    const def = d.definitie;
    return `<label>Object <span class="fd-help">Wat verandert er? Het product, de technologie, de grondstof, de markt of de regel. Bijvoorbeeld: zuiveleiwit uit precisiefermentatie.</span>
          <input data-fd-def-object value="${esc(def?.object || '')}" maxlength="160"></label>
        <label>Verandering <span class="fd-help">Welke stap, in welke richting? Bijvoorbeeld: van proeffabriek naar productie op fabrieksschaal.</span>
          <textarea data-fd-def-change rows="2" maxlength="300">${esc(def?.verandering || d.change_sentence || '')}</textarea></label>
        <label>Ankers: waaraan herkent u een passend signaal? <span class="fd-help">Een anker is een concreet feit dat een artikel letterlijk kan melden. Het noemt het object én de stap. Eén anker per regel, hoogstens 5.</span>
          <span class="fd-help">Goed: <em>nieuwe of grotere fabriek voor precisiefermentatie van zuiveleiwit</em>. Te breed: <em>fermentatie</em> of <em>investering</em>. Te smal: <em>de nieuwe fabriek van één bedrijf</em>.</span>
          <textarea data-fd-def-anchors rows="4">${esc((def?.ankers || []).map(a => a.tekst).join('\n'))}</textarea></label>
        <label>Grenzen: wat lijkt erop, maar hoort er niet bij? <span class="fd-help">Gevallen die de AI hier niet mag indelen, ook als ze erop lijken. Eén grens per regel, hoogstens 4. Bijvoorbeeld: <em>alleen een aankondiging, zonder bouw of productie</em>, of een naburige ontwikkeling.</span>
          <textarea data-fd-def-bounds rows="3">${esc((def?.grenzen || []).join('\n'))}</textarea></label>
        <div class="fd-effect small"><strong>Wat gebeurt er als u opslaat?</strong><ul>
          <li>De definitie gaat direct in de database, als nieuwe versie van deze ontwikkeling. De vorige versie blijft bewaard. U ziet de wijziging onder Geschiedenis.</li>
          <li>Er start geen AI. De signalen die er nu onder staan, blijven staan. De AI toetst ze niet opnieuw.</li>
          <li>De nieuwe definitie telt vanaf de volgende toets: bij de dagelijkse inname (nieuwe signalen en signalen in Past nergens), bij "Toets opnieuw en zoek patronen (AI)" op Te beoordelen en bij een nieuwe baseline-ronde.</li>
          <li>De status blijft gelijk. Een voorstel blijft een voorstel tot u op "Valideer en volg" klikt.</li>
          <li>Verplicht: object, verandering en minstens 1 anker. Meer dan 5 ankers of 4 grenzen? Dan bewaren we alleen de eerste 5 ankers en de eerste 4 grenzen.</li></ul></div>
        <div class="pl-actions"><button type="button" data-fd-def-edit>Sla definitie op als nieuwe versie</button></div>`;
  };
  const definitionStep = (d, fold) => {
    const def = d.definitie;
    const view = def ? `<dl class="fd-def">
        <dt>Object</dt><dd>${esc(def.object)}</dd>
        <dt>Verandering</dt><dd>${esc(def.verandering)}</dd>
        <dt>Ankers</dt><dd><ul>${(def.ankers || []).map(a => `<li>${esc(a.id)}: ${esc(a.tekst)}</li>`).join('')}</ul></dd>
        <dt>Grenzen</dt><dd>${(def.grenzen || []).length ? `<ul>${def.grenzen.map(g => `<li>${esc(g)}</li>`).join('')}</ul>` : '<span class="muted">geen</span>'}</dd></dl>`
      : '<p class="intake-warning small">Nog geen definitie. De AI toetst signalen nu alleen op de veranderingszin. Dat is minder precies.</p>';
    const ask = !def ? 'Laat de AI een definitie voorstellen, of vul haar zelf in.'
      : def.herkomst === 'mens' ? 'Een medewerker heeft deze definitie gecontroleerd. Komen er verkeerde signalen bij? Pas haar dan aan.'
      : 'De AI schreef deze definitie. Klopt zij? Klik op "Definitie klopt". Zo niet: pas haar aan.';
    return step('Controleer de definitie', definitionState(def), `
      <p class="small muted">${ask}</p>${uitleg('De AI deelt een signaal alleen bij deze ontwikkeling in als het één anker letterlijk laat zien.')}
      ${view}
      <div class="fd-acts">
        ${def && def.herkomst !== 'mens' ? '<button type="button" data-fd-def-confirm>Definitie klopt</button>' : ''}
        ${!def ? `<button type="button" data-fd-define ${state.busy || !state.data.configured ? 'disabled' : ''}>Laat AI een definitie voorstellen</button>` : ''}
        ${actionPanel(def ? 'Pas definitie aan' : 'Vul definitie zelf in', definitionForm(d), {cls: 'fd-definition'})}
      </div>
      ${!def ? '<p class="small muted">"Laat AI een definitie voorstellen" maakt alle ontbrekende definities in één ronde.</p>' : ''}`, fold);
  };

  // Stap: signalen. Selecteer er meerdere en beoordeel ze in één keer. Shift-klik selecteert een reeks.
  const bulkBar = (d, n = nieuwsfeiten(d).length, gemengd = true) => {
    const open = openCount(d);
    return `<div class="fd-bulk" role="group" aria-label="Geselecteerde signalen beoordelen">
      <div class="fd-bulk-select">
        <label class="fd-check"><input type="checkbox" data-fd-select-all> Alle ${n}</label>
        ${gemengd && open && open < n ? `<button type="button" class="link-button" data-fd-select-open>Alleen de ${open} te controleren</button>` : ''}
        <span class="small muted" data-fd-bulk-count aria-live="polite">Niets geselecteerd. Tip: Shift-klik selecteert een reeks.</span></div>
      <div class="pl-actions">
        <button type="button" data-fd-bulk="akkoord" disabled>Akkoord: hoort erbij</button>
        <button type="button" class="secondary" data-fd-bulk="weghalen" disabled>Hoort er niet bij</button>
        ${moveTargets(d) ? `<select data-fd-bulk-target aria-label="Verplaats de geselecteerde signalen naar">${moveOptions(d.baseline_id)}</select><button type="button" class="secondary" data-fd-bulk="verplaats" disabled>Verplaats</button>` : ''}
      </div></div>`;
  };
  // Bij een gevolgde ontwikkeling (fold) tonen tellers de signalen per status: de nieuwste tien, daarna "Meer tonen".
  const signalFilter = d => state.filter.get(d.baseline_id) || (openCount(d) ? 'voorstel' : 'akkoord');
  const signalTellers = (d, filter) => {
    const weg = (d.history || []).filter(e => e.text === 'Signaal weggehaald').length;
    const knop = (status, label, n) => `<button type="button" class="secondary fd-teller" data-fd-filter="${status}" aria-pressed="${filter === status}">${esc(label)} <strong>${n}</strong></button>`;
    return `<div class="fd-tellers" role="group" aria-label="Signalen per status">${knop('voorstel', 'te controleren', openCount(d))}${knop('akkoord', 'akkoord', nieuwsfeiten(d).length - openCount(d))}
      ${weg ? `<span class="small muted">${plural(weg, 'signaal', 'signalen')} weggehaald, zie Geschiedenis</span>` : ''}</div>`;
  };
  const signalLijst = (d, signals) => {
    const filter = signalFilter(d), limiet = state.meer.get(d.baseline_id) || MEER;
    const zichtbaar = signals.filter(s => s.placement_status === filter);
    const rest = zichtbaar.length - limiet;
    const rows = signals.map(s => signalLine(s, d, s.placement_status !== filter || zichtbaar.indexOf(s) >= limiet)).join('');
    return `${signalTellers(d, filter)}${zichtbaar.length ? bulkBar(d, Math.min(zichtbaar.length, limiet), false) : ''}${rows}
      ${!zichtbaar.length ? '<p class="small muted">Geen signalen met deze status.</p>' : ''}
      ${rest > 0 ? `<div class="pl-bar"><button type="button" class="secondary small-button" data-fd-meer>Meer tonen (nog ${rest})</button></div>` : ''}`;
  };
  const signalsStep = (d, proposal, fold) => {
    const signals = nieuwsfeiten(d).sort((a, b) => String(b.published_at).localeCompare(String(a.published_at)));
    const check = d.requirement_check || {};
    const intro = proposal
      ? 'Hoort ieder signaal bij deze ontwikkeling? Selecteer er meerdere en beoordeel ze in één keer. Bij valideren krijgen de signalen die er dan nog onder staan akkoord.'
      : 'Nieuwe signalen komen hier als voorstel bij. Selecteer er meerdere en beoordeel ze in één keer. Alleen signalen met akkoord tellen mee in de toets. Klik op een signaal voor de passage en de acties.';
    const lijst = !signals.length ? '<p class="small muted">Nog geen signalen. Nieuwe signalen verschijnen eerst op Onder de radar.</p>'
      : fold ? signalLijst(d, signals) : bulkBar(d) + signals.map(s => signalRow(s, d)).join('');
    return step('Controleer de signalen', signalsState(d), `${uitleg(intro)}
      ${proposal ? '' : `<p class="small"><strong>Toets over signalen met akkoord:</strong> ${esc(VERDICT[check.verdict] || '')}. ${esc(check.reason || '')}</p>${checkChips(check)}`}
      ${lijst}`, fold);
  };

  // Stap: opgaven, kern en knelpunt (B3). Code kiest kandidaat-opgaven uit de triage, Jev toetst ze, een mens beslist.
  const option = (items, chosen, empty) => (empty ? `<option value="">${esc(empty)}</option>` : '') +
    items.map(i => `<option value="${esc(i.id)}" ${i.id === chosen ? 'selected' : ''}>${esc(i.id)} · ${esc(i.naam)}</option>`).join('');
  const RICHTING_CHIP = {versterkt: 'supporting', remt: 'contradicting', gemengd: 'nuancing', onbekend: 'not_related'};
  const richtingOpties = chosen => (state.data.kaart.richtingen || []).map(r => `<option value="${esc(r.id)}" ${r.id === chosen ? 'selected' : ''}>${esc(r.id)}</option>`).join('');
  // De fase op de X-curve voor deze opgave. Een voorstel komt uit de fasen die Jev per signaal koos; "Klopt" bevestigt de gekozen fase.
  const faseOpties = chosen => {
    const fasen = state.data.kaart.fasen || {opbouw: [], afbouw: []};
    return `<option value="">geen fase</option>${['opbouw', 'afbouw'].flatMap(kant => fasen[kant].map(f => `<option value="${esc(f)}" ${f === chosen ? 'selected' : ''}>${esc(kant)}: ${esc(f)}</option>`)).join('')}`;
  };
  const plekRegel = o => {
    const p = o.plek, eerder = o.plek_eerder?.fase;
    if (!p) return '';
    const stemmen = Object.entries(p.basis?.stemmen || {}).sort((a, b) => b[1] - a[1]).map(([f, n]) => `${n} ${esc(f)}`).join(', ');
    const nu = p.fase ? `Fase ${esc(p.fase)} (${esc(p.kant)})` : 'Nog geen fase';
    const herkomst = p.herkomst === 'mens' ? 'bevestigd door medewerker' : stemmen ? `voorstel uit ${esc(p.basis.signalen)} signalen, ${esc(p.basis.bronnen)} bronnen: ${stemmen}` : 'geen signalen met een fase';
    return `<span class="small muted fd-plek">${nu} · ${herkomst}${eerder && eerder !== p.fase ? ` · 3 maanden geleden ${esc(eerder)}` : ''}</span>`;
  };
  const opgaveRij = (o, i) => `<li data-fd-opgave="${esc(o.deelopgave)}">
      <strong>${esc(o.naam || o.deelopgave)}</strong>${i === 0 ? ' <span class="badge blue">hoofdopgave</span>' : ''}
      <span class="role-chip ${RICHTING_CHIP[o.richting] || 'not_related'}">${esc(o.richting || 'onbekend')}</span>
      <span class="small muted">${o.herkomst === 'mens' ? 'bevestigd door medewerker' : `voorstel van Jev${o.kans != null ? `, kans ${Math.round(o.kans * 100)}%` : ''}`}${o.signalen ? ` · ${plural(o.signalen, 'signaal', 'signalen')} in de triage` : ''}</span>
      ${plekRegel(o)}
      <div class="pl-actions"><select data-fd-opgave-richting aria-label="Richting voor ${esc(o.naam || o.deelopgave)}">${richtingOpties(o.richting)}</select>
        <select data-fd-opgave-fase aria-label="Fase voor ${esc(o.naam || o.deelopgave)}">${faseOpties(o.plek?.fase)}</select>
        <button type="button" class="small-button" data-fd-opgave-ja>${o.herkomst === 'mens' && o.plek?.herkomst === 'mens' ? 'Bewaar' : 'Klopt'}</button>
        <button type="button" class="small-button secondary" data-fd-opgave-nee>Raakt niet</button></div></li>`;
  const opgavenBlok = d => {
    const kaart = state.data.kaart;
    const opgaven = d.opgaven || [];
    const gekozen = new Set(opgaven.map(o => o.deelopgave));
    const jev = d.opgaven_jev;
    const afgewezen = (d.opgaven_afgewezen || []).map(id => kaart.deelopgaven.find(x => x.id === id)?.naam || id);
    return `<div class="fd-opgaven">
      ${uitleg('Welke deelopgaven raakt deze ontwikkeling? Iedere opgavemanager ziet haar onder zijn of haar deelopgaven. De hoofdopgave bepaalt alleen de volgorde.')}
      ${opgaven.length ? `<ul class="small">${opgaven.map(opgaveRij).join('')}</ul>` : '<p class="small muted">Nog geen opgaven.</p>'}
      ${afgewezen.length ? `<p class="small muted">Raakt niet, volgens een medewerker: ${esc(afgewezen.join(', '))}. Jev vraagt hier niet opnieuw naar.</p>` : ''}
      <p class="small muted">${jev ? `Jev toetste ${plural(Object.keys(jev.kandidaten || {}).length, 'kandidaat', 'kandidaten')} uit de triage op ${esc(dateNl(jev.bepaald_op))}, bij ${plural(jev.signalen || 0, 'signaal', 'signalen')}. Geraakt vanaf kans ${Math.round((jev.drempel || 0) * 100)}%.` : 'Jev heeft de opgaven nog niet getoetst.'}</p>
      <div class="fd-acts">
        <button type="button" class="secondary" data-fd-opgaven-jev ${state.busy || !state.data.jev_configured ? 'disabled title="Jev is niet ingesteld."' : ''}>Toets opgaven (Jev)</button>
        ${actionPanel('Voeg opgave toe', `
          <label>Deelopgave <select data-fd-opgave-nieuw>${option(kaart.deelopgaven.filter(x => !gekozen.has(x.id)), null, 'Kies een deelopgave')}</select></label>
          <label>Richting <select data-fd-opgave-nieuw-richting>${richtingOpties('onbekend')}</select></label>
          <div class="pl-actions"><button type="button" data-fd-opgave-voeg>Voeg toe als nieuwe versie</button></div>`)}
      </div></div>`;
  };
  // Stap: de innovatie, het anker van de ontwikkeling. Het voorstel komt uit de signalen; bevestigd ligt het vast (kaart.js tekent de stap).
  const innovatieStep = (d, fold) => {
    const W = state.data.kaart.ontwikkelkaart.werk.innovatie;
    const status = d.innovatie ? [W.status.bevestigd, 'done'] : d.innovatie_voorstel ? [W.status.voorstel, 'check'] : [W.status.leeg, 'todo'];
    const body = typeof devInnovatie === 'function' ? devInnovatie(d.baseline_id) : '';
    return step(W.kop, status, `${uitleg(esc(W.uitleg))}${body}`, fold && {...fold, open: !d.innovatie});
  };
  // De innovatie in de kern: de hoofdinnovatie van de mens, anders die van het voorstel uit de signalen.
  const kernInnovatie = d => {
    const WK = state.data.kaart.ontwikkelkaart.werk.kern, naam = id => (state.data.kaart.innovaties || []).find(i => i.id === id)?.naam || id;
    if (d.innovatie) return d.innovatie.ids.length ? naam(d.innovatie.ids[0]) : WK.innovatie_geen;
    return d.innovatie_voorstel ? `${naam(d.innovatie_voorstel.ids[0])} (${state.data.kaart.ontwikkelkaart.herkomst_labels.voorstel})` : WK.innovatie_leeg;
  };
  const kernStep = (d, fold) => {
    const kaart = state.data.kaart, WK = kaart.ontwikkelkaart.werk.kern;
    const kern = d.kern, voorstel = d.kern_voorstel, vul = kern || voorstel || {};
    const bevestigd = !!kern && kern.herkomst === 'mens';
    const status = bevestigd ? ['kern bevestigd', 'done'] : kern ? [`kern: voorstel van Jev${kern.kans != null ? ` (${Math.round(kern.kans * 100)}%)` : ''}`, 'check'] : voorstel ? ['kern: voorstel uit de triage', 'check'] : ['kern ontbreekt', 'todo'];
    const view = kern ? `<p class="small"><strong>Deelopgave:</strong> ${esc(kern.deelopgave_naam || kern.deelopgave)} · <strong>Pad:</strong> ${esc(kern.pad_naam || 'nog geen')} · <strong>${esc(WK.innovatie)}:</strong> ${esc(kernInnovatie(d))}${bevestigd ? '' : ` · <span class="muted">voorstel van Jev${kern.kans != null ? `, kans ${Math.round(kern.kans * 100)}%` : ''}; nog niet bevestigd</span>`}</p>`
      : voorstel ? `<p class="small">Voorstel uit de triage van ${voorstel.basis?.signalen ?? 0} signalen: ${esc(voorstel.deelopgave_naam || voorstel.deelopgave)}${voorstel.pad_naam ? ` · ${esc(voorstel.pad_naam)}` : ''}.</p>`
      : '<p class="small muted">Nog geen kern.</p>';
    const kp = d.knelpunt;
    const knelView = kp ? `<p class="small"><strong>Knelpunt:</strong> ${kp.id ? `<span class="badge">${esc(kp.id)}</span> ` : ''}${esc(kp.naam)}${kp.toelichting ? ` · <span class="muted">${esc(kp.toelichting)}</span>` : ''}
        <button type="button" class="small-button secondary" data-fd-knel-remove>Haal weg</button></p>`
      : '<p class="small muted">Geen knelpunt gekoppeld.</p>';
    return step('Bevestig opgaven, kern en knelpunt', status, `${opgavenBlok(d)}<div class="fd-kern">
      ${uitleg(esc(WK.uitleg))}
      ${view}${knelView}
      <div class="fd-acts">
        ${actionPanel(bevestigd ? 'Pas kern aan' : 'Bevestig kern', `
          <label>Deelopgave (verandertheorie) <select data-fd-kern-deel>${option(kaart.deelopgaven, vul.deelopgave, 'Kies een deelopgave')}</select></label>
          <label>Pad <select data-fd-kern-pad>${option(kaart.paden, vul.pad, 'Nog geen pad')}</select></label>
          <div class="pl-actions"><button type="button" data-fd-kern-save>${bevestigd ? 'Sla kern op als nieuwe versie' : 'Bevestig kern als nieuwe versie'}</button></div>`, {primary: !bevestigd})}
        ${actionPanel(kp ? 'Vervang knelpunt' : 'Koppel knelpunt', `
          <label>Uit de knelpuntenkaart <select data-fd-knel-id>${option(kaart.knelpunten, kp?.id, 'Eigen knelpunt (vul de naam in)')}</select></label>
          <label>Eigen naam, alleen zonder keuze hierboven <input data-fd-knel-naam value="${esc(kp && !kp.id ? kp.naam : '')}" maxlength="200"></label>
          <label>Toelichting (optioneel) <input data-fd-knel-toelichting value="${esc(kp?.toelichting || '')}" maxlength="400"></label>
          <div class="pl-actions"><button type="button" data-fd-knel-save>Koppel knelpunt</button></div>`)}
      </div></div>`, fold && {...fold, open: !bevestigd || (d.opgaven || []).some(o => o.herkomst !== 'mens')});
  };

  /* ---------------------------------------------------------------- werk aan de gekozen ontwikkeling */
  // De inhoud staat erboven in het dossier (kaart.js). Hier alleen wat er nog te doen is en de stappen.
  const devCard = d => {
    const check = d.requirement_check || {};
    const todo = openCount(d);
    const fold = key => ({id: d.baseline_id, key, open: false});
    const jev = typeof devJevVragen === 'function' ? devJevVragen(d.baseline_id) : '';
    const beheer = typeof devBeheer === 'function' ? devBeheer(d.baseline_id) : '';
    const steps = d.demo ? [signalsStep(d, false)]
      : [followedTitleStep(d, fold('titel')), definitionStep(d, fold('definitie')), signalsStep(d, false, fold('signalen')), innovatieStep(d, fold('innovatie')), kernStep(d, fold('kern')),
        ...(beheer ? [step('Beschrijving en score per bak', null, beheer, fold('beheer'))] : []),
        ...(jev ? [step('Wat Jev toetst', null, jev, fold('jev'))] : [])];
    return `<section class="pl-group fd-dev" data-fd-dev="${esc(d.baseline_id)}">
      <p class="fd-sum-meta">${d.demo ? ' <span class="badge">demo, op trefwoord</span>' : ''}
        <span class="verdict ${esc(check.verdict || '')}" title="Toets over de signalen met akkoord">toets: ${esc(VERDICT[check.verdict] || 'niet getoetst')}</span>
        ${d.demo ? '' : stateChip(definitionState(d.definitie))}
        ${todo ? stateChip([`${plural(todo, 'signaal', 'signalen')} te controleren`, 'todo']) : ''}
        ${d.period?.new_since ? `<span class="badge">+${d.period.new_since} nieuw</span>` : ''}
        <span class="small muted">${d.counts.akkoord} met akkoord${check.first_published ? ` · ${esc(dateNl(check.first_published))} – ${esc(dateNl(check.last_published))}` : ''}</span></p>
      <ol class="fd-steps">${steps.join('')}</ol>
      <details class="pl-move"><summary>Geschiedenis (${d.history.length})</summary>${historyList(d.history)}</details>
      <div class="pl-bar"><span class="small muted">Versie ${esc(d.version_number)} · laatst gewijzigd ${esc(whenNl(d.updated_at))}</span>
        <button type="button" class="small-button secondary" data-fd-retire>Stop met volgen</button></div>
    </section>`;
  };

  const renderFollowed = d => {
    const demo = d.counts.demo;
    const warn = demo ? `<p class="intake-warning">${demo} van de ${d.counts.followed} gevolgde ontwikkelingen ${demo === 1 ? 'is een demo-ontwikkeling' : 'zijn demo-ontwikkelingen'}: op trefwoord gevormd, niet uit signalen. Stel een baseline op uit signalen en trek de demo's daarna in. <button type="button" class="small-button" data-fd-route="beoordelen">Naar Onder de radar</button></p>` : '';
    if (!d.followed.length) return `<p class="muted">We volgen nog geen ontwikkelingen. Laat AI ontwikkelingen voorstellen op Onder de radar en valideer ze daar.</p><div class="pl-bar"><button type="button" data-fd-route="beoordelen">Naar Onder de radar</button></div>`;
    const gekozen = d.followed.find(f => f.baseline_id === state.gekozen);
    return warn + (gekozen ? devCard(gekozen) : '<p class="small muted">Kies een ontwikkeling in de lijst.</p>');
  };

  /* Onder de radar, strook 1. Wachtrij: één regel per voorstel met statuschips uit de backend (stappen).
     Beoordelingsscherm: de vijf stappen, met de kernstap vóór de signalen en "Voeg samen met bekende". */
  const HERKOMST = {baseline: 'baseline over de hele periode', patroon: 'patroon in de bak', mens: 'door medewerker'};
  const deelVan = p => p.kern?.deelopgave_naam || p.kern_voorstel?.deelopgave_naam || null;
  const bronnenVan = p => new Set(p.signals.map(s => s.publisher).filter(Boolean)).size;
  // De hoofdinnovatie van het voorstel uit de poort van zijn signalen, met haar type; dezelfde als op de ontwikkelkaart.
  const innovatieVan = p => {
    const K = state.data.kaart, id = (p.innovatie || p.innovatie_voorstel)?.ids[0];
    const i = K.innovaties.find(x => x.id === id);
    return i ? `<span data-fd-innovatie>${esc(`${K.ontwikkelkaart.werk.kern.innovatie}: ${i.naam} (${K.innovatietypen.find(t => t.id === i.type).naam})`)}</span>` : '';
  };
  const wachtrijRij = p => `<li data-fd-dev="${esc(p.baseline_id)}">
      <div><div class="fd-wr-titel">${esc(p.title)}</div><p class="fd-wr-zin">${esc(p.change_sentence || '')}</p>
        <div class="fd-wr-meta"><span>${esc(deelVan(p) || 'deelopgave onbekend')}</span>${innovatieVan(p)}<span>herkomst: ${esc(HERKOMST[p.herkomst] || p.herkomst)}</span>
          <span>${plural(p.signals.length, 'signaal', 'signalen')} uit ${plural(bronnenVan(p), 'bron', 'bronnen')}</span>
          ${(p.stappen || []).map(s => stateChip([s.label, s.status])).join('')}${p.blocked_reason ? stateChip(['te weinig signalen', 'todo']) : ''}</div></div>
      <div><button type="button" data-fd-beoordeel="${esc(p.baseline_id)}">Beoordeel</button></div></li>`;
  const mergeOptions = () => state.data.followed.filter(d => !d.demo).map(d => `<option value="${esc(d.baseline_id)}">${esc(d.title)}</option>`).join('');
  /* Bovenaan het beoordelingsscherm: hoe ver het voorstel is, en dezelfde knop als in de laatste stap. */
  const klaar = p => {
    if (p.blocked_reason) return `<div class="fd-klaar todo"><p class="small">${esc(p.blocked_reason)} Wijs af of voeg samen, in de laatste stap.</p></div>`;
    const open = openCount(p);
    return `<div class="fd-klaar ${open ? '' : 'klaar'}"><p class="small">${open ? `Genoeg signalen om te volgen. <strong>${plural(open, 'signaal', 'signalen')}</strong> nog te controleren; dat mag ook na het volgen.` : '<strong>Klaar om te volgen.</strong> Alle signalen hebben akkoord.'}</p>
      <button type="button" data-fd-validate>✓ Valideer en volg</button></div>`;
  };
  const beoordelingsscherm = p => {
    const decide = step('Valideer of wijs af', p.blocked_reason ? ['te weinig signalen', 'todo'] : null, `
      <p class="small muted">Kloppen titel, definitie, kern en signalen? Valideer: dan volgen we deze ontwikkeling en opent zij als dossier op Ontwikkelingen. Is het geen echte ontwikkeling? Wijs af: de signalen gaan terug naar Past nergens. Is het al een bekende ontwikkeling? Voeg samen: de signalen gaan als voorstel onder die ontwikkeling.</p>
      ${p.blocked_reason ? `<p class="intake-warning small">${esc(p.blocked_reason)} Wijs dit voorstel af of voeg het samen met een bekende ontwikkeling.</p>` : ''}
      <div class="pl-actions"><button type="button" data-fd-validate ${p.blocked_reason ? `disabled title="${esc(p.blocked_reason)}"` : ''}>✓ Valideer en volg</button>
        <button type="button" class="secondary" data-fd-retire>Wijs af</button>
        ${mergeOptions() ? `<details class="pl-move"><summary>Voeg samen met bekende</summary><div class="pl-actions"><select data-fd-merge-target aria-label="Bekende ontwikkeling"><option value="">kies ontwikkeling</option>${mergeOptions()}</select><button type="button" class="secondary" data-fd-merge>Voeg samen</button></div></details>` : ''}</div>`);
    return `<div class="fd-beoordeel-kop"><button type="button" class="secondary small-button" data-fd-terug>‹ Terug naar de wachtrij</button><h3>${esc(p.title)}</h3>
        <span class="small muted">${esc(HERKOMST[p.herkomst] || p.herkomst)} · ${plural(p.signals.length, 'signaal', 'signalen')} uit ${plural(bronnenVan(p), 'bron', 'bronnen')} · drempel ${p.drempel?.signalen ?? 4} uit ${p.drempel?.bronnen ?? 2}</span></div>
      <section class="pl-group fd-dev fd-proposal" data-fd-dev="${esc(p.baseline_id)}">
      ${klaar(p)}
      <ol class="fd-steps">${proposalTitleStep(p)}${definitionStep(p)}${kernStep(p)}${signalsStep(p, true)}${decide}</ol>
    </section>`;
  };

  const renderMaak = d => {
    const proposals = d.proposals;
    const ready = proposals.filter(p => !p.blocked_reason).length;
    const todo = proposals.reduce((n, p) => n + openCount(p), 0);
    const open = state.beoordeel ? proposals.find(p => p.baseline_id === state.beoordeel) : null;
    if (open) document.body.dataset.odrScherm = '1'; else delete document.body.dataset.odrScherm;
    return `<div class="pl-bar"><span class="small muted" id="fd-message" data-fd-message role="status">${esc(state.message)}</span></div>
    ${open ? beoordelingsscherm(open) : ''}
    <div class="fd-maak-bar">
      <button type="button" data-fd-propose ${state.busy || !d.configured ? 'disabled' : ''}>Stel ontwikkelingen voor uit signalen (AI)</button>
      ${d.counts.demo ? `<button type="button" class="secondary" data-fd-retire-demo>Trek ${d.counts.demo} demo-ontwikkelingen in</button>` : ''}
      <span class="small muted">${proposals.length ? `<strong>${proposals.length}</strong> voorstellen · <strong>${ready}</strong> met genoeg signalen · <strong>${todo}</strong> signalen te controleren` : 'Geen voorstellen die wachten.'}</span></div>
    ${proposals.length ? `<ol class="fd-wachtrij">${proposals.map(wachtrijRij).join('')}</ol>` : ''}
    <section class="fd-guide" aria-labelledby="fd-guide-title">
      <h3 id="fd-guide-title">Zo beoordeelt u een voorstel</h3>
      <ol class="fd-guide-steps">
        <li>Klik op "Beoordeel" bij een voorstel in de wachtrij.</li>
        <li>Controleer de titel en de veranderingszin.</li>
        <li>Controleer de definitie. Klik op "Definitie klopt", of pas haar aan.</li>
        <li>Bevestig de opgaven en hun richting, en de kern: hoofdopgave, pad en innovatie. Koppel zo nodig een knelpunt.</li>
        <li>Controleer de signalen. Selecteer er meerdere en kies in één keer "Akkoord: hoort erbij" of "Hoort er niet bij".</li>
        <li>Klik op "Valideer en volg", wijs het voorstel af, of voeg het samen met een bekende ontwikkeling.</li></ol>
      <div class="fd-guide-more">
        <details class="pl-move"><summary>Hoe stelt AI de baseline op?</summary><ul class="small">
          <li>AI leest alle relevante signalen die nog niet onder een gevolgde of voorgestelde ontwikkeling staan, van de hele periode in één keer. Zo vindt AI verbanden over de maanden heen. Past dat niet binnen de invoergrens, dan leest AI in groepen en voegt de definities daarna samen.</li>
          <li>AI schrijft eerst definities: object, verandering, ankers en grenzen. Daarna deelt AI ieder signaal in op die ankers, met een letterlijke bronpassage. Een signaal zonder concrete stap, of een knelpunt, hoort niet onder een ontwikkeling.</li>
          <li>AI stelt per ronde hoogstens 20 ontwikkelingen voor. Dat is een plafond, geen doel.</li>
          <li>Iedere ontwikkeling vraagt minstens 4 meldingen uit 2 verschillende bronnen. Signalen over hetzelfde bericht tellen als één.</li>
          <li>U controleert de definitie en de signalen, past zo nodig aan en valideert. Pas dan volgen we de ontwikkeling.</li></ul></details>
        <details class="pl-move"><summary>Waarom minder dan 20 voorstellen?</summary><ul class="small">
          <li>AI schrijft alleen een definitie als minstens 2 signalen uit 2 bronnen dezelfde verandering laten zien. AI mag minder dan 20 definities geven. Het modelprofiel bepaalt ook hoeveel definities in één antwoord passen.</li>
          <li>Daarna toetst AI ieder signaal apart. Een signaal hoort bij hoogstens één ontwikkeling.</li>
          <li>Een definitie die na die toets minder dan 4 meldingen uit 2 bronnen heeft, vervalt. Haar signalen gaan naar Past nergens.</li>
          <li>Signalen die al onder een gevolgde of voorgestelde ontwikkeling staan, doen niet mee.</li>
          <li>Na een ronde ziet u hoeveel definities AI toetste en hoeveel er afvielen.</li></ul></details>
        <details class="pl-move"><summary>Wat gebeurt er als u opnieuw op de knop klikt?</summary><ul class="small">
          <li>Bestaande voorstellen en gevolgde ontwikkelingen blijven staan. AI verwijdert en overschrijft niets.</li>
          <li>AI leest alleen signalen die nog nergens onder staan: nieuwe relevante signalen en signalen in Past nergens. Signalen met de status niet relevant of geen ontwikkeling doen niet mee.</li>
          <li>AI toetst die signalen eerst aan de bestaande ontwikkelingen. Een passend signaal komt als voorstel onder die ontwikkeling.</li>
          <li>AI zoekt ook nieuwe ontwikkelingen. Die komen erbij als nieuw voorstel, hoogstens 20 per ronde. AI krijgt de bestaande ontwikkelingen mee en mag die niet herhalen. Controleer toch op dubbelen.</li>
          <li>Iedere ronde kost modelaanroepen en budget. Klik opnieuw als er nieuwe signalen zijn, of nadat u voorstellen hebt afgewezen.</li></ul></details>
      </div></section>`;
  };

  const renderHistory = d => d.history.length ? `<ol class="fd-history fd-history-all">${d.history.map(e => `<li><time datetime="${esc(e.at)}">${esc(whenNl(e.at))}</time> <strong>${esc(e.title || '')}</strong> · ${esc(e.text)}${e.detail ? ` · <span class="muted">${esc(e.detail)}</span>` : ''}</li>`).join('')}</ol>` : '<p class="muted">Nog geen wijzigingen.</p>';

  /* Beheer: de Jev-rondes over alle gevolgde ontwikkelingen. Eén regel per ronde: wat er te doen is en de knop. */
  const jevRondes = d => {
    const uit = state.busy || !d.jev_configured ? `disabled${d.jev_configured ? '' : ' title="Jev is niet ingesteld."'}` : '';
    const ronde = (n, wat, attr, knop, uitlegTekst) => `<li><p class="small">${n ? `<strong>${plural(n, 'ontwikkeling wacht', 'ontwikkelingen wachten')}</strong> op ${wat}.` : `Geen ontwikkeling wacht op ${wat}.`}</p>
      <div class="pl-actions"><button type="button" class="small-button ${n ? '' : 'secondary'}" ${attr} ${uit}>${knop}</button>${uitleg(uitlegTekst)}</div></li>`;
    const ai = state.busy || !d.configured ? `disabled${d.configured ? '' : ' title="Het taalmodel is niet ingesteld."'}` : '';
    const n = d.counts.teksten_te_schrijven || 0;
    return `${d.jev_configured ? '' : '<p class="intake-warning small">Jev is niet ingesteld; de Jev-rondes staan uit.</p>'}<ol class="fd-rondes">
      <li><p class="small">${n ? `<strong>${plural(n, 'ontwikkeling wacht', 'ontwikkelingen wachten')}</strong> op een beschrijving van de AI.` : 'Geen ontwikkeling wacht op een beschrijving van de AI.'}</p>
        <div class="pl-actions"><button type="button" class="small-button ${n ? '' : 'secondary'}" data-fd-teksten-alle ${ai}>Schrijf beschrijving en duiding (AI)</button>${uitleg('De AI schrijft dit ook zelf: na Valideer en volg, en in de dagelijkse run als er 5 of meer nieuwe signalen met akkoord zijn. Een tekst van een medewerker blijft staan. Ontwikkelingen zonder duiding krijgen er ook een.')}</div></li>
      ${ronde(d.counts.opgaven_te_toetsen || 0, 'de toets van de opgaven', 'data-fd-opgaven-alle', 'Bepaal opgaven (Jev)', 'Jev stelt per ontwikkeling de opgaven en hun richting voor. Jev toetst ontwikkelingen die nog niet zijn getoetst, of waar veel signalen bijkwamen. U bevestigt bij Ontwikkelingen, in de stap Opgaven.')}
      ${ronde(d.counts.beleid_te_toetsen || 0, 'de toets van het beleid', 'data-fd-beleid-alle', 'Toets beleid (Jev)', 'Jev legt de ontwikkeling naast de kernpunten uit de beleidsankers: in lijn, spanning of raakt niet. Het oordeel is een voorstel en staat in het Briefing-lab.')}
      ${ronde(d.counts.briefing_te_vragen || 0, 'de vragen voor de briefing', 'data-fd-briefing-alle', 'Bereid briefing voor (Jev)', 'Jev kiest per ontwikkeling de bewijspunten, wat nodig is, welke regeling past en wat nieuw is. Het Briefing-lab gebruikt de antwoorden.')}
    </ol><p class="small muted" data-fd-message role="status">${esc(state.message)}</p>`;
  };

  const render = () => {
    const d = state.data;
    if (!d) return;
    const count = key => (key ? d.counts[key] ?? 0 : null);
    const tab = state.tab || 'gevolgd';
    const top = `${Math.round(document.querySelector('.app-header')?.getBoundingClientRect().height || 0)}px`;
    const maak = $('radar-maak-root');
    if (maak) {
      maak.innerHTML = `${d.configured ? '' : '<p class="intake-warning">Het taalmodel is niet ingesteld. Beoordelen en valideren werkt; ontwikkelingen laten voorstellen niet.</p>'}${renderMaak(d)}`;
      maak.style.setProperty('--fd-top', top);
      const tel = document.querySelector('[data-odr-tel="1"]');
      if (tel) tel.textContent = d.proposals.length ? `${plural(d.proposals.length, 'voorstel wacht', 'voorstellen wachten')} op u` : 'geen voorstellen';
      const strook = maak.closest('details[data-odr-strook="1"]');
      if (strook && state.beoordeel) strook.open = true;
    }
    const rondes = $('fd-jev-rondes-root');
    if (rondes) rondes.innerHTML = jevRondes(d);
    const root = $('followed-root');
    if (!root) return;
    root.innerHTML = `
      ${d.configured ? '' : '<p class="intake-warning">Het taalmodel is niet ingesteld. Bekijken en bevestigen werkt; definities laten maken niet.</p>'}
      ${d.counts.opgaven_te_toetsen || d.counts.beleid_te_toetsen || d.counts.briefing_te_vragen || d.counts.teksten_te_schrijven ? `<p class="small muted">Rondes voor beschrijving, opgaven, beleid en briefing staan in <button type="button" class="link-button" data-fd-route="admin">Beheer</button>.</p>` : ''}
      ${d.counts.without_definition ? `<p class="intake-warning small">${d.counts.without_definition} ${d.counts.without_definition === 1 ? 'ontwikkeling heeft' : 'ontwikkelingen hebben'} nog geen definitie. De AI deelt daar alleen in op de veranderingszin. <button type="button" class="small-button" data-fd-define ${state.busy || !d.configured ? 'disabled' : ''}>Maak ontbrekende definities (AI)</button></p>` : ''}
      <div class="pl-bar"><span class="small muted" id="fd-message-gevolgd" data-fd-message role="status">${esc(state.message)}</span></div>
      <div class="dev-tabs" role="tablist" aria-label="Onderdelen van Ontwikkelingen">${TABS.map(([id, label, key]) => `<button type="button" role="tab" class="dev-tab ${tab === id ? 'active' : ''}" aria-selected="${tab === id}" data-fd-tab="${id}">${esc(label)}${key ? ` (${count(key)})` : ''}</button>`).join('')}</div>
      <div role="tabpanel">${tab === 'geschiedenis' ? renderHistory(d) : renderFollowed(d)}</div>`;
    // De balk voor geselecteerde signalen blijft onder de vaste kop staan tijdens het scrollen.
    root.style.setProperty('--fd-top', top);
  };

  /* ---------------------------------------------------------------- selecteren */
  // Alleen de zichtbare signalen tellen mee: een ander filter of "Meer tonen" verbergt de rest.
  const ZICHTBAAR = '[data-fd-card]:not([hidden]) [data-fd-select]';
  const lastChecked = new Map();
  const updateBulk = card => {
    const boxes = [...card.querySelectorAll(ZICHTBAAR)];
    const chosen = boxes.filter(b => b.checked).length;
    const all = card.querySelector('[data-fd-select-all]');
    if (all) { all.checked = chosen > 0 && chosen === boxes.length; all.indeterminate = chosen > 0 && chosen < boxes.length; }
    const line = card.querySelector('[data-fd-bulk-count]');
    if (line) line.textContent = chosen ? `${plural(chosen, 'signaal', 'signalen')} geselecteerd.` : 'Niets geselecteerd. Tip: Shift-klik selecteert een reeks.';
    card.querySelectorAll('[data-fd-bulk]').forEach(button => { button.disabled = !chosen; });
  };
  document.addEventListener('click', event => {
    const box = event.target.closest?.('#followed-root [data-fd-select], #radar-maak-root [data-fd-select]');
    if (!box) return;
    const card = box.closest('[data-fd-dev]');
    const boxes = [...card.querySelectorAll(ZICHTBAAR)];
    const previous = lastChecked.get(card.dataset.fdDev);
    if (event.shiftKey && previous && boxes.includes(previous)) {
      const [from, to] = [boxes.indexOf(previous), boxes.indexOf(box)].sort((a, b) => a - b);
      boxes.slice(from, to + 1).forEach(b => { b.checked = box.checked; });
    }
    lastChecked.set(card.dataset.fdDev, box);
    updateBulk(card);
  });
  document.addEventListener('change', event => {
    const all = event.target.closest?.('#followed-root [data-fd-select-all], #radar-maak-root [data-fd-select-all]');
    if (!all) return;
    const card = all.closest('[data-fd-dev]');
    card.querySelectorAll(ZICHTBAAR).forEach(b => { b.checked = all.checked; });
    updateBulk(card);
  });

  /* ---------------------------------------------------------------- acties */
  const devId = el => el.closest('[data-fd-dev]')?.dataset.fdDev;
  document.addEventListener('toggle', event => {
    const stap = event.target.matches?.('details.fd-stap') ? event.target : null;
    if (stap) state.stappen.set(stap.dataset.fdStap, stap.open);
  }, true);
  document.addEventListener('click', async event => {
    if (!event.target.closest(ROOTS)) return;
    const tab = event.target.closest('[data-fd-tab], [data-fd-tab-go]');
    if (tab) { state.tab = tab.dataset.fdTab || tab.dataset.fdTabGo; state.tabTouched = true; render(); return; }
    const route = event.target.closest('[data-fd-route]');
    if (route) { document.querySelector(`[data-view-nav="${route.dataset.fdRoute}"]`)?.click(); return; }
    const beoordeel = event.target.closest('[data-fd-beoordeel]');
    if (beoordeel) { state.beoordeel = beoordeel.dataset.fdBeoordeel; state.message = ''; render(); window.scrollTo({top: 0, behavior: 'smooth'}); return; }
    if (event.target.closest('[data-fd-terug]')) { state.beoordeel = null; render(); return; }
    const filter = event.target.closest('[data-fd-filter]');
    if (filter) { state.filter.set(devId(filter), filter.dataset.fdFilter); state.meer.delete(devId(filter)); render(); return; }
    const meer = event.target.closest('[data-fd-meer]');
    if (meer) { state.meer.set(devId(meer), (state.meer.get(devId(meer)) || MEER) + 2 * MEER); render(); return; }
    const selectOpen = event.target.closest('[data-fd-select-open]');
    if (selectOpen) {
      const card = selectOpen.closest('[data-fd-dev]');
      card.querySelectorAll('[data-fd-card]').forEach(row => { row.querySelector('[data-fd-select]').checked = row.dataset.fdStatus === 'voorstel'; });
      updateBulk(card);
      return;
    }
    try {
      const bulk = event.target.closest('[data-fd-bulk]');
      if (bulk) {
        const card = bulk.closest('[data-fd-dev]');
        const action = bulk.dataset.fdBulk;
        const rows = [...card.querySelectorAll('[data-fd-select]:checked')].map(box => box.closest('[data-fd-card]'))
          .filter(row => action !== 'akkoord' || row.dataset.fdStatus === 'voorstel');
        if (!rows.length) throw new Error(action === 'akkoord' ? 'De geselecteerde signalen hebben al akkoord.' : 'Selecteer eerst signalen.');
        const base = {action};
        if (action === 'verplaats') {
          base.baseline_id = card.querySelector('[data-fd-bulk-target]')?.value;
          if (!base.baseline_id) throw new Error('Kies eerst een ontwikkeling.');
        }
        if (action === 'weghalen') {
          const reason = prompt(`${plural(rows.length, 'signaal', 'signalen')} weghalen bij deze ontwikkeling. Ze gaan terug naar Past nergens. Waarom horen ze er niet bij? (kort, optioneel)`);
          if (reason === null) return;
          if (reason.trim()) base.reason = reason.trim();
        }
        const items = rows.flatMap(row => besluiten(row, base));
        card.querySelectorAll('[data-fd-bulk]').forEach(button => { button.disabled = true; });
        setMessage(`Bezig: ${plural(items.length, 'signaal', 'signalen')} opslaan...`);
        let done = 0;
        try {
          // De server neemt hoogstens 200 besluiten per keer.
          for (let i = 0; i < items.length; i += 200) {
            await api('/api/research/placements/decisions', {items: items.slice(i, i + 200)});
            done = Math.min(items.length, i + 200);
          }
        } catch (error) {
          state.message = `Niet alles gelukt: ${done} van de ${items.length} opgeslagen. ${error.message}`;
          await load();
          return;
        }
        state.message = action === 'akkoord' ? `${plural(items.length, 'signaal heeft', 'signalen hebben')} nu akkoord.`
          : action === 'verplaats' ? `${plural(items.length, 'signaal', 'signalen')} verplaatst.`
          : `${plural(items.length, 'signaal', 'signalen')} weggehaald. Ze gaan terug naar Past nergens op Onder de radar.`;
        await load();
        return;
      }
      if (event.target.closest('[data-fd-def-confirm]')) {
        const id = devId(event.target);
        const def = [...state.data.followed, ...state.data.proposals].find(d => d.baseline_id === id)?.definitie;
        if (!def) throw new Error('Deze ontwikkeling heeft nog geen definitie.');
        event.target.closest('[data-fd-def-confirm]').disabled = true;
        await api(`/api/research/followed-developments/${encodeURIComponent(id)}/edit`, {
          object: def.object, verandering: def.verandering, ankers: (def.ankers || []).map(a => a.tekst), grenzen: def.grenzen || []});
        state.message = 'Definitie bevestigd en opgeslagen als nieuwe versie. Er start geen AI.';
        await load();
        return;
      }
      const signal = event.target.closest('[data-fd-signal]');
      if (signal) {
        const row = signal.closest('[data-fd-bron], [data-fd-card]');
        const base = {action: signal.dataset.fdSignal};
        const action = base.action;
        if (action === 'verplaats') {
          const target = row.querySelector('[data-fd-target]')?.value;
          if (!target) throw new Error('Kies eerst een ontwikkeling.');
          base.baseline_id = target;
        }
        if (action === 'weghalen') {
          const reason = prompt('Waarom hoort dit signaal hier niet bij? (kort, optioneel)');
          if (reason === null) return;
          if (reason.trim()) base.reason = reason.trim();
        }
        signal.disabled = true;
        await api('/api/research/placements/decisions', {items: besluiten(row, base)});
        state.message = action === 'akkoord' ? 'Akkoord opgeslagen.' : action === 'verplaats' ? 'Signaal verplaatst.' : 'Signaal weggehaald. Het gaat terug naar Past nergens op Onder de radar.';
        await load();
        return;
      }
      if (event.target.closest('[data-fd-kern-save]')) {
        const block = event.target.closest('.fd-kern');
        const deelopgave = block.querySelector('[data-fd-kern-deel]').value;
        if (!deelopgave) throw new Error('Kies eerst een deelopgave.');
        await api(`/api/research/followed-developments/${encodeURIComponent(devId(block))}/edit`, {
          kern: {deelopgave, pad: block.querySelector('[data-fd-kern-pad]').value || null}});
        state.message = 'Kern opgeslagen als nieuwe versie. De deelopgave is nu de hoofdopgave.';
        await load();
        return;
      }
      const opgaveKnop = event.target.closest('[data-fd-opgave-ja], [data-fd-opgave-nee], [data-fd-opgave-voeg]');
      if (opgaveKnop) {
        const rij = opgaveKnop.closest('[data-fd-opgave]'), blok = opgaveKnop.closest('.fd-opgaven');
        const opgave = opgaveKnop.dataset.fdOpgaveVoeg !== undefined
          ? {deelopgave: blok.querySelector('[data-fd-opgave-nieuw]').value, geraakt: true, richting: blok.querySelector('[data-fd-opgave-nieuw-richting]').value}
          : opgaveKnop.dataset.fdOpgaveJa !== undefined
            ? {deelopgave: rij.dataset.fdOpgave, geraakt: true, richting: rij.querySelector('[data-fd-opgave-richting]').value, fase: rij.querySelector('[data-fd-opgave-fase]').value || null}
            : {deelopgave: rij.dataset.fdOpgave, geraakt: false};
        if (!opgave.deelopgave) throw new Error('Kies eerst een deelopgave.');
        opgaveKnop.disabled = true;
        await api(`/api/research/followed-developments/${encodeURIComponent(devId(opgaveKnop))}/edit`, {opgave});
        state.message = opgave.geraakt ? 'Opgave bevestigd als nieuwe versie. Jev verandert haar niet meer.' : 'Opgave weggehaald als nieuwe versie. Jev stelt haar niet opnieuw voor.';
        await load();
        return;
      }
      const toetsEen = event.target.closest('[data-fd-opgaven-jev]');
      if (toetsEen) {
        toetsEen.disabled = true;
        setMessage('Jev toetst de opgaven van deze ontwikkeling...');
        const result = await api(`/api/research/followed-developments/${encodeURIComponent(devId(toetsEen))}/bepaal-opgaven`, {});
        state.message = result.getoetst.length ? 'Opgaven getoetst door Jev. Bevestig ze of haal ze weg.' : 'Geen kandidaat-opgaven: geen deelopgave komt bij minstens 2 signalen voor in de triage. Voeg zelf een opgave toe.';
        await load();
        return;
      }
      if (event.target.closest('[data-fd-knel-save]')) {
        const block = event.target.closest('.fd-kern');
        const id = block.querySelector('[data-fd-knel-id]').value, naam = block.querySelector('[data-fd-knel-naam]').value.trim();
        if (!id && !naam) throw new Error('Kies een knelpunt uit de kaart of vul een eigen naam in.');
        await api(`/api/research/followed-developments/${encodeURIComponent(devId(block))}/edit`, {
          knelpunt: {id: id || null, naam: id ? undefined : naam, toelichting: block.querySelector('[data-fd-knel-toelichting]').value}});
        state.message = 'Knelpunt gekoppeld als nieuwe versie. Jev toetst per nieuw signaal of het dit knelpunt raakt.';
        await load();
        return;
      }
      if (event.target.closest('[data-fd-knel-remove]')) {
        const block = event.target.closest('.fd-kern');
        if (!confirm('Knelpunt weghalen van deze ontwikkeling?')) return;
        await api(`/api/research/followed-developments/${encodeURIComponent(devId(block))}/edit`, {knelpunt: null});
        state.message = 'Knelpunt weggehaald als nieuwe versie.';
        await load();
        return;
      }
      if (event.target.closest('[data-fd-def-edit]')) {
        const block = event.target.closest('.fd-definition');
        await api(`/api/research/followed-developments/${encodeURIComponent(devId(block))}/edit`, {
          object: block.querySelector('[data-fd-def-object]').value, verandering: block.querySelector('[data-fd-def-change]').value,
          ankers: block.querySelector('[data-fd-def-anchors]').value, grenzen: block.querySelector('[data-fd-def-bounds]').value});
        state.message = 'Definitie opgeslagen in de database, als nieuwe versie. De signalen eronder blijven staan. De AI gebruikt de definitie vanaf de volgende toets.';
        await load();
        return;
      }
      const toetsAlle = event.target.closest('[data-fd-opgaven-alle]');
      if (toetsAlle) {
        state.busy = true; toetsAlle.disabled = true;
        setMessage('Jev toetst de opgaven van de ontwikkelingen...');
        const started = await api('/api/research/followed-developments/bepaal-opgaven', {});
        if (started.status === 'busy') { state.busy = false; setMessage(started.message); return; }
        const result = await pollJob(started.job_id);
        state.busy = false;
        state.message = `Opgaven getoetst bij ${plural(result.getoetst.length, 'ontwikkeling', 'ontwikkelingen')}. ${result.model_calls} Jev-aanroepen. Bevestig de opgaven per ontwikkeling.`;
        await load();
        return;
      }
      const tekstenAlle = event.target.closest('[data-fd-teksten-alle]');
      if (tekstenAlle) {
        state.busy = true; tekstenAlle.disabled = true;
        setMessage('De AI schrijft beschrijvingen en duidingen...');
        const started = await api('/api/research/followed-developments/teksten', {});
        if (started.status === 'busy') { state.busy = false; setMessage(started.message); return; }
        const result = await pollJob(started.job_id);
        state.busy = false;
        state.message = `${plural(result.beschreven.length, 'beschrijving', 'beschrijvingen')} en ${plural(result.geduid.length, 'duiding', 'duidingen')} geschreven. ${result.model_calls} modelaanroepen.${result.fouten.length ? ` ${result.fouten.length} niet gelukt: ${result.fouten[0].fout}` : ''}`;
        await load();
        return;
      }
      const beleidAlle = event.target.closest('[data-fd-beleid-alle]');
      if (beleidAlle) {
        state.busy = true; beleidAlle.disabled = true;
        setMessage('Jev toetst het beleid bij de ontwikkelingen...');
        const started = await api('/api/research/followed-developments/bepaal-beleid', {});
        if (started.status === 'busy') { state.busy = false; setMessage(started.message); return; }
        const result = await pollJob(started.job_id);
        state.busy = false;
        state.message = `Beleid getoetst bij ${plural(result.getoetst.length, 'ontwikkeling', 'ontwikkelingen')}. ${result.model_calls} Jev-aanroepen.`;
        await load();
        return;
      }
      const briefingAlle = event.target.closest('[data-fd-briefing-alle]');
      if (briefingAlle) {
        state.busy = true; briefingAlle.disabled = true;
        setMessage('Jev beantwoordt de vragen voor de briefing...');
        const started = await api('/api/research/followed-developments/bereid-briefing', {});
        if (started.status === 'busy') { state.busy = false; setMessage(started.message); return; }
        const result = await pollJob(started.job_id);
        state.busy = false;
        state.message = `Vragen beantwoord bij ${plural(result.getoetst.length, 'ontwikkeling', 'ontwikkelingen')}. ${result.model_calls} Jev-aanroepen.`;
        await load();
        return;
      }
      const define = event.target.closest('[data-fd-define]');
      if (define) {
        state.busy = true; define.disabled = true;
        setMessage('De AI schrijft definities voor ontwikkelingen zonder definitie...');
        const started = await api('/api/research/followed-developments/define-missing', {});
        if (started.status === 'busy') { state.busy = false; setMessage(started.message); return; }
        const result = await pollJob(started.job_id);
        state.busy = false;
        state.message = `${result.defined || 0} definities gemaakt${result.not_defined ? `, ${result.not_defined} niet gelukt` : ''}. ${result.model_calls || 0} modelaanroepen. Controleer de ankers en pas ze zo nodig aan.`;
        await load();
        return;
      }
      if (event.target.closest('[data-fd-edit]')) {
        const card = event.target.closest('[data-fd-dev]');
        await api(`/api/research/followed-developments/${encodeURIComponent(card.dataset.fdDev)}/edit`, {
          title: card.querySelector('[data-fd-title]').value, change_sentence: card.querySelector('[data-fd-sentence]').value});
        state.message = 'Opgeslagen als nieuwe versie. De vorige versie blijft bewaard.';
        await load();
        return;
      }
      const validate = event.target.closest('[data-fd-validate]');
      if (validate) {
        const card = validate.closest('[data-fd-dev]');
        const V = state.data.kaart.ontwikkelkaart.werk.volg;
        if (!confirm(V.vraag)) return;
        validate.disabled = true;
        const result = await api(`/api/research/followed-developments/${encodeURIComponent(card.dataset.fdDev)}/validate`, {
          title: card.querySelector('[data-fd-title]').value, change_sentence: card.querySelector('[data-fd-sentence]').value});
        state.message = `${V.klaar.replace('{n}', result.accepted_signals)} ${result.opgaven_toets}`;
        const id = card.dataset.fdDev;
        state.beoordeel = null;
        // De AI schrijft meteen de beschrijving en de duiding, zodat het dossier direct meer zegt dan de veranderingszin (ontwikkelingen/teksten.py).
        if (state.data.configured) {
          setMessage('Gevalideerd. De AI schrijft nu de beschrijving en de duiding uit de signalen...');
          try {
            const started = await api(`/api/research/followed-developments/${encodeURIComponent(id)}/teksten`, {});
            const teksten = started.job_id ? await pollJob(started.job_id) : null;
            if (teksten?.beschreven.length) state.message += ' De AI schreef de beschrijving; controleer haar in het dossier.';
            if (teksten?.fouten.length) state.message += ` Niet gelukt: ${teksten.fouten[0].fout}`;
          } catch (error) { state.message += ` De beschrijving lukte niet: ${error.message}`; }
        }
        await load();
        // De maker ziet direct wat de lezer ziet: de nieuwe ontwikkeling opent als dossier op Ontwikkelingen.
        document.querySelector('[data-view-nav="developments"]')?.click();
        document.dispatchEvent(new CustomEvent('kaart:open', {detail: id}));
        return;
      }
      const retire = event.target.closest('[data-fd-retire]');
      if (retire) {
        const id = devId(retire);
        const proposal = !!retire.closest('.fd-proposal');
        const reason = prompt(proposal ? 'Waarom wijst u dit voorstel af? (kort)' : 'Waarom stoppen we met volgen? (kort)');
        if (reason === null) return;
        retire.disabled = true;
        const result = await api(`/api/research/followed-developments/${encodeURIComponent(id)}/retire`, {reason: reason || undefined});
        state.message = `${proposal ? 'Afgewezen' : 'We volgen deze ontwikkeling niet meer'}. ${result.returned_to_bin} signalen terug naar Past nergens op Onder de radar.`;
        if (proposal) state.beoordeel = null;
        await load();
        // De hele kaart van een gevolgde ontwikkeling bestaat nu niet meer; de lijst op Ontwikkelingen (kaart.js) toont de uitkomst.
        if (!proposal) document.dispatchEvent(new CustomEvent('kaart:bericht', {detail: state.message}));
        return;
      }
      const merge = event.target.closest('[data-fd-merge]');
      if (merge) {
        const card = merge.closest('[data-fd-dev]');
        const target = card.querySelector('[data-fd-merge-target]')?.value;
        if (!target) throw new Error('Kies eerst een bekende ontwikkeling.');
        const reason = prompt('Waarom hoort dit voorstel bij die ontwikkeling? (kort, optioneel)');
        if (reason === null) return;
        merge.disabled = true;
        const result = await api(`/api/research/followed-developments/${encodeURIComponent(card.dataset.fdDev)}/voeg-samen`, {target_baseline_id: target, ...(reason.trim() ? {reason: reason.trim()} : {})});
        state.message = `Samengevoegd. ${plural(result.moved_signals, 'signaal staat', 'signalen staan')} nu als voorstel onder de bekende ontwikkeling; bevestig ze in strook 2.`;
        state.beoordeel = null;
        await load();
        return;
      }
      if (event.target.closest('[data-fd-retire-demo]')) {
        if (!confirm('Alle demo-ontwikkelingen intrekken? Hun signalen gaan terug naar Past nergens en worden opnieuw getoetst.')) return;
        const result = await api('/api/research/followed-developments/retire-demo', {});
        state.message = `${result.retired} demo-ontwikkelingen ingetrokken. ${result.returned_to_bin} signalen terug naar Past nergens.`;
        await load();
        return;
      }
      const propose = event.target.closest('[data-fd-propose]');
      if (propose) {
        state.busy = true; propose.disabled = true;
        setMessage('AI stelt de baseline op uit de relevante signalen. Dit kan enkele minuten duren...');
        const started = await api('/api/research/followed-developments/propose', {});
        if (started.status === 'busy') { state.busy = false; setMessage(started.message); return; }
        const result = await pollJob(started.job_id);
        state.busy = false;
        const route = result.route === 'hele_periode' ? 'Alle signalen in één keer gelezen.' : result.route === 'groepen' ? 'In groepen gelezen.' : '';
        const proposed = result.proposals?.length || 0;
        const dropped = Math.max(0, (result.definitions_found || 0) - proposed);
        const droppedText = dropped ? ` ${dropped} ${dropped === 1 ? 'definitie viel' : 'definities vielen'} af: minder dan 4 meldingen uit 2 bronnen${proposed >= 20 ? ' of boven het plafond van 20' : ''}.` : '';
        state.message = `${proposed} ontwikkelingen voorgesteld uit ${result.signals_considered || 0} signalen (${result.definitions_found || 0} definities getoetst${result.no_development ? `, ${result.no_development} signalen horen niet onder een ontwikkeling` : ''}).${droppedText} ${route} ${result.model_calls || 0} modelaanroepen.${result.message ? ` Let op: ${result.message}` : ''}`;
        await load();
      }
    } catch (error) {
      state.busy = false;
      state.message = `Niet gelukt: ${error.message}`;
      render();
    }
  });
  $('dev-since')?.addEventListener('change', load);

  // De lijst (kaart.js) kiest de ontwikkeling; hier staan haar stappen.
  document.addEventListener('followed:open', event => {
    state.gekozen = event.detail;
    if (state.data) render();
  });
  // Het paneel op Ontwikkelingen (kaart.js) opent een voorstel hier in het beoordelingsscherm. onderRadarRoute() zet de keuze eerst
  // terug en laadt opnieuw; dit event komt daarna, dus de keuze blijft staan.
  document.addEventListener('onderradar:beoordeel', event => {
    state.beoordeel = event.detail;
    state.message = '';
    if (state.data) render();
  });
  window.followedRoute = () => load();
  window.onderRadarRoute = () => { state.beoordeel = null; return load(); };
})();
