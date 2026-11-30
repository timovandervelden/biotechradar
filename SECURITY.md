# Beveiliging

## Status

Dit is een prototype. Het is niet beoordeeld tegen de BIO en niet getest door een externe partij. Gebruik het niet met vertrouwelijke gegevens.

## Een kwetsbaarheid melden

- Meld een kwetsbaarheid niet in een openbaar issue.
- Contact: nog niet benoemd. RVO wijst na de overdracht een contact aan.
- Vermeld: wat je vond, hoe je het herhaalt, en de commit.
- Voor systemen van de Rijksoverheid geldt daarnaast de melding via het NCSC (Coordinated Vulnerability Disclosure).

## Bekende beperkingen

| Onderwerp | Stand | Waar |
| --- | --- | --- |
| Login en rollen | Ontbreekt. Wie de link heeft, kan lezen en besluiten vastleggen. Een besluit heeft geen naam van een persoon. | `public_gateway.py` |
| Uitrol | Een merge staat binnen een minuut live. De uitrol draait twee testbestanden, niet de hele suite. | `scripts/deploy_main.sh` |
| Database | Het hele schema wordt bij iedere start uitgevoerd. Er zijn geen migraties. | `storage.py`, `schema.sql` |
| Geheimen | Alleen via omgevingsvariabelen. Geen geheimen in de code (gecontroleerd met gitleaks op `[datum]`). | `.env.example` |
| Externe diensten | Artikeltekst gaat naar een taalmodel via OpenRouter en naar Jev. Geen persoonsgegevens in de opzet, wel namen van personen in nieuwsartikelen. | `docs/arc42/08-concepten.md` |
| Invoer van buiten | Tekst van artikelen komt in een prompt. Het antwoord wordt met een schema gecontroleerd. Er is geen aparte test op promptinjectie. | `signal_extraction.py` |
| Afhankelijkheden | Vier pakketten, vast op versie. Geen automatische controle op kwetsbaarheden. | `requirements-new-pipeline.txt` |

De volledige lijst met risico's staat in `docs/arc42/11-risicos-en-schuld.md`.
