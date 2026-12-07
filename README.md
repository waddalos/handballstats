# Handballstatistik

Statistik für Frauen-Handballligen (BWHV / Handball4all): Torschützinnen, 7m-Schützinnen inkl.
verworfener 7m, Team- und Kaderübersicht, Head-to-Head mit Vorsaison, Strafen sowie Über- und Unterzahl.

- **WebApp** (jedes Gerät, wird sonntags und montags automatisch aktualisiert): siehe *Settings → Pages* bzw. den Link
  im Bereich „About“ dieses Repositorys.
- **Lokale App für Windows** mit Verwaltung (Spielerinnen zusammenführen usw.): siehe [LIESMICH.md](LIESMICH.md).

## Wie die Daten aktuell bleiben

Die GitHub Action [`aktualisieren.yml`](.github/workflows/aktualisieren.yml) lädt sonntags und montags früh neue
Spielberichte der aktuellen Saison, speichert die Datenbank (`data/handball.db`) im Repository und
veröffentlicht die WebApp neu. Manuell: *Actions → Daten aktualisieren → Run workflow*.

Quelle: öffentliche Spielberichte von Handball4all.
