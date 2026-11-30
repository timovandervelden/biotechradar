# 11. Risico's en technische schuld

Dit stuk geeft feiten voor de beoordeling. Het geeft geen oordeel, geen schatting en geen advies. Het oordeel is aan de engineer.

De twee vragen voor de beoordeling:

1. Wat is nodig om **alles** in productie te brengen?
2. Wat is nodig om alleen **de hoofdroute** in productie te brengen?

Peildatum: 30 november 2026. De commit staat in `.bron-commit`.

## 1. Hoe dit is gebouwd

- Gebouwd door een productontwerper met AI-agents. Er heeft geen engineer aan meegebouwd.
- Geen engineer heeft de code beoordeeld. De reviews in `bijlagen/` zijn gemaakt met AI-agents, op verzoek van de bouwer. Lees ze als werknotities, niet als oordeel.
- Het draait als prototype: één proces op één server, voor een testgroep. De gebruikerstest was in oktober 2026.
- Wat de code doet, ligt vast in tests en in deze documentatie.

### Skills voor de AI-agents

De AI-agents werkten met twee sets skills. Een skill is een vaste werkinstructie die de agent bij iedere taak volgt. De skills zelf staan in de werkrepo (`.claude/`), niet in deze repo.

| Set | Bron | Waarvoor | Zichtbaar in deze repo |
| --- | --- | --- | --- |
| **pstack (poteto-mode)** | Lauren Tan, MIT; Claude Code-port `michael-denyer/pstack-claude`, versie 0.9.86. 63 skills en 14 agents. In gebruik sinds 16 oktober 2026 | Verplicht bij iedere codewijziging: werken volgens vaste principes, met bewijs per wijziging | Zie de tabel hieronder |
| **Skills van Matt Pocock** | Openbare skills voor gedeelde vaktaal en vastgelegde besluiten | Eén woordenlijst voor mens en agent; een besluit met alternatieven krijgt een ADR | `CONTEXT.md` (begrippen met "Vermijd"-regels), `docs/adr/` |

Principes uit pstack die sporen in de code hebben:

| Principe | Wat het vraagt | Spoor |
| --- | --- | --- |
| Encode Lessons in Structure | Een les wordt een test of een regel, geen tekst | `tests/test_architectuur.py` (lagen, plafond per bestand), `tests/test_route_contract.py`, `tests/test_domeingrens.py`, lint met `ruff` |
| Subtract Before You Add | Eerst weghalen, dan bouwen | De opruiming van november 2026 (hoofdstuk 4) |
| Migrate Callers Then Delete Legacy APIs | Aanroepers omzetten en het oude pad in dezelfde stap verwijderen | `storage_prototype.py` is gesplitst in vier delen; het oude bestand bestaat niet meer |
| Prove It Works | Bewijs op het echte ding, niet op een afgeleide | Unittests tegen een echte PostgreSQL; schermtests in de browser |
| Model the Domain | Toestanden als type, niet als losse tekst | `statussen.py` |
| Boundary Discipline | Controles aan de rand; regels als zuivere functies | De laag "regels" (`triage_regel.py`, `source_scope_regel.py`, `signaalkaart_contract.py`) |

Voor reviews zijn de skills `code-review` en `thermo-nuclear-review` gebruikt. De uitkomsten staan in `bijlagen/`.

Wat dit niet zegt:

- Een skill stuurt de agent. Het bewijs zit in de tests, niet in de skill.
- pstack kwam op 16 oktober 2026. De eigen HTTP-server, de opslag als één object en de schermen zonder modules bestonden toen al.
- De geschiedenis van vóór november is niet nagelopen. De rol van de skills van Matt Pocock is afgeleid uit de bestanden.

## 2. Wat is getoetst

Hierop kun je bouwen. Alles is na te lopen met `scripts/check_all.sh`.

