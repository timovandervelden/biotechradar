# Architectuur van de Radar op main (commit 1273608)

Doel van dit document: een kaart voor een engineer die de Radar overneemt. Alle feiten komen uit de code op `main` @ 1273608, uit vier verkenningen en uit twee metingen (statische maten en coverage onder de schermtests). Paden zijn relatief aan de root van de repository. Waar iets niet is nagegaan, staat dat erbij.

---

## Overzicht

De Radar is een webapplicatie voor opgavespecialisten en opgavemanagers van RVO. Ze volgt signalen uit het biotechdomein en zet die om in een gedeeld, controleerbaar werkgeheugen. Iedere dag haalt de Radar artikelen op uit RSS-feeds, Europe PMC en de Tweede Kamer. Een taalmodel maakt van ieder artikel een signaalkaart, met ieder feit aan een letterlijke passage. Jev (een beslismodel van TypeSafe via OpenRouter) toetst de kaart tegen de transitiekaart. Code beslist met drempels. Daarna plaatst de Radar het signaal onder een gevolgde ontwikkeling, of legt het in "de bak". De mens valideert ontwikkelingen en plaatsingen. Aan het eind schrijft het taalmodel een summary voor management, op basis van invoer die code samenstelt. Code controleert die tekst op bronverwijzingen.

Technisch is het één Python 3.11-proces met een eigen HTTP-server (stdlib `ThreadingHTTPServer`), één PostgreSQL 16-database, losse JavaScript-bestanden zonder bundler, en YAML-"kaarten" die de inhoud bepalen (vragen, drempels, teksten). De app draait op één VPS achter Tailscale. Een openbare kopie loopt via Cloudflare Pages naar een tweede, beperkte gateway in hetzelfde proces. Er zijn geen gebruikers, sessies of rollen: de toegang is het netwerk.

Omvang (meting): 110 Python-bestanden met 35.048 regels, 13 JS-bestanden met ongeveer 8.650 regels, `schema.sql` met 95 tabellen, 105 testbestanden.

---

## Kernbegrippen

- **Bronartikel / bronversie.** Een opgehaald artikel. In `own_intake_articles` als ruwe vangst. In `source_records` en `source_record_versions` als bevroren, versieerbare bron. Een nieuwe versie ontstaat alleen als de vingerafdruk (`content_hash` + `metadata_hash` + `scope_hash`) verandert.
- **Signaalkaart.** De uitkomst van extractie: events, organisaties, technologie, TRL, claims en passages `p1..pn` met exacte offsets. Opgeslagen in `signal_card_versions` (altijd `version_number` 1). Het id is `signal-<uuid4>`. Menselijke correcties zijn aparte review-versies, niet nieuwe kaartversies.
- **Inhoud.** Een tweede taalmodelstap per kaart (`SignaalInhoud`): lopende samenvatting en velden zoals innovatie, partij, fase, met bewijs per alinea `a1..an`. Wordt bij het lezen over de kaart gelegd (`inhoud_op_kaart.met_inhoud`).
- **Triage / poort.** Jev beantwoordt vragen over de kaart. Code beslist de uitkomst: `haakt_aan`, `geen_aansluiting_aangetoond` of `onvoldoende_informatie`. De "poort" (`Poort` TypedDict) is het antwoordpakket: soort, innovaties, innovatietype, fase, fase_kans. Alleen `haakt_aan` gaat door naar plaatsing.
- **Plaatsing.** Een versie in `signal_placements` die zegt waar een signaal staat: `voorstel` of `akkoord` onder een ontwikkeling, `bak`, `geen_ontwikkeling` of `niet_relevant`. Afgeleid wordt de plek `SignaalPlek`: `ONDER_ONTWIKKELING`, `WEES`, `BAK`, `GEEN_ONTWIKKELING`, `NIET_RELEVANT`.
- **Bak.** Signalen die relevant zijn maar nergens passen (`BAK` en `WEES`). Uit de bak komen patronen: kandidaat-ontwikkelingen.
- **Baseline = ontwikkeling.** In code en database heet een (gevolgde) ontwikkeling een *baseline*: tabellen `baseline_developments` en `baseline_development_versions`. Status: `proposed`, `accepted`, `rejected`, `retired` (`ontwikkelingen/levensloop.py`). Alle afgeleide velden (opgaven, beleid, beschrijving, duiding, Jev-antwoorden) zitten in de JSON `content` van een versie.
- **Codeboek / definitie.** De set ontwikkelingen met hun definitie: object, verandering, ankers A1..An en grenzen (`ontwikkelingen/definitie.py`). Een "codeboekronde" ontdekt nieuwe definities, toetst ze tegen bestaande, en plaatst signalen eronder.
- **Kern.** Deelopgave + pad + onderwerp van een ontwikkeling (`ontwikkelingen/kern.py`).
- **Kaart / kaartenset.** YAML- en JSON-bestanden onder `kaarten/`. `kaarten/kaartenset.yaml` is de enige index. `kaarten/transitiekaart.yaml` is leidend en bevat in sectie `toets:` alle Jev-vragen per stap.
- **Jev versus taalmodel.** Jev kiest en toetst: het krijgt een toestand en vragen (Choice of Noul) en geeft kansen terug. Code beslist met drempels. Het taalmodel (via OpenRouter, provider DeepInfra) schrijft en extraheert. Jev schrijft nooit tekst.
- **Run-tabel.** Per modelstap een tabel met de bevroren invoer (prompt, procedure, schema, modelprofiel), ruwe respons, status, kosten. Voorbeelden: `signal_card_runs`, `signal_inhoud_runs`, `signal_triage_runs`, `signal_placement_runs`, `baseline_synthesis_runs`. Niet iedere Jev-aanroep heeft er een (zie Valkuilen).
- **Versie-rijen voor menselijke besluiten.** Append-only: `(subject_key, version_number)` uniek. Schrijven = `MAX(version_number)+1` onder `_writer_lock`. Lezen = `DISTINCT ON (key) ... ORDER BY version_number DESC`. Een `NULL`-oordeel betekent "ingetrokken". Herkomst `mens` is de enige die als bevestigd telt (`ontwikkelingen/herkomst.door_mens`).
- **Job.** Langer werk loopt als achtergrondtaak: een rij in `background_jobs`, een daemon-thread, een heartbeat elke 5 s. De browser pollt `GET /api/research/jobs/{id}`. Eén actieve job per `kind`.
- **Budget.** Eén gedeeld register `extraction_budget_register` (sleutel `first-model-trial`, €5). Iedere modelstap reserveert vooraf en rekent achteraf af (`model_budget.py`).

---

## Hoe het werkt

### 1. Opstart en bedrading

`scripts/start_radar.py:main()` doet dit, in volgorde:

1. Logging naar stderr (systemd zet het in de journal).
2. `RadarConfig.from_environment()` (`configuration.py`). Verplicht: `RADAR_RESEARCH_DATABASE_URL`. Standaard luistert de app op `127.0.0.1:8130`.
3. `create_application()` bouwt de twee modelclients:
   - `build_openrouter_runtime()` → `OpenRouterTransport` (taalmodel).
   - `openrouter_jev_from_environment()` → `OpenRouterJevTransport` (Jev).
   - Met `RADAR_PUBLIC_PORT` gezet, wikkelt `PublicModelBudget` alleen de taalmodelclient in.
4. `RadarApplication(...)` (`server.py:125`) is de compositiewortel. `__init__` bouwt `ResearchStore` en ongeveer 15 diensten met de hand: `SignalCardExtractor`, `ArticleBatches`, `SignalTriage`, `SourceScopeJev`, `BaselineService`, `SignalPlacementService`, `FollowedDevelopments`, `Beleid`, `SignalGroups`, `OnderRadar`, `SignaalInhoud`, `DailyIntake`, `OwnIntake`, `BriefingLab`. Er is geen DI-container.
   - Kringen tussen diensten breekt de code met lambda's: `FollowedDevelopments` krijgt `beleid_dossiers=lambda f: self.beleid.per_knelpunt(f)` en `duiding_invoer=briefing_lab.duiding_invoer`; `Beleid` krijgt `lambda: self.followed.overview()`.
   - Het modelprofiel gaat als `lambda: self.signal_extractor.settings.profile()` naar zes diensten.
   - `DailyIntake` krijgt `placement=placements` en `teksten=werk_bij(followed)`.
5. `application.initialize()` → `ResearchStore.initialize()`. Dat voert **heel `schema.sql`** uit, plus seeds.
6. `create_server()` → `recover_interrupted_runs()` → `start_intake_catch_up()` (daemon-thread, eerste ronde na 120 s, daarna elk uur).
7. Met een publieke poort: `create_public_gateway(...)` op een daemon-thread (poort 8131).
8. `server.serve_forever()`.

