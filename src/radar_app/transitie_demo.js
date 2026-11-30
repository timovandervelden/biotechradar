/* Transitieradar, demo van optie B, versie 5.
   Laadt live tot 400 echte signalen en alle ontwikkelingen uit de baseline van de radar (alleen lezen).
   Namen, opgaven, paden, fasen, uitgangspunten, overheidstaken en handelingsperspectief komen uit de transitiekaart
   (kaarten/transitiekaart.yaml, via /api/transitiekaart). Wat de backend nog niet doet, bootst
   de pagina na met vaste regels: dat staat als 'demo' op het scherm.
   Transitie > maatschappelijke opgave > deelopgave > veranderpad > ontwikkeling > signaal, met de vingerafdruk van Jev.
   Geen modelaanroep, geen opslag. Zie docs/research/2026-10-07-beoordeling-backbone-transitielens-jev.md. */
(() => {
  // Terugval voor de losse pagina. Echte velden uit de signaalkaarten (tests/fixtures/briefing_signals_2026-09-24.json, export van de VPS-database).
  const ECHT = [
   {
    "id": "signal-f1e58ec1dd8642cd864c694e15118ef4",
    "datum": "2026-08-07",
    "bron": "vegconomist.com",
    "url": "https://vegconomist.com/fermentation/researchers-map-three-phase-path-move-microbial-protein-into-mainstream/",
    "titel_bron": "fermentation-derived microbial proteins: Researchers Map Three-Phase Path to Move Microbial Protein Into the Mainstream (announced)",
    "gebeurtenis": "research",
    "richting_bron": "growth",
    "status": "announced",
    "organisaties": []
   },
   {
    "id": "signal-ec139ba18f0149e29a865af2ab926e12",
    "datum": "2026-06-10",
    "bron": "europabio.org",
    "url": "https://www.europabio.org/europabio-calls-for-ambitious-cross-sectoral-biotech-act-ii-to-unlock-europes-biomanufacturing-potential/",
    "titel_bron": "EuropaBio: EuropaBio calls for ambitious, cross-sectoral Biotech Act II to unlock Europe’s biomanufacturing potential (announced)",
    "gebeurtenis": "other",
    "richting_bron": "growth",
    "status": "announced",
    "organisaties": [
     "EuropaBio",
     "European Commission"
    ]
   },
   {
    "id": "signal-657927d9b32644a1833ac7e312c80635",
    "datum": "2026-09-17",
    "bron": "dairyreporter.com",
    "url": "https://www.dairyreporter.com/Article/2026/09/17/alternative-proteins-why-investors-still-see-potential/?utm_source=RSS_Feed&utm_medium=RSS&utm_campaign=RSS",
    "titel_bron": "Alternative proteins: hebben investeerders teleurgesteld, maar fermentatie trekt hernieuwde belangstelling (realized)",
    "gebeurtenis": "financing",
    "richting_bron": "contraction",
    "status": "realized",
    "organisaties": [
     "The Good Food Institute (GFI)"
    ]
   },
   {
    "id": "signal-f746989ecfbe48109bf4acaceee17f74",
    "datum": "2026-08-17",
    "bron": "foodmanufacture.co.uk",
    "url": "https://www.foodmanufacture.co.uk/Article/2026/08/17/how-rising-demand-for-protein-is-putting-pressure-on-whey-supply/?utm_source=RSS_Feed&utm_medium=RSS&utm_campaign=RSS",
    "titel_bron": "whey supply: De toenemende vraag naar proteïne zet het aanbod van wei onder druk. (realized)",
    "gebeurtenis": "other",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "IFF"
    ]
   },
   {
    "id": "signal-9637f98b6f87400096d285640b22ce2d",
    "datum": "2026-09-14",
    "bron": "biotechbooster.nl",
    "url": "https://www.biotechbooster.nl/news/alumni-column-pim-schaasberg-from-proteot/",
    "titel_bron": "ProteoT: Alumni Column: Pim Schaasberg from ProteoT (realized)",
    "gebeurtenis": "other",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "ProteoT",
     "Biotech Booster",
     "TU Delft",
     "Planet B.io"
    ]
   },
   {
    "id": "signal-48195f6fdbcd49a8ad68656392cdbc9f",
    "datum": "2026-09-21",
    "bron": "vegconomist.com",
    "url": "https://vegconomist.com/fairs-events/food-pioneers-incubator-puts-19-dutch-food-startups-before-investors-retailers-almere/",
    "titel_bron": "Food Pioneers Incubator: Puts 19 Dutch Food Startups Before Investors and Retailers in Almere (announced)",
    "gebeurtenis": "facility_announcement",
    "richting_bron": "growth",
    "status": "announced",
    "organisaties": [
     "Food Pioneers",
     "Stichting Flevo Campus",
     "Food Hub"
    ]
   },
   {
    "id": "signal-155bc19a33a24bf8a75f4accb9a3b5b5",
    "datum": "2026-05-29",
    "bron": "vegconomist.com",
    "url": "https://vegconomist.com/ingredients/raisio-secures-eur-4-5-million-develop-functional-fibre-ingredients-grain-waste/",
    "titel_bron": "Raisio: start van een vierjarig onderzoeksproject naar functionele vezelingrediënten uit graanreststromen (realized)",
    "gebeurtenis": "research",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "Raisio",
     "Business Finland"
    ]
   },
   {
    "id": "signal-a5869827b9e1455d949e86daf9a6ec2b",
    "datum": "2026-07-09",
    "bron": "transitiecoalitievoedsel.nl",
    "url": "https://transitiecoalitievoedsel.nl/transitiecoalitie-voedsel-in-gesprek-met-haar-vrienden-udea/?utm_source=rss&utm_medium=rss&utm_campaign=transitiecoalitie-voedsel-in-gesprek-met-haar-vrienden-udea",
    "titel_bron": "Udea: introductie van de Ekoscope (realized)",
    "gebeurtenis": "launch",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "Udea",
     "Ekoplaza"
    ]
   },
   {
    "id": "signal-7a09276a7cbd4aadbdead485f13cafb1",
    "datum": "2026-08-30",
    "bron": "protein-trends.com",
    "url": "https://protein-trends.com/2026/08/30/oil-made-by-yeast-nopalm-ingredients-is-building-a-new-production-platform-for-functional-fats/",
    "titel_bron": "NoPalm Ingredients: Ontwikkelt fermentatieplatform voor vetten en oliën (realized)",
    "gebeurtenis": "production",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "NoPalm Ingredients",
     "NIZO Food Research",
     "Milcobel",
     "Colgate-Palmolive"
    ]
   },
   {
    "id": "signal-dc1275fa0b73491cbd10deea02413a87",
    "datum": "2026-09-07",
    "bron": "nutraingredients.com",
    "url": "https://www.nutraingredients.com/Article/2026/09/07/zespris-kiwi-health-claim-why-eu-approval-took-four-years/?utm_source=RSS_Feed&utm_medium=RSS&utm_campaign=RSS",
    "titel_bron": "Green kiwifruit's EU-approved health claim: It took four years after Europe's food-safety scientists backed green kiwifruit's digestive-health claim for regulators in Brussels to approve it (realized)",
    "gebeurtenis": "regulatory",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "Europe's food-safety scientists",
     "regulators in Brussels"
    ]
   },
   {
    "id": "signal-fa3f2994c5014dc5a388e23fa9f714b9",
    "datum": "2026-03-11",
    "bron": "gfi.org",
    "url": "https://gfi.org/blog/an-exclusive-look-inside-chinas-new-proteins-sector/",
    "titel_bron": "China’s “New Proteins” Sector: Een blik in China’s nieuwe eiwitsector en de implicaties voor Singapore en Azië (realized)",
    "gebeurtenis": "production",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "Angel Yeast"
    ]
   },
   {
    "id": "signal-57b28b3c4b674b1fb9d0eeec3c1f491d",
    "datum": "2026-09-16",
    "bron": "foodvalley.nl",
    "url": "https://foodvalley.nl/en/foodvalley-secures-funding-to-advance-upcycled4food-initiative/",
    "titel_bron": "Foodvalley: Foodvalley heeft nieuwe financiering verkregen voor de volgende fase van het UPcycled4Food Initiative (realized)",
    "gebeurtenis": "financing",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "Foodvalley",
     "Provincie Gelderland",
     "Laudes Foundation"
    ]
   },
   {
    "id": "signal-77b0e903dc614befaa81012ff61c464f",
    "datum": "2026-09-08",
    "bron": "europabio.org",
    "url": "https://www.europabio.org/europabio-welcomes-eu-strategy-to-strengthen-biotechnology-biomanufacturing-and-innovation-in-agri-food-systems/",
    "titel_bron": "EuropaBio: EuropaBio verwelkomt de nieuwe EU-strategie voor onderzoek en innovatie in agrofoodsystemen (realized)",
    "gebeurtenis": "other",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "EuropaBio",
     "Europese Commissie"
    ]
   },
   {
    "id": "signal-2e735b09382e4c77b03ad3257804bee3",
    "datum": "2026-06-09",
    "bron": "agfundernews.com",
    "url": "https://agfundernews.com/exclusive-upside-foods-submits-50m-stalking-horse-bid-for-believer-meats-us-cultivated-meat-facility",
    "titel_bron": "Biedingen op Believer Meats-faciliteit: Deadline voor concurrerende biedingen op de Believer Meats-faciliteit voor gekweekt vlees in North Carolina (announced)",
    "gebeurtenis": "other",
    "richting_bron": null,
    "status": "announced",
    "organisaties": [
     "Believer Meats"
    ]
   },
   {
    "id": "signal-0202100fe7ca42839a00834909a8b1ba",
    "datum": "2026-09-10",
    "bron": "proveg.org",
    "url": "https://proveg.org/nl/nieuws/nieuw-actieplan-plantaardige-voeding-aangeboden-aan-de-tweede-kamer/",
    "titel_bron": "Actieplan Meer Plantaardige Voeding: Een brede coalitie van 60 partijen overhandigt het Actieplan Meer Plantaardige Voeding aan Tweede Kamerleden Joris Lohman (CDA) en Anne-Marijke Podt (D66). (realized)",
    "gebeurtenis": "other",
    "richting_bron": "start",
    "status": "realized",
    "organisaties": [
     "ProVeg Nederland",
     "CDA",
     "D66",
     "Tweede Kamer"
    ]
   },
   {
    "id": "signal-acac1e4f5c48494fb62cf7deaa7e8c5a",
    "datum": "2026-09-16",
    "bron": "eiwittrends.nl",
    "url": "https://www.eiwittrends.nl/kabinet-positief-tegenover-eu-eiwitplan/",
    "titel_bron": "Kabinet positief tegenover EU-eiwitplan: Het Nederlands kabinet staat positief tegenover het EU-eiwitactieplan dat op 7 juli is gepresenteerd door de Europese Commissie. (realized)",
    "gebeurtenis": "regulatory",
    "richting_bron": "start",
    "status": "realized",
    "organisaties": [
     "Nederlands kabinet",
     "Europese Commissie"
    ]
   },
   {
    "id": "signal-2382d4df074044fa926c7a76d89c3d5a",
    "datum": "2026-09-17",
    "bron": "proveg.org",
    "url": "https://proveg.org/nl/nieuws/alle-nederlandse-universiteiten-en-helft-van-mbos-zetten-in-op-meer-plantaardig/",
    "titel_bron": "Nederlandse onderwijsinstellingen: nemen maatregelen om de voedselomgeving op de campus duurzamer en gezonder te maken (realized)",
    "gebeurtenis": "other",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "ProVeg Nederland",
     "Maastricht University",
     "HAN University of Applied Sciences",
     "Yuverta"
    ]
   },
   {
    "id": "signal-b4ad80949ed34477b86a61209f773bc4",
    "datum": "2026-09-14",
    "bron": "eiwittrends.nl",
    "url": "https://www.eiwittrends.nl/nederlandse-foodsector-bouwt-sterke-positie-op-in-hybride-producten/",
    "titel_bron": "Nederlandse foodsector en hybride producten: Nederlandse foodsector bouwt sterke positie op in hybride producten (realized)",
    "gebeurtenis": "other",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "Foodvalley",
     "The Protein Community"
    ]
   },
   {
    "id": "signal-14fce7c242f14a008b35f9b04d5d2c41",
    "datum": "2026-09-11",
    "bron": "eiwittrends.nl",
    "url": "https://www.eiwittrends.nl/volgende-stap-in-eiwittransitie-focus-op-opschaling/",
    "titel_bron": "Opschaling van alternatieve eiwitten: Focus op opschaling als volgende stap in de eiwittransitie (realized)",
    "gebeurtenis": "other",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "The Protein Brewery",
     "Brabantse Ontwikkelings Maatschappij (BOM)",
     "REWIN",
     "provincie Noord-Brabant"
    ]
   },
   {
    "id": "signal-f2208a2e50ea4768a3ba3ced2080fc97",
    "datum": "2026-06-17",
    "bron": "agfundernews.com",
    "url": "https://agfundernews.com/vivici-bags-e12-5m-eic-funding-to-scale-precision-fermented-dairy-proteins",
    "titel_bron": "Vivici: ontvangt EIC Accelerator-financiering voor precisiefermentatie van zuiveleiwitten (realized)",
    "gebeurtenis": "financing",
    "richting_bron": "growth",
    "status": "realized",
    "organisaties": [
     "Vivici"
    ]
   }
  ];

  const VOORBEELD_ONTW = [
    {id: 'O1', opgave: 'LV-01', deel: 'VT-EIWIT', pad: 'PAD-01', tech: 'TF-07', type: 'capaciteit_infrastructuur', fase: 'versnellen', ook: ['EC-07', 'KE-01'],
      naam: 'Eiwit uit fermentatie gaat naar fabrieksschaal', van: 'pilots in het lab', naar: 'eerste productie op fabrieksschaal',
      bijdrage: 'mogelijk', bijdrageUitleg: 'Productie van alternatief eiwit wordt opgebouwd. Of het dierlijk eiwit vervangt, blijkt nog niet uit de bronnen.',
      ankers: {A1: 'Geld voor opschaling', A2: 'Productiecapaciteit wordt gebouwd of uitgebreid', A3: 'Plan of routekaart voor opschaling'},
      leden: [{i: 19, anker: 'A1', rol: 'steunt', z: .86}, {i: 18, anker: 'A3', rol: 'steunt', z: .81}, {i: 10, anker: 'A2', rol: 'nuanceert', z: .74}, {i: 0, anker: 'A3', rol: 'steunt', z: .72}, {i: 4, anker: 'A1', rol: 'steunt', z: .61}],
      knelpunt: {status: 'onbekend', tekst: 'De signalen zelf noemen geen belemmering. De tegenbeweging O2 laat wel zien waar het stokt: geld voor opschaling.'},
      instrumenten: {subsidie: ['werkt', 'EIC Accelerator (EU) voor Vivici'], risico: ['werkt', 'BOM (regio) voor The Protein Brewery'], programma: ['werkt', 'Biotech Booster (Groeifonds) voor ProteoT'], fiscaal: ['onbekend', 'WBSO niet genoemd'], borg: ['onbekend', 'niet genoemd']},
      taken: {'OV-03': .68, 'OV-04': .21, 'OV-02': .07, 'OV-01': .03, 'OV-05': .01, 'OV-06': 0}, principe: ['PR-03', 'Eiwit maken zonder akkerland: een voorbeeld van slim landgebruik.']},
    {id: 'O2', opgave: 'LV-01', deel: 'VT-EIWIT', pad: 'PAD-01', tech: 'TF-08', type: 'financiering_investering', fase: 'experimenteren', tegen: true, ook: ['EC-02'],
      naam: 'Geld voor kweekvlees trekt terug', van: 'investeerders financieren opschaling', naar: 'investeerders trekken zich terug; een fabriek staat te koop',
      bijdrage: 'remt', bijdrageUitleg: 'De opbouw stokt bij de stap naar opschalen. Dit is een tegenbeweging binnen dezelfde opgave als O1.',
      ankers: {A1: 'Investeerders trekken geld terug of stellen uit', A2: 'Een fabriek sluit of wordt verkocht'},
      leden: [{i: 13, anker: 'A2', rol: 'steunt', z: .88}, {i: 2, anker: 'A1', rol: 'steunt', z: .84}],
      knelpunt: {status: 'bestaand', code: 'KO3', soort: 'financiering_opschaling', tekst: 'Beide signalen gaan over geld voor groei na TRL 6. Knelpunt KO3 staat op de kaart.'},
      instrumenten: {risico: ['ontbreekt', 'geen instrument genoemd voor groeikapitaal na TRL 6'], borg: ['onbekend', 'niet genoemd'], subsidie: ['onbekend', 'niet genoemd']},
      taken: {'OV-03': .71, 'OV-04': .14, 'OV-01': .09, 'OV-02': .04, 'OV-05': .02, 'OV-06': 0}, principe: ['PR-05', 'Afhankelijk van enkele investeerders: de opbouw is kwetsbaar.']},
    {id: 'O3', opgave: 'LV-01', deel: 'VT-EIWIT', pad: 'PAD-03', tech: 'geen', type: 'markt_commercialisering', fase: 'experimenteren', ook: [],
      naam: 'Hybride producten komen in het schap', van: 'dierlijk óf plantaardig', naar: 'mengproducten als tussenstap voor de koper',
      bijdrage: 'mogelijk', bijdrageUitleg: 'Kan kopers laten wennen aan minder dierlijk eiwit. Of het aandeel dierlijk eiwit daalt, is onbekend.',
      ankers: {A1: 'Hybride product op de markt', A2: 'Startups zoeken toegang tot de keten'},
      leden: [{i: 17, anker: 'A1', rol: 'steunt', z: .74}, {i: 5, anker: 'A2', rol: 'nuanceert', z: .58}],
      knelpunt: {status: 'onbekend', soort: 'keten_markt', tekst: 'Jev ziet "keten en markt" met 0,43. Dat is te laag voor een koppeling.'},
      instrumenten: {advies: ['werkt', 'Food Pioneers en Flevo Campus (regio)'], subsidie: ['onbekend', 'MIT niet genoemd']},
      taken: {'OV-02': .55, 'OV-01': .21, 'OV-03': .14, 'OV-04': .06, 'OV-05': .04, 'OV-06': 0}, principe: ['PR-12', 'Kopers maken kennis met nieuw eiwit: een voorbeeld van vertrouwen in innovatie.']},
    {id: 'O4', opgave: 'LV-01', deel: 'VT-EIWIT', pad: 'PAD-03', tech: 'geen', type: 'regulatoir_institutioneel', fase: 'institutionaliseren', ook: [],
      naam: 'Beleid kiest voor meer plantaardig eiwit', van: 'losse initiatieven', naar: 'een actieplan en een EU-eiwitplan',
      bijdrage: 'draagt', bijdrageUitleg: 'Beleid geeft richting aan de opgave. Of er ook geld en regels bij komen, zegt de bron niet.',
      ankers: {A1: 'Actieplan of oproep aan de politiek', A2: 'Standpunt of strategie van overheid of EU'},
      leden: [{i: 14, anker: 'A1', rol: 'steunt', z: .91}, {i: 15, anker: 'A2', rol: 'steunt', z: .86}, {i: 12, anker: 'A2', rol: 'steunt', z: .71}],
      knelpunt: {status: 'geen', tekst: 'Beleid is hier een randvoorwaarde die meebeweegt, geen belemmering.'},
      instrumenten: {programma: ['onbekend', 'EU-eiwitplan: effect nog niet bekend']},
      taken: {'OV-01': .62, 'OV-05': .22, 'OV-02': .09, 'OV-03': .05, 'OV-04': .02, 'OV-06': 0}, principe: ['PR-06', 'Zestig partijen schrijven samen een plan: transdisciplinair werken.']},
    {id: 'O5', opgave: 'LV-01', deel: 'VT-VERSPILLING', pad: 'PAD-05', tech: 'TF-09', type: 'proces_technologie', fase: 'versnellen', ook: ['EC-03'],
      naam: 'Reststromen worden voedselingrediënt', van: 'reststroom als veevoer of afval', naar: 'reststroom als ingrediënt voor voedsel',
      bijdrage: 'mogelijk', bijdrageUitleg: 'Minder verlies in de keten is aannemelijk. Of eetbaar voedsel minder wordt verspild, is niet gemeten.',
      ankers: {A1: 'Onderzoek naar een ingrediënt uit een reststroom', A2: 'Geld voor de volgende fase'},
      leden: [{i: 11, anker: 'A2', rol: 'steunt', z: .84}, {i: 6, anker: 'A1', rol: 'steunt', z: .81}],
      knelpunt: {status: 'onbekend', code: 'KW9', tekst: 'KW9 (afvalstatus van reststromen) past mogelijk, maar geen signaal noemt het. Kans 0,31.'},
      instrumenten: {subsidie: ['werkt', 'Provincie Gelderland en Business Finland'], programma: ['werkt', 'UPcycled4Food (Foodvalley)']},
      taken: {'OV-02': .44, 'OV-04': .31, 'OV-05': .16, 'OV-01': .06, 'OV-03': .03, 'OV-06': 0}, principe: ['PR-01', 'Een reststroom krijgt een nieuwe bestemming: een voorbeeld van kringlopen sluiten.']},
    {id: 'O6', opgave: 'LV-01', deel: 'VT-GEZOND', pad: 'PAD-03', tech: 'geen', type: 'diffusie_adoptie', fase: 'versnellen', ook: [],
      naam: 'De gezonde keuze wordt zichtbaar en makkelijk', van: 'de ongezonde keuze is de makkelijke', naar: 'gezond en duurzaam eten in schap en kantine',
      bijdrage: 'draagt', bijdrageUitleg: 'De keuzeomgeving verandert op concrete plekken. Dat is een directe stap naar de deelopgave.',
      ankers: {A1: 'Aanbod of keuzeomgeving verandert', A2: 'Informatie over gezondheid of duurzaamheid'},
      leden: [{i: 16, anker: 'A1', rol: 'steunt', z: .84}, {i: 7, anker: 'A2', rol: 'steunt', z: .71}, {i: 9, anker: 'A2', rol: 'nuanceert', z: .57}],
      knelpunt: {status: 'bestaand', code: 'KO1', soort: 'regels_toelating', tekst: 'Een gezondheidsclaim duurde vier jaar. Trage toelating (KO1) geldt ook buiten biotech.'},
      instrumenten: {vergunning: ['tekort', 'toelating van een gezondheidsclaim duurde vier jaar'], advies: ['werkt', 'Ekoscope van Udea']},
      taken: {'OV-05': .41, 'OV-01': .33, 'OV-02': .17, 'OV-03': .05, 'OV-04': .04, 'OV-06': 0}, principe: ['PR-11', 'Eten krijgt waardering in winkel en kantine: respect en dankbaarheid.']}
  ];

  const KANDIDAAT = 0.25, HOOG = 0.7;

  // ------------------------------------------------------------------ kaart: transitiekaart 4.1 (kaarten/transitiekaart.yaml) en de biotech-lens (kaarten/domeinen/biotech/lens.yaml)
  let KAART = null, BAKKEN = {}, TRANSITIES = {}, OPGAVEN = [], PADEN = {}, OPBOUW = [], AFBOUW = [], TECH = {}, SOORTEN = {}, TAKEN = {}, PRINCIPES = {}, PRINCIPE_BAK = {},
    INSTRSOORT = {}, INSTR_IS = {}, INSTRUMENTEN = [], INSTR_FASE = {}, KNEL_IS = {}, BUITEN_KAART = [], KNELSOORT = {}, HP = [], WITTE_VLEKKEN = [], BIJDRAGE_SCHAAL = {}, KAARTVERSIE = '', KNELPUNTEN = [], TAAK_PAST = {};
  const TYPEN = {product: 'Product', proces_technologie: 'Proces of technologie', capaciteit_infrastructuur: 'Capaciteit of infrastructuur', markt_commercialisering: 'Markt', regulatoir_institutioneel: 'Regels of beleid',
    financiering_investering: 'Financiering', organisatie_netwerk: 'Netwerk of samenwerking', diffusie_adoptie: 'Gebruik en keuze', structurele_context: 'Brede context', geen: 'Niets concreets'};
  const INNOFASEN = {onderzoek: 'Onderzoek', ontwikkeling: 'Ontwikkeling', pilot: 'Pilot', demonstratie: 'Demonstratie', opschaling: 'Opschaling', markt: 'Markt', niet_van_toepassing: 'Niet van toepassing'};
  const BESLUITEN = {nl_instrument: 'Nederlands instrument', ander_instrument: 'Instrument van EU of ander land', overheidsbesluit: 'Besluit van een overheid', oproep: 'Oproep aan de overheid', geen: 'Geen'};
  const RICHTING = {versterkt: 'Versterkt', remt: 'Remt', gemengd: 'Gemengd', onbekend: 'Onbekend'};
  const INSTRSTATUS = {werkt: {label: 'Sluit aan', icoon: '<svg class="td-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'}, tekort: {label: 'Schiet tekort', icoon: '<svg class="td-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 7v6M12 16.5h.01"/></svg>'},
    ontbreekt: {label: 'Ontbreekt', icoon: '<svg class="td-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17"/></svg>'}, onbekend: {label: 'Niet genoemd', icoon: '<svg class="td-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .9-1 1.7M12 17h.01"/></svg>'}};
  const BIJDRAGE = {draagt: 'Draagt bij', mogelijk: 'Draagt mogelijk bij', remt: 'Remt', onbekend: 'Onbekend'};
  const cap = tekst => tekst.charAt(0).toUpperCase() + tekst.slice(1).replace(/_/g, ' ');
  const zetKaart = data => {
    const k = data.kaart, lens = data.lens || {};
    KAART = data; KAARTVERSIE = k.kaartversie || '';
    BAKKEN = Object.fromEntries(Object.entries(k.bakken).map(([id, b]) => [id, b.naam]));
    const bronVT = k.bronnen && k.bronnen['VT-SAMENVATTING'] ? k.bronnen['VT-SAMENVATTING'].titel : 'Verandertheorie';
    TRANSITIES = {}; OPGAVEN = [];
    k.transities.forEach(t => {
      const vt = typeof t.verandertheorie === 'string';
      TRANSITIES[t.id] = {naam: t.kort || t.naam, vol: t.naam, vt, visie: vt ? (t.visie && t.visie.tekst) || '' : (t.verandertheorie && t.verandertheorie.noot) || 'Geen verandertheorie in de radar.', bron: bronVT, waarom: t.waarom || [],
        doelen: (t.doelen_en_afspraken || []).map(d => ({tekst: d.tekst, jaar: typeof d.jaar === 'number' ? String(d.jaar) : '–', bak: d.bak, bron: d.bron || '', afspraak: d.afspraak || '', deelopgave: d.deelopgave || null}))};
      t.opgaven.forEach(o => OPGAVEN.push({id: o.id, t: t.id, naam: o.naam, betekenis: typeof o.betekenis === 'string' ? o.betekenis : '', deel: (o.deelopgaven || []).filter(d => typeof d === 'object').map(d => ({id: d.id, naam: d.naam, bak: d.bak, ja_als: d.ja_als, nee_als: d.nee_als, oude_code: d.oude_code || null}))}));
    });
    // Pas na alle transities: een deelopgave elders hangt onder een opgave van een andere transitie (VT-KLIMAAT onder KE-01).
    k.transities.forEach(t => (t.deelopgaven_elders || []).forEach(d => { const o = OPGAVEN.find(x => x.id === d.onder_opgave); if (o) o.deel.push({id: d.id, naam: d.naam, bak: d.bak, ja_als: d.ja_als, nee_als: d.nee_als, elders: t.id}); }));
    PADEN = Object.fromEntries(k.paden.map(p => [p.id, {naam: p.naam, kant: p.kant, onderdeel: p.onderdeel, hp: typeof p.handelingsperspectief === 'string' ? p.handelingsperspectief : null}]));
    OPBOUW = k.fasen.opbouw; AFBOUW = k.fasen.afbouw;
    TECH = Object.fromEntries((lens.technologieen || []).map(t => [t.id, t.naam])); TECH.geen = 'Geen technologie';
    SOORTEN = Object.fromEntries(k.toets.triage.soortvraag.opties.map(x => [x.id, cap(x.naam)]));
    TAKEN = Object.fromEntries(k.overheidstaken.map(t => [t.id, t.naam]));
    PRINCIPES = Object.fromEntries(k.uitgangspunten.map(p => [p.id, p.naam])); PRINCIPE_BAK = Object.fromEntries(k.uitgangspunten.map(p => [p.id, p.bak]));
    INSTRSOORT = Object.fromEntries(k.instrumentsoorten.map(i => [i.id.slice(3).toLowerCase(), i.naam]));
    KNELSOORT = Object.fromEntries(k.knelpunt.soorten.map(x => [x.id, x.naam])); KNELSOORT.geen = 'Geen belemmering genoemd';
    HP = k.handelingsperspectief.kolommen; WITTE_VLEKKEN = k.witte_vlekken || []; BIJDRAGE_SCHAAL = k.bijdrage_schaal || {};
    TAAK_PAST = Object.fromEntries(k.overheidstaken.map(t => [t.id, t.past_bij || []]));
    KNELPUNTEN = (data.knelpunten || []).filter(x => x.matchbaar !== false);
    // Voorfilter voor instrumenten (de instrumentindex uit de kaartenset).
    const idx = data.instrumentindex || {};
    INSTR_IS = Object.fromEntries(k.instrumentsoorten.map(i => [i.id, i.naam]));
    const woordRe = w => new RegExp('(^|[^a-z0-9])' + String(w).toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '($|[^a-z0-9])');
    INSTRUMENTEN = (idx.instrumenten || []).map(i => ({...i, re: i.herkenning.map(woordRe)})); BUITEN_KAART = (idx.buiten_kaart || []).map(i => ({...i, re: i.herkenning.map(woordRe)}));
    INSTR_FASE = idx.innovatiefase_naar_instrument || {}; KNEL_IS = idx.knelpuntmechanisme_naar_instrumentsoort || {};
  };


  // ------------------------------------------------------------------ opmaak (RVO: lintblauw, lichtblauw, wit, violet voor accent)
  const CSS = `
/* ---------- basis: kleur, letter, maat ---------- */
.td-root { --blauw:#154273; --blauw-donker:#0f335c; --blauw-hover:#1b5390; --lucht:#e8f4fb; --lucht-2:#f4f8fb; --cyaan:#4bcee7; --violet:#a90061; --violet-licht:#f7e9f1;
  --inkt:#16293d; --inkt-2:#3f5468; --zacht:#66798b; --lijn:#d6e2eb; --lijn-2:#e8eff5; --wit:#fff;
  --eco:#2f7a4a; --eco-licht:#e6f3ea; --soc:#b45f17; --soc-licht:#fbeee1; --econ:#0f6b8c; --econ-licht:#e2f1f7;
  --vers:#1f6fb5; --verz:#a90061; --gem:#7a8794; --onb:#b9c6d1;
  --r:12px; --r-s:8px; --r-xs:5px; --schaduw:0 1px 2px rgba(22,41,61,.05), 0 10px 28px -14px rgba(22,41,61,.22);
  --f-13:.8125rem; --f-14:.875rem; --f-15:.9375rem; --f-17:1.0625rem; --f-20:1.25rem; --f-24:1.5rem; --f-30:1.875rem;
  font-family:'Instrument Sans', system-ui, -apple-system, 'Segoe UI', sans-serif; font-size:var(--f-15); line-height:1.5; color:var(--inkt); -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility; }
.td-root * { box-sizing:border-box; }
.td-root ::selection { background:#cfe6f6; color:var(--blauw-donker); }
.td-root :focus-visible { outline:2px solid var(--blauw); outline-offset:2px; border-radius:var(--r-xs); }
.td-root h2, .td-root h3, .td-root h4, .td-root h5 { color:var(--blauw); margin:0 0 .4rem; font-weight:600; letter-spacing:-.01em; line-height:1.25; text-wrap:balance; }
.td-root h2 { font-size:var(--f-24); } .td-root h3 { font-size:var(--f-20); } .td-root h4 { font-size:var(--f-17); } .td-root h5 { font-size:var(--f-15); }
.td-root p { margin:.3rem 0; }
.td-root strong, .td-root b { font-weight:600; }
.td-root button { font:inherit; font-weight:500; cursor:pointer; border-radius:var(--r-s); border:1px solid transparent; padding:.45rem .9rem; background:var(--blauw); color:#fff; transition:background .15s ease, color .15s ease, box-shadow .15s ease, border-color .15s ease; }
.td-root button:hover:not(:disabled) { background:var(--blauw-hover); color:#fff; }
.td-root button:disabled { cursor:default; opacity:.5; }
.td-root select, .td-root input[type=search] { font:inherit; color:var(--inkt); background:#fff; border:1px solid var(--lijn); border-radius:var(--r-s); padding:.4rem .65rem; }
.td-root select:hover, .td-root input[type=search]:hover { border-color:#b9cedd; }
.td-root ul, .td-root ol { margin:.3rem 0; padding-left:1.15rem; }
.td-root li { margin:.2rem 0; }
.td-root a { color:var(--blauw); text-decoration-thickness:1px; text-underline-offset:.15em; }
.td-root a:hover { color:var(--violet); }
.td-root dl { margin:0; } .td-root dd { margin:0; }
.td-small { font-size:var(--f-13); } .td-muted { color:var(--zacht); }
.td-num, .td-tellers b, .td-tel-chip b, .td-trans-meta, .td-vt-tel, .td-ev-datum, .td-doel-jaar, .td-bc, .td-vd-rij b, .td-opt .td-num { font-variant-numeric:tabular-nums; }
.td-ico { width:1em; height:1em; vertical-align:-.15em; fill:none; stroke:currentColor; stroke-width:2; stroke-linecap:round; stroke-linejoin:round; flex:none; }
.td-code { font:500 var(--f-13)/1.2 inherit; color:var(--zacht); letter-spacing:.02em; white-space:nowrap; }
.td-badge { display:inline-block; background:var(--violet); color:#fff; border-radius:var(--r-xs); padding:.1rem .45rem; font-size:.7rem; font-weight:600; letter-spacing:.04em; text-transform:uppercase; vertical-align:middle; }
.td-badge-licht { background:var(--violet-licht); color:var(--violet); text-transform:none; letter-spacing:0; }
.td-eyebrow { margin:0 0 .25rem; font-size:var(--f-13); color:var(--zacht); }
.td-niveau { display:inline-block; font-size:.72rem; font-weight:600; letter-spacing:.03em; text-transform:uppercase; color:var(--zacht); }
.td-echt-tag, .td-nep-tag { display:inline-block; font-size:.68rem; font-weight:600; letter-spacing:.02em; border-radius:var(--r-xs); padding:0 .35rem; vertical-align:middle; line-height:1.4; }
.td-echt-tag { background:var(--eco-licht); color:var(--eco); } .td-nep-tag { background:#fff; color:var(--violet); border:1px dashed #dcb0c7; }
.td-tip { position:relative; display:inline-flex; align-items:center; justify-content:center; flex:none; width:1.05rem; height:1.05rem; border-radius:50%; color:var(--zacht); cursor:help; vertical-align:middle; }
.td-tip .td-ico { width:1.05rem; height:1.05rem; stroke-width:1.8; }
.td-tip:hover, .td-tip:focus { color:var(--blauw); outline:none; }
.td-tip:hover::after, .td-tip:focus::after { content:attr(data-tip); position:absolute; z-index:40; top:calc(100% + .45rem); left:50%; transform:translateX(-50%); width:max-content; max-width:min(20rem, 78vw); background:var(--inkt); color:#fff; font:400 var(--f-13)/1.45 inherit; padding:.5rem .7rem; border-radius:var(--r-s); box-shadow:0 8px 24px -8px rgba(22,41,61,.35); text-align:left; }
.td-link-knop { background:none !important; color:var(--blauw) !important; padding:0 !important; border:0 !important; border-radius:0 !important; text-decoration:underline; text-decoration-thickness:1px; text-underline-offset:.15em; font-weight:500; font-size:inherit; text-align:left; }
.td-link-knop:hover:not(:disabled) { color:var(--violet) !important; }
.td-knop { display:inline-block; background:var(--blauw); color:#fff; text-decoration:none; border-radius:var(--r-s); padding:.45rem .85rem; font-size:var(--f-14); font-weight:500; }
.td-root a.td-knop { color:#fff; text-decoration:none; } .td-knop:hover, .td-root a.td-knop:hover { background:var(--blauw-hover); color:#fff; } .td-link { font-size:var(--f-14); margin-left:.6rem; }
.td-root a.td-mini-knop { color:#fff; text-decoration:none; } .td-root a.td-mini-knop:hover { color:#fff; } .td-stap-kop > span .td-ico { width:.8rem; height:.8rem; stroke-width:2.4; }
.td-mini-knop { display:inline-block; font-size:var(--f-13); font-weight:500; padding:.2rem .6rem; border-radius:var(--r-xs); background:var(--blauw); color:#fff; border:1px solid var(--blauw); text-decoration:none; cursor:pointer; }
.td-mini-knop:hover { background:var(--blauw-hover); color:#fff; }
.td-mini-licht, .td-root button.td-mini-licht { background:#fff; color:var(--blauw); } .td-mini-licht:hover:not(:disabled), .td-root button.td-mini-licht:hover:not(:disabled) { background:var(--lucht); color:var(--blauw); }
.td-root button.td-secundair { background:#fff; color:var(--blauw); border-color:var(--lijn); } .td-root button.td-secundair:hover:not(:disabled) { background:var(--lucht); color:var(--blauw); border-color:#b9cedd; }
.td-laden { padding:3rem 1rem; text-align:center; color:var(--zacht); }
.td-spinner { display:inline-block; width:1rem; height:1rem; border:2px solid var(--lijn); border-top-color:var(--blauw); border-radius:50%; animation:td-draai .9s linear infinite; vertical-align:middle; margin-right:.5rem; }
@keyframes td-draai { to { transform:rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .td-spinner { animation:none; } .td-root * { transition:none !important; } }

/* ---------- tabbladen van de demo ---------- */
.td-tabs { display:flex; gap:.15rem; border-bottom:1px solid var(--lijn); margin:0 0 1.4rem; flex-wrap:wrap; }
.td-root .td-tabs button { background:none; color:var(--inkt-2); border:0; border-bottom:2px solid transparent; border-radius:0; padding:.7rem .9rem; font-weight:500; margin-bottom:-1px; }
.td-root .td-tabs button[aria-selected="true"] { color:var(--blauw); border-bottom-color:var(--blauw); font-weight:600; }
.td-root .td-tabs button:hover:not(:disabled) { background:none; color:var(--blauw); }

/* ---------- 1. de transitie: de belangrijkste keuze ---------- */
.td-transities { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:.75rem; margin:0 0 .9rem; }
.td-root .td-trans { display:flex; flex-direction:column; gap:.3rem; text-align:left; background:#fff; color:var(--inkt); border:1px solid var(--lijn); border-radius:var(--r); padding:1rem 1.1rem 1.1rem; min-height:6.4rem; position:relative; }
.td-root .td-trans:hover:not(:disabled) { background:var(--lucht-2); color:var(--inkt); border-color:#b9cedd; }
.td-trans-naam { font-size:var(--f-17); font-weight:600; color:var(--blauw); line-height:1.3; text-wrap:balance; }
.td-trans-meta { font-size:var(--f-13); color:var(--zacht); margin-top:auto; }
.td-root .td-trans.td-actief, .td-root .td-trans.td-actief:hover { background:var(--blauw); border-color:var(--blauw); color:#fff; box-shadow:var(--schaduw); }
.td-trans.td-actief .td-trans-naam { color:#fff; } .td-trans.td-actief .td-trans-meta { color:#c9dcec; }
.td-trans .td-vt { font-size:.72rem; font-weight:500; color:var(--zacht); }
.td-trans.td-actief .td-vt { color:#c9dcec; }
.td-trans .td-vink { position:absolute; top:.85rem; right:.9rem; width:1.4rem; height:1.4rem; border-radius:50%; display:none; place-items:center; background:#fff; color:var(--blauw); }
.td-trans.td-actief .td-vink { display:grid; }

/* 2. domein en periode: onder de transitie, rustig */
.td-filterbalk { display:flex; flex-wrap:wrap; gap:.6rem 1.2rem; align-items:center; margin:0 0 1.4rem; padding:.55rem .25rem; border-bottom:1px solid var(--lijn-2); }
.td-filterbalk-l { font-size:var(--f-13); color:var(--zacht); display:inline-flex; gap:.3rem; align-items:center; }
.td-filterbalk-r { display:flex; flex-wrap:wrap; gap:.5rem 1rem; align-items:center; margin-left:auto; font-size:var(--f-13); color:var(--zacht); }
.td-filterbalk select { font-size:var(--f-13); padding:.3rem .55rem; }
.td-lenschips { display:flex; flex-wrap:wrap; gap:.35rem; }
.td-root .td-lenschip { border:1px solid var(--lijn); color:var(--inkt-2); background:#fff; border-radius:999px; padding:.25rem .75rem; font-size:var(--f-13); font-weight:500; display:inline-flex; gap:.35rem; align-items:center; }
.td-root .td-lenschip small { font-weight:400; font-size:.7rem; color:var(--zacht); }
.td-root .td-lenschip.td-aan { border-color:var(--blauw); color:var(--blauw); background:var(--lucht); }
.td-root .td-lenschip:hover:not(:disabled) { background:var(--lucht); color:var(--blauw); }
.td-root .td-lenschip.td-lens-regeneratief.td-aan { border-color:var(--eco); color:var(--eco); background:var(--eco-licht); }
.td-root .td-lenschip.td-lens-rood.td-aan { border-color:var(--violet); color:var(--violet); background:var(--violet-licht); }

/* 3. visie en stand van zaken */
.td-visie { display:grid; grid-template-columns:minmax(0,1.1fr) minmax(0,1fr); gap:1.2rem 2.4rem; padding:.2rem 0 1.4rem; border-bottom:1px solid var(--lijn-2); margin-bottom:1.4rem; }
.td-visie-tekst { font-size:var(--f-20); font-weight:500; line-height:1.4; color:var(--blauw); margin:0; max-width:34ch; text-wrap:pretty; letter-spacing:-.01em; }
.td-visie-tekst .td-tip { margin-left:.25rem; }
.td-voorzet { font-size:var(--f-14); }
.td-voorzet .td-kop { display:flex; gap:.4rem; align-items:center; font-weight:600; color:var(--inkt); margin:0 0 .35rem; }
.td-voorzet ul { margin:0; padding-left:1.1rem; color:var(--inkt-2); } .td-voorzet li { margin:.25rem 0; }
.td-doelen { margin:-1rem 0 1.4rem; }
.td-klap-licht > summary { cursor:pointer; font-weight:500; color:var(--blauw); font-size:var(--f-14); padding:.3rem 0; list-style:none; display:inline-flex; gap:.35rem; align-items:center; }
.td-klap-licht > summary::-webkit-details-marker { display:none; }
.td-klap-licht > summary::before { content:''; width:.4rem; height:.4rem; border-right:1.5px solid currentColor; border-bottom:1.5px solid currentColor; transform:rotate(-45deg); transition:transform .15s ease; margin-right:.15rem; }
.td-klap-licht[open] > summary::before { transform:rotate(45deg); }
.td-doel-grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(14rem,1fr)); gap:.5rem; margin-top:.6rem; }
.td-doel { background:#fff; border:1px solid var(--lijn); border-radius:var(--r-s); padding:.6rem .75rem; display:flex; flex-direction:column; gap:.2rem; font-size:var(--f-13); color:var(--inkt-2); }
.td-doel-jaar { font-weight:600; color:var(--blauw); font-size:var(--f-17); } .td-doel em { font-style:normal; color:var(--violet); } .td-doel small { color:var(--zacht); }

/* 4. verandertheoriebord: deelopgaven in drie bakken */
.td-sectiekop { display:flex; gap:.6rem; align-items:baseline; flex-wrap:wrap; margin:0 0 .6rem; }
.td-sectiekop h3 { margin:0; } .td-sectiekop p { margin:0; color:var(--zacht); font-size:var(--f-14); }
.td-vt-bord { margin:0 0 1.4rem; }
.td-vt-kolommen { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:.75rem; }
.td-vt-kolom { display:flex; flex-direction:column; gap:.4rem; }
.td-vt-kop { margin:0 0 .3rem; display:flex; flex-direction:column; gap:.1rem; padding:0 .15rem; }
.td-vt-kop .td-bak { font-size:var(--f-14); }
.td-vt-kop span:last-child { font-size:var(--f-13); color:var(--zacht); line-height:1.4; }
.td-root .td-vt-tegel { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:.1rem .6rem; align-items:center; text-align:left; background:#fff; color:var(--inkt); border:1px solid var(--lijn); border-radius:var(--r-s); padding:.6rem .8rem; font-size:var(--f-14); position:relative; }
.td-root .td-vt-tegel::before { content:''; position:absolute; left:0; top:.6rem; bottom:.6rem; width:3px; border-radius:0 3px 3px 0; background:var(--bak-kleur, var(--lijn)); opacity:0; transition:opacity .15s ease; }
.td-root .td-vt-tegel:hover:not(:disabled) { background:var(--lucht-2); color:var(--inkt); border-color:#b9cedd; }
.td-root .td-vt-tegel.td-open { border-color:var(--blauw); box-shadow:inset 0 0 0 1px var(--blauw); background:#fff; }
.td-root .td-vt-tegel.td-open::before { opacity:1; background:var(--blauw); }
.td-vt-tegel strong { font-weight:500; color:var(--inkt); }
.td-root .td-vt-tegel.td-st-stil, .td-root .td-vt-tegel.td-st-weinig { color:var(--zacht); background:transparent; border-style:dashed; }
.td-root .td-vt-tegel.td-st-stil strong, .td-root .td-vt-tegel.td-st-weinig strong { color:var(--inkt-2); font-weight:400; }
.td-vt-tel { font-size:var(--f-13); color:var(--zacht); display:inline-flex; gap:.35rem; align-items:center; white-space:nowrap; }
.td-vt-tel .td-ico { color:var(--vers); } .td-st-tegenkracht .td-vt-tel .td-ico { color:var(--violet); } .td-st-stil .td-vt-tel .td-ico, .td-st-weinig .td-vt-tel .td-ico { color:var(--onb); }
.td-vt-tegel .td-vt-via { grid-column:1 / -1; font-size:.72rem; color:var(--zacht); }
.td-bak { display:inline-flex; gap:.4rem; align-items:center; font-size:var(--f-13); font-weight:500; color:var(--inkt-2); }
.td-bak::before { content:''; width:.55rem; height:.55rem; border-radius:50%; background:var(--bak-kleur, var(--onb)); flex:none; }
.td-bak-ecologisch, .td-bak-rand-ecologisch { --bak-kleur:var(--eco); } .td-bak-sociaal, .td-bak-rand-sociaal { --bak-kleur:var(--soc); } .td-bak-economisch, .td-bak-rand-economisch { --bak-kleur:var(--econ); }
@media (max-width: 900px) { .td-vt-kolommen { grid-template-columns:1fr; } }

/* 5. Kompas-opgaven: de sturingslaag eronder, compact */
.td-opgaven { display:flex; flex-wrap:wrap; gap:.4rem; margin:0 0 1.4rem; }
.td-root .td-opgblok { display:inline-flex; gap:.5rem; align-items:center; text-align:left; background:#fff; color:var(--inkt-2); border:1px solid var(--lijn); border-radius:999px; padding:.35rem .9rem .35rem .7rem; font-size:var(--f-13); font-weight:500; }
.td-root .td-opgblok:hover:not(:disabled) { background:var(--lucht-2); color:var(--blauw); border-color:#b9cedd; }
.td-root .td-opgblok.td-open { background:var(--lucht); border-color:var(--blauw); color:var(--blauw); }
.td-opgblok .td-code { color:inherit; opacity:.7; }
.td-opgblok .td-tel { color:var(--zacht); font-weight:400; } .td-opgblok.td-open .td-tel { color:var(--blauw); }
.td-root .td-opgblok.td-st-stil, .td-root .td-opgblok.td-st-weinig { color:var(--zacht); border-style:dashed; }

/* ---------- werkvlak: bord links, paneel rechts ---------- */
.td-main { display:grid; grid-template-columns:minmax(0,1fr) 27rem; gap:1.25rem; align-items:start; }
.td-legenda { display:flex; flex-wrap:wrap; gap:.4rem .9rem; font-size:var(--f-13); margin:0 0 .6rem; align-items:center; color:var(--zacht); }
.td-opgdetail { scroll-margin-top:7rem; }
.td-opgdetail-kop { margin-bottom:1rem; }
.td-opgdetail-kop h3 { display:flex; flex-wrap:wrap; gap:.5rem; align-items:center; margin:0 0 .4rem; font-size:var(--f-24); }
.td-opgdetail-kop h3 .td-code { font-size:var(--f-14); }
.td-cyclusrij { display:flex; flex-wrap:wrap; gap:.35rem; align-items:center; margin:0 0 .6rem; }
.td-tel-chip { background:#fff; border:1px solid var(--lijn); border-radius:999px; padding:.15rem .65rem; font-size:var(--f-13); color:var(--zacht); }
.td-tel-chip b { color:var(--blauw); font-weight:600; }
.td-kraai-rij { display:flex; flex-wrap:wrap; gap:.35rem; align-items:center; }
.td-kraai-rij .td-niveau { margin-right:.2rem; }
.td-root .td-kraai-chip { background:#fff; color:var(--inkt); border:1px solid var(--lijn); border-radius:var(--r-s); padding:.3rem .6rem .3rem .4rem; font-size:var(--f-13); font-weight:500; text-align:left; display:inline-flex; gap:.4rem; align-items:center; }
.td-root .td-kraai-chip:hover:not(:disabled) { background:var(--lucht-2); color:var(--blauw); border-color:#b9cedd; }

/* deelopgave: een blok met X-curve en paden */
.td-deelblok { border:1px solid var(--lijn); border-radius:var(--r); background:#fff; padding:0 1.1rem; margin:0 0 .9rem; }
.td-deelblok[open] { box-shadow:var(--schaduw); }
.td-deelblok > summary { display:grid; grid-template-columns:auto minmax(0,1fr) auto; grid-template-areas:"pijl kop status" "pijl meta status"; gap:0 .7rem; align-items:center; cursor:pointer; list-style:none; padding:.9rem 0; }
.td-deelblok > summary::-webkit-details-marker { display:none; }
.td-deelblok > summary::before { content:''; grid-area:pijl; width:.5rem; height:.5rem; border-right:1.5px solid var(--zacht); border-bottom:1.5px solid var(--zacht); transform:rotate(-45deg); transition:transform .15s ease; margin:0 .2rem; }
.td-deelblok[open] > summary::before { transform:rotate(45deg); }
.td-deelblok > summary h4 { grid-area:kop; margin:0; font-size:var(--f-20); display:inline-flex; gap:.6rem; align-items:center; flex-wrap:wrap; }
.td-deelblok > summary .td-deel-meta { grid-area:meta; font-size:var(--f-13); color:var(--zacht); display:flex; gap:.6rem; flex-wrap:wrap; align-items:center; }
.td-deelblok > summary .td-status { grid-area:status; justify-self:end; }
.td-deel-body { padding:0 0 1.1rem; }
.td-deel-doel { font-size:var(--f-14); color:var(--inkt-2); margin:0 0 .9rem; max-width:72ch; } .td-deel-doel strong { color:var(--inkt); }
.td-status { font-size:var(--f-13); font-weight:500; color:var(--blauw); display:inline-flex; gap:.35rem; align-items:center; white-space:nowrap; }
.td-st-tegenkracht .td-status, .td-status.td-st-tegenkracht { color:var(--violet); } .td-st-stil .td-status, .td-st-weinig .td-status, .td-status.td-st-stil, .td-status.td-st-weinig { color:var(--zacht); font-weight:400; }
.td-xklap { margin:0 0 1rem; background:var(--lucht-2); border-radius:var(--r-s); padding:.6rem .9rem .3rem; }
.td-xklap .td-rij-kop { margin:0 0 .2rem; }
.td-rij-kop { margin:.9rem 0 .4rem; font-size:var(--f-13); color:var(--zacht); display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; }
.td-xcurve { width:100%; max-width:46rem; height:auto; font-size:11px; display:block; }
.td-x-op { fill:none; stroke:var(--blauw); stroke-width:3; } .td-x-af { fill:none; stroke:#aab8c5; stroke-width:3; stroke-dasharray:6 6; }
.td-x-fase { fill:var(--zacht); font-size:11px; } .td-x-fase-op { fill:var(--blauw); font-weight:500; } .td-x-kop { font-weight:600; font-size:11px; letter-spacing:.03em; } .td-x-kop-op { fill:var(--blauw); } .td-x-kop-af { fill:var(--zacht); }
.td-x-stip { cursor:pointer; } .td-x-stip circle { fill:#fff; stroke:var(--blauw); stroke-width:2.5; transition:r .15s ease; } .td-x-stip:hover circle { r:11; }
.td-x-stip text { fill:var(--blauw); font-weight:600; font-size:11.5px; paint-order:stroke; stroke:#fff; stroke-width:4px; }
.td-x-remt circle { stroke:var(--violet); fill:var(--violet-licht); } .td-x-remt text { fill:var(--violet); }
.td-padblok { margin:1rem 0 0; }
.td-pad-kop { display:flex; gap:.6rem; align-items:baseline; flex-wrap:wrap; margin-bottom:.6rem; padding-bottom:.4rem; border-bottom:1px solid var(--lijn-2); }
.td-pad-kop strong { color:var(--inkt); font-weight:600; font-size:var(--f-15); } .td-pad-kop .td-niveau { font-size:.7rem; }
.td-pad-kop .td-code { margin-left:auto; }
.td-onts { display:grid; gap:.5rem; }

/* ontwikkeling als compacte kaart */
.td-ont { border:1px solid var(--lijn); border-radius:var(--r-s); padding:.75rem 1rem .75rem; background:#fff; cursor:pointer; display:grid; grid-template-columns:minmax(0,1fr) 17rem; grid-template-areas:"kop rechts" "naam rechts" "zin rechts"; gap:.2rem 1.2rem; align-items:start; transition:border-color .15s ease, box-shadow .15s ease; }
.td-ont header { grid-area:kop; } .td-ont-naam { grid-area:naam; } .td-ont-zin { grid-area:zin; }
.td-ont-rechts { grid-area:rechts; align-self:center; display:flex; flex-direction:column; gap:.45rem; border-left:1px solid var(--lijn-2); padding-left:1.2rem; min-width:0; }
@media (max-width: 760px) { .td-ont { grid-template-columns:1fr; grid-template-areas:"kop" "naam" "zin" "rechts"; } .td-ont-rechts { border-left:0; padding-left:0; border-top:1px solid var(--lijn-2); padding-top:.5rem; margin-top:.3rem; } }
.td-ont:hover { border-color:#b9cedd; box-shadow:var(--schaduw); }
.td-ont.td-gekozen { border-color:var(--blauw); box-shadow:inset 0 0 0 1px var(--blauw), var(--schaduw); }
.td-ont header { display:flex; gap:.4rem; align-items:center; flex-wrap:wrap; min-height:1.3rem; } .td-ont header .td-code { margin-left:auto; }
.td-ont-naam { display:block; font-size:var(--f-15); font-weight:600; color:var(--inkt); line-height:1.3; text-wrap:pretty; }
.td-ont-zin { font-size:var(--f-13); color:var(--inkt-2); margin:0; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
.td-ont-onderwerp { display:inline-flex; gap:.4rem; align-items:center; font-size:var(--f-14); font-weight:500; color:var(--blauw); }
.td-ont-onderwerp .td-ico { color:var(--cyaan); stroke-width:2.2; }
.td-ont-voet { display:flex; gap:.7rem; align-items:center; font-size:var(--f-13); color:var(--zacht); flex-wrap:wrap; }
.td-ont-voet .td-tijdlijn { margin-left:auto; }
.td-ont-voet b { color:var(--inkt); font-weight:600; }
.td-soort { font-size:.72rem; font-weight:600; letter-spacing:.03em; text-transform:uppercase; border-radius:var(--r-xs); padding:.1rem .4rem; }
.td-soort-trend { background:var(--blauw); color:#fff; } .td-soort-ontwikkeling { background:var(--lucht); color:var(--blauw); } .td-soort-kandidaat { background:#fff; color:var(--zacht); border:1px dashed #b9cedd; }
.td-cyclus { display:inline-flex; gap:.25rem; align-items:center; border-radius:var(--r-xs); padding:.1rem .45rem .1rem .3rem; font-size:.72rem; font-weight:500; border:1px solid var(--lijn); color:var(--zacht); background:#fff; white-space:nowrap; }
.td-cyclus .td-ico { stroke-width:2.4; }
.td-cyclus-nieuw { background:var(--violet); border-color:var(--violet); color:#fff; }
.td-cyclus-versterkt { background:var(--lucht); border-color:#b9d8ea; color:var(--blauw); }
.td-cyclus-verzwakt { background:var(--violet-licht); border-color:#e4bcd2; color:var(--violet); }
.td-bijdrage { font-size:.72rem; font-weight:600; letter-spacing:.03em; text-transform:uppercase; border-radius:var(--r-xs); padding:.1rem .4rem; }
.td-bijdrage-draagt { background:var(--eco-licht); color:var(--eco); } .td-bijdrage-mogelijk { background:var(--lucht); color:var(--blauw); } .td-bijdrage-remt { background:var(--violet); color:#fff; } .td-bijdrage-onbekend { background:var(--lijn-2); color:var(--zacht); }
.td-rchip { display:inline-block; border-radius:var(--r-xs); padding:.05rem .45rem; font-size:.72rem; font-weight:500; color:#fff; background:var(--onb); white-space:nowrap; }
.td-rchip.td-r-versterkt { background:var(--vers); } .td-rchip.td-r-remt, .td-rchip.td-r-verzwakt { background:var(--verz); } .td-rchip.td-r-gemengd { background:var(--gem); } .td-rchip.td-r-onbekend { background:var(--lijn-2); color:var(--inkt-2); }
.td-tijdlijn { width:7.5rem; height:1.5rem; vertical-align:middle; }
.td-tl-leeg { fill:var(--lijn-2); } .td-tl { fill:var(--onb); } .td-tl.td-r-versterkt { fill:var(--vers); } .td-tl.td-r-remt { fill:var(--verz); } .td-tl.td-r-gemengd { fill:var(--gem); }
.td-chip { display:inline-block; border:1px solid var(--lijn); background:#fff; color:var(--inkt-2); border-radius:var(--r-xs); padding:.05rem .45rem; margin:0 .25rem .25rem 0; font-size:var(--f-13); font-weight:500; }
.td-chip-tech { background:var(--lucht); border-color:#b9d8ea; color:var(--blauw); }
.td-chip.td-knel { border-color:#dcb0c7; color:var(--violet); background:var(--violet-licht); }
.td-kern { display:flex; flex-wrap:wrap; gap:.25rem; align-items:center; margin:.3rem 0; } .td-kern .td-chip { margin:0; }
.td-los { margin:.6rem 0 0; padding:.6rem .8rem; border:1px dashed #b9cedd; border-radius:var(--r-s); background:var(--lucht-2); font-size:var(--f-14); display:flex; flex-wrap:wrap; gap:.3rem .6rem; align-items:center; }
.td-los .td-tijdlijn { margin-left:auto; }
.td-los > details { flex-basis:100%; }
.td-kandidaten { list-style:none; padding:0; margin:.2rem 0; font-size:var(--f-13); flex-basis:100%; } .td-kandidaten li { display:flex; flex-wrap:wrap; gap:.3rem; align-items:center; margin:.3rem 0; } .td-kandidaten .td-chip { margin:0; }
.td-ev-meer > summary { cursor:pointer; font-size:var(--f-13); font-weight:500; color:var(--blauw); padding:.3rem 0; list-style:none; } .td-ev-meer > summary::-webkit-details-marker { display:none; }
.td-ev-meer > summary::before { content:'+ '; }
.td-ev-meer[open] > summary::before { content:'− '; }

/* ---------- het paneel: één ontwikkeling ---------- */
.td-paneel { position:sticky; top:5.5rem; max-height:calc(100vh - 6.5rem); overflow:auto; background:#fff; border:1px solid var(--lijn); border-radius:var(--r); padding:1.1rem 1.2rem 1.3rem; box-shadow:var(--schaduw); scrollbar-width:thin; scrollbar-color:#c3d3df transparent; }
.td-paneel::-webkit-scrollbar { width:8px; } .td-paneel::-webkit-scrollbar-thumb { background:#c3d3df; border-radius:8px; border:2px solid #fff; }
.td-paneel-kop { margin-bottom:1rem; }
.td-paneel-kop .td-meta { display:flex; flex-wrap:wrap; gap:.4rem; align-items:center; margin:0 0 .5rem; font-size:var(--f-13); color:var(--zacht); }
.td-paneel-kop h3 { font-size:var(--f-24); margin:0 0 .35rem; line-height:1.2; }
.td-paneel-kop .td-lede { font-size:var(--f-15); color:var(--inkt-2); margin:0 0 .6rem; max-width:none; }
.td-pad-route { display:flex; flex-wrap:wrap; gap:.2rem .35rem; align-items:center; font-size:var(--f-13); color:var(--inkt-2); margin:0; }
.td-pad-route .td-ico { color:var(--onb); width:.8rem; }
.td-pad-route .td-bak { font-size:var(--f-13); }
.td-sectie { border-top:1px solid var(--lijn-2); padding:1rem 0 .2rem; margin-top:.5rem; }
.td-sectie-kop { display:flex; gap:.5rem; align-items:center; margin:0 0 .6rem; }
.td-sectie-kop h4 { margin:0; font-size:var(--f-15); color:var(--inkt); display:inline-flex; gap:.5rem; align-items:center; }
.td-sectie-kop h4 .td-ico { color:var(--blauw); width:1.1rem; height:1.1rem; }
.td-sectie-kop .td-echt-tag, .td-sectie-kop .td-nep-tag { margin-left:auto; }
.td-sectie p { font-size:var(--f-14); margin:.3rem 0; color:var(--inkt-2); }
.td-sectie p strong { color:var(--inkt); }
.td-feiten { display:grid; grid-template-columns:7rem minmax(0,1fr); gap:.35rem .8rem; font-size:var(--f-14); margin:.4rem 0; }
.td-feiten dt { color:var(--zacht); } .td-feiten dd { color:var(--inkt); }
.td-feiten dd .td-muted { font-weight:400; }
.td-fasespoor { display:grid; grid-template-columns:repeat(5,1fr); gap:3px; list-style:none; padding:0; margin:.5rem 0 0; font-size:.7rem; color:var(--zacht); }
.td-fasespoor li { position:relative; padding-top:.7rem; text-align:center; white-space:nowrap; color:transparent; }
.td-fasespoor li.td-nu { color:var(--blauw); overflow:visible; }
.td-fasespoor li::before { content:''; position:absolute; top:.15rem; left:0; right:0; height:.3rem; background:var(--lijn-2); border-radius:2px; }
.td-fasespoor li.td-voor::before { background:#b9d8ea; } .td-fasespoor li.td-nu::before { background:var(--blauw); } .td-fasespoor li.td-nu { color:var(--blauw); font-weight:600; }
.td-fasespoor.td-afbouw li.td-voor::before { background:#cdd7df; } .td-fasespoor.td-afbouw li.td-nu::before { background:var(--inkt-2); } .td-fasespoor.td-afbouw li.td-nu { color:var(--inkt-2); }
/* onderwerp: waar gaat het over */
.td-onderwerp { background:var(--lucht); border-radius:var(--r-s); padding:.9rem 1rem; margin:.2rem 0 .4rem; }
.td-onderwerp-naam { display:flex; gap:.55rem; align-items:center; font-size:var(--f-17); font-weight:600; color:var(--blauw); margin:0 0 .3rem; }
.td-onderwerp-naam .td-ico { color:var(--cyaan); stroke-width:2.2; width:1.2rem; height:1.2rem; }
.td-onderwerp-kleur { font-size:.72rem; font-weight:500; text-transform:uppercase; letter-spacing:.03em; color:var(--inkt-2); background:#fff; border-radius:var(--r-xs); padding:.05rem .4rem; margin-left:auto; }
.td-onderwerp p { margin:.25rem 0; color:var(--inkt-2); font-size:var(--f-14); }
.td-onderwerp .td-mech { display:flex; flex-wrap:wrap; gap:.3rem; margin:.4rem 0 .2rem; }
.td-onderwerp .td-mech span { background:#fff; border-radius:var(--r-xs); padding:.1rem .5rem; font-size:var(--f-13); color:var(--blauw); }
.td-tegenvraag { border-left:2px solid var(--cyaan); padding:.1rem 0 .1rem .7rem; margin:.6rem 0 0; font-size:var(--f-14); color:var(--inkt); font-style:italic; }
.td-tegenvraag span { display:block; font-style:normal; font-size:.72rem; color:var(--zacht); text-transform:uppercase; letter-spacing:.03em; margin-bottom:.1rem; }
/* duiding: wat RVO ermee kan */
.td-duiding { border:1px solid #b9d8ea; border-radius:var(--r); overflow:hidden; margin:.3rem 0 .2rem; background:#fff; }
.td-duiding-kop { background:var(--blauw); color:#fff; padding:.8rem 1rem .75rem; display:flex; gap:.6rem; align-items:center; }
.td-duiding-kop h4 { margin:0; color:#fff; font-size:var(--f-17); display:inline-flex; gap:.5rem; align-items:center; }
.td-duiding-kop h4 .td-ico { width:1.15rem; height:1.15rem; }
.td-duiding-kop .td-nep-tag { margin-left:auto; background:rgba(255,255,255,.12); color:#fff; border-color:rgba(255,255,255,.4); }
.td-duiding-body { padding:.4rem 1rem .9rem; }
.td-duid-rij { padding:.7rem 0; border-bottom:1px solid var(--lijn-2); }
.td-duid-rij:last-of-type { border-bottom:0; }
.td-duid-l { display:flex; gap:.4rem; align-items:center; font-size:.72rem; font-weight:600; text-transform:uppercase; letter-spacing:.04em; color:var(--zacht); margin:0 0 .25rem; }
.td-duid-l .td-tip { margin-left:auto; }
.td-duid-waarde { font-size:var(--f-15); font-weight:600; color:var(--inkt); margin:0; line-height:1.35; }
.td-duid-waarde .td-kans { font-weight:500; color:var(--zacht); font-size:var(--f-13); margin-left:.3rem; }
.td-duid-rij p.td-small { margin:.2rem 0 0; color:var(--inkt-2); }
.td-richtingen { list-style:none; margin:.35rem 0 0; padding:0; display:grid; gap:.25rem; }
.td-richtingen li { font-size:var(--f-14); color:var(--inkt); display:flex; gap:.5rem; align-items:flex-start; }
.td-richtingen li .td-ico { color:var(--blauw); margin-top:.25rem; width:.85rem; }
.td-richtingen-alle li { color:var(--inkt-2); font-size:var(--f-13); } .td-richtingen-alle li .td-ico { color:var(--onb); }
.td-instr-lijst { list-style:none; padding:0; margin:.35rem 0 0; display:grid; gap:.35rem; }
.td-instr-lijst li { display:grid; grid-template-columns:auto minmax(0,1fr); gap:.2rem .6rem; font-size:var(--f-14); align-items:baseline; }
.td-instr-lijst li strong { color:var(--inkt); font-weight:600; } .td-instr-lijst li span.td-uitleg-l { grid-column:2; font-size:var(--f-13); color:var(--zacht); }
.td-is { display:inline-flex; gap:.3rem; align-items:center; font-size:.72rem; font-weight:600; border-radius:var(--r-xs); padding:.1rem .45rem .1rem .35rem; white-space:nowrap; }
.td-is .td-ico { stroke-width:2.6; width:.8rem; height:.8rem; }
.td-is-werkt { background:var(--eco-licht); color:var(--eco); } .td-is-tekort { background:var(--soc-licht); color:var(--soc); } .td-is-ontbreekt { background:var(--violet); color:#fff; } .td-is-onbekend { background:#fff; color:var(--zacht); border:1px dashed #b9cedd; }
.td-is-uitleg { display:block; margin-top:.15rem; }
.td-bakcellen { display:inline-flex; gap:.3rem; vertical-align:middle; }
.td-bc { display:inline-flex; flex-direction:column; align-items:center; min-width:3rem; padding:.2rem .4rem; border-radius:var(--r-xs); font-weight:600; font-size:var(--f-15); border:1px solid var(--lijn); background:#fff; color:var(--inkt); }
.td-bc i { font-style:normal; font-weight:500; font-size:.62rem; letter-spacing:.03em; text-transform:uppercase; color:var(--zacht); }
.td-bc-2 { background:var(--blauw); border-color:var(--blauw); color:#fff; } .td-bc-2 i { color:#c9dcec; } .td-bc-1 { background:var(--lucht); border-color:#b9d8ea; color:var(--blauw); } .td-bc-m1 { background:var(--violet-licht); color:var(--violet); border-color:#e4bcd2; }
.td-bakcellen-klein .td-bc { min-width:2.4rem; padding:.05rem .3rem; font-size:var(--f-13); }
.td-duiding-voet { font-size:var(--f-13); color:var(--zacht); margin:.6rem 0 0; }
.td-oordeel { display:flex; flex-wrap:wrap; gap:.35rem; margin-top:.6rem; } .td-root .td-oordeel button { padding:.35rem .7rem; font-size:var(--f-13); }
/* waar het stokt */
.td-knel-kies { display:flex; flex-wrap:wrap; gap:.4rem; align-items:center; margin:.4rem 0 .2rem; }
.td-knel-select { font-size:var(--f-13); max-width:100%; flex:1 1 14rem; }
.td-knel-kaart { background:var(--violet-licht); border-radius:var(--r-s); padding:.7rem .9rem; margin:.3rem 0; }
.td-knel-kaart .td-knel-naam { font-weight:600; color:var(--inkt); margin:0 0 .2rem; display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; }
.td-knel-toets { list-style:none; margin:.4rem 0; padding:0; display:grid; gap:.3rem; font-size:var(--f-13); }
.td-knel-toets li { display:flex; gap:.4rem; align-items:baseline; flex-wrap:wrap; }
/* bewijs */
.td-check { list-style:none; padding:0; margin:.4rem 0; font-size:var(--f-13); display:grid; gap:.2rem; } .td-check li { display:flex; gap:.4rem; align-items:center; color:var(--inkt-2); }
.td-ok .td-ico { color:var(--eco); } .td-nok .td-ico { color:var(--violet); }
.td-evlijst { display:grid; gap:.35rem; margin-top:.5rem; }
.td-ev { background:#fff; border:1px solid var(--lijn); border-radius:var(--r-s); padding:.1rem .7rem; }
.td-ev[open] { border-color:#b9cedd; background:var(--lucht-2); }
.td-ev > summary { display:grid; grid-template-columns:auto auto minmax(0,1fr); grid-template-areas:"d r n" "t t t"; gap:.1rem .5rem; align-items:center; cursor:pointer; padding:.45rem 0; font-size:var(--f-14); list-style:none; }
.td-ev > summary::-webkit-details-marker { display:none; }
.td-ev-datum { grid-area:d; font-size:var(--f-13); color:var(--zacht); } .td-ev > summary .td-rchip { grid-area:r; justify-self:start; } .td-ev-n { grid-area:n; justify-self:end; font-size:var(--f-13); color:var(--zacht); white-space:nowrap; } .td-ev-t { grid-area:t; font-weight:500; color:var(--inkt); line-height:1.35; }
.td-pubs { list-style:none; margin:.2rem 0 .5rem; padding:0 0 0 .7rem; border-left:2px solid var(--lijn); display:grid; gap:.45rem; }
.td-pub { display:grid; gap:.15rem; } .td-pub-t { font-size:var(--f-14); color:var(--inkt); }
.td-pub-knoppen { display:flex; flex-wrap:wrap; gap:.35rem; margin-top:.15rem; }
.td-pub-passage { font-size:var(--f-13); font-style:italic; color:var(--inkt-2); }
.td-ankers { margin:.3rem 0; padding-left:1rem; font-size:var(--f-13); color:var(--inkt-2); } .td-ankers li { margin:.2rem 0; } .td-ankers .td-code { margin-right:.2rem; }
.td-passage { display:block; font-size:var(--f-13); font-style:italic; color:var(--inkt-2); border-left:2px solid var(--lijn); padding-left:.6rem; margin-top:.3rem; }

/* ---------- vingerafdruk van een signaal ---------- */
.td-feit { margin:0 0 .6rem; font-size:var(--f-14); } .td-feit dt { color:var(--zacht); font-size:var(--f-13); } .td-feit dd { margin:.15rem 0; color:var(--inkt-2); }
.td-stap { border-top:1px solid var(--lijn-2); margin-top:.9rem; padding-top:.8rem; }
.td-stap-kop { margin:0 0 .4rem; font-weight:600; color:var(--inkt); display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; font-size:var(--f-15); }
.td-stap-kop > span { display:inline-grid; place-items:center; width:1.4rem; height:1.4rem; border-radius:50%; background:var(--blauw); color:#fff; font-size:.75rem; font-weight:600; }
.td-stap-jev { background:var(--lucht-2); border-radius:var(--r-s); padding:.8rem .8rem .5rem; border-top:0; }
.td-aanroep { margin:.8rem 0 .25rem; font-size:.72rem; font-weight:600; letter-spacing:.04em; text-transform:uppercase; color:var(--violet); }
.td-legenda-band { display:flex; flex-wrap:wrap; gap:.3rem; margin:.3rem 0 .5rem; font-size:.72rem; }
.td-legenda-band span { border-radius:var(--r-xs); padding:.1rem .45rem; }
.td-legenda-band .td-b-hoog { background:var(--blauw); color:#fff; } .td-legenda-band .td-b-twijfel { background:#cfe3f1; color:var(--blauw); } .td-legenda-band .td-b-af { background:var(--lijn-2); color:var(--zacht); }
.td-opt { display:grid; grid-template-columns:minmax(0,1fr) 5.5rem 2.6rem; gap:.5rem; align-items:center; font-size:var(--f-13); margin:.15rem 0; }
.td-opt-l { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--inkt-2); }
.td-bar { position:relative; height:.4rem; background:var(--lijn-2); border-radius:.2rem; }
.td-bar i { position:absolute; left:0; top:0; bottom:0; border-radius:.2rem; background:#c3ccd4; }
.td-bar b { position:absolute; top:-.15rem; bottom:-.15rem; width:1px; background:#9fb0bf; }
.td-b-hoog .td-bar i { background:var(--blauw); } .td-b-twijfel .td-bar i { background:#8fbbe0; } .td-b-af { color:var(--zacht); }
.td-num { text-align:right; font-weight:500; } .td-b-hoog .td-num { color:var(--blauw); font-weight:600; }
.td-vr { border-bottom:1px solid var(--lijn-2); padding:.3rem 0; } .td-vr summary { cursor:pointer; display:grid; grid-template-columns:5.6rem minmax(0,1fr); gap:.1rem .5rem; font-size:var(--f-13); list-style:none; }
.td-vr summary::-webkit-details-marker { display:none; }
.td-vr-as { font-size:.62rem; font-weight:600; text-transform:uppercase; letter-spacing:.04em; border-radius:var(--r-xs); padding:.05rem .35rem; width:max-content; align-self:start; }
.td-as-signaal .td-vr-as, .td-vr-as.td-as-signaal { background:var(--lijn-2); color:var(--inkt-2); } .td-as-innovatie .td-vr-as, .td-vr-as.td-as-innovatie { background:var(--econ-licht); color:var(--econ); }
.td-as-transitie .td-vr-as, .td-vr-as.td-as-transitie { background:var(--lucht); color:var(--blauw); } .td-as-duiding .td-vr-as, .td-vr-as.td-as-duiding { background:var(--soc-licht); color:var(--soc); } .td-as-ontwikkeling .td-vr-as, .td-vr-as.td-as-ontwikkeling { background:var(--violet-licht); color:var(--violet); }
.td-vr-t { color:var(--zacht); } .td-vr-a { grid-column:2; font-weight:500; color:var(--inkt); } .td-vr-a b { color:var(--blauw); font-weight:600; }
.td-vr[open] summary { margin-bottom:.3rem; }

/* ---------- blokken op de andere tabbladen ---------- */
.td-blok { background:#fff; border:1px solid var(--lijn); border-radius:var(--r); padding:1.2rem 1.4rem; margin:0 0 1rem; }
.td-blok > p { margin:.1rem 0 .7rem; color:var(--inkt-2); }
.td-klap > summary { cursor:pointer; display:flex; align-items:center; gap:.5rem; list-style:none; }
.td-klap > summary::-webkit-details-marker { display:none; }
.td-klap > summary::before { content:''; width:.45rem; height:.45rem; border-right:1.5px solid var(--zacht); border-bottom:1.5px solid var(--zacht); transform:rotate(-45deg); transition:transform .15s ease; margin:0 .3rem 0 .1rem; }
.td-klap[open] > summary::before { transform:rotate(45deg); }
.td-klap > summary h3 { margin:0; font-size:var(--f-17); }
.td-klap[open] > summary { margin-bottom:.8rem; }
.td-held { background:var(--blauw); color:#fff; border-radius:var(--r); padding:2rem 2rem 1.8rem; margin-bottom:1rem; }
.td-held h2 { color:#fff; font-size:var(--f-30); margin:0 0 .5rem; letter-spacing:-.02em; } .td-held .td-eyebrow { color:#c9dcec; }
.td-held .td-small { color:#dbe7f2; } .td-held .td-muted { color:#b9cfe3; } .td-held .td-code { color:#dbe7f2; }
.td-lede { font-size:var(--f-17); max-width:62ch; margin:.3rem 0 1rem; line-height:1.5; text-wrap:pretty; }
.td-held-knoppen { display:flex; flex-wrap:wrap; gap:.5rem; margin-top:1rem; }
.td-root .td-held button { background:#fff; color:var(--blauw); } .td-root .td-held button:hover:not(:disabled) { background:var(--lucht); color:var(--blauw); }
.td-twee { display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:1.2rem; }
.td-uitleg { font-size:var(--f-14); padding-left:1.1rem; color:var(--inkt-2); } .td-uitleg li { margin:.3rem 0; } .td-uitleg strong { color:var(--inkt); }
.td-ladder { display:flex; flex-direction:column; max-width:46rem; }
.td-laag { background:#fff; border:1px solid var(--lijn); border-radius:var(--r-s); padding:.6rem .8rem; display:flex; flex-direction:column; gap:.1rem; }
.td-laag strong { color:var(--blauw); } .td-laag span { font-size:var(--f-14); color:var(--inkt-2); }
.td-laag-snij { border-color:var(--violet); box-shadow:inset 0 0 0 1px var(--violet); } .td-laag-snij strong { color:var(--violet); }
.td-snij { display:grid; grid-template-columns:minmax(0,1fr) 10rem; gap:.6rem; align-items:center; }
.td-lens-kaart { border:1px dashed var(--violet); border-radius:var(--r-s); padding:.5rem .6rem; font-size:var(--f-13); color:var(--violet); background:#fff; text-align:center; }
.td-pijl { display:flex; justify-content:center; color:var(--onb); line-height:1; padding:.15rem 0; }
.td-pijl .td-ico { width:1rem; height:1rem; }
.td-chips-rij { display:flex; flex-wrap:wrap; gap:.3rem; }
.td-hp-rij { display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:.6rem; margin:.6rem 0; }
.td-hp { background:var(--lucht-2); border:1px solid var(--lijn-2); border-radius:var(--r-s); padding:.75rem .9rem; } .td-hp strong { color:var(--blauw); display:block; margin-bottom:.3rem; } .td-hp ul { margin:0; }
.td-pijplijn h3 { margin-bottom:.2rem; }
.td-assen { display:flex; flex-wrap:wrap; gap:.5rem; align-items:stretch; margin:.8rem 0 1rem; }
.td-as-kaart { flex:1 1 11rem; border:1px solid var(--lijn); border-radius:var(--r-s); padding:.6rem .75rem; display:flex; flex-direction:column; gap:.15rem; font-size:var(--f-13); background:#fff; color:var(--inkt-2); }
.td-as-kaart strong { color:var(--inkt); font-size:var(--f-14); } .td-as-plus { align-self:center; font-weight:500; font-size:1.2rem; color:var(--zacht); }
.td-as-kaart.td-as-transitie { border-top:3px solid var(--blauw); } .td-as-kaart.td-as-innovatie { border-top:3px solid var(--cyaan); } .td-as-kaart.td-as-pad { border-top:3px solid var(--onb); } .td-as-kaart.td-as-ontwikkeling { border-top:3px solid var(--violet); background:var(--violet-licht); }
.td-pijp { list-style:none; padding:0; display:grid; grid-template-columns:repeat(auto-fill, minmax(14rem,1fr)); gap:.6rem; margin:.6rem 0; }
.td-pijp-stap { border:1px solid var(--lijn); border-radius:var(--r-s); padding:.7rem .8rem; display:flex; flex-direction:column; gap:.3rem; font-size:var(--f-13); background:#fff; color:var(--inkt-2); margin:0; }
.td-pijp-stap strong { color:var(--inkt); font-size:var(--f-14); }
.td-st-nr { display:inline-grid; place-items:center; width:1.4rem; height:1.4rem; border-radius:50%; background:var(--lucht); color:var(--blauw); font-size:.75rem; font-weight:600; }
.td-pijp-stap.td-as-transitie .td-st-nr { background:var(--blauw); color:#fff; } .td-pijp-stap.td-as-innovatie .td-st-nr { background:var(--econ-licht); color:var(--econ); } .td-pijp-stap.td-as-ontwikkeling .td-st-nr { background:var(--violet); color:#fff; } .td-pijp-stap.td-as-duiding .td-st-nr { background:var(--soc-licht); color:var(--soc); }
.td-pijp-crit { color:var(--zacht); } .td-pijp-crit b { color:var(--inkt-2); font-weight:600; }
.td-wie { font-size:.7rem; font-weight:500; border-radius:var(--r-xs); padding:.05rem .4rem; background:var(--lijn-2); color:var(--inkt-2); width:max-content; }
.td-wie-jev { background:var(--lucht); color:var(--blauw); } .td-wie-taalmodel { background:var(--econ-licht); color:var(--econ); }
.td-kritisch summary { cursor:pointer; font-weight:500; color:var(--blauw); list-style:none; } .td-kritisch summary::-webkit-details-marker { display:none; }
.td-echt ul { padding-left:1.1rem; font-size:var(--f-14); color:var(--inkt-2); } .td-echt li { margin:.35rem 0; } .td-echt strong { color:var(--inkt); }
.td-wat-l { font-size:.72rem; font-weight:600; letter-spacing:.04em; text-transform:uppercase; color:var(--zacht); margin:0 0 .3rem; }
.td-wat-zin { font-size:var(--f-15); font-weight:500; color:var(--inkt); }
.td-skelet { background:var(--violet-licht); border-radius:var(--r-s); padding:.8rem 1rem; margin-bottom:.8rem; font-size:var(--f-14); } .td-skelet ul { padding-left:1.1rem; margin:.3rem 0; } .td-skelet li { margin:.25rem 0; }
.td-jev-detail { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.2fr); gap:1.2rem; align-items:start; scroll-margin-top:7rem; }
.td-filters { display:flex; flex-wrap:wrap; gap:.5rem; align-items:center; margin:.4rem 0 .8rem; }
.td-zoek { max-width:22rem; width:100%; margin:0; } .td-jev-opg { width:auto; max-width:22rem; }
.td-verdelingen { display:grid; grid-template-columns:repeat(auto-fill, minmax(13rem,1fr)); gap:.6rem; }
.td-verdeling { border:1px solid var(--lijn); border-radius:var(--r-s); padding:.6rem .7rem; font-size:var(--f-13); background:#fff; } .td-verdeling p { margin:0 0 .4rem; display:flex; gap:.4rem; align-items:center; flex-wrap:wrap; }
.td-vd-rij { display:grid; grid-template-columns:minmax(0,1fr) 4.5rem 1.4rem; gap:.4rem; align-items:center; margin:.15rem 0; color:var(--inkt-2); }
.td-vd-rij span { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; } .td-vd-rij i { display:block; height:.4rem; background:var(--blauw); border-radius:.2rem; max-width:100%; } .td-vd-rij b { text-align:right; }
.td-stroom-scroll, .td-tabel-scroll { overflow-x:auto; }
.td-stroom { width:100%; min-width:66rem; height:auto; font-size:12px; }
.td-stroom text { fill:var(--inkt); }
.td-stroom .td-kolom { font-weight:600; fill:var(--zacht); font-size:11px; letter-spacing:.04em; text-transform:uppercase; }
.td-stroom .td-halo { paint-order:stroke; stroke:#fff; stroke-width:4px; stroke-linejoin:round; }
.td-stroom .td-tr { font-weight:600; fill:var(--blauw); font-size:13px; }
.td-l { fill:none; stroke-width:2; opacity:.5; }
.td-l.td-r-versterkt { stroke:var(--vers); } .td-l.td-r-verzwakt, .td-l.td-r-remt { stroke:var(--verz); } .td-l.td-r-gemengd { stroke:var(--gem); } .td-l.td-r-onbekend { stroke:var(--onb); }
.td-l-twijfel { stroke-dasharray:4 3; stroke-width:1.5; } .td-l-los { stroke-dasharray:2 3; }
.td-l-vast { stroke:#aebfcd; stroke-width:2.5; } .td-l-ook { stroke:#aebfcd; stroke-width:1.5; stroke-dasharray:5 4; fill:none; }
.td-k { fill:var(--blauw); } .td-k-tr { fill:var(--blauw); } .td-k-concept { fill:#fff; stroke:var(--blauw); stroke-dasharray:3 2; }
.td-k-sig.td-r-versterkt { fill:var(--vers); } .td-k-sig.td-r-verzwakt, .td-k-sig.td-r-remt { fill:var(--verz); } .td-k-sig.td-r-gemengd { fill:var(--gem); } .td-k-sig.td-r-onbekend { fill:var(--onb); }
.td-k-trend { fill:var(--blauw); } .td-k-ontwikkeling { fill:#5c8fc2; } .td-k-kandidaat { fill:#fff; stroke:var(--blauw); } .td-k-remt { fill:var(--violet) !important; }
.td-s, .td-s-ont { cursor:pointer; } .td-hit { fill:transparent; }
.td-s:hover text, .td-s:focus text, .td-s-ont:hover text { fill:var(--violet); }
.td-s:focus { outline:none; } .td-s:focus-visible .td-hit { stroke:var(--violet); stroke-width:2; }
.td-focus .td-l { opacity:.1; } .td-focus .td-l.td-on { opacity:1; stroke-width:3; }
.td-focus .td-s text { fill:#9aabb9; } .td-focus .td-s.td-on text { fill:var(--inkt); font-weight:600; }
.td-focus .td-on text { fill:var(--inkt) !important; font-weight:600; }
.td-s-l-klein { display:none; } .td-s:hover .td-s-l-klein, .td-s.td-on .td-s-l-klein { display:inline; }
.td-stroom-hoog { max-height:80vh; overflow:auto; }
.td-schakel { display:inline-flex; gap:.5rem; align-items:center; font-weight:500; margin:.2rem 0 .6rem; font-size:var(--f-14); } .td-schakel input { width:auto; margin:0; display:inline; accent-color:var(--blauw); }
.td-tabel { width:100%; border-collapse:separate; border-spacing:0; font-size:var(--f-14); min-width:46rem; }
.td-tabel th, .td-tabel td { border-bottom:1px solid var(--lijn-2); padding:.55rem .6rem; text-align:left; vertical-align:top; color:var(--inkt-2); }
.td-tabel thead th { font-size:.72rem; text-transform:uppercase; letter-spacing:.04em; color:var(--zacht); font-weight:600; }
.td-tabel tbody th { font-weight:600; color:var(--inkt); min-width:13rem; }
.td-matrix { min-width:72rem; } .td-matrix td { font-size:var(--f-13); } .td-leeg-cel { color:var(--onb); text-align:center; }
.td-jevmatrix { min-width:86rem; font-size:var(--f-13); } .td-jevmatrix th, .td-jevmatrix td { padding:.35rem .45rem; white-space:nowrap; }
.td-jevmatrix thead th { position:sticky; top:0; background:#fff; z-index:1; box-shadow:0 1px 0 var(--lijn); }
.td-jevmatrix thead th.td-as-transitie { color:var(--blauw); } .td-jevmatrix thead th.td-as-innovatie { color:var(--econ); } .td-jevmatrix thead th.td-as-duiding { color:var(--soc); } .td-jevmatrix thead th.td-as-ontwikkeling { color:var(--violet); }
.td-jevmatrix tbody tr { cursor:pointer; } .td-jevmatrix tbody tr:hover { background:var(--lucht-2); } .td-jevmatrix .td-rij-sel { background:var(--lucht); }
.td-jevmatrix td.td-b-twijfel { color:#4a77a8; font-style:italic; } .td-cel-echt { box-shadow:inset 0 0 0 1px #9dd3aa; }
.td-jev-scroll { max-height:70vh; overflow:auto; border:1px solid var(--lijn); border-radius:var(--r-s); }
.td-kaart-blok { border:1px solid var(--lijn); border-radius:var(--r); background:#fff; padding:.6rem 1.2rem; margin:0 0 .7rem; }
.td-kaart-blok > summary { cursor:pointer; list-style:none; display:flex; align-items:center; gap:.6rem; padding:.3rem 0; } .td-kaart-blok > summary::-webkit-details-marker { display:none; }
.td-kaart-blok > summary::before { content:''; width:.45rem; height:.45rem; border-right:1.5px solid var(--zacht); border-bottom:1.5px solid var(--zacht); transform:rotate(-45deg); transition:transform .15s ease; margin:0 .3rem 0 .1rem; } .td-kaart-blok[open] > summary::before { transform:rotate(45deg); }
.td-kaart-blok > summary h3 { margin:0; font-size:var(--f-17); }
.td-kaart-blok[open] > summary { margin-bottom:.6rem; border-bottom:1px solid var(--lijn-2); padding-bottom:.6rem; }
.td-kaart-blok > :last-child { margin-bottom:.6rem; }
.td-kaart-tabel { font-size:var(--f-13); } .td-kaart-tabel th[scope=row] { text-align:left; vertical-align:top; min-width:11rem; } .td-kaart-tabel td { vertical-align:top; }
.td-kaart-opgave { border-top:1px solid var(--lijn-2); padding-top:.6rem; margin-top:.8rem; } .td-kaart-opgave h4 { margin:.2rem 0 .3rem; }

/* instrumenten: genoemd, past, gat */
.td-ins { display:inline-block; margin:0 .25rem .25rem 0; padding:.12rem .45rem; border-radius:.35rem; font-size:.78rem; font-weight:650; border:1px solid var(--lijn); background:#fff; color:#17324d; }
.td-ins small { font-weight:500; color:var(--zacht); }
.td-ins-genoemd { border-color:var(--blauw); background:var(--lucht); color:var(--blauw); }
.td-ins-genoemd.td-ins-schiet_tekort { border-color:var(--violet); background:#f6e5ee; color:var(--violet); }
.td-ins-buiten { border-style:dashed; }
.td-ins-past { border-style:dashed; border-color:#9cc9d9; }
.td-ins-st-tijdelijk_gesloten, .td-ins-st-doorlopend { color:var(--zacht); }
.td-ins-gat { border-color:var(--violet); color:var(--violet); background:#fff; font-weight:600; }
.td-ins-kop { display:inline-block; min-width:9.5rem; font-size:.78rem; font-weight:750; color:var(--zacht); }
.td-instr-lijst { list-style:none; padding:0; margin:.2rem 0 .5rem; display:grid; gap:.3rem; }
.td-ins-alg { color:var(--zacht); font-weight:500; }
.td-instr-oordeel li { display:block; }
.td-jev-opg { max-width:100%; }
.td-kaart-blok .td-code, .td-blok .td-code { white-space:normal; overflow-wrap:anywhere; }
/* ---------- schermbreedte ---------- */
@media (max-width: 1100px) { .td-main { grid-template-columns:minmax(0,1fr) 24rem; } }
@media (max-width: 1000px) { .td-main { grid-template-columns:1fr; } .td-paneel { position:static; max-height:none; } .td-visie { grid-template-columns:1fr; } .td-jev-detail { grid-template-columns:1fr; } .td-transities { grid-template-columns:1fr; } .td-root .td-trans { min-height:0; } }
@media (max-width: 720px) { .td-twee { grid-template-columns:1fr; } .td-filterbalk-r { margin-left:0; } .td-snij { grid-template-columns:1fr; } .td-feiten { grid-template-columns:1fr; gap:.1rem .8rem; } .td-feiten dt { margin-top:.4rem; } .td-deelblok > summary { grid-template-columns:auto minmax(0,1fr); grid-template-areas:"pijl kop" "pijl meta" "pijl status"; } .td-deelblok > summary .td-status { justify-self:start; margin-top:.2rem; } .td-held { padding:1.4rem 1.2rem; } .td-held h2 { font-size:var(--f-24); } .td-paneel { padding:1rem; } }
`;

  // ------------------------------------------------------------------ hulpjes
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const getal = k => (k || 0).toFixed(2).replace('.', ',');
  const kort = (tekst, n) => { tekst = String(tekst || ''); return tekst.length > n ? tekst.slice(0, n - 1) + '…' : tekst; };
  const band = k => k >= HOOG ? 'hoog' : k >= KANDIDAAT ? 'twijfel' : 'af';
  const opgaveVan = id => OPGAVEN.find(o => o.id === id);
  const deelVan = id => OPGAVEN.flatMap(o => o.deel || []).find(d => d.id === id);

  // ------------------------------------------------------------------ nep-Jev: regels die de indeling nabootsen
  // Alles hieronder is VERZONNEN voor de demo. Echt zijn alleen: titel, samenvatting, gebeurtenissen, bron, datum,
  // de triage-uitkomst en -kansen van Jev op de deelopgaven en het afbouwpad, en de ontwikkelingen uit de baseline.
  const hash = text => { let h = 2166136261; for (const c of String(text)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return (h >>> 0) / 4294967295; };
  const WOORDEN = {
    ferment: ['precision ferment', 'precisiefermentatie', 'fermentat', 'mycoprotein', 'mycoproteïne', 'biomass ferment', 'microbial protein', 'single-cell', 'yeast', 'gist', 'fungi', 'schimmel'],
    kweek: ['cultivated', 'kweekvlees', 'cell-based', 'cell-cultivated', 'cellular agriculture', 'plant cell', 'celkweek', 'lab-grown'],
    rest: ['reststroom', 'side stream', 'side-stream', 'upcycl', 'by-product', 'bijproduct', 'waste', 'brewer', 'spent grain', 'valoris'],
    ngt: ['ngt', 'crispr', 'gene edit', 'genome edit', 'veredeling', 'breeding'],
    gewas: ['biocontrol', 'biopesticide', 'biologische gewasbescherming', 'crop protection'],
    stimulant: ['biostimul'],
    voer: ['feed', 'diervoer', 'veevoer', 'methane', 'methaan', 'rumen', 'pens'],
    alg: ['algae', 'alg', 'seaweed', 'zeewier', 'microalg'],
    biobased: ['biobased', 'bio-based', 'biomaterial', 'bioplastic', 'chemicals', 'biochemie', 'biomanufactur'],
    enzym: ['enzym'],
    vet: ['fat', 'vet ', 'vetten', 'oil', 'olie', 'palm'],
    consumptie: ['consument', 'consumer', 'supermarkt', 'supermarket', 'retail', 'kantine', 'campus', 'diet', 'dieet', 'menu', 'schap', 'shelf', 'hybrid', 'hybride', 'plantaardig eten', 'plant-based diet'],
    afbouw: ['veestapel', 'uitkoop', 'phase out', 'phase-out', 'uitfaser', 'minder vlees', 'less meat', 'krimp van de'],
    remt: ['clos', 'sluit', 'shut', 'bankrupt', 'faillis', 'insolv', 'layoff', 'ontslag', 'delay', 'uitstel', 'cancel', 'stopt', 'halt', 'decline', 'daalt', 'disappoint', 'teleurgesteld', 'struggl', 'bids for', 'biedingen', 'pause', 'schaars', 'onder druk', 'tekort', 'shortage'],
    groei: ['raise', 'raises', 'secures', 'launch', 'opens', 'expands', 'groei', 'growth', 'scale', 'opschal', 'investment', 'funding', 'partnership', 'approval', 'goedkeur'],
    regels: ['toelating', 'approval', 'novel food', 'efsa', 'regulat', 'vergunning', 'permit', 'claim', 'wetgeving', 'legislation', 'biotech act'],
    geld: ['investor', 'investeerder', 'funding gap', 'raise', 'capital', 'kapitaal', 'financ', 'faillis', 'bankrupt', 'insolv'],
    capaciteit: ['capacity', 'capaciteit', 'pilot plant', 'facility', 'fabriek', 'plant ', 'scale-up', 'opschal'],
    markt: ['consumer acceptance', 'acceptatie', 'sales', 'afzet', 'demand', 'vraag naar', 'price', 'prijs'],
    talent: ['talent', 'skills', 'arbeidsmarkt'],
    nlInstr: ['rvo', 'groeifonds', 'ngf', 'provincie', 'province', 'wbso', 'mit-regeling', 'biotech booster', 'bom', 'oost nl', 'innovatiekrediet', 'foodvalley', 'subsidie'],
    euInstr: ['eic', 'horizon', 'european innovation council', 'eu funding', 'eu grant', 'business finland', 'grant'],
    besluit: ['kabinet', 'minister', 'commission', 'commissie', 'parliament', 'kamer', 'wet ', 'law', 'strategy', 'strategie', 'eiwitplan', 'protein plan'],
    oproep: ['calls for', 'oproep', 'pleit', 'urges', 'actieplan', 'action plan', 'manifest'],
    natuur: ['stikstof', 'nitrogen', 'biodivers', 'natuur', 'nature', 'pesticide', 'ammonia', 'ammoniak'],
    verdien: ['boer', 'farmer', 'inkomen', 'income', 'verdienmodel', 'veehouder', 'tuinder'],
    vis: ['visser', 'fisher', 'aquacult', 'viskweek', 'zeewier', 'seaweed', 'kweekvis'],
    keten: ['korte keten', 'short chain', 'contract', 'coöperat', 'cooperativ', 'verdienmodel', 'business model', 'financiering', 'ketenpartij'],
    trueprice: ['true pric', 'true value', 'full cost', 'ecosysteemdienst', 'externe kosten'],
    dier: ['dierenwelzijn', 'animal welfare', 'dierwaardig', 'welzijn van dieren'],
    bodem: ['bodem', 'soil', 'water', 'irrigat'],
    gebied: ['regio', 'region', 'platteland', 'rural', 'gebied'],
    klimaat: ['co2', 'klimaat', 'climate', 'emissie', 'emission', 'carbon', 'broeikas', 'greenhouse'],
    industrie: ['chemic', 'biobased', 'industrie', 'industrial', 'plastic', 'materials', 'biomanufactur', 'fossil', 'fossiel', 'palm'],
    economie: ['investment', 'investering', 'funding', 'raise', 'startup', 'start-up', 'scale-up', 'vestig', 'relocat', 'export', 'jobs', 'banen', 'acquisition', 'overname', 'ecosystem', 'ecosysteem'],
    vertrek: ['vertrek', 'relocat', 'leaves the netherlands', 'moves to', 'verhuist'],
    pilot: ['pilot'], demo: ['demonstrat', 'demo plant', 'first-of-a-kind'],
    // Woorden voor de twee voorbeeldlenzen. Een echte lens heeft eigen bronnen en scope.
    regen: ['regenerat', 'bodemleven', 'soil health', 'soil carbon', 'kruidenrijk', 'agroforest', 'strokenteelt', 'niet-kerend', 'cover crop', 'groenbemester', 'compost', 'biodivers', 'biologische gewasbescherming', 'biocontrol', 'biostimul', 'organic farming'],
    rood: ['pharma', 'therap', 'vaccin', 'clinical', 'klinisch', 'patient', 'patiënt', 'medicijn', 'biopharm', 'antibod', 'gene therapy', 'oncolog']
  };
  const heeft = (s, sleutel) => WOORDEN[sleutel].some(w => s.tekst.includes(w));
  const DEEL_WOORD = {'VT-NATUUR': 'natuur', 'VT-VERDIEN-LT': 'verdien', 'VT-VERDIEN-VIS': 'vis', 'VT-KETEN': 'keten', 'VT-TRUEPRICE': 'trueprice', 'VT-DIER': 'dier', 'VT-WATER': 'bodem', 'VT-BODEM': 'bodem', 'VT-GEBIED': 'gebied'};
  const kies = (s, vraag, k) => .72 + hash(s.id + vraag) * (k || .22);
  const laagK = (s, vraag) => .01 + hash(s.id + vraag) * .13;

  const deelKansen = s => {
    const k = {};
    OPGAVEN.filter(o => o.t === 'LV').forEach(o => o.deel.forEach(d => { k[d.id] = laagK(s, d.id); }));
    Object.entries(s.triage.probs || {}).forEach(([d, p]) => { if (d in k) k[d] = Math.max(k[d], p); });
    (s.triage.matched || []).forEach(d => { if (d in k) k[d] = Math.max(k[d], .75); });
    Object.entries(DEEL_WOORD).forEach(([d, w]) => { if (d in k && heeft(s, w)) k[d] = Math.max(k[d], .55 + hash(s.id + d) * .3); });
    if (!s.triage.probs && !s.triage.matched?.length) {
      if (heeft(s, 'consumptie')) k['VT-GEZOND'] = Math.max(k['VT-GEZOND'], .6);
      if (heeft(s, 'ferment') || heeft(s, 'kweek')) k['VT-EIWIT'] = Math.max(k['VT-EIWIT'], .7);
      if (heeft(s, 'rest')) k['VT-VERSPILLING'] = Math.max(k['VT-VERSPILLING'], .62);
    }
    return k;
  };
  const techVan = s => heeft(s, 'kweek') ? 'TF-08' : heeft(s, 'ferment') && heeft(s, 'vet') ? 'TF-15' : heeft(s, 'ferment') ? 'TF-07' : heeft(s, 'rest') ? 'TF-09' : heeft(s, 'ngt') ? 'TF-01'
    : heeft(s, 'gewas') ? 'TF-02' : heeft(s, 'stimulant') ? 'TF-03' : heeft(s, 'alg') ? 'TF-12' : heeft(s, 'voer') ? 'TF-04' : heeft(s, 'biobased') ? 'TF-13' : heeft(s, 'enzym') ? 'TF-10' : 'geen';
  const typen = s => s.events.map(e => e.type);
  const watVan = s => {
    const t = typen(s);
    if (t.includes('regulatory')) return 'regulatoir_institutioneel';
    if (t.includes('financing')) return 'financiering_investering';
    if (t.includes('facility_announcement') || t.includes('production')) return 'capaciteit_infrastructuur';
    if (t.includes('partnership') || t.includes('acquisition')) return 'organisatie_netwerk';
    if (t.includes('launch')) return heeft(s, 'consumptie') ? 'diffusie_adoptie' : 'markt_commercialisering';
    if (t.includes('research')) return 'proces_technologie';
    if (heeft(s, 'consumptie')) return 'diffusie_adoptie';
    return t.length ? 'structurele_context' : 'geen';
  };
  const richtingVanS = s => { const r = heeft(s, 'remt'), g = heeft(s, 'groei'); return r && g ? 'gemengd' : r ? 'remt' : s.events.length ? 'versterkt' : 'onbekend'; };
  const soortVan = s => {
    const t = typen(s);
    if (s.triage.outcome === 'geen_aansluiting_aangetoond' && !s.trans.EC && !s.trans.KE) return 'geen';
    if (richtingVanS(s) === 'remt' && (heeft(s, 'geld') || heeft(s, 'regels'))) return 'knelpunt_of_toestand';
    if (heeft(s, 'nlInstr') || heeft(s, 'euInstr')) return 'instrument_of_regeling';
    if (t.includes('regulatory') || heeft(s, 'besluit') || heeft(s, 'oproep')) return 'beleid_of_regel';
    if (['financing', 'facility_announcement', 'production', 'acquisition', 'partnership', 'launch'].some(x => t.includes(x))) return 'stap';
    if (richtingVanS(s) === 'remt') return 'knelpunt_of_toestand';
    return t.length ? (t.every(x => x === 'research' || x === 'other') ? 'kennis' : 'stap') : 'geen';
  };
  const faseVanS = s => {
    const t = typen(s);
    if (t.includes('regulatory') || s.v?.soort === 'beleid_of_regel') return 'niet_van_toepassing';
    if (heeft(s, 'pilot')) return 'pilot';
    if (heeft(s, 'demo')) return 'demonstratie';
    if (t.includes('launch')) return 'markt';
    if (t.includes('facility_announcement') || t.includes('production') || heeft(s, 'capaciteit')) return 'opschaling';
    if (t.includes('research')) return 'onderzoek';
    return 'ontwikkeling';
  };
  // Waarneming van een belemmering in het signaal. Geen knelpunt: dat voert de specialist in op de ontwikkeling (transitiekaart, deel 5).
  const knelVan = s => !(heeft(s, 'remt') || s.tekst.includes('knelpunt') || s.tekst.includes('barrier')) ? 'geen' : heeft(s, 'regels') ? 'KS-REGELS' : heeft(s, 'geld') ? 'KS-FINANCIERING'
    : heeft(s, 'capaciteit') ? 'KS-CAPACITEIT' : heeft(s, 'markt') ? 'KS-KETEN' : heeft(s, 'talent') ? 'KS-TALENT' : 'geen';
  const besluitVan = s => s.instr.length || heeft(s, 'nlInstr') ? 'nl_instrument' : s.instrBuiten.length || heeft(s, 'euInstr') ? 'ander_instrument' : heeft(s, 'oproep') ? 'oproep' : heeft(s, 'besluit') || typen(s).includes('regulatory') ? 'overheidsbesluit' : 'geen';
  const effectVan = s => s.v.besluit === 'geen' ? 'onbekend' : s.richting === 'remt' ? 'schiet_tekort' : ['nl_instrument', 'ander_instrument'].includes(s.v.besluit) && s.richting === 'versterkt' ? 'sluit_aan' : 'onbekend';
  // Pad: het onderdeel (productie, consumptie, keten) volgt uit de bak van de deelopgave (transitiekaart, bakken[].pad_onderdeel); Jev kiest alleen de kant.
  const padUit = (kant, onderdeel) => Object.keys(PADEN).find(id => PADEN[id].kant === kant && (kant === 'optimalisatie' || PADEN[id].onderdeel === onderdeel)) || Object.keys(PADEN)[0];
  const padVan = s => {
    const bak = (deelVan(s.deel) || {}).bak || 'ecologisch';
    const onderdeel = heeft(s, 'keten') || heeft(s, 'trueprice') || heeft(s, 'rest') ? 'keten' : heeft(s, 'consumptie') ? 'consumptie' : (KAART.kaart.bakken[bak] || {}).pad_onderdeel || 'productie';
    const kant = (s.triage.matched || []).includes('PAD-04') || heeft(s, 'afbouw') ? 'afbouw' : ['VT-NATUUR', 'VT-BODEM', 'VT-WATER'].includes(s.deel) && !heeft(s, 'natuur') ? 'optimalisatie' : 'opbouw';
    return padUit(kant, onderdeel);
  };
  const ecOpgave = s => heeft(s, 'vertrek') ? 'EC-02' : heeft(s, 'rest') ? 'EC-03' : 'EC-07';
  const keOpgave = s => heeft(s, 'klimaat') ? 'KE-01' : 'KE-07';

  // Eén signaal uit de radar indelen. Geeft het signaal terug met alle bakjes en kansen.
  const indelen = (item, i) => {
    const s = {i, id: item.signal_card_id, t: (item.title || 'Zonder titel').replace(/\s*\((announced|realized|planned|UNKNOWN)\)\s*$/i, ''), titel_bron: item.title, datum: (item.published_at || '').slice(0, 10), bron: item.publisher || 'onbekend', url: item.url,
      regio: item.region?.label || '', samenvatting: item.summary || '', events: item.events || [],
      triage: {outcome: item.triage?.outcome || 'niet_getrieerd', matched: item.triage?.matched_ids || [], probs: item.triage?.model?.result?.probabilities ? Object.fromEntries(Object.entries(item.triage.model.result.probabilities).filter(([k]) => deelVan(k))) : null,
        echt: Boolean(item.triage?.model?.result?.probabilities)}};
    s.tekst = (s.t + ' ' + s.samenvatting + ' ' + s.events.map(e => e.change || '').join(' ')).toLowerCase();
    s.deelK = deelKansen(s);
    const [deel, dk] = Object.entries(s.deelK).sort((a, b) => b[1] - a[1])[0];
    s.deel = dk >= KANDIDAAT ? deel : null;
    s.trans = {LV: Math.max(dk, s.triage.probs ? 0 : .1), EC: heeft(s, 'economie') ? .5 + hash(s.id + 'EC') * .35 : laagK(s, 'EC'), KE: heeft(s, 'klimaat') || heeft(s, 'industrie') ? .5 + hash(s.id + 'KE') * .35 : laagK(s, 'KE')};
    s.richting = richtingVanS(s);
    s.v = {soort: null, wat: watVan(s), tech: techVan(s)};
    s.v.soort = soortVan(s);
    s.v.fase = faseVanS(s);
    s.v.knel = knelVan(s);
    s.instr = INSTRUMENTEN.filter(x => x.re.some(re => re.test(s.tekst))).map(x => x.id);
    s.instrBuiten = BUITEN_KAART.filter(x => x.re.some(re => re.test(s.tekst))).map(x => x.naam);
    s.v.besluit = besluitVan(s);
    s.v.effect = effectVan(s);
    s.pad = s.deel ? padVan(s) : null;
    s.opgave = s.deel ? OPGAVEN.find(o => o.deel.some(d => d.id === s.deel)).id : s.trans.EC >= .5 ? ecOpgave(s) : s.trans.KE >= .5 ? keOpgave(s) : null;
    s.ook = [s.trans.EC >= .5 && s.deel ? ecOpgave(s) : null, s.trans.KE >= .5 && s.deel ? keOpgave(s) : null].filter(Boolean);
    // Lens: biotech is de standaard. Regeneratief en rood zijn voorbeeldlenzen op woorden.
    const rood = heeft(s, 'rood'), regen = heeft(s, 'regen');
    s.lenzen = [!rood || s.v.tech !== 'geen' ? 'biotech' : null, regen ? 'regeneratief' : null, rood ? 'rood' : null].filter(Boolean);
    return s;
  };

  // Eén ontwikkeling uit de baseline: echte definitie en leden; kern, fase, bijdrage en duiding afgeleid.
  const meest = lijst => { const c = {}; lijst.filter(Boolean).forEach(x => { c[x] = (c[x] || 0) + 1; }); return Object.entries(c).sort((a, b) => b[1] - a[1])[0]?.[0] || null; };
  const XFASE = {onderzoek: 'experimenteren', ontwikkeling: 'experimenteren', pilot: 'versnellen', demonstratie: 'versnellen', opschaling: 'emergentie', markt: 'institutionaliseren', niet_van_toepassing: 'institutionaliseren'};
  const AFFASE = {experimenteren: 'optimaliseren', versnellen: 'destabiliseren', emergentie: 'chaos', institutionaliseren: 'afbreken', stabiliseren: 'uitfaseren'};
  const KNELCODE = {'KS-REGELS': 'KO1', 'KS-FINANCIERING': 'KO3', 'KS-CAPACITEIT': 'KO2', 'KS-TALENT': 'KO4', 'KS-KETEN': 'KG6', 'KS-REGIE': 'KO5'};
  // Jev-toets per publicatie tegen een gekoppeld knelpunt, nagebootst: vergroot, verkleint, omzeilt of zegt niets (transitiekaart, toets O-KNELPUNT).
  const MECH_KS = {regulatory: 'KS-REGELS', money: 'KS-FINANCIERING', physical: 'KS-CAPACITEIT', market: 'KS-KETEN', people: 'KS-TALENT', knowledge: 'KS-TALENT', organization: 'KS-REGIE'};
  const MECH_WOORD = {regulatory: 'regels', money: 'geld', physical: 'capaciteit', market: 'markt', people: 'talent', knowledge: 'talent', organization: 'oproep'};
  const KNELTOETS = {vergroot: 'Vergroot het knelpunt', verkleint: 'Verkleint het knelpunt', omzeilt: 'Omzeilt het knelpunt', zegt_niets: 'Zegt er niets over'};
  const knelToets = (sig, kp) => {
    const mech = (kp.mechanisme || [])[0], soort = MECH_KS[mech], woord = MECH_WOORD[mech];
    const per = sig.map(s => { const u = s.v.knel === soort ? 'vergroot' : woord && heeft(s, woord) && s.richting === 'versterkt' ? 'verkleint' : woord && heeft(s, woord) ? 'omzeilt' : 'zegt_niets'; return {s, uitkomst: u, kans: u === 'zegt_niets' ? laagK(s, kp.id) : kies(s, kp.id)}; });
    const tel = Object.fromEntries(Object.keys(KNELTOETS).map(k => [k, per.filter(x => x.uitkomst === k).length]));
    return {per, tel};
  };
  // Bijdrage per bak op de schaal van de transitiekaart: 2 positief of herstel, 1 minder druk, 0 neutraal, -1 negatief. Nagebootst.
  const bakScore = (deelBak, bijdrage, ook) => {
    const score = Object.fromEntries(Object.keys(BAKKEN).map(k => [k, 0]));
    score[deelBak] = bijdrage === 'draagt' ? 2 : bijdrage === 'mogelijk' ? 1 : bijdrage === 'remt' ? -1 : 0;
    if (ook.some(id => id.startsWith('EC-')) && score.economisch === 0) score.economisch = bijdrage === 'remt' ? -1 : 1;
    if (ook.includes('KE-01') && score.ecologisch === 0) score.ecologisch = 1;
    return score;
  };
  const ROL = {supporting: 'steunt', contradicting: 'spreekt tegen', nuancing: 'nuanceert'};
  const ontwikkeling = (b, n, perId) => {
    const leden = (b.signals || []).map(x => ({s: perId[x.signal_card_id], rol: ROL[x.role] || x.role || 'steunt', z: typeof x.confidence === 'number' ? x.confidence : .6,
      passage: x.passage || '', status: x.placement_status || '', titel: x.title, datum: x.published_at, bron: x.publisher, url: x.url})).filter(l => l.s);
    const sig = leden.map(l => l.s);
    const deel = meest(sig.map(s => s.deel)) || 'VT-EIWIT', pad = meest(sig.map(s => s.pad)) || 'PAD-01';
    const tech = meest(sig.map(s => s.v.tech).filter(t => t !== 'geen')) || 'geen', type = meest(sig.map(s => s.v.wat)) || 'geen';
    const kant = PADEN[pad].kant, fase0 = XFASE[meest(sig.map(s => s.v.fase))] || 'experimenteren', fase = kant === 'opbouw' ? fase0 : AFFASE[fase0];
    const telR = r => sig.filter(s => s.richting === r).length;
    const bijdrage = !sig.length ? 'onbekend' : telR('remt') + telR('gemengd') / 2 > telR('versterkt') ? 'remt' : ['regulatoir_institutioneel', 'diffusie_adoptie'].includes(type) ? 'draagt' : 'mogelijk';
    // Knelpunt: de specialist koppelt het op de ontwikkeling (transitiekaart, deel 5). De signalen leveren waarnemingen; na de koppeling toetst Jev per publicatie.
    const knel = sig.map(s => s.v.knel).filter(k => k !== 'geen'), knelS = meest(knel);
    const gekoppeld = state.knelpunten[b.baseline_id] || (state.standalone && b.knelpunt_voorbeeld ? {id: b.knelpunt_voorbeeld, door: 'voorbeeld', datum: ''} : null);
    const kp = gekoppeld ? KNELPUNTEN.find(x => x.id === gekoppeld.id) : null;
    const knelpunt = {status: kp ? 'ingevoerd' : 'niet_ingevoerd', waarnemingen: knel.length, soort: knelS, hint: knelS ? KNELCODE[knelS] : null, kp, door: gekoppeld?.door || '', datum: gekoppeld?.datum || '',
      toets: kp ? knelToets(sig, kp) : null,
      tekst: knel.length ? knel.length + (knel.length === 1 ? ' publicatie meldt ' : ' publicaties melden ') + KNELSOORT[knelS].toLowerCase() + '. Dat is een waarneming, geen knelpunt.' + (KNELCODE[knelS] ? ' Mogelijk past ' + KNELCODE[knelS] + ' uit de knelpuntenkaart.' : '')
        : 'Geen publicatie meldt een belemmering.'};
    const basis = Object.fromEntries(Object.keys(TAKEN).map(t => [t, .03]));
    const plus = (t, w) => { if (t in basis) basis[t] += w; };
    if (['experimenteren', 'optimaliseren'].includes(fase)) { plus('OV-02', .5); plus('OV-08', .25); }
    if (['versnellen', 'emergentie'].includes(fase)) { plus('OV-03', .45); plus('OV-04', .2); plus('OV-07', .1); }
    if (['institutionaliseren', 'stabiliseren'].includes(fase)) { plus('OV-01', .45); plus('OV-07', .2); }
    if (kant === 'afbouw') plus('OV-06', .5);
    if (knelS === 'KS-REGELS') plus('OV-05', .5);
    if (knelS === 'KS-FINANCIERING') plus('OV-03', .3);
    if (bijdrage === 'remt') plus('OV-03', .1);
    const som = Object.values(basis).reduce((a, x) => a + x, 0);
    const taken = Object.fromEntries(Object.entries(basis).map(([t, x]) => [t, Math.min(.95, x / som * 1.15 + hash(b.baseline_id + t) * .04)]));
    const principe = tech === 'TF-09' || deel === 'VT-VERSPILLING' ? ['PR-01', 'Een reststroom krijgt een nieuwe bestemming: kringlopen sluiten.']
      : ['TF-07', 'TF-15', 'TF-08'].includes(tech) ? ['PR-03', 'Eiwit of vet maken zonder akkerland: slim landgebruik.']
      : type === 'regulatoir_institutioneel' ? ['PR-06', 'Overheid, sector en maatschappij werken samen aan regels en plannen.']
      : deel === 'VT-GEZOND' ? ['PR-11', 'Voedsel krijgt waardering in winkel en kantine.'] : bijdrage === 'remt' ? ['PR-05', 'De opbouw is kwetsbaar en afhankelijk van weinig partijen.'] : ['PR-12', 'Nieuwe producten winnen vertrouwen bij kopers.'];
    const ook = [...new Set(sig.flatMap(s => s.ook))].filter(id => sig.filter(s => s.ook.includes(id)).length * 2 >= sig.length);
    // Handelingsperspectief: de kolom volgt uit het pad (of uit beleid); de sturingsrichtingen komen uit de kaart.
    const hp = type === 'regulatoir_institutioneel' ? 'HP-1' : PADEN[pad].hp || 'HP-3';
    const kolom = HP.find(c => c.id === hp) || HP[0];
    const stuur = (kolom.stuurt_op || []).filter(x => x.deelopgave === deel || (x.uitgangspunt && x.uitgangspunt === principe[0]));
    const d = b.definitie || {};
    return {id: 'O' + (n + 1), bid: b.baseline_id, naam: b.title || 'Ontwikkeling zonder titel', zin: b.change_sentence || '', soortEcht: b.kind || 'ontwikkeling', status: b.status, origin: b.origin,
      object: d.object || '', verandering: d.verandering || b.change_sentence || '', ankers: d.ankers || [], grenzen: d.grenzen || [], leden,
      opgave: OPGAVEN.find(o => o.deel.some(x => x.id === deel)).id, deel, pad, tech, type, fase, bijdrage, bakken: bakScore(deelVan(deel).bak, bijdrage, ook), knelpunt, taken, principe, hp: kolom, stuur, ook};
  };

  // ------------------------------------------------------------------ model: laden en opbouwen
  const MAX_SIGNALEN = 400;
  const state = {tab: 'overzicht', t: 'LV', open: 'LV-01', sel: null, jev: null, standalone: false, periode: 'alle', zoek: '', jevOpgave: 'alle', stroomAlle: false, laden: true, fout: '',
    mijnOpg: 'LV-01', lenzen: new Set(['biotech', 'regeneratief', 'rood']), klap: {}, knelpunten: {}, knelKeuze: {}, deel: null};
  let RUW = null, M = null;
  const haal = path => (typeof api === 'function' ? api(path) : fetch(path).then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }));
  const voorbeeld = reden => ({bron: 'voorbeeld', reden, totaal: ECHT.length,
    items: ECHT.map(e => ({signal_card_id: e.id, title: e.titel_bron, publisher: e.bron, url: e.url, published_at: e.datum, events: [{type: e.gebeurtenis || 'other', change: '', status: e.status}], triage: null})),
    baselines: VOORBEELD_ONTW.map(o => ({baseline_id: 'voorbeeld-' + o.id, title: o.naam, change_sentence: 'Van ' + o.van + ' naar ' + o.naar + '.', kind: 'ontwikkeling', status: 'accepted', origin: 'voorbeeld', knelpunt_voorbeeld: o.knelpunt?.code || null,
      definitie: {object: o.naam, verandering: o.naar, ankers: Object.entries(o.ankers).map(([id, tekst]) => ({id, tekst})), grenzen: []},
      signals: o.leden.map(l => ({signal_card_id: ECHT[l.i].id, role: {steunt: 'supporting', nuanceert: 'nuancing'}[l.rol] || 'supporting', confidence: l.z}))}))});
  // Geeft een foutmelding terug als de kaart niet laadt; zonder kaart kan de demo niets indelen.
  const laadKaart = async () => {
    try { const k = await haal('/api/transitiekaart'); if (k && k.kaart) { zetKaart(k); return ''; } return 'de radar gaf geen kaart terug'; }
    catch (error) { return error.message || String(error); }
  };
  const laad = async () => {
    if (state.standalone) return voorbeeld('Losse pagina: geen verbinding met de radar. Dit zijn de 20 voorbeeldsignalen.');
    try {
      const items = []; let totaal = 0;
      for (let offset = 0; offset < MAX_SIGNALEN; offset += 200) {
        const d = await haal('/api/research/signal-feed?limit=200&offset=' + offset);
        totaal = d.total || 0; items.push(...(d.items || []));
        if (!d.items || d.items.length < 200 || items.length >= totaal) break;
      }
      const f = await haal('/api/research/followed-developments');
      if (!items.length) return voorbeeld('De radar gaf geen signalen terug.');
      return {bron: 'live', totaal, items, baselines: [...(f.followed || []), ...(f.proposals || [])]};
    } catch (error) { return voorbeeld('De radar was niet bereikbaar (' + error.message + ').'); }
  };
  const vanaf = () => state.periode === 'alle' ? '' : new Date(Date.now() - Number(state.periode) * 864e5).toISOString().slice(0, 10);
  const bouw = () => {
    const grens = vanaf();
    // Signalen uit de baseline die niet in de eerste 400 zitten, vullen we aan met de velden uit de ontwikkeling.
    const extra = new Map();
    RUW.baselines.forEach(b => (b.signals || []).forEach(x => { if (!RUW.items.some(i => i.signal_card_id === x.signal_card_id) && !extra.has(x.signal_card_id))
      extra.set(x.signal_card_id, {signal_card_id: x.signal_card_id, title: x.title, publisher: x.publisher, url: x.url, published_at: x.published_at, events: (x.statuses || []).map(st => ({type: 'other', change: '', status: st})), triage: null}); }));
    const items = [...RUW.items, ...extra.values()].filter(it => !grens || (it.published_at || '') >= grens);
    // Lensfilter: een signaal telt mee als minstens één van zijn lenzen aan staat.
    const signalen = items.map(indelen).filter(s => s.lenzen.some(l => state.lenzen.has(l)));
    signalen.forEach((s, i) => { s.i = i; });
    const perId = Object.fromEntries(signalen.map(s => [s.id, s]));
    const events = bouwEvents(signalen);
    const ontw = RUW.baselines.map((b, n) => ontwikkeling(b, n, perId)).filter(o => o.leden.length);
    const plaats = {};
    ontw.forEach(o => o.leden.forEach(l => { const huidig = plaats[l.s.i]; if (!huidig || l.z > huidig.z) plaats[l.s.i] = {o, ...l}; }));
    events.forEach(e => { e.plaats = e.sig.map(s => plaats[s.i]).filter(Boolean).sort((a, b) => b.z - a.z)[0] || null; e.opgave = e.plaats?.o.opgave || meest(e.sig.map(s => s.opgave)); e.pad = e.plaats?.o.pad || meest(e.sig.map(s => s.pad)); });
    ontw.forEach(o => { o.instr = instrumentOordeel(o); });
    ontw.forEach(o => { o.events = [...new Set(o.leden.map(l => l.s.ev))].sort((a, b) => (a.datum < b.datum ? 1 : -1)); o.lensTel = lensTelling(o.events); });
    const ref = signalen.map(s => s.datum).filter(Boolean).sort().pop() || new Date().toISOString().slice(0, 10);
    M = {bron: RUW.bron, reden: RUW.reden, totaal: RUW.totaal, signalen, perId, ontw, plaats, events, ref, cyclusVanaf: new Date(new Date(ref) - 30 * 864e5).toISOString().slice(0, 10)};
    if (!state.sel || (state.sel.soort === 'ont' && !ontw.some(o => o.id === state.sel.id)) || (state.sel.soort === 'sig' && !signalen[state.sel.i]) || (state.sel.soort === 'ev' && !events.some(e => e.id === state.sel.id)))
      state.sel = ontw.length ? {soort: 'ont', id: ontw[0].id} : signalen.length ? {soort: 'sig', i: 0} : null;
    if (state.jev === null || !signalen[state.jev]) state.jev = (ontw[0]?.leden[0]?.s.i) ?? 0;
    const eerste = ontw[0]?.opgave;
    if (eerste && !ontw.some(o => o.opgave === state.open) && opgaveVan(state.open)?.t === 'LV') state.open = eerste;
    if (eerste && !ontw.some(o => o.opgave === state.mijnOpg || o.ook.includes(state.mijnOpg))) state.mijnOpg = eerste;
  };
  // Events nabootsen: publicaties met grotendeels dezelfde woorden in de titel, binnen 21 dagen, zijn één gebeurtenis.
  // In de echte radar komt dit uit de canonieke events (event_link_proposals); die levert de signalenlijst nog niet.
  const STOP = new Set('with from that this have been will their into about over more after under than they which what when also voor naar door wordt heeft hebben worden zijn deze onder tussen bij een het van met and the for new nieuwe nieuw'.split(' '));
  const woordenVan = t => new Set(String(t).toLowerCase().replace(/\((announced|realized|planned|unknown)\)/g, '').replace(/[^a-z0-9à-ÿ ]+/g, ' ').split(/\s+/).filter(w => w.length > 3 && !STOP.has(w)));
  const bouwEvents = signalen => {
    const w = signalen.map(s => woordenVan(s.t)), ouder = signalen.map((_, i) => i);
    const actor = signalen.map(s => { const a = (s.t.includes(':') ? s.t.split(':')[0] : s.t.split(/\s+/)[0]).trim().toLowerCase(); return a.length > 3 && a.split(/\s+/).length <= 3 ? a : ''; });
    const soort = signalen.map(s => { const t = s.events.map(e => e.type).find(t => t && t !== 'other'); return t || ''; });
    const wortel = i => { while (ouder[i] !== i) { ouder[i] = ouder[ouder[i]]; i = ouder[i]; } return i; };
    for (let a = 0; a < signalen.length; a++) for (let b = a + 1; b < signalen.length; b++) {
      const A = w[a], B = w[b]; if (!A.size || !B.size) continue;
      let gedeeld = 0; A.forEach(x => { if (B.has(x)) gedeeld++; });
      const dag = Math.abs(new Date(signalen[a].datum || 0) - new Date(signalen[b].datum || 0)) / 864e5;
      const jac = gedeeld / (A.size + B.size - gedeeld), zelfde = actor[a] && actor[a] === actor[b], type = soort[a] && soort[a] === soort[b];
      // Zelfde woorden, of zelfde actor met hetzelfde soort gebeurtenis (ook in een andere taal).
      if (dag <= 21 && (jac >= .34 || (zelfde && (jac >= .1 || type)))) ouder[wortel(a)] = wortel(b);
    }
    const groep = {};
    signalen.forEach((s, i) => { (groep[wortel(i)] ||= []).push(s); });
    return Object.values(groep).map((sig, n) => {
      sig.sort((a, b) => (a.datum || '').localeCompare(b.datum || ''));
      const rep = sig.slice().sort((a, b) => a.t.length - b.t.length)[0];
      const e = {id: 'E' + (n + 1), sig, rep, titel: rep.t, datum: sig[0].datum, bronnen: new Set(sig.map(s => s.bron)).size,
        richting: meest(sig.map(s => s.richting)), fase: meest(sig.map(s => s.v.fase)), lenzen: [...new Set(sig.flatMap(s => s.lenzen))]};
      sig.forEach(s => { s.ev = e; });
      return e;
    }).sort((a, b) => (b.datum || '').localeCompare(a.datum || ''));
  };
  const lensTelling = events => { const c = {}; events.forEach(e => e.lenzen.forEach(l => { c[l] = (c[l] || 0) + 1; })); return c; };
  const plaatsVan = i => M.plaats[i] || null;
  const ontVan = id => M.ontw.find(o => o.id === id);
  const ontStand = o => {
    // De drempel telt events, geen publicaties: een trend vraagt 3 zekere events uit 2 bronnen over 30 dagen.
    const zekerSig = o.leden.filter(l => l.z >= HOOG).map(l => l.s), twijfel = o.leden.filter(l => l.z < HOOG).map(l => l.s);
    const zeker = [...new Set(zekerSig.map(s => s.ev))];
    const datums = zeker.map(e => e.datum).filter(Boolean).sort(), bronnen = new Set(zekerSig.map(s => s.bron)).size;
    const span = datums.length > 1 ? Math.round((new Date(datums[datums.length - 1]) - new Date(datums[0])) / 864e5) : 0;
    const soort = zeker.length >= 3 && bronnen >= 2 && span >= 30 ? 'trend' : zeker.length >= 2 ? 'ontwikkeling' : 'kandidaat';
    const telling = Object.keys(RICHTING).reduce((acc, r) => ({...acc, [r]: zeker.filter(e => e.richting === r).length}), {});
    return {zeker, zekerSig, twijfel, bronnen, span, soort, telling};
  };
  // Wat veranderde er sinds de vorige cyclus (de laatste 30 dagen van de data)?
  const CYCLUS = {nieuw: {label: 'Nieuw', icoon: 'plus'}, versterkt: {label: 'Versterkt', icoon: 'up'}, verzwakt: {label: 'Verzwakt', icoon: 'down'}, stil: {label: 'Geen nieuwe events', icoon: 'min'}};
  const cyclusVan = o => {
    const recent = o.events.filter(e => (e.datum || '') >= M.cyclusVanaf);
    if (!recent.length) return 'stil';
    if (recent.length === o.events.length) return 'nieuw';
    const r = meest(recent.map(e => e.richting));
    return r === 'remt' ? 'verzwakt' : 'versterkt';
  };
  const losVan = opgId => M.signalen.filter(s => s.opgave === opgId && !plaatsVan(s.i));
  // Stap 6 op losse signalen: drie of meer signalen met dezelfde kern zijn een kandidaat voor een nieuwe ontwikkeling.
  const kernGroepen = los => {
    const g = {};
    los.forEach(s => { const k = [s.deel, s.pad, s.v.tech === 'geen' ? s.v.wat : s.v.tech].join('|'); (g[k] ||= []).push(s); });
    return Object.entries(g).filter(([, l]) => l.length >= 3).sort((a, b) => b[1].length - a[1].length);
  };
  const opgStand = o => {
    const eigen = M.ontw.filter(x => x.opgave === o.id), ook = M.ontw.filter(x => x.ook.includes(o.id)), los = losVan(o.id);
    const signalen = new Set([...eigen, ...ook].flatMap(x => x.leden.map(l => l.s.i)).concat(los.map(s => s.i)));
    let status = 'stil';
    if (eigen.length) status = eigen.some(x => x.bijdrage === 'remt') ? 'tegenkracht' : 'beweegt';
    else if (ook.length || los.length) status = 'weinig';
    return {eigen, ook, los, signalen: signalen.size, status, knel: eigen.filter(x => x.knelpunt.kp).length};
  };
  const STATUS = {beweegt: {label: 'Beweegt in de gewenste richting', icoon: 'up'}, tegenkracht: {label: 'Beweegt, met tegenkracht', icoon: 'diamond'},
    weinig: {label: 'Alleen losse signalen', icoon: 'question'}, stil: {label: 'Geen signalen', icoon: 'min'}};
  const transStand = t => {
    const opg = OPGAVEN.filter(o => o.t === t);
    const onts = new Set(opg.flatMap(o => { const st = opgStand(o); return [...st.eigen, ...st.ook].map(x => x.id); }));
    const sig = new Set(M.signalen.filter(s => opgaveVan(s.opgave)?.t === t || s.ook.some(id => opgaveVan(id).t === t)).map(s => s.i));
    return {opg: opg.length, onts: onts.size, sig: sig.size};
  };
  const takenTop = o => Object.entries(o.taken).sort((a, b) => b[1] - a[1])[0];
  const voorzet = () => {
    const lv = M.signalen.filter(s => opgaveVan(s.opgave)?.t === 'LV'), uit = [];
    const perDeel = {}; lv.forEach(s => { perDeel[s.deel] = (perDeel[s.deel] || 0) + 1; });
    const top = Object.entries(perDeel).sort((a, b) => b[1] - a[1])[0];
    if (top) uit.push('Meeste beweging: ' + deelVan(top[0]).naam.toLowerCase() + ', met ' + top[1] + ' signalen en ' + M.ontw.filter(o => o.deel === top[0]).length + ' ontwikkelingen.');
    const tegen = M.ontw.filter(o => o.bijdrage === 'remt');
    uit.push(tegen.length ? 'Tegenkracht: ' + tegen.map(o => '"' + o.naam + '"').join(', ') + '.' : 'Geen ontwikkeling remt de opgave in deze periode.');
    const gat = M.ontw.filter(o => o.instr.gat);
    uit.push(gat.length ? 'Mogelijk gat in instrumenten bij ' + gat.map(o => '"' + o.naam + '"').join(', ') + '.' : 'Geen duidelijk gat in instrumenten gezien.');
    const leeg = OPGAVEN.filter(o => o.t === 'LV').flatMap(o => o.deel).filter(d => !d.elders && !perDeel[d.id]).map(d => d.naam.toLowerCase());
    if (leeg.length) uit.push('Stil via de biotechlens: ' + leeg.slice(0, 3).join(', ') + (leeg.length > 3 ? ' en ' + (leeg.length - 3) + ' andere deelopgaven' : '') + '. Dat is geen bewijs van stilstand.');
    return uit;
  };

  // ------------------------------------------------------------------ kleine onderdelen
  const optie = (label, k, extra = '') => '<div class="td-opt td-b-' + band(k) + '"><span class="td-opt-l">' + label + extra + '</span><span class="td-bar"><i style="width:' + Math.round(k * 100) + '%"></i><b style="left:25%"></b><b style="left:70%"></b></span><span class="td-num">' + getal(k) + '</span></div>';
  const stip = (s, hol = false) => '<button type="button" class="td-dot td-r-' + s.richting + (hol ? ' td-hol' : '') + (state.sel?.soort === 'sig' && state.sel.i === s.i ? ' td-sel' : '') +
    '" data-sig="' + s.i + '" title="' + esc(s.t) + '" aria-label="' + esc(s.t + ', ' + RICHTING[s.richting]) + '"></button>';
  const stippen = (lijst, max, hol = () => false) => lijst.slice(0, max).map(s => stip(s, hol(s))).join('') + (lijst.length > max ? '<span class="td-meer">+' + (lijst.length - max) + '</span>' : '');
  const bakTag = bak => '<span class="td-bak td-bak-' + bak + '">' + BAKKEN[bak] + '</span>';
  const bijdrageTag = b => '<span class="td-bijdrage td-bijdrage-' + b + '">' + BIJDRAGE[b] + '</span>';
  const echtTag = '<span class="td-echt-tag" title="Komt uit de backend van de radar">echt</span>';
  const nepTag = '<span class="td-nep-tag" title="Verzonnen voor de demo">demo</span>';
  const KNELST = {niet_ingevoerd: 'Nog niet gekoppeld', ingevoerd: 'Gekoppeld door de specialist'};
  const bakCellen = (o, klein = false) => '<span class="td-bakcellen' + (klein ? ' td-bakcellen-klein' : '') + '" title="Bijdrage per bak op de schaal van de transitiekaart: 2 positief of herstel, 1 minder druk, 0 neutraal, -1 negatief">' +
    Object.entries(BAKKEN).map(([bak, naam]) => '<span class="td-bc td-bc-' + String(o.bakken[bak]).replace('-', 'm') + '" title="' + esc(naam) + '"><i>' + ({ecologisch: 'eco', sociaal: 'soc', economisch: 'econ'}[bak] || bak.slice(0, 3)) + '</i>' + o.bakken[bak] + '</span>').join('') + '</span>';
  const SOORT = {trend: 'Trend', ontwikkeling: 'Ontwikkeling', kandidaat: 'Kandidaat'};
  const STATUS_B = {accepted: 'Gevolgd', proposed: 'Voorstel'};

  const xcurve = onts => {
    const W = 680, H = 290, x0 = 40, x1 = 600, yLaag = 240, yHoog = 60;
    const sg = x => 1 / (1 + Math.exp(-9 * (x - .5)));
    const punt = (t, op) => [x0 + t * (x1 - x0), op ? yLaag - (yLaag - yHoog) * sg(t) : yHoog + (yLaag - yHoog) * sg(t)];
    const lijn = op => Array.from({length: 41}, (_, i) => punt(i / 40, op)).map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ');
    const label = (lijst, op) => lijst.map((f, i) => { const [x] = punt((i + .5) / 5, op); return '<text x="' + x + '" y="' + (op ? H - 6 : 14) + '" text-anchor="middle" class="td-x-fase' + (op ? ' td-x-fase-op' : '') + '">' + f + '</text>'; }).join('');
    const perFase = {};
    const st = onts.map(o => {
      const op = PADEN[o.pad].kant === 'opbouw', lijst = op ? OPBOUW : AFBOUW, i = Math.max(0, lijst.indexOf(o.fase));
      const sleutel = (op ? 'o' : 'a') + i, n = (perFase[sleutel] = (perFase[sleutel] || 0) + 1) - 1;
      const [x, y] = punt((i + .5) / 5, op), cy = y - 22 * n;
      return '<g class="td-x-stip' + (o.bijdrage === 'remt' ? ' td-x-remt' : '') + '" data-ont="' + o.id + '" tabindex="0" role="button"><title>' + esc(o.naam) + '</title><circle cx="' + x + '" cy="' + cy + '" r="9"/><text x="' + (x + 13) + '" y="' + (cy + 4) + '">' + o.id + (o.bijdrage === 'remt' ? ' remt' : '') + '</text></g>';
    }).join('');
    return '<svg class="td-xcurve" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="X-curve met de fase van iedere ontwikkeling">' +
      '<path d="' + lijn(true) + '" class="td-x-op"/><path d="' + lijn(false) + '" class="td-x-af"/>' +
      '<text x="' + (x1 + 8) + '" y="' + (yHoog + 4) + '" class="td-x-kop td-x-kop-op">Opbouw</text><text x="' + (x1 + 8) + '" y="' + (yLaag + 4) + '" class="td-x-kop td-x-kop-af">Afbouw</text>' +
      label(OPBOUW, true) + label(AFBOUW, false) + st + '</svg>';
  };

  const LENS_KORT = {biotech: 'biotech', regeneratief: 'regeneratief', rood: 'rode biotech'};
  const lensLabels = tel => Object.entries(tel || {}).sort((a, b) => b[1] - a[1]).map(([l, n]) => '<span class="td-lens-label td-lens-' + l + '">' + esc(LENS_KORT[l] || l) + ' ' + n + '</span>').join('');
  const richtingChip = r => '<span class="td-rchip td-r-' + r + '">' + esc(RICHTING[r] || r) + '</span>';
  const cyclusChip = c => '<span class="td-cyclus td-cyclus-' + c + '">' + ico(CYCLUS[c].icoon) + CYCLUS[c].label + '</span>';
  const tijdlijn = events => {
    const eind = new Date(M.ref), maanden = [];
    for (let k = 11; k >= 0; k--) { const d = new Date(eind.getFullYear(), eind.getMonth() - k, 1); maanden.push(d.toISOString().slice(0, 7)); }
    const per = maanden.map(m => events.filter(e => (e.datum || '').startsWith(m)));
    const max = Math.max(1, ...per.map(p => p.length));
    return '<svg class="td-tijdlijn" viewBox="0 0 132 26" role="img" aria-label="Events per maand, laatste twaalf maanden">' + per.map((p, i) => {
      if (!p.length) return '<rect x="' + (i * 11) + '" y="24" width="9" height="2" class="td-tl-leeg"/>';
      const h = 4 + Math.round(p.length / max * 20), r = meest(p.map(e => e.richting));
      return '<rect x="' + (i * 11) + '" y="' + (26 - h) + '" width="9" height="' + h + '" rx="1.5" class="td-tl td-r-' + r + '"><title>' + maanden[i] + ': ' + p.length + ' events</title></rect>';
    }).join('') + '</svg>';
  };
  // Eén event als uitklapbare regel: daaronder de publicaties, elk met de echte signaalkaart.
  const publicatie = (s, extra = '') => {
    const kaart = state.standalone ? '<a class="td-mini-knop" href="' + esc(s.url) + '" target="_blank" rel="noopener">Bronartikel</a>' : '<a class="td-mini-knop" href="/signalen/' + encodeURIComponent(s.id) + '">Open signaalkaart</a>';
    return '<li class="td-pub"><span class="td-pub-t">' + esc(s.t) + '</span><span class="td-small td-muted">' + esc(s.datum || '') + ' · ' + esc(s.bron) + extra + '</span>' +
      '<span class="td-pub-knoppen">' + kaart + '<button type="button" class="td-mini-knop td-mini-licht" data-sig="' + s.i + '">Indeling door Jev</button></span></li>';
  };
  const eventRij = (e, o, open = false) => {
    const pubs = e.sig.map(s => { const l = o?.leden.find(x => x.s === s); return publicatie(s, l ? ' · ' + esc(l.rol) + ', zekerheid ' + getal(l.z) : '') + (l?.passage ? '<li class="td-pub-passage">"' + esc(kort(l.passage, 200)) + '"</li>' : ''); }).join('');
    return '<details class="td-ev"' + (open ? ' open' : '') + '><summary><span class="td-ev-datum">' + esc(e.datum || '?') + '</span><span class="td-ev-t">' + esc(kort(e.titel, 90)) + '</span>' + richtingChip(e.richting) +
      '<span class="td-ev-n">' + e.sig.length + (e.sig.length === 1 ? ' publicatie' : ' publicaties') + '</span></summary><ul class="td-pubs">' + pubs + '</ul>' +
      '<button type="button" class="td-link-knop td-small" data-ev="' + e.id + '">Event openen in het paneel</button></details>';
  };
  const eventLijst = (events, o, max = 8) => !events.length ? '<p class="td-small td-muted">Geen events.</p>' :
    '<div class="td-evlijst">' + events.slice(0, max).map(e => eventRij(e, o)).join('') + (events.length > max ? '<details class="td-ev-meer"><summary>Nog ' + (events.length - max) + ' events</summary>' + events.slice(max).map(e => eventRij(e, o)).join('') + '</details>' : '') + '</div>';

  const ontKaart = o => {
    const st = ontStand(o), c = cyclusVan(o), bronnen = new Set(o.leden.map(l => l.s.bron)).size;
    const onderwerp = o.tech === 'geen' ? TYPEN[o.type] : TECH[o.tech];
    return '<article class="td-ont td-ont-' + st.soort + (o.bijdrage === 'remt' ? ' td-ont-tegen' : '') + (state.sel?.soort === 'ont' && state.sel.id === o.id ? ' td-gekozen' : '') + '" data-ont="' + o.id + '" tabindex="0" role="button" aria-label="Ontwikkeling: ' + esc(o.naam) + '">' +
      '<header>' + cyclusChip(c) + '<span class="td-soort td-soort-' + st.soort + '">' + SOORT[st.soort] + '</span>' + (o.bijdrage === 'remt' ? bijdrageTag('remt') : '') + '<span class="td-code">' + o.id + '</span></header>' +
      '<strong class="td-ont-naam">' + esc(o.naam) + '</strong>' + (o.zin ? '<p class="td-ont-zin">' + esc(o.zin) + '</p>' : '') +
      '<div class="td-ont-rechts"><span class="td-ont-onderwerp" title="Onderwerp: waar de ontwikkeling over gaat">' + ico('onderwerp') + esc(onderwerp) + '</span>' +
      '<div class="td-ont-voet"><span><b>' + o.events.length + '</b> events</span><span><b>' + bronnen + '</b> bronnen</span><span>' + esc(cap(o.fase)) + '</span>' + tijdlijn(o.events) + '</div></div></article>';
  };

  // ------------------------------------------------------------------ vingerafdruk van één signaal
  const BRON_VELD = {research: 'onderzoek', financing: 'financiering', launch: 'lancering', production: 'productie', regulatory: 'regelgeving', facility_announcement: 'aankondiging', partnership: 'samenwerking', acquisition: 'overname', other: 'overig',
    announced: 'aangekondigd', realized: 'gerealiseerd', planned: 'gepland', reported: 'gemeld', ongoing: 'lopend'};
  const vragenVoor = s => {
    const p = plaatsVan(s.i);
    const keuze = (vraag, opties, gekozen) => Object.fromEntries(Object.keys(opties).map(o => [o, o === gekozen ? kies(s, vraag) : laagK(s, vraag + o)]));
    const ontOpt = Object.fromEntries(M.ontw.map(o => [o.id, o.id + ' ' + o.naam]).concat([['geen', 'Past bij geen ontwikkeling']]));
    const ontK = Object.fromEntries(M.ontw.map(o => { const l = o.leden.find(x => x.s.i === s.i); return [o.id, l ? l.z : laagK(s, o.id)]; }).concat([['geen', p ? .03 : kies(s, 'geen-ont')]]));
    const opgOpt = Object.fromEntries(OPGAVEN.filter(o => o.t === 'LV').flatMap(o => o.deel.map(d => [d.id, o.id + ' › ' + d.naam + ' (' + BAKKEN[d.bak].toLowerCase() + ')'])));
    const richtK = Object.fromEntries(Object.keys(RICHTING).map(r => [r, r === s.richting ? kies(s, 'r') : laagK(s, 'r' + r)]));
    // Transitiekaart, deel 7: aanroep 1 is onafhankelijk; aanroep 2 krijgt de gekozen deelopgave mee. Knelpunt, uitgangspunt en overheidstaak horen niet in de vingerafdruk.
    return [
      {id: 'soort', aanroep: 1, titel: 'Wat voor signaal is dit?', as: 'signaal', opties: SOORTEN, k: keuze('soort', SOORTEN, s.v.soort)},
      {id: 'deel', aanroep: 1, titel: 'Raakt dit een deelopgave?', as: 'transitie', echt: s.triage.echt, opties: opgOpt, k: s.deelK},
      {id: 'tech', aanroep: 1, titel: 'Waar gaat dit over? (onderwerp)', as: 'innovatie', opties: TECH, k: keuze('tech', TECH, s.v.tech)},
      {id: 'besluit', aanroep: 1, titel: 'Noemt de bron een instrument of besluit?', as: 'duiding', opties: BESLUITEN, k: keuze('besluit', BESLUITEN, s.v.besluit)},
      {id: 'trans', aanroep: 1, titel: 'Welke transitie raakt dit?', as: 'transitie', meer: true, opties: Object.fromEntries(Object.entries(TRANSITIES).map(([id, T]) => [id, T.naam])), k: s.trans},
      {id: 'pad', aanroep: 2, titel: 'Welk veranderpad?', as: 'transitie', opties: Object.fromEntries(Object.entries(PADEN).map(([k, v]) => [k, v.naam])), k: keuze('pad', PADEN, s.pad)},
      {id: 'richting', aanroep: 2, titel: 'In welke richting?', as: 'transitie', opties: RICHTING, k: richtK},
      {id: 'fase', aanroep: 2, titel: 'In welke fase? (alleen als code geen fase uit de kaart haalt)', as: 'innovatie', opties: INNOFASEN, k: keuze('fase', INNOFASEN, s.v.fase)},
      {id: 'ont', aanroep: 3, titel: 'Bij welke ontwikkeling met dezelfde kern hoort dit?', as: 'ontwikkeling', echt: Boolean(p), opties: ontOpt, k: ontK}
    ];
  };
  const AS_LABEL = {signaal: 'Signaal', innovatie: 'Innovatie-as', transitie: 'Transitie-as', duiding: 'Duiding', ontwikkeling: 'Ontwikkeling'};
  const AANROEP = {1: 'Aanroep 1: onafhankelijke vragen', 2: 'Aanroep 2: met de gekozen deelopgave als toestand', 3: 'Op de ontwikkeling: toets tegen de kern'};
  const topVan = q => Object.entries(q.k).sort((a, b) => b[1] - a[1])[0];
  const vingerafdruk = (s, compact = false) => {
    const vragen = vragenVoor(s), aantal = vragen.reduce((a, q) => a + Object.keys(q.opties).length, 0), p = plaatsVan(s.i);
    const link = state.standalone ? '<a class="td-knop" href="' + esc(s.url) + '" target="_blank" rel="noopener">Open het bronartikel</a>'
      : '<a class="td-knop" href="/signalen/' + encodeURIComponent(s.id) + '">Open de echte signaalkaart</a> <a class="td-link" href="' + esc(s.url) + '" target="_blank" rel="noopener">Bronartikel</a>';
    let vorige = null;
    const rijen = vragen.map(q => {
      const sorted = Object.entries(q.k).sort((a, b) => b[1] - a[1]), gekozen = q.meer ? sorted.filter(([, k]) => k >= KANDIDAAT) : [sorted[0]];
      const kop = q.aanroep !== vorige ? '<p class="td-aanroep">' + AANROEP[q.aanroep] + '</p>' : ''; vorige = q.aanroep;
      return kop + '<details class="td-vr td-as-' + q.as + '"><summary><span class="td-vr-as">' + AS_LABEL[q.as] + '</span><span class="td-vr-t">' + esc(q.titel) + ' ' + (q.echt ? echtTag : nepTag) + '</span>' +
        '<span class="td-vr-a">' + (gekozen.length ? gekozen : [sorted[0]]).map(([o, k]) => esc(kort(q.opties[o], 34)) + ' <b>' + getal(k) + '</b>').join(' · ') + '</span></summary>' +
        sorted.map(([o, k]) => optie(esc(q.opties[o]), k)).join('') + '</details>';
    }).join('');
    const tri = s.triage.echt ? '<p class="td-small">Echte triage van Jev: ' + esc({haakt_aan: 'haakt aan', geen_aansluiting_aangetoond: 'geen aansluiting', onvoldoende_informatie: 'onvoldoende informatie'}[s.triage.outcome] || s.triage.outcome) + (s.triage.matched.length ? ', ' + s.triage.matched.join(', ') : '') + '. De kansen bij de deelopgave komen hieruit.</p>' : '<p class="td-small td-muted">Dit signaal heeft nog geen triage van Jev. Alle kansen zijn verzonnen.</p>';
    const plek = p ? 'Ontwikkeling <button type="button" class="td-link-knop" data-ont="' + p.o.id + '">' + esc(p.o.id + ' ' + p.o.naam) + '</button>. Rol: ' + esc(p.rol) + ', zekerheid ' + getal(p.z) + ' ' + echtTag + (p.passage ? '<br><span class="td-passage">"' + esc(kort(p.passage, 220)) + '"</span>' : '')
      : s.opgave ? '<strong>Los signaal</strong> in ' + esc(s.opgave + ' ' + opgaveVan(s.opgave).naam) + '. Het past nog bij geen ontwikkeling.' : '<strong>Geen plek.</strong> Jev ziet geen opgave boven 0,25. Het signaal blijft zichtbaar in de radar.';
    const evLink = s.ev ? '<p class="td-small">Hoort bij event <button type="button" class="td-link-knop" data-ev="' + s.ev.id + '">' + esc(s.ev.id + ' · ' + kort(s.ev.titel, 60)) + '</button>' + (s.ev.sig.length > 1 ? ', samen met ' + (s.ev.sig.length - 1) + (s.ev.sig.length === 2 ? ' andere publicatie' : ' andere publicaties') : '') + '. Lens: ' + s.lenzen.map(l => esc(LENS_KORT[l])).join(', ') + '.</p>' : '';
    return '<div class="td-paneel-kop"><p class="td-meta"><span>Signaal</span><span>Vingerafdruk door Jev</span></p><h3>' + esc(s.t) + '</h3>' + evLink +
      '<dl class="td-feit"><dt>Bronfeit uit de signaalkaart ' + echtTag + '</dt><dd>' + esc(s.datum || 'datum onbekend') + ' · ' + esc(s.bron) + (s.regio ? ' · ' + esc(s.regio) : '') + '</dd>' +
      (s.events.length ? '<dd>' + s.events.slice(0, 3).map(e => esc(BRON_VELD[e.type] || e.type) + ' (' + esc(BRON_VELD[e.status] || e.status || 'status onbekend') + ')' + (e.change ? ': ' + esc(kort(e.change, 120)) : '')).join('<br>') + '</dd>' : '') + '</dl>' + link + '</div>' +
      '<div class="td-stap td-stap-jev"><p class="td-stap-kop"><span>1</span>Jev deelt in, in twee aanroepen</p>' + tri +
      '<p class="td-small">' + vragen.length + ' vragen, ' + aantal + ' opties. Klik een vraag open voor alle opties. Knelpunt, uitgangspunt en overheidstaak komen pas op de ontwikkeling.</p>' +
      '<div class="td-legenda-band"><span class="td-b-hoog">vanaf 0,70: zeker</span><span class="td-b-twijfel">0,25 tot 0,70: twijfel</span><span class="td-b-af">onder 0,25: valt af</span></div>' + rijen + '</div>' +
      '<div class="td-stap"><p class="td-stap-kop"><span>' + ico('down') + '</span>Hier komt het terecht</p><p class="td-small">' + plek + '</p></div>' +
      (compact ? '' : '<div class="td-stap"><p class="td-stap-kop"><span>2</span>Specialist beoordeelt</p><div class="td-oordeel"><button type="button" disabled>Juist</button><button type="button" disabled>Fout</button><button type="button" disabled>Er ontbreekt een koppeling</button></div></div>');
  };

  // ------------------------------------------------------------------ paneel: één ontwikkeling in negen stappen
  const ontPaneel = o => {
    const st = ontStand(o), d = deelVan(o.deel), opg = opgaveVan(o.opgave), T = TRANSITIES[opg.t], sig = o.leden.map(l => l.s), bronnen = new Set(sig.map(s => s.bron)).size;
    const sectie = (icoon, titel, inhoud, echt) => '<section class="td-sectie"><div class="td-sectie-kop"><h4>' + ico(icoon) + titel + '</h4>' + (echt === true ? echtTag : echt === false ? nepTag : '') + '</div>' + inhoud + '</section>';
    const check = (ok, tekst) => '<li class="' + (ok ? 'td-ok' : 'td-nok') + '">' + ico(ok ? 'check' : 'cross') + esc(tekst) + '</li>';
    const echteTriage = sig.filter(s => s.triage.echt);
    const kernAlle = M.signalen.filter(s => s.deel === o.deel && s.pad === o.pad && (o.tech === 'geen' ? s.v.wat === o.type : s.v.tech === o.tech)).length;
    // Kop: wat is dit, en waar valt het onder
    const kop = '<div class="td-paneel-kop"><p class="td-meta"><span class="td-soort td-soort-' + st.soort + '">' + SOORT[st.soort] + '</span>' + cyclusChip(cyclusVan(o)) + (o.bijdrage === 'remt' ? bijdrageTag('remt') : '') + '<span>' + esc(STATUS_B[o.status] || o.status || '') + ' in de baseline</span><span class="td-code">' + o.id + '</span></p>' +
      '<h3>' + esc(o.naam) + '</h3><p class="td-lede">' + esc(o.zin || o.verandering) + '</p>' +
      '<p class="td-pad-route">' + bakTag(d.bak) + ico('chevron') + '<span>' + esc(d.naam) + '</span>' + ico('chevron') + '<span>' + esc(PADEN[o.pad].naam) + '</span></p></div>';
    // 1. Waar gaat het over: het onderwerp uit de lens, met fase en type
    const ti = techInfo(o.tech), mech = (ti?.bm || []).map(m => MECH()[m]).filter(Boolean);
    const andere = (ti?.opgaven || []).filter(id => id !== o.opgave && opgaveVan(id)).map(id => opgaveVan(id).naam.toLowerCase());
    const op = PADEN[o.pad].kant !== 'afbouw', fasen = op ? OPBOUW : AFBOUW, fi = fasen.indexOf(o.fase);
    const spoor = '<ol class="td-fasespoor' + (op ? '' : ' td-afbouw') + '" aria-label="Fasen op de X-curve">' + fasen.map((f, i) => '<li class="' + (i < fi ? 'td-voor' : i === fi ? 'td-nu' : '') + '">' + esc(f) + '</li>').join('') + '</ol>';
    const onderwerp = '<div class="td-onderwerp"><p class="td-onderwerp-naam">' + ico('onderwerp') + esc(o.tech === 'geen' ? TYPEN[o.type] : TECH[o.tech]) + (ti?.kleur ? '<span class="td-onderwerp-kleur">' + esc(KLEUR[ti.kleur] || ti.kleur) + '</span>' : '') + '</p>' +
      (mech.length ? '<p>Wat het verandert in het systeem:</p><div class="td-mech">' + mech.map(m => '<span>' + esc(m) + '</span>').join('') + '</div>' : (o.tech === 'geen' ? '<p>Geen technologie in de kern. Het onderwerp is het type innovatie: ' + esc(TYPEN[o.type].toLowerCase()) + '.</p>' : '')) +
      (andere.length ? '<p class="td-small">Raakt mogelijk ook: ' + esc(andere.slice(0, 3).join(', ')) + '.</p>' : '') +
      (ti?.tegenvraag ? '<p class="td-tegenvraag"><span>Tegenvraag van de lens</span>' + esc(ti.tegenvraag) + '</p>' : '') + '</div>';
    const wat = onderwerp + '<dl class="td-feiten"><dt>Fase</dt><dd>' + esc(cap(o.fase)) + ' <span class="td-muted">op de ' + (op ? 'opbouwlijn' : 'afbouwlijn') + '</span>' + spoor + '</dd>' +
      '<dt>Type</dt><dd>' + esc(TYPEN[o.type]) + '</dd>' +
      (o.object ? '<dt>Object</dt><dd>' + esc(o.object) + '</dd><dt>Verandering</dt><dd>' + esc(o.verandering) + '</dd>' : '') +
      '<dt>Opgave</dt><dd>' + esc(T.naam) + ' › ' + esc(opg.id + ' ' + opg.naam) + (o.ook.length ? '<br><span class="td-muted">Draagt ook bij aan ' + o.ook.map(id => esc(id + ' ' + opgaveVan(id).naam)).join(', ') + '.</span>' : '') + '</dd></dl>' +
      (o.ankers.length ? '<details class="td-klap-licht"><summary>Ankers en grenzen van de definitie</summary><ul class="td-ankers">' + o.ankers.map(x => '<li><span class="td-code">' + esc(x.id) + '</span>' + esc(x.tekst) + '</li>').join('') + '</ul>' + (o.grenzen.length ? '<p class="td-small td-muted">Grenzen: ' + o.grenzen.map(esc).join('; ') + '</p>' : '') + '</details>' : '');
    // 2. Wat RVO ermee kan: handelingsperspectief, overheidstaak, instrumenten, uitgangspunt, bijdrage
    const [taak, tk] = takenTop(o), past = TAAK_PAST[taak] || [], kp = o.knelpunt.kp, kt = o.knelpunt.toets;
    const reden = [past.includes(o.fase) ? 'de fase ' + o.fase : '', ...past.filter(x => x.startsWith('SYS-')).map(x => x.toLowerCase()), kp && past.includes('SYS-02') && (kp.mechanisme || []).includes('regulatory') ? 'knelpunt ' + kp.id : ''].filter(Boolean).join(', ');
    const wv = o.instr.gat ? o.instr.gat.wv || (PADEN[o.pad].onderdeel === 'keten' ? 'WV-02' : PADEN[o.pad].onderdeel === 'consumptie' ? 'WV-03' : PADEN[o.pad].kant === 'afbouw' ? 'WV-04' : 'WV-01') : null;
    const wvTekst = wv ? (WITTE_VLEKKEN.find(x => x.id === wv) || {}).tekst : '';
    const rij = (label, inhoud, uitleg) => '<div class="td-duid-rij"><p class="td-duid-l">' + label + (uitleg ? tip(uitleg) : '') + '</p>' + inhoud + '</div>';
    const duiding = '<div class="td-duiding"><div class="td-duiding-kop"><h4>' + ico('kompas') + 'Wat RVO ermee kan</h4>' + nepTag + '</div><div class="td-duiding-body">' +
      rij('Handelingsperspectief', '<p class="td-duid-waarde">' + esc(o.hp.naam) + '</p>' + (o.stuur.length ? '<p class="td-small">Sturingsrichting die deze ontwikkeling raakt:</p><ul class="td-richtingen">' + o.stuur.map(x => '<li>' + ico('arrow') + esc(x.tekst) + '</li>').join('') + '</ul>'
        : '<p class="td-small">Geen sturingsrichting van dit vlak sluit direct aan op de deelopgave. Het vlak stuurt op:</p><ul class="td-richtingen td-richtingen-alle">' + (o.hp.stuurt_op || []).map(x => '<li>' + ico('arrow') + esc(x.tekst) + '</li>').join('') + '</ul>'), 'Het vlak uit de verandertheorie. Het volgt uit het veranderpad. De sturingsrichtingen zijn de opties voor de duiding.') +
      rij('Overheidstaak', '<p class="td-duid-waarde">' + esc(TAKEN[taak]) + '<span class="td-kans">' + getal(tk) + '</span></p>' + (reden ? '<p class="td-small">Past bij ' + esc(reden) + '.</p>' : '') + '<details class="td-klap-licht"><summary>Alle overheidstaken</summary>' + Object.entries(o.taken).sort((a, b) => b[1] - a[1]).map(([t, k]) => optie(esc(TAKEN[t]), k)).join('') + '</details>', 'Acht overheidstaken uit de verandertheorie. De kans is een voorzet van de demo.') +
      rij('Instrumenten', instrLijst(o.instr) + (wv ? '<p class=\"td-small\"><strong>Witte vlek ' + wv + ':</strong> ' + esc(wvTekst) + '</p>' : ''), 'Genoemd: de bron noemt het instrument. Past: fase, activiteit en technologie komen overeen met het voorfilter. Gat: gekoppeld knelpunt zonder open instrument. Niet genoemd bewijst niet dat een instrument niet werkt.') +
      rij('Uitgangspunt van de bak', '<p class="td-duid-waarde">' + esc(PRINCIPES[o.principe[0]]) + '</p><p class="td-small">' + esc(o.principe[1]) + '</p>', 'De uitgangspunten, per bak gekoppeld.') +
      rij('Bijdrage per bak', bakCellen(o) + '<p class="td-small">2 positief of herstel, 1 minder druk, 0 neutraal, -1 negatief. De specialist bevestigt.</p>', 'Schaal van de transitiekaart, de transitiegerichtheidstoets.') +
      '<p class="td-duiding-voet">Een vlak, taak of uitgangspunt is een richting om te onderzoeken, geen advies. In de briefing wordt dit één alinea: wat, waar het stokt, wat RVO ermee kan.</p>' +
      '<div class="td-oordeel"><button type="button" disabled>Volgen</button><button type="button" class="td-secundair" disabled>Verdiepen</button><button type="button" class="td-secundair" disabled>Gesprek voorbereiden</button><button type="button" class="td-secundair" disabled>Afwijzen</button></div></div></div>';
    // 3. Waar het stokt: het knelpunt koppelt de specialist; Jev toetst daarna per publicatie
    const kpOpties = () => {
      const eigen = KNELPUNTEN.filter(x => (x.transitie || []).includes(d.oude_code) || (opg.t === 'LV' && x.domein === 'voedsel')), rest = KNELPUNTEN.filter(x => !eigen.includes(x));
      const hint = o.knelpunt.hint, keuze = state.knelKeuze[o.id] || hint || (eigen[0] || KNELPUNTEN[0] || {}).id;
      const optie = x => '<option value="' + esc(x.id) + '"' + (x.id === keuze ? ' selected' : '') + '>' + esc(x.id + ' · ' + kort(x.naam, 70)) + (x.id === hint ? ' (past bij de waarnemingen)' : '') + '</option>';
      return '<select class="td-knel-select" data-knel-kies="' + o.id + '" aria-label="Kies een knelpunt uit de knelpuntenkaart">' + (eigen.length ? '<optgroup label="Past bij ' + esc(d.naam) + '">' + eigen.map(optie).join('') + '</optgroup>' : '') + '<optgroup label="Andere knelpunten">' + rest.map(optie).join('') + '</optgroup></select>';
    };
    const stokt = kp
      ? '<div class="td-knel-kaart"><p class="td-knel-naam"><span class="td-code">' + esc(kp.id) + '</span>' + esc(kp.naam) + echtTag + '</p><p class="td-small">' + esc(kort(kp.omschrijving || '', 220)) + '</p><p class="td-small td-muted">Gekoppeld door ' + esc(o.knelpunt.door) + (o.knelpunt.datum ? ' op ' + esc(o.knelpunt.datum) : '') + '. Soort: ' + esc(KNELSOORT[MECH_KS[(kp.mechanisme || [])[0]]] || (kp.mechanisme || []).join(', ')) + '.</p></div>' +
        '<p><strong>Jev toetst per publicatie</strong> ' + nepTag + ': ' + Object.entries(kt.tel).filter(([, n]) => n).map(([k, n]) => n + '× ' + KNELTOETS[k].toLowerCase()).join(', ') + '.</p>' +
        '<ul class="td-knel-toets">' + kt.per.filter(x => x.uitkomst !== 'zegt_niets').slice(0, 5).map(x => '<li><span class="td-rchip td-r-' + (x.uitkomst === 'vergroot' ? 'remt' : 'versterkt') + '">' + KNELTOETS[x.uitkomst] + '</span><button type="button" class="td-link-knop" data-sig="' + x.s.i + '">' + esc(kort(x.s.t, 70)) + '</button><span class="td-muted">' + getal(x.kans) + '</span></li>').join('') + '</ul>' +
        '<p class="td-small">' + esc(o.knelpunt.tekst) + '</p><div class="td-oordeel"><button type="button" class="td-secundair" data-knel-los="' + o.id + '">Koppeling weghalen</button></div>'
      : '<p>' + esc(o.knelpunt.tekst) + ' Een knelpunt komt niet uit de bron: de specialist koppelt het. Daarna toetst Jev per publicatie of het knelpunt groter of kleiner wordt, of wordt omzeild.</p>' +
        '<div class="td-knel-kies">' + kpOpties() + '<button type="button" data-knel-koppel="' + o.id + '">Knelpunt koppelen</button></div>';
    // 4. Bewijs: events, publicaties, drempel
    const bewijs = '<p>' + o.events.length + ' events uit ' + o.leden.length + ' publicaties en ' + bronnen + ' bronnen. Richting per event: ' + Object.entries(RICHTING).map(([r, l]) => { const n = o.events.filter(e => e.richting === r).length; return n ? n + '× ' + l.toLowerCase() : ''; }).filter(Boolean).join(', ') + '.</p>' +
      tijdlijn(o.events) + '<ul class="td-check">' + check(st.zeker.length >= 2, 'Minstens 2 zekere events: ' + st.zeker.length) + check(st.soort === 'trend', 'Trend: 3 events, 2 bronnen, 30 dagen (' + st.zeker.length + ', ' + st.bronnen + ', ' + st.span + ')') + '</ul>' +
      '<p><strong>Uitkomst: ' + SOORT[st.soort].toLowerCase() + '.</strong> De baseline noemt dit: ' + esc(o.soortEcht) + '. ' + cyclusChip(cyclusVan(o)) + ' <span class="td-muted">sinds ' + esc(M.cyclusVanaf) + '</span></p>' +
      eventLijst(o.events, o, 4) + '<p class="td-small td-muted">' + kernAlle + ' publicaties delen deze kern.' + (echteTriage.length ? ' Echte triage van Jev bij ' + echteTriage.length + ' publicaties.' : '') + ' Klap een event open voor de publicaties en de signaalkaart.</p>';
    return kop + sectie('onderwerp', 'Waar gaat het over?', wat, true) + '<section class="td-sectie">' + duiding + '</section>' + sectie('alert', 'Waar het stokt', stokt) + sectie('bewijs', 'Bewijs', bewijs, true) +
      '<p class="td-small td-muted">De negen stappen van het model staan onder Het idee.</p>';
  };
  const evPaneel = e => {
    const o = e.plaats?.o;
    return '<div class="td-paneel-kop"><p class="td-meta"><span>Event ' + e.id + '</span>' + tip('Nagebootst: publicaties met grotendeels dezelfde titel of dezelfde actor, binnen 21 dagen. In de radar komen events uit de canonieke events.') + '<span>uit ' + e.sig.length + (e.sig.length === 1 ? ' publicatie' : ' publicaties') + '</span></p><h3>' + esc(e.titel) + '</h3>' +
      '<p class="td-small">' + richtingChip(e.richting) + ' <span class="td-muted">' + esc(e.datum || '') + ' · ' + e.bronnen + (e.bronnen === 1 ? ' bron' : ' bronnen') + ' · fase ' + esc(INNOFASEN[e.fase] || e.fase) + '</span></p>' +
      '<p class="td-small">Lenzen: ' + lensLabels(Object.fromEntries(e.lenzen.map(l => [l, 1]))).replace(/ 1</g, '<') + '</p>' +
      '<p class="td-small">' + (o ? 'Hoort bij ontwikkeling <button type="button" class="td-link-knop" data-ont="' + o.id + '">' + esc(o.id + ' ' + o.naam) + '</button>.' : e.opgave ? 'Los event in ' + esc(e.opgave + ' ' + opgaveVan(e.opgave).naam) + '. Het hoort nog bij geen ontwikkeling.' : 'Geen opgave boven 0,25.') + '</p></div>' +
      '<section class="td-sectie"><div class="td-sectie-kop"><h4>' + ico('bewijs') + 'Publicaties</h4></div><ul class="td-pubs">' + e.sig.map(s => { const l = o?.leden.find(x => x.s === s); return publicatie(s, l ? ' · ' + esc(l.rol) + ', zekerheid ' + getal(l.z) : '') + (l?.passage ? '<li class="td-pub-passage">"' + esc(kort(l.passage, 220)) + '"</li>' : ''); }).join('') + '</ul></section>';
  };
  const paneel = () => !state.sel ? '<p class="td-muted">Geen signalen.</p>' : state.sel.soort === 'ont' ? ontPaneel(ontVan(state.sel.id)) : state.sel.soort === 'ev' ? evPaneel(M.events.find(e => e.id === state.sel.id)) : vingerafdruk(M.signalen[state.sel.i]);

  // ------------------------------------------------------------------ overzicht
  // Iconen: één lijnstijl, getekend als SVG. Geen tekens of emoji als pictogram.
  const ICO = {
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    up: '<path d="M12 19V5M6 11l6-6 6 6"/>', down: '<path d="M12 5v14M6 13l6 6 6-6"/>', plus: '<path d="M12 5v14M5 12h14"/>', min: '<path d="M6 12h12"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', cross: '<path d="M7 7l10 10M17 7L7 17"/>', alert: '<path d="M12 8v5M12 16.5h.01"/><path d="M10.3 3.9L2.6 17.3A2 2 0 0 0 4.3 20.3h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
    question: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .9-1 1.7M12 17h.01"/>',
    diamond: '<path d="M12 3l9 9-9 9-9-9z"/>', chevron: '<path d="M9 6l6 6-6 6"/>', arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    onderwerp: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r=".8"/>',
    kompas: '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
    bewijs: '<path d="M8 3h6l4 4v14H8z"/><path d="M14 3v4h4M10 12h6M10 16h6"/>'
  };
  const ico = naam => '<svg class="td-ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false">' + (ICO[naam] || ICO.info) + '</svg>';
  const techInfo = id => ((KAART && KAART.lens && KAART.lens.technologieen) || []).find(t => t.id === id);
  const MECH = () => (KAART && KAART.lens && KAART.lens.mechanismen) || {};
  const KLEUR = {groen: 'Groene biotech', wit: 'Witte biotech', ondersteunend: 'Ondersteunend'};
  // Kleine tooltip: uitleg op aanwijzen of aantikken, zodat het scherm rustig blijft.
  const tip = tekst => '<span class="td-tip" tabindex="0" role="note" aria-label="' + esc(tekst) + '" data-tip="' + esc(tekst) + '">' + ico('info') + '</span>';
  const transKeuze = () => '<div class="td-transities" role="group" aria-label="Kies een transitie">' + Object.entries(TRANSITIES).map(([id, T]) => {
    const st = transStand(id), ev = M.events.filter(e => opgaveVan(e.opgave)?.t === id).length, aan = state.t === id;
    return '<button type="button" class="td-trans' + (aan ? ' td-actief' : '') + '" data-t="' + id + '" aria-pressed="' + aan + '"><span class="td-vink">' + ico('check') + '</span><span class="td-trans-naam">' + esc(T.vol) + '</span>' +
      '<span class="td-trans-meta">' + st.opg + ' opgaven · ' + st.onts + (st.onts === 1 ? ' ontwikkeling' : ' ontwikkelingen') + ' · ' + ev + ' events</span>' + (T.vt ? '' : '<span class="td-vt">Nog zonder verandertheorie</span>') + '</button>';
  }).join('') + '</div>';
  const visieBlok = T => !T.vt ? '' :
    '<section class="td-visie"><p class="td-visie-tekst">' + esc(T.visie) + tip('Bron: ' + T.bron + '.') + '</p>' +
    '<div class="td-voorzet"><p class="td-kop">Hoe gaat het? ' + tip('Berekend uit de signalen. Een voorzet, geen oordeel.') + '</p><ul>' + voorzet().map(v => '<li>' + esc(v) + '</li>').join('') + '</ul></div></section>' +
    '<details class="td-doelen td-klap-licht"><summary>Doelen en afspraken (' + T.doelen.length + ')</summary><div class="td-doel-grid">' +
    T.doelen.map(d => '<div class="td-doel"><span class="td-doel-jaar">' + d.jaar + '</span><span>' + esc(d.tekst) + '</span>' + bakTag(d.bak) + (d.afspraak ? '<em>' + esc(d.afspraak) + '</em>' : '') + '<small>' + esc(d.bron) + '</small></div>').join('') + '</div></details>';
  const opgaveBlok = o => {
    const st = opgStand(o), s = STATUS[st.status], n = st.eigen.length + st.ook.length, open = state.open === o.id;
    return '<button type="button" class="td-opgblok td-st-' + st.status + (open ? ' td-open' : '') + '" data-open="' + o.id + '" aria-pressed="' + open + '" title="' + esc(o.betekenis + ' Stand: ' + s.label.toLowerCase() + '.') + '">' +
      ico(s.icoon) + '<span class="td-code">' + o.id + '</span><span>' + esc(o.naam) + '</span>' + (n ? '<span class="td-tel">' + n + (n === 1 ? ' ontwikkeling' : ' ontwikkelingen') + '</span>' : '') + '</button>';
  };
  const losBlok = (los, titel) => {
    if (!los.length) return '';
    const evs = [...new Set(los.map(s => s.ev))].sort((a, b) => (b.datum || '').localeCompare(a.datum || ''));
    const groepen = kernGroepen(los);
    return '<div class="td-los"><span class="td-niveau">' + titel + '</span><strong>' + evs.length + (evs.length === 1 ? ' event' : ' events') + '</strong><span class="td-small td-muted">nog bij geen ontwikkeling, uit ' + los.length + (los.length === 1 ? ' publicatie' : ' publicaties') + '</span>' + tijdlijn(evs) +
      (groepen.length ? '<ul class="td-kandidaten">' + groepen.slice(0, 4).map(([k, l]) => {
        const [deel, pad, tw] = k.split('|'), ev = [...new Set(l.map(s => s.ev))];
        return '<li><span class="td-niveau">Mogelijk nieuw</span>' + tip('Drie of meer losse signalen met dezelfde kern: deelopgave, pad en technologie.') + '<span class="td-chip">' + esc(deelVan(deel)?.naam || deel) + '</span><span class="td-chip td-chip-tech">' + esc(TECH[tw] || TYPEN[tw] || tw) + '</span><b>' + ev.length + ' events</b></li>';
      }).join('') + '</ul>' : '') + '<details class="td-ev-meer"><summary>Bekijk de events</summary>' + eventLijst(evs, null, 12) + '</details></div>';
  };
  const PRIO = {nieuw: 0, verzwakt: 1, versterkt: 2, stil: 3};
  const opgaveDetailEerste = () => { const o = opgaveVan(state.open); if (!o) return null; const st = opgStand(o); return [...st.eigen, ...st.ook].sort((a, b) => PRIO[cyclusVan(a)] - PRIO[cyclusVan(b)])[0]?.id || null; };
  // Stand per deelopgave: de eenheid van de verandertheorie waar iedere ontwikkeling onder valt.
  const deelStand = d => {
    const eigen = M.ontw.filter(x => x.deel === d.id), sig = M.signalen.filter(x => x.deel === d.id), los = sig.filter(x => !plaatsVan(x.i));
    const events = new Set(sig.map(x => x.ev)).size;
    const status = eigen.length ? (eigen.some(x => x.bijdrage === 'remt') ? 'tegenkracht' : 'beweegt') : sig.length ? 'weinig' : 'stil';
    const doel = Object.values(TRANSITIES).flatMap(T => T.doelen).find(x => x.deelopgave === d.id);
    return {eigen, sig, los, events, status, doel};
  };
  // Verandertheoriebord: de deelopgaven in de drie bakken, zoals in de verandertheorie.
  const verandertheorieBord = t => {
    const T = TRANSITIES[t];
    if (!T.vt) return '';
    const deelen = OPGAVEN.flatMap(o => o.deel.filter(d => (o.t === t && !d.elders) || d.elders === t).map(d => ({...d, opgave: o.id, opgaveT: o.t})));
    const kolom = bak => '<div class="td-vt-kolom"><p class="td-vt-kop">' + bakTag(bak) + '<span>' + esc((KAART.kaart.bakken[bak] || {}).doelstelling || '') + '</span></p>' +
      deelen.filter(d => d.bak === bak).map(d => { const st = deelStand(d), S = STATUS[st.status];
        return '<button type="button" class="td-vt-tegel td-bak-rand-' + bak + ' td-st-' + st.status + (state.deel === d.id ? ' td-open' : '') + '" data-deel="' + d.id + '" data-deel-opgave="' + d.opgave + '" aria-pressed="' + (state.deel === d.id) + '" title="' + esc(S.label) + '">' +
          '<strong>' + esc(d.naam) + '</strong><span class="td-vt-tel">' + ico(S.icoon) + (st.eigen.length ? st.eigen.length + (st.eigen.length === 1 ? ' ontwikkeling · ' : ' ontwikkelingen · ') : '') + st.events + ' events' + (d.opgaveT !== t ? ' · via ' + esc(d.opgave) : '') + '</span></button>'; }).join('') + '</div>';
    return '<section class="td-vt-bord"><div class="td-sectiekop"><h3>Deelopgaven uit de verandertheorie</h3><p>Iedere ontwikkeling valt onder één deelopgave. Kies een deelopgave voor de paden en de X-curve.' + tip('De drie overkoepelende doelstellingen en hun opgaven, zoals in de verandertheorie. Een tegel toont het aantal ontwikkelingen en events dat eronder valt.') + '</p></div>' +
      '<div class="td-vt-kolommen">' + Object.keys(BAKKEN).map(kolom).join('') + '</div></section>';
  };
  const opgaveDetail = o => {
    const st = opgStand(o), T = TRANSITIES[o.t], alle = [...st.eigen, ...st.ook];
    const tel = c => alle.filter(x => cyclusVan(x) === c).length;
    const nieuwEv = M.events.filter(e => e.opgave === o.id && (e.datum || '') >= M.cyclusVanaf).length;
    const kraai = alle.filter(x => cyclusVan(x) !== 'stil').sort((a, b) => PRIO[cyclusVan(a)] - PRIO[cyclusVan(b)] || b.events.length - a.events.length).slice(0, 6);
    const padBlok = (pad, onts, los) => '<div class="td-padblok td-kant-' + PADEN[pad].kant + '"><div class="td-pad-kop"><strong>' + esc(PADEN[pad].naam) + '</strong><span class="td-niveau">' + PADEN[pad].kant + ' · ' + esc(PADEN[pad].onderdeel) + '</span><span class="td-code">' + pad + '</span></div>' +
      (onts.length ? '<div class="td-onts">' + onts.map(x => ontKaart(x)).join('') + '</div>' : '') + losBlok(los, 'Los') + '</div>';
    const deelBlok = d => {
      const ds = deelStand(d), S = STATUS[ds.status];
      const paden = [...new Set([...ds.eigen.map(x => x.pad), ...ds.los.map(x => x.pad).filter(Boolean)])].sort();
      const open = state.deel ? state.deel === d.id : true;
      return '<details class="td-deelblok" data-klap="deel-' + d.id + '"' + (open ? ' open' : '') + '><summary><h4>' + esc(d.naam) + '</h4><span class="td-deel-meta">' + bakTag(d.bak) + '<span>' + ds.eigen.length + (ds.eigen.length === 1 ? ' ontwikkeling' : ' ontwikkelingen') + ' · ' + ds.events + ' events</span></span>' +
        '<span class="td-status td-st-' + ds.status + '">' + ico(S.icoon) + esc(S.label) + '</span></summary><div class="td-deel-body">' +
        (ds.doel ? '<p class="td-deel-doel"><strong>Doel:</strong> ' + esc(ds.doel.tekst) + (ds.doel.jaar !== '–' ? ' (' + esc(ds.doel.jaar) + ')' : '') + (ds.doel.afspraak ? ' · ' + esc(ds.doel.afspraak) : '') + '</p>' : '') +
        (d.ja_als ? '<p class="td-deel-doel td-muted"><strong>Telt mee als:</strong> ' + esc(d.ja_als) + '</p>' : '') +
        (ds.eigen.length ? '<div class="td-xklap"><p class="td-rij-kop">Fase op de X-curve' + tip('Stijgende lijn: opbouw van het nieuwe. Dalende lijn: afbouw van het oude. Violet: remt. Geen stip op de afbouwlijn is een blinde vlek, geen bewijs van stilstand.') + '</p>' + xcurve(ds.eigen) + '</div>' : '') +
        (paden.length ? paden.map(pad => padBlok(pad, ds.eigen.filter(x => x.pad === pad).sort((a, b) => PRIO[cyclusVan(a)] - PRIO[cyclusVan(b)]), ds.los.filter(x => x.pad === pad))).join('') : '<p class="td-small td-muted">Geen ontwikkelingen of events via de gekozen domeinen. Stil, of een blinde vlek van de lens.</p>') + '</div></details>';
    };
    const telChip = (n, l) => '<span class="td-tel-chip"><b>' + n + '</b> ' + l + '</span>';
    const ook = st.ook.length ? '<div class="td-padblok td-ook"><div class="td-pad-kop"><strong>Via een andere transitie</strong></div><div class="td-onts">' + st.ook.map(x => ontKaart(x)).join('') + '</div></div>' : '';
    const zonderDeel = st.los.filter(x => !x.deel), metVt = T.vt || o.deel.some(d => d.elders); // KE-01 draagt VT-KLIMAAT uit de verandertheorie van LV
    return '<section class="td-opgdetail"><div class="td-opgdetail-kop"><h3><span class="td-code">' + o.id + '</span> ' + esc(o.naam) + tip(o.betekenis) + '</h3>' +
      '<div class="td-cyclusrij">' + telChip(nieuwEv, 'nieuwe events') + telChip(tel('nieuw'), 'nieuw') + telChip(tel('versterkt'), 'versterkt') + telChip(tel('verzwakt'), 'verzwakt') +
      tip('Deze cyclus: ' + M.cyclusVanaf + ' tot ' + M.ref + ', vergeleken met alles daarvoor.') + '</div>' +
      (kraai.length ? '<div class="td-kraai-rij"><span class="td-niveau">Kraaiennest</span>' + tip('Voorstel: hoogstens zes ontwikkelingen met nieuwe events. Eerst wat nieuw is of verzwakt. De specialist kiest wat meegaat.') +
        kraai.map(x => '<button type="button" class="td-kraai-chip" data-ont="' + x.id + '">' + cyclusChip(cyclusVan(x)) + esc(kort(x.naam, 50)) + '</button>').join('') + '</div>' : '') + '</div>' +
      (metVt && o.deel.length ? o.deel.map(deelBlok).join('') : losBlok(st.los, 'Los')) + (zonderDeel.length && metVt && o.deel.length ? losBlok(zonderDeel, 'Zonder deelopgave') : '') + ook +
      (!alle.length && !st.los.length ? '<p class="td-muted">Geen signalen via de gekozen domeinen.</p>' : '') + '</section>';
  };

  // ------------------------------------------------------------------ de stappen van het model
  const STAPPEN = [
    ['Bronfeit', 'Taalmodel en code', 'Wat gebeurt er, wie, welke status, met passage. Dubbele publicaties samenvoegen.', 'Een aankondiging is geen resultaat. Een publicatie is geen gebeurtenis.', 'signaal'],
    ['Soort signaal', 'Jev, aanroep 1', 'Verandering, toestand, beleid, knelpunt (waarneming), instrument, meting, context of buiten.', 'Context en buiten vormen geen ontwikkeling, maar blijven zichtbaar.', 'signaal'],
    ['Transitie-as', 'Jev, aanroep 1', 'Deelopgave uit de verandertheorie, onder een Kompas-opgave. De bak volgt uit de deelopgave.', '"Ja als" en "nee als" van de deelopgave, met passage. Hoogstens drie deelopgaven.', 'transitie'],
    ['Onderwerp', 'Jev, aanroep 1', 'Waar het over gaat: technologie, product, beleid of markt, uit een lijst die groeit uit de signalen.', 'Het onderwerp speelt de hoofdrol in de passage. Een trefwoord is niet genoeg. "Nieuw onderwerp" mag.', 'innovatie'],
    ['Pad, richting en fase', 'Jev, aanroep 2', 'Opbouw, afbouw of ombouw, of optimalisatie; het onderdeel (productie, consumptie, keten) volgt uit de bak. Versterkt, remt of gemengd. Fase uit de proxies op de kaart.', 'Vervanging moet blijken. Extra aanbod is geen afbouw.', 'transitie'],
    ['Kern', 'Code', 'Kern = deelopgave + pad + onderwerp. Zonder onderwerp: type innovatie.', 'Fase en richting zijn kenmerken, geen sleutel. Anders ontstaan groepjes van één.', 'ontwikkeling'],
    ['Definitie', 'Taalmodel', 'De ontwikkeling in één zin: van ... naar .... Met ankers en grenzen.', 'Dezelfde toestand verandert bij hetzelfde object. Een mening is geen verandering.', 'ontwikkeling'],
    ['Toets en drempel', 'Jev en code', 'Elk signaal aan de ankers: steunt, nuanceert of spreekt tegen.', '2 gebeurtenissen: ontwikkeling. 3 gebeurtenissen, 2 bronnen, 30 dagen: trend.', 'ontwikkeling'],
    ['Bijdrage en duiding', 'Jev, mens beslist', 'Bijdrage per bak (schaal 2, 1, 0, -1), knelpunt door de specialist, instrumentstatus, handelingsperspectief en overheidstaak, uitgangspunt van de bak.', 'Activiteit is geen effect. Winst op een bak is geen systeemwinst.', 'duiding']
  ];
  const stappenBlok = () => '<section class="td-blok td-pijplijn"><h3>Van signaal naar ontwikkeling: de stappen van het model</h3>' +
    '<p class="td-small td-muted">Twee assen leggen de basis. De transitie-as zegt waaraan het signaal kan bijdragen. De innovatie-as zegt waaraan gewerkt wordt. De ontwikkeling ontstaat waar die twee elkaar raken, langs een veranderpad. Alle namen komen uit de transitiekaart ' + esc(KAARTVERSIE) + '.</p>' +
    '<div class="td-assen"><div class="td-as-kaart td-as-transitie"><strong>Transitie-as</strong><span>transitie › Kompas-opgave › deelopgave › bak (ecologisch, sociaal-ethisch, economisch)</span></div><div class="td-as-plus">+</div>' +
    '<div class="td-as-kaart td-as-innovatie"><strong>Innovatie-as</strong><span>onderwerp › type innovatie › fase</span></div><div class="td-as-plus">+</div>' +
    '<div class="td-as-kaart td-as-pad"><strong>Veranderpad</strong><span>opbouw, afbouw of ombouw; productie, consumptie of keten</span></div><div class="td-as-plus">=</div>' +
    '<div class="td-as-kaart td-as-ontwikkeling"><strong>Kern van de ontwikkeling</strong><span>bijvoorbeeld: eiwittransitie + opbouw duurzame consumptie + fermentatie-eiwit</span></div></div>' +
    '<ol class="td-pijp">' + STAPPEN.map(([t, wie, wat, crit, as], i) => '<li class="td-pijp-stap td-as-' + as + '"><span class="td-st-nr">' + (i + 1) + '</span><strong>' + t + '</strong><span class="td-wie td-wie-' + wie.split(' ')[0].toLowerCase() + '">' + wie + '</span><span class="td-pijp-wat">' + wat + '</span><span class="td-pijp-crit"><b>Criterium:</b> ' + crit + '</span></li>').join('') + '</ol>' +
    '<details class="td-kritisch"><summary>Kritische punten in dit ontwerp</summary><ul class="td-uitleg">' +
    '<li><strong>Te veel bakjes in de sleutel geeft groepjes van één signaal.</strong> Groepeer alleen op de kern. Al het andere is een kenmerk om op te tellen en te filteren.</li>' +
    '<li><strong>De opgave alleen is te grof; het onderwerp alleen zegt niets over de transitie.</strong> Daarom combineert de kern beide.</li>' +
    '<li><strong>Beleid en markt hebben geen technologie.</strong> Zij krijgen een onderwerp van de soort beleid of markt, zodat ze in de opgave zichtbaar blijven.</li>' +
    '<li><strong>Een knelpunt komt niet uit de bron.</strong> De specialist voert het in op de ontwikkeling; Jev toetst daarna per signaal of het dat knelpunt raakt.</li>' +
    '<li><strong>Bijdrage is niet hetzelfde als activiteit.</strong> Een fabriek is opbouw. Bijdragen aan de opgave doet die pas als vervanging of effect blijkt.</li>' +
    '<li><strong>Een tegenbeweging is ook een ontwikkeling.</strong> Zij valt binnen dezelfde kern als de opbouw en laat zien waar het stokt.</li>' +
    '<li><strong>Eén ontwikkeling kan aan twee bakken bijdragen en daar botsen.</strong> De verandertheorie vraagt die afweging zichtbaar te maken.</li></ul></details></section>';


  // ------------------------------------------------------------------ pagina: het idee
  const laag1 = (titel, tekst, extra = '') => '<div class="td-laag' + extra + '"><strong>' + titel + '</strong><span>' + tekst + '</span></div>';
  const idee = () => '<section class="td-held"><h2>Van biotechradar naar transitieradar</h2>' +
    '<p class="td-lede">Dezelfde signalen, een andere vraag. Niet alleen "wat gebeurt er in biotech?", maar ook "beweegt de transitie, en helpen onze instrumenten?"</p>' +
    '<div class="td-held-knoppen"><button type="button" data-tab="overzicht">Bekijk de demo</button> <button type="button" data-tab="jev">Zo deelt Jev in</button></div></section>' +
    '<section class="td-blok"><h3>1. De verandertheorie is de kapstok</h3><div class="td-ladder">' +
    laag1('Transitie', 'Visie, doelen en internationale afspraken') + '<i class="td-pijl">' + ico('down') + '</i>' +
    laag1('Maatschappelijke opgave', 'De twintig opgaven uit het Kompas van RVO: zeven klimaat en energie, zes landbouw en voedsel, zeven economie.') + '<i class="td-pijl">' + ico('down') + '</i>' +
    laag1('Deelopgave', 'Uit de verandertheorie, in drie bakken: ecologisch (duurzame productie), sociaal-ethisch (duurzame consumptie), economisch (duurzame ketens). Iedere ontwikkeling valt onder precies één deelopgave; het bord toont ze per bak.') + '<i class="td-pijl">' + ico('down') + '</i>' +
    laag1('Veranderpad', 'Opbouw, afbouw of ombouw van productie, consumptie en keten. Met de fase op de X-curve.') + '<i class="td-pijl">' + ico('down') + '</i>' +
    '<div class="td-snij">' + laag1('Ontwikkeling', 'Waar transitie-as en innovatie-as elkaar raken. Van ... naar .... Hier hangen knelpunt (door de specialist), instrument, handelingsperspectief en overheidstaak.', ' td-laag-snij') + '<div class="td-lens-kaart">Innovatie-as<br><strong>Biotech als lens</strong><br><span class="td-small">onderwerp, type, fase</span></div></div>' + '<i class="td-pijl">' + ico('down') + '</i>' +
    laag1('Signaal', 'Het bewijs, met bronpassage') + '</div>' +
    '<ul class="td-uitleg"><li>Een opgavemanager ziet de eigen indeling: transitie, opgave, pad, fase.</li><li>De huidige biotechradar blijft werken. Het transitiebord is een extra kijkrichting op dezelfde signalen.</li></ul></section>' +
    '<section class="td-blok"><h3>2. Jev is de sorteermachine, geen trechter</h3><p>Jev beantwoordt per signaal een vaste set korte vragen in twee aanroepen (de tweede krijgt de gekozen deelopgave mee), en geeft elke optie een kans. Daardoor:</p><ul class="td-uitleg">' +
    '<li><strong>Tellen kan.</strong> Elk signaal krijgt dezelfde vragen met dezelfde opties. Zo tel je per opgave, pad, fase en instrumentsoort.</li>' +
    '<li><strong>Goedkoop genoeg voor alles.</strong> In de proef kostten 619 indelingen samen 8 dollarcent. Jev kan elk signaal op alle transities toetsen.</li>' +
    '<li><strong>Twijfel is zichtbaar.</strong> Kansen tussen 0,25 en 0,70 gaan naar de specialist.</li>' +
    '<li><strong>De duiding wordt snel en precies.</strong> Het taalmodel schrijft alleen op de bakjes die Jev koos, met de bronpassage. Het hoeft niets te zoeken of te raden.</li>' +
    '<li><strong>Wat Jev niet doet:</strong> nieuwe ontwikkelingen bedenken. Dat doet het taalmodel; Jev toetst daarna elk signaal.</li></ul>' +
    '<div class="td-held-knoppen"><button type="button" data-tab="jev">Bekijk hoe Jev 20 signalen indeelt</button></div></section>' +
    '<section class="td-blok"><h3>3. Instrumenten: de tien soorten uit de verandertheorie</h3><div class="td-chips-rij">' + Object.values(INSTRSOORT).map(n => '<span class="td-chip">' + esc(n) + '</span>').join('') + '</div><p class="td-small">Per ontwikkeling zie je welk soort instrument de signalen raken, en of het aansluit, tekortschiet, ontbreekt of tegenwerkt.</p></section>' +
    '<section class="td-blok"><h3>4. Handelingsperspectief uit de verandertheorie</h3><p class="td-small">Een ontwikkeling valt onder een van de vier kolommen; de kolom volgt uit het pad. De duiding geeft per ontwikkeling de sturingsrichting, de overheidstaak en het uitgangspunt van de bak terug.</p>' +
    '<div class="td-hp-rij">' + HP.map(c => '<div class="td-hp"><strong>' + esc(c.naam) + '</strong><ul class="td-uitleg">' + (c.stuurt_op || []).map(x => '<li>' + esc(x.tekst) + '</li>').join('') + '</ul></div>').join('') + '</div>' +
    '<div class="td-twee"><div><h4>Overheidstaken</h4><ul class="td-uitleg">' + Object.values(TAKEN).map(t => '<li>' + esc(t) + '</li>').join('') + '</ul></div><div><h4>Uitgangspunten per bak</h4>' +
    Object.entries(BAKKEN).map(([bak, naam]) => '<p class="td-small"><span class="td-bak td-bak-' + bak + '">' + esc(naam) + '</span> ' + Object.entries(PRINCIPE_BAK).filter(([, b]) => b === bak).map(([id]) => esc(PRINCIPES[id])).join(', ') + '</p>').join('') + '</div></div>' +
    '<p class="td-small td-muted">Een overheidstaak of handelingsperspectief is een richting om te onderzoeken, geen advies. De specialist beslist.</p></section>';


  // ------------------------------------------------------------------ stroom: van event naar grote lijn
  const stroom = () => {
    const alle = M.events.filter(e => e.opgave && (e.plaats || state.stroomAlle));
    if (!alle.length) return '<p class="td-muted">Geen events met een plek.</p>';
    const rij = alle.length > 60 ? 11 : 24, top = 52, X = {sig: 350, ont: 575, pad: 800, opg: 1030, tr: 1250}, labels = rij > 20;
    const items = alle.map(e => ({e, p: e.plaats}));
    const orde = x => x.p ? M.ontw.indexOf(x.p.o) : 500 + OPGAVEN.findIndex(o => o.id === x.e.opgave);
    items.sort((a, b) => orde(a) - orde(b) || (b.e.datum || '').localeCompare(a.e.datum || '')).forEach((x, r) => { x.y = top + r * rij; });
    const H = top + items.length * rij + 14;
    const plaats = groepen => {
      const lijst = Object.values(groepen).map(g => ({...g, y: g.ys.reduce((a, b) => a + b, 0) / g.ys.length})).sort((a, b) => a.y - b.y);
      const gap = Math.min(34, (H - top - 14) / Math.max(lijst.length - 1, 1));
      lijst.forEach((g, i) => { if (i && g.y < lijst[i - 1].y + gap) g.y = lijst[i - 1].y + gap; });
      const over = lijst.length ? lijst[lijst.length - 1].y - (H - 14) : 0;
      if (over > 0) lijst.forEach(g => { g.y -= over; });
      lijst.forEach((g, i) => { if (g.y < top + i * gap) g.y = top + i * gap; });
      return Object.fromEntries(lijst.map(g => [g.id, g]));
    };
    const voeg = (g, id, y) => (g[id] ||= {id, ys: []}).ys.push(y);
    const ontG = {}, padG = {}, opgG = {}, trG = {};
    items.forEach(x => { if (x.p) voeg(ontG, x.p.o.id, x.y); });
    const ontN = plaats(ontG);
    Object.values(ontN).forEach(n => { const o = ontVan(n.id); voeg(padG, o.pad + '|' + o.opgave, n.y); });
    items.forEach(x => { if (!x.p && x.e.pad) voeg(padG, x.e.pad + '|' + x.e.opgave, x.y); });
    const padN = plaats(padG);
    Object.values(padN).forEach(n => voeg(opgG, n.id.split('|')[1], n.y));
    Object.values(ontN).forEach(n => ontVan(n.id).ook.forEach(id => voeg(opgG, id, n.y + 30)));
    items.forEach(x => { if (!x.p && !x.e.pad) voeg(opgG, x.e.opgave, x.y); });
    const opgN = plaats(opgG);
    Object.values(opgN).forEach(n => voeg(trG, opgaveVan(n.id).t, n.y));
    const trN = plaats(trG);
    const lijn = (x1, y1, x2, y2) => { const m = (x1 + x2) / 2; return 'M' + x1 + ' ' + y1 + ' C' + m + ' ' + y1 + ',' + m + ' ' + y2 + ',' + x2 + ' ' + y2; };
    let lijnen = '', tekst = '';
    items.forEach(x => {
      const doel = x.p ? [X.ont, ontN[x.p.o.id].y] : x.e.pad ? [X.pad, padN[x.e.pad + '|' + x.e.opgave].y] : [X.opg, opgN[x.e.opgave].y];
      lijnen += '<path class="td-l td-r-' + x.e.richting + (x.p && x.p.z < HOOG ? ' td-l-twijfel' : '') + (!x.p ? ' td-l-los' : '') + '" data-ev="' + x.e.id + '" d="' + lijn(X.sig + 8, x.y, doel[0], doel[1]) + '" style="stroke-width:' + Math.min(6, 1.5 + x.e.sig.length * .7) + '"/>';
    });
    Object.values(ontN).forEach(n => { const o = ontVan(n.id);
      lijnen += '<path class="td-l td-l-vast" data-l-ont="' + n.id + '" d="' + lijn(X.ont + 8, n.y, X.pad, padN[o.pad + '|' + o.opgave].y) + '"/>';
      o.ook.forEach(id => { lijnen += '<path class="td-l td-l-ook" data-l-ont="' + n.id + '" d="' + lijn(X.ont + 8, n.y, X.opg, opgN[id].y) + '"/>'; }); });
    Object.values(padN).forEach(n => { lijnen += '<path class="td-l td-l-vast" data-l-pad="' + n.id + '" d="' + lijn(X.pad + 8, n.y, X.opg, opgN[n.id.split('|')[1]].y) + '"/>'; });
    Object.values(opgN).forEach(n => { lijnen += '<path class="td-l td-l-vast" data-l-opg="' + n.id + '" d="' + lijn(X.opg + 8, n.y, X.tr, trN[opgaveVan(n.id).t].y) + '"/>'; });
    const knoop = (x, y, extra = '', h = 16) => '<rect class="td-k' + extra + '" x="' + x + '" y="' + (y - h / 2) + '" width="8" height="' + h + '" rx="2"/>';
    items.forEach(x => { tekst += '<g class="td-s" data-ev="' + x.e.id + '" tabindex="0" role="button" aria-label="' + esc(x.e.titel) + '"><title>' + esc(x.e.titel + ' (' + x.e.sig.length + ' publicaties)') + '</title><rect class="td-hit" x="0" y="' + (x.y - rij / 2) + '" width="' + (X.sig + 8) + '" height="' + rij + '"/>' +
      '<text class="td-s-l' + (labels ? '' : ' td-s-l-klein') + '" x="' + (X.sig - 8) + '" y="' + (x.y + 4) + '" text-anchor="end">' + esc(kort(x.e.titel, 40)) + (x.e.sig.length > 1 ? ' (' + x.e.sig.length + ')' : '') + '</text>' + knoop(X.sig, x.y, ' td-k-sig td-r-' + x.e.richting, Math.max(6, rij - 6)) + '</g>'; });
    Object.values(ontN).forEach(n => { const o = ontVan(n.id); tekst += '<g class="td-s-ont" data-k-ont="' + n.id + '" data-ont="' + n.id + '" tabindex="0" role="button">' + knoop(X.ont, n.y, ' td-k-' + ontStand(o).soort + (o.bijdrage === 'remt' ? ' td-k-remt' : '')) + '<text class="td-halo" x="' + (X.ont + 14) + '" y="' + (n.y + 4) + '">' + esc(kort(o.id + ' ' + o.naam, 30)) + '</text></g>'; });
    Object.values(padN).forEach(n => { tekst += '<g data-k-pad="' + n.id + '">' + knoop(X.pad, n.y) + '<text class="td-halo" x="' + (X.pad + 14) + '" y="' + (n.y + 4) + '">' + esc(kort(PADEN[n.id.split('|')[0]].naam, 30)) + '</text></g>'; });
    Object.values(opgN).forEach(n => { const o = opgaveVan(n.id); tekst += '<g data-k-opg="' + n.id + '">' + knoop(X.opg, n.y) + '<text class="td-halo" x="' + (X.opg + 14) + '" y="' + (n.y + 4) + '">' + esc(kort(o.id + ' ' + o.naam, 26)) + '</text></g>'; });
    Object.values(trN).forEach(n => { const T = TRANSITIES[n.id]; tekst += '<g data-k-tr="' + n.id + '">' + knoop(X.tr, n.y, T.vt ? ' td-k-tr' : ' td-k-concept') + '<text class="td-halo td-tr" x="' + (X.tr + 14) + '" y="' + (n.y + 4) + '">' + esc(kort(T.naam, 22)) + '</text></g>'; });
    const kop = [['Events (' + items.length + ')', X.sig, 'end'], ['Ontwikkelingen', X.ont, 'start'], ['Veranderpaden', X.pad, 'start'], ['Opgaven', X.opg, 'start'], ['Transities', X.tr, 'start']]
      .map(([t, x, a]) => '<text class="td-kolom" x="' + (a === 'end' ? x + 8 : x) + '" y="24" text-anchor="' + a + '">' + t + '</text>').join('');
    return '<div class="td-stroom-scroll' + (labels ? '' : ' td-stroom-hoog') + '"><svg class="td-stroom" viewBox="0 0 1460 ' + H + '" role="img" aria-label="Events via ontwikkelingen en veranderpaden naar opgaven en transities">' + kop + '<g class="td-lijnen">' + lijnen + '</g>' + tekst + '</svg></div>';
  };
  const markeer = root => {
    const svg = root.querySelector('.td-stroom');
    if (!svg || !state.sel) return;
    let evs, ont, pad = new Set(), opg = new Set();
    const metEvent = e => { evs = new Set([e.id]); ont = new Set(e.plaats ? [e.plaats.o.id] : []); if (!e.plaats && e.opgave) { if (e.pad) pad.add(e.pad + '|' + e.opgave); opg.add(e.opgave); } };
    if (state.sel.soort === 'sig') metEvent(M.signalen[state.sel.i].ev);
    else if (state.sel.soort === 'ev') metEvent(M.events.find(e => e.id === state.sel.id));
    else { const o = ontVan(state.sel.id); ont = new Set([o.id]); evs = new Set(o.events.map(e => e.id)); }
    ont.forEach(id => { const o = ontVan(id); pad.add(o.pad + '|' + o.opgave); opg.add(o.opgave); o.ook.forEach(x => opg.add(x)); });
    const tr = new Set([...opg].map(id => opgaveVan(id).t));
    svg.classList.add('td-focus');
    const zet = (sel, attr, set) => svg.querySelectorAll(sel).forEach(el => el.classList.toggle('td-on', set.has(attr(el))));
    zet('[data-ev]', el => el.dataset.ev, evs);
    zet('[data-l-ont]', el => el.dataset.lOnt, ont); zet('[data-k-ont]', el => el.dataset.kOnt, ont);
    zet('[data-l-pad]', el => el.dataset.lPad, pad); zet('[data-k-pad]', el => el.dataset.kPad, pad);
    zet('[data-l-opg]', el => el.dataset.lOpg, opg); zet('[data-k-opg]', el => el.dataset.kOpg, opg);
    zet('[data-k-tr]', el => el.dataset.kTr, tr);
  };

  // ------------------------------------------------------------------ instrumenten per ontwikkeling
  // Voorfilter uit de instrumentindex van de kaartenset. Per ontwikkeling: genoemd in de bron (bronfeit),
  // past volgens de kaart (afgeleide relatie) en mogelijk gat (hypothese). Leeg als niets bekend is.
  const instrumentOordeel = o => {
    const sig = o.leden.map(l => l.s), techs = new Set(sig.map(s => s.v.tech).filter(t => t !== 'geen'));
    const fk = sig.map(s => INSTR_FASE[s.v.fase]).filter(Boolean), fasen = new Set(fk.map(f => f.fase)), act = new Set(fk.flatMap(f => f.activiteit));
    const genoemd = INSTRUMENTEN.map(ins => ({ins, sig: sig.filter(s => s.instr.includes(ins.id))})).filter(x => x.sig.length)
      .map(x => ({...x, effect: meest(x.sig.map(s => s.v.effect).filter(e => e !== 'onbekend')) || 'onbekend'}));
    const buiten = [...new Set(sig.flatMap(s => s.instrBuiten))].map(naam => ({naam, sig: sig.filter(s => s.instrBuiten.includes(naam))}));
    const past = INSTRUMENTEN.filter(ins => !genoemd.some(g => g.ins === ins) && ins.fase.some(f => fasen.has(f)) && ins.activiteit.some(a => act.has(a)) &&
      (ins.technologie === 'alle' || ins.technologie.some(t => techs.has(t))));
    const kp = o.knelpunt.kp, nodig = kp ? [...new Set((kp.mechanisme || []).flatMap(m => KNEL_IS[m] || []))] : [];
    const open = [...past, ...genoemd.map(g => g.ins)].filter(i => (i.status === 'open' || i.status === 'onbekend') && nodig.includes(i.soort));
    const gat = kp && !open.length ? {tekst: kp.id + ' ' + kort(kp.naam, 60) + ': ' + (nodig.length ? 'geen open ' + nodig.map(x => (INSTR_IS[x] || x).toLowerCase()).join(' of ') + ' op de kaart voor deze fase.' : 'geen soort instrument op de kaart.'),
        wv: (kp.mechanisme || []).includes('market') ? 'WV-02' : null}
      : kp && genoemd.some(g => g.effect === 'schiet_tekort') ? {tekst: 'De bron zegt dat een genoemd instrument tekortschiet.'}
      : fasen.size === 1 && fasen.has('markt') && !open.length ? {tekst: 'Marktfase: geen instrument op de kaart.', wv: 'WV-02'} : null;
    return {genoemd, buiten, past, gat, fasen: [...fasen], act: [...act], techs: [...techs]};
  };
  const EFFECT_KORT = {sluit_aan: 'sluit aan', schiet_tekort: 'schiet tekort', werkt_tegen: 'werkt tegen', onbekend: 'effect onbekend'};
  const INSTR_STATUS = {open: 'open', tijdelijk_gesloten: 'tijdelijk gesloten', onbekend: 'status onbekend', doorlopend: 'loopt, geen loket'};
  const insChip = (naam, extra, kl, titel) => '<span class="td-ins ' + kl + '" title="' + esc(titel) + '">' + esc(naam) + (extra ? ' <small>' + esc(extra) + '</small>' : '') + '</span>';
  const genoemdCel = r => r.genoemd.map(g => insChip(g.ins.kort, EFFECT_KORT[g.effect], 'td-ins-genoemd td-ins-' + g.effect, g.sig.map(s => s.t).join(' | '))).join('') +
    r.buiten.map(b => insChip(b.naam, 'niet op de kaart', 'td-ins-buiten', b.sig.map(s => s.t).join(' | '))).join('');
  const pastChip = i => insChip(i.kort, INSTR_STATUS[i.status], 'td-ins-past td-ins-st-' + i.status, (INSTR_IS[i.soort] || i.soort) + ' · fase ' + i.fase.join(', ') + ' · ' + i.activiteit.join(', '));
  // Eerst de instrumenten voor deze technologie; generieke instrumenten samen op één regel.
  const pastCel = r => { const eigen = r.past.filter(i => i.technologie !== 'alle'), alg = r.past.filter(i => i.technologie === 'alle');
    return eigen.map(pastChip).join('') + (alg.length ? '<span class="td-ins td-ins-past td-ins-alg" title="' + esc(alg.map(i => i.kort + ': ' + INSTR_STATUS[i.status]).join(' | ')) + '">Generiek: ' + esc(alg.map(i => i.kort).join(', ')) + '</span>' : ''); };
  const gatCel = r => r.gat ? '<span class="td-ins td-ins-gat">' + esc(r.gat.tekst) + (r.gat.wv ? ' <small>' + r.gat.wv + '</small>' : '') + '</span>' : '';
  const instrLijst = r => {
    const rij = (label, soort, html) => html ? '<li><span class="td-ins-kop">' + label + '</span> ' + soort + ' ' + html + '</li>' : '';
    const lijst = rij('Genoemd in de bron', echtTag, genoemdCel(r)) + rij('Past volgens de kaart', nepTag, pastCel(r)) + rij('Mogelijk gat', nepTag, gatCel(r));
    return lijst ? '<ul class="td-instr-lijst td-instr-oordeel">' + lijst + '</ul>' : '<p class="td-small td-muted">Niets genoemd en niets op de kaart.</p>';
  };
  const instrumentMatrix = () => !M.ontw.length ? '<p class="td-muted">Geen ontwikkelingen in de baseline.</p>' :
    '<div class="td-tabel-scroll"><table class="td-tabel td-matrix td-smal"><thead><tr><th>Ontwikkeling</th><th>Indeling door Jev ' + tip('Fase en technologie uit de signalen. Bepalen welke instrumenten volgens de kaart passen.') + '</th>' +
    '<th>Genoemd in de bron ' + tip('Bronfeit: een publicatie noemt het instrument.') + '</th><th>Past volgens de kaart ' + tip('Afgeleide relatie: fase, activiteit en technologie komen overeen met de instrumentindex. Geen instrumentfit of advies.') + '</th>' +
    '<th>Mogelijk gat ' + tip('Hypothese: de specialist koppelde een knelpunt en er is geen open instrument van de passende soort.') + '</th></tr></thead><tbody>' +
    M.ontw.map(o => { const r = o.instr;
      return '<tr><th scope="row"><button type="button" class="td-link-knop" data-ont="' + o.id + '">' + esc(o.id + ' ' + kort(o.naam, 54)) + '</button></th>' +
        '<td class="td-small">' + esc(r.fasen.join(', ') || '—') + (r.act.length ? ' · ' + esc(r.act.join(', ')) : '') + (r.techs.length ? '<br>' + r.techs.map(t => esc(TECH[t] || t)).join(', ') : '') + '</td>' +
        '<td>' + genoemdCel(r) + '</td><td>' + pastCel(r) + '</td><td>' + gatCel(r) + '</td></tr>'; }).join('') +
    '</tbody></table></div>';

  // ------------------------------------------------------------------ tabblad: zo deelt Jev in
  const VRAAG_KOP = {soort: 'Soort', deel: 'Deelopgave', tech: 'Onderwerp', besluit: 'Instrument of besluit', trans: 'Transitie', pad: 'Pad', richting: 'Richting', fase: 'Fase', ont: 'Ontwikkeling'};
  const jevTab = () => {
    const alle = M.signalen.map(s => ({s, q: vragenVoor(s)})), vragen = alle[0]?.q || [];
    const opties = vragen.reduce((a, q) => a + Object.keys(q.opties).length, 0);
    const antwoord = (q, n = 18) => { const [o, k] = topVan(q); return {o, k, l: kort(q.opties[o], n)}; };
    const verdeling = vragen.map((q0, qi) => {
      const c = {}; alle.forEach(({q}) => { const {o} = antwoord(q[qi]); c[o] = (c[o] || 0) + 1; });
      const rij = Object.entries(c).sort((a, b) => b[1] - a[1]), max = rij[0]?.[1] || 1;
      return '<div class="td-verdeling td-as-' + q0.as + '"><p><span class="td-vr-as">' + AS_LABEL[q0.as] + '</span><strong>' + VRAAG_KOP[q0.id] + '</strong> <span class="td-muted">' + Object.keys(q0.opties).length + ' opties</span></p>' +
        rij.slice(0, 8).map(([o, n]) => '<div class="td-vd-rij"><span title="' + esc(q0.opties[o]) + '">' + esc(kort(q0.opties[o], 26)) + '</span><i style="width:' + Math.round(n / max * 100) + '%"></i><b>' + n + '</b></div>').join('') + (rij.length > 8 ? '<p class="td-small td-muted">en ' + (rij.length - 8) + ' andere</p>' : '') + '</div>';
    }).join('');
    const zoek = state.zoek.toLowerCase();
    const zicht = alle.filter(({s}) => (!zoek || s.tekst.includes(zoek) || s.bron.includes(zoek)) && (state.jevOpgave === 'alle' || s.opgave === state.jevOpgave || (state.jevOpgave === 'geen' && !s.opgave)));
    const opgOpties = '<option value="alle">Alle opgaven</option>' + OPGAVEN.map(o => '<option value="' + o.id + '"' + (state.jevOpgave === o.id ? ' selected' : '') + '>' + o.id + ' ' + esc(o.naam) + '</option>').join('') + '<option value="geen"' + (state.jevOpgave === 'geen' ? ' selected' : '') + '>Geen opgave</option>';
    const matrix = '<div class="td-filters"><input type="search" class="td-zoek" placeholder="Zoek in titel, tekst of bron" value="' + esc(state.zoek) + '" aria-label="Zoek een signaal"><select class="td-jev-opg" aria-label="Filter op opgave">' + opgOpties + '</select><span class="td-small td-muted">' + zicht.length + ' van ' + alle.length + ' signalen</span></div>' +
      '<div class="td-tabel-scroll td-jev-scroll"><table class="td-tabel td-jevmatrix"><thead><tr><th>Signaal</th><th>Datum</th>' + vragen.map(q => '<th class="td-as-' + q.as + '">' + VRAAG_KOP[q.id] + '</th>').join('') + '</tr></thead><tbody>' +
      zicht.map(({s, q}) => '<tr class="' + (state.jev === s.i ? 'td-rij-sel' : '') + '" data-jev="' + s.i + '" tabindex="0" role="button"><th scope="row" title="' + esc(s.t) + '">' + esc(kort(s.t, 46)) + '</th><td>' + esc(s.datum) + '</td>' +
        q.map(x => { const a = antwoord(x); return '<td class="td-b-' + band(a.k) + (x.echt ? ' td-cel-echt' : '') + '" title="' + esc(x.opties[a.o] + ': ' + getal(a.k)) + '">' + esc(a.l) + '</td>'; }).join('') + '</tr>').join('') + '</tbody></table></div>';
    const s = M.signalen[state.jev], q = vragenVoor(s), p = plaatsVan(s.i), d = deelVan(s.deel);
    const skelet = '<div class="td-skelet"><p class="td-wat-l">Wat de schrijver van de duiding daardoor meteen heeft</p><ul>' +
      '<li><strong>Waar het over gaat:</strong> ' + esc(s.v.tech === 'geen' ? TYPEN[s.v.wat] : TECH[s.v.tech]) + ', ' + esc(INNOFASEN[s.v.fase].toLowerCase()) + '.</li>' +
      '<li><strong>Waaraan het bijdraagt:</strong> ' + (d ? esc(opgaveVan(s.opgave).naam) + ' › ' + esc(d.naam) + ' (' + BAKKEN[d.bak].toLowerCase() + '), ' + esc(PADEN[s.pad].naam.toLowerCase()) : s.opgave ? esc(s.opgave + ' ' + opgaveVan(s.opgave).naam) : 'geen opgave boven 0,25') + '.</li>' +
      '<li><strong>Welke ontwikkeling:</strong> ' + (p ? esc(p.o.id + ' ' + p.o.naam) : 'geen, los signaal') + '.</li>' +
      '<li><strong>Instrument of besluit genoemd:</strong> ' + esc(BESLUITEN[s.v.besluit].toLowerCase()) + '. <strong>Belemmering gemeld:</strong> ' + esc(KNELSOORT[s.v.knel].toLowerCase()) + ' (waarneming; het knelpunt voert de specialist in op de ontwikkeling).</li>' +
      (p ? '<li><strong>Op de ontwikkeling:</strong> ' + esc(p.o.hp.naam) + '; overheidstaak ' + esc(TAKEN[takenTop(p.o)[0]].toLowerCase()) + (p.o.knelpunt.kp ? '; knelpunt ' + esc(p.o.knelpunt.kp.id) : '') + '.</li>' : '') +
      '</ul><p class="td-small td-muted">Het taalmodel schrijft de duiding alleen op deze bakjes en de bronpassage. Het hoeft niets meer te zoeken of te raden.</p></div>';
    return '<section class="td-blok"><h3>Zo deelt Jev in: twee aanroepen, veel bakjes</h3><p>Jev krijgt per signaal <strong>' + vragen.length + ' vragen met samen ' + opties + ' opties</strong>, in twee aanroepen: eerst de onafhankelijke vragen, dan pad, richting en fase met de gekozen deelopgave als toestand. Elke optie krijgt een kans. Er is geen trechter: niets valt weg. De laatste vraag hoort bij de ontwikkeling.</p>' +
      '<p class="td-small">De vraag naar de deelopgave gebruikt de <strong>echte triage van Jev</strong> (' + M.signalen.filter(x => x.triage.echt).length + ' van ' + M.signalen.length + ' signalen). De andere vragen zijn in deze demo nagebootst met vaste regels. ' + echtTag + ' ' + nepTag + '</p>' +
      '<div class="td-legenda-band"><span class="td-vr-as td-as-signaal">Signaal</span><span class="td-vr-as td-as-innovatie">Innovatie-as</span><span class="td-vr-as td-as-transitie">Transitie-as</span><span class="td-vr-as td-as-duiding">Duiding</span><span class="td-vr-as td-as-ontwikkeling">Ontwikkeling</span></div>' +
      '<h4>Hoe de bakjes zich vullen over ' + M.signalen.length + ' signalen</h4><div class="td-verdelingen">' + verdeling + '</div></section>' +
      '<section class="td-blok"><h3>Alle signalen, alle vragen</h3><p class="td-small td-muted">Een rij is één signaal. Een cel is het antwoord met de hoogste kans. Schuin gedrukt is twijfel; vet omlijnd komt uit de backend. Klik een rij aan.</p>' + matrix + '</section>' +
      '<section class="td-blok td-jev-detail" id="td-jev-detail"><div>' + skelet + '</div><div>' + vingerafdruk(s, true) + '</div></section>';
  };

  // ------------------------------------------------------------------ pagina: overzicht
  const LENZEN = {
    biotech: {naam: 'Biotech', uitleg: 'Groene en witte biotech: de huidige radar, met eigen bronnen en scope.'},
    regeneratief: {naam: 'Regeneratieve landbouw', voorbeeld: true, uitleg: 'Voorbeelddomein: signalen met woorden over bodem, natuur en teelt. Een echt domein heeft eigen bronnen.'},
    rood: {naam: 'Rode biotech', voorbeeld: true, uitleg: 'Voorbeelddomein: medicijnen en zorg. Valt nu buiten de scope van de radar.'}
  };
  const legenda = '<div class="td-legenda">' + richtingChip('versterkt') + richtingChip('gemengd') + richtingChip('remt') +
    tip('Een ontwikkeling telt events, geen publicaties. Klik een kaart voor de events. Klap een event open voor de publicaties en de signaalkaart.') + '</div>';
  const balk = () => {
    const echt = M.bron === 'live';
    const uitleg = (echt ? 'Live uit de radar' + (M.totaal > M.signalen.length ? ', de nieuwste ' + M.signalen.length + ' van ' + M.totaal : '') + '. ' : M.reden + ' ') +
      'Echt: publicaties, triage van Jev op de deelopgaven, ontwikkelingen uit de baseline en de signaalkaarten. Concept: transities, opgaven, paden en fasen. Nagebootst: events, voorbeelddomeinen, cyclus, indeling, knelpunt, instrument en overheidstaak.';
    const lenzen = Object.entries(LENZEN).map(([id, l]) => { const aan = state.lenzen.has(id);
      return '<button type="button" class="td-lenschip td-lens-' + id + (aan ? ' td-aan' : '') + '" data-lens="' + id + '" aria-pressed="' + aan + '" title="' + esc(l.uitleg) + '">' + (aan ? ico('check') : '') + esc(l.naam) + (l.voorbeeld ? ' <small>voorbeeld</small>' : '') + '</button>'; }).join('');
    const per = '<select data-periode aria-label="Periode">' + [['alle', 'Alle tijd'], ['365', 'Laatste jaar'], ['90', 'Laatste 90 dagen'], ['30', 'Laatste 30 dagen']].map(([v, l]) => '<option value="' + v + '"' + (state.periode === v ? ' selected' : '') + '>' + l + '</option>').join('') + '</select>';
    return '<div class="td-filterbalk"><span class="td-filterbalk-l">Domein' + tip('Kies door welke domeinen u kijkt. Een ontwikkeling hoort bij een domein als haar events daarin vallen.') + '</span><span class="td-lenschips">' + lenzen + '</span>' + per +
      '<span class="td-filterbalk-r"><span>' + M.signalen.length + ' publicaties · ' + M.events.length + ' events · ' + M.ontw.length + ' ontwikkelingen</span>' + tip(uitleg) + '<span class="td-badge">Demo</span></span></div>';
  };
  const metPaneel = inhoud => '<div class="td-main"><div class="td-bord">' + inhoud + '</div><aside class="td-paneel" aria-live="polite">' + paneel() + '</aside></div>';
  const klap = (id, titel, uitleg, inhoud) => '<details class="td-blok td-klap" data-klap="' + id + '"' + (state.klap[id] ? ' open' : '') + '><summary><h3>' + titel + '</h3>' + tip(uitleg) + '</summary>' + inhoud + '</details>';
  const overzicht = () => {
    const opg = OPGAVEN.filter(o => o.t === state.t), gekozen = opgaveVan(state.open);
    // Een deelopgave elders (VT-KLIMAAT onder KE-01) opent de opgave van de andere transitie binnen deze view.
    const open = gekozen && (gekozen.t === state.t || (state.deel && gekozen.deel.some(d => d.id === state.deel && d.elders === state.t))) ? gekozen : opg[0];
    return transKeuze() + balk() + visieBlok(TRANSITIES[state.t]) + verandertheorieBord(state.t) +
      '<div class="td-sectiekop"><h3>Kompas-opgaven</h3><p>Zo stuurt RVO. Iedere deelopgave hierboven hoort bij één Kompas-opgave.</p></div><div class="td-opgaven">' + opg.map(opgaveBlok).join('') + '</div>' + metPaneel(opgaveDetail(open)) +
      klap('stroom', 'Van event naar grote lijn', 'Elke lijn is één event; een dikkere lijn heeft meer publicaties. Events gaan via een ontwikkeling en een veranderpad naar een opgave en een transitie.',
        '<label class="td-schakel"><input type="checkbox" data-stroom-alle' + (state.stroomAlle ? ' checked' : '') + '> Ook losse events</label>' + stroom()) +
      klap('instr', 'Instrumenten per ontwikkeling', 'Jev deelt elk signaal in. Code legt daarna de link met het voorfilter van de instrumentenkaart. Een lege cel: niets genoemd en niets op de kaart.', instrumentMatrix());
  };
  const echtBlok = () => '<section class="td-blok td-echt"><h3>Wat is echt en wat is nagebootst?</h3><ul>' +
    '<li><strong>Echt, uit de radar.</strong> Publicaties met titel, samenvatting, gebeurtenissen, bron en datum. De triage van Jev op de deelopgaven en het afbouwpad. De ontwikkelingen uit de baseline, met per publicatie de rol, passage en zekerheid. De signaalkaart achter iedere publicatie.</li>' +
    '<li><strong>Uit de transitiekaart ' + esc(KAARTVERSIE) + '.</strong> Transities, de twintig Kompas-opgaven, deelopgaven, bakken, paden, fasen, overheidstaken, handelingsperspectief en uitgangspunten; gevalideerd tegen de samenvatting van de verandertheorie. Zie het tabblad Transitiekaart.</li>' +
    '<li><strong>Nagebootst.</strong> Events, de voorbeelddomeinen, de cyclus, soort, fase, onderwerp, pad, richting, waarnemingen van belemmeringen, de Jev-toets per publicatie op een gekoppeld knelpunt, de bijdrage per bak, instrument en overheidstaak. Een gekoppeld knelpunt blijft alleen in deze browser bewaard.</li>' +
    '<li><strong>Niet gebouwd.</strong> Geen modelaanroep en geen opslag. De pagina leest alleen.</li></ul></section>';

  // ------------------------------------------------------------------ tabblad: de transitiekaart als pagina
  const toestand = v => v && typeof v === 'object' && !Array.isArray(v) && v.value_state ? '<span class="td-muted">' + esc(String(v.value_state).toLowerCase()) + (v.noot ? ': ' + esc(v.noot) : '') + '</span>' : v == null ? '' : esc(String(v));
  const lijst = (items, f = x => esc(String(x))) => items && items.length ? '<ul class="td-uitleg">' + items.map(x => '<li>' + f(x) + '</li>').join('') + '</ul>' : '';
  const tabel = (kop, rijen) => '<div class="td-tabel-scroll"><table class="td-tabel td-kaart-tabel"><thead><tr>' + kop.map(h => '<th>' + h + '</th>').join('') + '</tr></thead><tbody>' +
    rijen.map(r => '<tr>' + r.map((c, i) => i ? '<td>' + c + '</td>' : '<th scope="row">' + c + '</th>').join('') + '</tr>').join('') + '</tbody></table></div>';
  const kblok = (id, titel, inhoud, open) => '<details class="td-kaart-blok" id="td-kaart-' + id + '"' + (open ? ' open' : '') + '><summary><h3>' + titel + '</h3></summary>' + inhoud + '</details>';
  const bronTekst = b => !b ? '' : typeof b === 'string' ? esc(b) : b.document ? esc(b.document) + (b.paginas ? ' p. ' + b.paginas.join(', ') : '') + (b.noot ? ' (' + esc(b.noot) + ')' : '') : toestand(b);
  const kaartTab = () => {
    if (!KAART) return '<p class="td-muted">Geen transitiekaart geladen.</p>';
    const k = KAART.kaart, lens = KAART.lens || {};
    const kop = '<section class="td-held"><h2>Transitiekaart ' + esc(k.kaartversie) + '</h2>' +
      '<p class="td-lede">Eén kaart voor de radar en voor Jev: de drie transities met de twintig Kompas-opgaven, de deelopgaven uit de verandertheorie, en de lens uit die verandertheorie: paden, fasen, systeemfactoren, uitgangspunten, overheidstaken en handelingsperspectief. Per laag staat wat erop hoort, wie het vult en welke vraag Jev krijgt.</p>' +
      '<p class="td-small">Bestand <span class="td-code">kaarten/transitiekaart.yaml</span>, status ' + esc(k.status) + ', peildatum ' + esc(String(k.peildatum)) + '. Eigenaar: ' + toestand(k.eigenaar) + '</p>' +
      '<p class="td-small">Bronnen: ' + Object.entries(k.bronnen || {}).map(([id, b]) => '<strong>' + esc(id) + '</strong> ' + esc(b.titel) + (b.datum ? ', ' + esc(String(b.datum)) : '')).join(' · ') + '</p>' +
      (k.controle ? '<p class="td-small td-muted">' + esc(k.controle) + '</p>' : '') + '</section>';
    const lagen = kblok('lagen', '0. Lagen: waar hoort wat in de radar', tabel(['Laag', 'Wat erop staat', 'Wie vult', 'Jev', 'Wie kijkt'], (k.lagen || []).map(l => [esc(l.id), esc(l.wat), esc(l.wie_vult), esc(l.jev), esc(l.kijkt)])), true);
    const begrippen = kblok('begrippen', '1. Begrippen', tabel(['Begrip', 'Definitie', 'Laag', 'Wie vult', 'Hoort niet', 'Bron'],
      Object.entries(k.begrippen || {}).map(([naam, b]) => [esc(cap(naam)), esc(b.definitie), esc(b.laag), esc(b.wie_vult || ''), esc(b.hoort_niet || ''), bronTekst(b.bron)])));
    const bakken = kblok('bakken', '2. Bakken: de drie overkoepelende doelstellingen', tabel(['Bak', 'Doelstelling', 'Pad-onderdeel', 'Uitgangspunten'],
      Object.entries(k.bakken).map(([id, b]) => ['<span class="td-bak td-bak-' + id + '">' + esc(b.naam) + '</span>', esc(b.doelstelling), esc(b.pad_onderdeel), (b.uitgangspunten || []).map(p => esc(p + ' ' + PRINCIPES[p])).join(', ')])) +
      (k.bakken_noot ? '<p class="td-small td-muted">' + esc(k.bakken_noot) + '</p>' : ''));
    const deelRij = d => ['<span class="td-code">' + esc(d.id) + '</span> ' + esc(d.naam), bakTag(d.bak) + (d.bak_noot ? '<br><span class="td-small td-muted">' + esc(d.bak_noot) + '</span>' : ''), typeof d.doel === 'string' ? esc(d.doel) : toestand(d.doel), esc(d.oude_code || ''), esc(d.ja_als || ''), esc(d.nee_als || ''), bronTekst(d.bron)];
    const transities = k.transities.map(t => {
      const vt = typeof t.verandertheorie === 'string';
      const doelen = (t.doelen_en_afspraken || []).length ? '<h4>Doelen en afspraken</h4>' + tabel(['Doel', 'Jaar', 'Bak', 'Deelopgave', 'Afspraak', 'Bron'], t.doelen_en_afspraken.map(d => [esc(d.tekst), typeof d.jaar === 'number' ? String(d.jaar) : toestand(d.jaar), bakTag(d.bak), esc(d.deelopgave || (d.niveau ? 'niveau ' + d.niveau : '')), esc(d.afspraak || ''), esc(d.bron || '')])) : '';
      const opgaven = t.opgaven.map(o => { const deel = (o.deelopgaven || []).filter(d => typeof d === 'object');
        return '<div class="td-kaart-opgave"><h4><span class="td-code">' + esc(o.id) + '</span> ' + esc(o.naam) + '</h4>' + (o.betekenis ? '<p class="td-small">' + toestand(o.betekenis) + '</p>' : '') + (o.eigenaar ? '<p class="td-small td-muted">Eigenaar: ' + esc(o.eigenaar) + '</p>' : '') +
          (deel.length ? tabel(['Deelopgave', 'Bak', 'Doel', 'Oude code', 'Ja als', 'Nee als', 'Bron'], deel.map(deelRij)) : (o.deelopgaven || []).length ? '<p class="td-small">Deelopgave: ' + o.deelopgaven.map(esc).join(', ') + ' (zie deelopgaven elders)</p>' : '<p class="td-small td-muted">Nog geen deelopgaven: geen verandertheorie.</p>') + '</div>'; }).join('');
      const elders = (t.deelopgaven_elders || []).length ? '<h4>Deelopgaven onder een andere transitie</h4>' + tabel(['Deelopgave', 'Bak', 'Doel', 'Onder opgave', 'Ja als', 'Nee als', 'Bron'], t.deelopgaven_elders.map(d => ['<span class="td-code">' + esc(d.id) + '</span> ' + esc(d.naam), bakTag(d.bak), typeof d.doel === 'string' ? esc(d.doel) : toestand(d.doel), esc(d.onder_opgave) + (d.noot ? '<br><span class="td-small td-muted">' + esc(d.noot) + '</span>' : ''), esc(d.ja_als || ''), esc(d.nee_als || ''), bronTekst(d.bron)])) : '';
      return kblok('tr-' + t.id, '3. ' + esc(t.naam) + ' (' + esc(t.id) + ')', '<p class="td-small">Eigenaar: ' + esc(t.eigenaar || '') + '. Verandertheorie: ' + (vt ? esc(t.verandertheorie) : toestand(t.verandertheorie)) + (t.horizon ? '. Horizon ' + esc(t.horizon) : '') + '</p>' +
        (vt ? '<p class="td-visie-tekst">' + esc(t.visie.tekst) + '</p><p class="td-small td-muted">' + bronTekst(t.visie.bron) + (t.visie.noot ? '. ' + esc(t.visie.noot) : '') + '</p>' + (t.waarom ? '<p class="td-small"><strong>Waarom:</strong></p>' + lijst(t.waarom) : '') : '') + doelen + '<h4>Maatschappelijke opgaven (Kompas)</h4>' + opgaven + elders, t.id === 'LV');
    }).join('') + (k.opgaven_noot ? '<p class="td-small td-muted">' + esc(k.opgaven_noot) + '</p>' : '');
    const paden = kblok('paden', '4a. Transitiepaden', tabel(['Pad', 'Kant', 'Onderdeel', 'Handelingsperspectief', 'Bron en noot'], k.paden.map(p => ['<span class="td-code">' + esc(p.id) + '</span> ' + esc(p.naam), esc(p.kant), esc(p.onderdeel), typeof p.handelingsperspectief === 'string' ? esc(p.handelingsperspectief) : toestand(p.handelingsperspectief), esc(p.bron || '') + (p.noot ? '<br><span class="td-small td-muted">' + esc(p.noot) + '</span>' : '')])) +
      '<h4>Criteria voor Jev</h4>' + tabel(['Criterium', 'Tekst'], Object.entries(k.paden_criteria || {}).map(([a, b]) => [esc(a), esc(b)])));
    const fasen = kblok('fasen', '4b. Fasen op de X-curve', '<p class="td-small"><strong>Opbouw:</strong> ' + k.fasen.opbouw.map(esc).join(' → ') + '<br><strong>Afbouw:</strong> ' + k.fasen.afbouw.map(esc).join(' → ') + '</p>' +
      tabel(['Fase', 'Sturing of koppeling'], Object.entries(k.fasen.sturing_per_fase || {}).map(([a, b]) => [esc(a), esc(b)]).concat(Object.entries(k.fasen.koppeling_voorstel || {}).map(([a, b]) => [esc(a) + ' <span class="td-badge td-badge-licht">voorstel</span>', esc(b)]))) +
      (k.fasen.proxies_signaalkaart ? '<p class="td-small td-muted">Proxies op de signaalkaart: ' + esc(k.fasen.proxies_signaalkaart) + '</p>' : ''));
    const sys = kblok('sys', '4c. Systeemfactoren en oorzaken', tabel(['Systeemfactor', 'Vragen'], k.systeemfactoren.map(x => ['<span class="td-code">' + esc(x.id) + '</span> ' + esc(x.naam), (x.vragen || []).map(esc).join(' ')])) +
      tabel(['Oorzaak', 'Systeemfactor'], (k.oorzaken || []).map(x => ['<span class="td-code">' + esc(x.id) + '</span> ' + esc(x.tekst), esc(x.systeemfactor)])));
    const pr = kblok('pr', '4d. Uitgangspunten', tabel(['Uitgangspunt', 'Groep', 'Bak', 'Kern', 'Vraag voor de duiding', 'Grens'], k.uitgangspunten.map(p => ['<span class="td-code">' + esc(p.id) + '</span> ' + esc(p.naam), esc(p.groep), bakTag(p.bak), esc(p.kern || ''), esc(p.vraag), esc(p.grens)])) +
      (k.uitgangspunten_gebruik ? '<p class="td-small td-muted">' + esc(k.uitgangspunten_gebruik) + '</p>' : ''));
    const ov = kblok('ov', '4e. Overheidstaken', tabel(['Taak', 'Lijst', 'Past bij', 'Noot'], k.overheidstaken.map(t => ['<span class="td-code">' + esc(t.id) + '</span> ' + esc(t.naam), esc(t.bron_lijst || ''), (t.past_bij || []).map(esc).join(', '), esc(t.noot || '')])) + (k.overheidstaken_noot ? '<p class="td-small td-muted">' + esc(k.overheidstaken_noot) + '</p>' : ''));
    const hp = kblok('hp', '4f. Handelingsperspectief', '<p class="td-small">' + esc(k.handelingsperspectief.voorwaarde || '') + '</p><div class="td-hp-rij">' + HP.map(c => '<div class="td-hp"><strong>' + esc(c.id + ' ' + c.naam) + '</strong><p class="td-small td-muted">Afgeleid uit: ' + esc(c.afgeleid_uit || '') + '</p>' + lijst(c.stuurt_op || [], x => esc(x.tekst) + (x.deelopgave ? ' <span class="td-code">' + esc(x.deelopgave) + '</span>' : '') + (x.uitgangspunt ? ' <span class="td-code">' + esc(x.uitgangspunt) + '</span>' : '')) + '</div>').join('') + '</div>' + (k.handelingsperspectief_noot ? '<p class="td-small td-muted">' + esc(k.handelingsperspectief_noot) + '</p>' : ''));
    const instr = kblok('instr', '4g. Instrumentsoorten, instrumentstatus, bijdrageschaal', '<div class="td-chips-rij">' + k.instrumentsoorten.map(i => '<span class="td-chip">' + esc(i.naam) + '</span>').join('') + '</div>' +
      '<p class="td-small"><strong>Instrumentstatus per ontwikkeling:</strong> ' + (k.instrumentstatus || []).map(w => esc(w.id)).join(', ') + '</p><p class="td-small"><strong>Bijdrageschaal per bak:</strong> ' + Object.entries(k.bijdrage_schaal || {}).map(([a, b]) => esc(a) + ' = ' + esc(b)).join('; ') + '</p>');
    const wv = kblok('wv', '4h. Witte vlekken in het RVO-portfolio en benodigde veranderingen', lijst(k.witte_vlekken || [], x => '<span class="td-code">' + esc(x.id) + '</span> ' + esc(x.tekst)) + lijst(k.benodigde_veranderingen_rvo || [], x => '<span class="td-code">' + esc(x.id) + '</span> ' + esc(x.tekst)));
    const rest = kblok('rest', '4i. Innovatietypen, toekomstbeelden, context en frames', '<p class="td-small"><strong>Innovatietypen:</strong> ' + (k.innovatietypen || []).map(x => esc(x.naam)).join(', ') + '</p>' +
      tabel(['Toekomstbeeld', 'Bron', 'Kern'], (k.toekomstbeelden || []).map(x => [esc(x.naam), esc(x.bron), esc(x.kern)])) + '<p class="td-small"><strong>Context:</strong> ' + (k.context || []).map(esc).join(', ') + '</p><p class="td-small"><strong>Frames die de bron niet kiest:</strong> ' + (k.frames_niet_kiezen || []).map(esc).join('; ') + '</p>');
    const knel = kblok('knel', '5. Knelpunt: soorten en regels', tabel(['Soort', 'Mechanisme op de signaalkaart', 'Bron'], k.knelpunt.soorten.map(x => ['<span class="td-code">' + esc(x.id) + '</span> ' + esc(x.naam), esc(Array.isArray(x.mechanisme) ? x.mechanisme.join(', ') : x.mechanisme), esc(x.bron || '')])) + lijst(k.knelpunt.regels) + '<p class="td-small td-muted">Knelpuntenkaart: ' + esc(k.knelpunt.knelpuntenkaart) + '</p>');
    const ond = kblok('ond', '6. Innovatie: de laagste as', '<p class="td-small">Typen: ' + (k.innovatietypen || []).map(x => esc(x.naam)).join(', ') + '. Startlijst: ' + esc(k.innovatie.startlijst) + '</p>' + lijst(k.innovatie.regels) +
      '<h4>Startlijst uit de lens ' + esc(lens.lens || '') + ' ' + esc(lens.versie || '') + '</h4>' + tabel(['Technologie', 'Kleur', 'Mechanismen', 'Mogelijke opgaven', 'Tegenvraag'], (lens.technologieen || []).map(t => ['<span class="td-code">' + esc(t.id) + '</span> ' + esc(t.naam), esc(t.kleur || ''), (t.bm || t.mechanismen || []).map(m => esc((lens.mechanismen || {})[m] || m)).join('; '), (t.opgaven || []).map(esc).join(', '), esc(t.tegenvraag || '')])) +
      tabel(['Innovatie', 'Type', 'Mogelijke opgaven'], (lens.innovaties || []).map(i => ['<span class="td-code">' + esc(i.id) + '</span> ' + esc(i.naam), esc(i.type || ''), (i.opgaven || []).map(esc).join(', ')])));
    const vraagRij = v => ['<span class="td-code">' + esc(v.id) + '</span> ' + esc(v.vraag), esc(v.type || ''), esc(v.opties_uit || (Array.isArray(v.opties) ? v.opties.join(', ') : v.opties ? Object.keys(v.opties).join(', ') : v.bron_veld || v.criteria || '')), esc(v.regel || v.per || v.noot || v.toestand_extra || '')];
    const toetsT = k.toets;
    const toets = kblok('toets', '7. Toets: welke vraag op welke laag', '<p class="td-small"><strong>Soort verandering (triage):</strong></p>' + lijst(k.toets.triage.soortvraag.opties, x => '<strong>' + esc(x.id) + '</strong> ' + esc(x.naam) + ': ' + esc(x.tekst)) +
      '<h4>Vingerafdruk</h4><p class="td-small td-muted">Toestand: ' + esc(toetsT.vingerafdruk.toestand) + '</p><p class="td-small"><strong>Aanroep 1:</strong> ' + esc(toetsT.vingerafdruk.aanroep_1) + '</p><p class="td-small"><strong>Aanroep 2:</strong> ' + esc(toetsT.vingerafdruk.aanroep_2) + '</p><p class="td-small"><strong>Op de ontwikkeling:</strong> ' + esc(toetsT.vingerafdruk.op_de_ontwikkeling || '') + '</p>' +
      '<p class="td-small">Niet in de vingerafdruk: ' + (toetsT.vingerafdruk.niet_in_vingerafdruk || []).map(esc).join(', ') + '</p>' +
      '<h4>Ontwikkeling</h4><p class="td-small td-muted">Toestand: ' + esc(toetsT.ontwikkeling.toestand) + '</p>' + tabel(['Vraag', 'Type', 'Opties uit', 'Regel'], toetsT.ontwikkeling.vragen.map(vraagRij)) + '<p class="td-small"><strong>Code:</strong></p>' + lijst(toetsT.ontwikkeling.code) +
      '<h4>Duiding</h4><p class="td-small td-muted">Toestand: ' + esc(toetsT.duiding.toestand) + '</p>' + tabel(['Vraag', 'Type', 'Opties uit', 'Regel'], toetsT.duiding.vragen.map(vraagRij)) + '<p class="td-small"><strong>Taalmodel:</strong> ' + esc(toetsT.duiding.taalmodel) + '<br><strong>Mens:</strong> ' + esc(toetsT.duiding.mens) + '</p>' +
      '<h4>Bord en briefing</h4><p class="td-small">' + esc(toetsT.bord_briefing.tellingen) + '</p><p class="td-small td-muted">' + esc(toetsT.bord_briefing.regel) + '</p>');
    const regels = kblok('regels', '8. Regels voor iedere aanroep', lijst(k.regels, r => '<span class="td-code">' + esc(r.id) + '</span> ' + esc(r.tekst)));
    const open = kblok('open', '9. Open punten voor de specialisten', Object.entries(k.open || {}).map(([wie, items]) => '<h4>' + esc(cap(wie)) + '</h4>' + lijst(items)).join(''));
    // De andere kaarten van de kaartenset: knelpuntenkaart, instrumentenkaart en het voorfilter.
    const lt = x => Array.isArray(x) ? x.join(', ') : x == null ? '' : typeof x === 'object' ? (x.waarde != null ? lt(x.waarde) : '') : String(x);
    const set = KAART.kaartenset || {paden: {}};
    const setRij = Object.entries(set.paden || {}).map(([naam, pad]) => '<li><strong>' + esc(cap(naam.replace('lens:', 'lens '))) + '</strong> <span class="td-code">' + esc(pad) + '</span></li>').join('');
    const kaartenset = kblok('set', '10. Kaartenset: alle kaarten op één plek', '<p class="td-small">De backend leest alle kaarten via <span class="td-code">kaarten/kaartenset.yaml</span> en <span class="td-code">load_kaartenset</span> in <span class="td-code">src/radar_app/kaartenset.py</span>. Die controleert ook de verwijzingen tussen de kaarten.</p><ul class="td-uitleg">' + setRij + '</ul>', true);
    const knelkaart = kblok('knelkaart', '11. Knelpuntenkaart (' + (KAART.knelpunten || []).length + ' knelpunten)', tabel(['Code', 'Knelpunt', 'Mechanisme', 'Fase', 'Systeemfactor'],
      (KAART.knelpunten || []).map(x => ['<span class="td-code">' + esc(x.id) + '</span>', esc(x.naam), esc(lt(x.mechanisme)), esc(lt(x.getroffen_fase)), esc((x.transitie || []).filter(c => /^(SYS|PR)-/.test(c)).join(', '))])));
    const idx = KAART.instrumentindex || {instrumenten: [], regels: []};
    const instrkaart = kblok('instrkaart', '12. Instrumentenkaart (' + (KAART.instrumenten || []).length + ' instrumenten) en voorfilter', tabel(['ID', 'Naam', 'Soort', 'Fase', 'Activiteit', 'Status'],
      (KAART.instrumenten || []).map(i => ['<span class="td-code">' + esc(i.id) + '</span>', esc(i.naam), esc(lt(i.soort)), esc(lt(i.fase)), esc(lt(i.activiteit)), esc(lt(i.status))])) +
      '<h4>Voorfilter <span class="td-code">' + esc((set.paden || {}).instrumentindex || 'instrumentindex') + '</span> ' + nepTag + '</h4>' + tabel(['Instrument', 'Instrumentsoort', 'Fase', 'Technologie', 'Opgaven'],
      idx.instrumenten.map(i => [esc(i.kort), esc(INSTR_IS[i.soort] || i.soort), esc(lt(i.fase)), esc(lt(i.technologie)), esc(lt(i.opgaven))])) + lijst(idx.regels));
    return kop + kaartenset + lagen + begrippen + bakken + transities + paden + fasen + sys + pr + ov + hp + instr + wv + rest + knel + ond + toets + regels + open + knelkaart + instrkaart;
  };

  // ------------------------------------------------------------------ opbouw en bediening
  const render = root => {
    const tabs = [['overzicht', 'Overzicht'], ['jev', 'Zo deelt Jev in'], ['kaart', 'Kaarten'], ['idee', 'Het idee']];
    root.innerHTML = '<div class="td-tabs" role="tablist">' + tabs.map(([id, l]) => '<button type="button" role="tab" data-tab="' + id + '" aria-selected="' + (state.tab === id) + '">' + l + '</button>').join('') + '</div>' +
      '<div class="td-inhoud">' + (state.fout ? '<p class="td-muted">' + esc(state.fout) + '</p>' : state.laden ? '<div class="td-laden"><span class="td-spinner" aria-hidden="true"></span> Signalen en ontwikkelingen laden uit de radar…</div>' : state.tab === 'idee' ? idee() + stappenBlok() + echtBlok() : state.tab === 'jev' ? jevTab() : state.tab === 'kaart' ? kaartTab() : overzicht()) + '</div>';
    if (!state.laden && !state.fout) markeer(root);
  };
  const kiesSel = (root, sel) => {
    state.sel = sel;
    if (state.tab !== 'overzicht') { state.tab = 'overzicht'; if (sel.soort === 'ont') { const o = ontVan(sel.id); state.t = 'LV'; state.open = o.opgave; } render(root); return; }
    if (!root.querySelector('.td-paneel')) { render(root); return; }
    const p = root.querySelector('.td-paneel');
    if (p) { p.innerHTML = paneel(); p.scrollTop = 0; }
    root.querySelectorAll('.td-dot[data-sig]').forEach(d => d.classList.toggle('td-sel', sel.soort === 'sig' && +d.dataset.sig === sel.i));
    root.querySelectorAll('.td-ont[data-ont]').forEach(d => d.classList.toggle('td-gekozen', sel.soort === 'ont' && d.dataset.ont === sel.id));
    markeer(root);
    if (p && window.matchMedia('(max-width: 1000px)').matches) p.scrollIntoView({behavior: 'smooth', block: 'start'});
  };
  const mount = async root => {
    if (!document.getElementById('td-style')) { const st = document.createElement('style'); st.id = 'td-style'; st.textContent = CSS; document.head.appendChild(st); }
    if (!document.getElementById('td-font')) { const l = document.createElement('link'); l.id = 'td-font'; l.rel = 'stylesheet'; l.href = 'https://fonts.googleapis.com/css2?family=Instrument+Sans:ital,wght@0,400..700;1,400..700&display=swap'; document.head.appendChild(l); }
    root.classList.add('td-root');
    render(root);
    const handel = el => {
      if (state.laden || state.fout) return;
      if (el.dataset.tab) { state.tab = el.dataset.tab; render(root); root.scrollIntoView({behavior: 'smooth', block: 'start'}); return; }
      if (el.dataset.t) { state.t = el.dataset.t; state.deel = null; const opg = OPGAVEN.filter(o => o.t === state.t); state.open = (opg.find(o => opgStand(o).eigen.length) || opg[0]).id; render(root); return; }
      if (el.dataset.open) { state.open = el.dataset.open; state.deel = null; const o = opgaveDetailEerste(); if (o) state.sel = {soort: 'ont', id: o}; render(root); root.querySelector('.td-opgdetail')?.scrollIntoView({behavior: 'smooth', block: 'start'}); return; }
      if (el.dataset.jev !== undefined) { state.jev = +el.dataset.jev; render(root); root.querySelector('#td-jev-detail')?.scrollIntoView({behavior: 'smooth', block: 'start'}); return; }
      if (el.dataset.deel) { state.deel = state.deel === el.dataset.deel ? null : el.dataset.deel; state.open = el.dataset.deelOpgave; const o = deelStand(deelVan(el.dataset.deel)).eigen[0]; if (o) state.sel = {soort: 'ont', id: o.id}; render(root); root.querySelector('.td-deelblok[open]')?.scrollIntoView({behavior: 'smooth', block: 'start'}); return; }
      if (el.dataset.knelKoppel) { const o = ontVan(el.dataset.knelKoppel); const id = state.knelKeuze[o.id] || root.querySelector('[data-knel-kies="' + o.id + '"]')?.value; if (id) { state.knelpunten[o.bid] = {id, door: 'specialist (demo)', datum: new Date().toISOString().slice(0, 10)}; bouw(); render(root); } return; }
      if (el.dataset.knelLos) { const o = ontVan(el.dataset.knelLos); delete state.knelpunten[o.bid]; bouw(); render(root); return; }
      if (el.dataset.sig !== undefined) { kiesSel(root, {soort: 'sig', i: +el.dataset.sig}); return; }
      if (el.dataset.ev) { kiesSel(root, {soort: 'ev', id: el.dataset.ev}); return; }
      if (el.dataset.lens) {
        const l = el.dataset.lens;
        if (!state.lenzen.has(l)) state.lenzen.add(l); else if (state.lenzen.size > 1) state.lenzen.delete(l);
        bouw(); render(root); return;
      }
      if (el.dataset.ont) kiesSel(root, {soort: 'ont', id: el.dataset.ont});
    };
    const SEL = '[data-tab], [data-t], [data-open], [data-jev], [data-sig], [data-ont], [data-ev], [data-lens], [data-knel-koppel], [data-knel-los], [data-deel]';
    root.addEventListener('click', event => { const el = event.target.closest(SEL); if (el && root.contains(el) && !event.target.closest('summary')) handel(el); });
    root.addEventListener('keydown', event => {
      const el = event.target.closest('[role="button"]');
      if (!el || event.target !== el || el.tagName === 'BUTTON' || !(event.key === 'Enter' || event.key === ' ')) return;
      event.preventDefault(); handel(el);
    });
    root.addEventListener('change', event => {
      if (event.target.matches('[data-periode]')) { state.periode = event.target.value; bouw(); render(root); }
      if (event.target.matches('[data-stroom-alle]')) { state.stroomAlle = event.target.checked; render(root); }
      if (event.target.matches('.td-jev-opg')) { state.jevOpgave = event.target.value; render(root); }
      if (event.target.matches('[data-knel-kies]')) state.knelKeuze[event.target.dataset.knelKies] = event.target.value;
    });
    root.addEventListener('toggle', event => { const k = event.target.dataset?.klap; if (k) state.klap[k] = event.target.open; }, true);
    let wacht = null;
    root.addEventListener('input', event => {
      if (!event.target.matches('.td-zoek')) return;
      state.zoek = event.target.value; clearTimeout(wacht);
      wacht = setTimeout(() => { const pos = event.target.selectionStart; render(root); const z = root.querySelector('.td-zoek'); if (z) { z.focus(); z.setSelectionRange(pos, pos); } }, 250);
    });
    const kaartFout = await laadKaart();
    if (kaartFout) { state.fout = 'De transitiekaart is niet geladen (' + kaartFout + '). Ververs de pagina of probeer het later opnieuw.'; state.laden = false; render(root); return; }
    RUW = await laad();
    try { bouw(); } catch (error) {
      console.error(error);
      RUW = voorbeeld('De live-indeling gaf een fout (' + error.message + '). Dit zijn de 20 voorbeeldsignalen.'); bouw();
    }
    state.laden = false; render(root);
  };
  window.transitieDemoRoute = () => {
    const root = document.getElementById('transitie-demo-root');
    if (root && !root.dataset.mounted) { root.dataset.mounted = '1'; mount(root); }
  };
  // Losse pagina: <div id="transitie-demo-root" data-standalone> opent met "Het idee" en gebruikt de voorbeeldsignalen.
  const zelfstandig = () => {
    const root = document.getElementById('transitie-demo-root');
    if (root && root.hasAttribute('data-standalone') && !root.dataset.mounted) { state.standalone = true; state.tab = 'idee'; root.dataset.mounted = '1'; mount(root); }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', zelfstandig, {once: true}); else zelfstandig();
})();
