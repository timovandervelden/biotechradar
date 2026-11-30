# Jev meten: testplan

Doel: het risico "Jev is niet gemeten" oplossen. Je legt per test jouw oordeel naast dat van Jev, op een kleine set. Dit is een voorstel. Er is nog niets gebouwd.

---

## 1. Kort

- **Begin met de triage.** Dat is de poort: wat de triage laat vallen, ziet niemand meer. En het kost bijna niets: kaarten met een actuele triage-run worden hergebruikt; een kaart zonder run kost ca. $0,0002.
- **De triageproef bestaat al.** Beheer → "Jev-proef: kaarten blind labelen en vergelijken". De code maakt een gespreide set, jij labelt blind, daarna toont de pagina overeenstemming, gemiste relevante kaarten, precisie en dekking per deelopgave, en een drempelvoorstel (`signal_triage.py`, `propose_trial_cards` en `evaluate_trial`).
- **Advies:** meerdere korte testen, elk met 20 tot 30 signalen. Dat geeft per stap een richting. Een harde uitspraak vraagt meer, en een tweede beoordelaar.
- **Voor de andere stappen** (fase, technologie, plaatsing, steuncontrole, beleid) bestaat nog geen proef. Die komen in een losse pagina buiten de radar.

---

## 2. De testen, op volgorde

| # | Test | Wat jij doet (blind) | Wat we meten | Set | Nieuwe Jev-kosten |
| --- | --- | --- | --- | --- | --- |
| **1** | **Triage: haakt het aan?** | Per kaart: haakt aan, geen aansluiting of onvoldoende informatie. Bij "haakt aan": welke deelopgaven. | Overeenstemming. **Relevant gemist door Jev** (het belangrijkst). Onterecht doorgelaten. Welke van de 5 beslisvragen faalt. Precisie en dekking van de deelopgaven. | 30 kaarten, gespreid (ca. 10 per uitkomst van Jev) | Bijna geen: bestaande runs hergebruikt |
| **2** | **Technologie en fase** | Per kaart: welke technologie (uit de lens) en welke fase. | Zelfde keuze? Bij verschil: buurfase of ver ernaast? | 20 kaarten die aanhaken | Bijna geen: Jev kiest dit al in de triage |
| **3** | **Plaatsing: hoort dit signaal bij deze ontwikkeling?** | Per paar signaal-ontwikkeling: ja, nee of een andere ontwikkeling. | Overeenstemming. Signalen die onterecht bij een ontwikkeling hangen. | 20 paren | Klein (ca. 20 aanroepen) |
| **4** | **Steuncontrole: draagt de passage de zin?** | Per zin uit een duiding of briefing: steunt de passage dit? Ja, deels of nee. | Zinnen die Jev goedkeurt maar jij niet. Dit raakt direct aan "geen verzinsels". | 20 zinnen | Klein |
| **5** | **Beleidstoets** | Per paar ontwikkeling-kernpunt: in lijn, spanning of niets. | Overeenstemming boven de drempel van 0,70. Klopt die drempel? | 15 paren | Klein |
| 0 | *Stabiliteit (optioneel, vooraf)* | Niets. | Zelfde kaart twee keer: zelfde antwoord en bijna dezelfde kans? | 10 kaarten | Ca. $0,002 |

**Waarom deze volgorde**
- Test 1 en 2 kosten bijna niets en raken alles wat daarna komt.
- Test 3 bepaalt of ontwikkelingen kloppen.
- Test 4 is het sterkste argument naar gebruikers ("de AI controleert zichzelf en dat klopt").
- Test 5 is het nieuwste en het minst gebruikt.

---

## 3. Hoe groot moet een set zijn?

| Set | Wat je ermee kunt zeggen |
| --- | --- |
| 20 | Een richting. De onzekerheid is groot: 80% overeenstemming kan in werkelijkheid ergens tussen ca. 60% en 95% liggen. |
| 30 | Bruikbaar om een zwakke vraag of een slechte drempel te vinden. |
| 50 of meer | Nodig voor een cijfer dat je naar buiten brengt. |

