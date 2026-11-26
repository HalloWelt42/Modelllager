# Modelllager

Desktop-App, die zeigt, welche KI-Modelle es gibt, wo sie liegen und was LM Studio davon sieht. Grafik zuerst, Text
nur beim Draufzeigen.

- **Belegung**: Ringe für die Festplatten des NAS, den Mac und die SSD des NAS, Teile je Fähigkeit; noch nicht
  Abgelegtes gestrichelt. Daneben sechs Anzeigen: auf dem Mac, ausgelagert, in LM Studio, Papierkorb, doppelt (je
  Prüfsumme gezählt), Hauptlager.
- **Fächer**: eine Taste je Fähigkeit (Text, Sehen, Bild, 3D, Musik, Sprechen, Hören, Sprecher trennen, Einbettung).
- **Karten**: je Modell Herkunft, Anbieter, Name, Format mit den Stufen (bei GGUF aus den Dateinamen, sonst aus
  config.json), Größenbalken (glatt abgelegt, gestreift noch nicht), Leuchte des Hauptlagers und vier Zeichen (am Mac,
  in LM Studio, doppelt, Fassungen). Jedes Zeichen erklärt sich beim Draufzeigen und hat genau eine Wirkung: die
  Stecker-Leuchte schaltet LM Studio (mit Rückgängig), die Mac-Leuchte schaltet "am Mac" (auslagern, zurückholen),
  Leuchte und Balken des Hauptlagers öffnen den Ablage-Lauf, wo er das Modell zeigt, das Herkunftszeichen die Herkunft.
  Ein Klick auf die übrige Karte schaltet nichts.
- **Auslagern** (KI-47): Die Mac-Leuchte leuchtet, wenn eine echte Kopie am Mac liegt. Ihr Klick zeigt die
  Folgenvorschau mit den Orten am Mac und der Wahl: Kopie in den Papierkorb oder endgültig (dann den Namen eintippen),
  Links aufs Hauptlager oder herausnehmen. Erst langes Drücken startet den Auftrag. Er entfernt am Mac erst, wenn jede
  Datei am Mac und neu gerechnet auf dem NAS dieselbe Prüfsumme hat und der Rückweg gegengelesen im Hauptlager liegt.
  Liegt das Modell noch nicht im Hauptlager, wird es zuerst übertragen.
- **Zurückholen**: Eine hohle Mac-Leuchte heißt "nur im Hauptlager". Ihr Klick holt das Modell an den alten Ort im
  alten Aufbau (auch Hugging-Face-Caches mit gemeinsamem Speicher); Modelle, die nie am Mac lagen, an einen Ort je Fach.
  Das Hauptlager behält alles. Filter "Ausgelagert" und "16 Bit" (große Stufen neben kleineren desselben Grundmodells).
- **Doppel**: doppelt heißt zwei Kopien auf derselben Seite, am Mac oder im Hauptlager. Klick auf das rote Zeichen
  öffnet die Folgenvorschau mit beiden Orten und den Dateien. Gleiche Dateien zweier Fassungen im Hauptlager lassen
  sich auf dem NAS zusammenlegen.
- **Mehrfach**: Fassungen desselben Grundmodells (Hochlader, Stufe, Format) als Gruppe mit Aufräumvorschlag. Jede Karte
  zeigt die Herkunft (Hersteller, bekannter Umwandler, unbekannter Dritter, eigene Umwandlung) und die Zahl der
  Fassungen. Aufräumen mit Folgenvorschau; Entferntes kommt in den Papierkorb und lässt sich zurücknehmen.
- **Herkunft**: Anbieter einstufen und Grundmodelle ansehen. Die Wissensbibliothek liegt in `wissen.toml` im Datenordner.
- **Schublade**: Katalog (Neuheiten mit Herkunft, "schon da", "selbst umwandelbar") und Aufträge (Auslagern,
  Übertragen, Zurückholen mit Schritt, Fortschritt und Zeiten, der Ablage-Lauf, zuletzt entfernte Fassungen).
- **Darstellung**: Hell, Dunkel, System und Schrift von 80 bis 200 Prozent, über den Knopf oben rechts und das Menü
  Darstellung.

## Bildschirmfotos

Mit künstlichem Prüfbestand (`tools/ui_preview_api.ts`), nicht mit echten Ordnern.

