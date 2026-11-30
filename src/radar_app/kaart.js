/* Ontwikkelingen en de Transitieradar: twee pagina's op dezelfde gegevens als followed.js (event followed:loaded). Geen eigen modelaanroep.
   - Ontwikkelingen (#dev-kaart-root): één lijst over alle transities. Per transitie en opgave een tabel die sorteert op kolom en
     filtert op fase, met een groep per deelopgave. Een klik op een rij opent de korte ontwikkelkaart in een zijpaneel; daaruit opent
     de hele ontwikkelkaart (het dossier) met "Werk aan deze ontwikkeling" eronder (followed.js). data-dk-vorm zegt wat er staat:
     lijst, paneel of kaart.
   - Transitieradar (#dev-radar-root): per opgave met ontwikkelingen een fasebord over de volle breedte: een band voor opbouw en een
     voor afbouw, met de fasen van de X-curve als kolommen en een kaartje per ontwikkeling. Kies een opgave, dan staat alleen die
     opgave er, met daaronder haar deelopgaven per fase. Een kaartje opent de hele ontwikkelkaart op Ontwikkelingen.
   De teksten van de lijst, het paneel en het dossier staan in kaarten/ontwikkelkaart.yaml (d.kaart.ontwikkelkaart). */
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const LIJST = 'dev-kaart-root', RADAR = 'dev-radar-root';
  const vak = (wortel, naam) => document.getElementById(wortel)?.querySelector(`[data-dk-vak="${naam}"]`);
  const MAANDEN = ['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec'];
  const datumNl = v => { if (!v) return 'datum onbekend'; const d = new Date(String(v).slice(0, 10) + 'T12:00:00'); return Number.isNaN(d.getTime()) ? 'datum onbekend' : `${d.getDate()} ${MAANDEN[d.getMonth()]} ${d.getFullYear()}`; };
  const RICHTING_KLASSE = {versterkt: 'plus', remt: 'min', gemengd: 'gemengd', onbekend: 'nuance', stil: 'stil'};
  /* open: wat er open staat op Ontwikkelingen. null is alleen de lijst; anders één ontwikkeling als korte kaart in het paneel of als
     hele kaart, met van (lijst of radar) voor de knop Terug. tabel: per opgave de gekozen kolom, richting en fase van de tabel.
     dicht: de ingeklapte transities, opgaven en dossierblokken. opgave en innovatie gelden alleen op de Transitieradar. */
  const state = {data: null, open: null, gemeld: null, zoek: '', status: 'alle', bevestigen: false, tabel: new Map(), dicht: new Set(),
    melding: '', opgave: '', innovatie: '', bericht: '', stap: null, regio: ''};
  const gekozen = () => state.open?.id || null;

  const api = async (path, body) => {
    const response = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : undefined);
    const json = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(json.message || json.error || `HTTP ${response.status}`);
    return json;
  };
  const chip = (tekst, klasse = '') => `<span class="dk-chip ${klasse}">${esc(tekst)}</span>`;
  // Vaste uitleg staat achter één ⓘ (zelfde opmaak als in de stappen).
  const uitleg = html => `<details class="fd-uitleg"><summary title="Uitleg" aria-label="Uitleg">ⓘ</summary><div class="small muted">${html}</div></details>`;
  const naamVan = (lijst, id) => (lijst || []).find(x => x.id === id)?.naam || id || '';
  const meervoud = (n, een, meer) => `${n} ${n === 1 ? een : meer}`;

  /* ---------------------------------------------------------------- het fasebord (Transitieradar) */
  /* Per opgave een bord met een band per kant (opbouw, afbouw) en de fasen van die kant als kolommen. Een kaartje is één
     ontwikkeling: de plek is haar fase (zonder gekozen opgave de fase van de ontwikkeling, met gekozen opgave de fase voor die
     opgave), de kleur links het onderdeel van haar kern. Een kaartje met stippelrand is een voorstel van Jev. Afbouw staat er
     altijd, ook leeg: zo ziet de lezer dat er nog niets afbouwt. De richting kleurt de nummers bij de deelopgaven. */
  const KLEUR = {versterkt: '#154273', remt: '#a90061', gemengd: '#4bcee7', onbekend: '#8a94a6'};
  // Kleur per onderdeel in de volgorde van de kaart (paden_criteria.onderdelen); zonder onderdeel grijs.
  const ONDERDEEL_KLEUR = ['#154273', '#4bcee7', '#a90061'], ZONDER_ONDERDEEL = '#c3cad5';
  const onderdeelVan = o => (o.kern || o.kern_voorstel)?.onderdeel || null;
  const onderdeelKleur = (d, onderdeel) => ONDERDEEL_KLEUR[(d.kaart.onderdelen || []).indexOf(onderdeel)] || ZONDER_ONDERDEEL;
  // Per kant de naam, wat zij betekent en de lijn van de X-curve boven de kolommen (stijgt bij opbouw, daalt bij afbouw).
  const KANT = {opbouw: ['Opbouw', 'het nieuwe groeit', 'M0 34 C 210 34, 290 6, 500 6'], afbouw: ['Afbouw', 'het oude verdwijnt', 'M0 6 C 210 6, 290 34, 500 34']};
  const betekenisVan = (d, f) => String(d.kaart.fase_betekenis?.[f] || '').replace(/^(Opbouw|Afbouw)\.\s*/, '');
  const verschoven = it => Boolean(it.eerder && it.plek && (it.eerder.fase !== it.plek.fase || it.eerder.kant !== it.plek.kant));
  /* Innovatie van een ontwikkeling: van de mens, anders het voorstel uit de signalen; de hoofdinnovatie eerst. Het filter werkt
     op beide en op alles wat zij ook raakt. */
  const ZONDER = 'zonder';
  const innovatieVan = o => (o.innovatie || o.innovatie_voorstel)?.ids || [];
  const pastBijInnovatie = o => { const ids = innovatieVan(o); return !state.innovatie || (state.innovatie === ZONDER ? !ids.length : ids.includes(state.innovatie)); };
  /* Wat een specialist nog bevestigt: de innovatie, en per opgave of zij klopt en in welke fase. Het werk staat in de stappen. */
  const teBevestigen = o => [
    ...(o.innovatie ? [] : ['innovatie']),
    ...(o.opgaven || []).flatMap(x => [...(x.herkomst !== 'mens' ? ['opgave'] : []), ...(x.plek?.herkomst !== 'mens' ? ['fase'] : [])]),
  ];
  const teBevestigenTekst = n => `${esc(n)} te bevestigen`;
  // De plek van een ontwikkeling bij één deelopgave. Zonder opgaven telt het kernvoorstel uit de triage als enige opgave.
  const opDeOpgave = (o, deel) => {
    const opgave = (o.opgaven || []).find(x => x.deelopgave === deel);
    const kern = o.kern || o.kern_voorstel;
    if (!opgave && kern?.deelopgave !== deel) return null;
    const plek = opgave ? opgave.plek : o.fase || o.fase_voorstel;
    const opgaveVoorstel = opgave ? opgave.herkomst !== 'mens' : kern.herkomst !== 'mens';
    const internationaal = opgave ? opgave.plek_internationaal : o.fase_internationaal;
    return {plek: plek?.fase ? plek : null, eerder: opgave?.plek_eerder?.fase ? opgave.plek_eerder : null,
      internationaal: internationaal?.fase ? internationaal : null,
      richting: opgave?.richting || 'onbekend', voorstel: opgaveVoorstel || plek?.herkomst !== 'mens'};
  };
  // Zonder gekozen opgave: de fase van de ontwikkeling en de richting voor haar hoofdopgave.
  const algemeen = o => {
    const plek = o.fase || o.fase_voorstel;
    return {plek: plek?.fase ? plek : null, eerder: null, internationaal: o.fase_internationaal || null,
      richting: o.opgaven?.[0]?.richting || 'onbekend', voorstel: !o.fase};
  };
  /* De opgaven in kaartvolgorde, elk met haar transitie en deelopgaven. Een ontwikkeling hoort bij een opgave als zij een van haar
     deelopgaven raakt; haar plek is die van de eerste geraakte deelopgave met een fase, in de volgorde van haar opgaven. */
  const opgavenVan = d => (d.kaart.transities || []).flatMap(t => t.opgaven.map(op => ({...op, transitie: t})));
  const opDeOpgaveVan = (o, op) => {
    const delen = [...(o.opgaven || []).map(x => x.deelopgave), (o.kern || o.kern_voorstel)?.deelopgave].filter(id => op.deelopgaven.includes(id));
    const plekken = [...new Set(delen)].map(deel => opDeOpgave(o, deel)).filter(Boolean);
    return plekken.find(p => p.plek) || plekken[0] || null;
  };
  const doorFilters = o => pastBijInnovatie(o) && (!state.bevestigen || teBevestigen(o).length > 0);
  /* De ontwikkelingen die de filters doorlaten, met hun plek. Het nummer is de plek in de hele lijst, zodat het niet
     verspringt als een filter verandert. */
  const metPlek = (d, plekVan) => d.followed.flatMap((o, i) => {
    if (!doorFilters(o)) return [];
    const plek = plekVan(o);
    return plek ? [{...plek, o, nr: i + 1}] : [];
  });
  const gekozenOpgave = d => opgavenVan(d).find(op => op.id === state.opgave);
  const zichtbaar = d => { const op = gekozenOpgave(d); return metPlek(d, o => op ? opDeOpgaveVan(o, op) : algemeen(o)); };
  // Een fasenaam toont bij aanwijzen of focus wat de fase betekent (tekst uit de kaart, dezelfde als Jev krijgt).
  const faseKop = (d, kant, f) => `<span class="dk-bord-fase ${esc(kant)}" tabindex="0" data-dk-bord-fase="${esc(f)}">${esc(f)}<span class="dk-tip" role="tooltip">${esc(betekenisVan(d, f))}</span></span>`;
  const kaartje = (d, it) => {
    const o = it.o, onderdeel = onderdeelVan(o), nieuw = o.period?.new_since || 0, open = teBevestigen(o).length;
    const vlaggen = [verschoven(it) ? `<span class="dk-eerder">was ${esc(it.eerder.fase)}</span>` : '',
      it.richting === 'remt' || it.richting === 'gemengd' ? chip(it.richting, RICHTING_KLASSE[it.richting]) : '',
      open ? `<span class="dk-open">${teBevestigenTekst(open)}</span>` : '',
      it.internationaal ? `<span class="dk-int-chip">${esc(vul(d.kaart.ontwikkelkaart.standen.bord.chip, {fase: it.internationaal.fase}))}</span>` : ''].join('');
    return `<li><button type="button" class="dk-kaartje${it.voorstel ? ' voorstel' : ''}${gekozen() === o.baseline_id ? ' actief' : ''}" style="--onderdeel:${onderdeelKleur(d, onderdeel)}"
      data-dk-open="${esc(o.baseline_id)}" data-dk-fase="${esc(it.plek?.fase || '')}" aria-current="${gekozen() === o.baseline_id}">
      <span class="dk-kaartje-naam"><span class="dk-nr">${esc(it.nr)}</span>${esc(o.title)}</span>
      <small>${esc(onderdeel || 'onderdeel onbekend')} · ${esc(meervoud(o.counts?.akkoord || 0, 'signaal', 'signalen'))}${nieuw ? ` · <span class="dk-plus">+${esc(nieuw)} nieuw</span>` : ''}</small>
      ${vlaggen ? `<span class="dk-vlaggen">${vlaggen}</span>` : ''}</button></li>`;
  };
  // Binnen een fase: de meeste signalen met akkoord bovenaan, dan het nummer.
  const sorteer = items => [...items].sort((a, b) => (b.o.counts?.akkoord || 0) - (a.o.counts?.akkoord || 0) || a.nr - b.nr);
  const kaartjes = (d, items) => sorteer(items).map(it => kaartje(d, it)).join('');
  const band = (d, kant, items) => {
    const fasen = d.kaart.fasen[kant] || [], hier = items.filter(it => it.plek?.kant === kant);
    const [naam, zin, lijn] = KANT[kant] || [kant, '', ''];
    const cellen = hier.length
      ? fasen.map(f => `<ol class="dk-bord-cel" aria-label="${esc(naam)}, ${esc(f)}">${kaartjes(d, hier.filter(it => it.plek.fase === f)) || '<li class="dk-bord-leeg" aria-hidden="true">–</li>'}</ol>`).join('')
      : `<p class="dk-bord-niets small">Nog geen ontwikkeling in ${esc(naam.toLowerCase())}.</p>`;
    return `<div class="dk-band ${esc(kant)}" data-dk-band="${esc(kant)}" style="--fasen:${fasen.length}">
      <div class="dk-band-naam"><strong>${esc(naam)}</strong><small>${esc(zin)}</small></div>
      ${lijn ? `<svg class="dk-band-lijn" viewBox="0 0 500 40" preserveAspectRatio="none" aria-hidden="true"><path d="${lijn}" vector-effect="non-scaling-stroke"/></svg>` : ''}
      ${fasen.map(f => faseKop(d, kant, f)).join('')}${cellen}</div>`;
  };
  const bord = (d, items) => `<div class="dk-bord">${Object.keys(d.kaart.fasen || {}).map(kant => band(d, kant, items)).join('')}</div>`;
  /* Eén legenda boven de opgaven: het onderdeel (kleur links) met de uitleg uit de kaart, en wat de tekens op een kaartje zeggen. */
  const legenda = d => `<div class="dk-legenda small"><span class="dk-lens-label">Onderdeel</span>
    ${[...(d.kaart.onderdelen || []), null].map(x => `<span><i style="background:${onderdeelKleur(d, x)}"></i>${esc(x || 'nog onbekend')}</span>`).join('')}
    ${d.kaart.onderdeel_uitleg ? uitleg(esc(d.kaart.onderdeel_uitleg)) : ''}
    <span class="dk-legenda-rest"><span><i class="open"></i>stippelrand: voorstel van Jev</span><span class="dk-eerder">verschoven in drie maanden</span><span><span class="dk-plus">+n nieuw</span> nieuwe signalen</span></span></div>`;
  /* Onder de opgaven: één regel; uitklappen toont wat iedere fase betekent (tekst uit de kaart, dezelfde als Jev krijgt). */
  const faseLegenda = d => {
    const fasen = d.kaart.fasen || {};
    const kolom = kant => `<div><h4><i class="lijn ${esc(kant)}"></i>${esc((KANT[kant] || [kant])[0])}</h4><dl>${(fasen[kant] || []).map(f => `<div data-dk-legenda-fase="${esc(f)}"><dt>${esc(f)}</dt><dd>${esc(betekenisVan(d, f))}</dd></div>`).join('')}</dl></div>`;
    return `<details class="dk-fase-legenda"><summary><span class="dk-info" aria-hidden="true">i</span>Wat betekenen de fasen?</summary>
      <div class="dk-fase-kolommen">${Object.keys(fasen).map(kolom).join('')}</div></details>`;
  };

  /* ---------------------------------------------------------------- filters */
  /* De werkregel: innovatie (alleen innovaties met een ontwikkeling, per type) en "te bevestigen". De opgave kiest u op de kaart van de opgave. */
  const opgaveTelling = d => opgavenVan(d).map(op => ({op, items: metPlek(d, o => opDeOpgaveVan(o, op))}));
  // "Te bevestigen" filtert op beide pagina's op de gevolgde ontwikkelingen met werk in de stappen.
  const bevestigKnop = d => {
    const open = d.followed.reduce((n, o) => n + teBevestigen(o).length, 0);
    return open ? `<button type="button" class="dk-bevestigen" data-dk-bevestigen aria-pressed="${state.bevestigen}">${esc(meervoud(open, 'voorstel', 'voorstellen'))} te bevestigen</button>` : '';
  };
  const filters = d => {
    const F = d.kaart.ontwikkelkaart.overzicht.filter, telling = new Map();
    for (const o of d.followed) { const ids = innovatieVan(o); for (const id of ids.length ? ids : [ZONDER]) telling.set(id, (telling.get(id) || 0) + 1); }
    if (state.innovatie && !telling.has(state.innovatie)) state.innovatie = '';
    const optie = (id, label, n) => `<option value="${esc(id)}" data-dk-innovatie="${esc(id)}"${state.innovatie === id ? ' selected' : ''}>${esc(label)}${n ? ` (${n})` : ''}</option>`;
    const groepen = (d.kaart.innovatietypen || []).map(t => [t, (d.kaart.innovaties || []).filter(i => i.type === t.id && telling.has(i.id))]).filter(([, lijst]) => lijst.length)
      .map(([t, lijst]) => `<optgroup label="${esc(t.naam)}">${lijst.map(i => optie(i.id, i.naam, telling.get(i.id))).join('')}</optgroup>`).join('');
    return `<div class="dk-filters">
      <label class="dk-innovatie-filter">${esc(F.innovatie)} <select data-dk-innovatie-kies>${optie('', F.alle, 0)}${groepen}${telling.has(ZONDER) ? optie(ZONDER, F.zonder, telling.get(ZONDER)) : ''}</select></label>
      ${bevestigKnop(d)}
    </div>`;
  };

  /* ---------------------------------------------------------------- kop en opgaven (Transitieradar) */
  const opgaveLabel = op => `${op.id} ${op.naam}`;
  const telInTransitie = (telling, t) => new Set(telling.filter(x => x.op.transitie.id === t.id).flatMap(x => x.items.map(it => it.o.baseline_id))).size;
  /* De lens: het domein en de transities uit de kaart, met het aantal ontwikkelingen. Een transitie zonder ontwikkeling staat grijs. */
  const lens = (d, telling) => `<div class="dk-lens">
    ${d.kaart.lens ? `<span class="dk-lens-label">Domein</span><span class="dk-lens-domein">${esc(d.kaart.lens)}</span>` : ''}
    <span class="dk-lens-label">Transitie</span>${(d.kaart.transities || []).map(t => { const n = telInTransitie(telling, t);
      return `<span class="dk-lens-transitie${n ? ' aan' : ''}">${n ? '✓ ' : ''}${esc(t.naam)} <span class="dk-teller">${n}</span></span>`; }).join('')}</div>`;
  /* Het kruimelpad: lens > transitie > opgave. Een klik op lens of transitie toont weer alle opgaven. */
  const kruimel = (d, telling) => {
    const op = gekozenOpgave(d);
    const transities = op ? [op.transitie] : (d.kaart.transities || []).filter(t => telInTransitie(telling, t));
    const terug = tekst => op ? `<button type="button" class="dk-link" data-dk-opgave="">${esc(tekst)}</button>` : `<span>${esc(tekst)}</span>`;
    return `<p class="dk-kruimel small">${d.kaart.lens ? `${terug(d.kaart.lens)} › ` : ''}${transities.map(t => terug(t.naam)).join(', ')}${op ? ` › <strong>${esc(opgaveLabel(op))}</strong>` : ''}</p>`;
  };
  const radarKop = d => {
    const telling = opgaveTelling(d);
    if (state.opgave && !telling.some(x => x.op.id === state.opgave && x.items.length)) state.opgave = '';
    const op = gekozenOpgave(d);
    return `${lens(d, telling)}${kruimel(d, telling)}<h2 class="dk-paginatitel">${esc(op ? opgaveLabel(op) : 'Wat beweegt er?')}</h2>
      <div class="dk-werkregel">${filters(d)}${wacht(d)}</div>`;
  };
  /* De deelopgaven van de gekozen opgave per fase: waar de opgavemanager op stuurt. Een nummer opent de ontwikkeling.
     Een ontwikkeling die twee deelopgaven raakt, staat in beide rijen. Afbouw staat er alleen bij als een ontwikkeling daar staat. */
  const deelopgaven = (d, op) => {
    const fasen = d.kaart.fasen || {opbouw: [], afbouw: []};
    const rijen = op.deelopgaven.map(deel => ({deel, items: metPlek(d, o => opDeOpgave(o, deel))}));
    const kolommen = ['opbouw', 'afbouw'].filter(kant => kant === 'opbouw' || rijen.some(r => r.items.some(it => it.plek?.kant === kant)))
      .flatMap(kant => (fasen[kant] || []).map(fase => ({kant, fase})));
    const zonderFase = rijen.some(r => r.items.some(it => !it.plek));
    const nummer = it => { const kleur = KLEUR[it.richting] || KLEUR.onbekend;
      return `<button type="button" class="dk-nummer${it.voorstel ? ' voorstel' : ''}" style="--kleur:${kleur}" data-dk-open="${esc(it.o.baseline_id)}" title="${esc(it.nr)}. ${esc(it.o.title)}">${esc(it.nr)}</button>`; };
    const cel = items => `<span class="dk-cel">${items.map(nummer).join('')}</span>`;
    return `<div class="dk-deelopgaven" role="table" aria-label="Deelopgaven per fase" style="--kolommen:${kolommen.length + (zonderFase ? 1 : 0)}">
      <span></span>${kolommen.map(k => `<span class="dk-deel-fase"><span>${esc(k.fase)}</span></span>`).join('')}${zonderFase ? '<span class="dk-deel-fase"><span>nog geen fase</span></span>' : ''}
      ${rijen.map(r => `<span class="dk-deel-naam${r.items.length ? '' : ' leeg'}" data-dk-deel="${esc(r.deel)}">${esc(naamVan(d.kaart.deelopgaven, r.deel))}</span>
        ${kolommen.map(k => cel(r.items.filter(it => it.plek?.kant === k.kant && it.plek.fase === k.fase))).join('')}${zonderFase ? cel(r.items.filter(it => !it.plek)) : ''}`).join('')}
    </div>`;
  };
  /* Eén opgave: kop met tellers, het fasebord, wat nog geen fase heeft, en bij een gekozen opgave haar deelopgaven per fase. */
  const opgaveBlok = (d, {op, items}) => {
    const open = state.opgave === op.id;
    const nieuw = items.reduce((n, it) => n + (it.o.period?.new_since || 0), 0), n = items.filter(verschoven).length;
    const tellers = [meervoud(items.length, 'ontwikkeling', 'ontwikkelingen'), n ? `<strong>${n} verschoven</strong>` : '', nieuw ? `+${nieuw} nieuwe signalen` : ''].filter(Boolean).join(' · ');
    const zonderFase = items.filter(it => !it.plek && !it.internationaal), alleenInt = items.filter(it => !it.plek && it.internationaal);
    const B = d.kaart.ontwikkelkaart.standen.bord;
    return `<section class="dk-opgave" data-dk-opgave-blok="${esc(op.id)}">
      <div class="dk-opgave-top"><button type="button" class="dk-opgave-kop" data-dk-opgave="${open ? '' : esc(op.id)}" aria-expanded="${open}">${esc(opgaveLabel(op))} <span aria-hidden="true">${open ? '▾' : '›'}</span></button><span class="dk-opgave-tellers">${tellers}</span></div>
      ${items.some(it => it.plek) ? bord(d, items) : ''}
      ${alleenInt.length ? `<div class="dk-geen-nl" data-dk-geen-nl><span class="dk-lens-label">${esc(vul(B.strook, {n: alleenInt.length}))}</span><ul>${sorteer(alleenInt).map(it =>
        `<li><button type="button" class="dk-link" data-dk-open="${esc(it.o.baseline_id)}">${esc(it.o.title)}</button> <span class="dk-klein">${esc(vul(B.bij, {fase: it.internationaal.fase}))}</span></li>`).join('')}</ul></div>` : ''}
      ${zonderFase.length ? `<div class="dk-zonder-fase"><span class="dk-lens-label">Nog geen fase</span><ol>${kaartjes(d, zonderFase)}</ol></div>` : ''}
      ${open ? deelopgaven(d, op) : ''}</section>`;
  };
  /* Wat nog stil is: per transitie met ontwikkelingen de opgaven zonder; de andere transities in één regel. */
  const rust = (d, telling) => {
    const transities = d.kaart.transities || [];
    const leeg = transities.filter(t => telInTransitie(telling, t)).flatMap(t => telling.filter(x => x.op.transitie.id === t.id && !x.items.length).map(x => opgaveLabel(x.op)));
    const stil = transities.filter(t => !telInTransitie(telling, t)).map(t => t.naam);
    return `${leeg.length ? `<p class="small muted dk-leeg"><strong>Nog geen ontwikkeling bij:</strong> ${esc(leeg.join(', '))}.</p>` : ''}
      ${stil.length ? `<p class="small muted dk-leeg"><strong>Nog geen ontwikkeling in:</strong> ${esc(stil.join(', '))}.</p>` : ''}`;
  };
  const radarLijst = d => {
    const telling = opgaveTelling(d);
    const blokken = telling.filter(x => state.opgave ? x.op.id === state.opgave : x.items.length);
    const zonder = state.opgave ? [] : d.followed.filter(o => !(o.opgaven || []).length && !(o.kern || o.kern_voorstel) && doorFilters(o));
    return `${blokken.length ? legenda(d) : ''}${blokken.map(x => opgaveBlok(d, x)).join('') || '<p class="small muted">Geen ontwikkeling past bij deze filters.</p>'}
      ${zonder.length ? `<p class="small muted">Nog zonder opgave: ${zonder.map(o => `<button type="button" class="dk-link" data-dk-open="${esc(o.baseline_id)}">${esc(o.title)}</button>`).join(' · ')}.</p>` : ''}
      ${state.opgave ? '' : rust(d, telling)}${blokken.length ? faseLegenda(d) : ''}`;
  };
  const rijenVan = (d, o) => (d.deelopgaven || []).filter(r => (r.ontwikkeling_ids || []).includes(o.baseline_id));
  const wacht = d => {
    const n = d.counts.proposals || 0, m = d.counts.signals_proposed || 0;
    if (!n && !m) return '';
    return `<p class="dk-wacht"><strong>${n} ${n === 1 ? 'voorstel' : 'voorstellen'} en ${m} ${m === 1 ? 'signaal wacht' : 'signalen wachten'} op u</strong> bij <button type="button" class="dk-link" data-dk-route="beoordelen">Onder de radar</button>.</p>`;
  };

  /* ---------------------------------------------------------------- de lijst (Ontwikkelingen) */
  /* Eén rij per ontwikkeling: gevolgd (d.followed) of voorstel van Jev (d.proposals). De tabel en het paneel lezen alleen dit model.
     deelopgaven: alle geraakte deelopgaven; hoofd: de deelopgave van de kern, anders de eerste geraakte.
     innovatie: de namen, de hoofdinnovatie eerst en dan wat de ontwikkeling ook raakt. */
  const laatsteVan = o => {
    const haak = o.dossier?.beweging.haakjes.find(h => h.id === 'laatste_signaal');
    return haak?.waarde?.datum || (o.signals || []).map(s => String(s.published_at || '').slice(0, 10)).filter(Boolean).sort().pop() || null;
  };
  const rijVan = (d, o, status) => {
    const kern = (o.kern || o.kern_voorstel)?.deelopgave, plek = o.fase || o.fase_voorstel, int = o.fase_internationaal;
    const deelopgaven = [...new Set([...(o.opgaven || []).map(x => x.deelopgave), kern].filter(Boolean))];
    return {o, id: o.baseline_id, status, titel: o.title, zin: o.dossier?.kop.zin ?? o.change_sentence,
      innovatie: innovatieVan(o).map(id => naamVan(d.kaart.innovaties, id)), deelopgaven, hoofd: kern || deelopgaven[0] || null,
      fase: plek?.fase ? {id: plek.fase, kant: plek.kant} : null, internationaal: int?.fase ? {id: int.fase, kant: int.kant} : null, oordeel: o.dossier?.beweging.oordeel ?? null,
      akkoord: o.counts?.akkoord || 0, wacht: o.counts?.voorstel || 0, laatste: laatsteVan(o), open: status === 'gevolgd' ? teBevestigen(o).length : 0};
  };
  const alleRijen = d => [...d.followed.map(o => rijVan(d, o, 'gevolgd')), ...d.proposals.map(o => rijVan(d, o, 'voorstel'))];
  const zoekTekst = (d, r) => [r.titel, ...r.innovatie, ...r.deelopgaven.map(id => naamVan(d.kaart.deelopgaven, id))].join(' ').toLocaleLowerCase('nl');
  const filterAan = () => Boolean(state.zoek.trim()) || state.status !== 'alle' || state.bevestigen;
  const inLijst = (d, r) => (state.status === 'alle' || r.status === state.status) && (!state.bevestigen || r.open > 0)
    && zoekTekst(d, r).includes(state.zoek.trim().toLocaleLowerCase('nl'));

  /* De kolommen van de tabel. sleutel geeft de waarde om op te sorteren; null is leeg en staat in beide richtingen achteraan.
     richting is de richting bij de eerste klik op de kop. */
  const faseRang = (K, f) => f ? [...K.fasen.opbouw, ...K.fasen.afbouw].indexOf(f.id) : null;
  const KOLOMMEN = [
    {id: 'titel', sleutel: r => r.titel.toLocaleLowerCase('nl'), richting: 'op'},
    {id: 'fase', sleutel: (r, K) => faseRang(K, r.fase), richting: 'op'},
    {id: 'internationaal', sleutel: (r, K) => faseRang(K, r.internationaal), richting: 'op'},
    {id: 'beweging', sleutel: (r, K) => r.status === 'gevolgd' && r.oordeel ? Object.keys(K.ontwikkelkaart.beweging.oordelen).indexOf(r.oordeel) : null, richting: 'op'},
    {id: 'signalen', sleutel: r => r.akkoord, richting: 'af'},
    {id: 'laatste', sleutel: r => r.laatste, richting: 'af'},
  ];
  const keuzeVan = opgave => state.tabel.get(opgave) || {kolom: null, richting: 'op', fase: ''};
  // Zonder gekozen kolom: gevolgd voor voorstel, dan de meeste signalen met akkoord.
  const standaard = (a, b) => (a.status === b.status ? 0 : a.status === 'gevolgd' ? -1 : 1) || b.akkoord - a.akkoord;
  const sorteerRijen = (K, rijen, {kolom, richting}) => {
    const k = KOLOMMEN.find(x => x.id === kolom);
    if (!k) return [...rijen].sort(standaard);
    const teken = richting === 'op' ? 1 : -1;
    const vergelijk = (a, b) => typeof a === 'string' ? a.localeCompare(b, 'nl') : a - b;
    return rijen.map(r => ({r, w: k.sleutel(r, K)}))
      .sort((a, b) => (a.w == null) - (b.w == null) || (a.w == null ? 0 : teken * vergelijk(a.w, b.w)) || standaard(a.r, b.r)).map(x => x.r);
  };
  const GEEN_FASE = 'geen';
  const faseVan = r => r.fase?.id || GEEN_FASE;

  const faseChip = (OK, r) => r.fase ? `<span class="dk-ok-chip">${esc(r.fase.id)}</span>` : `<span class="dk-ok-chip leeg">${esc(OK.overzicht.fase_geen)}</span>`;
  const bewegingChip = (OK, r) => r.status === 'voorstel' ? `<span class="dk-ok-chip voorstel">${esc(OK.overzicht.voorstel)}</span>`
    : r.oordeel ? `<span class="dk-ok-chip vol ${esc(r.oordeel)}">${esc(OK.beweging.oordelen[r.oordeel]?.naam || r.oordeel)}</span>` : '';
  const rijHtml = (OK, r) => `<tr data-dk-rij="${esc(r.id)}" class="${r.id === gekozen() ? 'gekozen' : ''}${r.status === 'voorstel' ? ' is-voorstel' : ''}">
      <td><button type="button" class="dk-rij-titel" data-dk-rij="${esc(r.id)}">${esc(r.titel)}</button>
        ${r.innovatie.length ? `<small>${esc(r.innovatie.join(' · '))}</small>` : ''}${r.open ? `<small class="dk-open">${teBevestigenTekst(r.open)}</small>` : ''}</td>
      <td>${faseChip(OK, r)}</td><td>${r.internationaal ? `<span class="dk-ok-chip int">${esc(r.internationaal.id)}</span>` : '<span class="dk-klein">–</span>'}</td><td>${bewegingChip(OK, r)}</td>
      <td class="dk-n">${esc(r.akkoord)}${r.wacht ? ` <small title="${esc(telTekst(OK.overzicht.paneel.wacht, r.wacht))}">+${esc(r.wacht)}</small>` : ''}</td>
      <td class="dk-n">${r.laatste ? esc(datumNl(r.laatste)) : '–'}</td></tr>`;
  /* De tabel van één opgave: fasefilter, koppen om te sorteren en een groep per deelopgave (alleen bij meer dan één). Het filter
     toont alleen de fasen die in deze opgave voorkomen, in de volgorde van de kaart. Sorteren gebeurt binnen iedere groep. */
  const tabel = (d, op, rijen) => {
    const K = d.kaart, OK = K.ontwikkelkaart, OV = OK.overzicht, keuze = keuzeVan(op.id);
    const telling = new Map();
    rijen.forEach(r => telling.set(faseVan(r), (telling.get(faseVan(r)) || 0) + 1));
    const fasen = [...K.fasen.opbouw, ...K.fasen.afbouw, GEEN_FASE].filter(f => telling.has(f) || f === keuze.fase);
    const optie = (waarde, label, n) => `<option value="${esc(waarde)}"${keuze.fase === waarde ? ' selected' : ''}>${esc(label)} (${esc(n)})</option>`;
    const filter = `<label class="dk-fasefilter">${esc(OV.fase_filter)} <select data-dk-fasefilter>${optie('', OV.fase_alle, rijen.length)}
      ${fasen.map(f => optie(f, f === GEEN_FASE ? OV.fase_geen : f, telling.get(f) || 0)).join('')}</select></label>`;
    const zichtbaar = keuze.fase ? rijen.filter(r => faseVan(r) === keuze.fase) : rijen;
    const groepen = op.deelopgaven.map(deel => ({deel, rijen: sorteerRijen(K, zichtbaar.filter(r => r.deel === deel), keuze)})).filter(g => g.rijen.length);
    const kop = KOLOMMEN.map(k => {
      const aan = keuze.kolom === k.id;
      return `<th class="dk-k-${esc(k.id)}"${aan ? ` aria-sort="${keuze.richting === 'op' ? 'ascending' : 'descending'}"` : ''}><button type="button" class="dk-sorteer" data-dk-sorteer="${esc(k.id)}"
        title="${esc(vul(OV.sorteer, {kolom: klein(OV.kolommen[k.id])}))}">${esc(OV.kolommen[k.id])}${aan ? `<span aria-hidden="true"> ${keuze.richting === 'op' ? '↑' : '↓'}</span>` : ''}</button></th>`;
    }).join('');
    const body = groepen.map(g => `${groepen.length > 1 ? `<tr class="dk-groep"><td colspan="${KOLOMMEN.length}">${esc(naamVan(K.deelopgaven, g.deel))}</td></tr>` : ''}${g.rijen.map(r => rijHtml(OK, r)).join('')}`).join('');
    return `${filter}${groepen.length ? `<div class="dk-tabel-rol"><table class="dk-rijen"><thead><tr>${kop}</tr></thead><tbody>${body}</tbody></table></div>`
      : `<p class="dk-klein">${esc(OV.geen_treffer)}</p>`}`;
  };
  // Inklappen: een dichte transitie of opgave blijft dicht bij iedere tekening (state.dicht, zoals de blokken van het dossier).
  const klap = (soort, id, klasse, kop, inhoud, extra = '') => {
    const sleutel = `${soort}:${id}`;
    return `<details class="${klasse}" data-dk-klap="${esc(sleutel)}"${extra}${state.dicht.has(sleutel) ? '' : ' open'}><summary>${kop}</summary>${inhoud}</details>`;
  };
  /* Per transitie de opgaven met rijen, elk met haar tabel. Een rij hoort bij een opgave als zij een van haar deelopgaven raakt; zij
     staat dan bij haar hoofd als dat in deze opgave valt, anders bij de eerste geraakte deelopgave van deze opgave. Een ontwikkeling
     die twee opgaven raakt, staat in beide; de teller van de transitie telt haar één keer. */
  const transitieLijst = (d, rijen) => {
    const OV = d.kaart.ontwikkelkaart.overzicht, filter = filterAan();
    const zichtbaar = rijen.filter(r => inLijst(d, r));
    const opgaven = opgavenVan(d).map(op => ({op, rijen: zichtbaar.flatMap(r => {
      const deel = op.deelopgaven.includes(r.hoofd) ? r.hoofd : r.deelopgaven.find(id => op.deelopgaven.includes(id));
      return deel ? [{...r, deel}] : [];
    })}));
    const transities = (d.kaart.transities || []).map(t => {
      const hier = opgaven.filter(x => x.op.transitie.id === t.id), met = hier.filter(x => x.rijen.length), zonder = hier.filter(x => !x.rijen.length);
      const n = new Set(met.flatMap(x => x.rijen.map(r => r.id))).size;
      if (!n) return filter ? '' : `<div class="dk-transitie leeg"><h3>${esc(t.naam)}</h3><span class="dk-tel">${esc(vul(OV.transitie_leeg, {n: t.opgaven.length}))}</span></div>`;
      const opgaveBlokken = met.map(({op, rijen: hier}) => klap('opgave', op.id, 'dk-opg',
        `<span class="dk-code">${esc(op.id)}</span><h4>${esc(op.naam)}</h4><span class="dk-tel">${esc(hier.length)}</span>`,
        `<div class="dk-opg-in">${tabel(d, op, hier)}</div>`, ` data-dk-tabel="${esc(op.id)}"`)).join('');
      return klap('transitie', t.id, 'dk-transitie', `<h3>${esc(t.naam)}</h3><span class="dk-tel">${esc(telTekst(OV.ontwikkelingen, n))}</span>`,
        `${opgaveBlokken}${zonder.length && !filter ? `<p class="dk-opgaven-leeg">${esc(OV.opgaven_leeg)} ${zonder.map(x => `<span>${esc(x.op.naam)}</span>`).join('')}</p>` : ''}`);
    }).join('');
    const zonderOpgave = zichtbaar.filter(r => !r.deelopgaven.length);
    return `${transities || (zonderOpgave.length ? '' : `<p class="dk-klein">${esc(OV.geen_treffer)}</p>`)}
      ${zonderOpgave.length ? `<p class="small muted">Nog zonder opgave: ${zonderOpgave.map(r => `<button type="button" class="dk-link" ${r.status === 'gevolgd' ? 'data-dk-open' : 'data-dk-rij'}="${esc(r.id)}">${esc(r.titel)}</button>`).join(' · ')}.</p>` : ''}`;
  };
  const lijstKop = (d, rijen) => {
    const OV = d.kaart.ontwikkelkaart.overzicht;
    const aantal = status => rijen.filter(r => status === 'alle' || r.status === status).length;
    return `<div class="dk-zoekbalk"><input type="search" class="dk-zoek" data-dk-zoek value="${esc(state.zoek)}" placeholder="${esc(OV.zoek)}" aria-label="${esc(OV.zoek)}">
      ${Object.entries(OV.status).map(([id, naam]) => `<button type="button" class="dk-chipknop" data-dk-status="${esc(id)}" aria-pressed="${state.status === id}">${esc(naam)} <span class="dk-tel">${esc(aantal(id))}</span></button>`).join('')}
      ${bevestigKnop(d)}</div>${wacht(d)}${state.melding ? `<p class="small dk-melding" role="status">${esc(state.melding)}</p>` : ''}`;
  };
  /* De korte ontwikkelkaart in het zijpaneel: soort, beweging en fase, waar zij hangt, de innovatie, de signalen en wat er gebeurt
     (de eerste zinnen van de beschrijving, Nederland eerst). Onderaan de knop naar de hele kaart, of bij een voorstel naar Onder de radar. */
  const korteKaart = (d, r) => {
    const K = d.kaart, OK = K.ontwikkelkaart, P = OK.overzicht.paneel;
    const op = opgavenVan(d).find(x => x.deelopgaven.includes(r.hoofd));
    const pad = [op?.transitie.naam, op?.naam, r.hoofd && naamVan(K.deelopgaven, r.hoofd)].filter(Boolean);
    const ook = r.deelopgaven.filter(id => id !== r.hoofd).map(id => naamVan(K.deelopgaven, id));
    const g = r.o.dossier?.over.gebeurt;
    const zinnen = !g ? [] : g.terugval.length ? g.terugval.map(z => [OK.gebeurt.terugval.naam, z])
      : OK.gebeurt.rijen.flatMap(x => (g.rijen[x.regio] || []).map(z => [x.naam, z]));
    const signalen = [vul(P.akkoord, {n: r.akkoord}), r.wacht ? telTekst(P.wacht, r.wacht) : '', r.laatste ? vul(P.laatste, {datum: datumNl(r.laatste)}) : ''].filter(Boolean);
    return `<article class="dk-zij-kaart" data-dk-zij="${esc(r.id)}">
      <button type="button" class="dk-zij-sluit" data-dk-sluit>${esc(P.sluit)}</button>
      <div class="dk-ok-chips">${bewegingChip(OK, r)}${r.fase ? `<span class="dk-ok-chip">${esc(vul(OK.kop.fase, {fase: r.fase.id}))}</span>` : ''}</div>
      <h3>${esc(r.titel)}</h3>
      ${r.zin ? `<p class="dk-zij-zin">${esc(r.zin)}</p>` : ''}
      ${pad.length ? `<p class="dk-zij-pad">${pad.map(x => `<span>${esc(x)}</span>`).join('')}</p>` : ''}
      <dl class="dk-feiten"><dt>${esc(P.innovatie)}</dt><dd>${r.innovatie.length ? esc(r.innovatie[0]) : `<span class="dk-klein">${esc(P.innovatie_geen)}</span>`}${r.innovatie.length > 1
        ? `<br><span class="dk-klein">${esc(OK.over.innovatie.raakt_ook)}: ${esc(r.innovatie.slice(1).join(' · '))}</span>` : ''}</dd>
        ${ook.length ? `<dt>${esc(P.ook)}</dt><dd>${esc(ook.join(' · '))}</dd>` : ''}
        <dt>${esc(P.signalen)}</dt><dd>${esc(signalen.join(' · '))}</dd></dl>
      <div class="dk-zij-gebeurt"><p class="dk-sub">${esc(P.gebeurt)}</p>${zinnen.length
        ? zinnen.slice(0, P.gebeurt_max).map(([regio, z]) => `<p><b>${esc(regio)}</b> ${esc(z.zin)}</p>`).join('') : `<p class="dk-klein">${esc(P.gebeurt_geen)}</p>`}</div>
      ${r.status === 'gevolgd' ? `<button type="button" class="dk-knop vol" data-dk-open="${esc(r.id)}">${esc(P.open)}</button>`
        : `<button type="button" class="dk-knop vol" data-dk-beoordeel="${esc(r.id)}">${esc(P.beoordeel)}</button>`}
    </article>`;
  };

  /* ---------------------------------------------------------------- dossier */
  /* De ontwikkelkaart: het dossier uit de backend (o.dossier, met ids) en de teksten uit de kaarten (d.kaart). De volgorde van de
     blokken, de koppen, de uitleg en de drempels staan in de ontwikkelkaart. Om te lezen; bevestigen, koppelen en schrijven
     gebeuren in Werk aan deze ontwikkeling, eronder. */
  const getal = n => Number(n || 0).toLocaleString('nl-NL');
  const kans = k => k == null ? '' : Number(k).toLocaleString('nl-NL', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  // Tekst uit de kaart met {naam} ingevuld; een getal krijgt de Nederlandse notatie.
  /* Een kaarttekst midden in een zin: kleine beginletter, behalve bij een afkorting (zoals EU of NGT). */
  const klein = t => /^[A-Z][A-Z]/.test(String(t)) ? String(t) : String(t).charAt(0).toLowerCase() + String(t).slice(1);
  const vul = (tekst, waarden = {}) => String(tekst ?? '').replace(/\{(\w+)\}/g, (heel, naam) => naam in waarden ? (typeof waarden[naam] === 'number' ? getal(waarden[naam]) : String(waarden[naam] ?? '')) : heel);
  const telTekst = ([een, meer], n) => vul(n === 1 ? een : meer, {n});
  const opId = (lijst, id) => (lijst || []).find(x => x.id === id);
  const ROL_KLASSE = {supporting: 'plus', contradicting: 'min', nuancing: 'nuance'};
  const herkomstTag = (d, herkomst, tekst) => `<span class="dk-h ${esc(herkomst)}">${esc(tekst ?? d.kaart.ontwikkelkaart.herkomst_labels[herkomst] ?? herkomst)}</span>`;
  const naarWerk = d => `<button type="button" class="dk-link" data-dk-naar-werk>${esc(d.kaart.ontwikkelkaart.kop.naar_werk)}</button>`;
  // Een noot is het nummer van het signaal in Bewijs; een verwijzing naar een kaart of een signaal zonder akkoord krijgt geen noot.
  const noten = (d, refs, nummers) => (refs || []).filter(id => nummers.has(id)).map(id => `<sup><button type="button" class="dk-noot" data-dk-signaal="${esc(id)}" title="${esc(vul(d.kaart.ontwikkelkaart.bewijs.open_signaal, {n: nummers.get(id)}))}">${nummers.get(id)}</button></sup>`).join('');
  const zin = (d, z, nummers) => `${esc(z.zin)}${noten(d, z.refs, nummers)}`;
  /* Een blok van het dossier klapt in met een klik op de kop. Een dicht blok blijft dicht bij iedere nieuwe tekening (state.dicht).
     De soort geeft de opmaak: dk-blok, of dk-rvo met de blauwe kop. */
  const klapBlok = (d, id, inhoud, {soort = 'dk-blok', klasse = '', waarden, extra = ''} = {}) => {
    const blok = opId(d.kaart.ontwikkelkaart.blokken, id) || {};
    return `<details class="${soort}${klasse ? ` ${esc(klasse)}` : ''}" data-dk-blok="${esc(id)}" data-dk-klap="${esc(id)}"${state.dicht.has(id) ? '' : ' open'}>
      <summary class="${soort}-kop"><h3>${esc(blok.kop)}</h3><span class="dk-blok-vraag">${esc(vul(blok.vraag, waarden))}${extra ? ` ${extra}` : ''}</span></summary>
      <div class="${soort}-in">${inhoud}</div></details>`;
  };
  /* De regio volgt de focus uit de kaart (regio.yaml): eerst Nederland, dan Europa, de rest is context. */
  const regioNaam = (d, scope) => d.kaart.regio?.labels?.[scope] || scope;
  const regioTelling = (d, signalen) => {
    const n = {};
    signalen.forEach(s => { n[s.regio || 'onbekend'] = (n[s.regio || 'onbekend'] || 0) + 1; });
    return (d.kaart.regio?.volgorde || Object.keys(n)).filter(scope => n[scope]).map(scope => [scope, n[scope]]);
  };
  const regioChip = (d, s) => s.regio ? `<span class="dk-regio ${esc(s.regio)}" data-dk-regio-van="${esc(s.regio)}">${esc(regioNaam(d, s.regio))}</span> ` : '';

  /* Kop: soort, oordeel en fase als chips, de titel, de veranderingszin en waar de ontwikkeling hangt. */
  const kopVan = (d, D) => {
    const K = d.kaart, OK = K.ontwikkelkaart, plek = D.kop.plek, oordeel = D.beweging.oordeel;
    const transitie = (K.transities || []).find(t => t.id === plek.transitie);
    const pad = [plek.lens, transitie?.naam, opId(transitie?.opgaven, plek.opgave)?.naam, naamVan(K.deelopgaven, plek.deelopgave), naamVan(K.paden, plek.pad)].filter(Boolean);
    return `<header class="dk-ok-kop">
      <button type="button" class="dk-link dk-ok-terug" data-dk-terug>${esc(OK.kop.terug[state.open?.van || 'lijst'])}</button>
      <div class="dk-ok-chips"><span class="dk-ok-chip vol ${esc(oordeel)}">${esc(OK.beweging.oordelen[oordeel]?.naam)}</span>
        ${D.over.fase ? `<span class="dk-ok-chip">${esc(vul(OK.kop.fase, {fase: D.over.fase.id}))}</span>` : ''}</div>
      <h2>${esc(D.kop.titel)}</h2>
      ${D.kop.zin ? `<p class="dk-intro">${esc(D.kop.zin)}</p>` : ''}
      ${pad.length ? `<p class="dk-ok-pad">${pad.map(x => `<span>${esc(x)}</span>`).join('')}</p>` : ''}</header>`;
  };

  /* Waar gaat het over: de hoofdinnovatie met haar type en wat zij ook raakt, de fase op de X-curve, de verandering en de grenzen
     van de definitie. Mechanismen en tegenvragen levert het dossier alleen bij een technologie. */
  const over = (d, o, D) => {
    const K = d.kaart, T = K.ontwikkelkaart.over, ov = D.over;
    const anker = ov.innovatie.find(i => i.hoofd), ook = ov.innovatie.filter(i => !i.hoofd);
    const noot = anker && opId(K.technologieen, anker.id)?.noot;
    const tegen = ov.tegenvragen.map(t => opId(K.technologieen, t.bron)?.tegenvraag || opId(K.deelopgaven, t.bron)?.tegenvraag).filter(Boolean);
    const partij = (naam, lijst) => lijst.length ? `<li>${esc(naam)} <span>${esc(lijst.join(', '))}</span></li>` : '';
    const partijen = ov.partijen.nl.length || ov.partijen.elders.length
      ? `<ul class="dk-tk-lijst">${partij(T.partijen.nl, ov.partijen.nl)}${partij(T.partijen.elders, ov.partijen.elders)}</ul>` : `<p class="dk-klein">${esc(T.partijen.geen)}</p>`;
    const innovatie = `<article class="dk-tk">
      <header class="dk-tk-kop"><p class="dk-tk-soort">${esc(T.innovatie.soort)}${ov.innovatie.some(i => i.herkomst !== 'mens') ? ` ${herkomstTag(d, 'voorstel')} ${naarWerk(d)}` : ''}</p>
        ${anker ? `<h4 data-dk-hoofdinnovatie="${esc(anker.id)}">${esc(anker.naam)} <span class="dk-ok-chip" title="${esc(T.innovatie.type)}">${esc(naamVan(K.innovatietypen, anker.type))}</span></h4>${noot ? `<p class="dk-tk-uitleg">${esc(noot)}</p>` : ''}`
          : `<p class="dk-klein">${esc(T.innovatie.onbekend)}</p>`}
        ${ook.length ? `<p class="dk-tk-uitleg" data-dk-raakt-ook>${esc(T.innovatie.raakt_ook)}: ${esc(ook.map(i => i.naam).join(' · '))}</p>` : ''}</header>
      <div class="dk-tk-raster">
        ${ov.mechanismen.length ? `<div><p class="dk-sub">${esc(T.innovatie.systeem)}</p><ul class="dk-tk-lijst">${ov.mechanismen.map(m => `<li>${esc(K.mechanismen[m] || m)}</li>`).join('')}</ul></div>` : ''}
        <div><p class="dk-sub">${esc(T.partijen.kop)}</p>${partijen}</div></div>
      ${tegen.length ? `<footer class="dk-tk-tegen"><p class="dk-sub">${esc(T.innovatie.tegenvragen)}</p>${tegen.map(t => `<p>${esc(t)}</p>`).join('')}</footer>` : ''}</article>`;
    const f = ov.fase, lijn = f ? K.fasen?.[f.kant] || [] : [], plek = f ? lijn.indexOf(f.id) : -1;
    const fase = f ? `<b class="dk-fase-naam" data-dk-fase="${esc(f.id)}" data-dk-herkomst="${esc(f.herkomst)}">${esc(f.id)}</b> <span class="dk-klein">${esc(T.fase.kant[f.kant] || f.kant)}</span>
        ${herkomstTag(d, f.herkomst)}${f.herkomst === 'mens' ? '' : ` ${naarWerk(d)}`}
        <ol class="dk-spoor" aria-label="${esc(T.fase.spoor)}">${lijn.map((x, i) => `<li class="${i < plek ? 'voor' : i === plek ? 'nu' : ''}"><span>${esc(x)}</span></li>`).join('')}</ol>
        <p class="dk-klein" data-dk-fase-uitleg>${esc(betekenisVan(d, f.id))}</p>`
      : `<span class="dk-klein">${esc(T.fase.onbekend)}</span>`;
    const def = ov.definitie;
    const grenzen = def && (def.ankers.length || def.grenzen.length) ? `<details class="dk-ok-klap"><summary>${esc(T.definitie.kop)}</summary>
        ${def.ankers.length ? `<ul>${def.ankers.map(a => `<li>${esc(a)}</li>`).join('')}</ul>` : ''}
        ${def.grenzen.length ? `<p class="dk-klein">${esc(T.definitie.grenzen)} ${esc(def.grenzen.join('; '))}.</p>` : ''}</details>` : '';
    return klapBlok(d, 'over', `${innovatie}
      <dl class="dk-feiten"><dt>${esc(T.fase.kop)}</dt><dd>${fase}</dd>${def?.verandering ? `<dt>${esc(T.verandering)}</dt><dd>${esc(def.verandering)}</dd>` : ''}</dl>${grenzen}`);
  };

  /* Wat er gebeurt: de secties van de beschrijving als rij per regio, met het aantal signalen met akkoord in die regio. */
  const gebeurt = (d, o, D, nummers) => {
    const T = d.kaart.ontwikkelkaart.gebeurt, g = D.over.gebeurt;
    if (!g) return klapBlok(d, 'gebeurt', `<p class="dk-klein">${esc(T.geen)}</p>`);
    const rij = (naam, n, zinnen) => `<div class="dk-regio-r"><p class="dk-regio-n dk-sectie">${esc(naam)}${n == null ? '' : `<small>${esc(telTekst(T.signalen, n))}</small>`}</p>
      <ul class="dk-tekst">${zinnen.map(z => `<li>${zin(d, z, nummers)}</li>`).join('')}</ul></div>`;
    const rijen = g.terugval.length ? rij(T.terugval.naam, null, g.terugval)
      : T.rijen.filter(r => g.rijen[r.regio]).map(r => rij(r.naam, D.kop.tellers.regio[r.regio] || 0, g.rijen[r.regio])).join('');
    return klapBlok(d, 'gebeurt', `${rijen ? `<div class="dk-regio-rijen">${rijen}</div>` : ''}
      ${g.tegenbewijs.length ? `<p class="dk-ok-tegen"><strong>${esc(T.tegenbewijs)}.</strong> ${g.tegenbewijs.map(z => zin(d, z, nummers)).join(' ')}</p>` : ''}
      ${g.onbekend.length ? `<details class="dk-ok-klap"><summary>${esc(T.onbekend)}</summary><ul>${g.onbekend.map(x => `<li>${esc(x)}</li>`).join('')}</ul></details>` : ''}`,
    {klasse: `dk-beschrijving ${g.herkomst}`, extra: herkomstTag(d, g.herkomst, T.herkomst[g.herkomst])});
  };

  /* Zet het door: per haak de waarde met de drempel uit de kaart; het oordeel kiest de code met de regels uit de kaart. */
  const balk = stukken => {
    const totaal = stukken.reduce((som, [n]) => som + n, 0);
    return totaal ? `<div class="dk-balk" aria-hidden="true">${stukken.filter(([n]) => n > 0).map(([n, kleur]) => `<i class="${kleur}" style="width:${(100 * n / totaal).toFixed(1)}%"></i>`).join('')}</div>` : '';
  };
  const maandNaam = m => MAANDEN[Number(String(m).slice(5, 7)) - 1] || m;
  const maanden = lijst => lijst.length ? `${maandNaam(lijst[0])}–${maandNaam(lijst[lijst.length - 1])}` : '';
  const spark = (h, regel) => {
    const per = h.waarde.per_maand || [], nu = new Set(h.waarde.nu_maanden), hoogste = Math.max(1, ...per.map(x => x.aandeel ?? 0));
    const breed = 300 / Math.max(1, per.length);
    const staaf = (x, i) => { const hoog = Math.max(1, 36 * (x.aandeel ?? 0) / hoogste); return `<rect class="${nu.has(x.maand) ? 'nu' : ''}" x="${(i * breed + 2).toFixed(1)}" y="${(40 - hoog).toFixed(1)}" width="${(breed - 4).toFixed(1)}" height="${hoog.toFixed(1)}"/>`; };
    const label = (x, i) => i % 3 === 0 || i === per.length - 1 ? `<text x="${(i * breed + 2).toFixed(1)}" y="52">${esc(maandNaam(x.maand))}</text>` : '';
    return `<svg class="dk-spark" viewBox="0 0 300 54" role="img" aria-label="${esc(regel.sub)}: ${esc(per.map(x => `${maandNaam(x.maand)} ${x.aandeel ?? 0}%`).join(', '))}">
      <line x1="0" y1="40" x2="300" y2="40"/>${per.map(staaf).join('')}${per.map(label).join('')}</svg>`;
  };
  /* Twee standen naast elkaar: Nederland bepaalt de plek en de richting, Internationaal is de vergelijking (regio.yaml, stand). */
  const standNaam = (d, stand) => {
    const label = d.kaart.regio.standen[stand];
    return stand === 'internationaal' ? vul(d.kaart.ontwikkelkaart.standen.internationaal.naam, {label}) : label;
  };
  const standBlok = (d, id, inhoud) => `<div class="dk-stand ${esc(id)}" data-dk-stand="${esc(id)}"><p class="dk-stand-naam">${esc(standNaam(d, id))}</p>${inhoud}</div>`;
  const richtingLijn = (d, id, w, r, kleuren) => `<div class="dk-stand-lijn ${esc(id)}" data-dk-stand="${esc(id)}"><p><b>${esc(standNaam(d, id))}</b> ${esc(vul(r.waarde, w))}</p>
    ${balk([[w.versterkt, kleuren[0]], [w.remt, kleuren[1]], [w.onbekend, kleuren[2]]])}</div>`;
  const HAAK = {
    richting: (d, h, r) => `${richtingLijn(d, 'nederland', h.waarde, r, ['lint', 'violet', 'grijs'])}
      ${h.waarde.internationaal ? richtingLijn(d, 'internationaal', h.waarde.internationaal, r, ['donkergrijs', 'middengrijs', 'grijs']) : ''}
      <p class="dk-drempel">${esc(vul(r.uitleg, r))}</p>`,
    fase_stap: (d, h, r) => {
      const w = h.waarde, S = d.kaart.ontwikkelkaart.standen, nl = w.nederland;
      const nederland = w.naar
        ? `<p>${w.van ? `${esc(w.van)} → ` : ''}<b>${esc(w.naar)}</b> ${herkomstTag(d, w.herkomst)}</p>
          <p class="dk-drempel">${nl?.stemmen ? `${esc(vul(S.nederland.basis, nl))} ` : ''}${esc(S.nederland.telt)}</p>`
        : `<p><b>${esc(S.nederland.geen)}</b></p><p class="dk-drempel">${esc(vul(S.nederland.nodig, w.drempel))} ${esc(S.nederland.telt)}</p>`;
      const internationaal = `<p>${w.internationaal ? `<b>${esc(w.internationaal.fase)}</b>` : esc(S.internationaal.geen)}</p><p class="dk-drempel">${esc(S.internationaal.telt)}</p>`;
      return `<div class="dk-standen">${standBlok(d, 'nederland', nederland)}${standBlok(d, 'internationaal', internationaal)}</div>
        <p class="dk-drempel">${w.naar && w.stemmen ? `${esc(vul(r.eerder, {stemmen: w.stemmen, signalen: w.signalen, fase: w.van}))} ` : ''}${esc(r.uitleg)}</p>`;
    },
    tempo: (d, h, r) => `<p>${esc(vul(r.waarde, {...h.waarde, nu_maanden: maanden(h.waarde.nu_maanden), ervoor_maanden: maanden(h.waarde.ervoor_maanden)}))}</p>${spark(h, r)}<p class="dk-drempel">${esc(vul(r.uitleg, r))}</p>`,
    realisatie: (d, h, r) => `<p>${esc(vul(r.waarde, h.waarde))}</p>${balk([[h.waarde.gerealiseerd, 'lint'], [h.waarde.gepland, 'licht'], [h.waarde.overig, 'grijs']])}<p class="dk-drempel">${esc(r.uitleg)}</p>`,
    bewijspunten: (d, h, r) => {
      const deel = opId(d.kaart.deelopgaven, h.waarde.deelopgave), punten = h.waarde.punten || [];
      const rij = p => `<span>${esc(opId(deel?.bewijspunten, p.id)?.vraag || p.id)}</span><span class="dk-antwoord ${esc(p.antwoord)}">${esc(r.antwoorden[p.antwoord])}</span><span class="dk-klein">${esc(kans(p.kans))}</span>`;
      return `${punten.length ? `<div class="dk-bp">${punten.map(rij).join('')}</div>` : ''}<p class="dk-drempel">${herkomstTag(d, 'jev')} ${esc(vul(r.uitleg, {ja_vanaf: kans(r.ja_vanaf), nee_onder: kans(r.nee_onder)}))}</p>`;
    },
    laatste_signaal: (d, h, r) => {
      const w = h.waarde;
      return `<p>${w.datum ? esc(vul(r.waarde, {datum: datumNl(w.datum), dagen: w.dagen})) : esc(r.geen)}${w.wacht ? ` ${esc(telTekst(r.wacht, w.wacht))}` : ''}</p><p class="dk-drempel">${esc(vul(r.uitleg, r))}</p>`;
    },
  };
  const haakRij = (d, h) => {
    const B = d.kaart.ontwikkelkaart.beweging, r = opId(B.haakjes, h.id) || {}, u = B.uitkomsten[h.uitkomst] || {};
    return `<div class="dk-haak" data-dk-haak="${esc(h.id)}" data-dk-uitkomst="${esc(h.uitkomst)}"><span class="dk-i ${esc(h.uitkomst)}" role="img" aria-label="${esc(u.naam)}" title="${esc(u.naam)}">${esc(u.teken)}</span>
      <p class="dk-haak-naam">${esc(r.naam)}<small>${esc(vul(r.sub, {deelopgave: naamVan(d.kaart.deelopgaven, h.waarde?.deelopgave)}))}</small></p>
      <div class="dk-haak-w">${HAAK[h.id] ? HAAK[h.id](d, h, r) : ''}</div></div>`;
  };
  const beweging = (d, o, D) => {
    const K = d.kaart, B = K.ontwikkelkaart.beweging, bw = D.beweging, oordeel = B.oordelen[bw.oordeel] || {}, regel = B.regels[bw.regel] || {};
    const mee = bw.haakjes.filter(h => h.telt_mee), info = bw.haakjes.filter(h => !h.telt_mee);
    const infoNamen = info.map(h => klein(opId(B.haakjes, h.id)?.naam || h.id)).join(', ');
    const doelen = bw.doelen.length ? `<div><p class="dk-sub">${esc(B.doelen.kop)} ${herkomstTag(d, 'jev')}</p><div class="dk-doelen">${bw.doelen.map(x =>
      `<span>${esc(opId(K.doelen, x.id)?.tekst || x.id)}</span><span class="dk-doel ${esc(x.label)}">${esc(B.doelen.labels[x.label])}</span><span class="dk-klein">${esc(kans(x.kans))}</span>`).join('')}</div></div>` : '';
    const tekstVan = x => x.veld === 'onvoldoende_bewijs' ? opId(K.deelopgaven, x.kaart)?.onvoldoende_bewijs?.[x.index] : opId(K.knelpunten, x.kaart)?.[x.veld]?.[x.index];
    const letOp = bw.let_op.map(x => [B.let_op[x.veld], tekstVan(x)]).filter(([, tekst]) => tekst);
    return klapBlok(d, 'beweging', `<div class="dk-oordeel" data-dk-oordeel="${esc(bw.oordeel)}"><span class="dk-oordeel-label ${esc(bw.oordeel)}">${esc(oordeel.naam)}</span>
        <div><p>${esc(vul(regel.uitleg, bw.uitleg))}</p>${regel.volgende ? `<p class="dk-oordeel-volgende">${esc(regel.volgende)}</p>` : ''}</div></div>
      <div class="dk-haakjes"><p class="dk-haak-groep">${esc(B.groepen.telt_mee)}</p>${mee.map(h => haakRij(d, h)).join('')}
        ${info.length ? `<details class="dk-haak-info"><summary>${esc(B.groepen.info)}: ${esc(infoNamen)}</summary>${info.map(h => haakRij(d, h)).join('')}</details>` : ''}</div>
      ${doelen}
      ${letOp.length ? `<div class="dk-letop"><p class="dk-sub">${esc(B.let_op.kop)}</p><ul>${letOp.map(([kop, tekst]) => `<li><b>${esc(kop)}</b> ${esc(tekst)}</li>`).join('')}</ul></div>` : ''}`,
      {extra: o.standen ? `<span class="dk-stand-telling" data-dk-standen>${esc(vul(K.ontwikkelkaart.standen.telling, o.standen))}</span>` : ''});
  };

  /* Wat RVO ermee kan: rijen uit de verandertheorie en de kaarten. Een rij zonder inhoud valt weg, behalve overheidstaak en instrumenten. */
  const rvo = (d, o, D, nummers) => {
    const K = d.kaart, R = K.ontwikkelkaart.rvo, r = D.rvo;
    const rij = (tekst, sub, inhoud) => `<div class="dk-rvo-rij"><p class="dk-rvo-l">${esc(tekst.kop)}<small>${esc(sub)}</small></p><div class="dk-rvo-w">${inhoud}</div></div>`;
    const hp = r.handelingsperspectief, kolom = hp && opId(K.handelingsperspectief, hp.id);
    const taak = r.overheidstaak && opId(K.overheidstaken, r.overheidstaak.id);
    const I = R.instrumenten, ins = r.instrumenten;
    const genoemd = ins.genoemd.map(g => { const i = g.id ? K.instrumenten?.[g.id] : null;
      return `<li>${esc(i ? i.naam : g.naam)}${i?.op_kaart ? '' : ` <span class="dk-klein">${esc(I.buiten_kaart)}</span>`}${noten(d, g.signalen, nummers)}</li>`; });
    const past = ins.past == null ? I.onbekend : ins.past.length ? ins.past.map(id => K.instrumenten?.[id]?.naam || id).join(', ') : I.geen;
    const andereFase = ins.andere_fase.map(a => vul(I.andere_fase, {instrument: K.instrumenten?.[a.id]?.naam || a.id, fasen: a.fasen.join(', '), fase: ins.instrumentfase.join(', ')}));
    const gat = ins.gat.map(id => opId(K.witte_vlekken, id)?.tekst).filter(Boolean);
    const [uitgangspunt, ...ookUitgangspunt] = r.uitgangspunten.map(id => opId(K.uitgangspunten, id)).filter(Boolean);
    const vraagt = r.vraagt_van_rvo.map(id => opId(K.veranderingen_rvo, id)?.tekst).filter(Boolean);
    const U = R.uitgangspunt;
    const rijen = [
      kolom ? rij(R.handelingsperspectief, vul(R.handelingsperspectief.sub, {pad: naamVan(K.paden, hp.pad)}), `<p class="dk-waarde">${esc(kolom.naam)}</p>
        ${hp.richting.length ? `<p class="dk-klein">${esc(R.handelingsperspectief.richting)}</p>${hp.richting.map(id => `<p class="dk-pijl">${esc(opId(kolom.stuurt_op, id)?.tekst || id)}</p>`).join('')}` : ''}`) : '',
      rij(R.overheidstaak, R.overheidstaak.sub, taak ? `<p class="dk-waarde">${esc(taak.naam)}</p>${taak.noot ? `<p class="dk-klein">${esc(taak.noot)}</p>` : ''}
        ${r.overheidstaak.ook.length ? `<p class="dk-ander">${esc(R.overheidstaak.ook)} ${esc(r.overheidstaak.ook.map(id => naamVan(K.overheidstaken, id)).join(' · '))}</p>` : ''}` : `<p class="dk-klein">${esc(R.overheidstaak.geen)}</p>`),
      rij(I, I.sub, `<div class="dk-instr">${genoemd.length ? `<div class="dk-instr-r"><span class="dk-instr-s">${esc(I.genoemd)}</span><ul class="dk-kaal">${genoemd.join('')}</ul></div>` : ''}
        <div class="dk-instr-r"><span class="dk-instr-s">${esc(I.past)}</span><div>${esc(past)}${andereFase.map(t => `<p class="dk-klein">${esc(t)}</p>`).join('')}</div></div>
        ${gat.length ? `<div class="dk-gat"><b>${esc(I.gat)}</b><ul>${gat.map(t => `<li>${esc(t)}</li>`).join('')}</ul></div>` : ''}</div>`),
      uitgangspunt ? rij(U, U.sub, `<p class="dk-waarde">${esc(uitgangspunt.naam)}</p>${uitgangspunt.kern ? `<p>${esc(uitgangspunt.kern)}</p>` : ''}
        <p class="dk-klein">${uitgangspunt.vraag ? `${esc(U.vraag)} ${esc(uitgangspunt.vraag)}` : ''} ${uitgangspunt.grens ? `${esc(U.grens)} ${esc(uitgangspunt.grens)}` : ''}</p>
        ${ookUitgangspunt.length ? `<p class="dk-ander">${esc(U.ook)} ${esc(ookUitgangspunt.map(u => u.naam).join(' · '))}</p>` : ''}`) : '',
      vraagt.length ? rij(R.vraagt, R.vraagt.sub, vraagt.map(tekst => `<p>${esc(tekst)}</p>`).join('')) : '',
      r.vraag ? rij(R.gesprek, R.gesprek.sub, `<p class="dk-vraagzin">${zin(d, r.vraag, nummers)}</p><p class="dk-klein">${herkomstTag(d, r.vraag.herkomst)} ${esc(R.gesprek.noot)}</p>`) : '',
    ];
    return klapBlok(d, 'rvo', rijen.join(''), {soort: 'dk-rvo'});
  };

  /* Waar het stokt: wat partijen nodig hebben (Jev per signaal) en de knelpunten uit de kaart die passen. Koppelen gebeurt bij Werk. */
  const stokt = (d, o, D) => {
    const K = d.kaart, S = K.ontwikkelkaart.stokt, s = D.stokt;
    const soorten = Object.entries(s.nodig), hoogste = Math.max(1, ...soorten.map(([, n]) => n));
    const nodig = soorten.length ? `<div class="dk-nodig">${soorten.map(([id, n]) => `<span>${esc(naamVan(K.knelpuntsoorten, id))}</span><i style="width:${Math.round(100 * n / hoogste)}%"></i><b>${esc(getal(n))}</b>`).join('')}</div>`
      : `<p class="dk-klein">${esc(S.nodig.geen)}</p>`;
    const gekoppeld = chip(S.knelpunten.gekoppeld, 'plus');
    const kaartje = item => {
      const kp = opId(K.knelpunten, item.id) || {naam: item.id};
      return `<div class="dk-kp" data-dk-knelpunt="${esc(item.id)}"><div class="dk-kp-kop"><span class="dk-code">${esc(item.id)}</span><b>${esc(kp.naam)}</b></div>
        ${kp.verergert_als?.[0] ? `<p class="dk-kp-w"><em>${esc(S.knelpunten.erger)}</em> ${esc(klein(kp.verergert_als[0]))}</p>` : ''}
        ${kp.verbetert_als?.[0] ? `<p class="dk-kp-w"><em>${esc(S.knelpunten.beter)}</em> ${esc(klein(kp.verbetert_als[0]))}</p>` : ''}
        ${item.status === 'gekoppeld' ? gekoppeld : `<button type="button" class="dk-knop" data-dk-koppel="${esc(item.id)}">${esc(S.knelpunten.koppel)}</button>`}</div>`;
    };
    const eigen = s.gekoppeld && !s.gekoppeld.id ? `<div class="dk-kp"><div class="dk-kp-kop"><b>${esc(s.gekoppeld.naam)}</b></div>${gekoppeld}</div>` : '';
    const kaartjes = eigen + s.knelpunten.map(kaartje).join('');
    return klapBlok(d, 'stokt', `<div><p class="dk-sub">${esc(S.nodig.kop)} ${herkomstTag(d, 'jev', vul(S.nodig.herkomst, {kans_vanaf: kans(S.nodig.kans_vanaf)}))}</p>${nodig}</div>
      <div><p class="dk-sub">${esc(S.knelpunten.kop)}${s.knelpunten.some(x => x.status !== 'gekoppeld') ? ` ${herkomstTag(d, 'voorstel')}` : ''}</p>
        ${kaartjes ? `<div class="dk-knel">${kaartjes}</div>` : `<p class="dk-klein">${esc(S.knelpunten.geen)}</p>`}
        ${s.gekoppeld ? '' : `<p class="dk-klein">${esc(S.knelpunten.zonder_koppeling)}</p>`}</div>`);
  };

  /* Wat beleid wil: het dossier van de pagina Beleid bij ieder knelpunt (code), en de kernpunten waarmee de ontwikkeling volgens Jev
     in lijn loopt of mogelijk schuurt. */
  const beleid = (d, o, D) => {
    const K = d.kaart, P = K.ontwikkelkaart.beleid, b = D.beleid, ankers = K.beleidsankers || {}, DP = P.dossiers;
    const knelpuntNaam = id => (K.knelpunten.find(x => x.id === id) || {}).naam || id;
    const dossier = x => `<li class="dk-bd"><div class="dk-bd-kop"><a href="/beleid/${encodeURIComponent(x.id)}" title="${esc(DP.open)}">${esc(x.id)} · ${esc(knelpuntNaam(x.id))}</a>
        <span class="dk-chip dk-bd-${esc(x.oordeel)}">${esc(ankers.oordelen?.[x.oordeel] || x.oordeel)}</span></div>
      <small>${esc(vul(DP.tellers, {probleem: x.probleem, plan: x.plan}))}</small>
      ${x.regels.length ? `<ul>${x.regels.map(r => `<li data-dk-kernpunt="${esc(r.ref)}"><span>${esc(r.kop)}</span>${r.stand ? ` <span class="dk-bd-stand">${esc(ankers.regelstanden?.[r.stand] || r.stand)}</span>` : ''}</li>`).join('')}</ul>` : `<small>${esc(DP.geen_regel)}</small>`}</li>`;
    const dossiers = `<div><p class="dk-sub">${esc(DP.kop)} ${herkomstTag(d, 'code')}</p>
      ${b.dossiers.length ? `<ul class="dk-bdl">${b.dossiers.map(dossier).join('')}</ul>` : `<p class="dk-klein">${esc(DP.geen)}</p>`}</div>`;
    const lijst = soort => {
      const punten = b.kernpunten.filter(p => p.oordeel === soort);
      return punten.length ? `<div><p class="dk-sub">${esc(P[soort].kop)} ${herkomstTag(d, 'jev', vul(P.herkomst, {vanaf: kans(P[soort].vanaf)}))}</p><ul class="dk-kern ${esc(soort)}">${punten.map(p => {
        const punt = ankers.kernpunten?.[p.ref] || {};
        return `<li data-dk-kernpunt="${esc(p.ref)}"><span>${esc(punt.kop || p.ref)}</span><span class="dk-score">${esc(kans(p.kans))}</span>${punt.document ? `<small>${esc(punt.document)}</small>` : ''}</li>`;
      }).join('')}</ul></div>` : '';
    };
    const inhoud = !b.getoetst ? `<p class="dk-klein">${esc(P.niet_getoetst)}</p>`
      : b.kernpunten.length ? `<div class="dk-twee">${lijst('in_lijn')}${lijst('spanning')}</div>` : `<p class="dk-klein">${esc(P.geen)}</p>`;
    return klapBlok(d, 'beleid', `${dossiers}${inhoud}
      <p class="dk-kaartstand">${esc(vul(P.kaartstand, {versie: ankers.versie || '', peildatum: datumNl(ankers.peildatum)}))}</p>`);
  };

  /* Bewijs: de laatste signalen met akkoord, ingeklapt de hele lijst met het filter op regio (de nummers zijn de noten), en de duiding. */
  const bewijs = (d, o, D, nummers) => {
    const E = d.kaart.ontwikkelkaart.bewijs, perId = new Map((o.signals || []).map(s => [s.signal_card_id, s]));
    const rijen = D.bewijs.signalen.map(id => perId.get(id)).filter(Boolean);
    const rol = s => E.rollen[s.role] ? chip(E.rollen[s.role], ROL_KLASSE[s.role]) : '';
    const bron = s => `${regioChip(d, s)}${esc(s.publisher || E.bron_onbekend)}`;
    const titel = s => `<button type="button" class="dk-titel" data-dk-signaal="${esc(s.signal_card_id)}">${esc(s.title)}</button>`;
    const laatste = rijen.slice(0, E.laatste).map(s => `<li><time>${esc(datumNl(s.published_at))}</time><span>${titel(s)}<small>${bron(s)}</small></span>${rol(s)}</li>`).join('');
    const knop = (scope, tekst) => `<button type="button" class="small-button ${state.regio === scope ? 'actief' : ''}" data-dk-regio="${esc(scope)}" aria-pressed="${state.regio === scope}">${esc(tekst)}</button>`;
    const filter = `<p class="dk-regiofilter" role="group" aria-label="${esc(E.regio_filter)}">${knop('', E.regio_alle)}${regioTelling(d, rijen).map(([scope, n]) => knop(scope, `${regioNaam(d, scope)} (${n})`)).join('')}</p>`;
    const alle = `<ol class="dk-bewijs">${rijen.map((s, i) => `<li ${state.regio && (s.regio || 'onbekend') !== state.regio ? 'hidden' : ''}><span class="dk-nr">${i + 1}</span>
      <div>${titel(s)}<small>${bron(s)} · ${esc(datumNl(s.published_at))}${s.url ? ` · <a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(E.bron)}</a>` : ''}</small>${s.passage ? `<q>${esc(s.passage)}</q>` : ''}</div>${rol(s)}</li>`).join('')}</ol>`;
    const wacht = D.kop.tellers.voorstel, t = D.duiding, delen = (t?.onderdelen || []).filter(x => x.zinnen.length);
    const duiding = `<details class="dk-ok-klap dk-duiding"><summary>${esc(E.duiding)}${t ? ` ${herkomstTag(d, t.herkomst)}` : ''}</summary>
      ${delen.length ? `${delen.map(x => `<h4>${esc(x.kop)}${x.label ? ` <span class="badge">${esc(x.label)}</span>` : ''}</h4><p class="dk-tekst">${x.zinnen.map(z => zin(d, z, nummers)).join(' ')}</p>`).join('')}
        <p class="dk-klein">${esc(E.duiding_herkomst[t.herkomst])}${t.geschreven_op ? ` · ${esc(datumNl(t.geschreven_op))}` : ''}</p>` : `<p class="dk-klein">${esc(E.duiding_geen)}</p>`}</details>`;
    return klapBlok(d, 'bewijs', `${rijen.length ? `<ol class="dk-ev">${laatste}</ol>
      <details class="dk-ok-klap dk-bewijs-klap" ${state.regio ? 'open' : ''}><summary>${esc(vul(E.alle, {n: rijen.length}))}${wacht ? ` · ${esc(telTekst(E.wacht, wacht))}` : ''}</summary>${filter}${alle}</details>`
        : `<p class="dk-klein">${esc(E.geen)}</p>`}
      ${duiding}`, {waarden: {gebeurtenissen: D.bewijs.gebeurtenissen, signalen: rijen.length, bronnen: D.bewijs.bronnen}});
  };
  const BLOKKEN = {over, gebeurt, beweging, rvo, stokt, beleid, bewijs};
  const dossier = d => {
    const o = d.followed.find(x => x.baseline_id === gekozen());
    if (!o?.dossier) return '';
    const D = o.dossier, nummers = new Map(D.bewijs.signalen.map((id, i) => [id, i + 1]));
    const rijen = rijenVan(d, o).filter(r => r.id !== 'zonder_kern');
    const verwant = d.followed.filter(x => x.baseline_id !== o.baseline_id && rijen.some(r => r.ontwikkeling_ids.includes(x.baseline_id)));
    return `<article class="dk-dossier" id="dev-dossier">${kopVan(d, D)}
      ${d.kaart.ontwikkelkaart.blokken.map(b => BLOKKEN[b.id] ? BLOKKEN[b.id](d, o, D, nummers) : '').join('')}
      ${verwant.length ? `<p class="small dk-verwant"><strong>${esc(d.kaart.ontwikkelkaart.bewijs.verwant)}</strong> ${verwant.map(x => `<button type="button" class="dk-link" data-dk-open="${esc(x.baseline_id)}">${esc(x.title)}</button>`).join(' · ')}</p>` : ''}
      <p class="small muted dk-bericht" role="status">${esc(state.bericht)}</p>
    </article>`;
  };

  /* ---------------------------------------------------------------- beheer */
  /* Innovatie, beschrijving en score per bak: stappen in Werk aan deze ontwikkeling (followed.js), niet in het dossier. */
  const bakscore = (d, o) => {
    const sc = o.bakscore, scores = sc?.scores || {};
    const LABEL = {2: 'helpt sterk', 1: 'helpt', 0: 'neutraal of onbekend', '-1': 'remt'};
    const KLASSE = {2: 'plus', 1: 'plus', 0: 'stil', '-1': 'min'};
    if (!sc) return '<span class="muted">nog geen score</span>';
    const chips = (d.kaart.bakken || []).map(bak => { const s = scores[bak.id]; return s ? chip(`${bak.naam}: ${s.score > 0 ? '+' : ''}${s.score} ${LABEL[s.score] || ''}${s.kans != null ? ` (${Math.round(s.kans * 100)}%)` : ''}`, KLASSE[s.score] || 'stil') : ''; }).join('');
    return `<span class="dk-bakscore ${sc.herkomst || 'geen'}">${chips}</span> <span class="small muted">${sc.herkomst === 'mens' ? 'bevestigd door een medewerker' : 'voorstel van Jev, nog niet bevestigd'}</span>`;
  };
  /* Bevestig innovatie: een keuzerondje per innovatie voor de hoofdinnovatie, per type, en een vinkje voor wat zij ook raakt.
     Ondersteunende technologieën staan er niet: zij raken iedere ontwikkeling. */
  const keuze = form => ({geen: form.querySelector('input[name="geen"]').checked, hoofd: form.querySelector('input[name="hoofd"]:checked')?.value,
    ook: [...form.querySelectorAll('input[name="raakt_ook"]:checked')].map(x => x.value)});
  // Uit: alles bij geen vaste innovatie; raakt ook zonder hoofdinnovatie, bij de hoofdinnovatie zelf en voorbij het maximum.
  const vakjeUit = (d, {geen, hoofd, ook}, naam, id) => geen
    || (naam === 'raakt_ook' && (!hoofd || id === hoofd || (ook.length >= d.kaart.innovatie_max - 1 && !ook.includes(id))));
  const innovatieForm = (d, o) => {
    const W = d.kaart.ontwikkelkaart.werk.innovatie;
    const huidig = (o.innovatie || o.innovatie_voorstel || {}).ids || [];
    const keuzes = (d.kaart.innovaties || []).filter(i => !i.ondersteunend);
    const [hoofd, ...ook] = huidig;
    const stand = {geen: Boolean(o.innovatie && !o.innovatie.ids.length), hoofd, ook};
    const vakje = (type, naam, i, aan, label) => `<input type="${type}" name="${naam}" value="${esc(i.id)}"${aan ? ' checked' : ''}${vakjeUit(d, stand, naam, i.id) ? ' disabled' : ''}${label ? ` aria-label="${esc(label)}"` : ''}>`;
    const rij = i => `<div class="dk-innovatie-rij"><label class="dk-vakje">${vakje('radio', 'hoofd', i, i.id === hoofd)} ${esc(i.naam)}</label>
        <label class="dk-vakje">${vakje('checkbox', 'raakt_ook', i, ook.includes(i.id), `${W.raakt_ook}: ${i.naam}`)}</label></div>`;
    const typen = (d.kaart.innovatietypen || []).map(t => [t, keuzes.filter(i => i.type === t.id)]).filter(([, lijst]) => lijst.length)
      .map(([t, lijst]) => `<fieldset class="dk-innovatie-type"><legend>${esc(t.naam)}</legend>${lijst.map(rij).join('')}</fieldset>`).join('');
    // Ids van de huidige waarde buiten het formulier gaan ongezien mee terug, zodat het formulier ze niet stil weghaalt.
    const buiten = huidig.filter(id => !keuzes.some(i => i.id === id));
    return `<details class="dk-innovatie-klap"><summary class="small">${esc(W.kies)}</summary>
      <form class="dk-innovatie-form" data-dk-innovatie-form="${esc(o.baseline_id)}" data-buiten="${esc(buiten.join(','))}">
        <p class="dk-innovatie-rij dk-innovatie-kop small"><span>${esc(W.hoofd)}</span><span>${esc(W.raakt_ook)}</span></p>${typen}
        <label class="dk-vakje"><input type="checkbox" name="geen"${stand.geen ? ' checked' : ''}> ${esc(W.geen)}</label>
        <button type="submit" class="small-button">${esc(W.bevestig)}</button></form></details>`;
  };
  // Bevestigd ligt de innovatie vast; een voorstel rekent mee met nieuwe signalen. Zonder innovatie plaatst Jev nieuwe signalen niet gericht.
  const innovatieBeheer = (d, o) => {
    const W = d.kaart.ontwikkelkaart.werk.innovatie, naam = id => naamVan(d.kaart.innovaties, id);
    const v = o.innovatie_voorstel, waarde = o.innovatie || v;
    const [hoofd, ...ook] = waarde?.ids || [];
    const stand = !waarde ? W.stand.leeg : !hoofd ? W.stand.geen
      : vul(o.innovatie ? W.stand.bevestigd : W.stand.voorstel, {hoofd: naam(hoofd), n: v?.basis?.signalen || 0});
    return `<div class="dk-beheer"><p class="small" data-dk-innovatie-stand>${esc(stand)}${ook.length ? ` ${esc(vul(W.stand.ook, {namen: ook.map(naam).join(', ')}))}` : ''}</p>
      ${!o.innovatie && v ? `<p class="dk-knoppen"><button type="button" class="small-button" data-dk-neem-innovatie="${esc(o.baseline_id)}" data-ids="${esc(v.ids.join(','))}">${esc(W.neem)}</button></p>` : ''}
      ${innovatieForm(d, o)}<p class="small muted dk-bericht" data-dk-bericht="${esc(o.baseline_id)}" role="status"></p></div>`;
  };
  const beschrijvingBeheer = (d, o) => {
    const b = o.beschrijving;
    const knop = d.configured ? `<button type="button" class="small-button" data-dk-beschrijf="${esc(o.baseline_id)}">${b ? 'Schrijf opnieuw met AI' : 'Laat AI de beschrijving schrijven'}</button>` : '<span class="small muted">Taalmodel niet ingesteld; geen AI-beschrijving.</span>';
    const stand = !b ? 'Nog geen beschrijving.' : b.herkomst === 'mens' ? 'Beschrijving aangepast door een medewerker.' : 'Beschrijving geschreven door de AI, nog niet gecontroleerd.';
    return `<div class="dk-beheer"><h5>Beschrijving</h5><p class="small muted">${stand} De AI schrijft uit de signalen met akkoord, met noten naar de bron.</p>
      <p class="dk-knoppen">${knop}${b ? ` <button type="button" class="small-button secondary" data-dk-beschrijving-bewerk="${esc(o.baseline_id)}">Pas tekst aan</button>` : ''}</p>
      ${b ? `<form class="dk-beschrijving-form" data-dk-beschrijving-form="${esc(o.baseline_id)}" hidden><label>Beschrijving, één zin per regel <textarea name="tekst" rows="6" maxlength="3000">${esc((b.zinnen || []).map(z => z.zin).join('\n'))}</textarea></label>
        <button type="submit" class="small-button">Bewaar als nieuwe versie</button></form>` : ''}</div>`;
  };
  const bakscoreBeheer = (d, o) => {
    const sc = o.bakscore, scores = sc?.scores || {};
    const LABEL = {2: 'helpt sterk', 1: 'helpt', 0: 'neutraal of onbekend', '-1': 'remt'};
    const knop = d.jev_configured ? `<button type="button" class="small-button" data-dk-bakscore="${esc(o.baseline_id)}">${sc ? 'Bepaal opnieuw (Jev)' : 'Bepaal score per bak (Jev)'}</button>` : '<span class="small muted">Jev niet ingesteld; geen voorstel voor de score.</span>';
    return `<div class="dk-beheer"><h5>Score per bak</h5><p class="small">${bakscore(d, o)}</p>
      <p class="small muted">Schaal van de kaart: 2 herstel, 1 minder druk, 0 neutraal, -1 negatief.</p>
      <p class="dk-knoppen">${knop} <button type="button" class="small-button secondary" data-dk-bakscore-bewerk="${esc(o.baseline_id)}">${sc?.herkomst === 'ai' ? 'Bevestig of pas aan' : 'Zet score zelf'}</button></p>
      <form class="dk-bakscore-form" data-dk-bakscore-form="${esc(o.baseline_id)}" hidden>${(d.kaart.bakken || []).map(bak => `<label>${esc(bak.naam)} <select name="${esc(bak.id)}">${['2', '1', '0', '-1'].map(w => `<option value="${w}" ${String(scores[bak.id]?.score ?? '0') === w ? 'selected' : ''}>${w} ${LABEL[w]}</option>`).join('')}</select></label>`).join('')}
        <button type="submit" class="small-button">Bevestig score</button></form></div>`;
  };
  /* De vragen die Jev krijgt, letterlijk, met de antwoorden voor deze ontwikkeling. Zo ziet de lezer wat er is getoetst. */
  const vraagBlok = (titel, v, antwoord) => `<details class="dk-vraag"><summary>${esc(titel)}</summary><p class="small"><strong>Vraag:</strong> ${esc(v.instructions || '')}</p>
      ${v.criteria ? `<ul class="small dk-criteria">${Object.entries(v.criteria).map(([k, t]) => `<li><strong>${esc(k)}</strong>: ${esc(t)}</li>`).join('')}</ul>` : ''}${antwoord || ''}</details>`;
  const jevVragen = (d, o) => {
    const v = d.jev_vragen;
    if (!v) return '<p class="small muted">Geen vragen bekend.</p>';
    const kans = x => x == null ? '' : ` (${Math.round(x * 100)}%)`;
    const kandidaten = Object.entries(o.opgaven_jev?.kandidaten || {});
    const opgaven = kandidaten.length ? `<p class="small"><strong>Antwoord voor deze ontwikkeling:</strong> ${kandidaten.map(([id, a]) => `${esc(naamVan(d.kaart.deelopgaven, id))}${kans(a.kans)} ${a.geraakt ? `geraakt, ${esc(a.richting)}` : 'niet geraakt'}`).join(' · ')}. Geraakt vanaf ${Math.round((o.opgaven_jev.drempel || 0) * 100)}%.</p>` : '<p class="small muted">Nog niet gevraagd voor deze ontwikkeling.</p>';
    const sc = o.bakscore?.scores || {};
    const bak = Object.entries(v.bakscore || {}).map(([id, vr]) => { const s = sc[id.replace('bak_', '')]; const antw = s ? `<p class="small"><strong>Antwoord:</strong> ${s.score > 0 ? '+' : ''}${s.score}${kans(s.kans)}${s.kansen && Object.keys(s.kansen).length ? ` · verdeling: ${Object.entries(s.kansen).map(([k, p]) => `${k}: ${Math.round(p * 100)}%`).join(', ')}` : ''}${o.bakscore.herkomst === 'mens' ? ' · daarna bevestigd of aangepast door een medewerker' : ''}</p>` : '<p class="small muted">Nog niet gevraagd.</p>'; return vraagBlok(`Score ${esc(id.replace('bak_', ''))}`, vr, antw); }).join('');
    const pl = v.plaatsing || {};
    const plaatsing = Object.entries(pl).map(([id, vr]) => vraagBlok(`Per signaal: ${id}`, vr, '<p class="small muted">Het antwoord staat per signaal bij Bewijs: rol en zekerheid.</p>')).join('');
    return `${uitleg('Jev beantwoordt vaste keuzevragen met een kans per optie. Dit is geen instrumentfit of RVO-conclusie; u bevestigt of past aan.')}
      ${vraagBlok('Opgaven: raakt de ontwikkeling deze deelopgave?', v.opgaven.raakt, opgaven)}${vraagBlok('Opgaven: in welke richting?', v.opgaven.richting, '')}${bak}${plaatsing}`;
  };

  /* ---------------------------------------------------------------- weergave */
  /* Iedere tekening vult beide pagina's. Op Ontwikkelingen zegt state.open wat er staat (data-dk-vorm): lijst, paneel (lijst met de
     korte kaart) of kaart (dossier met Werk aan deze ontwikkeling; followed.js tekent #followed-root). */
  const tekenLijst = (d, rijen) => {
    const wortel = document.getElementById(LIJST);
    if (!wortel) return;
    const vorm = state.open?.vorm || 'lijst', r = vorm === 'paneel' ? rijen.find(x => x.id === state.open.id) : null;
    wortel.dataset.dkVorm = vorm;
    wortel.style.setProperty('--dk-top', `${Math.round(document.querySelector('.app-header')?.getBoundingClientRect().height || 0)}px`);
    vak(LIJST, 'kop').innerHTML = lijstKop(d, rijen);
    vak(LIJST, 'lijst').innerHTML = transitieLijst(d, rijen);
    vak(LIJST, 'paneel').innerHTML = r ? korteKaart(d, r) : '';
    vak(LIJST, 'dossier').innerHTML = vorm === 'kaart' ? dossier(d) : '';
  };
  const tekenRadar = d => {
    if (!document.getElementById(RADAR)) return;
    if (!d.followed.length) {
      vak(RADAR, 'kop').innerHTML = wacht(d);
      vak(RADAR, 'lijst').innerHTML = '';
      return;
    }
    vak(RADAR, 'kop').innerHTML = radarKop(d);
    vak(RADAR, 'lijst').innerHTML = radarLijst(d);
  };
  /* Een tekening vervangt de knoppen. De focus gaat terug naar het element met hetzelfde data-attribuut op dezelfde plek, zodat het
     zoekveld en het toetsenbord hun plek houden. */
  const focusVan = () => {
    const el = document.activeElement, wortel = el?.closest?.(`#${LIJST}, #${RADAR}`);
    const naam = wortel && [...el.attributes].map(x => x.name).find(x => x.startsWith('data-dk-'));
    if (!naam) return null;
    const alle = () => [...wortel.querySelectorAll(`[${naam}]`)];
    return {el, alle, plek: alle().indexOf(el), cursor: el.selectionStart};
  };
  const zetFocus = f => {
    const doel = f?.alle()[f.plek];
    if (!doel || doel === f.el) return;
    doel.focus({preventScroll: true});
    if (f.cursor != null) doel.setSelectionRange?.(f.cursor, f.cursor);
  };
  const render = () => {
    const d = state.data;
    if (!d) return;
    const rijen = alleRijen(d), focus = focusVan();
    // Een ontwikkeling die niet meer bestaat (gestopt, afgewezen, samengevoegd) sluit. De hele kaart is er alleen voor een gevolgde.
    if (state.open && !rijen.some(r => r.id === state.open.id && (state.open.vorm === 'paneel' || r.status === 'gevolgd'))) state.open = null;
    tekenLijst(d, rijen);
    tekenRadar(d);
    zetFocus(focus);
    // Werk aan deze ontwikkeling (followed.js) volgt de gekozen gevolgde ontwikkeling; een voorstel heeft daar geen stappen.
    const id = gekozen();
    if (!id || id === state.gemeld || !d.followed.some(o => o.baseline_id === id)) return;
    state.gemeld = id;
    document.dispatchEvent(new CustomEvent('followed:open', {detail: id}));
  };
  const naar = route => document.querySelector(`[data-view-nav="${route}"]`)?.click();
  const naarBoven = () => document.getElementById(LIJST)?.scrollIntoView({behavior: 'smooth', block: 'start'});
  const titels = () => [...(vak(LIJST, 'lijst')?.querySelectorAll('button.dk-rij-titel') || [])].filter(k => k.offsetParent);
  const sluit = () => {
    const id = gekozen();
    state.open = null;
    render();
    if (!vak(LIJST, 'lijst').contains(document.activeElement)) titels().find(k => k.dataset.dkRij === id)?.focus({preventScroll: true});
  };
  /* Koppel in het dossier opent in Werk aan deze ontwikkeling de stap met het knelpunt, met dit knelpunt al gekozen. Bewaren
     gebeurt daar (followed.js). */
  const naarKoppel = id => {
    const stap = document.querySelector(`#followed-root details.fd-stap[data-fd-stap="${CSS.escape(`${gekozen()}:kern`)}"]`);
    const keuze = stap?.querySelector('[data-fd-knel-id]');
    if (!keuze) return;
    stap.open = true;
    const paneel = keuze.closest('details.fd-act');
    if (paneel) paneel.open = true;
    keuze.value = id;
    (paneel || stap).scrollIntoView({behavior: 'smooth', block: 'center'});
    keuze.focus({preventScroll: true});
  };

  document.addEventListener('followed:loaded', event => { state.data = event.detail; render(); });
  // De stappen in Werk aan deze ontwikkeling (followed.js) tonen de innovatie, het beheer en de vragen van Jev.
  const metOntwikkeling = maak => id => { const o = state.data?.followed.find(x => x.baseline_id === id); return o ? maak(state.data, o) : ''; };
  window.devJevVragen = metOntwikkeling(jevVragen);
  window.devInnovatie = metOntwikkeling(innovatieBeheer);
  window.devBeheer = metOntwikkeling((d, o) => `${beschrijvingBeheer(d, o)}${bakscoreBeheer(d, o)}<p class="small muted dk-bericht" data-dk-bericht="${esc(o.baseline_id)}" role="status"></p>`);
  // Na Valideer op Onder de radar opent de nieuwe ontwikkeling hier als hele kaart. Filters die haar verbergen gaan uit.
  document.addEventListener('kaart:open', event => {
    Object.assign(state, {open: {id: event.detail, vorm: 'kaart', van: 'lijst'}, zoek: '', status: 'alle', opgave: '', innovatie: '', bevestigen: false, bericht: '', melding: '', regio: ''});
    if (state.data) { render(); naarBoven(); }
  });
  // Na Stop met volgen (followed.js) is de hele kaart weg; de uitkomst staat dan boven de lijst.
  document.addEventListener('kaart:bericht', event => {
    state.melding = event.detail;
    if (state.data) { render(); naarBoven(); }
  });
  const beheerForm = el => { const form = el.closest('.dk-beheer')?.querySelector('form'); if (form) form.hidden = !form.hidden; };
  const nieuweVersie = (id, actie, body, bericht, el) => bewaar(() => api(`/api/research/followed-developments/${encodeURIComponent(id)}/${actie}`, body), bericht, el);
  /* Wat een klik doet, per data-attribuut (data-dk-<naam>). data-dk-open opent overal de hele ontwikkelkaart; vanaf de Transitieradar
     gaat de knop Terug daarheen terug; vanuit het dossier houdt Terug zijn bestemming. */
  const ACTIES = {
    rij: el => { Object.assign(state, {open: {id: el.dataset.dkRij, vorm: 'paneel', van: 'lijst'}, melding: ''}); render(); },
    sluit,
    open: el => {
      const vanRadar = Boolean(el.closest(`#${RADAR}`));
      const van = vanRadar ? 'radar' : el.closest('#dev-dossier') ? state.open?.van || 'lijst' : 'lijst';
      Object.assign(state, {open: {id: el.dataset.dkOpen, vorm: 'kaart', van}, bericht: '', melding: '', regio: ''});
      render();
      if (vanRadar) naar('developments');
      naarBoven();
    },
    terug: () => {
      const {id, van} = state.open || {};
      if (van === 'radar') { state.open = null; render(); naar('radar'); return; }
      state.open = {id, vorm: 'paneel', van: 'lijst'};
      render();
      vak(LIJST, 'lijst').querySelector(`tr[data-dk-rij="${CSS.escape(id)}"]`)?.scrollIntoView({block: 'center'});
    },
    // Een voorstel beoordeelt u op Onder de radar: daar opent het beoordelingsscherm van dit voorstel (followed.js).
    beoordeel: el => {
      naar('beoordelen');
      const strook = document.querySelector('details[data-odr-strook="1"]');
      if (strook) strook.open = true;
      document.dispatchEvent(new CustomEvent('onderradar:beoordeel', {detail: el.dataset.dkBeoordeel}));
    },
    status: el => { state.status = el.dataset.dkStatus; render(); },
    // Een klik op dezelfde kop draait de richting om; een andere kop sorteert in haar eigen richting.
    sorteer: el => {
      const opgave = el.closest('[data-dk-tabel]').dataset.dkTabel, keuze = keuzeVan(opgave), kolom = el.dataset.dkSorteer;
      const richting = keuze.kolom === kolom ? (keuze.richting === 'op' ? 'af' : 'op') : KOLOMMEN.find(k => k.id === kolom).richting;
      state.tabel.set(opgave, {...keuze, kolom, richting});
      render();
    },
    bevestigen: () => { state.bevestigen = !state.bevestigen; render(); },
    opgave: el => { state.opgave = el.dataset.dkOpgave; render(); },
    route: el => naar(el.dataset.dkRoute),
    signaal: el => { if (typeof window.openSignalCard === 'function') window.openSignalCard(el.dataset.dkSignaal).catch(() => {}); },
    'naar-werk': () => document.getElementById('dev-werk')?.scrollIntoView({behavior: 'smooth', block: 'start'}),
    regio: el => { state.regio = el.dataset.dkRegio; render(); },
    koppel: el => naarKoppel(el.dataset.dkKoppel),
    'neem-innovatie': el => nieuweVersie(el.dataset.dkNeemInnovatie, 'edit', {innovatie: el.dataset.ids.split(',')}, state.data.kaart.ontwikkelkaart.werk.innovatie.bericht.bevestigd, el),
    beschrijf: el => nieuweVersie(el.dataset.dkBeschrijf, 'beschrijf', {}, 'Beschrijving geschreven door AI als nieuwe versie; controleer de tekst.', el),
    bakscore: el => nieuweVersie(el.dataset.dkBakscore, 'bakscore', {}, 'Score per bak bepaald door Jev als nieuwe versie; bevestig of pas aan.', el),
    'beschrijving-bewerk': beheerForm,
    'bakscore-bewerk': beheerForm,
  };
  const KLIK = Object.keys(ACTIES).map(naam => `[data-dk-${naam}]`).join(', ');
  document.addEventListener('click', async event => {
    const el = event.target.closest?.(KLIK);
    if (!el?.closest(`#${LIJST}, #${RADAR}`)) return;
    state.stap = stapVan(el);
    await ACTIES[Object.keys(ACTIES).find(naam => el.hasAttribute(`data-dk-${naam}`))](el);
  });
  document.addEventListener('change', event => {
    const innovatie = event.target.closest?.(`#${RADAR} [data-dk-innovatie-kies]`);
    if (innovatie) { state.innovatie = innovatie.value; render(); return; }
    const form = event.target.closest?.('#followed-root [data-dk-innovatie-form]');
    if (form) {
      if (event.target.name === 'hoofd') form.querySelector(`input[name="raakt_ook"][value="${CSS.escape(event.target.value)}"]`).checked = false;
      const stand = keuze(form);
      form.querySelectorAll('input[name="hoofd"], input[name="raakt_ook"]').forEach(x => { x.disabled = vakjeUit(state.data, stand, x.name, x.value); });
      return;
    }
    const fase = event.target.closest?.(`#${LIJST} [data-dk-fasefilter]`);
    if (!fase) return;
    const opgave = fase.closest('[data-dk-tabel]').dataset.dkTabel;
    state.tabel.set(opgave, {...keuzeVan(opgave), fase: fase.value});
    render();
  });
  document.addEventListener('input', event => {
    if (!event.target.matches?.(`#${LIJST} [data-dk-zoek]`)) return;
    state.zoek = event.target.value;
    render();
  });
  /* Escape sluit het paneel. Pijl omlaag of omhoog op de titel van een rij opent de volgende of vorige zichtbare rij. */
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && state.open?.vorm === 'paneel' && document.body.dataset.view === 'developments') { sluit(); return; }
    const knop = event.target.closest?.(`#${LIJST} button.dk-rij-titel`);
    if (!knop || !['ArrowDown', 'ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    const plek = titels().indexOf(knop) + (event.key === 'ArrowDown' ? 1 : -1), doel = titels()[plek];
    if (!doel) return;
    state.open = {id: doel.dataset.dkRij, vorm: 'paneel', van: 'lijst'};
    render();
    titels()[plek]?.focus();
  });
  // Open en dicht van een transitie, een opgave en een blok in het dossier blijft bewaard. Toggle bubbelt niet: luisteren in de capture-fase.
  document.addEventListener('toggle', event => {
    const blok = event.target.matches?.(`#${LIJST} details[data-dk-klap]`) ? event.target : null;
    if (blok) state.dicht[blok.open ? 'delete' : 'add'](blok.dataset.dkKlap);
  }, true);
  // Het bericht staat in het dossier en in de stappen van Werk aan deze ontwikkeling; followed.js tekent die stappen zelf.
  // De stap waarin de gebruiker klikte, zodat het bericht alleen daar staat en niet in iedere stap.
  const stapVan = el => el.closest('#followed-root [data-fd-stap]')?.dataset.fdStap || null;
  const toonBericht = () => {
    const stap = state.stap ? `, #followed-root [data-fd-stap="${CSS.escape(state.stap)}"] .dk-bericht` : '';
    document.querySelectorAll(`#dev-dossier .dk-bericht${stap}`).forEach(x => { x.textContent = state.bericht; });
  };
  /* Eén bewaarroute: knop uit tijdens de aanroep, daarna herladen via followed.js (event followed:loaded tekent opnieuw). */
  const bewaar = async (aanroep, bericht, knop) => {
    if (knop) knop.disabled = true;
    state.bericht = 'Bezig...';
    toonBericht();
    try {
      await aanroep();
      // Eerst herladen, dan het bericht: zo komt er geen tweede tekening meer nadat de gebruiker verder is gegaan.
      if (typeof window.followedRoute === 'function') await window.followedRoute();
      state.bericht = bericht;
      render();
    } catch (error) { state.bericht = `Opslaan lukte niet: ${error.message}`; render(); }
    finally { if (knop) knop.disabled = false; toonBericht(); }
  };
  document.addEventListener('submit', async event => {
    const form = event.target.closest?.('#followed-root [data-dk-innovatie-form], #followed-root [data-dk-beschrijving-form], #followed-root [data-dk-bakscore-form]');
    if (!form) return;
    event.preventDefault();
    state.stap = stapVan(form);
    const pad = id => `/api/research/followed-developments/${encodeURIComponent(id)}/edit`;
    if (form.dataset.dkInnovatieForm) {
      const B = state.data.kaart.ontwikkelkaart.werk.innovatie.bericht, {geen, hoofd, ook} = keuze(form);
      const ids = [hoofd, ...ook, ...(form.dataset.buiten ? form.dataset.buiten.split(',') : [])].filter(Boolean);
      await bewaar(() => api(pad(form.dataset.dkInnovatieForm), {innovatie: geen ? 'geen' : ids}), geen ? B.geen : ids.length ? B.bevestigd : B.weg);
    } else if (form.dataset.dkBeschrijvingForm) {
      await bewaar(() => api(pad(form.dataset.dkBeschrijvingForm), {beschrijving: form.tekst.value}), 'Beschrijving bewaard als nieuwe versie (herkomst medewerker).');
    } else if (form.dataset.dkBakscoreForm) {
      const scores = Object.fromEntries([...form.querySelectorAll('select')].map(s => [s.name, Number(s.value)]));
      await bewaar(() => api(pad(form.dataset.dkBakscoreForm), {bakscore: scores}), 'Score per bak bevestigd als nieuwe versie.');
    }
  });
})();
