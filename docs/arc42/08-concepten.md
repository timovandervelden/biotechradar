# 8. Concepten

Onderwerpen die door alle bouwstenen heen lopen. Het grootste is de AI: welke modellen, waarom zo, en hoe je het beslismodel vervangt.

## A. AI in de radar

### 1. Drie rollen, één regel

| Rol | Wat | Waar |
| --- | --- | --- |
| **Taalmodel** (open-weights, via OpenRouter/DeepInfra) | Leest en schrijft: signaalkaart uit een artikel, beschrijving, duiding, summary. Iedere zin met een verwijzing | `taalmodel.py`, `signal_extraction*`, `ontwikkelingen/duiding_tekst.py`, `briefing_lab.py` |
| **Beslisser** (nu Jev, TypeSafe) | Beantwoordt gesloten vragen uit de kaarten: per vraag een **kans**, geen tekst | `jev_client.py`, `ontwikkelingen/jev.py`, `signal_triage.py`, `*_jev.py` |
| **Code** | Beslist met regels en drempels op die kansen | `triage_regel.py`, drempels in de `*_jev.py`-modules en `kaarten/ontwikkelkaart.yaml` |
| **Mens** | Heeft het laatste woord. Een menselijk oordeel krijgt een versie en wordt niet overschreven | herkomst `mens`/`jev` in de opslag |

**De regel:** de kaart stelt de vraag, de AI geeft een kans, de code beslist, de mens oordeelt. Inhoud (vragen, opties, criteria) staat alleen in `kaarten/`. De code bevat alleen regels en drempels.

### 2. Het contract van de beslisser

Alle beslisvragen gaan over één vorm:

```text
in:  { model, state: {signaal of ontwikkeling}, questions: { vraag-id: vraag } }
     vraag = noul   (ja/nee, criteria.true / criteria.false)
           | choice (opties met tekst)
uit: { answers: { vraag-id: { probabilities: {optie: kans} } }, usage }
```

- Vragen zijn onafhankelijk; ze zien elkaars antwoord niet. De code combineert.
- Alle kansen worden bewaard, ook die onder de drempel.
- Een nieuwe drempel of regel herberekent de uitkomst uit de bewaarde kansen, zonder nieuwe aanroep (`signal_triage.py`, "herberekend zonder aanroep").
- Aanroeppunten: triage (2 aanroepen per signaal), plaatsing en bestaande ontwikkeling, opgaven, bakscore, beleid, briefingvragen, beleidsindeling, beleid in de periode, scope (schaduw).

### 3. Waarom kansen: meerdere views op dezelfde signalen

**De gedachte.** Omdat de beslisser per criterium een kans geeft en de code die kansen bewaart, kun je dezelfde signalen langs verschillende lijnen bekijken: per opgave, per deelopgave, per technologie, per fase, per beleidspunt. Een view is dan een filter of drempel op bewaarde kansen, geen nieuwe AI-stap. Een nieuw criterium is een uitbreiding van de kaart, geen nieuwe code.

**Getoetst tegen de code: dit klopt.**
- Een signaal kan meerdere opgaven raken: alle opgaven boven de drempel tellen, sterkste eerst (`triage_regel.decide`).
- Vragen, opties en criteria komen uit de kaart (`toets.*` in `transitiekaart.yaml`, `scopevragen.yaml`). Een nieuwe deelopgave of een nieuw beleidspunt vraagt geen codewijziging.
- Een extra vraag maakt de andere vragen niet slechter, want ze zijn onafhankelijk. Bij Jev kost een extra ja/nee-vraag enkele tientallen tokens.
- De schermen Signalen, Ontwikkelingen, Transitieradar, Onder de radar, Beleid en Summary lezen dezelfde opgeslagen uitkomsten.

**Getoetst tegen de code: dit klopt (nog) niet.** Er zit wel een trechter in, op vijf plekken:

| # | Trechter | Code | Gevolg |
| --- | --- | --- | --- |
| 1 | Inname-scope op trefwoorden, gericht op biotech | `source_scope_regel.py` | Wat hier uitvalt, krijgt nooit een vraag |
| 2 | Aan de poort alleen de 6 LV-opgaven; deelopgaven alleen onder de opgaven die aanhaken (plus VT-KLIMAAT) | `signal_triage.py`, `triage_regel.kandidaat_deelopgaven` | Geen signaal valt hierdoor weg, maar een verband met een opgave onder de drempel krijgt geen deelopgave. KE- en EC-opgaven zonder deelopgave komen niet in beeld |
| 3 | Plaatsing kiest **één** ontwikkeling per signaal (Choice) | `plaatsing_jev.py` | Een signaal hoort niet bij twee ontwikkelingen |
| 4 | De kern van een ontwikkeling is één deelopgave | `ontwikkelingen/kern.py` | Bewust: label = meerdere, kern = één |
| 5 | Opgaventoets alleen voor deelopgaven die de triage bij minstens 2 signalen vond | `opgaven_jev.py` `MIN_SIGNALEN` | Stapelt op trechter 2: een deelopgave die de triage niet vroeg, wordt nooit kandidaat |