Voor tests en de lokale demo levert `scripts/serve_local_demo.py` `fake_llm` en `fake_jev` aan dezelfde constructor (`RadarApplication(model_transport=…, jev_transport=…)`).

### 2. De dagelijkse keten, stap voor stap

```mermaid
flowchart TD
    T["systemd-timer 06:00<br/>scripts/sync_source_inventory.py"] --> OI
    M["Handmatig: POST /api/research/own-intake"] --> OI
    OI["1. Inname<br/>OwnIntake.run (own_intake.py)<br/>feeds + Jina + scope_engine<br/>geen model"] -->|own_intake_articles| INV
    INV["2. Bronvoorraad<br/>RadarApplication.import_source_inventory<br/>merge_into_inventory + save_source_inventory"] -->|source_records / versions| DI
    CU["Catch-up-thread, elk uur<br/>catch_up_daily_intake"] --> DI
    DI["DailyIntake.run (daily_intake.py)<br/>max 100 per dag, 30 dagen"] --> EX
    EX["3. Signaalkaart<br/>ArticleBatches → SignalCardExtractor<br/>taalmodel, profiel extraction"] -->|signal_card_runs / versions<br/>event_mentions, canonical_events| IH
    IH["4. Inhoud<br/>SignaalInhoud.vul<br/>taalmodel, profiel extraction"] -->|signal_inhoud_runs| TR
    TR["5. Triage<br/>SignalTriage.run<br/>Jev: poort + deelopgaven"] -->|signal_triage_runs| PL
    PL["6. Plaatsing<br/>SignalPlacementService.daily<br/>(ontwikkelingen/plaatsing.py)<br/>Jev; taalmodel zonder Jev"] -->|signal_placements| PAT
    PAT["7. Patronen in de bak<br/>find_patterns → codebook_round<br/>taalmodel + Jev bestaand"] -->|baseline_developments proposed| TX
    TX["8. Teksten<br/>teksten.werk_bij<br/>beschrijving + duiding, taalmodel"] -->|baseline_synthesis_runs| H
    H["Mens: Onder de radar / Ontwikkelingen<br/>valideren, akkoord, verplaatsen"] --> JV
    JV["9. Jev per ontwikkeling<br/>opgaven_jev, beleid_jev, briefing_jev, bakscore<br/>(geen run-rij)"] --> SUM
    SUM["10. Summary<br/>BriefingLab.briefing (briefing_lab.py)<br/>code bouwt invoer, taalmodel schrijft,<br/>code controleert refs"] -->|baseline_synthesis_runs| OUT["Pagina Summary<br/>pdf via window.print"]
```

**Wie start wat.** Er zijn drie triggers. Verwar ze niet.

- **Feeds ophalen** gebeurt alleen door de systemd-timer om 06:00 (`deploy/systemd/biotech-radar-v5a-intake.timer` → `biotech-radar-v5a-source-sync.service` → `scripts/sync_source_inventory.py`) of door een handmatige `POST /api/research/own-intake`. Het script praat met de draaiende server over HTTP: `POST /api/research/own-intake {"then_sync": false}`, pollt de job (tot 3600 s), en doet dan `POST /api/research/source-inventory`.
- **Dagelijkse verwerking** start automatisch aan het eind van iedere `import_source_inventory` (als `RADAR_DAILY_INTAKE_AUTO` aan staat en er een modelclient is).
- **De catch-up-thread** in het serverproces (`start_intake_catch_up`) start elk uur `DailyIntake.run("auto")` als er verse bronnen wachten en de daglimiet ruimte laat. Hij haalt **geen** feeds op. Handmatig: `POST /api/research/daily-intake`.

**Stap 1. Inname — `OwnIntake.run` (`own_intake.py`, 757 regels). Geen model.**
- Bronregister: `source_register.py` leest `kaarten/domeinen/biotech/bronnen.json` (lru_cache). Op main: rss 36 actief, 38 test, 10 gepauzeerd; europepmc 10 test; tweedekamer 1 test; 6 voorstellen gepland.
- Per feed: `_fetch_feed` (30 dagen terug, max 100 items). Fetcher `http_fetch` met SSRF-wacht (`_public_host`). Parsers `parse_rss` (feedparser), `parse_europepmc`, `parse_tweedekamer` (OData).
- Artikelen met ongewijzigde `text_hash` worden overgeslagen. Suffixen `:opnieuw` en `:wacht` dwingen een nieuwe poging.
- RSS gaat door `_rss_step`: eerst tekst via Jina Reader (`content_extraction.ContentExtractor`, budget 500 per run), dan `scope_engine.evaluate_document`.
- Europe PMC en Kamerstukken gaan door `_document_step`: eerst scope, dan pas pdf/docx-tekst (pypdf), budget 40 per run.
- Scope: `scope_engine.py` is een letterlijke kopie van de V3-trefwoordregels in `kaarten/domeinen/biotech/scope.json`. Uitkomst `in_scope`, `needs_enrichment`, `borderline` of `out_of_scope`.
- Opslag: `own_intake_runs`, `own_intake_articles` (`storage_own_intake.py`).

**Stap 2. Bronvoorraad — `RadarApplication.import_source_inventory` (`server.py:239`).**
- `merge_into_inventory` (`own_intake.py:452-540`) ontdubbelt op genormaliseerde URL, en op host + genormaliseerde titel. Het eerdere artikel wint.
- `source_inventory._normalise_row` maakt per artikel een record met de drie hashes, `source_version` en `text_status`.
- `save_source_inventory` (`storage_sources.py:207`, één functie van ~190 regels) schrijft in één transactie: `source_inventory_runs`, `source_scope_observations`, `source_records`, `source_record_versions`, `source_inventory_members`, `source_duplicate_links`, `source_scope_configs`, plus herbeoordelingsmarkeringen.
- Iedere sync is een **volledige momentopname**. De dagelijkse selectie leest altijd de laatste voorraad.

**Stap 3. Signaalkaart — `DailyIntake._extract` → `ArticleBatches.start` → `SignalCardExtractor` (`signal_extraction.py`, 2375 regels, het grootste bestand).**
- `DailyIntake._pending_with_skipped` leest `get_source_stock()`: status `new_source` of `new_version`, in scope, met tekst, max 30 dagen oud. Nieuwe bronnen eerst, dan eerdere mislukkingen. Aantal = limiet min `daily_intake_used(today)`.
- Chunks van `batch_size` (Beheer, standaard 5) gaan als batch naar `ArticleBatches` (tabel `article_batches`).
- `SignalCardExtractor.freeze` bouwt de bevroren invoer: passages (`build_passages`, splitsen op `\n\n`), de actuele prompt uit Beheer, het contract (v1, v2 of v3, gekozen via `extraction_contract_metadata`), het modelprofiel (stap `extraction`, invoer max 32.000 tokens) en een budgetvoorcontrole. Te grote invoer wordt in stukken gesplitst (`p3.1`, `p3.2`, `_execute_chunked`).
- `_execute_frozen` hergebruikt een eerdere geslaagde run met dezelfde vingerafdruk. Anders: rij in `signal_card_runs` (status `running`), aanroep, ruwe respons direct in `signal_card_responses`.
- `_store_response` → `normalise_model_output` controleert exacte passageverwijzingen, `UNKNOWN` met reden en enums. `repair_model_output` doet mechanische reparaties (gelogd in `system_adjustments`).
- `finish_signal_card_run` (`storage_signal_cards.py:129`) doet in één transactie: budget afrekenen, `signal_card_versions`, `event_mentions` en `entity_mentions`, **event-linking** (`_link_event_mentions_cursor` in `storage_entities.py`, regels uit `event_linking.py`) naar `canonical_events`, en `extraction_proposals`.
- `DailyIntake._repair` doet één begrensde herpoging. Twee weigeringen van de provider (HTTP 402/429) in één chunk stoppen de ronde.

**Stap 4. Inhoud — `SignaalInhoud.vul` (`signaal_inhoud.py`).**
- Splitst het artikel in alinea's, haalt webruis weg met regels uit `kaarten/inhoud.yaml`.
- Eén taalmodelaanroep per kaart, met zes threads tegelijk. Profiel: stap `extraction` (`signaal_inhoud.py:199`).
- Opslag: `signal_inhoud_runs`, via `prototype_ai.run_recorded`.

