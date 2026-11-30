# Besluiten (ADR)

Ieder bestand legt één besluit vast: wat, welke alternatieven er waren, waarom, en wat het betekent. De besluiten zijn op 24 november 2026 vastgelegd. Ze zijn ouder; de onderbouwing staat verspreid in `docs/research/`.

| # | Besluit |
| --- | --- |
| [0001](0001-postgresql-en-versies.md) | PostgreSQL als enige opslag; menselijke review als versie |
| [0002](0002-eigen-http-server.md) | Eigen kleine HTTP-server zonder framework |
| [0003](0003-inhoud-in-kaarten.md) | Inhoud in kaarten; code leest alleen |
| [0004](0004-rolverdeling-ai.md) | Rolverdeling tussen Jev, code, taalmodel en mens |
| [0005](0005-scope-zonder-ai.md) | Scope met trefwoordregels, zonder AI in de inname |
| [0006](0006-lagen.md) | Lagen met één richting, bewaakt door een test |
| [0007](0007-uitrol-via-timer.md) | Uitrol: een merge op `main` staat live via een timer |

Een nieuw besluit krijgt het volgende nummer. Een besluit dat vervalt, blijft staan met status "Vervangen door 00NN".
