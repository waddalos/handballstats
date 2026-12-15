# Handballstatistik

Lädt die offiziellen Spielberichte (Handball4all „PresseInfoLang“) einer Liga herunter, liest sie in eine
lokale Datenbank ein und wertet sie im Browser aus. Der komplette Ordner ist portabel und kann per USB-Stick
weitergegeben werden (Windows, keine Installation, keine Adminrechte nötig).

## Bedienung

| Datei | Zweck |
|---|---|
| `1_Setup.bat` | **Einmalig** (braucht Internet): lädt ein portables Python + Pakete in `python\` (ca. 420 MB) und danach alle Spielberichte. |
| `2_Daten_aktualisieren.bat` | Lädt nur **neue** Spielberichte seit der letzten Aktualisierung. Alternativ: Knopf „Daten aktualisieren“ in der App. |
| `3_Auswertung_starten.bat` | Startet die Auswertung unsichtbar im Hintergrund und öffnet den Browser (http://localhost:8501). Wird der Browser-Tab geschlossen, beendet sie sich nach ca. 15 Sekunden von selbst. Ein erneuter Doppelklick öffnet nur einen neuen Tab, falls sie noch läuft. |
| `5_GitHub_abgleichen.bat` | Nach Änderungen in der *Verwaltung* (z. B. Spielerinnen zusammengeführt): holt den neuesten Stand von GitHub und lädt die eigene Datenbank hoch (siehe „GitHub“). |

Ist der Ordner mit GitHub verbunden, holt `2_Daten_aktualisieren.bat` vorher automatisch den neuesten Stand
von GitHub und lädt danach Datenbank und WebApp-Daten hoch.

Wurde der Ordner nach dem Setup kopiert, ist auf dem Ziel-PC kein Setup mehr nötig.

Optionen für die Aktualisierung (in einer Eingabeaufforderung im Ordner):
- `2_Daten_aktualisieren.bat --alle` – alle Spielberichte neu einlesen (z. B. wenn Berichte korrigiert wurden)
- `2_Daten_aktualisieren.bat --pdf-behalten` – PDFs in `data\berichte` behalten statt löschen

## Auswertungen

- **Torschützinnen** – gesamt, Feldtore, 7m-Tore/Versuche/Quote, Tore in Über-/Unterzahl, Tore pro Spiel,
  Filter nach Team, CSV-Export
- **7m-Schützinnen** – nur 7m-Tore, sortierbar nach Toren oder Quote (mit Mindestanzahl Versuche)
- **Team** – Kaderübersicht vor einem Spiel: alle Spielerinnen eines Teams mit Toren, 7m, Über-/Unterzahl-Toren
  und Strafen, dazu alle Team-Kennzahlen. Über *Zeitraum* entweder die ganze Saison oder ein einzelnes Spiel.
- **Head-to-Head** – zwei Teams im Vergleich, wahlweise auf Basis der **ganzen Saison**, nur der **letzten
  Begegnung** oder **aller Begegnungen** (auch aus der Vorsaison). Gab es noch keine Begegnung, erscheint ein
  Hinweis; stammt die letzte Begegnung aus der Vorsaison, ist sie mit ⏮ markiert. Inhalt: Bilanz,
  Tore/Gegentore, Halbzeiten, Heim/Auswärts, Form, 7m-Quote und 7m-Abwehr, Über-/Unterzahl, Strafen,
  Tore je 10 Minuten, Torschützinnen, 7m-Schützinnen
- **Spielerin** – Profil mit allen Spielen, Nummern, früheren Namen; Saisonverlauf (Tore je Spiel,
  umschaltbar Alle/Gesamt/Feld/7m, × = nicht im Spielbericht) und Tore je 10 Minuten als Liniendiagramme
- **Strafen & Überzahl** – Verwarnungen, 2-Minuten, Disqualifikationen je Spielerin und Team; Tore und
  Gegentore in Über- und Unterzahl je Team. Berechnet aus dem Spielverlauf: jede 2-Minuten-Strafe (auch gegen
  Offizielle) und jede Disqualifikation schwächt das Team für 2 Minuten; zwei Strafen gegen dieselbe Person
  laufen nacheinander. Je Team: gespielte **Minuten** in Über-/Unterzahl, **Phasen** gewonnen/unentschieden/
  verloren (Phase = zusammenhängende Zeit in Über- bzw. Unterzahl; gewonnen = mehr Tore als Gegentore darin),
  Erfolgsquote (Überzahl: Phasen gewonnen, Unterzahl: Phasen nicht verloren), **Saldo je 2 Minuten** und
  **Trend** (letzte 5 Spiele gegenüber der Saison). Im Reiter *Team* zusätzlich der Saldo je Spiel als
  Verlauf bzw. bei einem einzelnen Spiel jede Phase mit Uhrzeit und Ergebnis.
- **Tabelle & Spiele** – berechnete Tabelle, alle Ergebnisse, jeder Spielbericht mit Spielverlauf
- **7m-Abwehr** – gegnerische 7m je Team: gehalten/verworfen (die Torhüterin steht nicht im Bericht)
- **Verwaltung** – Spielerinnen zusammenführen, Datenqualität, Protokoll

## Spielerinnen, Nummern und Namen

- Eine Spielerin wird **pro Team über ihren Namen** erkannt, nicht über die Nummer. Nummernwechsel
  (auch Trikotwechsel während eines Spiels) und doppelt vergebene Nummern sind dadurch kein Problem.
- **Namensänderung** (z. B. Heirat): Reiter *Verwaltung → Spielerinnen zusammenführen*. Beide Namen bleiben
  gespeichert; künftige Berichte mit altem oder neuem Namen landen automatisch bei derselben Spielerin.
  Die App schlägt Kandidaten selbst vor (gleiche Nummer bzw. ähnlicher Name, nie im selben Spiel).
- Steht im Spielverlauf nur „Tor durch Spieler 18“ (Spielerin fehlt in der Mannschaftsliste), wird sie als
  „Unbekannt Nr. 18“ geführt und kann ebenfalls zugeordnet werden.
- Zusammenführen ist umkehrbar („Zusammenführung rückgängig machen“).

## Weitere Liga hinzufügen

In `ligen.json` einen Eintrag ergänzen. Die Werte stehen im BWHV-Link:
`https://www.bwhv.org/spielbetrieb/ergebnisse/tabellen#/league?ogId=216&lId=161206` → `"og": 216, "cl": 161206`.
Danach aktualisieren; in der App erscheint links eine Liga-Auswahl.

