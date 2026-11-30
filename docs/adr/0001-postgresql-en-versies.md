# 0001 PostgreSQL als enige opslag; menselijke review als versie

- **Status:** Aanvaard.
- **Besluit:** Alle gegevens staan in één PostgreSQL 16-database (`src/radar_app/schema.sql`). Een menselijk oordeel of een correctie is een nieuwe versie. Niets wordt overschreven. Eén plek leidt de geldende stand af.
- **Alternatieven:** bestanden (JSON) per run; een documentdatabase; overschrijven met een auditlog ernaast.
- **Waarom:** specialisten moeten kunnen zien wie wat besloot en op welke bron. Een versie per besluit maakt dat controleerbaar. PostgreSQL geeft transacties, JSONB voor modeluitvoer en draait overal.
- **Gevolgen:**
  - Lezers moeten de laatste versie kiezen (`DISTINCT ON … ORDER BY version_number DESC`). Wie dat vergeet, leest de AI-versie in plaats van de correctie.
  - Het schema wordt nu bij iedere start uitgevoerd. Migraties als eigen stap staan open (`CURRENT_STATE.md`).
