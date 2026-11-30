/* Startpagina: de dagelijkse inname, de nieuwste relevante signalen uit Nederland, wat volgen we, wat wacht, de transitie en opgaven waar biotech aan hangt, en het beleid als kapstok.
   Alleen de blokken Inname en Signalen laden vanzelf, met één kleine vraag elk. De andere blokken laden
   pas als de gebruiker erop klikt en blijven daarna staan. De balk vraagt niets meer op. Geen modelaanroep, geen opslag. */
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const haal = path => (typeof api === 'function' ? api(path) : fetch(path, {headers: {Accept: 'application/json'}}).then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }));
  const ICO = {
    plus: '<path d="M12 5v14M5 12h14"/>', down: '<path d="M12 5v14M6 13l6 6 6-6"/>', arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>', min: '<path d="M6 12h12"/>',
    kompas: '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>'
  };
  const ico = n => '<svg class="st-ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false">' + ICO[n] + '</svg>';
  const UITKOMST = {haakt_aan: ['Relevant', 'rel'], onvoldoende_informatie: ['Twijfel', 'twijfel'], geen_aansluiting_aangetoond: ['Niet relevant', 'niet'], niet_getrieerd: ['Nog toetsen', 'nog']};
  // Datum kort: vandaag alleen de tijd, anders dag en maand (13 okt).
  const datumKort = iso => { if (!iso) return ''; const d = new Date(iso); if (isNaN(d)) return esc(String(iso).slice(0, 10));
    return d.toISOString().slice(0, 10) === new Date().toISOString().slice(0, 10) ? d.toLocaleTimeString('nl-NL', {hour: '2-digit', minute: '2-digit'}) : d.toLocaleDateString('nl-NL', {day: 'numeric', month: 'short'}); };
  const datumNL = () => new Date().toLocaleDateString('nl-NL', {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'});
  const cap = t => t.charAt(0).toUpperCase() + t.slice(1);
  const state = {geladen: {}, data: {}};

  const wacht = (sleutel, tekst, knop, duur) => '<div class="st-wacht"><p>' + tekst + '</p><button type="button" class="st-knop st-vol" data-st-laad="' + sleutel + '">' + knop + '</button>' + (duur ? '<span class="st-duur">' + duur + '</span>' : '') + '</div>';
  const laadt = tekst => '<div class="st-laadt"><i></i>' + tekst + '</div><div class="st-skelet" aria-hidden="true"><i></i><i></i><i></i></div>';
  const fout = tekst => '<p class="st-fout">' + esc(tekst) + '</p>';
  const regio = r => !r ? '' : '<span class="st-chip st-regio-' + esc(r.scope || 'onbekend') + '">' + esc(r.scope_label || r.label || '') + '</span>';

  // 0. Dagelijkse inname: draaide de radar, wat kwam binnen, hoeveel signalen ontstonden. Laadt vanzelf.
  const INNAME_DAGEN = 7;
  const FAAL = {opgegeven: 'herstelpogingen op', onvolledig: 'model gaf onvolledige uitvoer', afgekapt: 'antwoord afgekapt', tegoed: 'AI-tegoed op', overbelast: 'provider overbelast', ongeldig: 'ongeldige uitvoer'};
  const dagKort = d => new Date(d + 'T12:00:00').toLocaleDateString('nl-NL', {weekday: 'short', day: 'numeric', month: 'short'});
  const oordeelInname = log => {
    const gedraaid = log.find(d => d.runs);
    if (!gedraaid) return ['Staat stil', 'niet', 'De radar heeft de afgelopen ' + log.length + ' dagen niet gedraaid.'];
    const pogingen = gedraaid.signals + gedraaid.failed;
    const dag = gedraaid === log[0] ? 'vandaag' : dagKort(gedraaid.day);
    if (log[0] !== gedraaid && log[1] !== gedraaid) return ['Staat stil', 'niet', 'Laatst gedraaid op ' + dag + '.'];
    if (pogingen && gedraaid.failed / pogingen > 0.5) return ['Hapert', 'twijfel', 'Laatst gedraaid ' + dag + ': ' + gedraaid.failed + ' van ' + pogingen + ' signaalkaarten mislukt.'];
    return ['Werkt', 'rel', 'Laatst gedraaid ' + dag + '.'];
  };
  const blokInname = () => {
    const d = state.data.inname;
    const log = d?.history || [];
    const kop = '<header><h2>Dagelijkse inname</h2>' + (log.length ? (([l, k]) => '<span class="st-chip st-u-' + k + '">' + l + '</span>')(oordeelInname(log)) : '') + '<button type="button" class="st-meer" data-go-route="bronnen">Bronnen in Database</button></header>';
    if (state.geladen.inname === 'fout') return kop + fout(state.data.innameFout);
    if (!d) return kop + laadt('Innamelog laden');
    if (!log.length) return kop + '<p class="st-leeg">Er is nog geen innamelog.</p>';
    const toon = log.slice(0, INNAME_DAGEN);
    const max = Math.max(1, ...toon.map(x => x.articles));
    const rij = x => '<tr><th scope="row">' + esc(dagKort(x.day)) + '</th>' +
      '<td>' + (x.runs ? '<span class="st-chip st-u-rel">' + (x.auto_runs ? 'ja' : 'met de hand') + '</span>' : '<span class="st-chip st-u-niet">nee</span>') + '</td>' +
      '<td class="st-in-getal"><span class="st-in-balk" style="width:' + ((x.articles / max) * 5).toFixed(2) + 'rem"></span>' + x.articles + '<small> · ' + x.articles_in_scope + ' in scope</small></td>' +
      '<td class="st-in-getal"><b>' + x.signals + '</b></td><td class="st-in-getal">' + x.relevant + '</td>' +
      '<td class="st-in-getal">' + (x.failed ? '<span class="st-in-fout" title="' + esc(Object.entries(x.failure_kinds).map(([k, n]) => n + ' ' + (FAAL[k] || k)).join(', ')) + '">' + x.failed + '</span>' : '0') + '</td></tr>';
    const [, , uitleg] = oordeelInname(log);
    const faal = toon.reduce((acc, x) => { Object.entries(x.failure_kinds).forEach(([k, n]) => { acc[k] = (acc[k] || 0) + n; }); return acc; }, {});
    const hoofd = Object.entries(faal).sort((a, b) => b[1] - a[1])[0];
    return kop + '<p>' + esc(uitleg) + (hoofd ? ' Meest voorkomende fout: ' + esc(FAAL[hoofd[0]] || hoofd[0]) + ' (' + hoofd[1] + '×).' : '') + '</p>' +
      '<div class="st-in-scroll"><table class="st-in"><thead><tr><th scope="col">Dag</th><th scope="col">Gedraaid</th><th scope="col">Artikelen binnen</th><th scope="col">Signalen</th><th scope="col">Relevant</th><th scope="col">Mislukt</th></tr></thead><tbody>' + toon.map(rij).join('') + '</tbody></table></div>' +
      '<p class="st-noot">Per dag: nieuwe artikelen uit alle bronnen, signaalkaarten die de verwerking maakte en hoeveel daarvan relevant zijn volgens de triage. Mislukt: artikelen waarvan geen signaalkaart kon worden gemaakt. Ze tellen mee voor de grens van ' + esc(d.limit) + ' per dag. Nu wachten er ' + esc(d.pending) + '.</p>' +
      blokMislukt(d.failures || [], d.skipped || {});
  };
  // Per artikel zonder signaalkaart: waarom het afviel en of de inname het nog eens probeert.
  const blokMislukt = (lijst, skipped) => {
    const opgegeven = lijst.filter(x => x.given_up).length;
    const rij = x => '<tr><td>' + (x.url ? '<a href="' + esc(x.url) + '" target="_blank" rel="noopener">' + esc(x.title || 'Zonder titel') + '</a>' : esc(x.title || 'Zonder titel')) + '<small> · ' + esc(x.publisher || '') + '</small></td>' +
      '<td>' + esc(FAAL[x.kind] || x.kind) + '<small title="' + esc(x.error || '') + '"> · ' + esc(String(x.error || '').slice(0, 90)) + '</small></td>' +
      '<td>' + (x.given_up ? '<span class="st-chip st-u-niet">opgegeven</span>' : '<span class="st-chip st-u-twijfel">nieuwe poging</span>') + '</td></tr>';
    const tekst = (skipped.no_full_text ? skipped.no_full_text + ' artikel(en) binnen scope hebben geen volledige tekst en krijgen geen kaart. ' : '');
    if (!lijst.length) return tekst ? '<p class="st-noot">' + esc(tekst) + '</p>' : '';
    return '<details class="st-mislukt"><summary>Artikelen zonder signaalkaart (' + lijst.length + (opgegeven ? ', waarvan ' + opgegeven + ' opgegeven' : '') + ')</summary>' +
      '<p class="st-noot">' + esc(tekst) + 'Een artikel met een technische fout (leeg antwoord, overbelaste provider, AI-tegoed op) krijgt altijd een nieuwe poging. Opgegeven: de herstelpogingen zijn op en het model gaf steeds ongeldige uitvoer.</p>' +
      '<div class="st-in-scroll"><table class="st-in"><thead><tr><th scope="col">Artikel</th><th scope="col">Oorzaak</th><th scope="col">Stand</th></tr></thead><tbody>' + lijst.map(rij).join('') + '</tbody></table></div></details>';
  };

  // 1. Nieuwste relevante signalen uit Nederland: laadt direct, de tien nieuwste op binnenkomst.
  const MAX_SIGNALEN = 10;
  const blokVandaag = () => {
    const d = state.data.vandaag;
    const kop = '<header><h2>Nieuwste relevante signalen</h2>' + (d ? '<span class="st-tel">' + Math.min(d.items.length, MAX_SIGNALEN) + ' van ' + d.total + ' relevant uit Nederland</span>' : '') + '<button type="button" class="st-meer" data-go-route="cards">Alle signalen</button></header>';
    if (!d) return kop + (state.geladen.vandaag === 'fout' ? fout(state.data.vandaagFout) : laadt('De nieuwste signalen laden'));
    if (!d.items.length) return kop + '<p class="st-leeg">Er is nog geen relevant signaal uit Nederland. De verwerking draait iedere ochtend om 06:00.</p>';
    return kop + '<ul class="st-lijst">' + d.items.slice(0, MAX_SIGNALEN).map(i => { const [l, k] = UITKOMST[i.triage?.outcome] || UITKOMST.niet_getrieerd;
      return '<li><time datetime="' + esc(i.arrived_at || '') + '">' + datumKort(i.arrived_at || i.published_at) + '</time><span class="st-t"><button type="button" class="st-titel" data-st-signaal="' + esc(i.signal_card_id) + '">' + esc(i.title) + '</button><small>' + esc(i.publisher) + (i.category ? ' · ' + esc(i.category) : '') + '</small></span><span class="st-rechts">' + regio(i.region) + '<span class="st-chip st-u-' + k + '">' + l + '</span></span></li>'; }).join('') + '</ul>' +
      (d.total > MAX_SIGNALEN ? '<p class="st-noot">Nog ' + (d.total - MAX_SIGNALEN) + ' oudere. <button type="button" class="st-link" data-go-route="cards">Bekijk ze bij Signalen</button>.</p>' : '');
  };
  // 2. Ontwikkelingen die we volgen: op verzoek.
  const blokOntwikkelingen = () => {
    const d = state.data.ontw;
    const kop = '<header><h2>Ontwikkelingen die we volgen</h2>' + (d ? '<span class="st-tel">' + d.counts.followed + ' gevolgd</span>' : '') + '<button type="button" class="st-meer" data-go-route="developments">Alle ontwikkelingen</button></header>';
    if (state.geladen.ontw === 'fout') return kop + fout(state.data.ontwFout);
    if (state.geladen.ontw === 'bezig') return kop + laadt('Gevolgde ontwikkelingen laden');
    if (!d) return kop + '<p>De ontwikkelingen die een medewerker heeft bevestigd, met de signalen die eronder vallen.</p>' + wacht('ontw', 'De lijst is niet geladen.', 'Laad de ontwikkelingen', 'Eén vraag aan de server.');
    const items = (d.followed || []).slice().sort((a, b) => (b.period?.new_since || 0) - (a.period?.new_since || 0) || (b.counts?.akkoord || 0) - (a.counts?.akkoord || 0));
    if (!items.length) return kop + '<p class="st-leeg">We volgen nog geen ontwikkelingen. Stel een baseline op bij Ontwikkelingen.</p>';
    const toon = state.ontwAlle ? items : items.slice(0, 5);
    return kop + '<ul class="st-lijst">' + toon.map(o => { const n = o.period?.new_since || 0;
      return '<li><span class="st-chip ' + (n ? 'st-nieuw' : 'st-stil') + '">' + ico(n ? 'plus' : 'min') + (n ? n + ' nieuw' : 'Geen nieuwe') + '</span><span class="st-t"><button type="button" class="st-titel" data-go-route="developments">' + esc(o.title) + '</button><small>' + (o.counts?.akkoord || 0) + ' signalen met akkoord' + (o.demo ? ' · demo' : '') + '</small></span><span></span></li>'; }).join('') + '</ul>' +
      (items.length > toon.length ? '<button type="button" class="st-knop" data-st-ontw-alle>' + ico('down') + 'Toon de andere ' + (items.length - toon.length) + '</button>' : '');
  };
  // 3. Kandidaten: alleen de telling tot de gebruiker laadt.
  const blokKandidaten = () => {
    const d = state.data.kand;
    const kop = '<header><h2>Onder de radar: wat op u wacht</h2>' + (d ? '<span class="st-tel">' + ((d.counts.proposals || 0) + (d.counts.candidates || 0)) + ' wachten</span>' : '') + '<button type="button" class="st-meer" data-go-route="beoordelen">Naar Onder de radar</button></header>';
    if (state.geladen.kand === 'fout') return kop + fout(state.data.kandFout);
    if (state.geladen.kand === 'bezig') return kop + laadt('Onder de radar laden');
    if (!d) return kop + '<p>AI stelt voor onder welke ontwikkeling een nieuw signaal past, en vindt mogelijke nieuwe ontwikkelingen. U geeft akkoord of wijst af.</p>' + wacht('kand', 'De lijst is niet geladen. Laad hem als u nu wilt beoordelen.', 'Laad de kandidaten', 'Eén vraag aan de server.');
    const c = d.counts || {};
    return kop + '<ul class="st-tellers"><li><b>' + (c.proposals || 0) + '</b> signalen bij een ontwikkeling</li><li><b>' + (c.candidates || 0) + '</b> nieuwe ontwikkelingen</li><li><b>' + (c.bin || 0) + '</b> passen nergens</li><li><b>' + (c.unchecked || 0) + '</b> nog niet getoetst</li></ul>' +
      ((c.proposals || 0) + (c.candidates || 0) ? '<button type="button" class="st-knop st-vol" data-go-route="beoordelen">Begin met beoordelen ' + ico('arrow') + '</button>' : '<p class="st-leeg">Niets wacht op u. Nieuwe signalen worden eerst getoetst op Onder de radar.</p>');
  };
  // 4. Briefing: alleen een ingang; de briefing laadt op haar eigen pagina.
  const blokBriefing = () => '<header><h2>Summary</h2><span class="st-tel">op aanvraag</span></header><p>Kies een periode en een opgave; de radar stelt de inhoud voor. AI schrijft één summary; iedere zin wijst naar een bron. Download als PDF.</p>' +
    '<div class="st-wacht"><p>De briefing laadt pas op haar eigen pagina.</p><button type="button" class="st-knop" data-go-route="summary">Open de briefing ' + ico('arrow') + '</button></div>';
  // 5. Transitie en opgaven waar biotech aan hangt: uit de transitiekaart en de biotechlens.
  const blokTransitie = () => {
    const d = state.data.kaart;
    const kop = '<header><h2>Transitie en opgaven</h2><span class="st-tel">waar biotech aan hangt</span><button type="button" class="st-meer" data-go-route="radar">Open de transitieradar</button></header>';
    if (state.geladen.kaart === 'fout') return kop + fout(state.data.kaartFout);
    if (!d) return kop + laadt('Transitiekaart laden');
    const k = d.kaart, lens = d.lens || {};
    const lensOpg = new Set((lens.technologieen || []).flatMap(t => t.opgaven || []));
    const beleid = beleidPerOpgave(d.beleidsankers);
    const primair = new Set(lens.primaire_transities || []);
    const kolom = t => { const opg = t.opgaven || [], aan = opg.filter(o => lensOpg.has(o.id)), rest = opg.length - aan.length;
      return '<div class="st-tr' + (primair.has(t.id) ? ' st-tr-aan' : '') + '"><strong>' + esc(t.kort || t.naam) + '</strong><span class="st-sub">' + opg.length + ' opgaven · ' + aan.length + ' met biotech' + (typeof t.verandertheorie === 'string' ? ' · verandertheorie' : ' · nog zonder verandertheorie') + '</span>' +
        '<div class="st-opg">' + aan.map(o => '<span class="st-aan" title="' + esc((typeof o.betekenis === 'string' ? o.betekenis : '') + (beleid[o.id] ? ' · ' + beleid[o.id] + ' kernpunten in het beleid' : '')) + '">' + esc(o.naam) + '</span>').join('') + (rest ? '<span>' + rest + ' andere opgaven</span>' : '') + '</div></div>'; };
    return kop + '<div class="st-trans">' + (k.transities || []).map(kolom).join('') + '</div>' +
      '<div class="st-demo"><p>De HDT demo leest dezelfde signalen vanuit de verandertheorie: per deelopgave het pad, de fase en wat RVO ermee kan.<small>Demo. De indeling en de duiding zijn deels nagebootst. Lens ' + esc(lens.lens || 'biotech') + ' ' + esc(lens.versie || '') + ', kaart ' + esc(k.kaartversie || '') + '.</small></p><button type="button" class="st-knop" data-go-route="transitie">Bekijk de HDT demo ' + ico('arrow') + '</button></div>';
  };

  // 6. Beleid als kapstok: kernpunten uit Wennink, de kabinetsvisie, de uitvoeringsagenda en EU-beleid (kaarten/domeinen/biotech/beleidsankers.yaml).
  const beleidPerOpgave = b => { const n = {}; ((b && b.ankers) || []).forEach(a => (a.kernpunten || []).forEach(k => (k.opgaven || []).forEach(o => { n[o] = (n[o] || 0) + 1; }))); return n; };
  const blokBeleid = () => {
    const b = state.data.kaart && state.data.kaart.beleidsankers;
    const ankers = (b && b.ankers) || [];
    const punten = ankers.reduce((n, a) => n + (a.kernpunten || []).length, 0);
    const kop = '<header><h2>Beleid als kapstok</h2>' + (ankers.length ? '<span class="st-tel">' + ankers.length + ' documenten · ' + punten + ' kernpunten</span>' : '') + '</header>';
    if (state.geladen.kaart === 'fout') return kop + fout(state.data.kaartFout);
    if (!state.data.kaart) return kop + laadt('Beleid laden');
    if (!ankers.length) return kop + '<p class="st-leeg">Er zijn nog geen beleidsankers.</p>';
    const opgNaam = {}; (state.data.kaart.kaart.transities || []).forEach(t => (t.opgaven || []).forEach(o => { opgNaam[o.id] = o.naam; }));
    // Een kernpunt kan een eigen bron hebben (anker eu bundelt meerdere documenten); zonder pagina is de bron een webpagina.
    const bronLink = (a, k) => (k.bron_url || a.url) + (k.pagina ? '#page=' + k.pagina : '');
    const punt = (a, k) => '<details class="st-bp"><summary>' + esc(k.kop) + '</summary><blockquote>' + esc(k.passage) + '</blockquote>' +
      '<p><a href="' + esc(bronLink(a, k)) + '" target="_blank" rel="noopener">Bron' + (k.pagina ? ', p. ' + esc(k.pagina) : '') + '</a>' + ((k.opgaven || []).length ? ' · Opgaven: ' + k.opgaven.map(o => esc(opgNaam[o] || o)).join(', ') : '') + '</p>' +
      (k.let_op ? '<p class="st-bp-let"><strong>Let op:</strong> ' + esc(k.let_op) + '</p>' : '') + '</details>';
    const kolom = a => '<div class="st-anker"><strong>' + esc(a.titel) + '</strong><span class="st-sub">' + esc(datumLang(a.datum)) + ' · ' + esc(a.soort) + '</span>' + (a.kernpunten || []).map(k => punt(a, k)).join('') + '</div>';
    const afk = (b.afkortingen || []).map(x => '<li><strong>' + esc(x.afkorting) + '</strong>: ' + esc(x.betekenis) + '. <small>' + esc(x.herkomst) + '</small></li>').join('');
    return kop + '<p>Wat het beleid wil en waar u op moet letten. Klik op een punt voor de letterlijke passage. De kop en <em>Let op</em> zijn een samenvatting, geen beleidsconclusie.</p>' +
      '<div class="st-ankers">' + ankers.map(kolom).join('') + '</div>' + (afk ? '<details class="st-afk"><summary>Afkortingen</summary><ul>' + afk + '</ul></details>' : '');
  };
  const datumLang = iso => { const d = new Date(iso); return isNaN(d) ? String(iso || '') : d.toLocaleDateString('nl-NL', {day: 'numeric', month: 'long', year: 'numeric'}); };

  const render = root => {
    root.innerHTML = '<div class="st-titel"><h1>Start</h1><p>' + cap(datumNL()) + '. De verwerking draait iedere ochtend. Het eerste blok toont de nieuwste relevante signalen uit Nederland.</p></div>' +
      '<aside class="st-beta" aria-label="Testversie"><span class="st-beta-label">Beta</span><p><strong>Dit is een testversie.</strong> We testen de radar nog. De uitkomsten kunnen fouten bevatten.<small>In opdracht van Innovatie Hub Agro. Beheer: <a href="mailto:contact@example.org">contact@example.org</a></small></p></aside>' +
      '<div class="st-rooster"><section class="st-blok st-breed" aria-label="Dagelijkse inname">' + blokInname() + '</section><section class="st-blok" aria-label="Nieuwste relevante signalen">' + blokVandaag() + '</section><section class="st-blok" aria-label="Ontwikkelingen die we volgen">' + blokOntwikkelingen() + '</section>' +
      '<section class="st-blok" aria-label="Onder de radar">' + blokKandidaten() + '</section><section class="st-blok" aria-label="Summary">' + blokBriefing() + '</section>' +
      '<section class="st-blok st-breed" aria-label="Transitie en opgaven">' + blokTransitie() + '</section>' +
      '<section class="st-blok st-breed" aria-label="Beleid als kapstok">' + blokBeleid() + '</section></div>' +
      '<p class="st-noot st-voet">De blokken inname en nieuwste signalen laden vanzelf. De andere blokken laden als u erop klikt en blijven daarna staan. De pagina Signalen toont alleen relevante signalen; Database toont alles wat binnenkwam.</p>';
  };
  const laad = async (root, sleutel, path, naar) => {
    state.geladen[sleutel] = 'bezig'; render(root);
    try { state.data[naar] = await haal(path); state.geladen[sleutel] = 'klaar'; }
    catch (error) { state.geladen[sleutel] = 'fout'; state.data[naar + 'Fout'] = 'Laden lukte niet: ' + (error.message || error); }
    render(root);
  };
  const laadVandaag = root => laad(root, 'vandaag', '/api/research/signal-feed?basis=arrival&region=nl&outcome=haakt_aan&limit=' + MAX_SIGNALEN + '&sort=date_desc', 'vandaag');
  const LAADT = {
    vandaag: laadVandaag,
    inname: root => laad(root, 'inname', '/api/research/daily-intake', 'inname'),
    ontw: root => laad(root, 'ontw', '/api/research/followed-developments', 'ontw'),
    kand: root => laad(root, 'kand', '/api/research/placements', 'kand'),
    kaart: root => laad(root, 'kaart', '/api/transitiekaart', 'kaart'),
  };
  const mount = root => {
    root.dataset.mounted = '1';
    render(root);
    root.addEventListener('click', event => {
      const el = event.target.closest('[data-st-laad], [data-st-ontw-alle], [data-st-signaal]');
      if (!el) return;
      if (el.dataset.stLaad) LAADT[el.dataset.stLaad](root);
      else if (el.hasAttribute('data-st-ontw-alle')) { state.ontwAlle = true; render(root); }
      else if (el.dataset.stSignaal && typeof window.openSignalCard === 'function') window.openSignalCard(el.dataset.stSignaal).catch(() => {});
    });
    LAADT.vandaag(root);
    LAADT.inname(root);
    LAADT.kaart(root);
  };
  window.startRoute = () => {
    const root = document.getElementById('start-root');
    if (!root) return;
    if (!root.dataset.mounted) mount(root);
    // Terug op Start na een tijd: het blok met signalen opnieuw, de rest blijft zoals geladen.
    else if (state.geladen.vandaag === 'klaar' && Date.now() - (state.vandaagOp || 0) > 5 * 60 * 1000) LAADT.vandaag(root);
    state.vandaagOp = Date.now();
  };
})();