**Vorsaison:** Ligen früherer Saisons werden genauso eingetragen (mit ihrer eigenen `cl`-Nummer). Aktuell
enthalten sind *Frauen-Oberliga Staffel 2* und *Frauen-Verbandsliga Staffel 2* der Saison 2025/2026 – dort
spielten die meisten heutigen Gegner gegeneinander. Teams werden über ihren Namen saisonübergreifend
zugeordnet; das Head-to-Head findet so auch Begegnungen aus der Vorsaison.

**Nur die aktuelle Saison wird abgefragt:** Als aktuell gilt die neueste Saison in `ligen.json`. Ligen
früherer Saisons werden einmal vollständig importiert und danach automatisch übersprungen (im Protokoll:
„abgeschlossene Saison … wird nicht mehr abgefragt“). Zum Saisonwechsel einfach die Ligen der neuen Saison
in `ligen.json` ergänzen und die alten stehen lassen: Die bisherige Saison wird beim nächsten Aktualisieren
noch einmal abgeschlossen und ist danach Teil der Historie. Eine erneute Abfrage lässt sich erzwingen mit
`python\python.exe app\update.py --vorsaison`.

**Zuletzt gewählte Liga:** Die lokale App und die WebApp öffnen immer mit der zuletzt gewählten Liga (die
WebApp auch mit dem zuletzt geöffneten Reiter). Die WebApp speichert das im Browser des jeweiligen Geräts.

## WebApp (Handy, Tablet, jeder Browser)

Eine Anzeige-Version aller Auswertungen liegt als privates Artefakt auf claude.ai:
https://claude.ai/artifact/XRNCdcyd2ds7azP6qdP8P6 (Adresse auch in `webapp\artifact.json`).
Sie passt sich der Bildschirmgröße an (Handy: Nebenspalten ausgeblendet, Bereiche untereinander).
Sie zeigt nur an; Aktualisieren und Zusammenführen bleiben in der lokalen Anwendung.

