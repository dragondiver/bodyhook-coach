# Scores

[English](README.md)

Stand: Entwurf. Der Coach berechnet noch keine Scores. Diese Dokumente beschreiben die geplante Berechnung und nennen für jeden Schritt die Quelle. Jedes Dokument sagt am Anfang, welche Schritte entschieden und welche vorgeschlagen sind.

Der Coach berechnet für jeden Tag drei Scores:

- [Recovery](recovery.de.md)
- [Sleep](sleep.de.md)
- [Strain](strain.de.md)

Bodyhook Coach ist kein Medizinprodukt. Ein Score beschreibt Messwerte. Er ist keine Diagnose und keine ärztliche Beratung.

## Was ein Score enthält

| Teil | Bedeutung |
|---|---|
| Messwerte | Die Werte, die die Berechnung benutzt, mit Einheit |
| Einordnung | Der Messwert im Vergleich mit dem Normalbereich des Nutzers oder mit einer veröffentlichten Schwelle |
| Zahl | Eine Zahl von 0 bis 100 |
| Grund-Code | Die Ursache, wenn der Coach einen Teil nicht berechnen kann |
| Formelversion | Die Version der Berechnung, aus der das Ergebnis stammt |

## Quellen und Konventionen

Jeder Schritt in diesen Dokumenten hat einen von zwei Vermerken.

| Vermerk | Bedeutung |
|---|---|
| Quelle | Eine wissenschaftliche Studie stützt den Schritt. Das Dokument nennt die Studie. |
| Konvention | Keine Studie entscheidet diesen Schritt. Das Projekt hat ihn festgelegt, und das Dokument sagt das. |

Jede Literaturliste sagt, wie das Projekt die Studie gelesen hat: den Volltext, das Abstract oder eine zweite Arbeit, die sie wiedergibt.

Die Zahl von 0 bis 100 ist bei allen drei Scores eine Konvention. Ein Review von 14 Scores von 10 Herstellern ergab, dass kein Hersteller seine Formel offenlegt und nur wenige eine Validierung vorlegen (Doherty 2025). Das Projekt hat keine veröffentlichte, validierte Formel gefunden, die eine solche Zahl liefert.

Ein neuer Schritt braucht eine Quelle, bevor er in den Code kommt. Gibt es keine Quelle, bekommt der Schritt den Vermerk „Konvention“.

## Regeln für alle Scores

Jede Regel sagt, ob sie entschieden oder vorgeschlagen ist.

### Tag

Diese Regel ist entschieden. Ein Tag ist ein Kalendertag in der Zeitzone des Nutzers. Eine Nacht gehört zu dem Tag, an dem sie endet. Ein Workout gehört zu dem Tag, an dem es beginnt. Die Zeitzone kommt aus dem Sample. Hat das Sample keine Zeitzone, nimmt der Coach die Zeitzone aus dem Profil des Nutzers. Vorgeschlagen: Der Coach tut dasselbe, wenn die Zeitzone des Samples ungültig ist.

Vermerk: Konvention. Viele Samples haben keine Zeitzone, weil das Feld `time_zone` im Datenformat optional ist. Auf einer Reise in eine andere Zeitzone kann der Beginn des Tages um einige Stunden falsch sein.

### Hauptschlaf

Diese Regel ist entschieden.

1. Der Coach benutzt für jede Nacht die Schlaf-Samples einer Quelle. Eine Uhr hat Vorrang vor anderen Quellen.
2. Er fasst Schlaf-Samples, die weniger als 60 Minuten auseinanderliegen, zu einem Block zusammen.
3. Der Hauptschlaf ist der längste Block, der an dem Tag endet. Jeder andere Block ist ein Nickerchen. Das Ergebnis nennt die Nickerchen, sie ändern aber keine Zahl.

Diese Einzelheiten sind vorgeschlagen und nicht entschieden. Der Coach wählt die Quelle für jeden Tag, nicht für jeden Block. Die Länge eines Blocks ist die Zeit von seinem Beginn bis zu seinem Ende. Die Zeit im Wachzustand gehört dazu. Ein Block ohne Schlaf-Samples ist kein Hauptschlaf und kein Nickerchen. Der Coach ignoriert Samples mit der Länge 0.

Vermerk: Konvention. Die 60 Minuten halten eine Nacht zusammen, wenn der Nutzer kurz aufsteht. Ist der Nutzer in der Nacht länger als 60 Minuten wach, wird die Nacht zu zwei Blöcken, und nur der längere Block zählt.

### Baseline

Diese Regel ist entschieden. Die Baseline sind die 28 Nächte vor den letzten 7 Nächten. Sie braucht mindestens 14 Nächte mit einem Wert. Die beiden Zeiträume überschneiden sich nicht, der Coach braucht also 21 Nächte bis zur ersten Recovery-Zahl. Die volle Baseline aus 28 Nächten hat er nach 35 Nächten. Bis zur ersten Zahl zeigt er die Messwerte und sagt, wie viele Nächte da sind. Die Quellen stehen im [Dokument zu Recovery](recovery.de.md).

### Profil

Diese Regel ist vorgeschlagen. Das Profil ist eine lokale Datei des Nutzers. Der Code liest und prüft sie ([Beschreibung](../profile.de.md)). Noch benutzt kein Endpunkt sie. Es enthält die Werte, die die Samples nicht liefern: Zeitzone, Geburtsjahr, Geschlecht, Maximalpuls, Ruhepuls und das Ziel für die Schlafdauer.

Vermerk: Konvention.

### Speicherung

Diese Regel ist entschieden. Der Coach speichert keine Ergebnisse. Er berechnet jeden Score aus den Samples, wenn ein Aufrufer danach fragt. Jedes Ergebnis enthält die Formelversion.

Vermerk: Konvention. Samples können spät ankommen, und die App kann ein Sample löschen. Ein gespeichertes Ergebnis zeigt eine solche Änderung nicht. Ein Ergebnis, das der Coach aus den Samples berechnet, ist immer aktuell.

## Literatur

- Doherty C, Baldwin M, Lambe R, Burke D, Altini M. Readiness, recovery, and strain: an evaluation of composite health scores in consumer wearables. Transl Exerc Biomed. 2025. [doi:10.1515/teb-2025-0001](https://doi.org/10.1515/teb-2025-0001) (Volltext)