- **Advies:** test 1 met 30 kaarten, de andere met 20. Is een test duidelijk slecht, dan los je dat eerst op. Is hij duidelijk goed, dan breid je later uit.
- **Twee sets bij drempels:** stel de drempels af op set A en meet één keer op een nieuwe set B. Anders meet je jezelf (dat staat ook in `evaluate_trial`).
- **Tweede beoordelaar:** laat een opgavespecialist 10 kaarten van test 1 ook labelen. Als jullie het onderling maar in 70% eens zijn, kan Jev niet beter worden dan dat.

---

## 4. Wat "goed genoeg" is (eigen voorstel)

| Test | Voorstel |
| --- | --- |
| 1 Triage | Hoogstens 1 op de 10 relevante kaarten gemist. Overeenstemming ≥ 75%. |
| 2 Technologie | ≥ 80% dezelfde technologie. Fase: ≥ 70% gelijk of buurfase. |
| 3 Plaatsing | Hoogstens 1 op de 10 signalen onterecht geplaatst. |
| 4 Steuncontrole | Geen enkele zin die Jev goedkeurt en jij duidelijk afwijst. |
| 5 Beleid | ≥ 75% overeenstemming boven de drempel. |

Kies je eigen lat vóór je begint, en niet erna.

---

## 5. Losse pagina: de workflow

Een pagina op de radarserver met een eigen adres (bijvoorbeeld `/jev-proef`), **niet** in het menu. Zij gebruikt dezelfde database, zodat jouw labels bewaard blijven als menselijke review, met versie. Dat moet op de server zelf, omdat de Jev-sleutel alleen op de VPS staat.

**Stappen op de pagina**
1. **Kies een test** (1 tot 5). De pagina toont wat er gemeten wordt en wat het kost.
2. **Kies de set.** De code stelt een gespreide set voor (bron, soort, kwartaal, uitkomst van Jev). Jij kunt kaarten wisselen.
3. **Label blind.** Per item: de kaart met passages, jouw keuze en een korte reden. Jev blijft verborgen.
4. **Onthul.** Pas als alles gelabeld is: Jev naast jou, met de kans.
5. **Uitslag.** Overeenstemming, gemist, onterecht, per vraag waar het misgaat, en of de hogere kansen vaker kloppen.
6. **Bewaar en exporteer.** Uitslag als MD-bestand, met de versie van de kaart, het model en de procedure.

**Wat ervoor nodig is**

| Onderdeel | Stand |
| --- | --- |
| Test 1: set, labels, vergelijking, drempelvoorstel | **Bestaat** (API's `/api/research/signal-triage/trials`, `.../labels`, `.../evaluation`). Alleen een eigen pagina en export. |
| Test 2: technologie en fase blind labelen | Jev-antwoord bestaat al in de triage-run. Nog nodig: labelveld en vergelijking. |
| Test 3, 4, 5 | Nog nodig: een proeftabel per test (zelfde vorm als `signal_triage_trials`), Jev-aanroep voor de set, vergelijking. |
| Pagina zelf | Nieuw: één HTML- en JS-bestand en één route. Klein. |
| Export naar MD | Nieuw. |

**Volgorde van bouwen:** eerst de pagina met test 1 en 2 (hergebruik, bijna geen Jev-kosten). Daarna, per test, één kleine PR.

---

## 6. Wat je vandaag al kunt doen

1. Beheer → "Jev-proef: kaarten blind labelen en vergelijken".
2. Kies "afgelopen 12 maanden" en 40 kaarten (30 bestaat niet in de lijst; 20 kan ook).
3. Label blind, met reden.
4. Klik "Laat Jev deze kaarten checken". Een actuele run wordt hergebruikt; anders volgt één Jev-aanroep per kaart.
5. Bekijk de tegels en de lijst met verschillen.