| | |
|---|---|
| ![Bestand mit Gerät, Fächern und Karten](docs/bilder/bestand-1440-dunkel.jpg) | ![Folgenvorschau zum Auslagern](docs/bilder/auslagern-1440-dunkel.jpg) |
| Bestand: Belegung, Anzeigen, Fächer, Karten | Auslagern: Orte, Wahl, Schritte, langes Drücken |
| ![Aufträge mit Schritt, Fortschritt und Zeiten](docs/bilder/auftraege-1440-hell.jpg) | ![Zurückholen an den alten Ort](docs/bilder/zurueck-alt-1440-hell.jpg) |
| Aufträge: wartend, laufend, fertig | Zurückholen: alter Ort, alter Aufbau |
| ![Filter 16 Bit](docs/bilder/16bit-1440-dunkel.jpg) | |
| 16 Bit: große Stufen neben kleineren | |

Die Wahrheit über die Modelle sind Steckbriefe, Prüfsummen und Rückwege im Hauptlager `ki-modelle` auf dem NAS. Die App liest
sie, die Zuordnung des Ablage-Laufs, die Quellen am Mac und LM Studio, und speichert nur Entscheidungen des Nutzers
(Arbeitskopie, vorgemerkt, zusammengelegt, entfernt). Wo was liegt, steht in `orte.toml` im Datenordner der App
(`~/Library/Application Support/de.modelllager.desktop/`); beim ersten Start legt die App die Datei mit den Vorgaben an.

Aufbau: `docs/ARCHITEKTUR.md`. App-Icon: `docs/ICON.md`.

## Entwicklung

Voraussetzungen: aktuelle JavaScript-, Rust- und Python-Werkzeuge sowie die nativen Bauwerkzeuge des Betriebssystems.

```sh
npm ci
npm run hooks
python3 -m venv .venv
.venv/bin/pip install -r worker/requirements.lock
npm run desktop
```

## Prüfungen

```sh
npm run check
npm test
npm run build
cd src-tauri && cargo check --locked
```

## Lokales App-Paket

```sh
npm run package
```

Das Paket enthält den Hintergrundprozess (Worker) einschließlich seiner Laufzeit.
Es benötigt beim Anwender keine separate Entwicklungsumgebung.

## Gestaltungsprüfung

Mit künstlichem Bestand (`tools/ui_preview_api.ts`), nie mit echten Ordnern:

```sh
npx vite --config tools/ui_preview.config.ts
```

Ansichtsprüfung aller Breiten hell und dunkel: `mockups/ansicht-app.json` mit der Ansichtsprüfung des Appkerns. Für native Prüfungen kann
`MODELLLAGER_DATA_DIR` auf ein eigenes, leeres Testverzeichnis zeigen.

## Arbeitsweise

Arbeit ausschließlich über die Tickets im Projektboard. Jeder Commit beginnt mit der Ticketkennung.
Commitverweise, Prüfergebnisse und bekannte Grenzen stehen am zugehörigen Ticket.
Abhängigkeiten werden mit Sperrdateien versioniert. Modelle, Zugangsdaten und Laufzeitdaten bleiben außerhalb des Repositorys.

## Git-Hooks

`npm run hooks` aktiviert die versionierten Hooks nur für dieses Repository.
Vor jedem Commit werden die Ticketkennung, mögliche Zugangsdaten und unzulässige Laufzeitdateien geprüft.
Bei Änderungen am Übertragungskern laufen die Unit-Tests, bei Oberflächenänderungen die Typprüfung.
Nicht vorgemerkte Quelltextänderungen werden abgewiesen, damit die geprüfte Fassung eindeutig ist.
Vor einem Push läuft `npm run verify` mit Unit-Tests, Typprüfung, Oberflächenbau und nativer Kompilierungsprüfung.
Hooks sind eine lokale Qualitätskontrolle und ersetzen keine Prüfung auf einem entfernten Server.

## Lizenz

**Nicht-kommerzielle Nutzung** - Siehe [LICENSE](LICENSE)

Erlaubt: Private Nutzung, Installation, persönliche Anpassungen, Teilen mit Quellenangabe

Verboten: Kommerzielle Nutzung, Verkauf, Einbindung in kommerzielle Produkte

---

## Unterstützen

Modelllager ist ein privates Hobby-Projekt. Kein Tracking, keine Werbung, keine Kompromisse.

Wenn dir das Projekt gefällt, kannst du es weiterempfehlen oder einen Fehler melden - oder direkt hier:

[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/HalloWelt42)

**Crypto:**

| Coin | Adresse |
|------|---------|
| BTC | `bc1qnd599khdkv3v3npmj9ufxzf6h4fzanny2acwqr` |
| DOGE | `DL7tuiYCqm3xQjMDXChdxeQxqUGMACn1ZV` |
| ETH | `0x8A28fc47bFFFA03C8f685fa0836E2dBe1CA14F27` |

Copyright (c) 2025-2026 HalloWelt42