| Wat | Hoe getoetst | Waar |
| --- | --- | --- |
| Gedrag van de code | 1.384 unittests tegen een echte PostgreSQL 16 | `scripts/run_unit_tests.sh`, `tests/` |
| De schermen in de browser | 86 schermtests met nepmodellen: 84 geslaagd, 1 overgeslagen, 1 open | `tests/e2e/` |
| Lagen wijzen één kant op | Test op imports per laag | `tests/test_architectuur.py` |
| Bestanden blijven onder 800 regels | Test met een plafond per uitzondering; 10 bestanden hebben een uitzondering | `tests/test_architectuur.py` |
| De code noemt het domein niet | Test telt domeinwoorden in `src/` | `tests/test_domeingrens.py` |
| Ieder pad van een scherm heeft een route, en omgekeerd | Test op routes en schermen | `tests/test_route_contract.py` |
| De kaarten zijn geldig | Controle op de kaartenset en de transitiekaart | `tests/test_kaartenset.py`, `scripts/check_transitiekaart.py` |
| Een feit op een signaalkaart heeft een letterlijke passage | Code controleert bij iedere extractie; getest | `signal_extraction.py`, `tests/test_signal_extraction.py` |
| Een zin in de Summary heeft een bron | Code controleert; een zin zonder bron vervalt; getest | `briefing_lab.py`, `tests/test_briefing_lab.py` |
| Een AI-stap overschrijft geen besluit van een mens | Getest, ook als de stap loopt terwijl de mens beslist | `tests/test_opslag_randgevallen.py` |
| Het budget per model | Getest | `tests/test_storage_budget.py`, `tests/test_public_model_budget.py` |
| De client herhaalt na een 429 van het beslismodel | Getest | `tests/test_jev_client.py` |
| Starten vanaf nul | `tests/e2e/start_lokaal.sh` met een lege database | README, "Starten" |

Wat de tests niet zeggen:

- De tests draaien met nepmodellen. Zij toetsen de code rond het model, niet de kwaliteit van het model.
- De volledige tests draaien niet bij iedere wijziging in CI. In de werkrepo draait per wijziging alleen lint; de rest op verzoek of 's nachts. In deze momentopname is het rooster uit de workflows gehaald; een run met de hand kan nog.
- De uitrol draait twee testbestanden, niet alle tests (`scripts/deploy_main.sh`).

## 3. Wat is niet getoetst

| Wat | Stand |
| --- | --- |
| Kwaliteit van de AI-oordelen (triage, plaatsing, opgaven, beleid) | Nooit vergeleken met menselijke labels. Een plan staat in `bijlagen/testplan-jev.md` |
| Drempels | Gekozen tijdens het bouwen, niet geijkt |
| Volledigheid van de inname | Onbekend welke signalen de radar mist. 38% van de artikelen krijgt de scope-uitkomst `borderline` |
| Belasting | Niet getest met meer gebruikers of met meer dan ongeveer 100 artikelen per dag |
| Beveiliging | Geen toets op de BIO, geen pentest, geen controle op kwetsbare pakketten, geen `gitleaks` |
| AVG, AI-verordening, WCAG | Niet getoetst |
| Typecontrole (mypy) | Niet in gebruik |
| Tijdwinst en gebruik | Gebruikers noemen waarde; er is geen meting |
| Back-up en herstel | Een back-up als JSON bestaat; een hersteltest is niet gedaan |
| Kosten in productie | Niet berekend. De feiten over de kosten van nu staan in sectie 7, "Kosten en omvang" |

## 4. Waar tijdens het bouwen op is gelet

Naar deze punten ging de meeste aandacht. Ze verklaren waarom de code is zoals zij is.

| Aandachtspunt | Wat er is gedaan | Lees |
| --- | --- | --- |
| **Herkomst** | Ieder feit hangt aan een letterlijke passage. Iedere zin in de Summary heeft een bron. Wat er niet staat, blijft leeg (`null` of `UNKNOWN`) | Sectie 8 |
| **De mens beslist** | Een besluit van een mens is een versie. AI overschrijft het niet | Sectie 8, `review_versions.py` |
| **Inhoud buiten de code** | Vragen, drempels, teksten en opgaven staan in `kaarten/`. De code leest alleen | ADR 0003 |
| **Rolverdeling bij AI** | Het beslismodel beantwoordt gesloten vragen met een kans. Code beslist met regels. Het taalmodel schrijft. Er is geen totaalscore | ADR 0004 |
| **Inname zonder AI** | Vaste bronnen en trefwoordregels, zodat uit te leggen is waarom iets binnenkomt | ADR 0005 |
| **Vastlegging** | Iedere aanroep van het taalmodel en van de plaatsing wordt met invoer en antwoord bewaard. Vier stappen van het beslismodel bewaren alleen een samenvatting | Sectie 8 |
| **Lagen** | kaarten ← regels ← opslag ← diensten ← HTTP. Een test bewaakt de richting | ADR 0006 |
| **Oordeel op inhoud** | De fase en de richting van een ontwikkeling volgen uit de inhoud van signalen, niet uit het aantal. Tegenbewijs telt mee | Sectie 8 |
| **Lage kosten** | Inname zonder AI, een plafond per dag, goedkope open-weights modellen, een budgetregister dat een aanroep weigert als het budget op is | Sectie 7 |
| **Opruimen** | In november 2026 is ruim 30.000 regels oude code verwijderd. Het aantal routes ging van 246 naar 145 | Hoofdstuk 7 hieronder |

