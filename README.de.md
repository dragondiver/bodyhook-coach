# Bodyhook Coach

[English](README.md)

Bau dir aus deinen Apple-Health-Daten einen eigenen Fitness-Coach. Er läuft auf deinem eigenen Rechner, mit dem KI-Modell deiner Wahl.

Stand: früh. Der [Empfänger](docs/receiver.de.md) läuft und speichert die Daten der App. Scores und MCP gibt es noch nicht. Die geplante Berechnung der [Scores](docs/scores/README.de.md) ist dokumentiert, mit der Quelle für jeden Schritt.

## Die zwei Teile

- **Bodyhook** ist eine iPhone-App. Sie liest die Apple-Health-Daten, die du auswählst, und schickt sie an eine URL, die du einträgst. Die App ist ein eigenes Produkt, ihr Quellcode ist nicht öffentlich.
- **Bodyhook Coach** (dieses Repository) empfängt die Daten, berechnet Erholung, Schlaf und Belastung und gibt einem KI-Modell über MCP Zugriff auf die Ergebnisse.

App und Coach haben nur eine Verbindung: das Datenformat von Bodyhook, das dieses Repository [dokumentiert](docs/format.de.md). Du kannst einen eigenen Empfänger schreiben und die App ohne den Coach benutzen.

## Kein Medizinprodukt

Bodyhook Coach ist kein Medizinprodukt und gibt keinen medizinischen Rat. Frag bei Fragen zu deiner Gesundheit eine Ärztin oder einen Arzt.

## Lizenz

[MIT](LICENSE)