**Neuen Datenstand online bringen**
1. `2_Daten_aktualisieren.bat` (bzw. Knopf in der App)
2. `4_WebApp_Daten_exportieren.bat` – schreibt `webapp\data.json`
3. In Claude Code in diesem Ordner sagen: **„WebApp-Daten veröffentlichen“**. Link und Freigaben bleiben gleich.

**Freigeben (macht nur der Besitzer, auf claude.ai)**
1. Link im Browser öffnen und bei claude.ai anmelden.
2. Oben rechts auf **Teilen** (Share) klicken.
3. Zugriff wählen – je nach Konto z. B. bestimmte Personen per E-Mail, die ganze Organisation
   oder „Jeder mit dem Link“. Nur die letzte Option funktioniert ohne claude.ai-Konto der Betrachter.
4. Link kopieren und weitergeben. Rücknahme jederzeit im selben Menü.
5. Falls dort eine freigegebene **Version** gewählt wird: nach jeder Daten-Aktualisierung im
   Teilen-Menü auf die neueste Version umstellen, sonst sehen andere weiter den alten Stand.

**Auf dem Handy wie eine App:** Link in Safari öffnen → Teilen → „Zum Home-Bildschirm“
(Android/Chrome: Menü → „Zum Startbildschirm hinzufügen“).

## Mac, iPhone, iPad, Android

Dafür gibt es die **WebApp** (siehe oben) – sie läuft in jedem Browser. Eine eigene Mac-Version gibt es
nicht mehr; die Datenpflege (Aktualisieren, Spielerinnen zusammenführen, Export) erfolgt am Windows-PC.

## GitHub (automatische Aktualisierung am Wochenende)

Der Ordner ist ein Git-Repository und mit GitHub verbunden (öffentlich).

- **Sonntag und Montag früh** (ca. 4:15 Uhr, im Sommer 5:15 Uhr, mit Ersatzlauf ca. 7:45/8:45 Uhr; GitHub startet oft etwas später und lässt geplante Läufe bei Überlastung gelegentlich ausfallen) lädt GitHub neue Spielberichte der aktuellen Saison, speichert die Datenbank
  im Repository und veröffentlicht die WebApp auf **GitHub Pages** neu – ohne dass der PC laufen muss.
  Gespeichert wird nur, wenn es wirklich neue Spiele, Ergebnisse oder Berichte gibt.
- Sofort aktualisieren: auf GitHub *Actions → Daten aktualisieren → Run workflow*. Auch dabei wird nur
  gespeichert und veröffentlicht, wenn es neue Daten gibt; sonst endet der Lauf nach wenigen Sekunden.
- Am PC gilt dasselbe: Ohne neue Spielberichte bleibt die Datenbank unverändert und es wird nichts hochgeladen.
- **Am PC**: `2_Daten_aktualisieren.bat` holt zuerst den GitHub-Stand. Nach dem Zusammenführen von
  Spielerinnen `5_GitHub_abgleichen.bat` ausführen, damit die Zuordnung auch online gilt.
- Bei gleichzeitigen Änderungen gewinnt der Stand vom PC (er enthält die Zuordnungen); fehlende Spiele
  lädt die nächste Aktualisierung einfach neu.
- Auf einem anderen PC: Repository herunterladen (*Code → Download ZIP* oder `git clone`), dann
  `1_Setup.bat`. Ohne Git funktioniert alles lokal, nur der Abgleich entfällt.

## Aufbau

```
data\handball.db      SQLite-Datenbank (alle Daten)
data\update.log       Protokoll der Aktualisierungen
ligen.json            Konfigurierte Ligen
app\update.py         Download + Import (inkrementell)
app\report_parser.py  Liest das Spielbericht-PDF
app\stats.py          Auswertungen
app\dashboard.py      Oberfläche (Streamlit)
app\setup.ps1         Setup
python\               Portables Python (vom Setup angelegt)
```

Datenquelle: `spo.handball4all.de` (dieselbe öffentliche Schnittstelle, die bwhv.org nutzt).
