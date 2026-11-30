# Eerlijke beoordeling voor overdracht

- Stand: `main` op `d1f5d98` (na PR #283), 24 november 2026.
- Rol: senior engineer die verwacht dat vibe code slop is.
- Methode: code-review-skill op niveau high over heel `src/`, eigen tellingen, PR-teksten en de sporen van pstack en Pocock. Dit bouwt voort op [beoordeling-architectuur.md](beoordeling-architectuur-21-nov.md). Die bevindingen herhaal ik niet.

## Kort oordeel

- **Geen slop.** De verwachting "onbruikbaar" klopt niet. De kern is herbruikbaar.
- **Wel een prototype.** Het is gebouwd als één proces op één VPS, zonder login, zonder migraties, met een eigen HTTP-server en een frontend zonder modules. Dat moet een engineer voor productie anders doen.
- Mijn inschatting: ongeveer 60% gaat mee (domeinlogica, kaarten, schema, tests), 25% gaat mee na verbouwen (opslag, routes, schermen), 15% gaat eruit (oude paden, losse documenten).

## 1. Eerste indruk (de eerste tien minuten)

- **De root schrikt af.** 221 md-bestanden buiten `.claude/`. In de root: `0 biotech-radar-architectuur-v02.md`, `PRODUCT GOALS.md` (met spatie), `V5-BOUWREGIE.md`, mappen `knowledge/` (1,7 MB), `prototypes/`, `instrument-check-testkit/`, `archief/`. CLAUDE.md heeft een hele sectie "Verouderd: niet als bron gebruiken". Een engineer leest dat als: niemand weet meer wat geldt.
- **`CURRENT_STATE.md` is 694 regels logboek.** "Lees alleen de bovenste secties" is geen documentatie.
- **Nederlandse code.** `plaatsing.py`, `velden.py`, `mag_overgaan`, `Request`. Voor RVO is dat geen bezwaar, maar de mix met Engels (`storage_entities`, `baseline`, `signal_card`) is lastig. "Baseline" betekent hier "ontwikkeling" en dat staat nergens in de naam.
- **Dan de omslag.** `README`, `tests/test_architectuur.py` en de map `ontwikkelingen/` laten zien dat hier iemand met regels werkt. Lagen worden met een AST-test bewaakt. Dat ziet een engineer zelden in handgeschreven code, laat staan in vibe code.

## 2. Wat ergert of tegenvalt

| # | Wat | Bewijs | Waarom het ergert |
| --- | --- | --- | --- |
| 1 | Eigen HTTP-server op `http.server` | `server.py`, `server_routes.py:63` `register_routes` is 668 regels | Geen middleware, geen auth, geen request-validatie. Iedere productie-eis (Entra ID, rollen) moet je zelf bouwen. |
| 2 | Nieuwe bug in de verzoeklog | `server.py:651-654` leest `self.path` en `self._started` vóór `parse_request` die zet | Een te lange of foute request line geeft een crash in de handler en een leeg antwoord in plaats van 400/414. Op keep-alive logt hij de tijd van het vorige verzoek. Fix: `getattr`. Klein, maar het toont dat er geen test op de rand is. |
| 3 | Menselijke correctie wordt genegeerd bij duiding | `storage_signal_cards.py:426` `_cards_by_id_cursor` leest de AI-kaart zonder de laatste review-versie | Raakt de kernbelofte "menselijke review gaat voor". De signaalpagina toont de correctie, de duiding en de Summary niet. |
| 4 | Race bij besluiten op een ontwikkeling | `storage_ontwikkelingen.py:65` leest buiten `_writer_lock`, schrijft erbinnen | Twee besluiten tegelijk kunnen een verboden overgang (aanvaard → afgewezen) vastleggen of een veld kwijtraken. |
| 5 | Afsluiten van een AI-run zonder bewaking | `storage_ai_runs.py:37`: geen `AND status = 'running'`, geen rowcount-check | Een tweede aanroep overschrijft een geslaagde run. De vastlegging van modelaanroepen is juist het auditspoor. |
| 6 | Willekeurige kaartversie | `storage_signal_cards.py:434`: query zonder `ORDER BY` | Invoer voor duiding kan per aanroep verschillen. |
| 7 | Telling en lijst kloppen niet | `storage_bronoverzicht.py:57` vs `:95` | Bronoverzicht zegt "40 onbekend", de lijst toont er 0. |
| 8 | Dicts overal | 1.183 plekken met `dict[str, Any]` of `-> dict`; 24 dataclasses/TypedDicts | De vorm van data staat in je hoofd, niet in de types. Geen mypy in CI. |
| 9 | Brede foutafhandeling | 144× `except Exception` | Minder dan 215 op 15 okt, maar logging zit maar in 6 van 109 bestanden. |
| 10 | Grote bestanden en functies | `signal_extraction.py` 2.032 regels, `storage_entities.py` 1.482, `briefing_lab.py` 1.421; 19 functies boven 100 regels | Een plafondtabel in de test voorkomt groei, maar het werk is nog te doen. |
| 11 | Frontend zonder modules | 8.647 regels JS, `transitie_demo.js` 1.908, `index.html` 1.703 regels, gedeelde globale namen | Geen bouwstap is prettig, maar zonder ES-modules is iedere wijziging gokwerk over scriptvolgorde. |
| 12 | Schema bij iedere start | `schema.sql` 1.452 regels, 95 tabellen, geen migratietool | Voor een DBA in productie een harde nee. |
| 13 | Uitrol test bijna niets | `scripts/deploy_main.sh:36` draait twee testbestanden | Merge = live binnen een minuut. |
| 14 | Leverancier vast aan code | Jev (TypeSafe via OpenRouter) heeft geen Azure-variant | Geen codeprobleem, wel een architectuurrisico voor de CISO. |

Bevinding 2 is recent (verzoeklog uit fase B). De rest bestond al. Bevinding 12-14 staan ook in de bestaande beoordeling (fase F).

## 3. Wat positief verrast

- **Architectuur als test.** `tests/test_architectuur.py` bewaakt de richting kaarten → regels → opslag → diensten → HTTP met de AST, plus bestandsgrootte met plafonds die alleen dalen. De tabel met imports omhoog is leeg (was 25). Dit is beter dan in de meeste overheidscode.
- **De kern `ontwikkelingen/`.** Kleine modules met één taak, een toestandsmachine (`OVERGANGEN`, `mag_overgaan`), versies die niet overschreven worden.
- **Rolverdeling AI.** Jev kiest, code beslist met drempels, het taalmodel schrijft, code controleert iedere bronverwijzing. Iedere modelaanroep wordt met invoer en antwoord vastgelegd. Voor een overheidstoepassing is dat precies goed.
- **Inhoud in kaarten.** Vragen, teksten en regels in YAML (`kaarten/`), één ingang met controle bij het laden. Een beleidsmedewerker kan dat lezen.
- **Testdekking.** 1.355 unittests met echte PostgreSQL, 86 schermtests, demo met nepmodellen. Wie verbouwt, heeft een vangnet.
- **Vier afhankelijkheden** (`psycopg`, `PyYAML`, `pypdf`, `feedparser`). Geen framework-wildgroei, geen node_modules.
- **PR-teksten.** Doel, voorbeeld, bewijs, wat bewust blijft, principes. #283 bewijst een splitsing met een AST-vergelijking van 265 namen. Dat is reviewbaar.
- **Snelheid van opruimen.** In drie weken ruim 34.000 regels weg (#257-#283), routes van 246 naar 145, zonder functieverlies.

## 4. Herbruikbaar of herschrijven

| Onderdeel | Oordeel | Toelichting |
| --- | --- | --- |
| `ontwikkelingen/` (kern, plaatsing, toestanden) | **Hergebruiken** | Zuivere logica. Alleen `plaatsing.py` (1.222) splitsen. |
| Kaarten + `kaartenset.py` | **Hergebruiken** | Het waardevolste stuk: domeinkennis los van code. |
| Zuivere regels (`triage_regel`, `source_scope_regel`, `signaalkaart_contract`, ...) | **Hergebruiken** | Al gescheiden en getest. |
| `schema.sql` | **Hergebruiken als basis** | Omzetten naar migraties (Alembic of Flyway). 95 tabellen opschonen. |
| Unit- en schermtests | **Hergebruiken** | Vangnet voor de verbouwing. |
| Extractie (`signal_extraction.py`) | **Verbouwen** | Logica bruikbaar; dicts → getypte modellen (Pydantic), bestand in vieren. |
| Opslag (`storage_*.py`, één object met ~265 namen) | **Verbouwen** | Mixins → repositories per onderwerp; transacties en locks in de database in plaats van in het proces. |
| Taalmodel- en Jev-client, budget | **Verbouwen** | Eén AI-poort met register, herhaling en kostencontrole. |
| HTTP-laag (`server.py`, `server_routes.py`, `public_gateway.py`) | **Herschrijven** | Naar FastAPI of vergelijkbaar: auth, validatie, OpenAPI, middleware. Routes zijn dun, dus dit is mechanisch werk. |
| Frontend (13 JS-bestanden, `index.html`) | **Herschrijven** | Naar ES-modules of een klein framework; ontwerp en API blijven. `transitie_demo.js` en `prototype_pages.js` eerst wegen. |
| Uitrol (`deploy_main.sh`, timer) | **Herschrijven** | Naar container + pijplijn met tests en migratiestap (Azure). |
| Docs in de root, `knowledge/`, `prototypes/`, `archief/` | **Weg uit de repo** | Naar een aparte map of wiki. |

## 5. Wat poteto-mode (pstack) en de Pocock-skills hebben bijgedragen

### Sporen van pstack (poteto-mode)

- 63 skills en 14 agents in `.claude/skills/` en `.claude/agents/`, met lockbestand en wekelijkse sync (`.claude/pstack.lock`, `sync-pstack.yml`).
- CLAUDE.md: "Gebruik `/poteto-mode` bij iedere codewijziging".
- Iedere recente PR noemt principes die ook echt in de diff terug te zien zijn. Voorbeeld #283: Build the Lever (`splits_mixin.py`), Encode Lessons in Structure (lege uitzonderingstabel), Prove It Works.
- Nulmeting 15 okt ([nulmeting-poteto-mode.md](../nulmeting-poteto-mode.md)) scoorde 6 van 15 principes rood. Stappen #93-#99 losten er meerdere op: logging, ruff, StrEnum-statussen, jobs in de database, oude shims weg.

### Wat pstack echt veranderde

- **Encode Lessons in Structure** is het grootste effect. Zonder dit principe was er geen `test_architectuur.py`, geen plafondtabel, geen route-contracttest. Dat is het verschil tussen "vibe code" en "code met vangrails".
- **Subtract Before You Add** en **Migrate Callers, Delete Legacy** dreven het opruimen: eerst weg, dan splitsen.
- **Prove It Works** zorgt dat iedere PR bewijs met een echte database draagt.
- **Wat het niet deed:** pstack voorkomt geen architectuurkeuzes vooraf. De eigen server, de mixins en de frontend zonder modules stonden er al voordat pstack kwam (sinds 16 okt). pstack is een **opruim- en discipline-motor**, geen ontwerper. Ook de nieuwe bug in `log_request` (bevinding 2) laat zien: principes in de PR-tekst zijn geen garantie.

### Sporen van de Pocock-skills

- `CONTEXT.md` (gedeelde vaktaal met "_Vermijd_"-regels), `docs/agents/domain.md` (laadregels voor domeindocumenten), `docs/agents/issue-tracker.md` en `triage-labels.md`. Dit is de indeling die de Pocock-skills neerzetten.
- **Wat het bracht:** `CONTEXT.md` is goed. Begrippen als passage, bronfeit, event en signaal zijn scherp. Daardoor kloppen de namen in de kern (`ontwikkelingen/`) met de taal van RVO. Dat is de echte winst: domain-driven taal vanaf het begin.
- **Wat bleef hangen:** `domain.md` verwijst naar ADR's die niet bestaan (er is geen ADR-map) en naar contracten die CLAUDE.md als verouderd markeert. Issue-tracker en triage-labels zijn afgeschaft. Een engineer vindt zo een raamwerk dat half leeg is.

### Mijn oordeel over de stack

- Pocock zette de **taal** goed neer; pstack zette de **discipline** neer.
- Samen verklaren ze waarom dit geen slop is. Ze verklaren niet de zwakke plekken: die komen uit het begin, toen snelheid voor vorm ging.
- Voor het experiment "snel naar productie met skills" is de les: zet de skills **op dag 1** aan, met een architectuurtest vanaf de eerste commit. Dan was de opruimronde van drie weken grotendeels niet nodig geweest.

## 6. Top 5 voor een soepeler overdracht

1. **Repo schoon voor de engineer.** Alle md behalve README, CLAUDE.md, AGENTS.md, CONTEXT.md en één architectuurdoc uit de repo (of naar `docs/archief/`). `domain.md` laten kloppen of weg. Root met hooguit tien items. Dit sluit aan op [schone repo](../schone-repo/). Kost weinig, wint de eerste indruk.
2. **Vijf bugs uit deze review fixen** (bevinding 2-7), met een test per bug. Vooral 3 (correctie genegeerd) en 4 (race): die raken de kernbelofte. Eén PR, klein.
3. **Overdrachtsdocument van één pagina:** wat blijft, wat verbouwd, wat herschreven (tabel uit hoofdstuk 4), met de lagenregel en hoe je lokaal start. Een engineer wil weten wat hij **mag** weggooien.
4. **Fase F afmaken voor de onomkeerbare dingen:** migraties als eigen stap (keuze 5) en unittests vóór uitrol (keuze 7). Login hoort bij het nieuwe framework; die hoeft niet in de eigen server.
5. **Getypte grens om de AI.** De uitvoer van taalmodel en Jev als dataclass of TypedDict parsen in `signaalkaart_contract.py` en de Jev-client. Dat haalt de meeste `dict[str, Any]` weg op de plek waar fouten ontstaan, en maakt de overstap naar Pydantic mechanisch.

Niet doen vóór overdracht: de HTTP-laag of de frontend zelf herschrijven. Dat is de keuze van de engineer, en het framework hangt af van de RVO-omgeving.

## Niet nagegaan

- Bevindingen 3-7 zijn uit de code gelezen, niet op de VPS gereproduceerd. Bevinding 2 is gereproduceerd op een losse `ThreadingHTTPServer`.
- Geen mypy- of dekkingsmeting op deze stand (laatste: 22 okt, 87% dekking, 715 mypy-fouten).
- Git-geschiedenis vóór 1 november is niet in deze kloon; de rol van Pocock-skills in de eerste opzet is afgeleid uit de bestanden.