**Stap 5. Triage — `DailyIntake._triage` → `SignalTriage.run` (`signal_triage.py`, 774 regels). Jev.**
- Invoer: de laatste menselijke reviewversie van de kaart, of anders het origineel, plus inhoud (`get_signal_card_for_triage`). `card_state` maakt er een compacte toestand van (max 12.000 tekens bewijs).
- Hergebruik eerst: een identieke geslaagde run wordt hergebruikt. Als alleen regel of drempels veranderden, herberekent `_recompute` de uitkomst uit de opgeslagen kansen, zonder aanroep (`provider_route="herberekend_zonder_aanroep"`).
- **Aanroep 1, de poort** (`poort_vragen`, `signal_triage.py:270`): Choice `soort` (één optie is ruis), één Noul per opgave uit de transitiekaart, Choice `innovatie_type`, Choice `innovatie`, Choice `fase`. De vraagteksten staan in `transitiekaart.yaml` → `toets.triage`.
- `decide`: ontbrekend antwoord → `onvoldoende_informatie`; ruis → `geen_aansluiting_aangetoond`; een opgave ≥0,5 → `haakt_aan`; alle opgaven <0,2 → `geen_aansluiting_aangetoond`; anders `onvoldoende_informatie`. Drempels `DEFAULT_THRESHOLDS`, versie `triage-drempels-v3-voorlopig`.
- **Aanroep 2**, alleen bij `haakt_aan`: één Noul per kandidaat-deelopgave. Resultaat `matched_ids`.
- De daglimiet van 100 geldt voor nieuwe kaarten én voor hertriage van kaarten uit de laatste 30 dagen met een oudere `procedure_version`.
- Opslag: `signal_triage_runs` (in `storage_prototype.py`). Menselijke labels: `signal_triage_labels`, append-only; `triage_state_for_cards` laat de review voor het model gaan.

**Stap 6 en 7. Plaatsing en patronen — `SignalPlacementService.daily` (`ontwikkelingen/plaatsing.py`, 1223 regels).**
- `DailyIntake._place` draait alleen als `placement.transport` (de taalmodelclient) bestaat (`daily_intake.py:393`), ook al kiest Jev.
- `daily()` doet: `check("nieuw")`, dan een herkeuring van de verouderde bak, dan `find_patterns(only_new=True)` (minstens 3 ongeziene baksignalen).
- Invoer per verzoek: `_relevant_rows()` = `store.all_signal_feed_rows()` + `triage_state_for_cards()`; alleen `haakt_aan`.
- `check` neemt een pool (nieuw: zonder plaatsing; bak: `BAK`/`WEES`), nieuwste eerst, max 80. `route_van(poort)` kiest per signaal een route uit `transitiekaart.toets.plaatsing.route_per_soort`:
  - **toestand**: één Jev-Choice voor de knelpuntsoort (`JevPlacement.toestand`). Signaal blijft in de bak, met `knelpuntsoort` boven 0,5.
  - **kiezen met Jev** (`_kies_jev`): eerst filtert `innovatie.kandidaten` de doelen op hoofdinnovatie. Aanroep 1 is een Choice over ontwikkelingen. Bij een keuze volgt aanroep 2: Noul per anker, grens-Noul, passage-Choice, rol-Choice, en knelpunt-Choice. `plaatsing_jev.decide` past drempels toe (anker 0,6, grens 0,6, knelpunt 0,5).
  - **kiezen zonder Jev** (`_kies_taalmodel`): taalmodel in batches van 8. `normalise_placements` zet `past` terug naar `onvoldoende_info` als de passage niet letterlijk (≥12 tekens) in de tekst staat, of zekerheid <0,6.
- `save_placements(only_if_current=expected)` is een optimistische lock: een signaal dat tijdens de run veranderde, slaat de code **stil** over.
- **Codeboekronde** (`codebook_round`, `plaatsing.py:906`): `definitie.discover` (taalmodel, procedure `development-codebook-discovery-v1`, eventueel in stukken + merge), `innovatie.gemengd` (code), `_toets_bestaand` (één Jev-aanroep per definitie, `bestaand_jev.py`, `kans_nieuw < 0,5` → bekend), plaatsing onder tijdelijke doelen `nieuw:1..n`, drempelcheck (`candidate_block_reason`), dan `store.save_baseline(status="proposed", origin="ai_pattern")`. Drie aanroepers: bak-patroon (drempel 2 signalen uit 2 bronnen), baseline-voorstel `FollowedDevelopments.propose` (4 uit 2), en groepsvoorstel `SignalGroups.vraag_voorstel`.

**Stap 8. Teksten — `teksten.werk_bij` (`ontwikkelingen/teksten.py`). Taalmodel.**
- Beschrijving (`beschrijving.schrijf_beschrijving`, gestuurd door `kaarten/beschrijving.yaml`): als er minstens 2 akkoord-signalen zijn, de procedure oud is, of 5+ nieuwe akkoord-signalen.
- Duiding (`duiding_tekst.schrijf_duiding`): als een bronveld nieuwer is dan de opgeslagen `voeding`. Invoerblokken komen uit `briefing_lab.duiding_invoer` (geïnjecteerd).
- Zinnen zonder bekende ref worden weggegooid. Menselijke tekst (`herkomst mens`) wordt nooit overschreven.
- Opslag: `baseline_synthesis_runs` (naam van een oudere route).

`DailyIntake.run` sluit af met `finish_daily_intake_run`, status `succeeded`, `partial`, `budget_stop`, `nothing_new` of `limit_reached`.

### 3. De menselijke schermen

`index.html` heeft 10 `data-route`-secties. `pages.PAGE_ROOTS` kent 6 paginawortels (`beleid`, `signalen`, `ontwikkelingen`, `summary`, `data`, `beheer`); de rest zijn subpaden. Routering in de browser: `radar.js` `routePath`/`parsePath`/`setRoute` (History API).

| Scherm | JS | Belangrijkste routes | Backend |
|---|---|---|---|
| Start | `start.js` | diverse GET's | overzichten |
| Signalen (feed + kaartlade) | `radar.js` | `GET /api/research/signal-feed`, signaalkaart, triage-labels | `storage_signal_feed.signal_feed` (leest triage, `ontdubbelen`, `regio`), `inhoud_op_kaart`, `feitenblad` |
| Onder de radar, strook 1 (kandidaten) | `followed.js` | `/api/research/followed-developments*` (`propose`, `validate`, `edit`, `retire`) | `FollowedDevelopments` |
| Onder de radar, strook 2 en 3 (bak, groepen, vensters) | `placement.js` | `/api/research/placements*` (`check`, `decisions`, `same-event`), `/groepen*`, `/onder-radar/*` | `SignalPlacementService`, `SignalGroups`, `OnderRadar` |
| Ontwikkelingen (kaart + dossier, "Zet het door?") | `kaart.js` + `followed.js` | `GET /api/research/followed-developments`, `bepaal-opgaven`, `bepaal-beleid`, `bereid-briefing`, `{id}/bakscore`, `teksten` | `FollowedDevelopments.overview` + `dossier.dossier` |
| Beleid | `beleid.js` | `/api/research/beleid*`, `deel-in` | `Beleid` (`beleid.py`), tabel `beleid_indeling` |
| Summary | `briefing.html` + `briefing.js` (in iframe) | `/api/research/briefing-lab/*` | `BriefingLab` |
| Database (bronnen, artikelen, bedrijven, intake, triagepaneel) | `prototype_pages.js` | `source-overview`, `source-articles`, `intake/*`, `signal-triage/*` | store direct, `storage_intake`, `storage_companies` |
| Beheer (prompts, profielen, instellingen, AI-overzicht) | `radar.js` | `/api/admin/*` | `storage_admin`, `RadarApplication.admin_overview`, `tester_ai_overview` |
| Transitieradar-demo | `transitie_demo.js` | `/api/transitiekaart` | `kaart_context.kaartweergave`; deels nagebootst |

**Menselijke besluiten op Onder de radar** (`POST /api/research/placements/decisions` → `decide_many` → `_decision`). Alles of niets, max 200 items. Iedere actie is een nieuwe plaatsingsversie met `origin="mens"`: `akkoord`, `verplaats` (direct akkoord onder een ander doel), `weghalen` (naar bak), `niet_relevant`, `terug_naar_bak`. Een verouderd `placement_id` geeft "Ververs de pagina". Eén besluit geldt voor de hele groep gerelateerde signalen, maar die vermenigvuldiging gebeurt **in de browser** (`placement.js` `withMembers`).

**Ontwikkelingen valideren** (`ontwikkeling.py`). Statusovergangen gaan door `store.decide_baseline` → `levensloop.mag_overgaan`.
- `validate`: alleen voor `proposed` met origin `ai_baseline` of `ai_pattern`. Daarna `placements.akkoord_bij_volgen` (akkoord alleen voor signalen met dezelfde hoofdinnovatie) en Jev voor de opgaven.
- `edit`: whitelist van velden. Iedere bewerking is een nieuwe versie.
- `retire`: proposed → rejected, accepted → retired; signalen terug naar de bak.
- `voeg_samen`: signalen naar een bestaande ontwikkeling, voorstel afgewezen.

