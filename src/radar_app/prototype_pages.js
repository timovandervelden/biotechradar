/* Bronnen, signaaltriage en ontwikkelingen met tijdlijn.
   Gebruikt de gedeelde helpers uit radar.js: api, escapeHtml, valueOf en
   signalCardTitle. Openen en filteren starten
   nooit een modelaanroep; alleen de expliciete knoppen doen dat. */
(() => {
  const $ = id => document.getElementById(id);
  const esc = value => escapeHtml(value);
  const dateNl = value => value ? new Date(value).toLocaleDateString('nl-NL', {day: 'numeric', month: 'short', year: 'numeric'}) : 'datum onbekend';
  const host = value => String(value || 'onbekend').replace(/^www\./, '');
  const pollJob = (jobId, onProgress) => window.wachtOpTaak(api, jobId, onProgress);

  /* ---------------------------------------------------------------- Doorklikken: bron en artikel */
  // Eén venster voor bron en artikel. "Terug" gaat naar het vorige venster (bijvoorbeeld van artikel naar bron).
  const detailStack = [];
  const detailDialog = () => {
    let dialog = $('intake-detail');
    if (!dialog) {
      dialog = document.createElement('dialog');
      dialog.id = 'intake-detail';
      dialog.className = 'intake-detail';
      dialog.setAttribute('aria-labelledby', 'intake-detail-title');
      document.body.append(dialog);
      dialog.addEventListener('close', () => { detailStack.length = 0; });
      dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
    }
    return dialog;
  };
  const healthLine = h => {
    if (!h) return 'Geen ophaalgegevens.';
    if (!h.runs && !h.last_at) return 'Nog niet opgehaald.';
    const parts = [`${h.runs}× opgehaald in de laatste runs`,
      `${h.new} nieuwe artikelen`];
    if (h.last_at) parts.push(`laatst ${dateTimeNl(h.last_at)}${h.last_new != null ? ` (${h.last_new} nieuw)` : ''}`);
    if (h.errors) parts.push(`${h.errors} keer een fout`);
    return parts.join(' · ');
  };
  const healthVerdict = h => {
    if (!h || (!h.runs && !h.last_at)) return {cls: 'unknown', text: 'onbekend'};
    if (h.last_ok === false) return {cls: 'bad', text: 'laatste keer mislukt'};
    if (!h.new) return {cls: 'warn', text: 'levert niets nieuws'};
    return {cls: 'good', text: 'werkt'};
  };
  // Genoeg tekst per bron (text_quality.py): zonder genoeg tekst maakt de radar geen signaalkaart.
  // Voorstel om uit te sluiten: minder dan 80% met genoeg tekst bij minstens 10 artikelen.
  const TEXT_SHARE_MIN = 0.8, TEXT_MIN_ARTICLES = 10;
  const textVerdict = f => {
    if (!f.articles) return {cls: 'unknown', text: '–', title: 'Nog geen artikelen.'};
    const share = (f.full_text || 0) / f.articles;
    const pct = `${Math.round(share * 100)}%`;
    const title = `${f.full_text || 0} van ${f.articles} artikelen met genoeg tekst; binnen scope ${f.in_scope_full_text || 0} van ${f.in_scope}. Zonder genoeg tekst geen signaalkaart.`;
    if (share >= TEXT_SHARE_MIN) return {cls: 'good', text: pct, title};
    if (f.articles >= TEXT_MIN_ARTICLES) return {cls: 'bad', text: `${pct} · uitsluiten?`, title};
    return {cls: 'warn', text: pct, title: `${title} Te weinig artikelen voor een oordeel.`};
  };
  const typeLabels = {rss: 'RSS-feed', europepmc: 'Europe PMC (zoekvraag)', tweedekamer: 'Tweede Kamer (zoektermen)'};
  const renderFeedDetail = d => {
    const f = d.feed;
    const h = d.health || {};
    const verdict = healthVerdict(h);
    const website = (() => { try { return new URL(f.url).origin; } catch { return null; } })();
    return `
      <p class="eyebrow">Bron</p>
      <h2 id="intake-detail-title">${esc(f.name || f.id)}</h2>
      <ul class="detail-facts">
        <li><strong>Soort:</strong> ${f.category ? `<button type="button" class="link-button inline" data-intake-category="${esc(f.category)}">${esc(d.category_label || f.category)}</button>` : 'onbekend'} · ${esc(typeLabels[f.type] || f.type || 'onbekend')}</li>
        <li><strong>Status:</strong> ${esc(f.status || 'onbekend')}${f.enabled === false ? ' · uitgezet' : ''}</li>
        ${f.url ? `<li><strong>Adres:</strong> <a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.url)}</a>${website ? ` · <a href="${esc(website)}" target="_blank" rel="noopener">website ↗</a>` : ''}</li>` : ''}
        ${f.query ? `<li><strong>Zoekvraag:</strong> <code>${esc(f.query)}</code></li>` : ''}
        ${Array.isArray(f.terms) && f.terms.length ? `<li><strong>Zoektermen:</strong> ${esc(f.terms.join(', '))}</li>` : ''}
        <li><strong>Taal en gebied:</strong> ${esc(f.language || '?')} · ${esc(f.geo || '?')}</li>
      </ul>
      <h3>Ophalen</h3>
      <p><span class="health-badge ${verdict.cls}">${esc(verdict.text)}</span> ${esc(healthLine(h))}</p>
      ${h.last_new_at ? `<p class="small muted">Laatste keer met een nieuw artikel: ${esc(dateTimeNl(h.last_new_at))}.</p>` : ''}
      ${h.last_error ? `<p class="small error">Laatste fout: ${esc(h.last_error)}</p>` : ''}
      ${d.own_history.length ? `<details><summary>Per ophaalronde (${d.own_history.length})</summary><ul class="small">${d.own_history.map(r => `<li>${esc(dateTimeNl(r.started_at))}: ${r.status === 'failed' ? `mislukt: ${esc(r.error || '')}` : `${r.fetched} gelezen, ${r.new} nieuw, ${r.in_scope} binnen scope`}</li>`).join('')}</ul></details>` : ''}
      <h3>Artikelen in de database</h3>
      <p class="small">${d.counts.articles} artikelen · ${d.counts.in_scope} binnen scope · ${d.counts.borderline} twijfel · ${d.counts.out_of_scope} buiten · ${d.counts.with_card} met signaalkaart${d.last_published ? ` · nieuwste publicatie ${esc(d.last_published.slice(0, 10))}` : ''}</p>
      <ul class="detail-articles">${d.articles.map(a => `<li><button type="button" class="link-button" data-intake-article="${esc(a.record_key)}">${esc(a.title || a.record_key)}</button><span class="small muted">${esc((a.published_at || '').slice(0, 10) || 'datum onbekend')} · ${esc(scopeLabels[a.scope] || a.scope)}${a.signal_card_id ? ' · signaalkaart' : ''}</span></li>`).join('') || '<li class="small muted">Nog geen artikelen.</li>'}</ul>
      ${d.counts.articles > d.articles.length ? `<p class="small muted">De ${d.articles.length} nieuwste van ${d.counts.articles}.</p>` : ''}
      <div class="actions"><button type="button" class="secondary" data-intake-filter="source_id" data-value="${esc(f.id)}" data-close-detail>Toon alle artikelen van deze bron in de lijst</button></div>`;
  };
  const renderArticleDetail = a => `
      <p class="eyebrow">Artikel</p>
      <h2 id="intake-detail-title">${esc(a.title || a.record_key)}</h2>
      <ul class="detail-facts">
        <li><strong>Bron:</strong> <button type="button" class="link-button" data-intake-feed="${esc(a.source_id)}">${esc(a.feed_name)}</button>${a.category_label ? ` · ${esc(a.category_label)}` : ''}</li>
        <li><strong>Gepubliceerd:</strong> ${esc(a.published_at ? dateTimeNl(a.published_at) : 'onbekend')} · <strong>binnengekomen:</strong> ${esc(a.fetched_at ? dateTimeNl(a.fetched_at) : a.first_seen_at ? dateTimeNl(a.first_seen_at) : 'onbekend')}${a.versions > 1 ? ` · ${a.versions} versies` : ''}</li>
        <li><strong>Scope:</strong> ${scopeBadge(a.scope, 'Regel')} ${a.reason_key ? esc(reasonLabel(a.reason_key)) : ''}${a.score != null ? ` · score ${num2(a.score)}` : ''}</li>
        ${Object.keys(a.term_hits || {}).length ? `<li><strong>Gevonden termen:</strong> ${Object.entries(a.term_hits).map(([k, list]) => `<span class="triage-id${k.includes('exclusion') ? ' excl' : ''}">${esc(termLabels[k] || k)}: ${esc(list.join(', '))}</span>`).join(' ')}</li>` : ''}
        <li><strong>Tekst:</strong> ${esc(a.text_length)} tekens${a.text_reason ? ` · ${esc(a.text_reason)}` : ''}${a.extraction?.content_extraction_provider && a.extraction.content_extraction_provider !== 'UNKNOWN' ? ` · opgehaald via ${esc(a.extraction.content_extraction_provider)}` : ''}</li>
      </ul>
      <div class="actions">
        ${a.url ? `<a class="button-link" href="${esc(a.url)}" target="_blank" rel="noopener">Open origineel artikel ↗</a>` : ''}
        ${a.signal_card_id ? `<button type="button" data-open-signal-card="${esc(a.signal_card_id)}">Open signaalkaart</button>` : '<span class="small muted">Nog geen signaalkaart.</span>'}
      </div>
      ${a.text_excerpt ? `<h3>Begin van de bewaarde tekst</h3><p class="detail-excerpt">${esc(a.text_excerpt)}${a.text_length > a.text_excerpt.length ? ' …' : ''}</p>` : '<p class="small muted">Er is geen tekst bewaard.</p>'}`;
  // Direct zichtbaar uit het overzicht dat de pagina al heeft; de artikelen volgen zodra de server antwoordt.
  const overviewFeed = id => (intake.overview?.feeds || []).find(f => f.source_id === id);
  const renderFeedQuick = f => {
    const verdict = healthVerdict(f.health);
    return `
      <p class="eyebrow">Bron</p>
      <h2 id="intake-detail-title">${esc(f.name || f.source_id)}</h2>
      <ul class="detail-facts">
        <li><strong>Soort:</strong> <button type="button" class="link-button inline" data-intake-category="${esc(f.category)}">${esc(intake.categoryLabels?.[f.category] || f.category || 'onbekend')}</button>${f.type ? ` · ${esc(typeLabels[f.type] || f.type)}` : ''}</li>
        <li><strong>Status:</strong> ${esc(f.status || 'onbekend')}</li>
      </ul>
      <h3>Ophalen</h3>
      <p><span class="health-badge ${verdict.cls}">${esc(verdict.text)}</span> ${esc(healthLine(f.health))}</p>
      <h3>Artikelen in de database</h3>
      <p class="small">${f.articles} artikelen · ${f.in_scope} binnen scope · ${f.borderline + (f.needs_enrichment || 0)} twijfel · ${f.out_of_scope} buiten${f.last_arrived ? ` · laatst binnen ${esc(dateTimeNl(f.last_arrived))}` : ''}</p>
      <p class="status-line">Artikelen laden...</p>`;
  };
  // Alle bronnen van één soort, ook geplande en bronnen zonder artikelen. Zonder serververzoek.
  const renderCategory = category => {
    const feeds = (intake.overview?.feeds || []).filter(f => f.category === category)
      .sort((a, b) => (a.status === 'gepland') - (b.status === 'gepland') || b.articles - a.articles || String(a.name).localeCompare(String(b.name)));
    const active = feeds.filter(f => f.status !== 'gepland');
    const planned = feeds.filter(f => f.status === 'gepland');
    const row = f => `<li><button type="button" class="link-button" data-intake-feed="${esc(f.source_id)}">${esc(f.name || f.source_id)}</button><span class="small muted">${f.articles} artikelen · ${f.with_card} signalen · ${f.relevant} relevant · ${f.in_scope} binnen scope${f.last_arrived ? ` · laatst binnen ${esc(dateTimeNl(f.last_arrived))}` : ''}${f.health ? ` · ophalen: ${esc(healthVerdict(f.health).text)}` : ''}</span></li>`;
    return `
      <p class="eyebrow">Soort bron</p>
      <h2 id="intake-detail-title">${esc(intake.categoryLabels?.[category] || category)}</h2>
      <p class="small">${plural(active.length, 'aangesloten bron', 'aangesloten bronnen')}${planned.length ? ` · ${planned.length} gepland` : ''} · ${active.reduce((sum, f) => sum + f.articles, 0)} artikelen</p>
      <ul class="detail-articles">${active.map(row).join('') || '<li class="small muted">Geen aangesloten bronnen.</li>'}</ul>
      ${planned.length ? `<h3>Gepland, nog niet aangesloten</h3><ul class="detail-articles">${planned.map(f => `<li><button type="button" class="link-button" data-intake-feed="${esc(f.source_id)}">${esc(f.name || f.source_id)}</button><span class="small muted">voorstel in het bronregister</span></li>`).join('')}</ul>` : ''}
      <div class="actions"><button type="button" class="secondary" data-intake-filter="category" data-value="${esc(category)}" data-close-detail>Toon de artikelen van deze soort in de lijst</button></div>`;
  };
  let detailRequest = 0;
  const openDetail = async (kind, key, {push = true} = {}) => {
    const dialog = detailDialog();
    if (push) detailStack.push({kind, key});
    const request = ++detailRequest;
    const back = detailStack.length > 1 ? '<button type="button" class="secondary small-button" data-detail-back>← Terug</button>' : '';
    const quickFeed = kind === 'feed' ? overviewFeed(key) : null;
    const first = kind === 'category' ? renderCategory(key) : quickFeed ? renderFeedQuick(quickFeed) : '<p class="status-line">Laden...</p>';
    dialog.innerHTML = `<div class="detail-bar">${back}<button type="button" class="secondary small-button" data-detail-close aria-label="Sluiten">Sluiten ✕</button></div><div class="detail-body">${first}</div>`;
    if (!dialog.open) dialog.showModal();
    if (kind === 'category') return;
    try {
      const data = kind === 'feed'
        ? await api(`/api/research/intake/feed?source_id=${encodeURIComponent(key)}`)
        : await api(`/api/research/intake/article?record_key=${encodeURIComponent(key)}`);
      if (request !== detailRequest) return;  // intussen is een ander venster geopend
      const body = dialog.querySelector('.detail-body');
      const scroll = body.scrollTop;
      body.innerHTML = kind === 'feed' ? renderFeedDetail(data) : renderArticleDetail(data);
      body.scrollTop = quickFeed ? scroll : 0;
    } catch (error) {
      if (request !== detailRequest) return;
      dialog.querySelector('.detail-body').insertAdjacentHTML('beforeend', `<p class="error">${esc(error.message)}</p>`);
      dialog.querySelector('.detail-body .status-line')?.remove();
    }
  };
  document.addEventListener('click', event => {
    const feed = event.target.closest('[data-intake-feed]');
    if (feed) { event.preventDefault(); openDetail('feed', feed.dataset.intakeFeed); return; }
    const category = event.target.closest('[data-intake-category]');
    if (category) { event.preventDefault(); openDetail('category', category.dataset.intakeCategory); return; }
    const article = event.target.closest('[data-intake-article]');
    if (article) { event.preventDefault(); openDetail('article', article.dataset.intakeArticle); return; }
    if (event.target.closest('[data-detail-close]')) { detailDialog().close(); return; }
    if (event.target.closest('[data-detail-back]')) {
      detailStack.pop();
      const previous = detailStack[detailStack.length - 1];
      if (previous) openDetail(previous.kind, previous.key, {push: false});
      return;
    }
    if (event.target.closest('[data-close-detail]')) { const dialog = $('intake-detail'); if (dialog?.open) dialog.close(); }
    const card = event.target.closest('[data-open-signal-card]');
    if (card) {
      detailDialog().close();
      document.querySelector('[data-view-nav="cards"]')?.click();
      if (typeof window.openSignalCard === 'function') window.openSignalCard(card.dataset.openSignalCard).catch(() => {});
    }
  });

  /* ---------------------------------------------------------------- Bronnen en inname */
  const month = value => value ? new Date(value).toLocaleDateString('nl-NL', {month: 'short', year: 'numeric'}) : '?';
  const monthSpan = (a, b) => month(a) === month(b) ? month(a) : `${month(a)} – ${month(b)}`;
  const scopeLabels = {in_scope: 'binnen', borderline: 'twijfel', needs_enrichment: 'verrijking nodig', out_of_scope: 'buiten', unknown: 'onbekend'};
  const sharePct = (value, total) => total ? `${Math.round((value / total) * 100)}%` : '0%';
  const routeLabels = {
    nl_self_sufficient_food_biotech: 'NL + kernterm voedselbiotech',
    nl_company_food_transition_movement: 'NL + marktbeweging + voedselterm',
    nl_biotech_market_movement: 'NL + biotechtechniek + marktbeweging',
    nl_policy_or_ecosystem_signal: 'NL + beleidsterm',
    subsector_standalone: 'kernterm voedselbiotech',
    groen_wit_tech_plus_anchor: 'groene of witte techniek + ankerterm',
    groen_wit_tech_plus_groen_anker: 'groene of witte techniek + groen anker',
    nl_tech_plus_anchor: 'NL + techniek + ankerterm',
    tech_plus_verwerking: 'techniek + verwerking',
    groen_wit_tech_plus_verwerking: 'groene of witte techniek + verwerking',
    markt_acceptatie_kernterm: 'markt of acceptatie + kernterm',
    markt_acceptatie_tech: 'markt of acceptatie + techniek',
    markt_acceptatie_groen_wit_tech: 'markt of acceptatie + groene of witte techniek',
    biosecurity_tech: 'biosecurity + techniek',
    tech_plus_anchor: 'biotechtechniek + voedselterm',
    tech_market_movement: 'biotechtechniek + marktbeweging',
    anchor_market_movement: 'voedselterm + marktbeweging',
    policy_with_anchor: 'beleidsterm + voedselterm',
    tech_only_needs_enrichment: 'alleen biotechtechniek',
    weak_food_only: 'alleen voedselterm',
  };
  const reasonLabel = key => {
    if (!key) return 'onbekend';
    if (key.startsWith('route:')) return `regel: ${routeLabels[key.slice(6)] || key.slice(6)}`;
    return {
      'uitsluiting:uitsluiting': 'uitgesloten: medische of farmaterm zonder voedselterm',
      'uitsluiting:harde_uitsluiting': 'uitgesloten: harde uitsluitingsterm',
      'uitsluiting:bronuitsluiting': 'uitgesloten: bron staat op de uitsluitlijst',
      geen_route: 'geen regel van toepassing',
      geen_details: 'uitleg van de regel nog niet opgeslagen',
      handmatig: 'handmatig beslist in V3',
    }[key] || key;
  };
  const termLabels = {self_sufficient: 'kernterm', core_tech: 'techniek', groen_wit_tech: 'groen/wit', groen_anker: 'groen anker', verwerking: 'verwerking', markt_acceptatie: 'markt en acceptatie', biosecurity: 'biosecurity', food_anchor: 'voedsel', market_signal: 'markt', policy: 'beleid', nl_relevance: 'NL', exclusions: 'uitsluiting', hard_exclusions: 'harde uitsluiting', source_exclusions: 'bronuitsluiting'};
  const domainLabels = {groen_wit_voedsel_biobased: 'groen/wit voedsel of biobased', rood_medisch: 'rood (medisch)', biotech_overig: 'overige biotech', geen_biotech: 'geen biotech', onvoldoende_informatie: 'onvoldoende informatie'};
  const num2 = value => value == null ? '–' : Number(value).toFixed(2);
  // Op de openbare site blijft de inname alleen-lezen; de gateway blokkeert Jev en labels daar ook.
  const intake = {filters: {}, offset: 0, live: null, procedure: null, categoryLabels: {}, feedNames: {}, readOnly: window.RADAR_PUBLIC_ENTRY === true,
    period: 'all', sort: 'received', open: ['intake-how'], proef: false, liveOn: true, rendered: false, listHtml: ''};
  // Onthoud per kijker de keuzes op Bronnen: filters, periode, sortering en open blokken. Werkt ook zonder browseropslag.
  const INTAKE_STATE_KEY = 'radar.bronnen.v1';
  const saveIntakeState = () => {
    try { localStorage.setItem(INTAKE_STATE_KEY, JSON.stringify({filters: intake.filters, period: intake.period, sort: intake.sort, open: intake.open, proef: intake.proef, liveOn: intake.liveOn})); } catch (error) { /* geen opslag beschikbaar */ }
  };
  try {
    const saved = JSON.parse(localStorage.getItem(INTAKE_STATE_KEY) || 'null');
    if (saved && typeof saved === 'object') {
      if (saved.filters && typeof saved.filters === 'object') intake.filters = saved.filters;
      if (['all', '3'].includes(saved.period)) intake.period = saved.period;
      if (['received', 'published'].includes(saved.sort)) intake.sort = saved.sort;
      if (Array.isArray(saved.open)) intake.open = saved.open.filter(id => typeof id === 'string');
      intake.proef = saved.proef === true;
      intake.liveOn = saved.liveOn !== false;
    }
  } catch (error) { /* geen opslag beschikbaar */ }
  const keepOpen = id => (intake.open.includes(id) ? 'open' : '');
  const longDay = value => new Date(`${value}T12:00:00`).toLocaleDateString('nl-NL', {weekday: 'long', day: 'numeric', month: 'long'});
  const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;
  // Vaste kleur per soort bron, in de volgorde van het bronregister.
  const CATEGORY_COLORS = ['#154273', '#4bcee7', '#a90061', '#e17000', '#39870c', '#8c6bb1', '#ffb612', '#94a3b8'];
  const categoryColor = key => CATEGORY_COLORS[Math.max(0, Object.keys(intake.categoryLabels).indexOf(key)) % CATEGORY_COLORS.length];
  const scopeBar = scope => {
    const keys = ['in_scope', 'needs_enrichment', 'borderline', 'out_of_scope', 'unknown'];
    const total = keys.reduce((sum, key) => sum + (scope[key] || 0), 0) || 1;
    return `<span class="scope-bar" aria-label="${esc(keys.map(k => `${scopeLabels[k]} ${scope[k] || 0}`).join(', '))}">${keys.map(key => `<span class="scope-${key}" style="width:${((scope[key] || 0) / total) * 100}%"></span>`).join('')}</span>`;
  };
  const scopeBadge = (status, prefix) => `<span class="scope-badge scope-badge-${esc(status || 'unknown')}">${esc(prefix)}: ${esc(scopeLabels[status] || status || 'onbekend')}</span>`;

  // Het overzicht blijft staan bij terugkeer: de oude inhoud blijft zichtbaar tot de nieuwe cijfers klaar zijn.
  const loadSourceOverview = async ({keepScroll = false} = {}) => {
    const root = $('bronnen-root');
    if (!intake.rendered) root.innerHTML = '<p class="status-line" role="status">Inname laden. Dit start geen modelaanroep.</p>';
    const scrollY = window.scrollY;
    try {
      const [data, procedure] = await Promise.all([api('/api/research/intake-overview'), api('/api/research/intake/scope-procedure')]);
      intake.procedure = procedure;
      intake.overview = data;
      intake.categoryLabels = Object.fromEntries(data.categories.map(c => [c.category, c.label]));
      intake.feedNames = Object.fromEntries(data.feeds.map(f => [f.source_id, f.name || f.source_id]));
      // Rangorde: wat de radar echt opnam (signalen, dan relevant), niet hoeveel er binnenkwam.
      const byIntake = (a, b) => b.with_card - a.with_card || b.relevant - a.relevant || b.in_scope - a.in_scope || b.articles - a.articles || String(a.name).localeCompare(String(b.name));
      const connected = data.feeds.filter(f => f.status !== 'gepland').sort(byIntake);
      const takenIn = connected.filter(f => f.with_card);
      const notTakenIn = connected.filter(f => f.articles && !f.with_card);
      const emptyFeeds = connected.filter(f => !f.articles);
      const maxCard = Math.max(1, ...connected.map(f => f.with_card));
      const countBar = (value, max, cls) => `<span class="mix-count"><span class="mix-count-bar ${cls}" style="width:${value ? Math.max(0.15, (value / max) * 4.5).toFixed(2) : 0}rem"></span><b>${value}</b></span>`;
      const feedRow = f => `<div class="proto-row" role="row"><span role="cell"><button type="button" class="link-button" data-intake-feed="${esc(f.source_id)}">${esc(f.name || f.source_id)}</button><span class="small muted"><i class="mix-dot" style="background:${categoryColor(f.category)}"></i>${esc(intake.categoryLabels[f.category] || f.category)}${f.status === 'test' ? ' · test' : ''}</span></span><span role="cell">${countBar(f.with_card, maxCard, 'opgenomen')}<span class="small muted">${sharePct(f.with_card, f.articles)} van de artikelen</span></span><span role="cell">${countBar(f.relevant, maxCard, 'relevant')}</span><span role="cell">${scopeBar(f)}<span class="small muted">${f.articles} artikelen · ${f.in_scope} binnen · ${f.out_of_scope} buiten</span></span><span role="cell" class="small muted">${f.last_arrived ? esc(dateTimeNl(f.last_arrived)) : 'nog niets'}</span><span role="cell" class="small">${(v => `<span class="health-badge ${v.cls}" title="${esc(v.title)}">${esc(v.text)}</span>`)(textVerdict(f))}</span><span role="cell" class="small">${(v => `<span class="health-badge ${v.cls}" title="${esc(healthLine(f.health))}">${esc(v.text)}</span>`)(healthVerdict(f.health))}</span></div>`;
      const feedHead = '<div class="proto-row proto-head" role="row"><span role="columnheader">Bron</span><span role="columnheader">Opgenomen (signalen)</span><span role="columnheader">Relevant</span><span role="columnheader">Binnengekomen en scope</span><span role="columnheader">Laatst binnen</span><span role="columnheader">Genoeg tekst</span><span role="columnheader">Ophalen</span></div>';
      const ownFeeds = data.feeds.filter(f => f.status !== 'gepland' && f.status !== 'niet_in_register').length;
      const sync = data.last_sync;
      const syncLine = sync ? `${esc(dateTimeNl(sync.started_at))} · ${sync.status === 'succeeded' ? 'gelukt' : sync.status === 'running' ? 'bezig' : 'mislukt'}${sync.status === 'succeeded' ? ` · ${plural(sync.new_versions || 0, 'nieuw of gewijzigd artikel', 'nieuwe of gewijzigde artikelen')}` : ''}${sync.error ? ` · ${esc(String(sync.error).slice(0, 160))}` : ''}` : 'nog niet uitgevoerd';
      const t = data.totals;
      const tile = (value, label, accent) => `<div class="proto-tile"><strong class="${accent ? 'accent' : ''}">${esc(value)}</strong><span>${esc(label)}</span></div>`;
      const beleid = data.categories.find(c => c.category === 'beleid');
      const evalRows = data.evaluation.methods;
      const methodNames = {v3_regel: 'Vaste regel (nu actief)', jev: 'Jev alleen', route_b: 'Route B: regel + Jev bij twijfel en rood'};
      const cats = [...data.categories].sort((a, b) => b.relevant - a.relevant || b.with_card - a.with_card || b.articles - a.articles);
      // De bronmix door de trechter: per stap het aandeel van iedere soort bron.
      const mixStep = (key, label) => {
        const total = cats.reduce((sum, c) => sum + c[key], 0);
        return `<div class="mix-step"><span class="mix-label">${esc(label)}<b>${total}</b></span><span class="mix-bar" role="img" aria-label="${esc(`${label}: ${cats.filter(c => c[key]).map(c => `${c.label} ${sharePct(c[key], total)}`).join(', ')}`)}">${cats.filter(c => c[key]).map(c => `<span style="flex-grow:${c[key]};background:${categoryColor(c.category)}" title="${esc(`${c.label}: ${c[key]} (${sharePct(c[key], total)})`)}">${c[key] / (total || 1) >= 0.08 ? sharePct(c[key], total) : ''}</span>`).join('')}</span></div>`;
      };
      const maxRelevant = Math.max(1, ...cats.map(c => c.relevant));
      root.innerHTML = `
        <div class="proto-tiles">${tile(t.articles, 'artikelen binnen')}${tile(t.in_scope, 'binnen scope')}${tile(t.out_of_scope, 'buiten scope')}${tile(t.with_card, 'opgenomen als signaal')}${tile(t.relevant, 'relevante signalen', true)}</div>

        <details class="proto-panel" id="intake-how" ${keepOpen('intake-how')}>
          <summary><strong>Hoe werken de bronnen?</strong></summary>
          <ul class="small">
            <li>Eén inname haalt alle ${plural(ownFeeds, 'aangesloten bron', 'aangesloten bronnen')} op: RSS-feeds, Europe PMC en de Tweede Kamer. Dit gebeurt iedere ochtend, na iedere bronsynchronisatie en met de knop <em>Haal nieuwe artikelen op</em>.</li>
            <li>Een artikel dat via meer bronnen binnenkomt, telt één keer.</li>
            <li>Een vaste regel bepaalt per artikel de scope: binnen, twijfel of buiten. Dit is geen AI. Bij ieder artikel staat waarom: de regel en de gevonden termen.</li>
            <li>Alleen artikelen met genoeg tekst krijgen een signaalkaart: tekst van de webpagina, volledige tekst in de feed, of een samenvatting van minstens 280 tekens. De kolom <em>Genoeg tekst</em> toont per bron welk deel genoeg tekst heeft. Onder 80% bij minstens 10 artikelen staat er <em>uitsluiten?</em>.</li>
            <li>Artikelen binnen scope uit de laatste 30 dagen gaan naar de dagelijkse verwerking: signaalkaart en triage, maximaal 100 per dag. <em>Opgenomen</em> betekent: er is een signaalkaart. <em>Relevant</em> betekent: de triage zegt dat het signaal aanhaakt bij een opgave (een menselijk oordeel gaat voor).</li>
            <li>De knop <em>Toon laatste stand</em> leest de cijfers opnieuw uit de database. Hij haalt geen nieuwe artikelen op.</li>
          </ul>
        </details>

        <section class="proto-panel" aria-labelledby="intake-mix-title">
          <h3 id="intake-mix-title">Waar komen de artikelen vandaan?</h3>
          <p class="small muted">De bronmix per stap: van alles wat binnenkomt tot de relevante signalen. Zo ziet u welke soort bron de radar echt voedt.</p>
          ${beleid && !beleid.feeds_active ? `<p class="intake-warning"><strong>Geen primaire beleidsbron aangesloten.</strong> Beleid komt nu alleen binnen via vakmedia. ${beleid.feeds_planned} beleidsfeeds staan als voorstel in het bronregister.</p>` : ''}
          <div class="mix-steps">${mixStep('articles', 'Binnengekomen')}${mixStep('in_scope', 'Binnen scope')}${mixStep('with_card', 'Opgenomen als signaal')}${mixStep('relevant', 'Relevant')}</div>
          <p class="mix-legend small">${cats.filter(c => c.articles).map(c => `<span><i class="mix-dot" style="background:${categoryColor(c.category)}"></i>${esc(c.label)}</span>`).join('')}</p>
          <div class="proto-table intake-table intake-mix-table" role="table" aria-label="Bronmix per soort bron">
            <div class="proto-row proto-head" role="row"><span role="columnheader">Soort bron</span><span role="columnheader">Relevant</span><span role="columnheader">Opgenomen</span><span role="columnheader">Binnengekomen en scope</span><span role="columnheader">Feeds</span></div>
            ${cats.map(c => `<div class="proto-row" role="row"><span role="cell"><button type="button" class="link-button" data-intake-category="${esc(c.category)}"><i class="mix-dot" style="background:${categoryColor(c.category)}"></i>${esc(c.label)}</button></span><span role="cell">${countBar(c.relevant, maxRelevant, 'relevant')}<span class="small muted">${sharePct(c.relevant, t.relevant)} van alle relevante signalen</span></span><span role="cell">${c.with_card}<span class="small muted">${sharePct(c.with_card, c.articles)} van de artikelen</span></span><span role="cell">${scopeBar(c)}<span class="small muted">${c.articles} artikelen · ${c.in_scope} binnen · ${c.out_of_scope} buiten</span></span><span role="cell">${c.feeds_active}${c.feeds_planned ? `<span class="small muted">+${c.feeds_planned} gepland</span>` : ''}</span></div>`).join('')}
          </div>
          <h4 class="intake-subhead">Per bron</h4>
          <p class="small muted">Gerangschikt op wat de radar opnam: meeste signalen eerst. Klik een bron voor de details en de artikelen.</p>
          <div class="proto-table intake-table intake-feed-table" role="table" aria-label="Bronnen die signalen leveren">${feedHead}${takenIn.map(feedRow).join('')}</div>
          ${notTakenIn.length ? `<details class="intake-feeds" id="intake-not-taken" ${keepOpen('intake-not-taken')}><summary>${plural(notTakenIn.length, 'bron', 'bronnen')} zonder signaal: alles buiten scope, twijfel of nog niet verwerkt</summary><p class="small muted">Deze bronnen leveren artikelen, maar geen enkel artikel werd een signaal. Bronnen met veel artikelen buiten scope zijn kandidaat om uit te sluiten.</p><div class="proto-table intake-table intake-feed-table" role="table" aria-label="Bronnen zonder signaal">${feedHead}${notTakenIn.sort((a, b) => b.articles - a.articles).map(feedRow).join('')}</div></details>` : ''}
          ${emptyFeeds.length ? `<details class="intake-feeds" id="intake-empty-feeds" ${keepOpen('intake-empty-feeds')}><summary>${plural(emptyFeeds.length, 'bron', 'bronnen')} zonder artikelen in de database</summary><p class="small muted">Deze bronnen zijn aangesloten, maar er staat nog geen artikel van in de database. Mogelijke oorzaken: de bron publiceert weinig, of het ophalen mislukt.</p><div class="proto-table intake-table intake-feed-table" role="table" aria-label="Bronnen zonder artikelen">${feedHead}${emptyFeeds.map(feedRow).join('')}</div></details>` : ''}
          <p class="small muted">${esc(data.register.provenance || '')}</p>
        </section>

        <p class="small muted">Laatste bronsynchronisatie: ${syncLine}. Het innamelog per dag staat op <button type="button" class="link-button inline" data-go-route="start">Start</button>.</p>

        ${intake.readOnly ? '' : '<section class="proto-panel" aria-labelledby="own-intake-title" id="own-intake-panel"><p class="status-line">Eigen inname laden.</p></section>'}

        <section class="proto-panel ${intake.proef ? '' : 'hide-proef'}" aria-labelledby="intake-list-title" id="intake-list-panel">
          <div class="proto-panel-head"><h3 id="intake-list-title">Artikelen</h3>
            <span class="intake-filters"><label class="intake-live check"><input type="checkbox" data-intake-proef ${intake.proef ? 'checked' : ''}> Toon Jev-oordeel en labels</label><label class="intake-live check"><input type="checkbox" id="intake-live" ${intake.liveOn ? 'checked' : ''}> Live: ververs elke 10 minuten</label></span></div>
          <p class="small muted">Alle artikelen in de database. Kies binnen of buiten scope en klik een bron. Per artikel staat waarom het binnen of buiten valt: de regel en de gevonden termen. Klik een reden om alle artikelen met die reden te zien.</p>
          <div class="intake-filters">
            <label>Periode<select id="intake-period"><option value="all" ${intake.period === 'all' ? 'selected' : ''}>Alle perioden</option><option value="3" ${intake.period === '3' ? 'selected' : ''}>Gepubliceerd in laatste 3 dagen</option></select></label>
            <label>Volgorde<select id="intake-sort"><option value="received" ${intake.sort === 'received' ? 'selected' : ''}>Laatst binnengekomen eerst</option><option value="published" ${intake.sort === 'published' ? 'selected' : ''}>Nieuwste publicatie eerst</option></select></label>
            <label>Soort bron<select data-intake-select="category"><option value="">alle</option>${data.categories.map(c => `<option value="${esc(c.category)}">${esc(c.label)}</option>`).join('')}</select></label>
            <label class="proef-only">Jev<select data-intake-select="jev"><option value="">alle</option><option value="in_scope">binnen</option><option value="borderline">twijfel</option><option value="out_of_scope">buiten</option><option value="none">nog geen oordeel</option></select></label>
            <label class="proef-only">Label<select data-intake-select="labelled"><option value="">alle</option><option value="1">gelabeld</option><option value="0">niet gelabeld</option></select></label>
            <label class="check proef-only"><input type="checkbox" data-intake-select="disagree" value="1"> alleen verschil</label>
            <label>Zoek<input type="search" data-intake-select="q" placeholder="titel of bron"></label>
            <button type="button" class="secondary" id="intake-clear">Wis filters</button>
          </div>
          <div id="intake-scope-switch" class="scope-switch" role="group" aria-label="Kies scope"></div>
          <div id="intake-source-blocks" class="source-blocks"></div>
          <p id="intake-active-filters" class="small muted"></p>
          <div id="intake-articles" aria-live="polite">${intake.listHtml}</div>
        </section>

        <details class="proto-panel" id="intake-funnel" ${keepOpen('intake-funnel')} aria-labelledby="intake-funnel-title">
          <summary><strong id="intake-funnel-title">Waarom valt een artikel binnen of buiten scope?</strong></summary>
          <ul class="small muted"><li>Een vaste regel zoekt trefwoorden en combineert die tot een route. Dit is geen AI.</li><li>Klik een reden om de artikelen te zien.</li></ul>
          <div class="funnel-grid">${data.funnel.map(step => `<div class="funnel-step"><div class="funnel-head">${scopeBadge(step.status, 'Regel')}<strong>${step.count}</strong><span class="small muted">${sharePct(step.count, t.articles)}</span></div><ul class="funnel-reasons">${step.reasons.map(r => `<li><button type="button" class="link-button" data-intake-filter="reason" data-value="${esc(r.reason)}" data-scope="${esc(step.status)}">${esc(reasonLabel(r.reason))}</button> <span class="small muted">${r.count}</span></li>`).join('')}</ul></div>`).join('')}</div>
          ${data.top_exclusion_terms.length ? `<p class="small"><strong>Meest gevonden uitsluitingstermen bij buiten scope:</strong> ${data.top_exclusion_terms.map(x => `<span class="triage-id">${esc(x.term)} · ${x.count}</span>`).join(' ')}</p>` : ''}
        </details>

        <details class="proto-panel" id="intake-jev" ${keepOpen('intake-jev')} aria-labelledby="intake-jev-title">
          <summary><strong id="intake-jev-title">Proef: tweede oordeel door AI (Jev)</strong> <span class="small muted">${t.jev_scored} artikelen beoordeeld · ${t.disagreements} verschillen · verandert de verwerking niet</span></summary>
          <ul class="small muted">
            <li>Jev kiest per artikel een domein: groen/wit voedsel of biobased, rood (medisch), overige biotech, geen biotech of onvoldoende informatie.</li>
            <li>Code bepaalt de scope met drempel ${esc(procedure.thresholds.domain)}. Bij een medische toepassing (kans ≥ ${esc(procedure.thresholds.red_share)}) wordt het twijfel.</li>
            <li>Het Jev-oordeel verandert de verwerking niet. De scope blijft de vaste regel.</li>
            <li>Een batch start alleen met een knop. Kosten: circa $0,00004 per artikel, gereserveerd in het gedeelde budget.</li>
          </ul>
          ${procedure.configured ? '' : '<p class="intake-warning">Jev is op deze server niet ingesteld (OPENROUTER_API_KEY ontbreekt). Bestaande oordelen blijven zichtbaar.</p>'}
          ${intake.readOnly ? '<p class="small muted">Op de openbare site zijn de oordelen alleen te bekijken. Jev starten en labelen kan via de interne testlink.</p>' : ''}
          <div class="actions intake-actions" ${intake.readOnly ? 'hidden' : ''}>
            <button type="button" data-intake-batch="unscored" ${procedure.configured ? '' : 'disabled'}>Beoordeel 100 nieuwste artikelen zonder Jev-oordeel</button>
            <button type="button" class="secondary" data-intake-batch="borderline" ${procedure.configured ? '' : 'disabled'}>Beoordeel 100 uit de twijfelgroep</button>
            <button type="button" class="secondary" data-intake-batch="proefset" ${procedure.configured ? '' : 'disabled'}>Proefset: 150 artikelen (50 binnen, 50 twijfel, 50 buiten)</button>
          </div>
          <p id="intake-batch-status" class="status-line" role="status" aria-live="polite"></p>
          <div class="intake-two">
            <div><h4>Regel tegen Jev</h4><p class="small muted">${data.jev.scored_articles} artikelen met Jev-oordeel · ${data.jev.succeeded} geslaagde runs · kosten $${esc(Number(data.jev.cost_usd).toFixed(4))}</p>
              <div class="intake-scroll"><table class="intake-matrix"><thead><tr><th scope="col">Regel ↓ / Jev →</th><th scope="col">binnen</th><th scope="col">twijfel</th><th scope="col">buiten</th></tr></thead><tbody>${['in_scope', 'borderline', 'out_of_scope', 'unknown'].map(row => `<tr><th scope="row">${esc(scopeLabels[row])}</th>${['in_scope', 'borderline', 'out_of_scope'].map(col => `<td class="${row === col ? 'same' : (data.jev.matrix_v3_by_jev[row][col] ? 'diff' : '')}">${data.jev.matrix_v3_by_jev[row][col]}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
              <p class="small"><button type="button" class="link-button" data-intake-filter="disagree" data-value="1">Toon alle verschillen (${data.jev.disagreements})</button></p></div>
            <div><h4>Vergelijking met menselijke labels</h4><p class="small muted">${data.evaluation.labelled_articles} gelabelde artikelen, waarvan ${data.evaluation.with_jev} met Jev-oordeel.</p>
              <div class="intake-scroll"><table class="intake-matrix"><thead><tr><th scope="col">Methode</th><th scope="col">Artikelen</th><th scope="col">Gelijk</th><th scope="col">Rood binnen</th><th scope="col">Groen gemist</th><th scope="col">Twijfel</th></tr></thead><tbody>${Object.entries(evalRows).map(([key, m]) => `<tr><th scope="row">${esc(methodNames[key])}</th><td>${m.articles}</td><td>${m.agreement == null ? '–' : `${Math.round(m.agreement * 100)}%`}</td><td>${m.red_admitted}</td><td>${m.green_missed}</td><td>${m.borderline}</td></tr>`).join('')}</tbody></table></div>
              <p class="small muted">${esc(data.evaluation.note)}</p></div>
          </div>
        </details>

        <details class="proto-panel" id="intake-publishers" ${keepOpen('intake-publishers')}><summary><strong>Per uitgever (oude weergave)</strong></summary><div id="bronnen-publishers"></div><section id="bronnen-articles" class="proto-panel" hidden></section></details>`;
      intake.rendered = true;
      if (keepScroll) window.scrollTo(0, scrollY);
      await Promise.all([loadOwnIntake(), loadIntakeArticles(true)]);
      if (keepScroll) window.scrollTo(0, scrollY);
      if (document.body.dataset.view === 'bronnen') startIntakeLive(intake.liveOn);
      if ($('bronnen-updated')) $('bronnen-updated').textContent = `Stand van ${new Date().toLocaleTimeString('nl-NL', {hour: '2-digit', minute: '2-digit'})}`;
      loadPublisherTable().catch(error => { $('bronnen-publishers').innerHTML = `<p class="error">${esc(error.message)}</p>`; });
    } catch (error) {
      if (intake.rendered) {
        if ($('bronnen-updated')) $('bronnen-updated').textContent = `Niet bijgewerkt: ${error.message}`;
      } else {
        root.innerHTML = `<p class="error">Inname niet geladen: ${esc(error.message)}</p>`;
      }
    }
  };
  // Open en dicht van de blokken blijft bewaard.
  document.addEventListener('toggle', event => {
    const details = event.target;
    if (!(details instanceof HTMLDetailsElement) || !details.id || !details.closest('#bronnen-root')) return;
    intake.open = details.open ? [...new Set([...intake.open, details.id])] : intake.open.filter(id => id !== details.id);
    saveIntakeState();
  }, true);
  // Database: tabbladen Bronnen, Bedrijven, Technologie en Graaf. Een tab laadt zijn gegevens pas bij de eerste keer openen;
  // de graaf is de pagina graph_lab.html in een frame, dat pas een adres krijgt als het tabblad opent.
  const showDbTab = name => {
    document.querySelectorAll('[data-db-tab]').forEach(button => {
      const active = button.dataset.dbTab === name;
      button.classList.toggle('active', active);
      button.setAttribute('aria-selected', String(active));
    });
    document.querySelectorAll('[data-db-panel]').forEach(panel => { panel.hidden = panel.dataset.dbPanel !== name; });
  };
  // Ieder tabblad heeft een eigen adres: /data/bronnen, /data/bedrijven, /data/technologie, /data/graaf.
  const openDbTab = name => {
    showDbTab(name);
    if (name === 'bedrijven' && !companies.data) loadCompanies();
    if (name === 'technologie' && !technologies.data) loadTechnologies();
    const frame = document.getElementById('graaf-frame');
    if (name === 'graaf' && !frame.src) frame.src = frame.dataset.src;
  };
  const dbTabFromPath = () => {
    const name = window.radarSub();
    return document.querySelector(`[data-db-tab="${CSS.escape(name)}"]`) ? name : 'bronnen';
  };
  document.addEventListener('click', event => {
    const tab = event.target.closest('[data-db-tab]');
    if (!tab) return;
    openDbTab(tab.dataset.dbTab);
    window.radarSetSub('bronnen', tab.dataset.dbTab);
  });
  const trlText = value => /trl/i.test(value) ? value : `TRL ${value}`;

  /* ---------------------------------------------------------------- Database: Nederlandse bedrijven */
  // Alleen lezen. Geen modelaanroep. Bron: de actuele signaalkaarten en plaatsingen.
  const companies = {data: null, filters: {q: '', role: '', event_type: '', technology: '', sort: 'signals'}, detail: null, timer: null};
  const eventLabel = {financing: 'financiering', facility_announcement: 'nieuwe faciliteit', production: 'productie', research: 'onderzoek',
    partnership: 'samenwerking', acquisition: 'overname', launch: 'lancering', regulatory: 'regelgeving', other: 'anders'};
  const roleLabel = {investor: 'investeerder', recipient: 'ontvanger', owner: 'eigenaar', producer: 'producent', partner: 'partner',
    researcher: 'onderzoeker', regulator: 'toezichthouder', other: 'anders', unknown: 'rol onbekend'};
  const originLabel = (kind, text) => `<span class="origin-label ${kind}">${esc(text)}</span>`;
  const loadCompanies = async () => {
    const root = $('companies-root');
    const params = new URLSearchParams({limit: '200'});
    Object.entries(companies.filters).forEach(([key, value]) => { if (value) params.set(key, value); });
    try {
      companies.data = await api(`/api/research/companies?${params}`);
      if (!companies.detail) renderCompanyList();
    } catch (error) {
      root.innerHTML = `<p class="error">Bedrijven niet geladen: ${esc(error.message)}</p>`;
    }
  };
  const companyOptions = (items, current, empty) => `<option value="">${esc(empty)}</option>${items.map(item =>
    `<option value="${esc(item.value)}" ${item.value === current ? 'selected' : ''}>${esc(item.label)} (${item.count})</option>`).join('')}`;
  const renderCompanyList = () => {
    const data = companies.data, f = companies.filters;
    const focus = document.activeElement?.id;
    $('companies-root').innerHTML = `
      <ul class="small muted">
        <li>${esc(data.rule)}</li>
        <li>Namen zijn eenvoudig samengevoegd: hoofdletters, "B.V.", "N.V." en dergelijke tellen niet mee. Twee schrijfwijzen van één bedrijf kunnen nog apart staan.</li>
        <li>Openen en zoeken start geen AI.</li>
      </ul>
      <div class="intake-filters" role="search">
        <label>Zoek bedrijf of technologie<input type="search" id="company-q" value="${esc(f.q)}" placeholder="bijv. Those Vegan Cowboys"></label>
        <label>Rol<select id="company-role">${companyOptions(data.facets.roles, f.role, 'Alle rollen')}</select></label>
        <label>Gebeurtenis<select id="company-event">${companyOptions(data.facets.event_types, f.event_type, 'Alle soorten')}</select></label>
        <label>Technologie<select id="company-tech">${companyOptions(data.facets.technologies, f.technology.toLowerCase() && data.facets.technologies.find(t => t.value.toLowerCase() === f.technology.toLowerCase())?.value, 'Alle technologie')}</select></label>
        <label>Sorteer<select id="company-sort">
          <option value="signals" ${f.sort === 'signals' ? 'selected' : ''}>meeste signalen</option>
          <option value="recent" ${f.sort === 'recent' ? 'selected' : ''}>laatste signaal</option>
          <option value="name" ${f.sort === 'name' ? 'selected' : ''}>naam</option></select></label>
      </div>
      <p class="small muted" role="status">${data.total} van ${data.all} Nederlandse organisaties.</p>
      ${data.items.length ? `<div class="proto-table company-table" role="table" aria-label="Nederlandse bedrijven">
        <div class="proto-row proto-head" role="row"><span role="columnheader">Bedrijf</span><span role="columnheader">Signalen</span><span role="columnheader">Laatste signaal</span><span role="columnheader">Technologie</span><span role="columnheader">Ontwikkelingen</span><span role="columnheader">Connecties</span></div>
        ${data.items.map(c => `<div class="proto-row" role="row">
          <span role="cell"><button type="button" class="link-button" data-company="${esc(c.key)}">${esc(c.name)}</button>${c.aliases.length ? `<span class="company-aliases">ook: ${esc(c.aliases.join(', '))}</span>` : ''}${c.main_role && c.main_role.value !== 'unknown' ? `<span class="small muted">${esc(c.main_role.label)}</span>` : ''}</span>
          <span role="cell">${c.signal_count}</span>
          <span role="cell" class="small">${esc(c.last_date ? dateNl(c.last_date) : 'datum onbekend')}</span>
          <span role="cell" class="small">${c.technologies.length ? esc(c.technologies.join(', ')) : '<span class="muted">niet genoemd</span>'}</span>
          <span role="cell">${c.development_count}</span>
          <span role="cell">${c.connection_count}</span>
        </div>`).join('')}
      </div>${data.total > data.items.length ? `<p class="small muted">De eerste ${data.items.length} staan hier. Zoek of filter om de rest te vinden.</p>` : ''}`
      : '<p>Geen Nederlandse organisaties gevonden met deze filters.</p>'}`;
    if (focus && $(focus)) { $(focus).focus(); if (focus === 'company-q') { const input = $(focus); input.setSelectionRange(input.value.length, input.value.length); } }
  };
  const renderCompanyDetail = company => {
    const connections = company.connections;
    $('companies-root').innerHTML = `
      <p><button type="button" class="secondary" data-company-back>← Terug naar de lijst</button></p>
      <h3 style="margin-bottom:.2rem">${esc(company.name)}</h3>
      ${company.aliases.length ? `<p class="company-aliases" style="margin:0">Ook geschreven als: ${esc(company.aliases.join(', '))}</p>` : ''}
      <div class="proto-tiles">
        <div class="proto-tile"><strong>${company.signal_count}</strong><span>signalen</span></div>
        <div class="proto-tile"><strong>${company.technologies.length}</strong><span>technologieën</span></div>
        <div class="proto-tile"><strong>${company.developments.filter(d => d.placement === 'akkoord').length}</strong><span>ontwikkelingen</span></div>
        <div class="proto-tile"><strong>${connections.length}</strong><span>connecties</span></div>
      </div>
      ${companyNetwork(company)}
      <div class="company-grid">
        <section><h4>Waarom Nederlands ${originLabel('', 'bronfeit')}</h4>
          <ul>${company.evidence.map(e => `<li>${e.passages.length ? e.passages.map(p => `<blockquote class="company-quote">${esc(p)}</blockquote>`).join('') : `<span class="small">${esc(e.reason)} Geen passage vastgelegd.</span>`}
            <span class="small muted">${signalTitleLink(e.signal_card_id, e.title)} · ${esc(e.date ? dateNl(e.date) : 'datum onbekend')}</span></li>`).join('')}</ul></section>
        <section><h4>Technologie ${originLabel('', 'bronfeit')}</h4>
          ${company.technologies.length ? `<ul>${company.technologies.map(t => `<li><button type="button" class="link-button" data-technology="${esc(t.key)}">${esc(t.term)}</button>
            <span class="small muted">${t.trl ? esc(trlText(t.trl)) : 'TRL onbekend'} · ${t.count}×</span></li>`).join('')}</ul>` : '<p class="small muted">Geen technologie genoemd in de signalen.</p>'}</section>
        <section><h4>Ontwikkelingen</h4>
          ${company.developments.length ? `<ul>${company.developments.map(d => `<li>${esc(d.title)} ${d.placement === 'akkoord' ? originLabel('mens', 'menselijk oordeel') : originLabel('ai', 'AI-voorstel')}
            <span class="small muted">${d.signals} signaal${d.signals === 1 ? '' : 'en'}</span></li>`).join('')}</ul>` : '<p class="small muted">Nog geen signaal van dit bedrijf onder een ontwikkeling geplaatst.</p>'}</section>
        <section><h4>Connecties ${originLabel('', 'afgeleide relatie')}</h4>
          <p class="small muted" style="margin:0">Samen genoemd in één gebeurtenis.</p>
          ${connections.length ? `<ul>${connections.slice(0, 25).map(c => { const link = c.links[0] || {};
            return `<li>${c.dutch ? `<button type="button" class="link-button" data-company="${esc(c.key)}">${esc(c.name)}</button>` : `<span class="small">${esc(c.name)}</span> <span class="small muted">(niet in NL-lijst)</span>`}
            <span class="small muted">${esc(eventLabel[link.event_type] || link.event_type || '')}${link.other_role && link.other_role !== 'unknown' ? ` · ${esc(roleLabel[link.other_role])}` : ''}${link.date ? ` · ${esc(dateNl(link.date))}` : ''}${c.count > 1 ? ` · ${c.count}×` : ''}</span></li>`; }).join('')}</ul>${connections.length > 25 ? `<p class="small muted">En ${connections.length - 25} meer.</p>` : ''}` : '<p class="small muted">Geen andere organisaties in dezelfde gebeurtenis.</p>'}</section>
      </div>
      <h4>Tijdlijn van signalen</h4>
      <ul class="proto-list">${company.timeline.map(s => `<li><span class="small muted">${esc(s.date ? dateNl(s.date) : 'datum onbekend')}${s.publisher ? ` · ${esc(s.publisher)}` : ''}</span><br>
        ${signalTitleLink(s.signal_card_id, s.title, s.url)}
        <br><span class="small muted">${s.roles.filter(r => r !== 'unknown').map(r => esc(roleLabel[r])).join(', ') || 'rol onbekend'} · ${s.events.map(e => esc(eventLabel[e.type] || e.type)).join(', ')}</span></li>`).join('')}</ul>`;
    $('companies-root').scrollIntoView({block: 'start'});
  };
  /* Netwerk rond één bedrijf: het bedrijf in het midden, organisaties uit dezelfde gebeurtenis en genoemde technologie eromheen.
     Een klik op een punt of lijn toont waar de relatie vandaan komt. */
  const network = {nodes: []};
  const shortLabel = text => text.length > 22 ? `${text.slice(0, 21)}…` : text;
  const companyNetwork = company => {
    const partners = company.connections.slice(0, 12).map(c => ({kind: c.dutch ? 'nl' : 'other', label: c.name, data: c}));
    const techs = company.technologies.slice(0, 6).map(t => ({kind: 'tech', label: t.term, data: t}));
    const nodes = [...partners, ...techs];
    network.nodes = nodes;
    if (!nodes.length) return '<section><h4>Netwerk</h4><p class="small muted">Geen andere organisaties of technologie in dezelfde gebeurtenis.</p></section>';
    const W = 760, H = 420, cx = W / 2, cy = H / 2 - 5;
    const placed = nodes.map((node, index) => {
      const angle = -Math.PI / 2 + (2 * Math.PI * index) / nodes.length;
      return {...node, index, x: cx + Math.cos(angle) * 290, y: cy + Math.sin(angle) * 160};
    });
    const shape = node => node.kind === 'tech'
      ? `<rect x="${node.x - 11}" y="${node.y - 11}" width="22" height="22" rx="5" fill="#e8f4fb" stroke="#4bcee7" stroke-width="2.5"></rect>`
      : `<circle cx="${node.x}" cy="${node.y}" r="11" fill="white" stroke="${node.kind === 'nl' ? '#154273' : '#9fb3c2'}" stroke-width="2.5"></circle>`;
    const title = node => node.kind === 'tech' ? `Technologie: ${node.label}` : `${node.label}${node.kind === 'nl' ? ' (Nederlands)' : ''}`;
    return `<section class="proto-panel" aria-labelledby="company-network-title">
      <h4 id="company-network-title" style="margin:.1rem 0 .3rem;color:var(--rvo-blue)">Netwerk</h4>
      <div class="net-legend"><span><i style="background:#154273"></i>dit bedrijf</span><span><i style="border:2.5px solid #154273"></i>Nederlandse organisatie</span><span><i style="border:2.5px solid #9fb3c2"></i>andere organisatie</span><span><i style="background:#e8f4fb;border:2.5px solid #4bcee7;border-radius:.2rem"></i>technologie</span><span>- - - samen genoemd in één gebeurtenis (afgeleide relatie)</span></div>
      <div class="net-scroll"><svg class="company-network" viewBox="0 0 ${W} ${H}" role="group" aria-label="Netwerk rond ${esc(company.name)}">
        ${placed.map(node => `<line class="${node.kind === 'tech' ? '' : 'derived'}" x1="${cx}" y1="${cy}" x2="${node.x}" y2="${node.y}"></line>`).join('')}
        <circle cx="${cx}" cy="${cy}" r="20" fill="#154273"></circle>
        <text x="${cx}" y="${cy + 36}" text-anchor="middle" style="font-weight:700">${esc(shortLabel(company.name))}</text>
        ${placed.map(node => `<g class="net-node" tabindex="0" role="button" data-net-node="${node.index}" aria-label="${esc(title(node))}"><title>${esc(title(node))}</title>
          <line x1="${cx}" y1="${cy}" x2="${node.x}" y2="${node.y}" stroke="transparent" stroke-width="12" style="pointer-events:stroke"></line>
          ${shape(node)}<text x="${node.x}" y="${node.y + (node.y < cy ? -18 : 26)}" text-anchor="middle">${esc(shortLabel(node.label))}</text></g>`).join('')}
      </svg></div>
      <div class="net-caption" id="net-caption" role="status">Klik op een punt of lijn voor de herkomst.</div>
      ${company.connections.length > 12 || company.technologies.length > 6 ? '<p class="small muted">Het netwerk toont de 12 vaakst genoemde organisaties en 6 technologieën. De lijsten hieronder zijn volledig.</p>' : ''}
    </section>`;
  };
  const selectNetworkNode = index => {
    const node = network.nodes[index];
    if (!node) return;
    document.querySelectorAll('.net-node').forEach(el => el.classList.toggle('selected', el.dataset.netNode === String(index)));
    const d = node.data;
    $('net-caption').innerHTML = node.kind === 'tech'
      ? `<strong>${esc(d.term)}</strong> ${originLabel('', 'bronfeit')} · ${d.trl ? esc(trlText(d.trl)) : 'TRL onbekend'} · ${d.count}× genoemd in dezelfde gebeurtenis.
         <button type="button" class="link-button" data-technology="${esc(d.key)}">Open technologie</button>`
      : `<strong>${esc(d.name)}</strong> ${originLabel('', 'afgeleide relatie')} · ${d.count}× samen genoemd.
         ${d.dutch ? `<button type="button" class="link-button" data-company="${esc(d.key)}">Open bedrijf</button>` : '<span class="muted">Niet in de lijst met Nederlandse organisaties.</span>'}
         <ul style="margin:.3rem 0 0;padding-left:1.1rem">${d.links.slice(0, 3).map(l => `<li>${signalTitleLink(l.signal_card_id, l.title)}
           <span class="muted">· ${esc(eventLabel[l.event_type] || l.event_type)}${l.other_role !== 'unknown' ? ` · ${esc(roleLabel[l.other_role])}` : ''}${l.date ? ` · ${esc(dateNl(l.date))}` : ''}</span></li>`).join('')}</ul>`;
  };
  document.addEventListener('click', event => {
    const node = event.target.closest('[data-net-node]');
    if (node) selectNetworkNode(Number(node.dataset.netNode));
  });
  document.addEventListener('keydown', event => {
    const node = event.target.closest?.('[data-net-node]');
    if (node && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); selectNetworkNode(Number(node.dataset.netNode)); }
  });

  const openCompany = async key => {
    $('companies-root').innerHTML = '<p class="status-line" role="status">Bedrijf laden...</p>';
    try {
      const data = await api(`/api/research/companies/${encodeURIComponent(key)}`);
      companies.detail = key;
      renderCompanyDetail(data.company);
    } catch (error) {
      $('companies-root').innerHTML = `<p><button type="button" class="secondary" data-company-back>← Terug naar de lijst</button></p><p class="error">${esc(error.message)}</p>`;
    }
  };
  document.addEventListener('click', event => {
    const company = event.target.closest('[data-company]');
    if (company) {
      if (!company.closest('#companies-root')) showDbTab('bedrijven');
      openCompany(company.dataset.company);
      return;
    }
    const tech = event.target.closest('[data-technology]');
    if (tech) {
      if (!tech.closest('#technologies-root')) showDbTab('technologie');
      openTechnology(tech.dataset.technology);
      return;
    }
    if (event.target.closest('[data-company-back]')) { companies.detail = null; companies.data ? renderCompanyList() : loadCompanies(); }
  });
  document.addEventListener('change', event => {
    const map = {'company-role': 'role', 'company-event': 'event_type', 'company-tech': 'technology', 'company-sort': 'sort'};
    if (!map[event.target.id]) return;
    companies.filters[map[event.target.id]] = event.target.value;
    loadCompanies();
  });
  document.addEventListener('input', event => {
    if (event.target.id !== 'company-q') return;
    companies.filters.q = event.target.value;
    clearTimeout(companies.timer);
    companies.timer = setTimeout(loadCompanies, 250);
  });

  /* ---------------------------------------------------------------- Database: technologie bij Nederlandse bedrijven */
  const technologies = {data: null, filters: {q: '', sort: 'companies'}, detail: null, timer: null};
  const trlRange = t => t.trl_min ? (t.trl_min === t.trl_max ? `TRL ${t.trl_min}` : `TRL ${t.trl_min}–${t.trl_max}`) : 'onbekend';
  const loadTechnologies = async () => {
    const params = new URLSearchParams({limit: '200'});
    Object.entries(technologies.filters).forEach(([key, value]) => { if (value) params.set(key, value); });
    try {
      technologies.data = await api(`/api/research/technologies?${params}`);
      if (!technologies.detail) renderTechnologyList();
    } catch (error) {
      $('technologies-root').innerHTML = `<p class="error">Technologie niet geladen: ${esc(error.message)}</p>`;
    }
  };
  const renderTechnologyList = () => {
    const data = technologies.data, f = technologies.filters;
    const focus = document.activeElement?.id;
    $('technologies-root').innerHTML = `
      <ul class="small muted">
        <li>${esc(data.rule)}</li>
        <li>TRL komt uit de signaalkaart. Per bedrijf telt de laatst genoemde TRL.</li>
        <li>Termen zijn eenvoudig samengevoegd: hoofdletters en leestekens tellen niet mee. Engelse en Nederlandse termen staan nog apart.</li>
      </ul>
      <div class="intake-filters" role="search">
        <label>Zoek technologie of bedrijf<input type="search" id="technology-q" value="${esc(f.q)}" placeholder="bijv. precisiefermentatie"></label>
        <label>Sorteer<select id="technology-sort">
          <option value="companies" ${f.sort === 'companies' ? 'selected' : ''}>meeste bedrijven</option>
          <option value="signals" ${f.sort === 'signals' ? 'selected' : ''}>meeste signalen</option>
          <option value="recent" ${f.sort === 'recent' ? 'selected' : ''}>laatste signaal</option>
          <option value="name" ${f.sort === 'name' ? 'selected' : ''}>naam</option></select></label>
      </div>
      <p class="small muted" role="status">${data.total} van ${data.all} technologieën.</p>
      ${data.items.length ? `<div class="proto-table tech-table" role="table" aria-label="Technologie bij Nederlandse bedrijven">
        <div class="proto-row proto-head" role="row"><span role="columnheader">Technologie</span><span role="columnheader">Bedrijven</span><span role="columnheader">Signalen</span><span role="columnheader">TRL</span><span role="columnheader">Onder meer</span><span role="columnheader">Laatste signaal</span></div>
        ${data.items.map(t => `<div class="proto-row" role="row">
          <span role="cell"><button type="button" class="link-button" data-technology="${esc(t.key)}">${esc(t.term)}</button>${t.aliases.length ? `<span class="company-aliases">ook: ${esc(t.aliases.join(', '))}</span>` : ''}</span>
          <span role="cell">${t.company_count}</span>
          <span role="cell">${t.signal_count}</span>
          <span role="cell" class="small">${esc(trlRange(t))}</span>
          <span role="cell" class="small">${esc(t.companies.join(', '))}</span>
          <span role="cell" class="small">${esc(t.last_date ? dateNl(t.last_date) : 'datum onbekend')}</span>
        </div>`).join('')}
      </div>` : '<p>Geen technologie gevonden. Een signaalkaart moet de technologie noemen in dezelfde gebeurtenis als een Nederlands bedrijf.</p>'}`;
    if (focus && $(focus)) { $(focus).focus(); if (focus === 'technology-q') { const input = $(focus); input.setSelectionRange(input.value.length, input.value.length); } }
  };
  const renderTechnologyDetail = t => {
    const levels = ['1', '2', '3', '4', '5', '6', '7', '8', '9', 'onbekend'];
    const most = Math.max(1, ...levels.map(level => t.trl_levels[level]));
    $('technologies-root').innerHTML = `
      <p><button type="button" class="secondary" data-technology-back>← Terug naar de lijst</button></p>
      <h3 style="margin-bottom:.2rem">${esc(t.term)}</h3>
      ${t.aliases.length ? `<p class="company-aliases" style="margin:0">Ook geschreven als: ${esc(t.aliases.join(', '))}</p>` : ''}
      <div class="proto-tiles">
        <div class="proto-tile"><strong>${t.company_count}</strong><span>Nederlandse bedrijven</span></div>
        <div class="proto-tile"><strong>${t.signal_count}</strong><span>signalen</span></div>
        <div class="proto-tile"><strong>${t.developments.filter(d => d.placement === 'akkoord').length}</strong><span>ontwikkelingen</span></div>
      </div>
      <div class="company-grid">
        <section><h4>TRL per bedrijf ${originLabel('', 'bronfeit')}</h4>
          <div class="trl-bars" role="img" aria-label="Aantal bedrijven per TRL: ${esc(levels.map(level => `${level === 'onbekend' ? 'onbekend' : `TRL ${level}`} ${t.trl_levels[level]}`).join(', '))}">
            ${levels.map(level => `<span class="${level === 'onbekend' ? 'unknown' : ''}">${t.trl_levels[level] || ''}<i style="height:${(t.trl_levels[level] / most) * 80}%"></i><b>${level === 'onbekend' ? '?' : level}</b></span>`).join('')}
          </div>
          <p class="small muted" style="margin:0">Aantal bedrijven per TRL. ? = onbekend.</p></section>
        <section><h4>Bedrijven</h4>
          <ul>${t.companies.map(c => `<li><button type="button" class="link-button" data-company="${esc(c.key)}">${esc(c.name)}</button>
            <span class="small muted">${c.trl ? esc(trlText(c.trl)) : 'TRL onbekend'}${c.date ? ` · ${esc(dateNl(c.date))}` : ''} · ${c.signals} signaal${c.signals === 1 ? '' : 'en'}</span></li>`).join('')}</ul></section>
        <section><h4>TRL in de tijd</h4>
          ${t.trl_points.length ? `<ul>${t.trl_points.map(p => `<li><span class="small muted">${esc(p.date ? dateNl(p.date) : 'datum onbekend')}</span> ${esc(p.company)}: <strong>${esc(trlText(p.trl))}</strong></li>`).join('')}</ul>` : '<p class="small muted">Geen TRL genoemd in de signalen.</p>'}</section>
        <section><h4>Ontwikkelingen</h4>
          ${t.developments.length ? `<ul>${t.developments.map(d => `<li>${esc(d.title)} ${d.placement === 'akkoord' ? originLabel('mens', 'menselijk oordeel') : originLabel('ai', 'AI-voorstel')}
            <span class="small muted">${d.signals} signaal${d.signals === 1 ? '' : 'en'}</span></li>`).join('')}</ul>` : '<p class="small muted">Nog geen signaal met deze technologie onder een ontwikkeling geplaatst.</p>'}</section>
      </div>
      <h4>Tijdlijn van signalen</h4>
      <ul class="proto-list">${t.timeline.map(s => `<li><span class="small muted">${esc(s.date ? dateNl(s.date) : 'datum onbekend')}${s.publisher ? ` · ${esc(s.publisher)}` : ''}</span><br>
        ${signalTitleLink(s.signal_card_id, s.title, s.url)}<br><span class="small muted">${esc(s.companies.join(', '))}</span></li>`).join('')}</ul>`;
    $('technologies-root').scrollIntoView({block: 'start'});
  };
  const openTechnology = async key => {
    $('technologies-root').innerHTML = '<p class="status-line" role="status">Technologie laden...</p>';
    try {
      const data = await api(`/api/research/technologies/${encodeURIComponent(key)}`);
      technologies.detail = key;
      renderTechnologyDetail(data.technology);
    } catch (error) {
      $('technologies-root').innerHTML = `<p><button type="button" class="secondary" data-technology-back>← Terug naar de lijst</button></p><p class="error">${esc(error.message)}</p>`;
    }
  };
  document.addEventListener('click', event => {
    if (event.target.closest('[data-technology-back]')) { technologies.detail = null; technologies.data ? renderTechnologyList() : loadTechnologies(); }
  });
  document.addEventListener('change', event => {
    if (event.target.id !== 'technology-sort') return;
    technologies.filters.sort = event.target.value;
    loadTechnologies();
  });
  document.addEventListener('input', event => {
    if (event.target.id !== 'technology-q') return;
    technologies.filters.q = event.target.value;
    clearTimeout(technologies.timer);
    technologies.timer = setTimeout(loadTechnologies, 250);
  });

  /* Inname: de radar haalt alle actieve feeds op en bepaalt de scope met vaste regels. */
  const RESCORE_DAYS = 90;  // twijfel van de laatste 3 maanden
  const ownIntakeTypes = {rss: 'RSS-feed', europepmc: 'Europe PMC (API)', tweedekamer: 'Tweede Kamer (API)'};
  const ownIntakeStatus = {succeeded: 'gelukt', partial: 'deels gelukt', failed: 'mislukt', nothing_to_do: 'geen feeds', running: 'bezig'};
  const dateTimeNl = value => value ? new Date(value).toLocaleString('nl-NL', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}) : 'onbekend';
  const loadOwnIntake = async () => {
    const box = $('own-intake-panel');
    if (!box) return;
    try {
      const data = await api('/api/research/own-intake');
      const last = data.runs[0];
      const byFeed = Object.fromEntries((last?.feeds || []).map(f => [f.source_id, f]));
      const feedItem = f => {
        const run = byFeed[f.id];
        const stored = data.articles.per_feed[f.id] || {articles: 0, in_scope: 0};
        return `<li><button type="button" class="link-button" data-intake-feed="${esc(f.id)}">${esc(f.name || f.id)}</button>
            <span class="small muted">${esc(intake.categoryLabels[f.category] || f.category)} · ${esc(ownIntakeTypes[f.type] || f.type)} · ${stored.articles} ${stored.articles === 1 ? 'artikel' : 'artikelen'} · ${stored.in_scope} binnen scope${run && run.status !== 'failed' ? ` · laatste keer ${run.fetched} gelezen, ${run.new} nieuw` : ''}${run?.truncated ? ` · niet alles opgehaald: ${esc(run.truncated)}` : ''}${run?.warning ? ` · ${esc(run.warning)}` : ''}</span>
            ${run?.status === 'failed' ? `<span class="small error">Laatste keer mislukt: ${esc(run.error || 'onbekende fout')}</span>` : ''}</li>`;
      };
      box.innerHTML = `
        <h3 id="own-intake-title">Nieuwe artikelen ophalen</h3>
        <ul class="small muted">
          <li>De knop haalt alle bronnen nu op, buiten de vaste ochtendronde om.</li>
          <li>De scope volgt de vaste regels (${esc(data.scope_config_version)}). Dit is geen AI.</li>
          <li>Ophalen start geen signaalkaart. De dagelijkse verwerking pakt nieuwe artikelen binnen scope op.</li>
        </ul>
        <div class="actions"><button type="button" id="own-intake-run">Haal nieuwe artikelen op</button></div>
        <p id="own-intake-status" class="status-line" role="status" aria-live="polite">${last ? `Laatste keer: ${esc(dateTimeNl(last.started_at))} · ${esc(ownIntakeStatus[last.status] || last.status)}${last.totals && last.status !== 'running' ? ` · ${last.totals.fetched || 0} gelezen, ${last.totals.new || 0} nieuw, ${last.totals.updated || 0} gewijzigd, ${last.totals.in_scope || 0} daarvan binnen scope` : ''}` : 'Nog niet opgehaald.'}</p>
        <details id="own-intake-rescore" ${keepOpen('own-intake-rescore')}><summary>Twijfel opnieuw beoordelen met de huidige regels</summary>
          <ul class="small muted">
            <li>Nieuwe scoperegels gelden alleen voor nieuwe artikelen. Hier pas je ze toe op opgeslagen twijfel-artikelen van de laatste ${RESCORE_DAYS} dagen.</li>
            <li>Eerst tellen. Pas na "Zet binnen scope" verandert er iets; de dagelijkse verwerking maakt daarna signaalkaarten (alleen artikelen jonger dan haar leeftijdsgrens).</li>
          </ul>
          <div class="actions"><button type="button" id="own-intake-rescore-count">Tel</button></div>
          <div id="own-intake-rescore-result" class="small" role="status" aria-live="polite"></div>
        </details>
        <ul class="proto-list">${data.feeds.map(feedItem).join('')}</ul>`;
    } catch (error) {
      box.innerHTML = `<p class="small muted">Eigen inname niet geladen: ${esc(error.message)}</p>`;
    }
  };
  document.addEventListener('click', async event => {
    if (!['own-intake-rescore-count', 'own-intake-rescore-apply'].includes(event.target.id)) return;
    const button = event.target;
    const box = $('own-intake-rescore-result');
    const apply = button.id === 'own-intake-rescore-apply';
    button.disabled = true;
    box.textContent = apply ? 'Scope bijwerken...' : 'Tellen...';
    try {
      if (!apply) {
        const data = await api('/api/research/own-intake/rescore', {days: RESCORE_DAYS});
        box.innerHTML = data.count
          ? `<p>${data.count} twijfel-${data.count === 1 ? 'artikel valt' : 'artikelen vallen'} nu binnen scope (${esc(data.scope_config_version)}).</p>
             <ul>${data.articles.map(a => `<li>${esc(a.published_at)} · ${esc(a.title || a.article_key)} <span class="muted">(${esc(a.source_id)})</span></li>`).join('')}</ul>
             <div class="actions"><button type="button" id="own-intake-rescore-apply">Zet binnen scope</button></div>`
          : '<p>Geen twijfel-artikelen die nu binnen scope vallen.</p>';
        return;
      }
      const started = await api('/api/research/own-intake/rescore', {days: RESCORE_DAYS, apply: true});
      if (started.status !== 'queued') { box.textContent = started.message || 'Niet gestart.'; return; }
      const result = await pollJob(started.job_id);
      const sync = result.sync?.status === 'stored' ? 'Bronvoorraad bijgewerkt.' : `Bronvoorraad niet bijgewerkt: ${result.sync?.error || 'onbekend'}.`;
      box.textContent = `Klaar: ${result.rescore.count} artikelen binnen scope gezet. ${sync}`;
    } catch (error) {
      box.textContent = `Mislukt: ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });
  document.addEventListener('click', async event => {
    if (event.target.id !== 'own-intake-run') return;
    const button = event.target;
    const status = $('own-intake-status');
    button.disabled = true;
    status.textContent = 'Ophalen starten...';
    try {
      const started = await api('/api/research/own-intake', {});
      if (started.status !== 'queued') { status.textContent = started.message || 'Niet gestart.'; return; }
      const result = await pollJob(started.job_id, job => { status.textContent = `Bron ${job.progress.done} van ${job.progress.total} opgehaald${job.progress.failed ? ` · ${job.progress.failed} mislukt` : ''}.`; });
      const t = result.intake.totals;
      const sync = result.sync?.status === 'stored' ? 'Bronvoorraad bijgewerkt.' : `Bronvoorraad niet bijgewerkt: ${result.sync?.error || 'onbekend'}.`;
      const message = `Klaar: ${t.fetched} artikelen gelezen, ${t.new} nieuw, ${t.updated} gewijzigd, ${t.in_scope} daarvan binnen scope. ${sync}`;
      await loadSourceOverview({keepScroll: true});
      if ($('own-intake-status')) $('own-intake-status').textContent = message;
    } catch (error) {
      status.textContent = `Ophalen mislukt: ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });

  document.addEventListener('change', event => {
    const box = event.target.closest('[data-intake-proef]');
    if (box) { intake.proef = box.checked; saveIntakeState(); $('intake-list-panel')?.classList.toggle('hide-proef', !box.checked); }
  });
  const syncFilterInputs = () => {
    document.querySelectorAll('[data-intake-select]').forEach(input => {
      const value = intake.filters[input.dataset.intakeSelect] || '';
      if (input.type === 'checkbox') input.checked = Boolean(value);
      else if (input.tagName === 'SELECT' && ![...input.options].some(o => o.value === value)) input.value = '';
      else input.value = value;
    });
    const names = {category: 'soort', scope: 'scope', jev: 'Jev', labelled: 'label', q: 'zoek'};
    const active = Object.entries(intake.filters).filter(([, v]) => v).map(([k, v]) => k === 'reason' ? reasonLabel(v) : k === 'source_id' ? `bron ${intake.feedNames[v] || v}` : k === 'arrived_on' ? `binnengekomen op ${longDay(v)}` : k === 'disagree' ? 'alleen verschil' : k === 'category' ? `soort: ${intake.categoryLabels[v] || v}` : `${names[k] || k}: ${scopeLabels[v] || v}`);
    if ($('intake-active-filters')) $('intake-active-filters').textContent = active.length ? `Filter: ${active.join(' · ')}` : '';
  };

  const TRIAGE_BADGES = {haakt_aan: ['blue', 'relevant signaal'], onvoldoende_informatie: ['', 'signaal: twijfel'], geen_aansluiting_aangetoond: ['', 'signaal: niet relevant']};
  const triageBadge = outcome => (b => b ? ` <span class="badge ${b[0]}">${b[1]}</span>` : '')(TRIAGE_BADGES[outcome]);
  // Boven de lijst: scope als schakelaar en blokjes per bron, met aantallen uit de huidige keuze.
  const renderIntakeFacets = facets => {
    const scopes = facets?.scopes || {};
    const all = Object.values(scopes).reduce((sum, n) => sum + n, 0);
    const picks = [['', 'Alles', all], ['in_scope', 'Binnen scope', scopes.in_scope || 0], ['borderline', 'Twijfel', scopes.borderline || 0], ['out_of_scope', 'Buiten scope', scopes.out_of_scope || 0]];
    const current = intake.filters.scope || '';
    if ($('intake-scope-switch')) $('intake-scope-switch').innerHTML = picks.map(([value, label, n]) => `<button type="button" class="scope-pick scope-pick-${value || 'all'}${current === value ? ' active' : ''}" data-intake-scope-pick="${value}" aria-pressed="${current === value}">${label} <b>${n}</b></button>`).join('');
    const sources = facets?.sources || [];
    const max = Math.max(1, ...sources.map(x => x.count));
    if ($('intake-source-blocks')) $('intake-source-blocks').innerHTML = sources.length ? `<span class="small muted">Waar komen ze vandaan?</span>${sources.slice(0, 30).map(x => {
      const feed = (intake.overview?.feeds || []).find(f => f.source_id === x.source_id) || {};
      return `<button type="button" class="source-block${intake.filters.source_id === x.source_id ? ' active' : ''}" data-intake-source-pick="${esc(x.source_id)}" title="${esc(`${intake.feedNames[x.source_id] || x.source_id}: ${x.count} artikelen`)}"><i class="mix-dot" style="background:${categoryColor(feed.category)}"></i>${esc(intake.feedNames[x.source_id] || x.source_id)} <b>${x.count}</b><span class="source-block-fill" style="width:${Math.round((x.count / max) * 100)}%"></span></button>`;
    }).join('')}${sources.length > 30 ? `<span class="small muted">en ${sources.length - 30} andere bronnen</span>` : ''}` : '';
  };
  const articleItem = a => {
    const v3 = a.v3 || {};
    const terms = Object.entries(v3.term_hits || {}).map(([k, list]) => `<span class="triage-id${k.includes('exclusion') ? ' excl' : ''}" title="${esc(termLabels[k] || k)}">${esc(termLabels[k] || k)}: ${esc(list.join(', '))}</span>`).join(' ');
    const jev = a.jev;
    const probs = jev ? Object.entries(jev.domain_probabilities || {}).sort((x, y) => y[1] - x[1]).map(([k, p]) => `${esc(domainLabels[k] || k)} ${num2(p)}`).join(' · ') : '';
    return `<li class="intake-item${a.disagreement ? ' disagree' : ''}" data-record-key="${esc(a.record_key)}">
      <div class="intake-item-head"><span class="small muted">Binnen ${esc(a.arrived_at ? dateTimeNl(a.arrived_at) : 'onbekend')} · gepubliceerd ${esc(a.published_at || 'onbekend')} · <button type="button" class="link-button inline" data-intake-feed="${esc(a.source_id)}">${esc(a.feed_name)}</button> · ${esc(intake.categoryLabels[a.category] || a.category)}</span>
        <span><button type="button" class="link-button article-title" data-intake-article="${esc(a.record_key)}">${esc(a.title || a.record_key)}</button>${a.url ? ` <a class="small" href="${esc(a.url)}" target="_blank" rel="noopener" aria-label="Open origineel artikel">origineel ↗</a>` : ''}${a.signal_card_id ? ` <button type="button" class="link-button small" data-open-signal-card="${esc(a.signal_card_id)}">signaalkaart</button>` : ''}${triageBadge(a.triage_outcome)}</span></div>
      <div class="intake-verdicts">
        <div>${scopeBadge(a.v3_raw_status, 'Regel')} <span class="small"><strong>Waarom:</strong> <button type="button" class="link-button" data-intake-filter="reason" data-value="${esc(a.reason_key)}" title="Toon alle artikelen met deze reden">${esc(reasonLabel(a.reason_key))}</button>${v3.score != null ? ` · score ${num2(v3.score)}` : ''}</span>${terms ? `<div class="triage-line">${terms}</div>` : ''}</div>
        <div>${jev ? `${scopeBadge(jev.scope_status, 'Jev')} <span class="small">${esc(domainLabels[jev.domain_label] || jev.domain_label)} (${num2(jev.domain_probability)}) · medisch ${num2(jev.red_share)} · NL ${num2(jev.nl_relevance)}</span><div class="small muted">${probs}</div><div class="small muted">${esc(jev.reason || '')} <button type="button" class="link-button small" data-intake-run="${esc(jev.run_id)}">modelinvoer</button></div>` : `<span class="small muted">Nog geen Jev-oordeel.</span> ${intake.procedure?.configured && !intake.readOnly ? `<button type="button" class="secondary small-button" data-intake-single="${esc(a.record_key)}">Vraag Jev</button>` : ''}`}
          ${a.disagreement ? '<span class="badge">verschil</span>' : ''} ${a.jev ? `<span class="small muted">Route B: ${esc(scopeLabels[a.combined_scope] || a.combined_scope)}</span>` : ''}</div>
        <div class="intake-label">${a.label ? `<span class="badge human">label: ${esc(domainLabels[a.label.domain_label])}</span> ` : ''}
          ${intake.readOnly ? '' : `<select data-intake-label-select aria-label="Domeinlabel"><option value="">Label kiezen</option>${Object.entries(domainLabels).map(([k, v]) => `<option value="${k}" ${a.label?.domain_label === k ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>
          <button type="button" class="secondary small-button" data-intake-label-save="${esc(a.record_key)}" data-jev-run="${esc(jev?.run_id || '')}">Label opslaan</button>`}</div>
      </div>
      <div class="intake-run" hidden></div>
    </li>`;
  };

  const loadIntakeArticles = async (keepPosition = false) => {
    const box = $('intake-articles');
    if (!box) return;
    if (!keepPosition) intake.offset = 0;
    syncFilterInputs();
    const params = new URLSearchParams({limit: '50', offset: String(intake.offset), sort: intake.sort});
    if (intake.period !== 'all') {
      const today = new Date();
      const start = new Date(today);
      start.setDate(today.getDate() - 2);
      const localDate = value => `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(value.getDate()).padStart(2, '0')}`;
      params.set('date_from', localDate(start));
      params.set('date_to', localDate(today));
    }
    Object.entries(intake.filters).forEach(([k, v]) => { if (v) params.set(k, v); });
    const data = await api(`/api/research/intake-articles?${params}`);
    const pager = `<div class="intake-pager"><span class="small muted">${data.total} artikelen · ${data.total ? intake.offset + 1 : 0}–${Math.min(intake.offset + 50, data.total)}</span>
      <button type="button" class="secondary small-button" data-intake-page="-1" ${intake.offset ? '' : 'disabled'}>Vorige</button>
      <button type="button" class="secondary small-button" data-intake-page="1" ${intake.offset + 50 < data.total ? '' : 'disabled'}>Volgende</button>
      <span class="small muted">Bijgewerkt ${new Date().toLocaleTimeString('nl-NL')}</span></div>`;
    renderIntakeFacets(data.facets);
    box.innerHTML = `${pager}<ul class="proto-list intake-list">${data.articles.map(articleItem).join('') || '<li>Geen artikelen voor deze keuze.</li>'}</ul>`;
    intake.listHtml = box.innerHTML;
  };

  const loadPublisherTable = async () => {
    const data = await api('/api/research/source-overview');
    $('bronnen-publishers').innerHTML = `
      <div class="proto-table" role="table" aria-label="Artikelen per bron">
        <div class="proto-row proto-head" role="row"><span role="columnheader">Bron</span><span role="columnheader">Artikelen</span><span role="columnheader">Afbakening</span><span role="columnheader">Signaalkaart</span><span role="columnheader">Periode</span></div>
        ${data.publishers.map(p => `<div class="proto-row" role="row"><span role="cell"><button type="button" class="link-button" data-source-publisher="${esc(p.publisher)}">${esc(host(p.publisher))}</button><span class="small muted">${p.feeds.length} feed${p.feeds.length === 1 ? '' : 's'}</span></span><span role="cell">${p.articles}</span><span role="cell">${scopeBar(p.scope)}<span class="small muted">${p.scope.in_scope} binnen · ${p.scope.borderline} twijfel · ${p.scope.out_of_scope} buiten</span></span><span role="cell">${p.with_card}</span><span role="cell" class="small muted">${esc(monthSpan(p.first_published, p.last_published))}</span></div>`).join('')}
      </div>`;
  };
  const loadSourceArticles = async (publisher, scope = '', hasCard = '') => {
    const panel = $('bronnen-articles');
    panel.hidden = false;
    panel.innerHTML = `<h3>${esc(host(publisher))}</h3><p class="status-line">Artikelen laden...</p>`;
    const params = new URLSearchParams({publisher, limit: '100'});
    if (scope) params.set('scope', scope);
    if (hasCard) params.set('has_card', hasCard);
    const data = await api(`/api/research/source-articles?${params}`);
    panel.innerHTML = `
      <div class="proto-panel-head"><h3>${esc(host(publisher))} · ${data.total} artikelen</h3>
        <label>Afbakening <select data-article-scope>${['', 'in_scope', 'borderline', 'out_of_scope', 'unknown'].map(v => `<option value="${v}" ${v === scope ? 'selected' : ''}>${v ? scopeLabels[v] : 'alle'}</option>`).join('')}</select></label>
        <label>Signaalkaart <select data-article-card><option value="">alle</option><option value="yes" ${hasCard === 'yes' ? 'selected' : ''}>wel</option><option value="no" ${hasCard === 'no' ? 'selected' : ''}>niet</option></select></label></div>
      <ul class="proto-list">${data.articles.map(a => `<li><span class="small muted">${esc(a.published_at || '?')}</span> <button type="button" class="link-button article-title" data-intake-article="${esc(a.record_key)}">${esc(a.title || a.record_key)}</button>${a.url ? ` <a class="small" href="${esc(a.url)}" target="_blank" rel="noopener" aria-label="Open origineel artikel">origineel ↗</a>` : ''} <span class="badge ${a.scope_status === 'in_scope' ? 'blue' : ''}">${esc(scopeLabels[a.scope_status] || a.scope_status)}</span>${a.signal_card_id ? ` <a class="badge blue" href="${esc(signalPageHref(a.signal_card_id))}" target="_blank" rel="noopener" title="Open het signaal in een nieuw tabblad">signaalkaart ↗</a>` : ''}${a.scope_reason ? `<br><span class="small muted">${esc(a.scope_reason)}</span>` : ''}</li>`).join('') || '<li>Geen artikelen voor deze keuze.</li>'}</ul>`;
    panel.dataset.publisher = publisher;
    panel.scrollIntoView({block: 'start', behavior: 'smooth'});
  };

  const showIntakeError = error => { const box = $('intake-articles'); if (box) box.insertAdjacentHTML('afterbegin', `<p class="error">${esc(error.message)}</p>`); };
  const startIntakeLive = enabled => {
    clearInterval(intake.live);
    intake.live = enabled ? setInterval(() => {
      if (document.body.dataset.view !== 'bronnen' || document.hidden) return;
      loadIntakeArticles(true).catch(showIntakeError);
    }, 10 * 60 * 1000) : null;
  };
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-source-publisher]');
    if (button) loadSourceArticles(button.dataset.sourcePublisher).catch(error => { $('bronnen-articles').innerHTML = `<p class="error">${esc(error.message)}</p>`; });
    const filter = event.target.closest('[data-intake-filter]');
    if (filter) {
      const same = intake.filters[filter.dataset.intakeFilter] === filter.dataset.value && Object.keys(intake.filters).filter(k => intake.filters[k]).length === 1;
      intake.filters = same ? {} : {[filter.dataset.intakeFilter]: filter.dataset.value};
      if (filter.dataset.scope && !same) intake.filters.scope = filter.dataset.scope;
      saveIntakeState();
      loadIntakeArticles().then(() => $('intake-list-panel').scrollIntoView({block: 'start', behavior: 'smooth'})).catch(showIntakeError);
    }
    const scopePick = event.target.closest('[data-intake-scope-pick]');
    if (scopePick) { intake.filters.scope = scopePick.dataset.intakeScopePick; saveIntakeState(); loadIntakeArticles().catch(showIntakeError); }
    const sourcePick = event.target.closest('[data-intake-source-pick]');
    if (sourcePick) {
      const id = sourcePick.dataset.intakeSourcePick;
      intake.filters.source_id = intake.filters.source_id === id ? '' : id;
      saveIntakeState();
      loadIntakeArticles().catch(showIntakeError);
    }
    if (event.target.id === 'intake-clear') { intake.filters = {}; saveIntakeState(); loadIntakeArticles().catch(showIntakeError); }
    const page = event.target.closest('[data-intake-page]');
    if (page) { intake.offset = Math.max(0, intake.offset + Number(page.dataset.intakePage) * 50); loadIntakeArticles(true).catch(showIntakeError); }
    const batch = event.target.closest('[data-intake-batch]');
    if (batch) {
      const status = $('intake-batch-status');
      const selection = batch.dataset.intakeBatch;
      document.querySelectorAll('[data-intake-batch]').forEach(b => { b.disabled = true; });
      status.textContent = 'Batch starten...';
      try {
        const started = await api('/api/research/intake/jev-batch', {selection, limit: selection === 'proefset' ? 150 : 100});
        if (started.status === 'empty' || started.status === 'busy') { status.textContent = started.message; return; }
        const result = await pollJob(started.job_id, job => { status.textContent = `Jev beoordeelt ${job.progress.done} van ${job.progress.total} artikelen${job.progress.failed ? ` · ${job.progress.failed} mislukt` : ''}.`; });
        status.textContent = `Klaar: ${result.scored.length} beoordeeld, ${result.model_calls} modelaanroepen, ${result.failed.length} mislukt${result.not_started ? `, ${result.not_started} niet gestart` : ''}.${result.failed[0] ? ` Eerste fout: ${result.failed[0].error}` : ''}`;
        await loadSourceOverview({keepScroll: true});
        $('intake-batch-status').textContent = status.textContent;
      } catch (error) {
        status.textContent = `Batch mislukt: ${error.message}`;
      } finally {
        document.querySelectorAll('[data-intake-batch]').forEach(b => { b.disabled = !intake.procedure?.configured; });
      }
    }
    const single = event.target.closest('[data-intake-single]');
    if (single) {
      single.disabled = true; single.textContent = 'Jev beoordeelt...';
      try {
        await api('/api/research/intake/jev', {record_key: single.dataset.intakeSingle});
        await loadIntakeArticles(true);
      } catch (error) { single.disabled = false; single.textContent = 'Vraag Jev'; showIntakeError(error); }
    }
    const save = event.target.closest('[data-intake-label-save]');
    if (save) {
      const item = save.closest('.intake-item');
      const value = item.querySelector('[data-intake-label-select]').value;
      if (!value) { save.textContent = 'Kies eerst een label'; return; }
      save.disabled = true;
      try {
        const body = {record_key: save.dataset.intakeLabelSave, domain_label: value};
        if (save.dataset.jevRun) body.jev_run_id = save.dataset.jevRun;
        await api('/api/research/intake/labels', body);
        await loadIntakeArticles(true);
      } catch (error) { save.disabled = false; showIntakeError(error); }
    }
    const run = event.target.closest('[data-intake-run]');
    if (run) {
      const target = run.closest('.intake-item').querySelector('.intake-run');
      if (!target.hidden) { target.hidden = true; return; }
      target.hidden = false;
      target.innerHTML = '<p class="small muted">Modelinvoer laden...</p>';
      try {
        const data = await api(`/api/research/intake/jev-runs/${encodeURIComponent(run.dataset.intakeRun)}`);
        target.innerHTML = `<p class="small muted">Run ${esc(data.run_id)} · ${esc(data.model_id)} · ${esc(data.created_at)} · kosten $${esc(data.cost_usd ?? 'onbekend')}</p><h5>Modelinvoer</h5><pre>${esc(JSON.stringify(data.frozen_input?.request, null, 2))}</pre><h5>Ruw antwoord</h5><pre>${esc(JSON.stringify(data.raw_response, null, 2))}</pre>`;
      } catch (error) { target.innerHTML = `<p class="error">${esc(error.message)}</p>`; }
    }
  });
  let searchTimer = null;
  document.addEventListener('input', event => {
    if (event.target.matches('input[data-intake-select="q"]')) {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => { intake.filters.q = event.target.value.trim(); saveIntakeState(); loadIntakeArticles().catch(showIntakeError); }, 350);
    }
  });
  document.addEventListener('change', event => {
    if (event.target.matches('[data-article-scope], [data-article-card]')) {
      const panel = $('bronnen-articles');
      loadSourceArticles(panel.dataset.publisher, panel.querySelector('[data-article-scope]').value, panel.querySelector('[data-article-card]').value).catch(error => { panel.innerHTML = `<p class="error">${esc(error.message)}</p>`; });
    }
    if (event.target.id === 'intake-period') { intake.period = event.target.value; saveIntakeState(); loadIntakeArticles().catch(showIntakeError); }
    if (event.target.id === 'intake-sort') { intake.sort = event.target.value; saveIntakeState(); loadIntakeArticles().catch(showIntakeError); }
    if (event.target.matches('[data-intake-select]') && event.target.dataset.intakeSelect !== 'q') {
      const input = event.target;
      intake.filters[input.dataset.intakeSelect] = input.type === 'checkbox' ? (input.checked ? '1' : '') : input.value;
      saveIntakeState();
      loadIntakeArticles().catch(showIntakeError);
    }
    if (event.target.id === 'intake-live') {
      intake.liveOn = event.target.checked;
      saveIntakeState();
      startIntakeLive(intake.liveOn);
    }
  });

  /* ---------------------------------------------------------------- Triage */
  const outcomeLabels = {haakt_aan: 'Haakt aan', onvoldoende_informatie: 'Twijfel: onvoldoende informatie', geen_aansluiting_aangetoond: 'Niet relevant', niet_getrieerd: 'Nog niet geprioriteerd'};
  const relevanceFor = {haakt_aan: 'relevant', onvoldoende_informatie: 'insufficient', geen_aansluiting_aangetoond: 'not_relevant'};
  let triageCatalog = null;
  const loadCatalog = async () => triageCatalog || (triageCatalog = await api('/api/research/signal-triage/catalog'));
  const catalogName = id => [...(triageCatalog?.catalog || []), ...(triageCatalog?.opgaven || [])].find(item => item.id === id)?.name || id;

  const probabilityRows = result => {
    const entries = Object.entries(result?.probabilities || {}).filter(([, v]) => typeof v === 'number').sort((a, b) => b[1] - a[1]).slice(0, 6);
    const match = result?.thresholds?.match ?? 0.5;
    return `<div class="prob-grid">${entries.map(([id, value]) => `<span class="prob-id ${value >= match ? 'hit' : ''}" title="${esc(catalogName(id))}">${esc(id)}<small>${esc(catalogName(id))}</small></span><span class="prob-bar"><span style="width:${Math.round(value * 100)}%" class="${value >= match ? 'hit' : value >= (result.thresholds?.no_match ?? 0.35) ? 'mid' : ''}"></span></span><span class="small">${value.toFixed(2).replace('.', ',')}</span>`).join('')}</div>`;
  };
  const labelForm = (cardId, preset = {}, kind = 'review', trialId = '') => `
    <form class="triage-label-form" data-label-card="${esc(cardId)}" data-label-kind="${kind}" data-label-trial="${esc(trialId)}">
      <fieldset><legend>Uitkomst</legend>${Object.keys(relevanceFor).map(key => `<label class="inline"><input type="radio" name="outcome" value="${key}" ${preset.outcome === key ? 'checked' : ''} required> ${esc(outcomeLabels[key])}</label>`).join('')}</fieldset>
      <fieldset><legend>Geraakte opgaven</legend><div class="triage-id-grid">${(triageCatalog?.catalog || []).map(item => `<label class="inline small"><input type="checkbox" name="ids" value="${esc(item.id)}" ${(preset.context_ids || []).includes(item.id) ? 'checked' : ''}> ${esc(item.id)} ${esc(item.name)}</label>`).join('')}</div></fieldset>
      <label>Toelichting en passage <textarea name="note" rows="2" placeholder="Welke passage draagt het oordeel?">${esc(preset.note || '')}</textarea></label>
      <div class="actions"><button type="submit">${kind === 'reference' ? 'Bewaar referentielabel' : 'Bewaar menselijk oordeel'}</button><span class="small muted" data-label-status></span></div>
    </form>`;
  document.addEventListener('submit', async event => {
    const form = event.target.closest('.triage-label-form');
    if (!form) return;
    event.preventDefault();
    const data = new FormData(form);
    const status = form.querySelector('[data-label-status]');
    status.textContent = 'Opslaan...';
    try {
      await api('/api/research/signal-triage/labels', {
        signal_card_id: form.dataset.labelCard, label_kind: form.dataset.labelKind, outcome: data.get('outcome'),
        context_ids: data.getAll('ids'), note: data.get('note') || '', ...(form.dataset.labelTrial ? {trial_id: form.dataset.labelTrial} : {}),
      });
      status.textContent = 'Opgeslagen als nieuwe versie. Het modelvoorstel blijft bewaard.';
      if (form.dataset.labelKind === 'reference') loadTrial(form.dataset.labelTrial); else refreshCardsKeepSelection();
    } catch (error) { status.textContent = error.message; }
  });
  const refreshCardsKeepSelection = async () => {
    const openRunId = signalCardCatalogState.selectedRunId;
    const openCardId = (signalCardCatalogState.cards.find(entry => String(entry.run_id) === String(openRunId))?.card || {}).signal_card_id;
    await window.reloadSignalFeed();
    if (openCardId) await window.keepSignalCardOpen(openCardId);
  };

  window.mountTriagePanel = async (detail, runId) => {
    detail.querySelector('.triage-panel')?.remove();
    const item = signalCardCatalogState.cards.find(entry => String(entry.run_id) === String(runId));
    const cardId = (item?.card || {}).signal_card_id;
    if (!item || !cardId) return;
    await loadCatalog().catch(() => null);
    const triage = item.triage || {};
    const model = triage.model;
    const human = triage.review || triage.reference;
    const panel = document.createElement('section');
    panel.className = 'triage-panel';
    panel.setAttribute('aria-label', 'Transitiecheck');
    panel.innerHTML = `
      <div class="triage-panel-head"><div><span class="eyebrow">Transitiecheck met Jev</span><h3>${esc(outcomeLabels[triage.outcome] || 'Niet getrieerd')}${triage.source === 'mens' ? ' <span class="triage-badge human">menselijk oordeel</span>' : triage.source === 'model' ? ' <span class="triage-badge">modelvoorstel</span>' : ''}</h3>${human && model ? `<p class="small">Jev stelde voor: <strong>${esc(outcomeLabels[model.result?.outcome] || '')}</strong>${(model.result?.matched_ids || []).length ? ` (${esc(model.result.matched_ids.join(', '))})` : ''}</p>` : ''}</div>
        <button type="button" data-run-triage="${esc(cardId)}" ${triageCatalog?.configured === false ? 'disabled title="Jev is niet geconfigureerd op de server"' : ''}>${model ? 'Opnieuw checken' : 'Check met Jev'}</button></div>
      ${triage.matched_ids?.length ? `<p>${triage.matched_ids.map(id => `<span class="triage-id">${esc(id)} ${esc(catalogName(id))}</span>`).join(' ')}</p>` : ''}
      ${model ? `<p class="small muted">${esc(model.result?.reason || '')} ${esc(model.result?.label || '')}</p>${probabilityRows(model.result)}<p class="small muted">Drempels ${esc(model.result?.thresholds?.version || '')}: aansluiting vanaf ${esc(model.result?.thresholds?.match)}, geen aansluiting onder ${esc(model.result?.thresholds?.no_match)}. Run ${esc(dateNl(model.created_at))}${model.cost_usd ? ` · $${esc(Number(model.cost_usd).toFixed(6))}` : ''}.</p>` : '<p class="small muted">Nog geen modelvoorstel. De check vraagt Jev wat de bron meldt, welke opgaven uit de transitiekaart het raakt, welke innovatie en welke fase; bij een relevant signaal volgen de deelopgaven.</p>'}
      ${human ? `<p class="review-note"><strong>Menselijk oordeel:</strong> ${esc(outcomeLabels[human.outcome])}${human.context_ids?.length ? ` · ${esc(human.context_ids.join(', '))}` : ''}${human.note ? ` · ${esc(human.note)}` : ''}</p>` : ''}
      <details class="code-help"><summary>Wat betekenen de codes?</summary><p class="small">De codes zijn de opgaven (LV-…) en de deelopgaven (VT-…) uit de transitiekaart. De soort van het bericht en de kans per opgave bepalen of het signaal relevant is. Een relevant signaal krijgt daarna per deelopgave de kans op ja; dat laat zien wélke deelopgave geraakt is.</p><dl>${(triageCatalog?.catalog || []).map(item => `<div><dt>${esc(item.id)} ${esc(item.name)}</dt><dd><strong>Wel:</strong> ${esc(item.include)}<br><strong>Niet:</strong> ${esc(item.exclude)}</dd></div>`).join('')}</dl></details>
      <details><summary>Oordeel vastleggen of corrigeren</summary>${labelForm(cardId, human || model?.result ? {outcome: (human || {}).outcome || model?.result?.outcome, context_ids: (human || {}).context_ids || model?.result?.matched_ids || [], note: human?.note} : {})}</details>
      <p class="small muted" data-triage-status></p>`;
    // In de signalenlijst staat het paneel ingeklapt onder de relevantie.
    const mount = detail.querySelector('[data-triage-mount]');
    if (mount) mount.replaceChildren(panel); else detail.querySelector('.signal-card-detail')?.append(panel);
  };
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-run-triage]');
    if (!button) return;
    const status = button.closest('.triage-panel')?.querySelector('[data-triage-status]');
    button.disabled = true;
    if (status) status.textContent = 'Jev beantwoordt 16 vragen...';
    try {
      await api(`/api/research/signals/${encodeURIComponent(button.dataset.runTriage)}/triage`, {force: button.textContent.startsWith('Opnieuw')});
      await refreshCardsKeepSelection();
    } catch (error) { if (status) status.textContent = error.message; button.disabled = false; }
  });
  const runBatchTriage = async (payload, statusEl) => {
    statusEl.textContent = 'Triage starten...';
    const started = await api('/api/research/signal-triage/batch', payload);
    if (started.status === 'busy') { statusEl.textContent = started.message; return null; }
    const result = await pollJob(started.job_id, job => { statusEl.textContent = `Jev: ${job.progress.done} van ${job.progress.total} kaarten${job.progress.failed ? `, ${job.progress.failed} mislukt` : ''}.`; });
    statusEl.textContent = `Klaar: ${result.triaged.length} kaarten, ${result.model_calls} modelaanroepen, ${result.failed.length} mislukt.`;
    return result;
  };

  const sinceDays = days => new Date(Date.now() - Number(days) * 86400000).toISOString().slice(0, 10);
  const runPeriodJob = async (path, body, statusEl, label) => {
    const started = await api(path, body);
    if (started.status === 'busy') { statusEl.textContent = started.message; return null; }
    const result = await pollJob(started.job_id, job => { statusEl.textContent = `${label}: ${job.progress.done} van ${job.progress.total} kaarten${job.progress.failed ? `, ${job.progress.failed} mislukt` : ''}.`; });
    return result;
  };
  $('triage-period-run')?.addEventListener('click', async event => {
    const status = $('triage-period-status');
    event.target.disabled = true;
    try {
      const result = await runPeriodJob('/api/research/signal-triage/batch', {since: sinceDays($('triage-period').value), scope: 'untriaged'}, status, 'Jev');
      if (result) status.textContent = `Klaar: ${result.triaged.length} kaarten, ${result.model_calls} Jev-aanroepen, ${result.recomputed} herberekend, ${result.failed.length} mislukt.`;
      await refreshCardsKeepSelection();
    } catch (error) { status.textContent = error.message; }
    finally { event.target.disabled = false; }
  });
  $('inhoud-period-run')?.addEventListener('click', async event => {
    const status = $('inhoud-period-status');
    event.target.disabled = true;
    try {
      const result = await runPeriodJob('/api/research/signaal-inhoud/batch', {since: sinceDays($('inhoud-period').value), opnieuw_triage: $('inhoud-triage').checked}, status, 'Inhoud');
      if (result) status.textContent = `Klaar: ${result.gelukt.length} signalen met inhoud, ${result.fouten.length} mislukt, € ${result.kosten_eur}.${result.gestopt ? ` ${result.gestopt} ${result.overgeslagen} signalen overgeslagen.` : ''}${result.triage ? ` Triage opnieuw: ${result.triage.triaged.length} signalen, ${result.triage.failed.length} mislukt.` : ''}`;
      await refreshCardsKeepSelection();
    } catch (error) { status.textContent = error.message; }
    finally { event.target.disabled = false; }
  });
  $('triage-recompute')?.addEventListener('click', async event => {
    const status = $('triage-period-status');
    event.target.disabled = true;
    try {
      const result = await runPeriodJob('/api/research/signal-triage/recompute', {since: sinceDays($('triage-period').value)}, status, 'Herberekenen');
      if (result) status.textContent = `Klaar: ${result.recomputed} herberekend, ${result.triaged.length - result.recomputed} al actueel, ${result.needs_model.length} hebben een nieuwe Jev-aanroep nodig. Geen modelaanroep.`;
      await refreshCardsKeepSelection();
    } catch (error) { status.textContent = error.message; }
    finally { event.target.disabled = false; }
  });
  const trialDisagreements = evaluation => {
    const rows = evaluation.disagreements || [];
    if (!rows.length) return evaluation.cards_with_both ? '<p class="small">Geen verschillen tussen uw labels en Jev.</p>' : '';
    return `<h4>Waar knelt de logica?</h4>
      <div class="table-scroll"><table class="trial-metrics"><thead><tr><th>Signaal</th><th>Uw label</th><th>Jev</th><th>Soort</th><th>Opgaven</th><th>Twijfel bij</th></tr></thead>
      <tbody>${rows.map(row => `<tr><td>${esc(row.title || row.signal_card_id)}</td><td>${esc(outcomeLabels[row.reference] || row.reference)}</td><td>${esc(outcomeLabels[row.model] || row.model)}</td><td>${esc(row.soort || '')}</td><td>${(row.opgaven || []).map(id => `<span class="check-chip ok">${esc(id)}</span>`).join(' ')}</td><td>${(row.uncertain_ids || []).map(id => `<span class="check-chip mid">${esc(id)}</span>`).join(' ')}</td></tr>`).join('')}</tbody></table></div>
      <p class="small muted">Uitkomsten met de huidige regel en drempels: de soort van het bericht en de kans per opgave.</p>`;
  };

  /* Proef met ~20 blind gelabelde kaarten */
  const loadTrials = async () => {
    const select = $('trial-select');
    const data = await api('/api/research/signal-triage/trials');
    select.innerHTML = '<option value="">Kies een proef</option>' + data.trials.map(t => `<option value="${esc(t.trial_id)}">${esc(t.name)} · ${t.size} kaarten</option>`).join('');
    if (data.trials[0]) { select.value = data.trials[0].trial_id; loadTrial(data.trials[0].trial_id); }
  };
  const loadTrial = async trialId => {
    const root = $('trial-root');
    if (!trialId) { root.innerHTML = ''; return; }
    await loadCatalog();
    const [trial, evaluation] = await Promise.all([api(`/api/research/signal-triage/trials/${encodeURIComponent(trialId)}`), api(`/api/research/signal-triage/trials/${encodeURIComponent(trialId)}/evaluation`)]);
    const pct = value => value == null ? '–' : `${Math.round(value * 100)}%`;
    const firstOpen = trial.entries.find(entry => !entry.reference)?.signal_card_id;
    root.innerHTML = `
      <p><strong>${trial.progress.labelled} van ${trial.progress.cards}</strong> kaarten gelabeld · ${trial.progress.triaged} door Jev gecheckt.</p>
      <div class="actions"><button type="button" data-trial-run="${esc(trialId)}">Laat Jev deze ${trial.progress.cards} kaarten checken</button><span class="small muted" id="trial-run-status"></span></div>
      ${evaluation.cards_with_both ? `<div class="proto-tiles"><div class="proto-tile"><strong>${pct(evaluation.current.outcome_agreement)}</strong><span>zelfde uitkomst als referentie</span></div><div class="proto-tile"><strong>${evaluation.current.missed_relevant}</strong><span>relevant gemist door Jev</span></div><div class="proto-tile"><strong>${pct(evaluation.current.id_precision)}</strong><span>juiste ID's (precisie)</span></div><div class="proto-tile"><strong>${pct(evaluation.current.id_recall)}</strong><span>gevonden ID's (dekking)</span></div></div>${evaluation.suggested ? `<p class="small">Drempelvoorstel voor deze set: aansluiting vanaf ${esc(evaluation.suggested.thresholds.match)}, geen aansluiting onder ${esc(evaluation.suggested.thresholds.no_match)} (${pct(evaluation.suggested.outcome_agreement)} overeenstemming, ${evaluation.suggested.missed_relevant} gemist). ${esc(evaluation.note)}</p>` : ''}` : '<p class="small muted">Label eerst kaarten blind en laat Jev ze checken; daarna verschijnt de vergelijking.</p>'}
      ${trialDisagreements(evaluation)}
      <ol class="trial-list">${trial.entries.map(entry => `<li><details ${entry.signal_card_id === firstOpen ? 'open' : ''}><summary><strong>${esc(entry.title || entry.signal_card_id)}</strong> <span class="small muted">${esc(entry.stratum.source_host || '')} · ${esc(entry.stratum.event_type || '')} · ${esc(entry.stratum.statement_status || '')}</span> ${entry.reference ? `<span class="triage-badge ${esc(entry.reference.outcome)}">referentie: ${esc(outcomeLabels[entry.reference.outcome])}</span>` : '<span class="triage-badge none">nog labelen</span>'}</summary>
        ${entry.reference ? (entry.model && !entry.model.hidden ? `<p><strong>Jev:</strong> ${esc(outcomeLabels[entry.model.result?.outcome] || '')} ${(entry.model.result?.matched_ids || []).map(id => `<span class="triage-id">${esc(id)}</span>`).join('')}</p>${probabilityRows(entry.model.result)}` : '<p class="small muted">Jev heeft deze kaart nog niet gecheckt.</p>') : `<p class="small muted">Blind labelen: de Jev-uitkomst ${entry.model?.available ? 'is beschikbaar en ' : ''}wordt pas getoond na uw label. <button type="button" class="link-button" data-open-card="${esc(entry.signal_card_id)}">Open de kaart en lees de passages</button></p>${labelForm(entry.signal_card_id, {}, 'reference', trialId)}`}
      </details></li>`).join('')}</ol>`;
  };
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-open-card]');
    if (button) window.openSignalCard(button.dataset.openCard).catch(() => {});
  });
  $('trial-select')?.addEventListener('change', event => loadTrial(event.target.value));
  $('trial-create')?.addEventListener('click', async () => {
    const status = $('trial-status');
    status.textContent = 'Proefset samenstellen...';
    const days = $('trial-scope')?.value;
    const body = {size: Number($('trial-size')?.value || 20), ...(days ? {since: sinceDays(days)} : {})};
    try { const trial = await api('/api/research/signal-triage/trials', body); status.textContent = `Proef met ${trial.entries.length} kaarten gemaakt.`; await loadTrials(); $('trial-select').value = trial.trial_id; loadTrial(trial.trial_id); }
    catch (error) { status.textContent = error.message; }
  });
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-trial-run]');
    if (!button) return;
    button.disabled = true;
    try { await runBatchTriage({trial_id: button.dataset.trialRun}, $('trial-run-status')); await loadTrial(button.dataset.trialRun); await refreshCardsKeepSelection(); }
    catch (error) { $('trial-run-status').textContent = error.message; button.disabled = false; }
  });
  $('trial-details')?.addEventListener('toggle', event => { if (event.target.open) loadTrials().catch(error => { $('trial-status').textContent = error.message; }); });

  const pct = metric => metric.value === null ? '–' : `${Math.round(metric.value * 100)}%`;

  window.refreshSourceOverview = () => loadSourceOverview({keepScroll: true});
  window.prototypeRoute = route => {
    if (route === 'bronnen') {
      const tab = dbTabFromPath();
      window.radarSetSub('bronnen', tab, {replace: true});
      openDbTab(tab);
      loadSourceOverview();  // behoudt de getoonde stand tot de nieuwe cijfers er zijn
    }
    else { clearInterval(intake.live); intake.live = null; }
  };
})();