Waar weinig of geen aandacht naartoe ging: login, uitrol in stappen, migraties, bewaking, schaal en de opzet van de schermen als modules.

## 5. De hoofdroute en wat zij gebruikt

Dit hoort bij vraag 2. De hoofdroute is de keten uit de README:

```
inname → signaalkaart → triage → ontwikkeling (met Onder de radar) → summary
```

De tabel zegt per bouwsteen welke delen de hoofdroute aanroept en welke delen ernaast staan. De indeling komt van de bouwer. Controleer haar met de bestanden in sectie 5.

| Bouwsteen | Aangeroepen door de hoofdroute | Staat ernaast |
| --- | --- | --- |
| Kaarten | Kaartenset, transitiekaart, domeinkaarten | Oude contextbibliotheek (`context_cards.py`, `context_management.py`) |
| Inname | Feeds, trefwoordscope, ontdubbelen, bronversies | Schaduwtoets op scope (`source_scope_jev.py`) |
| Signaalkaart en triage | Extractie met passages, inhoud, triage met regel | Oudere versies van het contract van de signaalkaart |
| Ontwikkelingen | Plaatsing, wachtrij, definitie, fase, richting, geraakte opgaven, beschrijving en duiding | - |
| Beleid | Beleid in de periode voor de Summary (`briefing_beleid.py`) | De pagina Beleid |
| Summary | Keuze, schrijven, controle van verwijzingen | Bijlage Onder de radar; kaart per ontwikkeling |
| AI-poort | Taalmodel, beslismodel, budget, vastlegging | Keuze van modellen in Beheer |
| Opslag | Tabellen van de hoofdroute, versies van menselijke besluiten | 14 tabellen van oude routes zonder code; bedrijvenregister |
| HTTP en schermen | Signalen, Ontwikkelingen, Onder de radar, Summary | Graaf, HDT demo, Transitieradar, Database, Beheer, de openbare poort |

Gebruikers noemden "beleid naast de markt" als waarde. De pagina Beleid staat naast de hoofdroute; de Summary gebruikt beleid wel.

## 6. Stand per bouwsteen

Legenda: ✓ aanwezig, ◐ deels, ✗ ontbreekt, – niet van toepassing. Vastgesteld door de bouwer, niet door een engineer.

| Bouwsteen | Tests | Fouten opvangen | Logging en bewaking | Geheimen | Migraties | Snelheid en schaal | Leverancier |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Kaarten | ✓ | ✓ | – | – | ◐ versie in het bestand, geen eigenaar | ✓ | – |
| Inname | ✓ | ◐ | ◐ geen melding bij een mislukte feed | ✓ | – | ◐ loopt in het webproces | ◐ Jina Reader, optioneel |
| Signaalkaart en triage | ✓ | ✓ | ✓ iedere aanroep vastgelegd | ✓ | – | ◐ 100 per dag, niet zwaarder getest | ✗ beslismodel bij één leverancier |
| Ontwikkelingen | ✓ | ✓ | ◐ vier stappen zonder invoer | ✓ | – | ✗ overzicht 8 tot 12 s | ✗ idem |
| Beleid | ✓ | ✓ | ◐ | ✓ | – | ✓ | ✗ idem |
| Summary | ✓ | ✓ | ✓ | ✓ | – | ◐ | ◐ taalmodel is te wisselen |
| AI-poort | ✓ | ◐ | ✓ | ✓ via omgeving | – | ◐ | ✗ Jev: één leverancier, alpha-API, niet in de EU |
| Opslag | ✓ | ◐ brede `except` | ◐ | ✓ | ✗ schema bij iedere start | ◐ geen pool, één schrijfslot | ✓ PostgreSQL |
| HTTP en schermen | ◐ | ◐ | ◐ verzoeklog aanwezig, geen bewaking | ✓ | – | ◐ | ✓ |

Over alle bouwstenen heen:

| Eis | Stand |
| --- | --- |
| Login, rollen, naam bij een besluit | ✗ |
| Testomgeving en uitrol in stappen | ✗ (een merge staat direct live) |
| Geplande back-up en hersteltest | ✗ |
| Controle op kwetsbare pakketten | ✗ |
| Volledige tests bij iedere wijziging in CI | ◐ (alleen lint per wijziging) |

## 7. Bevindingen uit de review van 21 november