**Ontwikkelingsweergave** (`FollowedDevelopments.overview`, 150 regels). Bij iedere GET opnieuw berekend, zonder modelaanroep: signaalpunten, kern (mens, anders voorstel uit de meest voorkomende triage-deelopgave), fase per opgave (mens, anders meerderheid van de triage-fasestemmen in `fase_voorstel`), pad, richting (`richting.py` telt `event_mentions.direction`), feiten, drempelcheck en geschiedenis. Voor gevolgde ontwikkelingen ook `dossier.dossier()`: zes "haakjes" (richting, fase-stap, tempo, realisatie, bewijspunten, laatste signaal) en `oordeel()` uit `kaarten/ontwikkelkaart.yaml` `beweging.regels` (remt / staat_stil / zet_door / onbekend / gemengd). Puur code.

**Summary** (`briefing_lab.py`, 1421 regels; ondanks de naam de productie-summary).
1. `GET /api/research/briefing-lab/briefing` geeft paginateksten en de laatste 20 runs.
2. `GET /briefing-lab/overzicht` → `_stand()`: leest `followed.overview()`, `_relevant_rows()`, relaties, en stelt via `briefing_keuze.kies_overzicht` een keuze voor (5 bekend + 5 voorgesteld). Geen model.
3. `POST /briefing-lab/briefing` bouwt het plan **synchroon** in het verzoek (validatie, `bouw_briefing`, `build_frozen` met procedure `briefing-lab-briefing-v2`, tokencheck). Fouten → HTTP 400. Dan `start_job("briefing-lab-briefing", maak)`.
4. `maak()`: `followed.bereid_voor(ids)` (Jev voor opgaven, beleid, briefing waar `toets_nodig`), `briefing_beleid.toets` (één Jev-aanroep over regelgevende kandidaten, drempel 0,7, max 5), eventueel plan opnieuw bouwen, dan één taalmodelaanroep.
5. Code controleert (`_sectie`, `_items`, `_met_bron`): alleen bekende refs (O1-3, R2-1, B1, kaartsleutels) blijven. Een zin zonder ref valt weg, behalve in secties met `bron_verplicht: false`. Weggelaten zinnen blijven zichtbaar onder `weggelaten`. Minstens één zin met bron, anders INVALID.
6. Code voegt het `overzicht` toe (basis letterlijk uit de ontwikkelkaart, duiding letterlijk uit de opgeslagen versie, `niet_gezien`).
7. PDF = `window.print()` met CSS `@page`. Markdown wordt uit de DOM opgebouwd. Er is geen export op de server.

Er is **geen Jev-controle** van de geschreven summary of duiding. Alleen code controleert refs en lengtes.

### 4. De kaartenlaag

`kaarten/kaartenset.yaml` heeft twee groepen:

- `kaarten:` transitiekaart, lenzen (biotech), knelpuntenkaart, instrumentenkaart, instrumentindex, beleidsankers, scopevragen, briefing, beschrijving, ontwikkelkaart, regio, inhoud, ontdubbelen, graph_lab.
- `instellingen:` bronnen (`bronnen.json`), modelprofielen, scope (`scope.json`).

Domeinspecifiek staat onder `kaarten/domeinen/biotech/`; een sjabloon voor een nieuw domein onder `kaarten/domeinen/_sjabloon/`.

Code leest de kaarten langs twee wegen:

- **Weg A, gecontroleerde set.** `kaart_context.huidige_kaartenset()` → `kaartenset.load_kaartenset()` → `controleer()` (kruisverwijzingen: lens↔opgaven, instrumentindex↔instrumentenkaart, beleidsankers, scopevragen, ontwikkelkaart, beleidspagina). Gecachet op de mtimes van alle yaml-bestanden, dus laadt live opnieuw. `kaartweergave()` levert `/api/transitiekaart`. Projecties: `opgavecatalogus`, `triage_catalogus`, `innovaties`, `toetsvragen(ks, stap)`.
- **Weg B, losse bestanden.** `yaml.safe_load(pad("x").read_text())` voor `briefing`, `beschrijving`, `inhoud`, `regio`, `ontdubbelen`, `graph_lab`, `modelprofielen`. Niet gecontroleerd door `controleer()`. Sommige per aanroep (`briefing_lab.opdracht()`, `graph_lab`), andere bij import.
- **Weg C, tweede weergave.** `ontwikkelingen/kern.py: kaart()` (lru_cache) is een platte dict-projectie van de transitiekaart. De meeste Jev-modules in `ontwikkelingen/` lezen deze, niet `Kaartenset`.

`transitiekaart.yaml` sectie `toets:` (regels ~1299-1558) bevat de Jev-vragen per stap: `vingerafdruk`, `ontwikkeling`, `duiding`, `bord_briefing`, `triage`, `plaatsing`, `bestaand`, `opgaven`, `bakscore`, `beleid`, `briefing`. `bord_briefing` wordt alleen in `transitie_demo.js` gelezen.

Versies zijn handgeschreven strings (`kaartversie: 4.4-concept` in `transitiekaart.yaml:22`). Er is geen inhoudshash. Een kaart wijzigen zonder de versie op te hogen, laat Jev-stappen niet opnieuw vragen.

Controles: `scripts/check_transitiekaart.py`, `scripts/check_contextkaarten.py`, `tests/test_kaartenset.py`, en `test_domeingrens.py` (alleen `kaartenset.py` mag paden naar `kaarten/` bouwen).

### 5. De AI-laag

**Clients.**
- `OpenRouterTransport` (`openrouter_transport.py`, 774 regels): chat completions. Provider vastgezet op DeepInfra via het profiel (`provider_slug`). Bouwt de systeemprompt (preambule + `WRITING_RULES` + vaste instructies + taak + schema). Bij 429: herhaalt met backoff (5-60 s, Retry-After max 60 s), daarna één fallback naar een andere provider onder een prijsplafond. `finish_reason=length` → `output_truncated`.
- `OpenRouterJevTransport` (`development_routing.py:192-247`): `POST https://openrouter.ai/api/alpha/decisions`. **Geen** 429-herhaling, **geen** fallback.
- `prototype_ai.py` (145 regels): de gedeelde kern voor iedere stap behalve extractie: `resolve_profile`, `build_frozen`, `budgeted_call` (reserveren → sturen → afrekenen), `call_model`, `run_recorded`.
- `ontwikkelingen/jev.py: vraag_jev`: generieke Jev-aanroep, schrijft **geen** run-rij.
- `model_execution.SharedModelExecution`: alleen voor extractie (tokenschatting bytes/4, reservering).
- `model_budget.py`: de enige SQL op `extraction_budget_register`. Neemt een open cursor, zodat budget en staprij in één transactie gaan.
- `model_profiles.py` + `storage_admin.py`: versieerbare profielen per stap (`extraction`, `development`, `development_routing`, `context`). Beheer kiest presets uit `kaarten/modelprofielen.yaml`.

**Alle AI-stappen.**

| # | Stap | Module | Jev / taalmodel | Trigger | Vastgelegd in |
|---|---|---|---|---|---|
| 1 | Scope-oordeel bij inname (schaduw, verandert niets) | `source_scope_jev.py` | Jev | knop `POST /api/research/intake/jev-batch` of `.../scope` | `source_scope_jev_runs` |
| 2 | Artikel → signaalkaart | `signal_extraction.py` | taalmodel, profiel `extraction` | dagelijks; `/signal-card-runs`; `/article-batches` | `signal_card_runs`, `signal_card_attempts`, `signal_card_responses` |
| 3 | Inhoud van een signaal | `signaal_inhoud.py` | taalmodel, profiel `extraction` | dagelijks na extractie; `/signaal-inhoud/batch` | `signal_inhoud_runs` |
| 4 | Triage: poort, dan deelopgaven | `signal_triage.py` | Jev | dagelijks; `/signals/{id}/triage`; `/signal-triage/batch` | `signal_triage_runs` (herberekening zonder aanroep mogelijk) |
| 5a | Plaatsing, route toestand | `ontwikkelingen/plaatsing_jev.py` | Jev | dagelijks; `/placements/check` | `signal_placement_runs` |
| 5b | Plaatsing, route kiezen | `plaatsing_jev.py` (`_kies_jev`); fallback `plaatsing._kies_taalmodel` | Jev; taalmodel zonder Jev | idem | `signal_placement_runs` |
| 6 | Codeboek: discover, merge, define | `ontwikkelingen/definitie.py` via `codebook_round` | taalmodel | dagelijks (`find_patterns`); `/define-missing`; `/groepen/{id}/vraag-voorstel`; `propose` | `signal_placement_runs` |
| 7 | Nieuwe kandidaat tegen bestaande ontwikkelingen | `ontwikkelingen/bestaand_jev.py` | Jev | binnen `codebook_round` | `signal_placement_runs` |
| 8 | Opgaven van een ontwikkeling | `ontwikkelingen/opgaven_jev.py` | Jev | na validatie; `/bepaal-opgaven`; summary `maak` | alleen samenvatting in baselineversie |
| 9 | Beleid per kernpunt | `ontwikkelingen/beleid_jev.py` | Jev | `/bepaal-beleid`; summary `maak` | baselineversie |
| 10 | Briefingvragen V1-V3, nieuw, kant, doelen | `ontwikkelingen/briefing_jev.py` | Jev | `/bereid-briefing`; summary `maak` | baselineversie |
| 11 | Bakscore | `ontwikkelingen/bakscore.py` | Jev | knop `/{id}/bakscore` | baselineversie |
| 12 | Beschrijving | `ontwikkelingen/beschrijving.py` | taalmodel, profiel `context` | dagelijks `teksten`; na validatie; `/beschrijf`; `/teksten` | `baseline_synthesis_runs` |
| 13 | Duiding | `ontwikkelingen/duiding_tekst.py` | taalmodel, profiel `context` | na beschrijving, of als een Jev-veld nieuwer is | `baseline_synthesis_runs` |
| 14 | Baseline-synthese (oude route) | `ontwikkelingen/baseline.py` | taalmodel | `/baselines/synthesis` | `baseline_synthesis_runs` |
| 15 | Beleidspagina: kernpunt → knelpunt | `beleid.py: deel_in` | Jev | knop `/api/research/beleid/deel-in` | versie in `beleid_indeling` |
| 16 | Summary: beleid in de periode | `briefing_beleid.toets` | Jev | binnen summary `maak` | in `frozen.opdracht.beleid` van de summary-run |
| 17 | Summary-tekst | `BriefingLab.briefing` | taalmodel, profiel `context` | knop "Maak summary" | `baseline_synthesis_runs`, procedure `briefing-lab-briefing-v2` |
| 18 | Kaart per ontwikkeling (overzicht/verdieping) | `BriefingLab.schrijf` | taalmodel | `POST /briefing-lab/{id}/schrijf` | `baseline_synthesis_runs`, procedure `briefing-lab-v1` |

