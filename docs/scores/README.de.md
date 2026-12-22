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

Diese Regel ist entschieden. Ein Tag ist ein Kalendertag in der Zeitzone des Nutzers. Eine Nacht gehört zu dem Tag, an dem sie endet. Ein Workout gehört zu dem Tag, an dem es beginnt. Die Zeitzone kommt aus dem Sample. Hat das Sample keine Zeitzone, nimmt der Coach die Zeitzone aus dem Profil des Nutzers. Der Coach tut dasselbe, wenn die Zeitzone des Samples ungültig ist.

Vermerk: Konvention. Viele Samples haben keine Zeitzone, weil das Feld `time_zone` im Datenformat optional ist. Auf einer Reise in eine andere Zeitzone kann der Beginn des Tages um einige Stunden falsch sein.

### Hauptschlaf

Diese Regel ist entschieden.

1. Der Coach bildet die Blöcke für jede Quelle einzeln. Er fasst Schlaf-Samples einer Quelle, die weniger als 60 Minuten auseinanderliegen, zu einem Block zusammen. Samples verschiedener Quellen werden nie zu einem Block zusammengefasst.
2. Eine Uhr hat nur dort Vorrang vor anderen Quellen, wo sich Blöcke zweier Quellen zeitlich überlappen. Dann zählt der Block der Uhr, und der überlappende Block der anderen Quelle wird ignoriert, aber nur, wenn der Block der Uhr mindestens halb so lang ist wie der andere Block. Ist er kürzer, zählt der längere Block, und der Block der Uhr wird ignoriert. Ein Block, der keinen anderen Block überlappt, bleibt.
3. Der Hauptschlaf ist der längste Block, der an dem Tag endet, aus jeder Quelle. Jeder andere Block ist ein Nickerchen. Das Ergebnis nennt die Nickerchen mit ihrer Quelle, sie ändern aber keine Zahl.

Die Länge eines Blocks ist die Zeit von seinem ersten bis zu seinem letzten Sample. Die Zeit im Wachzustand gehört dazu. Ein Block ohne Schlaf-Samples ist kein Hauptschlaf und kein Nickerchen. Der Coach ignoriert Samples mit der Länge 0. Diese Einzelheiten sind entschieden.

Diese Einzelheiten sind vorgeschlagen und nicht entschieden:

- Zwei Blöcke überlappen sich, wenn sie Zeit teilen. Blöcke, die sich nur berühren (einer endet, wo der andere beginnt), überlappen sich nicht.
- Ein ignorierter Block wird als Ganzes ignoriert. Der Coach schneidet ihn nicht zu.
- Überlappen sich zwei Blöcke von zwei Uhren oder zwei Blöcke von zwei Quellen, die keine Uhren sind, zählt der längere Block. Ist die Länge gleich, entscheidet die Reihenfolge von `bundle_id` und `product_type`.
- Der Coach geht die Blöcke in dieser Reihenfolge durch: zuerst der längere Block, wobei die Länge eines Blocks einer Uhr doppelt zählt. Bei gleicher gewichteter Länge kommt die Uhr zuerst. Dann entscheidet die Reihenfolge der Namen. Ein Block bleibt, wenn er keinen Block überlappt, der bleibt und eine andere Quelle hat. Ein ignorierter Block ignoriert keinen anderen Block. Der Coach wendet die Regel auf alle geladenen Blöcke an, nicht nur auf die Blöcke des Tages.

Vermerk: Konvention. Der Wert „die Hälfte“ ist eine Konvention. Er verhindert, dass ein kurzer Block einer Uhr (zum Beispiel ein Nickerchen) eine Nacht ersetzt, die eine andere Quelle aufgezeichnet hat. Trägt der Nutzer die Uhr die ganze Nacht, haben beide Blöcke fast die gleiche Länge, und der Block der Uhr zählt. Der Vergleich gilt für jedes Paar von Blöcken. Der Coach addiert die Blöcke einer Uhr nicht. Zwei Blöcke einer Uhr, die zusammen einen langen Block einer anderen Quelle abdecken, aber einzeln kürzer als die Hälfte sind, verlieren gegen ihn. Die Regel gilt nur für eine Uhr gegen eine andere Quelle. Sie ändert die Regeln für zwei Uhren und für zwei Quellen, die keine Uhren sind, nicht.

Vermerk: Konvention. Eine Quelle, die keine Herzschlagserien schreibt (zum Beispiel ein iPhone), gibt eine Nacht ohne HRV-Wert. Die Nacht zählt für den Schlaf und fehlt im Mittel der 7 Nächte für HRV. Die 60 Minuten halten eine Nacht zusammen, wenn der Nutzer kurz aufsteht. Ist der Nutzer in der Nacht länger als 60 Minuten wach, wird die Nacht zu zwei Blöcken, und nur der längere Block zählt.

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
