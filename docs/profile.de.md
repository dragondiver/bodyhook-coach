# Profil

[English](profile.md)

Stand: Entwurf. Das Profil ist eine lokale Datei mit den Werten, die die Samples nicht liefern. Die [Scores](scores/README.de.md) benutzen sie. Der Code liest und prüft die Datei. Der [MCP-Server](mcp.de.md) liest sie bei jedem Werkzeugaufruf. Dort steht auch, wo die Datei mit Docker Compose liegt.

## Datei

Das Profil ist eine TOML-Datei. Der Standardpfad ist `profile.local.toml` im Arbeitsverzeichnis. Setze die Variable `BODYHOOK_PROFILE`, um einen anderen Pfad zu benutzen. Git ignoriert `profile.local.*`, die Datei kommt deshalb nicht ins Repository.

Kopiere [`profile.example.toml`](../profile.example.toml), die erfundene Werte hat, und ändere sie:

```sh
cp profile.example.toml profile.local.toml
```

## Felder

Nur `time_zone` ist Pflicht. Lösche jede Zeile, die du nicht setzen willst.

| Schlüssel | Typ | Gültige Werte | Verwendung |
|---|---|---|---|
| `time_zone` | Text | IANA-Name, zum Beispiel `Europe/Berlin` | Tagesgrenze, wenn ein Sample keine Zeitzone hat |
| `year_of_birth` | ganze Zahl | 1900 bis zum laufenden Jahr | Schätzung des Maximalpulses |
| `sex` | Text | `male` oder `female` | Formel des Strains |
| `max_heart_rate` | ganze Zahl | 100 bis 250 (count/min) | Strain. Ein gemessener Wert ist besser als die Schätzung. |
| `resting_heart_rate` | ganze Zahl | 25 bis 120 (count/min), kleiner als `max_heart_rate` | Strain, wenn es keine Baseline des Schlafpulses gibt |
| `sleep_target_hours` | Zahl | 4 bis 12 | Dauer-Anteil des Schlaf-Scores. Standard ist 7. |
| `language` | Text | `en` oder `de` | Sprache der Texte zu den Grund-Codes. Standard ist `en`. |

Die gültigen Werte sind eine Konvention. Sie finden einen Tippfehler. Sie sind keine Gesundheitsaussage.

## Fehler

Der Code prüft die Datei, wenn er sie liest. Ein Fehler nennt die Datei und den Schlüssel. Er wiederholt den Wert nicht, weil der Wert persönlich ist. Der Code weist ab:

- einen Schlüssel, den er nicht kennt,
- eine fehlende `time_zone`,
- einen Wert vom falschen Typ, zum Beispiel `"190"` als `max_heart_rate`,
- einen Wert außerhalb des Bereichs,
- einen `resting_heart_rate`, der nicht kleiner ist als `max_heart_rate`.

Das Geschlecht wird nicht angenommen. Ohne `sex` gibt der Coach keine Strain-Zahl und meldet `no_sex` (siehe [Strain](scores/strain.de.md)).