### 6. Lagen en afhankelijkheden

```mermaid
flowchart TB
    subgraph FE["Frontend (src/radar_app/*.js, index.html, briefing.html)"]
        RJS["radar.js (globale scope)"] --- PJS["followed.js · placement.js · kaart.js · beleid.js · briefing.js · prototype_pages.js · ..."]
        PA["public_access.js<br/>(vervangt window.fetch op publieke site)"]
    end
    subgraph HTTP["HTTP-laag"]
        SRV["server.py<br/>RadarApplication + RadarRequestHandler"]
        RT["server_routes.register_routes<br/>http_routes.Router"]
        GW["public_gateway.py :8131"]
    end
    subgraph DIENST["Diensten"]
        DI["daily_intake · own_intake · signal_extraction<br/>signaal_inhoud · signal_triage · source_scope_jev<br/>briefing_lab · briefing_* · beleid · graph_lab"]
        PAI["prototype_ai · model_budget · model_profiles"]
    end
    subgraph KERN["Kern: ontwikkelingen/"]
        K["plaatsing · ontwikkeling · definitie · dossier<br/>groepen · vensters · *_jev · kern.kaart()"]
    end
    subgraph OPS["Opslag"]
        RS["storage.ResearchStore (21 mixins)<br/>storage_*.py"]
    end
    PG[("PostgreSQL 16<br/>schema.sql, 95 tabellen")]
    SQ[("SQLite: gateway-ledger<br/>+ publiek budget")]
    subgraph KA["Kaarten"]
        KS["kaartenset.py · kaart_context.py<br/>kaarten/*.yaml"]
    end
    subgraph MC["Modelclients"]
        OR["OpenRouterTransport → DeepInfra"]
        JV["OpenRouterJevTransport → Jev"]
    end

    FE -->|"/api/* JSON"| SRV
    PA -->|"Cloudflare Function → Funnel"| GW
    GW -->|"doorsturen :8130"| SRV
    GW --> SQ
    SRV --> RT
    RT -->|"app.dienst.x()"| DIENST
    RT -->|"app.followed / placements"| KERN
    RT -->|"69× store().x() direct"| RS
    DIENST --> KERN
    KERN -->|"34 imports"| DIENST
    DIENST -->|"store: Any, injectie"| RS
    KERN -->|"store: Any, injectie"| RS
    RS -.->|"terug: 45 imports opslag→dienst"| DIENST
    RS -.->|"terug: opslag→kern<br/>storage_prototype, storage_groepen"| KERN
    RS --> PG
    DIENST --> KA
    KERN --> KA
    DIENST -->|"geïnjecteerde callables"| MC
    KERN -->|"geïnjecteerde callables"| MC
```

Wat de meting zegt over het verkeer tussen lagen (aantal imports): `opslag→dienst` 45, `kern→dienst` 34, `http→dienst` 27, `dienst→kern` 23, `dienst→kaarten` 23, `kern→kaarten` 11, `http→kern` 8, `dienst→opslag` 8, `opslag→kern` 4, `kern→opslag` 3, `http→opslag` 3. Er zijn geen importkringen op topniveau; 9 late imports houden latente kringen open.

Wat goed is:
- Geen enkele module importeert `server`, `server_routes` of `http_routes`.
- Diensten en kern importeren uit opslag vooral de fouttypen uit `storage_core`. De store komt binnen via de constructor.
- `tests/test_kern_grens.py` verbiedt `ontwikkelingen/` om `storage*`, `server*` en oude routes te importeren.

Wat scheef is:
- **Opslag importeert domein.** `storage_prototype` importeert `ontwikkelingen.baseline`, `levensloop`, `plaatsing` en `signal_triage`. `storage_groepen` importeert `ontwikkelingen.groepen`. `storage_signal_feed` importeert `signal_triage`, `ontdubbelen`, `regio`. `storage_admin` en `storage_definitions` importeren `signal_extraction`. In totaal 49 zulke schendingen (meting). Daardoor zitten domeinregels in de opslag (triage-uitkomsttabellen, `mag_overgaan`, groepsstatussen). `test_kern_grens` bewaakt deze richting niet.
- **Routes slaan de diensten over.** 69 handlers roepen `store().methode()` direct aan.
- **`model_budget.py`** is de enige module buiten opslag die SQL uitvoert.

### 7. Opslag en schema

- `ResearchStore` (`storage.py:72`) is één klasse uit **21 mixins** (geteld in de code). De mixins delen `self._connect()` en `self._writer_lock` impliciet en roepen elkaars methoden aan, in `storage_intake.py` via `hasattr`.
- **Geen connection pool.** `_connect()` opent per aanroep een nieuwe `psycopg.connect(..., connect_timeout=5)`, behalve binnen een actieve `processing_lock()` op dezelfde thread.
- **Alle schrijfacties in het proces zijn geserialiseerd** via een class-level `RLock` (`_writer_lock`, 54 plekken).
- `processing_lock()` neemt een Postgres advisory lock (`724106, 1`): één verwerkingsrun per database, ook over processen heen.
- `JobStoreMixin` schrijft bewust buiten de lock, met autocommit, zodat de heartbeat nooit blokkeert. Een job is na 120 s zonder heartbeat verlopen.
- **Schema.** `src/radar_app/schema.sql` (1452 regels): 95 `CREATE TABLE IF NOT EXISTS`, 47 `ALTER TABLE`, ongeveer 147 CHECK-constraints, 131 JSONB-kolommen. "Migraties" zijn idempotente DDL achteraan het bestand, plus markers in `radar_schema_migrations` (0001 t/m 0042). Er zitten ook data-updates in (bijvoorbeeld 0040 herschrijft `baseline_development_versions.content`).
- **Tabellen per keten-stap.**

| Stap | Tabellen |
|---|---|
| Inname | `own_intake_runs`, `own_intake_articles` |
| Bronvoorraad | `source_inventory_runs`, `source_records`, `source_record_versions`, `source_inventory_members`, `source_duplicate_links`, `source_scope_observations`, `source_scope_configs` |
| Dagjournaal | tabellen in `storage_daily_intake.py` |
| Extractie | `article_batches`, `signal_card_runs`, `signal_card_attempts`, `signal_card_responses`, `signal_card_versions`, `extraction_proposals` |
| Entiteiten en events | `event_mentions`, `entity_mentions`, `entity_identity_link_versions`, `canonical_events`, `canonical_event_membership_versions`, `event_link_proposals`, `event_linking_runs`, `event_corrections`, `event_reassessment_marks` |
| Review | `review_records` (met `expected_revision`, conflict → 409) en verwante tabellen in `storage_review.py` |
| Inhoud, triage | `signal_inhoud_runs`, `signal_triage_runs`, `signal_triage_labels`, `source_scope_jev_runs` |
| Plaatsing, ontwikkelingen | `signal_placements`, `signal_placement_runs`, `baseline_developments`, `baseline_development_versions`, `baseline_synthesis_runs`, `signal_groups`, `radar_oordelen`, `beleid_indeling` |
| Beheer, budget, jobs | `admin_*`, `extraction_budget_register`, `background_jobs` |

