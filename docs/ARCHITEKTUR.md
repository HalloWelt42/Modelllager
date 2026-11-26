# Architektur und Zuordnung

Fassung 0.2.0. Arbeitspaket KI-1.

- KI-1: Projektgrundlage, native Anwendung, Versionierung und Bau.
- KI-2: Dauerhafte Warteschlange, Übertragungen und Prioritäten.
- KI-3: Bestandsaufnahme, Duplikate und Archivkopien.
- KI-4: Quellen, Repository-Suche und Lizenzablage.
- KI-5: Bedienoberfläche und Bearbeitung.
- KI-6: Funktionsprüfung und lokales Anwendungspaket.
- KI-7: Gezielte Git-Hooks und fachliche Regressionstests.
- KI-8: Gesichertes Zurücksetzen der ersten Prüffassung.
- KI-9: Nichtinvasive Scanvorschau, belastbare Erkennung, Fortschritt und Abbruch.
- KI-10: Systemnahe Oberfläche und native Bedienung.

Die Oberfläche kommuniziert ausschließlich über native Befehle mit dem App-Kern.
Dieser startet genau einen mitgelieferten Übertragungsprozess. Nachrichten verwenden zeilenweise JSON auf Standardein- und -ausgabe.
Zustand und Übertragungsaufträge liegen in einer lokalen Datenbank im Datenverzeichnis der App.
Große Dateien, Teilstücke und Archivmetadaten liegen auf dem gewählten Ziellaufwerk.

Die erste Fassung verwaltet Dateien. Eine Laufzeit zum Ausführen der unterschiedlichen Modellarten ist kein Teil dieses Arbeitspakets.

Ein Scan läuft getrennt von den Nachrichtenanfragen. Deshalb bleiben Status und Abbruch während der Suche und beim Hashen erreichbar.
Die Zustände sind Suchen, Vorschau, Hashen, Abbrechen, Abgebrochen, Abgeschlossen und Fehlgeschlagen.
Eine Vorschau verändert den Katalog nicht. Nur ausgewählte und vollständig geprüfte Pakete werden aufgenommen.
Das Beenden der App setzt das Abbruchsignal vor dem Warten auf Hintergrundarbeit.

Repository-Metadaten kommen über die offizielle Quellbibliothek. Die eigentliche Dateiübertragung verwendet HTTPS mit Bytebereichen,
Serverprüfwerten, Wiederholungen und lokalen Teilstücken. Dieses Verfahren gilt einheitlich auch für direkte Datei-Adressen.