En drie grenzen:
- **Signalen hebben geen domein.** Er is één domein (`kaarten/domeinen/biotech/`). Een tweede domein vraagt eerst een domein per signaal en een scope per domein.
- **Een nieuw criterium vraagt alle signalen opnieuw.** De kaartversie zit in de catalogusversie; herberekenen zonder aanroep kan alleen als de vragen gelijk blijven. De kosten groeien met *signalen × vragen*.
- **De kansen zijn niet gemeten.** Een view op een drempel is zo goed als de kansen eronder.

**Conclusie.** De schaal zit in de **architectuur**, niet in Jev: kaart → kans per criterium → bewaren → views met regels. Iedere beslisser die een bruikbare kans per criterium geeft, levert hetzelfde. Om de trechter echt weg te halen: "vraag breed, beslis per view".
- Stel de deelopgavevragen voor ieder signaal dat aanhaakt, over alle opgaven, niet alleen onder de opgaven boven de drempel (trechter 2). Kosten: hoogstens 15 ja/nee-vragen per signaal.
- Geef KE- en EC-opgaven deelopgaven in de transitiekaart, of vraag ze aan de poort, als de radar over transities heen moet kijken.
- Maak plaatsing een kans per kandidaat-ontwikkeling (ja/nee per kandidaat) in plaats van één keuze (trechter 3).
- Maak scope per domein een set vragen uit de domeinkaart, naast de trefwoorden (trechter 1).
- Laat trechter 4 staan: één kern per ontwikkeling is een inhoudelijke keuze.

### 4. Jev of een gewoon taalmodel

| | Jev (TypeSafe, Decisions API) | Taalmodel (open-weights) |
| --- | --- | --- |
| Uitvoer | Kans per optie, door het model gegeven | Tekst; een label is af te dwingen met een JSON-schema |
| Kans | Ja, bedoeld als kans | Alleen via logprobs, en vaak bijna 0 of 1 → **kalibratie nodig** |
| Onafhankelijke vragen | Ingebouwd | Alleen als je één vraag per aanroep stelt |
| Kosten per vraag | Zeer laag (~$0,04 per miljoen invoertokens) | Hoger; met prefix-cache op de `state` beperkt |
| Herhaalbaarheid | Vast model (`jev-1.13`) | Model en provider vastzetten; temperatuur 0 is niet bit-gelijk |
| Leverancier | Eén, alpha-API, niet EU, niet open-weights | Keuze uit meerdere; EU-hosting en de RVO-sandbox op Azure mogelijk |
| Redeneren | Nee; zwak bij vragen met meerdere stappen | Kan, maar redeneren vóór het label maakt de kans onbruikbaar |
| Gemeten | Nee | Nee |

**RAG is geen vervanging.** De code kiest de context al vast: per vraag gaan precies de criteria uit de kaart mee. RAG maakt die keuze onzeker en geeft geen kans. Wel nuttig: vergelijkbare signalen met een **menselijk** label als voorbeeld meegeven (few-shot).

**Wat er zonder beslisser stopt:** triage, opgaven, bakscore, beleidstoets en de briefingvragen geven een fout; daardoor stopt de duiding. Plaatsing valt terug op de taalmodelroute (`plaatsing._kies_taalmodel`). Inname, signaalkaart en geheugen blijven werken.

### 5. Migratiepad naar een taalmodel

Het contract uit §2 blijft gelijk. Alleen de implementatie achter het contract wisselt.

