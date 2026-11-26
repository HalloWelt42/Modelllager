"""Bestand der KI-Modelle: Ablage auf dem NAS, Quellen am Mac und LM Studio als eine Sicht.

Schichten:
- orte: wo was liegt (Einstellungsdatei orte.toml im Datenordner der App)
- ablage, quellen, lmstudio, belegung, lauf: lesen je Quelle, ohne etwas zu ändern
- doppel: gleiche Dateien an mehreren Orten finden
- erfassung: alles zu Karten zusammensetzen
- schalter, vorgaenge: die einzigen Stellen, die etwas verändern (LM Studio freischalten, Doppel auflösen)
- dienst: Befehle für den App-Kern
"""