Een review met AI-agents gaf op 21 november 23 bevindingen over de architectuur. Stand op 30 november: 12 verwerkt, 4 deels, 7 open. De volledige tabel staat in `bijlagen/stand-uitvoering-30-nov.md`.

Open:

| Nr | Bevinding | Bouwsteen |
| --- | --- | --- |
| 3 | De uitrol draait twee testbestanden, niet alle tests | Uitrol |
| 6 | De aanroep van het beslismodel is vier keer uitgeschreven; vier stappen bewaren geen invoer | Ontwikkelingen, AI-poort |
| 9 | Iedere start voert het hele schema uit | Opslag |
| 14 | Geen login of identiteit | HTTP |
| 17 | Een AI-stap heeft geen ene plek (prompt, profiel, drempel, vastlegging) | AI-poort |
| 21 | De opslag is één object met 167 openbare functies | Opslag |
| 23 | Schermen hangen via gedeelde namen aan `radar.js` | Schermen |

Deels verwerkt: namen die misleiden (8), budgetregister (12), weergave van een ontwikkeling (16), grote bestanden (22).

## 8. Bekende fouten

- Het overzicht Ontwikkelingen duurt 8 tot 12 seconden. De eerste aanroep na een herstart kan een 503 geven.
- Een GET met een ongeldig id geeft op drie routes een 503 in plaats van een 404.
- Twee bewerkingen van een mens op hetzelfde moment kunnen elkaars wijziging missen.
- Beheer toont modeltijden uit een tabel die niet meer wordt geschreven.
- De reservering in het budgetregister wordt na een herstart niet hersteld.
- 14 tabellen van oude routes hebben geen code meer.
- Twee schermtests slagen niet: 1 is overgeslagen (de demodata mist een geval), 1 staat open.

## 9. Punten buiten de code

| Punt | Feit | Wat er ligt |
| --- | --- | --- |
| AI-oordelen | Niet gemeten tegen menselijke labels | Een testplan (`bijlagen/testplan-jev.md`); geen labelset |
| Leverancier van het beslismodel | Jev is een alpha-API van één bedrijf, niet open, niet in de EU gehost | Het contract is smal: toestand en vragen in, kansen uit. Sectie 8 beschrijft een pad zonder Jev; dat pad is niet gebouwd |
| Transitiekaart | Status "concept"; geen eigenaar benoemd | De kaart zelf, met herkomst per veld |
| Bronnen | De bronmix is smal en leunt op vakmedia | De bronlijst in `kaarten/domeinen/biotech/` |
| Kennis | De bouwer is weg na de overdracht | Deze documentatie, de tests en de bijlagen |
| Schijntrend | Veel berichten over één onderwerp is nog geen beweging | De regel "oordeel op inhoud"; niet gemeten of zij werkt |
| Rechten en licentie | Rechthebbende niet vastgesteld; geen licentie gekozen | `LICENSE.md` |

## 10. Waar je op kunt letten

Vragen voor de beoordeling. De antwoorden staan hier niet.

- **Kosten.** Het uitgangspunt is: lage kosten. Welke productie-eisen zijn nodig voor een eerste stap, en welke kunnen later? Kan de radar op bestaande voorzieningen van de organisatie draaien (login, hosting, database)?
- **Stack.** Past Python met een eigen HTTP-server en schermen zonder framework bij de standaard van de organisatie?
- **Opslag.** Het schema draait bij iedere start en de opslag is één groot object. Wat vraagt een overgang naar migraties?
- **Identiteit.** Er is geen login. Een besluit van een mens heeft een versie, maar geen naam. Waar komt identiteit in het model?
- **AI-grens.** Is het contract van het beslismodel smal genoeg om het model te wisselen? Past de vastlegging bij wat de organisatie voor verantwoording vraagt?
- **Meten.** Zonder labelset is niet te zeggen of de AI-oordelen kloppen. Wie maakt de labels, en vóór of na de bouw?
- **Tests als specificatie.** Zijn de unittests en schermtests bruikbaar als specificatie, ook als de code eronder verandert?
- **Code van AI-agents.** Let op herhaling, brede `except`, oude namen (`baseline`, `briefing_lab`) en de 10 bestanden met een uitzondering op de grens van 800 regels.
- **Delen naast de hoofdroute.** De kolom "Staat ernaast" in hoofdstuk 5 en de 14 tabellen zonder code: meenemen of niet?
- **Kaarten.** De inhoud van de radar zit in `kaarten/`. Wie beheert die, en hoe gaat een wijziging naar productie?
- **Eisen.** Welke eisen (BIO, AVG, AI-verordening, WCAG) gelden, en welke raken het ontwerp?