- **Tabellen zonder lezer in de code** (grep, kandidaatlijst): onder meer `radar_schema_migrations`, `briefing_editions`, `briefing_summary_runs`, `development_cycles`, `development_responses`, `benchmark_trials`, `duiding_settings`, `chain_trial_runs`, `full_corpus_runs`. Alleen `storage_backup.py` noemt ze.
- **Back-up**: JSON-momentopname via de CLI `scripts/radar_storage.py` naar `RADAR_BACKUP_DIR`. Geen route.

### 8. HTTP-laag en routes

- `RadarRequestHandler` (in `create_server()`, `server.py:546-657`) is een stdlib-handler op `ThreadingHTTPServer`. Hij controleert de Origin (4 toegestane origins; een verzoek **zonder** Origin wordt vertrouwd), optioneel de HS256-proxyhandtekening, en leest JSON (max 1 MB).
- `error_response()` (`server.py:108`) vertaalt fouten: 409 budget/conflict/bezig, 400 validatie en `ValueError`, 503 StepError/StorageError, 502 onzekere transportuitkomst, anders 500 met incident-id (die wordt gelogd).
- `http_routes.Router`: first-match, patronen `{name}` en `{name*}`.
- `server_routes.register_routes` (`server_routes.py:76-772`) is één functie van 697 regels. Ze registreert 139 routes (73 GET, 66 POST). De GET's bevatten 17 statische bestanden, en de registratie van `/` breidt uit naar 13 paginapatronen. In totaal houdt de router zo ongeveer 151 patronen vast, waarvan 122 `/api/`-routes (56 GET, 66 POST). De meting `"routes": 73` in `metrics.json` telt alleen de GET-registraties.
- Payloadvorm wordt per handler inline gecontroleerd (`if set(payload) - {...}: raise ValueError`).
- Geen access log: beide servers zetten `log_message` stil. Slechts 4 modules maken een logger (`server`, `public_gateway`, `context_research`, `signal_extraction`). Er zijn 152 brede `except Exception` (meting); in opslag gooien ze meestal opnieuw als `StorageError`.

### 9. De publieke route (Cloudflare → gateway)

```
Browser op biotechradar.pages.dev
  → public_access.js (vervangt window.fetch)
  → Cloudflare Pages Function functions/api/[[path]].js
      blokkeert /api/admin* (401), tekent met HS256-JWT van 60 s
  → Tailscale Funnel /api
  → public_gateway.py op 127.0.0.1:8131
      allowlist (19 GET-, 10 POST-patronen), handtekeningcheck, limieten
      GET: synchroon doorsturen (15 s)
      POST: rij in SQLite-ledger, thread stuurt door (600 s), antwoord 202 {public_job_id}
  → 127.0.0.1:8130 met X-Radar-Public-Request: <secret>
      zet contextvar PUBLIC_REQUEST → PublicModelBudget rekent tegen publiek €5-plafond
```

- Limieten: modelroutes 2 tegelijk en 30 per uur; menselijke routes (`HUMAN_ROUTES`) 8 tegelijk en 300 per uur; GET max 16 tegelijk.
- Idempotentie: `X-Radar-Request-Id` (UUID) plus HMAC van pad en body. Na een herstart worden lopende jobs "onzeker" en nooit opnieuw afgespeeld.
- De browser pollt `/api/public-jobs/{id}`; `sessionStorage` bewaart een lopende job over een herlaad heen.
- De private UI zit op Tailscale Serve poort 10000 → 8130. Op de private listener staat `RADAR_REQUIRE_PROXY_SIGNATURE=false`.

### 10. Uitrol

- systemd-timer elke 60 s → `scripts/deploy_main.sh`: flock → weigert bij een vuile checkout → `git fetch` → bij een nieuwere `origin/main` `git switch --detach` → `pip install` alleen als `requirements-new-pipeline.txt` veranderde → `compileall` → **alleen 2 testmodules** (`tests.test_public_model_budget`, `tests.test_public_gateway`) → `systemctl --user restart` → healthpoll `/api/health` (15 × 1 s) → bij falen terug naar de vorige SHA.
- De herstart voert `schema.sql` opnieuw uit. DDL en data-migraties gaan dus mee met iedere merge.
- De Cloudflare-frontend wordt **met de hand** gepubliceerd: workflow `pages.yml` (workflow_dispatch) → deploy hook → `scripts/build_pages.mjs` → `public-site/` (gegenereerde kopie in de repo). De workflow wacht tot `/release.json` en `/api/public-info` dezelfde SHA melden.
- CI: `lint.yml` op iedere PR (`check_all.sh --snel`). `unittests.yml` en `e2e.yml` alleen met label `tests`, 's nachts op werkdagen, of met de hand.
- Lokaal: Python 3.11, PostgreSQL 16-binaries in `/usr/lib/postgresql/*/bin`, dan `pip install -r requirements-new-pipeline.txt` en `tests/e2e/start_lokaal.sh` (nepmodellen op 8130). Unittests: `scripts/run_unit_tests.sh` (wegwerp-PostgreSQL op 55433). Geen Docker, geen Makefile.

---

## Waar staat wat

Legenda: **[H]** hoofdroute, door schermen of de dagelijkse job uitgevoerd. **[D]** hoofdroute, maar alleen door de dagelijkse job; de schermtests raken het nauwelijks (lage coverage betekent hier niet "dood"). **[R]** restant van een oudere route; schermen voeren het niet uit. Coverage-percentages komen uit de meting onder de schermtests met nepmodellen.

Mensen-eigenaar per module: er is geen CODEOWNERS. Per module is de eigenaar `UNKNOWN`. Hieronder staat per bestand de eigenaar in de code: welke dienst of klasse het bezit.

**Start en configuratie**
- `scripts/start_radar.py` [H]: productiestart, bouwt modelclients en gateway.
- `scripts/serve_local_demo.py` [H]: lokale demo en e2e met `fake_llm`/`fake_jev`.
- `src/radar_app/configuration.py` [H]: `RadarConfig` uit env.
- `deploy/systemd/*` [H]: service, intake-timer 06:00, deploy-timer.
- `scripts/deploy_main.sh` [H]: uitrol.
- `scripts/sync_source_inventory.py` [D]: dagelijks ophalen + voorraad.

**HTTP**
- `server.py` [H]: `RadarApplication` (compositiewortel, jobs, catch-up, ook `admin_overview` en `tester_ai_overview`), `RadarRequestHandler`, `error_response`. 58% gedekt.
- `server_routes.py` [H]: alle routes in één functie.
- `http_routes.py` [H]: router.
- `pages.py` [H]: `PAGE_ROOTS`.
- `public_gateway.py` [H, alleen publiek]: tweede server op 8131. 0% onder de schermtests (die draaien zonder gateway); wel unittests.
- `functions/api/[[path]].js` [H, publiek]: Cloudflare Function.

**Inname tot triage**
- `own_intake.py` [D]: `OwnIntake`, feeds, parsers, dedup. 23%.
- `source_register.py` [H]: bronregister.
- `scope_engine.py` [D]: V3-trefwoordscope.
- `content_extraction.py`, `content_cleaning.py`, `text_quality.py` [D]: tekst ophalen, opschonen, beoordelen.
- `source_inventory.py` [D]: `_normalise_row`. 0% onder schermtests.
- `daily_intake.py` [D]: `DailyIntake`, de dagketen. 39%.
- `article_batches.py` [D]: batches. 11%.
- `signal_extraction.py` [D]: `SignalCardExtractor`. 11%.
- `event_linking.py` [D]: regels voor canonieke events. 17%.
- `signaal_inhoud.py` [D]: `SignaalInhoud`. 30%.
- `inhoud_op_kaart.py`, `feitenblad.py` [H]: inhoud over de kaart leggen, feitenblad.
- `signal_triage.py` [H]: `SignalTriage`; ook `jev_cost`, `Poort`, `_probability`, die andere modules importeren. 83%.
- `source_scope_jev.py` [H, schaduw]: Jev-scope, alleen op knop.
- `kaart_context.py`, `kaartenset.py` [H]: kaarten laden en controleren.
- `regio.py`, `ontdubbelen.py` [H]: regio en weergavegroepering in feed en summary.

