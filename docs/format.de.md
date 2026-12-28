# Datenformat von Bodyhook, Version 1

[English](format.md)

Stand: Entwurf. Bis zum ersten Release der App kann sich das Format ändern.

Dieses Dokument beschreibt, was die Bodyhook-App schickt und wie ein Empfänger antworten muss. Das [JSON-Schema](../schema/bodyhook-v1.schema.json) enthält dieselben Regeln für ein Programm. [`examples/batch.json`](../examples/batch.json) ist ein vollständiger Batch mit erfundenen Werten. [`examples/status.json`](../examples/status.json) ist eine Statusantwort.

## Begriffe

| Begriff | Bedeutung |
|---|---|
| App | Die Bodyhook-App auf dem iPhone |
| Empfänger | Das Programm unter der URL, die der Nutzer in der App einträgt |
| Sample | Ein Eintrag aus Apple Health, zum Beispiel ein Herzfrequenzwert oder ein Workout |
| Batch | Ein JSON-Objekt mit Samples und Löschungen |
| gespeichert | Der Empfänger hat den Batch auf der Platte. Er hat die Samples nicht geprüft. |
| verarbeitet | Der Empfänger hat die Samples des Batches geprüft und die Samples und Löschungen angewendet. |

## Anfrage

Die App schickt jeden Batch über HTTPS:

```http
POST /dein/pfad HTTP/1.1
Authorization: Bearer <token>
Content-Type: application/json; charset=utf-8
```

