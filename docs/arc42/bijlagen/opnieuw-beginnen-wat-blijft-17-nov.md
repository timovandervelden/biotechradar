# Opnieuw beginnen: wat moet blijven?

- **Vraag:** als de radar vandaag opnieuw begint met dezelfde doelen, wat moet dan blijven?
- **Stand:** `main` van 17 november 2026 (na PR #272). Alle cijfers zijn op die stand gemeten.
- **Doelen (ongewijzigd):** specialisten winnen tijd met een gedeeld, controleerbaar werkgeheugen. Keten: bronnen → selectie → samenvatting → ontwikkelingen → summary.

## Antwoord in het kort

- **Bijna alle kennis blijft.** Die staat in de kaarten, de data en de besluiten, niet in de code.
- **56% van de Python-code is de hoofdroute.** Die blijft als ontwerp, maar kan kleiner.
- **31% bouw ik niet opnieuw.** Dat is code van eerdere rondes die de hoofdroute niet nodig heeft.
- **13% is de eigen webserver en opslagbasis.** Die vervang ik door standaardonderdelen.
- **Advies:** begin niet opnieuw. Snoei verder naar deze eindtoestand. Zie de laatste sectie.

## 1. Houden zoals het is

| Wat | Omvang | Waarom het niet opnieuw te maken is |
| --- | --- | --- |
| Kaarten (`kaarten/`) | 22 YAML-bestanden, 8.200 regels | Transitiekaart, scope, bronnen, Jev-vragen, ontwikkelkaart, summary-opzet, beleidsankers. Dit is de inhoud. De code leest alleen. |
| Data | Artikelen, signaalkaarten, oordelen | Iedere kaart heeft exacte passages. Menselijke oordelen (triagelabel, plaatsing, gevalideerde ontwikkeling) zijn niet opnieuw te maken. |
| E2E-tests (`tests/e2e/`) | 7 bestanden, 2.700 regels | Ze beschrijven per scherm wat een gebruiker doet. Dat is de specificatie voor iedere herbouw. |
| Besluiten en lessen | Projectmap | Geen score per signaal. Menselijk label is waarheid. Ieder feit hangt aan een passage. Duiding ligt vast in de ontwikkeling. De summary leest alleen. |

## 2. Houden als ontwerp, kleiner bouwen

Dit is de hoofdroute. Samen 21.000 van de 37.450 regels Python.

| Onderdeel | Nu | Wat blijft | Wat kleiner kan |
| --- | --- | --- | --- |
| Inname | 4.700 regels | Feeds, trefwoordscope, ontdubbelen | Weinig. Dit is deze maand al teruggebracht naar één innameroute. |
| Signaalkaart en triage | 4.700 regels | Extractie met passage per feit; vijf ja/nee-vragen van Jev | Eén extractiecontract. De code ondersteunt er nu drie naast elkaar. |
| Ontwikkelingen | 7.600 regels | Kern, plaatsing, groepen, dossier, beleid | Weinig. Dit is het nieuwste en schoonste deel. |
| Summary | 2.000 regels | Keuze, schrijven, bijlage, PDF | Weinig. |
| Model en budget | 2.000 regels | Eén transport, budget, iedere aanroep vastgelegd | Eén tabel voor alle AI-aanroepen. Nu heeft iedere AI-stap eigen tabellen: 22 tabellen voor runs, pogingen en antwoorden. |
| Schermen | 8.900 regels JS | Signalen, Ontwikkelingen, Onder de radar, Summary, Beleid | De ontwerpen blijven. Start, Database en Beheer kunnen smaller. |

## 3. Niet opnieuw bouwen

| Onderdeel | Omvang | Waarom niet |
| --- | --- | --- |
| Oude objecten, review en events | 6.800 regels | Generieke objectopslag met versies, identiteiten en canonieke events. De nieuwe kern gebruikt eigen, eenvoudige tabellen. |
| Oude duiding | 3.050 regels | Duiding ligt nu vast in de ontwikkeling. Alleen "Duid dit signaal" en de contextvragen in Beheer gebruiken dit nog. |
| HDT demo | 1.900 regels JS | Een demo met nagebootste indeling. Dat is 21% van alle JS. |
| Graaf | 1.300 regels plus 400 JS | Staat niet op de hoofdroute. Bouw dit pas als een specialist erom vraagt. Je koos eerder voor houden; dit is mijn oordeel bij een nieuwe start. |
| Openbare laag | 400 regels plus bouwscript | Eigen gateway en eigen budget voor één openbare pagina. |
| Versiebeheer van prompts in de database | Deel van Beheer | De kaarten in YAML met git doen dit al. |
| Eigen webserver en opslagbasis | 4.900 regels | Vervang door een standaard webframework, migraties en login. Dat maakt overdracht aan RVO eenvoudiger. |

Gevolgen voor het datamodel en de routes:

- **Tabellen:** 95 nu. De hoofdroute raakt er ongeveer 37. 14 tabellen noemt geen code meer. Een nieuwe start heeft er naar schatting 25 nodig.
- **Routes:** 177 nu. 60 daarvan roept geen scherm aan.

## 4. Wat ik zou toevoegen

- **Meten van gebruik vanaf dag één.** Het doel is 25% tijdwinst. De code meet nu niet wie wat opent of hoe lang een beoordeling duurt.
- **Login per gebruiker.** Nodig voor het meten en voor de vraag "wie heeft dit beoordeeld".

## 5. Wat dit betekent voor nu

- **Begin niet opnieuw.** De hoofdroute werkt en de data met oordelen moet toch mee. Een herbouw kost meer dan verder snoeien.
- **Twee keuzes maken het grootste deel van 9.900 regels vrij:** mag "Zelfde gebeurtenis als" weg (oude events) en mag "Duid dit signaal" weg (oude duiding)? Een klein deel blijft, omdat de signaalkaart het gebruikt.
- **Daarna:** een migratie voor de tabellen zonder gebruiker, met back-up en eigen akkoord.
- **Voor productie bij RVO:** login, meten van gebruik en een standaard webframework. Dat is een aparte stap na de keuze over het vervolg.

## Meetwijze

- Regels per onderdeel: alle bestanden in `src/radar_app/` ingedeeld in tien groepen; samen 37.450 regels.
- Tabellen: namen uit `schema.sql`, gezocht in de code buiten schema en back-up.
- Routes zonder scherm: ieder `/api/`-pad uit de routetabel, gezocht in de schermbestanden.