**Kern: `src/radar_app/ontwikkelingen/`** (29 modules + `__init__`, 6082 regels; meeste 83-100% gedekt)
- `plaatsing.py` [H]: `SignalPlacementService`, `signaal_plek`, `codebook_round`.
- `plaatsing_jev.py` [H]: Jev-plaatsing en `decide`.
- `definitie.py` [H]: codeboek.
- `bestaand_jev.py`, `opgaven_jev.py`, `beleid_jev.py`, `briefing_jev.py`, `bakscore.py` [H]: Jev-stappen per ontwikkeling.
- `ontwikkeling.py` [H]: `FollowedDevelopments` (overzicht, valideren, bewerken, stoppen, samenvoegen, Jev aansturen).
- `kern.py` [H]: `kaart()`, kern/pad/opgaven-logica; de hub van het pakket.
- `dossier.py` [H]: "Zet het door?".
- `groepen.py`, `vensters.py` [H]: strook 3 (`SignalGroups`, `OnderRadar`).
- `beschrijving.py`, `duiding_tekst.py`, `teksten.py` [H]: teksten.
- `innovatie.py`, `levensloop.py`, `herkomst.py`, `fase_voorstel.py`, `richting.py`, `feiten.py`, `nieuw.py`, `haakjes.py`, `vragen.py`, `jev.py` [H]: helpers.
- `baseline.py` [H + R]: gedeelde helpers (`requirement_check`, `card_summary`) plus de oude synthese (`BaselineService.synthesize`, `seed_demo`, `create_manual`).
- `poorten.py` [R]: Protocol-documentatie; niemand importeert het.

**Summary, beleid, graph**
- `briefing_lab.py` [H]: `BriefingLab` (Summary). 87%.
- `briefing_keuze.py`, `briefing_beleid.py`, `briefing_bijlage.py`, `bronfragmenten.py` [H]: keuze, beleid in de periode, bijlage, bronfragmenten.
- `beleid.py` [H]: Beleidspagina.
- `graph_lab.py`, `graph_nieuwkomers.py` [H, proefpagina]: alleen-lezen graafpagina's. 24-28%.

**AI-infrastructuur**
- `openrouter_transport.py` [D]: taalmodelclient (20% onder schermtests, want die gebruiken nepmodellen).
- `development_routing.py` [H voor `OpenRouterJevTransport`, R voor de rest]: de Jev-client; de routinghelpers worden alleen door tests gebruikt.
- `prototype_ai.py` [H]: gedeelde, begrensde modelaanroep.
- `model_budget.py`, `model_execution.py`, `model_profiles.py`, `model_presets.py`, `public_model_budget.py`, `writing_rules.py`, `transport_errors.py` [H].

**Opslag**
- `storage.py` [H]: façade, verbinding, locks, `initialize()`.
- `storage_core.py` [H]: fouttypen; overal veilig te importeren.
- `schema.sql` [H]: het hele schema.
- `storage_sources.py`, `storage_own_intake.py`, `storage_daily_intake.py`, `storage_batches.py`, `storage_signal_cards.py` [D].
- `storage_entities.py` [D + H]: entiteiten en canonieke events (ook "zelfde gebeurtenis" vanuit Onder de radar).
- `storage_prototype.py` [H]: triage-runs/labels, **ontwikkelingen (baselines)**, AI-run-tabellen.
- `storage_placements.py`, `storage_groepen.py`, `storage_oordelen.py`, `storage_beleid.py`, `storage_signal_feed.py`, `storage_intake.py`, `storage_companies.py`, `storage_admin.py`, `storage_jobs.py` [H].
- `storage_review.py`, `review_versions.py` [H]: versieerbare menselijke review van kaarten. 19% gedekt.
- `storage_backup.py` [H, CLI]: back-up en restore.
- `storage_developments.py` [R + H]: oude kandidaatroute (`/api/research/developments`, `development-overview`); deels nog bereikbaar.
- `storage_context.py`, `context_management.py` [R, nog zichtbaar in Beheer]: oude contextbibliotheek.

