# 5. Bouwstenen

Geteld op commit `2dcbf56` van de werkrepo. Ieder bestand onder `src/radar_app/` hoort bij precies één bouwsteen.

## Niveau 1: overzicht

```
kaarten  ←  regels  ←  opslag  ←  diensten  ←  HTTP en schermen
```

Niets wijst terug omhoog. `tests/test_architectuur.py` bewaakt de richting.

De velden "Bekende punten" en "Niet aanwezig" zijn waarnemingen van de bouwer. Ze zijn geen oordeel over hergebruik.

| Bouwsteen | Bestanden | Regels | Hangt af van |
| --- | --- | --- | --- |
| [Kaarten](#kaarten) | 6 | 1.342 | Geen andere bouwsteen |
| [Inname](#inname) | 11 | 2.588 | Kaarten, Opslag |
| [Signaalkaart en triage](#signaalkaart) | 11 | 4.373 | Kaarten, AI-poort, Opslag |
| [Ontwikkelingen](#ontwikkelingen) | 31 | 6.009 | Kaarten, AI-poort, Opslag |
| [Beleid](#beleid) | 2 | 440 | Kaarten, Ontwikkelingen, Opslag |
| [Summary](#summary) | 4 | 2.121 | Kaarten, Ontwikkelingen, Beleid, AI-poort, Opslag |
| [AI-poort](#ai) | 9 | 1.374 | Kaarten (modelprofielen), Opslag (budget, runs) |
| [Opslag](#opslag) | 27 | 10.441 | Kaarten en regels (niets erboven; een test bewaakt dit) |
| [HTTP en schermen](#http) | 35 | 13.896 | Alle diensten |

## Niveau 2: per bouwsteen

<a id="kaarten"></a>

### Kaarten

| | |
| --- | --- |
| **Taak** | Laadt en controleert de kaarten (YAML en JSON). De kaarten bevatten alle inhoud; de code leest alleen. |
| **Invoer** | `kaarten/kaartenset.yaml` en de kaarten waar die naar wijst |
| **Uitvoer** | Vragen, drempels, teksten en regels voor alle andere bouwstenen |
| **Hangt af van** | Geen andere bouwsteen |
| **AI** | Geen |
| **Bekende punten** | `context_cards.py` en `context_management.py` horen bij de oude contextbibliotheek (open keuze 2). Het sjabloon voor een tweede domein is niet compleet. |
| **Niet aanwezig** | De eigenaar van de kaarten is niet benoemd. |

Bestanden (regels):

`context_cards.py` (659), `kaartenset.py` (233), `kaart_context.py` (214), `context_management.py` (162), `statussen.py` (49), `writing_rules.py` (25)

<a id="inname"></a>

### Inname

| | |
| --- | --- |
| **Taak** | Haalt iedere dag artikelen op uit vaste bronnen, houdt met trefwoordregels alleen de scope over en bewaart iedere bron als versie. |
| **Invoer** | RSS-feeds, Europe PMC, Tweede Kamer (OData); volledige tekst via Jina Reader |
| **Uitvoer** | Bronartikelen met tekst, scope-uitkomst en vingerafdruk |
| **Hangt af van** | Kaarten, Opslag |
| **AI** | Geen in de hoofdroute. `source_scope_jev.py` is een schaduwtoets op een knop. |
| **Bekende punten** | 38% van de artikelen krijgt de uitkomst `borderline`. De bronmix is smal. De schermtests raken deze code weinig; de unittests wel. |
| **Niet aanwezig** | De inname loopt in het webproces. Er is geen melding bij een mislukte feed. |

Bestanden (regels):

`own_intake.py` (757), `daily_intake.py` (417), `content_extraction.py` (313), `scope_engine.py` (252), `source_inventory.py` (237), `source_scope_jev.py` (185), `source_scope_regel.py` (137), `article_batches.py` (123), `content_cleaning.py` (58), `text_quality.py` (57), `source_register.py` (52)

<a id="signaalkaart"></a>

### Signaalkaart en triage

| | |
| --- | --- |
| **Taak** | Maakt van een artikel een signaalkaart met een letterlijke passage per feit, schrijft een samenvatting zonder oordeel en toetst of het signaal een opgave raakt. |
| **Invoer** | Bronartikel met tekst |
| **Uitvoer** | Signaalkaart, inhoud, en de uitkomst `haakt_aan`, `geen_aansluiting_aangetoond` of `onvoldoende_informatie` |
| **Hangt af van** | Kaarten, AI-poort, Opslag |
| **AI** | Taalmodel vult de kaart en schrijft de inhoud; code controleert iedere passage. Het beslismodel beantwoordt de triagevragen; `triage_regel.py` beslist met drempels. |
| **Bekende punten** | `signal_extraction.py` telt 2.032 regels en ondersteunt drie contracten naast elkaar. De drempels van de triage zijn voorlopig en niet geijkt. |
| **Niet aanwezig** | Niet getest met meer dan ongeveer 100 artikelen per dag. De triage is niet gemeten tegen menselijke labels. |

Bestanden (regels):

`signal_extraction.py` (2032), `signal_triage.py` (542), `signaalkaart_contract.py` (352), `signaal_inhoud.py` (257), `triage_regel.py` (249), `feitenblad.py` (239), `event_linking.py` (201), `regio.py` (181), `ontdubbelen.py` (157), `review_versions.py` (96), `inhoud_op_kaart.py` (67)

<a id="ontwikkelingen"></a>

### Ontwikkelingen

| | |
| --- | --- |
| **Taak** | Plaatst een signaal onder een ontwikkeling of in de wachtrij, ontdekt nieuwe ontwikkelingen in de wachtrij, en rekent bij ieder nieuw signaal opnieuw uit waar een ontwikkeling staat. |
| **Invoer** | Signalen die een opgave raken; besluiten van de specialist |
| **Uitvoer** | Ontwikkelingen met definitie, fase, richting, geraakte opgaven, beleid, beschrijving en duiding; de wachtrij "Onder de radar" |
| **Hangt af van** | Kaarten, AI-poort, Opslag |
| **AI** | Het beslismodel kiest de ontwikkeling, toetst ankers en grenzen, en toetst opgaven en beleid. Het taalmodel schrijft definities, beschrijving en duiding. Code telt en beslist. De specialist geeft akkoord. |
| **Bekende punten** | In code en database heet een ontwikkeling nog `baseline`. De Jev-aanroep is vier keer uitgeschreven en vier stappen bewaren geen invoer (bevinding 6). Het overzicht is traag: 8 tot 12 seconden op de testserver. |
| **Niet aanwezig** | De plaatsing is niet gemeten tegen menselijke labels. |

Bestanden (regels):

`ontwikkelingen/plaatsing.py` (1219), `ontwikkelingen/ontwikkeling.py` (541), `ontwikkelingen/definitie.py` (508), `ontwikkelingen/kern.py` (468), `ontwikkelingen/dossier.py` (431), `ontwikkelingen/groepen.py` (338), `ontwikkelingen/plaatsing_jev.py` (283), `ontwikkelingen/weergave.py` (225), `ontwikkelingen/briefing_jev.py` (184), `ontwikkelingen/baseline.py` (172), `ontwikkelingen/vensters.py` (171), `ontwikkelingen/innovatie.py` (166), `ontwikkelingen/beschrijving.py` (143), `ontwikkelingen/feiten.py` (123), `ontwikkelingen/opgaven_jev.py` (116), `ontwikkelingen/richting.py` (108), `ontwikkelingen/duiding_tekst.py` (103), `ontwikkelingen/beleid_jev.py` (95), `ontwikkelingen/bakscore.py` (92), `ontwikkelingen/bestaand_jev.py` (84), `ontwikkelingen/nieuw.py` (72), `ontwikkelingen/teksten.py` (65), `ontwikkelingen/fase_voorstel.py` (61), `ontwikkelingen/haakjes.py` (54), `ontwikkelingen/vragen.py` (43), `ontwikkelingen/jev.py` (40), `ontwikkelingen/levensloop.py` (40), `ontwikkelingen/poorten.py` (29), `ontwikkelingen/herkomst.py` (14), `ontwikkelingen/__init__.py` (12), `ontwikkelingen/velden.py` (9)

<a id="beleid"></a>

### Beleid

| | |
| --- | --- |
| **Taak** | Toont kernpunten uit beleid en regels per knelpunt, naast de markt. |
| **Invoer** | Beleidsankers en knelpuntenkaart; ontwikkelingen |
| **Uitvoer** | De pagina Beleid; beleid in de periode voor de Summary |
| **Hangt af van** | Kaarten, Ontwikkelingen, Opslag |
| **AI** | Het beslismodel deelt kernpunten in; de mens geeft per kernpunt het oordeel. |
| **Bekende punten** | De stand van EU-regels wordt met de hand bijgewerkt. |
| **Niet aanwezig** | De indeling van kernpunten is niet gemeten tegen menselijke labels. |

Bestanden (regels):

`beleid.py` (350), `briefing_beleid.py` (90)

<a id="summary"></a>

### Summary

| | |
| --- | --- |
| **Taak** | Maakt voor een gekozen periode en gekozen ontwikkelingen een document van hoogstens vier A4, met een bron per zin. |
| **Invoer** | Ontwikkelingen met duiding; keuze van de specialist |
| **Uitvoer** | De Summary (scherm, PDF via de browser) en de bijlage "Onder de radar" |
| **Hangt af van** | Kaarten, Ontwikkelingen, Beleid, AI-poort, Opslag |
| **AI** | Code bouwt de invoer, het taalmodel schrijft, code controleert verwijzingen en lengte. |
| **Bekende punten** | `briefing_lab.py` telt 1.421 regels en de naam zegt 'lab' voor het echte product. Gebruikers vonden herhaling binnen één Summary. |
| **Niet aanwezig** | Een PDF komt alleen via de browser. |

Bestanden (regels):

`briefing_lab.py` (1421), `briefing_keuze.py` (331), `bronfragmenten.py` (185), `briefing_bijlage.py` (184)

<a id="ai"></a>

### AI-poort

| | |
| --- | --- |
| **Taak** | De enige weg naar een model. Regelt de aanroep, het modelprofiel, het budget en het vastleggen van invoer en antwoord. |
| **Invoer** | Een bevroren invoer (prompt, schema, modelprofiel) of een toestand met vragen |
| **Uitvoer** | Tekst volgens een schema (taalmodel) of een kans per vraag (beslismodel) |
| **Hangt af van** | Kaarten (modelprofielen), Opslag (budget, runs) |
| **AI** | Taalmodel via OpenRouter (`openrouter_transport.py`, `taalmodel.py`); beslismodel Jev (`jev_client.py`). |
| **Bekende punten** | Geen ene plek per AI-stap (bevinding 17). Budget: de reservering wordt na een herstart niet hersteld; dollars staan in eurokolommen (bevinding 12). Jev is één leverancier met een alpha-API. |
| **Niet aanwezig** | Het beslismodel komt van één leverancier en is niet in de EU gehost. De kwaliteit is niet gemeten. |

Bestanden (regels):

`openrouter_transport.py` (483), `model_profiles.py` (268), `model_execution.py` (184), `taalmodel.py` (146), `transport_errors.py` (84), `jev_client.py` (74), `model_presets.py` (56), `public_model_budget.py` (49), `step_errors.py` (30)

<a id="opslag"></a>

### Opslag

| | |
| --- | --- |
| **Taak** | Alle lees- en schrijfacties op PostgreSQL. Menselijke besluiten zijn versies die alleen worden toegevoegd. |
| **Invoer** | Aanroepen van de diensten |
| **Uitvoer** | Rijen uit 95 tabellen; back-up als JSON |
| **Hangt af van** | Kaarten en regels (niets erboven; een test bewaakt dit) |
| **AI** | Geen |
| **Bekende punten** | Eén object uit mixins met 167 openbare functies (bevinding 21). Het hele `schema.sql` draait bij iedere start; er zijn geen migraties (bevinding 9). Geen connection pool; alle schrijfacties gaan door één slot. 14 tabellen van oude routes hebben geen code meer. |
| **Niet aanwezig** | Geen migraties, geen geplande back-up met hersteltest, geen connection pool. |

Bestanden (regels):

`storage_entities.py` (1487), `schema.sql` (1462), `storage_review.py` (776), `storage_intake.py` (661), `storage.py` (645), `storage_admin.py` (632), `storage_sources.py` (506), `storage_backup.py` (478), `storage_signal_cards.py` (448), `storage_companies.py` (422), `storage_signal_feed.py` (396), `storage_context.py` (380), `storage_daily_intake.py` (355), `storage_placements.py` (333), `storage_triage.py` (263), `storage_budget.py` (181), `storage_own_intake.py` (159), `storage_bronoverzicht.py` (144), `storage_definitions.py` (108), `storage_ontwikkelingen.py` (103), `storage_batches.py` (100), `storage_jobs.py` (97), `storage_ai_runs.py` (93), `storage_core.py` (60), `storage_groepen.py` (60), `storage_beleid.py` (51), `storage_oordelen.py` (41)

<a id="http"></a>

### HTTP en schermen

| | |
| --- | --- |
| **Taak** | De webserver, de routes per pagina en de schermen in de browser. Ook de tweede, beperkte poort voor de openbare pagina. |
| **Invoer** | Verzoeken van de browser |
| **Uitvoer** | JSON en pagina's |
| **Hangt af van** | Alle diensten |
| **AI** | Geen |
| **Bekende punten** | Eigen server zonder framework; geen login, geen rollen, geen naam bij een besluit (bevinding 14). Schermen delen namen via `radar.js` (bevinding 23). Zes schermbestanden boven 800 regels. Graaf, HDT demo en Transitieradar zijn proefpagina's. |
| **Niet aanwezig** | Geen login, geen rollen, geen bewaking. |

Bestanden (regels):

`transitie_demo.js` (1908), `index.html` (1706), `radar.js` (1401), `prototype_pages.js` (1210), `kaart.js` (968), `followed.js` (820), `briefing.js` (749), `server.py` (669), `graph_lab.py` (528), `placement.js` (428), `graph_lab.js` (416), `briefing.html` (410), `graph_nieuwkomers.py` (368), `public_gateway.py` (313), `beleid.js` (212), `start.js` (197), `routes_signalen.py` (189), `guide.js` (173), `public_access.js` (155), `graph_lab.html` (154), `routes_events.py` (147), `routes_data.py` (146), `configuration.py` (125), `routes_ontwikkelingen.py` (122), `http_routes.py` (117), `routes_beheer.py` (64), `routes_summary.py` (44), `routes_algemeen.py` (41), `routes_beleid.py` (23), `server_routes.py` (23), `pages.py` (21), `routes_invoer.py` (20), `cli_arguments.py` (17), `taak.js` (11), `__init__.py` (1)
