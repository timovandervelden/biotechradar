# 3. Context

```
  RSS-feeds ─────┐                                   ┌──── Specialist (browser)
  Europe PMC ────┤                                   │
  Tweede Kamer ──┼──►  ┌────────────────────────┐ ◄──┼──── Opgavemanager (Summary, PDF)
                 │     │         Radar          │    │
  Jina Reader ◄──┘     │ Python + PostgreSQL    │    └──── Openbare pagina (Cloudflare)
  (volledige tekst)    └───────────┬────────────┘
                                   │
                    ┌──────────────┴──────────────┐
                    ▼                             ▼
            Taalmodel (OpenRouter)        Beslismodel (Jev)
```

| Koppeling | Richting | Wat gaat erheen | Wat komt terug | Zonder deze koppeling |
| --- | --- | --- | --- | --- |
| RSS-feeds, Europe PMC, Tweede Kamer | In | Een verzoek | Titel, samenvatting, link, soms een document | Geen nieuwe signalen |
| Jina Reader | Uit en in | De URL van een artikel | De volledige tekst | Alleen de samenvatting uit de feed; meer artikelen zonder genoeg tekst |
| Taalmodel via OpenRouter | Uit en in | Artikeltekst of blokken over een ontwikkeling, met een schema | Signaalkaart, samenvatting, beschrijving, duiding, Summary | Geen nieuwe kaarten en teksten; bestaande blijven leesbaar |
| Beslismodel Jev via OpenRouter | Uit en in | Een toestand (signaal of ontwikkeling) en gesloten vragen | Een kans per antwoord | Geen triage, opgaven, beleidstoets; plaatsing valt terug op het taalmodel |
| Browser van de specialist | In | Besluiten: akkoord, verplaatsen, weghalen, oordeel | Schermen | - |
| Openbare pagina (Cloudflare Pages) | In | Verzoeken via een tweede, beperkte poort met een handtekening | Een deel van de schermen | De radar is alleen binnen het eigen netwerk bereikbaar |

Er is geen koppeling met systemen van RVO. Er is geen login: de toegang is het netwerk of de link.
