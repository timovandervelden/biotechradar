import atexit
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
APP_DIR = ROOT / "src" / "radar_app"


def _frontend_bundle() -> Path:
    """index.html met radar.js weer inline, zoals de browser het uitvoert.

    De contracttests zoeken markup en scriptfuncties in één tekst.
    """
    html = (APP_DIR / "index.html").read_text(encoding="utf-8")
    script = (APP_DIR / "radar.js").read_text(encoding="utf-8")
    tag = '  <script src="/radar.js"></script>'
    if html.count(tag) != 1:
        raise AssertionError("index.html laadt radar.js niet precies één keer.")
    handle = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
    with handle:
        handle.write(html.replace(tag, "  <script>\n" + script + "</script>"))
    atexit.register(Path(handle.name).unlink, missing_ok=True)
    return Path(handle.name)


INDEX_HTML = _frontend_bundle()


class FrontendTransitionRendererTest(unittest.TestCase):
    def test_menu_and_review_form_use_plain_language(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        for route in ("cards", "developments", "beoordelen", "admin"):
            self.assertIn(f'data-view-nav="{route}"', html)
        self.assertNotIn('data-view-nav="sources"', html)
        self.assertIn('<section class="card" data-route="admin"><h2>Beheer</h2>', html)
        signal_filter_start = html.index('<form id="signal-filters"')
        signal_filter_end = html.index('</form>', signal_filter_start)
        signal_filter_markup = html[signal_filter_start:signal_filter_end]
        self.assertLess(signal_filter_markup.index('id="signal-search"'), signal_filter_markup.index('<details class="signal-filter-options">'))
        self.assertIn('<summary>Meer filters</summary>', signal_filter_markup)
        self.assertIn('Nieuwste eerst', html)
        self.assertIn('Relevantie, hoog naar laag', html)
        self.assertIn('data-inline-review-field', html)
        self.assertIn('data-inline-review-reason', html)
        self.assertIn('Oorspronkelijk voorstel is correct (onderbouwing ontbreekt)', html)
        self.assertIn('expected_revision: inspection.current_revision', html)
        self.assertIn('Beoordeling opslaan', html)
        self.assertIn('Bekijk alle opgeslagen bronpassages', html)
        self.assertNotIn('Kaart-ID: <code>${escapeHtml(card.signal_card_id)}', html)

    def test_signal_card_does_not_start_candidate_development(self):
        script = r"""
const fs = require('fs');
const html = fs.readFileSync(process.argv[1], 'utf8');
const detailStart = html.indexOf('    const renderSignalCardDetail =');
const detailEnd = html.indexOf('    const signalSource =', detailStart);
const detail = html.slice(detailStart, detailEnd);
if (detail.includes('card-start-development')) throw new Error('Een signaalkaart start nog een kandidaatontwikkeling.');
if (detail.includes('start-selected-development')) throw new Error('De signaallijst biedt nog directe kandidaatvorming.');
console.log('signal and candidate routes remain separate');
"""
        completed = subprocess.run(
            ["node", "--input-type=commonjs", "-e", script, str(INDEX_HTML)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)
        self.assertIn("signal and candidate routes remain separate", completed.stdout)

    def test_review_status_uses_decision_without_requiring_correction_version(self):
        script = r"""
const fs = require('fs');
const html = fs.readFileSync(process.argv[1], 'utf8');
const start = html.indexOf('    const signalCardStatus = card =>');
const end = html.indexOf('    const compactText =', start);
if (start < 0 || end < 0) throw new Error('De reviewstatushelpers zijn niet gevonden.');
const helpers = html.slice(start, end);
eval(`${helpers}
globalThis.signalCardDisplayStatus = signalCardDisplayStatus;
globalThis.signalCardReviewNote = signalCardReviewNote;`);
const original = {knowledge_status: 'ai_hypothese_wacht_op_menselijke_beoordeling'};
const correctReview = {decision: 'correct'};
const catalogBadge = globalThis.signalCardDisplayStatus(original, correctReview);
if (catalogBadge !== 'Beoordeeld als correct') {
  throw new Error('Een correcte review zonder reviewversie blijft onterecht onbevestigd.');
}
if (!globalThis.signalCardReviewNote(correctReview).includes('Beoordeeld als correct')) {
  throw new Error('De reviewnotitie voor correct ontbreekt.');
}
if (globalThis.signalCardDisplayStatus(original, null) !== 'AI-hypothese · wacht op beoordeling') {
  throw new Error('Een kaart zonder review verloor de oorspronkelijke AI-status.');
}
console.log('review status mapping ok');
"""
        completed = subprocess.run(
            ["node", "--input-type=commonjs", "-e", script, str(INDEX_HTML)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)
        self.assertIn("review status mapping ok", completed.stdout)

    def test_signal_card_detail_wires_current_review_note_into_main_card(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertIn("${signalCardReviewNote(reviewRecord)}", html)

    def test_saved_review_summary_shows_the_persisted_judgement_in_plain_language(self):
        script = r"""
const fs = require('fs');
const html = fs.readFileSync(process.argv[1], 'utf8');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
const start = html.indexOf('    const savedReviewSummary =');
const end = html.indexOf('    const humanFieldLabel =', start);
if (start < 0 || end < 0) throw new Error('Samenvatting van de opgeslagen beoordeling ontbreekt.');
const humanFieldLabel = value => ({change_sentence: 'Veranderingszin'}[value] || value);
eval(`${html.slice(start, end)}\nglobalThis.renderSavedReviewSummary = savedReviewSummary;`);
const markup = globalThis.renderSavedReviewSummary({decision:'correction_needed', correction:{field:'change_sentence', value:'<Aangepaste zin>', reason:'Bron meldt dit.'}});
for (const value of ['Opgeslagen menselijke beoordeling', 'Correctie vastgelegd', 'Veranderingszin', '&lt;Aangepaste zin&gt;', 'Bron meldt dit.']) {
  if (!markup.includes(value)) throw new Error('Ontbreekt in de opgeslagen beoordeling: '+value);
}
if (markup.includes('<Aangepaste zin>')) throw new Error('Correctietekst wordt niet HTML-veilig weergegeven.');
console.log('saved review summary ok');
"""
        completed = subprocess.run(
            ["node", "--input-type=commonjs", "-e", script, str(INDEX_HTML)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)
        self.assertIn("saved review summary ok", completed.stdout)

    def test_signal_card_ui_translates_labels_and_open_points(self):
        script = r"""
const fs = require('fs');
const html = fs.readFileSync(process.argv[1], 'utf8');
const labelStart = html.indexOf('    const crossLabel =');
const labelEnd = html.indexOf('\n', html.indexOf("|| 'Onbekend');", labelStart)) + 1;
const titleStart = html.indexOf('    const displayGeneratedTitle =', labelEnd);
const titleEnd = html.indexOf('    const signalCardTitle =', titleStart);
const missingStart = html.indexOf('    const missingFieldLabel =');
const missingEnd = html.indexOf('    const renderSignalCardMissing =', missingStart);
if ([labelStart, labelEnd, titleStart, titleEnd, missingStart, missingEnd].some(index => index < 0)) throw new Error('De UI-helpers zijn niet gevonden.');
eval(`${html.slice(labelStart, labelEnd)}
${html.slice(titleStart, titleEnd)}
${html.slice(missingStart, missingEnd)}
globalThis.crossLabel = crossLabel;
globalThis.displayGeneratedTitle = displayGeneratedTitle;
globalThis.missingTargetLabel = missingTargetLabel;`);
const expectedLabels = [
  ['event', 'financing', 'financiering'],
  ['event', 'regulatory', 'regelgeving'],
  ['event', 'partnership', 'samenwerking'],
  ['event', 'research', 'onderzoek'],
  ['statement_status', 'realized', 'gerealiseerd'],
  ['statement_status', 'planned', 'gepland'],
  ['role', 'recipient', 'ontvanger'],
  ['role', 'partner', 'partner'],
  ['role', 'researcher', 'onderzoeker'],
  ['claim', 'event', 'gebeurtenis'],
  ['claim', 'state', 'toestand'],
  ['claim', 'source_fact', 'bronfeit'],
];
for (const [kind, value, expected] of expectedLabels) {
  if (globalThis.crossLabel(kind, value) !== expected) throw new Error(`Ontbrekend Nederlands label voor ${kind}.${value}.`);
}
if (globalThis.displayGeneratedTitle('Vivici (realized)') !== 'Vivici (gerealiseerd)') throw new Error('Gegenereerde titelstatus wordt niet vertaald.');
if (globalThis.missingTargetLabel('event_mentions[0].event_time') !== 'Datum van de gebeurtenis') throw new Error('Datum-openpunt is niet leesbaar.');
if (globalThis.missingTargetLabel('event_mentions[0].organizations[0].actor_jurisdiction') !== 'Organisatie · Vestiging of rechtsgebied') throw new Error('Jurisdictie-openpunt is niet leesbaar.');
const source = html.indexOf('<span class="signal-fold-title" id="signal-depth-title">Uit de bron</span>');
const summary = html.indexOf('${glance.tldr}');
if (summary < 0 || source < 0 || summary > source) throw new Error('Volgorde op de signaalkaart klopt niet: eerst inhoud, dan de ingeklapte bron.');
console.log('signal card UI labels ok');
"""
        completed = subprocess.run(
            ["node", "--input-type=commonjs", "-e", script, str(INDEX_HTML)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)
        self.assertIn("signal card UI labels ok", completed.stdout)

    def test_admin_model_settings_use_dutch_visible_labels(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertIn("const modelStatusLabel = status =>", html)
        self.assertIn("model_id: 'Model-ID'", html)
        self.assertIn("'Geconfigureerd'", html)
        self.assertIn('>Compatibel</option>', html)
        self.assertNotIn('>compatible</option>', html)


if __name__ == "__main__":
    unittest.main()