1. **Labelset en meetproef.** Blind menselijke labels per vraagsoort (triage, technologie en fase, plaatsing, beleid). Set A om af te stellen, set B om te meten. Begin vanaf `evaluate_trial` in `signal_triage.py` en maak die algemeen.
2. **Contract benoemen.** Een `Beslisser`-protocol (`frozen` → `answers` + `usage`); `jev_client.py` wordt één implementatie. Kosten en reservering per beslisser, niet meer uit `signal_triage.py`.
3. **Taalmodel-beslisser.** Per vraag één aanroep; gedwongen uitvoer van één label; kans = genormaliseerde logprob van de labels; de `state` als gedeeld voorvoegsel. Geen redenering in deze aanroep. Eis aan de provider: logprobs en gedwongen uitvoer.
4. **Schaduw.** Draai naast Jev en bewaar beide kansen, zoals de scopetoets nu in schaduw draait.
5. **Kalibratie en drempels.** Per vraagsoort een kalibratie (Platt of isotonisch) met versie. Alle drempels naar de kaart, met een versie per beslismodel. Nu staan ze verspreid: `triage_regel.DEFAULT_THRESHOLDS`, `plaatsing_jev.THRESHOLDS`, `DREMPEL`/`MIN_KANS` in `opgaven_jev`, `beleid_jev`, `bestaand_jev`, `fase_voorstel`, en `ontwikkelkaart.yaml` (`jev`, `beleid`).
6. **Wisselen per stap**, triage eerst, als de lat uit de meetproef gehaald is. Daarna alle signalen opnieuw triëren; meng geen kansen van twee modellen in één telling (`fase_voorstel.py`).
7. **Naam.** "Jev" wordt "AI-oordeel" in scherm, kaarten en herkomst (`herkomst IN ('jev','mens')` via een eigen migratie).

**Bij veel criteria of domeinen:** de kosten van een taalmodel groeien met *signalen × vragen*. Voor vaste vragen met veel volume (scope, opgaven, deelopgaven) schaalt een kleine classifier op embeddings beter: gekalibreerd, goedkoop en herhaalbaar. Die vraagt wel labels, dus stap 1 is ook daarvoor de basis.

### 6. Wat niet verandert

- De kaarten en de vragen (`toets.*`).
- De beslisregels in code en het bewaren van alle kansen.
- Herberekenen zonder aanroep.
- Mens gaat voor; iedere AI-uitkomst is een hypothese met een versie.
- Iedere aanroep wordt met invoer, antwoord, model en kosten vastgelegd.

## B. Versies van menselijke besluiten

- Een besluit van een mens is een rij die alleen wordt toegevoegd: `(onderwerp, versienummer)` is uniek.
- Lezen is: de hoogste versie per onderwerp. Een leeg oordeel betekent "ingetrokken".
- Alleen herkomst `mens` telt als bevestigd. Een AI-stap schrijft nooit over een versie van een mens heen.
- Review van een signaalkaart werkt met een verwacht versienummer; twee open formulieren geven een conflict (409).

## C. Herkomst en passages

- Een artikel wordt gesplitst in genummerde passages. Ieder feit op de kaart verwijst naar een passage.
- De code controleert dat de passage letterlijk in de tekst staat. Lukt dat niet, dan wordt het veld `UNKNOWN` met een reden.
- Teksten over een ontwikkeling en de Summary verwijzen per zin naar een signaal of bronfragment.

## D. Vastleggen en hergebruiken

- Per modelstap is er een run-tabel met de bevroren invoer, het ruwe antwoord, de status en de kosten.
- De invoer heeft een vingerafdruk. Een identieke invoer hergebruikt het eerdere antwoord.
- Een kaartwijziging verandert de vingerafdruk en kan dus opnieuw rekenen uitlokken.

## E. Budget

- Eén gedeeld register. Iedere modelstap reserveert vooraf en rekent achteraf af.
- De openbare pagina heeft een eigen, lager plafond.
- Bekende gaten: sectie 11, bevinding 12.

## F. Achtergrondtaken

- Lang werk loopt als taak in een thread van het webproces, met een rij in `background_jobs` en een hartslag.
- Eén actieve taak per soort. Na een herstart is een lopende taak verloren; zij wordt niet hervat.

## G. Fouten

- De HTTP-laag vertaalt fouten naar vaste codes: 409 bij conflict of bezig, 400 bij ongeldige invoer, 503 bij een fout in een stap of de opslag, 502 bij een onzekere uitkomst van een provider.
- Het beslismodel wordt na een 429 herhaald. Een geweigerde aanroep kost geen budget.

## H. Tests

- Unittests met een echte PostgreSQL (`scripts/run_unit_tests.sh`). Modellen zijn nagemaakt; er gaat niets naar een provider.
- Schermtests in een browser (`tests/e2e/`).
- Tests op de bouw zelf: lagen, bestandsgrootte, routes en schermen, domeingrens.