Nach dem Stand der Verarbeitung fragt die App mit einem `GET` an dieselbe URL (siehe [Status](#status)).

Der Nutzer trägt URL und Token in der App ein. Die App folgt keinen Weiterleitungen, denn eine Weiterleitung kann den Token an einen anderen Server schicken.

## Antwort

Die App schickt immer nur einen Batch auf einmal. Den nächsten schickt sie erst, wenn der Empfänger mit `200` geantwortet hat. `200` heißt: Der Empfänger hat den Batch gespeichert. Es heißt nicht, dass er die Samples geprüft hat. Der Empfänger verarbeitet gespeicherte Batches später (siehe [Verarbeitung](#verarbeitung)).

| Status | Bedeutung | Was die App tut |
|---|---|---|
| `200` | Der Empfänger hat den ganzen Batch gespeichert. | Sie schickt den nächsten Batch. |
| `400` | Der Empfänger kann den Batch nicht lesen, oder er kennt die Version nicht. | Sie hält an und zeigt den Fehler. |
| `401`, `403` | Der Token ist falsch. | Sie hält an und fragt den Nutzer nach dem Token. |
| `413` | Der Batch ist zu groß. | Sie teilt den Batch und schickt die Teile. Jeder Teil hat eine neue `batch_id`. Ist ein einzelnes Sample zu groß, hält sie an und zeigt den Fehler. |
| `408`, `429`, `5xx`, keine Antwort | Der Empfänger ist nicht erreichbar, oder er kann keine Batches mehr speichern (Regel 11). | Sie schickt denselben Batch später noch einmal. Sie wartet so lange, wie `Retry-After` sagt, sonst so lange, wie ihre eigene Wartezeit ist. Sie gibt nicht früh auf, denn ein langsamer Empfänger kann lange voll bleiben. |
| alle anderen | Die URL ist wahrscheinlich falsch. | Sie hält an und zeigt den Fehler. |

Den Body einer `200`-Antwort ignoriert die App. Unbrauchbare Samples stehen nicht in dieser Antwort. Die App liest sie aus dem Status. Bei einem Fehler kann der Empfänger `{"error": "Text"}` schicken, und die App zeigt den Text.

## Regeln für einen Empfänger

1. Speichere den Batch, bevor du mit `200` antwortest. Die App schickt diese Samples nicht noch einmal. Ein gespeicherter Batch übersteht einen Neustart des Empfängers.
2. Benutze die `id` des Samples als Schlüssel. Kommt ein Sample mit derselben `id` noch einmal, ersetze das gespeicherte Sample.
3. Benutze `batch_id` nur, um einen Batch zu erkennen, den du schon gespeichert hast. Eine `batch_id` gilt für eine `installation_id`. Kommt dasselbe Paar noch einmal, antworte mit `200` und speichere den Batch nicht ein zweites Mal. Der Batch behält seinen Platz in der Reihenfolge (Regel 9). Er behält die `run_id` seiner ersten Kopie. Eine Kopie aus einem anderen Lauf verschiebt den Batch nicht. Sie zählt für den Lauf ihrer ersten Kopie. Behalte jede `batch_id` einer Installation. Behalte sie so lange, wie du die Daten dieser Installation behältst. Das gilt auch, nachdem du den rohen Batch gelöscht hast. Suche mit `batch_id` nicht nach doppelten Samples.
4. Verarbeitest du einen Batch, dann zuerst `samples`, dann `deleted`. Steht eine `id` zweimal in `samples`, gilt das letzte Sample.
5. Entferne jedes Sample, dessen `id` in `deleted` steht. Hast du das Sample nicht, ignoriere die Löschung.
6. Ignoriere Felder und Sample-Typen, die du nicht kennst.
7. Kannst du ein Sample nicht verwenden, zum Beispiel weil `end` vor `start` liegt, schreib es ins Log und mach weiter. Zähle es im Status mit einem Grund (siehe [Status](#status)). Der Batch wird trotzdem verarbeitet. Ist schon ein Sample mit derselben `id` gespeichert, behalte das gespeicherte Sample. Ein unbrauchbares Sample ändert die Antwort auf das `POST` nie.
8. Prüfe vor der Antwort mit `200` nur dies:
   - den Token, bevor du den Body liest
   - die Größe des Bodys
   - ob das JSON lesbar ist
   - ob `format` und `version` stimmen
   - ob `samples` und `deleted` Listen sind

   Antworte mit `400`, wenn das JSON nicht lesbar ist oder `format` oder `version` falsch ist. Nach einem `400` schickt die App keine Daten mehr, bis der Nutzer sie wieder startet. Prüfe jedes Sample, wenn du den Batch verarbeitest.
9. Verarbeite gespeicherte Batches in der Reihenfolge, in der sie angekommen sind, einen nach dem anderen. Eine Löschung in einem späteren Batch muss nach dem Sample kommen, das sie löscht. Schlägt die Verarbeitung eines Batches fehl, versuche ihn noch einmal. Verarbeite keinen späteren Batch vor ihm. Schlägt er immer wieder fehl, halte die Warteschlange an und melde es im Status (siehe [Verarbeitung](#verarbeitung)).
10. Beantworte die Statusanfrage jederzeit, auch während du Batches verarbeitest (siehe [Status](#status)).
11. Kannst du keine Batches mehr speichern, antworte mit `503` und dem Header `Retry-After`. Der Grund kann eine volle Platte sein oder dein Limit für gespeicherte Batches. Speichere nichts aus diesem Batch. Die App schickt den Batch später noch einmal.

## Verarbeitung

Der Empfänger speichert einen Batch, antwortet mit `200` und verarbeitet ihn später. Die Verarbeitung kann viel länger dauern als die Übertragung. Die App wartet nicht darauf. Sie schickt zuerst alle Batches und fragt dann nach dem Status. Sie kann jederzeit fragen, auch Stunden später.

Die App zeigt, dass die Verarbeitung noch läuft, bis der Status sagt, dass nichts mehr aussteht. Dann zeigt sie das Ergebnis. Das Ergebnis ist das des Laufs, nach dem die App gefragt hat.

Ein Lauf sind alle Batches, die die App nach einem Start durch den Nutzer schickt. Jeder Batch eines Laufs hat dieselbe `run_id`. Der Empfänger verarbeitet alle Batches in einer Reihenfolge, auch die von verschiedenen Läufen (Regel 9). Ein Lauf kann auf einen älteren Lauf warten.

Startet der Empfänger neu, behält er jeden gespeicherten Batch. Er macht beim ersten Batch weiter, den er noch nicht verarbeitet hat.

Schlägt die Verarbeitung eines Batches fehl, zum Beispiel wegen eines Datenbankfehlers, versucht der Empfänger den Batch noch einmal. Einen späteren Batch verarbeitet er nicht vor diesem Batch (Regel 9). Schlägt der Batch immer wieder fehl, gibt der Empfänger auf und die Warteschlange hält an. Der Status zeigt dann `batches_failed` und `last_error`. Die App wartet nicht ewig. Sie zeigt, dass der Empfänger die Batches nicht verarbeiten kann und dass der Nutzer den Empfänger prüfen muss.

## Status

Die App schickt ein `GET` an die URL, die der Nutzer eingetragen hat, mit demselben `Authorization`-Header, und hängt den Query-Parameter `installation_id` an. Für das Ergebnis eines Laufs hängt sie auch `run_id` an. Die URL bleibt die des `POST`, ein Pfadpräfix eines Reverse Proxys funktioniert also ohne Änderung. Der Empfänger prüft den Token und antwortet mit einem JSON-Objekt. Mit `run_id` sind die Zahlen die dieses Laufs. Ohne `run_id` sind es die Summen der Installation.

```json
{
  "format": "bodyhook-status",
  "version": 1,
  "installation_id": "1e2feb89-414c-443c-9027-c4d1c386bbc4",
  "run_id": "5a9d3c7e-2b41-4f68-8e10-7c3d9a1b4e25",
  "batches_stored": 120,
  "batches_processed": 118,
  "batches_pending": 2,
  "batches_failed": 0,
  "samples_saved": 98210,
  "deletions_applied": 14,
  "samples_unusable": { "end_before_start": 3, "date": 1 },
  "last_processed_at": "2030-01-15T19:41:07.512Z",
  "last_error": null
}
```

| Feld | Bedeutung |
|---|---|
| `run_id` | Die `run_id` der Anfrage, oder `null` für die Summen der Installation |
| `batches_stored` | Anzahl der Batches, die der Empfänger für diesen Lauf oder diese Installation gespeichert hat. Ein Batch mit derselben `batch_id` zählt einmal. |
| `batches_processed` | Anzahl dieser Batches, die der Empfänger verarbeitet hat |
| `batches_pending` | `batches_stored` minus `batches_processed`. Ein fehlgeschlagener Batch zählt als ausstehend. |
| `batches_failed` | Anzahl der gespeicherten Batches, die der Empfänger immer wieder versucht und aufgegeben hat und die nicht verarbeitet sind. Wegen Regel 9 ist das `0` oder `1`. Er beschreibt die ganze Warteschlange, in jeder Statusanfrage, auch in einer Anfrage mit `run_id`. |
| `samples_saved` | Anzahl der Samples, die der Empfänger beim Verarbeiten gespeichert oder ersetzt hat |
| `deletions_applied` | Anzahl der Einträge in `deleted`, die der Empfänger verarbeitet hat |
| `samples_unusable` | Für jeden Grund die Anzahl der Samples, die der Empfänger nicht verwenden konnte. Ein Grund ist ein kurzer Code. Er enthält nie einen Wert aus dem Sample. Siehe [Codes der Gründe](#codes-der-gründe). |
| `last_processed_at` | Zeit, zu der der Empfänger den letzten Batch verarbeitet hat, oder `null`, wenn er noch keinen verarbeitet hat |
| `last_error` | Ein kurzer Code für den Grund des fehlgeschlagenen Batches, oder `null`, wenn `batches_failed` `0` ist. Er beschreibt wie `batches_failed` die ganze Warteschlange. Er enthält nie einen Wert aus einem Sample. |

Ein Lauf ist fertig, wenn `batches_pending` `0` ist und die Warteschlange nicht blockiert ist (`batches_failed` ist `0`). Ist `batches_failed` größer als `0`, ist die Warteschlange blockiert und `batches_pending` sinkt nicht mehr. Die App zeigt dann den Fehler und wartet nicht. Das gilt auch, wenn der fehlgeschlagene Batch zu einem anderen Lauf oder zu einer anderen Installation gehört. Ein Lauf, den der Nutzer anhält, ist nach derselben Regel fertig. Setzt die App einen Lauf nach einem Halt fort, schickt sie Batches, die der Empfänger schon gespeichert hat. Diese Batches zählen für den Lauf ihrer ersten Kopie, der fortgesetzte Lauf kann also weniger Batches zeigen, als er geschickt hat. Der Status enthält keine Gesundheitswerte. Für eine `installation_id` oder eine `run_id`, die der Empfänger nicht kennt, sind alle Zahlen `0` und `last_processed_at` ist `null`. Eine Anfrage ohne gültige `installation_id` oder mit ungültiger `run_id` bekommt `400`. Ein falscher Token bekommt `401`. Das Schema der Antwort ist [`schema/bodyhook-status-v1.schema.json`](../schema/bodyhook-status-v1.schema.json).

Der Empfänger behält die Zahlen eines Laufs, solange er die Daten der Installation behält. Ein Neustart setzt sie nicht zurück.

Die App folgt beim `GET` keinen Weiterleitungen, wie beim `POST`. Auf jede Antwort reagiert sie so:

| Status | Bedeutung | Was die App tut |
|---|---|---|
| `200` | Der Status. | Sie zeigt „wird noch verarbeitet“, solange `batches_pending` größer als `0` ist und `batches_failed` `0` ist. Ist `batches_failed` größer als `0`, zeigt sie den Fehler, auch wenn `batches_pending` `0` ist. Sonst zeigt sie das Ergebnis. |
| `400` | Die Anfrage ist falsch. | Sie zeigt einen Fehler der App. |
| `401`, `403` | Der Token ist falsch. | Sie hält an und fragt den Nutzer nach dem Token. |
| `404`, `405` | Der Empfänger hat keinen Status, zum Beispiel ein älterer Empfänger. | Sie zeigt, dass sie das Ergebnis nicht prüfen kann. |
| `408`, `429`, `5xx`, keine Antwort | Der Empfänger ist nicht erreichbar. | Sie fragt später noch einmal. |
| alle anderen | Die URL ist wahrscheinlich falsch. | Sie hält an und zeigt den Fehler. |

### Codes der Gründe

Der Empfänger aus diesem Repository benutzt in `samples_unusable` diese Codes:

| Code | Bedeutung |
|---|---|
| `not_an_object` | Der Eintrag in `samples` ist kein JSON-Objekt. |
| `no_id` | Das Sample hat keine `id`, oder die `id` ist keine UUID in Kleinbuchstaben. |
| `date` | `start` oder `end` ist ein Datum oder eine Zeit, die es nicht gibt, zum Beispiel der 30. Februar. |
| `end_before_start` | `end` liegt vor `start`. |
| `not_storable` | Der Empfänger kann das Sample nicht als JSON schreiben, zum Beispiel weil eine Zahl zu groß ist. |
| `schema:<rule>:<path>` | Das Sample passt nicht zum [JSON-Schema](../schema/bodyhook-v1.schema.json). |

Die letzte Zeile ist eine Gruppe von Codes. `<rule>` ist das Schlüsselwort des Schemas, das nicht erfüllt ist, zum Beispiel `const`, `type`, `pattern` oder `required`. `<path>` ist die Stelle im Sample, mit `/` zwischen den Teilen. `<path>` ist leer, wenn die Regel für das Sample selbst gilt. Zum Beispiel heißt `schema:const:unit`, dass die Einheit falsch ist, und `schema:required:`, dass ein Feld fehlt. Ein Code hat höchstens 200 Zeichen.

Ein Empfänger kann andere Codes schicken. Die App zeigt sie als „anderer Grund“.

## Batch

```json
{
  "format": "bodyhook",
  "version": 1,
  "batch_id": "0b7c1f52-6a0e-4c1b-9d55-2f1f0c7a9e13",
  "run_id": "5a9d3c7e-2b41-4f68-8e10-7c3d9a1b4e25",
  "sent_at": "2030-01-15T17:02:11.250Z",
  "time_zone": "Europe/Berlin",
  "sender": {
    "installation_id": "1e2feb89-414c-443c-9027-c4d1c386bbc4",
    "app_version": "1.0.0",
    "os_version": "27.2"
  },
  "readable_since": { "workout": "2029-12-16T00:00:00.000Z" },
  "samples": [],
  "deleted": [
    { "id": "78e51061-7311-48a3-82ce-6f447ed4d57b", "type": "body_mass" }
  ]
}
```

| Feld | Pflicht | Bedeutung |
|---|---|---|
| `format` | ja | Immer `bodyhook` |
| `version` | ja | Immer `1` |
| `batch_id` | ja | Bleibt gleich, wenn die App denselben Batch noch einmal schickt |
| `run_id` | ja | Neu für jeden Lauf. Bleibt gleich für alle Batches eines Laufs, auch für die Teile eines geteilten Batches. |
| `sent_at` | ja | Zeitpunkt, zu dem die App den Batch erstellt hat |
| `time_zone` | ja | Zeitzone des iPhones zum Zeitpunkt `sent_at` |
| `sender` | ja | `installation_id` ist zufällig. Eine neue Installation der App bekommt eine neue. |
| `readable_since` | nein | Frühestes Datum, das die App lesen kann, je Sample-Typ |
| `samples` | ja | 0 bis 1000 Samples |
| `deleted` | ja | 0 bis 1000 Löschungen, jede mit `id` und `type` |

Alle Zeiten sind in UTC mit Millisekunden. Zeitzonen sind IANA-Namen, zum Beispiel `Europe/Berlin`. Jede ID ist eine UUID in Kleinbuchstaben.

### Erster Start und neue Installation

Nach dem ersten Start schickt die App die Historie, die neuesten Samples zuerst. Zwischen den Batches der Historie können neue Samples kommen. Für das Ende der Historie hat das Format kein Signal. Die App weiß, wann sie den letzten Batch geschickt hat. Dann fragt sie nach dem Status.

Eine neue Installation der App schickt die Historie noch einmal. Der Empfänger ersetzt die Samples, weil jede `id` gleich bleibt. Hat der Nutzer zwischen den beiden Installationen Samples in Apple Health gelöscht, bekommt der Empfänger diese Löschungen nicht.

### Fehlende Daten

In iOS 27 kann der Nutzer die ganze Historie freigeben oder nur einen Teil. `readable_since` enthält jeden Sample-Typ, von dem der Nutzer nur einen Teil freigegeben hat. Ältere Samples kann es geben, die App kann sie aber nicht lesen.

Lehnt der Nutzer einen Sample-Typ ab, sagt iOS das der App nicht. Ein Typ ohne Samples hat deshalb zwei mögliche Ursachen: Es gibt keine Daten, oder die App hat keine Freigabe.

## Sample

Diese Felder sind bei allen Typen gleich:

| Feld | Pflicht | Bedeutung |
|---|---|---|
| `id` | ja | UUID aus Apple Health |
| `type` | ja | Siehe die folgenden Tabellen. Alle Typen bestehen aus Kleinbuchstaben, Ziffern und `_`. |
| `start`, `end` | ja | Bei einer einzelnen Messung können beide Zeiten gleich sein. |
| `time_zone` | nein | Zeitzone des Samples, falls Apple Health sie enthält |
| `user_entered` | nein | `true`, wenn der Nutzer den Wert eingetippt hat |
| `source` | ja | `name` und `bundle_id` der App oder des Geräts, von dem das Sample stammt. `version` und `product_type` (zum Beispiel `Watch7,5`) sind optional. |

`source.name` kann den Namen einer Person enthalten, zum Beispiel im Namen einer Apple Watch. Entferne ihn, bevor du Daten weitergibst.

### Messwerte

Ein Messwert hat `value` und `unit`. Jeder Typ hat immer dieselbe Einheit.

| `type` | Apple Health | `unit` | Bedeutung |
|---|---|---|---|
| `hrv_sdnn` | `HKQuantityTypeIdentifierHeartRateVariabilitySDNN` | `ms` | Herzfrequenzvariabilität als SDNN |
| `heart_rate` | `HKQuantityTypeIdentifierHeartRate` | `count/min` | Herzfrequenz |
| `resting_heart_rate` | `HKQuantityTypeIdentifierRestingHeartRate` | `count/min` | Ruhepuls |
| `respiratory_rate` | `HKQuantityTypeIdentifierRespiratoryRate` | `count/min` | Atemzüge pro Minute |
| `heart_rate_recovery_1min` | `HKQuantityTypeIdentifierHeartRateRecoveryOneMinute` | `count/min` | Abfall der Herzfrequenz in der ersten Minute nach der Belastung |
| `sleeping_wrist_temperature` | `HKQuantityTypeIdentifierAppleSleepingWristTemperature` | `degC` | Handgelenkstemperatur im Schlaf |
| `active_energy` | `HKQuantityTypeIdentifierActiveEnergyBurned` | `kcal` | Aktive Energie zwischen `start` und `end` |
| `vo2max` | `HKQuantityTypeIdentifierVO2Max` | `mL/kg/min` | Geschätzte maximale Sauerstoffaufnahme |
| `body_mass` | `HKQuantityTypeIdentifierBodyMass` | `kg` | Körpergewicht |
| `workout_effort` | `HKQuantityTypeIdentifierWorkoutEffortScore` | `score` | Anstrengung, die der Nutzer für ein Workout eingetragen hat |
| `workout_effort_estimated` | `HKQuantityTypeIdentifierEstimatedWorkoutEffortScore` | `score` | Anstrengung, die Apple für ein Workout geschätzt hat |

Apple Health kann viele Messungen in einem Sample zusammenfassen. Dann enthält `points` jede Messung, mit `offset_s` in Sekunden nach `start`. Bei `active_energy` ist `value` die Summe der Punkte. Bei `heart_rate` ist es der Durchschnitt.

Die Einheit `score` heißt in HealthKit `appleEffortScore`. Die beiden Anstrengungstypen haben das optionale Feld `workout_id`, die `id` des Workouts. Findet die App die Verknüpfung erst später, schickt sie das Sample noch einmal mit derselben `id`. Dieser Teil ist geplant, aber nicht mit echten Daten getestet.

### Herzschläge

| `type` | Apple Health |
|---|---|
| `heartbeat_series` | `HKHeartbeatSeriesSample` |

`beats` enthält den Zeitpunkt jedes Herzschlags in Sekunden nach `start`. `gaps` enthält den Index jedes Schlags, der nach einer Lücke in der Aufzeichnung kommt. Der erste Index ist 0.

```json
{ "beats": [0.0, 1.021, 2.064, 3.07, 5.112, 6.15], "gaps": [4] }
```

In diesem Beispiel hat die Aufzeichnung zwischen 3.07 und 5.112 eine Lücke, dort können Schläge fehlen. Berechne zwischen diesen beiden Schlägen keinen Abstand. Aus den anderen Abständen kannst du RMSSD berechnen.

Apple Health verknüpft eine Serie nicht mit einem `hrv_sdnn`-Sample. Benutze die Zeiten: Die beiden Samples überschneiden sich.

### Schlaf

| `type` | Apple Health |
|---|---|
| `sleep` | `HKCategoryTypeIdentifierSleepAnalysis` |

Jedes Sample ist ein Abschnitt einer Nacht. `stage` hat einen dieser Werte: `in_bed`, `awake`, `asleep_unspecified`, `asleep_core`, `asleep_deep`, `asleep_rem`.

iPhone und Watch können Samples für dieselbe Nacht schreiben. Diese Samples können sich überschneiden, zähl also nicht alle Zeiten zusammen. Bilde die Blöcke für jede Quelle einzeln. Wo sich Blöcke zweier Quellen überlappen, nimm einen davon (Regel: [Übersicht der Scores](scores/README.de.md#hauptschlaf)).

### Workouts

| `type` | Apple Health |
|---|---|
| `workout` | `HKWorkout` |

| Feld | Pflicht | Bedeutung |
|---|---|---|
| `activity` | ja | Name der Aktivität, zum Beispiel `hiking` oder `traditional_strength_training`. Kennt die App den Code nicht, steht dort `unknown`. |
| `activity_code` | ja | Zahl aus `HKWorkoutActivityType`, zum Beispiel `24` |
| `duration_s` | ja | Dauer in Sekunden ohne Pausen |
| `indoor` | nein | `true` oder `false`, falls die Quelle es geschrieben hat |
| `active_energy_kcal` | nein | Aktive Energie des Workouts |
| `distance_m` | nein | Strecke in Metern |
| `elevation_ascended_m` | nein | Höhenmeter aufwärts |
| `elevation_descended_m` | nein | Höhenmeter abwärts |

Viele Workouts haben nicht alle optionalen Felder. Fehlende Höhenmeter bedeuten nicht 0 Meter. `indoor` ist nicht zuverlässig, weil manche Apps einen falschen Wert schreiben.

## Daten, die die App nie schickt

Die App liest keine Koordinaten, keine Gesundheitsakten, keine EKGs und keine Medikamente. Scores schickt sie nicht. Die berechnet ein Empfänger aus den Samples.

## Versionen

Die App kann ohne neue Version Felder und Sample-Typen hinzufügen. Ändert sich die Bedeutung eines Felds, fällt ein Feld weg oder bekommt `stage` einen neuen Wert, erhöht sich `version`.