**Restanten van oudere routes** (0-19% onder schermtests, geen route die er een modelaanroep mee start)
- `development_forming.py` (1489 regels, 0%), `development_comparison.py` (0%), `development_review.py`, `transition_research.py` (14%), `context_research.py` (19%), `cross_sections.py` (12%).
- `context_cards.py` (0% onder schermtests): validator voor `contextkaart-v1`; wel gebruikt door `scripts/check_contextkaarten.py` en `storage_backup`.
- Deze modules blijven geïmporteerd door opslag (schema's, validatie van opgeslagen reviews), en `openrouter_transport` houdt speciale gevallen voor hun schema's.

**Frontend** (`src/radar_app/`)
- `index.html` [H]: shell, ~1480 regels inline CSS, laadt 11 scripts in vaste volgorde.
- `radar.js` [H]: shell, router, gedeelde globals (`api`, `escapeHtml`, `setRoute`), Signalen, kaartlade, Beheer.
- `followed.js`, `kaart.js`, `placement.js` [H]: Ontwikkelingen en Onder de radar.
- `briefing.html`, `briefing.js` [H]: Summary.
- `beleid.js`, `start.js`, `guide.js`, `taak.js` [H].
- `prototype_pages.js` [H]: Database/Bronnen (naam misleidt).
- `public_access.js` [H, publiek]: fetch-wrapper.
- `transitie_demo.js` [H, demo]: Transitieradar; deels nagebootst.
- `graph_lab.js`, `graph_lab.html` [H, proef].
- `public_signals.html`, `access-denied.json` [R]: door geen route geserveerd.
- `index.html` in de repo-root [R]: verouderde meta-refresh, niet de app.
- `public-site/` [H, gegenereerd]: kopie voor Cloudflare, niet met de hand bewerken.

**Kaarten**
- `kaarten/kaartenset.yaml`, `kaarten/transitiekaart.yaml`, `kaarten/ontwikkelkaart.yaml`, `kaarten/briefing.yaml`, `kaarten/inhoud.yaml`, `kaarten/beschrijving.yaml`, `kaarten/regio.yaml`, `kaarten/ontdubbelen.yaml`, `kaarten/modelprofielen.yaml`, `kaarten/graph_lab.yaml`, `kaarten/domeinen/biotech/*`.

**Tests**
- `tests/test_*.py` (105 bestanden). Contracttests: `test_route_contract.py` (iedere `/api/`-letterlijke in JS/HTML moet een route zijn), `test_kern_grens.py`, `test_domeingrens.py`, `test_frontend_contract.py`, `test_kaartenset.py`.
- `tests/e2e/` (87 tests onder de coverage-meting): node-runner, `start_lokaal.sh`.

---

## Valkuilen

1. **Iedere start migreert de database.** `ResearchStore.initialize()` voert heel `schema.sql` uit, inclusief data-`UPDATE`s. Een merge naar main herstart de service binnen ongeveer een minuut. De migratie-id's zijn niet betrouwbaar: een dubbel nummer (twee keer `0022`), de volgorde wijkt af, en `storage_backup.py:193` schrijft `schema_version: "0035-duiding-variants"` terwijl het schema op 0042 staat. Niemand leest `radar_schema_migrations`.

2. **De uitrol test bijna niets.** `deploy_main.sh` draait alleen de gateway- en budgettests voor de herstart. De volledige suite draait 's nachts of met label `tests`. Een DB-test zonder `RADAR_TEST_DATABASE_URL` + `RADAR_TEST_DATABASE_ISOLATED=1` wordt overgeslagen, dus een run zonder database ziet groen.

3. **Kaartconstanten zijn bevroren bij import.** `signal_triage.py` (`POORT_VRAGEN`, `OPGAVE_CATALOG`, `TRIAGE_CATALOG_VERSION`), `source_scope_jev.py`, `signaal_inhoud.py`, `inhoud_op_kaart.py`, `feitenblad.py`, `regio.py`, `ontdubbelen.py`, `source_register.py`, `scope_engine.py`, `ontwikkelingen/beschrijving.py`, `plaatsing` (`ROUTE_PER_SOORT`), `plaatsing_jev.VRAGEN` en `kern.kaart()` (lru_cache) lezen hun kaart één keer. `kaart_context` laadt wél live opnieuw. Gevolg: na een kaartwijziging zien de pagina's de nieuwe kaart, maar triage en plaatsing werken met de oude tot een herstart. Een ongeldige kaart breekt de import en dus de start.

4. **Drie routelijsten met de hand in de pas houden.** `server_routes.register_routes`, de regex-allowlists in `public_gateway.py` (een nieuwe route is privé tot je hem toevoegt), en `UI_FILES` in `public_gateway.py` én `scripts/build_pages.mjs`. Daarnaast spiegelt `pages.PAGE_ROOTS` `radar.js` `routePath`. `test_route_contract` controleert alleen schermen tegen routes, niet de allowlist.

5. **Jev-aanroepen zonder run-rij.** `vraag_jev` (opgaven, beleid, briefing, bakscore, `beleid.deel_in`, `briefing_beleid.toets`) slaat geen bevroren invoer op. Alleen een samenvatting (model, kosten, soms vraag-id's) komt in de domeinversie. Dat botst met de projectregel "iedere modelaanroep wordt met versie en prompt vastgelegd". Triage, scope-Jev, plaatsing en bestaand hebben wél run-rijen.

6. **Namen die misleiden.**
   - *baseline* = een (gevolgde) ontwikkeling.
   - *prototype*: `storage_prototype.py` bevat triage en de ontwikkelingen; `prototype_ai.py` is de productie-modelaanroep; `prototype_pages.js` is de Database-pagina.
   - *briefing-lab*: `briefing_lab.py` en `/api/research/briefing-lab/*` zijn de productie-Summary.
   - *development_routing.py* bevat de enige Jev-client; de routinghelpers zelf zijn dood.
   - Modelstap *context* ("Contextduiding") is het profiel voor beschrijving, duiding, plaatsing en summary.
   - `baseline_synthesis_runs` bevat summary, kaarten, beschrijving en duiding.
   - `BUDGET_KEY = "first-model-trial"` is het enige productiebudget.
   - "Dedup" heeft vier betekenissen: URL/titel bij inname (`own_intake.merge_into_inventory`), technische duplicaatlinks (`save_source_inventory`, blokkeren niets), weergavegroepering (`ontdubbelen.py`) en canonieke events (`storage_entities`).

7. **CLAUDE.md loopt achter op de code.**
   - De doorverwijsmodules `development_kern.py`, `signal_placement.py`, `followed_developments.py` bestaan niet meer. Alleen testbestanden en importaliassen dragen die namen.
   - Triage is geen "vijf ja/nee-vragen met relevant/twijfel/gefilterd". Het is één poortaanroep (Choice soort, Noul per opgave, twee innovatie-Choices, Choice fase), een tweede aanroep per deelopgave, en uitkomsten `haakt_aan` / `geen_aansluiting_aangetoond` / `onvoldoende_informatie`.
   - "Jev controleert" na het schrijven bestaat niet. Alleen code controleert refs en lengtes.
   - De transitiekaart heet in het bestand `4.4-concept`, niet 4.1.

8. **Opslag bevat domeinregels.** Wie een domeinregel zoekt, moet ook in `storage_prototype.py`, `storage_groepen.py` en `storage_signal_feed.py` kijken. `storage_intake.py` roept op vier plekken methoden van andere mixins aan via `hasattr`; een ontbrekende methode faalt stil.

9. **Stille optimistische lock.** `save_placements(only_if_current=...)` slaat gewijzigde signalen over zonder fout. Tellingen in de samenvatting wijken dan af van de pool.

10. **Toestand staat in een reden-tekst.** `is_toestand()` kijkt of `reason` begint met `TOESTAND_REASON` of `NO_DEVELOPMENT_REASON`. Wie de Nederlandse tekst verandert, verandert de routering.

11. **Groepsbesluiten bestaan alleen in de browser.** `placement.js` `withMembers` past één besluit toe op alle `related`-signalen. De backend kent geen groep voor plaatsingen.

12. **`WEES` en de oude besluitroute.** `POST /api/research/baselines/{id}/decision` roept `decide_baseline` direct aan en verplaatst geen signalen. Die worden wees en tellen als bak. `decide_baseline` herschrijft ook de origin naar `manual`, behalve voor demo, `ai_pattern` en `ai_baseline`.

13. **429 is asymmetrisch.** De taalmodelclient herhaalt en valt terug; de Jev-client faalt direct. In summary `maak` laat één Jev-fout de hele job falen (al opgeslagen versies blijven). Bij extractie tellen 402/429 als "niets gebeurd": geen poging, geen reparatie verbruikt, en twee weigeringen stoppen de ronde. Het publieke €5-plafond geldt alleen voor het taalmodel, niet voor Jev.

14. **Dagelijkse plaatsing hangt aan de taalmodelclient.** `daily_intake.py:393` checkt `placement.transport`. Zonder taalmodelsleutel valt ook de Jev-plaatsing weg.

15. **Alles wordt per verzoek opnieuw berekend.** `FollowedDevelopments._view(id)` bouwt het hele `overview()` (met dossiers en beleid van alle ontwikkelingen) om één ontwikkeling terug te geven. Iedere dienst leest alle feedrijen opnieuw via `_relevant_rows()`. Elke store-aanroep opent een nieuwe TCP-verbinding. Event-linking draait binnen de transactie van iedere kaartopslag en leest alle actieve memberships, onder de writer-lock.

16. **Drempels liggen verspreid.** Placement 0,6 in `plaatsing.py` en `plaatsing_jev.THRESHOLDS`; patroon 2/2 en baseline 4/2 in `plaatsing.py` en `ontwikkeling.py`; `requirement_check` 3/2/30 dagen in `baseline.py`; triage 0,5/0,2 in `signal_triage.py`; dossierdrempels in `ontwikkelkaart.yaml`. `server.tester_ai_overview` herhaalt sommige als tekst ("zekerheid minstens 60%") en loopt stil uit de pas.

17. **Kaartversie is een handgeschreven string.** Zonder ophogen vraagt Jev niet opnieuw (`toets_nodig` en triage-vingerafdruk kijken naar de versie).

18. **De JS deelt de globale scope.** `radar.js` is niet in een IIFE en levert `api`, `escapeHtml`, `setRoute` als globals. De andere scripts gebruiken die als vrije variabelen. De volgorde van de `<script>`-tags in `index.html` is dus een contract zonder controle. Op de publieke site vervangt `public_access.js` `window.fetch`: dezelfde UI-code gedraagt zich daar anders (POST wordt een asynchrone publieke job).

19. **Geen authenticatie.** `changed_by` / reviewer is vrije tekst van de client (standaard `medewerker`). Op de private listener gaat een POST zonder Origin-header (bijvoorbeeld curl) door.

20. **De nepmodellen dispatchen op namen.** `fake_llm` kijkt naar `frozen["schema_version"]`, `fake_jev` naar vraag-id-prefixen (`lijn_`, `bak_`, `raakt_`, `beleid_`, `bestaand`, `domein`). Een procedure of vraag-id hernoemen breekt de lokale demo en e2e stil.

21. **Valuta zijn gemengd.** Jev-kosten zijn in USD berekend (`jev_cost`) maar worden afgerekend in het euroregister. Volgens de code bewust conservatief.

---

## Open vragen

- **Welk extractiecontract en welk modelprofiel actief zijn op de VPS.** Dat is databasetoestand (Beheer), niet zichtbaar in code. Notities wijzen op v3. Bijzonderheid: `storage_admin.get_current_extraction_prompt` lost het vaste contract alleen op voor v1 en v2; voor v3 vult `extraction_contract_metadata` het aan.
- **Details die niemand volledig las:** `_normalise_model_output_v1/_v2`, `repair_model_output`, `event_linking.compare_event_mentions` (auto-merge-criteria), de "exhausted"-logica in `storage_daily_intake.py`, de keuze tussen Jina en de lokale HTML-fallback in `ContentExtractor` (en het gedrag zonder `JINA_API_KEY`), de body van `briefing_jev.py`, `feiten.py`, `nieuw.py`, `haakjes.py`.
- **Index op de kaartopzoeking.** `get_signal_card_for_triage` zoekt op `result_payload ->> 'signal_card_id'`. Grep vond geen index op die expressie. Niet uitputtend nagegaan.
- **De oude kandidaatroute heeft geen scherm.** `/api/research/developments`, `development-overview`, `cross-sections` en `/api/research/baselines/synthesis` zijn geregistreerd, maar geen schermbestand roept ze aan (gemeten: 41 van de 151 routes hebben geen scherm). Of iemand ze van buiten aanroept, is niet te zien in de code.
- **Tabellen zonder lezer** zijn een grep-kandidatenlijst. Bevestig met `pg_stat_user_tables` op de VPS voor je iets verwijdert. Ook open: of iets nog `briefing_summary_runs` of `development_duiding_runs` schrijft. Beheer leest presettijden uit `development_duiding_runs`, terwijl de duiding nu in `baseline_synthesis_runs` schrijft; de "gemeten tijd" kan dus leeg of oud zijn.
- **Deploy-instellingen live.** Niet geverifieerd of `RADAR_PUBLIC_DIRECT` en `RADAR_REQUIRE_PROXY_SIGNATURE` in het env-bestand op de VPS gelijk zijn aan `deploy/systemd/.../public.conf`.
- **`PUBLIC_REQUEST` in jobthreads.** Jobs draaien in `copy_context()`, maar niet nagelopen of alle modelaanroepen in die threads het publieke budget correct raken.
- **Mensen-eigenaarschap.** Geen CODEOWNERS. De eigenaar van de transitiekaart is volgens CLAUDE.md `UNKNOWN`. Voor de overdracht moet RVO per laag een eigenaar aanwijzen.
- **Niet gemeten:** de runtimekosten van `overview()` en event-linking zijn uit de code afgeleid, niet gemeten. Jev-oordelen en drempels zijn niet getoetst tegen menselijke labels.
- **Inhoud van de schermtests.** Wat de 87 schermtests in `tests/e2e/*.cjs` precies bevestigen (behalve de coverage) is hier niet beschreven.
