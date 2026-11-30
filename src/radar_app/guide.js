/* Ketenbalk, uitleg en tooltips.
   - Het hoofdmenu is de keten. Onder iedere stap staan tellers en wie het werk doet: regel, AI of mens.
   - De uitleg (knop in de kop) legt de keten en de AI-stappen uit.
   - window.tip(tekst) maakt een kleine uitlegknop met tooltip. Andere scripts gebruiken die.
   Openen en tellen starten geen modelaanroep. */
(() => {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  let tipId = 0;
  window.tip = (text, label = 'Uitleg') => {
    const id = `tip-${++tipId}`;
    return `<span class="tip"><button type="button" class="tip-button" aria-describedby="${id}" aria-label="${esc(label)}">?</button><span class="tip-text" role="tooltip" id="${id}">${esc(text)}</span></span>`;
  };

  const WHO = {
    regel: ['Regel', 'Vaste code, geen AI.'],
    ai: ['AI', 'Een taalmodel doet een voorzet.'],
    mens: ['Mens', 'Een medewerker beslist.'],
    'ai-mens': ['AI + mens', 'AI doet een voorstel, een medewerker beslist.'],
  };
  const STEPS = [
    {route: 'bronnen', name: 'Database', who: 'regel',
      tip: 'Alle artikelen die dagelijks binnenkomen uit vakmedia, wetenschap en ecosysteem. Straks ook de Nederlandse bedrijven en technologie uit de signalen. Een vaste trefwoordregel bepaalt of een artikel over biotech voor voedsel, landbouw of biobased gaat.'},
    {route: 'cards', name: 'Signalen', who: 'ai', laag: 'vingerafdruk',
      tip: 'AI maakt van ieder artikel binnen scope een signaalkaart: samenvatting, gebeurtenissen en letterlijke bronpassages. Daarna deelt AI (Jev) het signaal in. U ziet standaard alleen wat aanhaakt.'},
    {route: 'beoordelen', name: 'Onder de radar', who: 'ai-mens',
      tip: 'AI stelt voor onder welke ontwikkeling een relevant signaal past, met reden en bronpassage. Past het nergens, dan zoekt AI naar een nieuw patroon: een kandidaat. U geeft akkoord of wijst af.'},
    {route: 'developments', name: 'Ontwikkelingen', who: 'mens',
      tip: 'De ontwikkelingen die we volgen. Een medewerker heeft ze bevestigd. Per ontwikkeling ziet u welke signalen eronder vallen en hoe dat in de tijd verloopt. Duiding door AI start alleen op uw verzoek.'},
    {route: 'summary', name: 'Summary', who: 'ai-mens',
      tip: 'Kies een periode en een opgave; de radar stelt de inhoud voor. Haal weg met het kruisje, voeg toe met +. AI schrijft één briefing en iedere zin wijst naar een bron. Download als PDF.'},
  ];
  const counts = {};
  const countLine = route => {
    const c = counts;
    if (route === 'bronnen') return c.arrived == null ? '' : `${c.arrived} artikelen`;
    if (route === 'cards') return c.relevant == null ? '' : `${c.relevant} relevant`;
    if (route === 'beoordelen') return c.waiting == null ? '' : `${c.waiting} wachten`;
    if (route === 'developments') return c.followed == null ? '' : `${c.followed} gevolgd`;
    if (route === 'summary') return 'PDF';
    return '';
  };


  /* Een stap met een laag krijgt achter haar tip wat die laag doet (lagen[].wat in de transitiekaart). De kaart is groot: zij laadt
     pas bij de eerste tip in de ketenbalk of bij de uitleg. */
  const lagen = {};
  let lagenGeladen = null;
  const tipVan = step => [step.tip, lagen[step.laag]].filter(Boolean).join(' ');
  const stappen = () => STEPS.map(step => `<li><strong>${esc(step.name)}</strong> <span class="chain-who ${step.who}">${esc(WHO[step.who][0])}</span><br>${esc(tipVan(step))}</li>`).join('');
  const laadLagen = () => lagenGeladen || (lagenGeladen = fetch('/api/transitiekaart', {headers: {Accept: 'application/json'}})
    .then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(data => {
      for (const laag of data?.kaart?.lagen || []) lagen[laag.id] = laag.wat;
      render();
      dialog.querySelector('.guide-steps').innerHTML = stappen();
    }));

  /* De tellers en het wie-label staan onder iedere menuknop. De knoppen zelf staan vast in index.html. */
  const render = () => {
    STEPS.forEach(step => {
      const meta = document.querySelector(`[data-chain-meta="${step.route}"]`);
      if (!meta) return;
      const [who, whoText] = WHO[step.who];
      meta.innerHTML = `<span class="chain-who ${step.who}" title="${esc(whoText)}">${esc(who)}</span><span class="chain-count">${esc(countLine(step.route))}</span>${window.tip(tipVan(step), `Uitleg over ${step.name}`)}`;
    });
    // Op een smal scherm schuift de balk; houd de actieve stap in beeld.
    const nav = document.querySelector('.primary-nav.chain');
    const active = nav?.querySelector('.nav-button.active')?.closest('.chain-step, .chain-admin');
    if (nav && active && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = Math.max(0, active.offsetLeft - nav.offsetLeft - 24);
  };
  /* Tooltips staan vast in het venster, zodat een scrollende balk ze niet afknipt. */
  const placeTip = event => {
    const tipEl = event.target.closest?.('.tip');
    if (!tipEl) return;
    if (tipEl.closest('[data-chain-meta]')) laadLagen();
    const text = tipEl.querySelector('.tip-text');
    const rect = tipEl.getBoundingClientRect();
    const width = Math.min(304, innerWidth * .8);
    text.style.left = `${Math.max(8, Math.min(innerWidth - width - 8, rect.left + rect.width / 2 - width / 2))}px`;
    const below = rect.bottom + 8;
    text.style.top = `${below + 160 > innerHeight && rect.top > 180 ? Math.max(8, rect.top - 8 - text.offsetHeight) : below}px`;
  };
  document.addEventListener('mouseover', placeTip);
  document.addEventListener('focusin', placeTip);
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && document.activeElement?.classList.contains('tip-button')) document.activeElement.blur(); });

  let lastLoad = 0;
  const loadCounts = async () => {
    if (Date.now() - lastLoad < 20000) return;
    lastLoad = Date.now();
    const get = path => fetch(path, {headers: {Accept: 'application/json'}}).then(r => (r.ok ? r.json() : null)).catch(() => null);
    const [feed, placements] = await Promise.all([get('/api/research/signal-feed?limit=1'), get('/api/research/placements')]);
    if (feed?.intake) Object.assign(counts, {arrived: feed.intake.arrived, inScope: feed.intake.in_scope, carded: feed.total, relevant: feed.counts?.haakt_aan ?? 0});
    if (placements?.counts) Object.assign(counts, {waiting: (placements.counts.proposals || 0) + (placements.counts.candidates || 0), followed: (placements.targets || []).length});
    render();
  };

  /* Uitleg: de keten, wie wat doet en de begrippen. */
  const dialog = document.createElement('dialog');
  dialog.className = 'guide-dialog';
  dialog.setAttribute('aria-labelledby', 'guide-title');
  dialog.innerHTML = `<form method="dialog" class="guide-close"><button type="submit" class="secondary" aria-label="Sluit uitleg">Sluiten</button></form>
    <h2 id="guide-title">Hoe werkt de radar?</h2>
    <p>De radar volgt biotech voor voedsel en landbouw. Hij brengt de stroom artikelen terug tot de relevante signalen en bundelt die tot ontwikkelingen.</p>
    <ol class="guide-steps">${stappen()}</ol>
    <h3>Wat doet AI, wat doet de mens?</h3>
    <ul>
      <li><span class="chain-who regel">Regel</span> vaste code. Altijd dezelfde uitkomst.</li>
      <li><span class="chain-who ai">AI</span> een taalmodel doet een voorzet. Iedere voorzet heeft een bronpassage.</li>
      <li><span class="chain-who mens">Mens</span> een medewerker beslist. Een oordeel van een medewerker gaat altijd voor.</li>
      <li>AI-uitkomsten zijn hypotheses. Ze zijn geen RVO-standpunt en geen beleidsadvies.</li>
      <li>Iedere beslissing wordt als nieuwe versie bewaard. Niets wordt stil overschreven.</li>
    </ul>
    <h3>Begrippen</h3>
    <dl class="guide-terms">
      <dt>Signaal</dt><dd>Eén artikel, samengevat in een signaalkaart met bronpassages.</dd>
      <dt>Relevant (haakt aan)</dt><dd>Een bedrijf of organisatie doet iets dat bijdraagt aan de voedseltransitie, of Nederlands of Europees beleid raakt voedsel.</dd>
      <dt>Opgave</dt><dd>Een deelopgave uit de transitiekaart, met een code als VT-EIWIT. De triage vraagt alle deelopgaven en het pad afbouw en ombouw van consumptie.</dd>
      <dt>Regio</dt><dd>Waar het signaal speelt: Nederland, Europa of buiten Europa. Een vaste regel leest vestiging, locatie en Nederlandse betrokkenheid op de signaalkaart. Geen AI.</dd>
      <dt>Signaalpaneel</dt><dd>De signaalkaart opent rechts naast de pagina. Blader met Vorige en Volgende of met de pijltjestoetsen. Esc sluit.</dd>
      <dt>Ontwikkeling</dt><dd>Een verandering die we volgen, onderbouwd met meerdere signalen over tijd.</dd>
      <dt>Kandidaat</dt><dd>Een mogelijke nieuwe ontwikkeling die AI vond. Een medewerker beslist of we die volgen.</dd>
      <dt>Duiding</dt><dd>Een AI-voorzet over transitie, knelpunten of instrumenten van RVO. Alleen op verzoek.</dd>
    </dl>
    <p class="small muted">Dit is een prototype. Iedereen ziet dezelfde gegevens en dezelfde beoordelingen.</p>`;

  const welcome = document.createElement('aside');
  welcome.className = 'welcome';
  welcome.setAttribute('aria-label', 'Welkom');
  welcome.innerHTML = `<p><strong>Welkom bij de Biotech Radar.</strong> Start toont de nieuwste relevante signalen en wat op u wacht. Signalen, Onder de radar, Ontwikkelingen en Summary volgen de keten van artikel naar summary. Database toont alles wat binnenkwam. Klik op Uitleg voor wie wat doet.</p>
    <div class="welcome-actions"><button type="button" class="secondary small-button" data-guide-open>Hoe werkt de radar?</button><button type="button" class="small-button" data-welcome-close>Begrepen</button></div>`;
  const seen = () => { try { return localStorage.getItem('radar-welkom') === '1'; } catch { return false; } };
  welcome.hidden = seen();
  welcome.addEventListener('click', event => {
    if (event.target.closest('[data-welcome-close]')) { welcome.hidden = true; try { localStorage.setItem('radar-welkom', '1'); } catch {} }
  });
  document.addEventListener('click', event => {
    if (event.target.closest('[data-guide-open]')) { dialog.showModal(); laadLagen(); }
    const go = event.target.closest('[data-go-route]');
    if (go && typeof setRoute === 'function') setRoute(go.dataset.goRoute);
  });

  /* Beheer: ieder onderdeel klapt in en uit. De AI-stappen en onderdelen met data-admin-open staan standaard open. */
  const makeAdminCollapsible = () => {
    document.querySelectorAll('section[data-route="admin"], section[data-route="ai"]').forEach(section => {
      const heading = section.querySelector(':scope > h2');
      if (!heading || heading.querySelector('.admin-toggle')) return;
      const open = section.dataset.route === 'ai' || section.hasAttribute('data-admin-open');
      section.classList.add('admin-card');
      section.classList.toggle('is-collapsed', !open);
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'admin-toggle';
      button.setAttribute('aria-expanded', String(open));
      button.append(...heading.childNodes);
      heading.append(button);
      button.addEventListener('click', () => {
        const collapsed = section.classList.toggle('is-collapsed');
        button.setAttribute('aria-expanded', String(!collapsed));
      });
    });
  };

  const mount = () => {
    makeAdminCollapsible();
    const header = document.querySelector('.app-header');
    if (!header) return;
    header.after(welcome);
    document.body.append(dialog);
    // De balk toont geen tellers meer; de startpagina laadt ze per blok op verzoek. Geen vraag aan de server bij iedere pagina.
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once: true});
  else mount();
})();
