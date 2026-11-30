# 0007 Uitrol: een merge op `main` staat live via een timer

- **Status:** Aanvaard voor het prototype. Herzien bij productie.
- **Besluit:** Een timer op de VPS haalt `main` iedere minuut op en draait `scripts/deploy_main.sh`. Het script herstart de dienst, doet een healthcheck en zet bij een fout de vorige versie terug.
- **Alternatieven:** uitrol via GitHub Actions; met de hand uitrollen.
- **Waarom:** het Actions-tegoed is beperkt en de beheerder heeft weinig tijd. Zo is een merge zonder extra stap live.
- **Gevolgen:**
  - Merge is uitrol. Een PR moet vóór de merge lokaal getest zijn.
  - Het script draait nu maar twee testbestanden. Unittests vóór de herstart staan open.
  - Schema- en datamigraties vallen hier niet onder.
  - Voor de RVO-omgeving: een pijplijn met tests, een migratiestap en een container.
