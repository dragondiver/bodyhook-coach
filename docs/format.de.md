# Datenformat von Bodyhook, Version 1

[English](format.md)

Stand: Entwurf. Bis zum ersten Release der App kann sich das Format ändern.

Dieses Dokument beschreibt, was die Bodyhook-App schickt und wie ein Empfänger antworten muss. Das [JSON-Schema](../schema/bodyhook-v1.schema.json) enthält dieselben Regeln für ein Programm. [`examples/batch.json`](../examples/batch.json) ist ein vollständiger Batch mit erfundenen Werten.

## Begriffe

| Begriff | Bedeutung |
|---|---|
| App | Die Bodyhook-App auf dem iPhone |
| Empfänger | Das Programm unter der URL, die der Nutzer in der App einträgt |
| Sample | Ein Eintrag aus Apple Health, zum Beispiel ein Herzfrequenzwert oder ein Workout |
| Batch | Ein JSON-Objekt mit Samples und Löschungen |

## Anfrage

Die App schickt jeden Batch über HTTPS:

```http
POST /dein/pfad HTTP/1.1
Authorization: Bearer <token>
Content-Type: application/json; charset=utf-8
```

Der Nutzer trägt URL und Token in der App ein. Die App folgt keinen Weiterleitungen, denn eine Weiterleitung kann den Token an einen anderen Server schicken.

## Antwort

Die App schickt immer nur einen Batch auf einmal. Den nächsten schickt sie erst, wenn der Empfänger mit `200` geantwortet hat.

| Status | Bedeutung | Was die App tut |
|---|---|---|
| `200` | Der Empfänger hat den ganzen Batch gespeichert. | Sie schickt den nächsten Batch. |
| `400` | Der Empfänger kann den Batch nicht lesen, oder er kennt die Version nicht. | Sie hält an und zeigt den Fehler. |
| `401`, `403` | Der Token ist falsch. | Sie hält an und fragt den Nutzer nach dem Token. |
| `413` | Der Batch ist zu groß. | Sie teilt den Batch und schickt die Teile. Jeder Teil hat eine neue `batch_id`. Ist ein einzelnes Sample zu groß, hält sie an und zeigt den Fehler. |
| `408`, `429`, `5xx`, keine Antwort | Der Empfänger ist nicht erreichbar. | Sie schickt denselben Batch später noch einmal. |
| alle anderen | Die URL ist wahrscheinlich falsch. | Sie hält an und zeigt den Fehler. |

Den Body einer `200`-Antwort ignoriert die App. Bei einem Fehler kann der Empfänger `{"error": "Text"}` schicken, und die App zeigt den Text.

## Regeln für einen Empfänger

1. Speichere den Batch, bevor du mit `200` antwortest. Die App schickt diese Samples nicht noch einmal.
2. Benutze die `id` des Samples als Schlüssel. Kommt ein Sample mit derselben `id` noch einmal, ersetze das gespeicherte Sample.
3. Suche mit `batch_id` nicht nach Duplikaten. Sie ist nur für Logs da.
4. Verarbeite zuerst `samples`, dann `deleted`. Steht eine `id` zweimal in `samples`, gilt das letzte Sample.
5. Entferne jedes Sample, dessen `id` in `deleted` steht. Hast du das Sample nicht, ignoriere die Löschung.
6. Ignoriere Felder und Sample-Typen, die du nicht kennst.
7. Kannst du ein Sample nicht verwenden, zum Beispiel weil `end` vor `start` liegt, schreib es ins Log und mach weiter. Antworte mit `200`. Ist schon ein Sample mit derselben `id` gespeichert, behalte das gespeicherte Sample.
8. Antworte nur dann mit `400`, wenn das JSON nicht lesbar ist oder `format` oder `version` falsch ist. Nach einem `400` schickt die App keine Daten mehr, bis der Nutzer sie wieder startet.

## Batch

```json
{
  "format": "bodyhook",
  "version": 1,
  "batch_id": "0b7c1f52-6a0e-4c1b-9d55-2f1f0c7a9e13",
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
| `sent_at` | ja | Zeitpunkt, zu dem die App den Batch erstellt hat |
| `time_zone` | ja | Zeitzone des iPhones zum Zeitpunkt `sent_at` |
| `sender` | ja | `installation_id` ist zufällig. Eine neue Installation der App bekommt eine neue. |
| `readable_since` | nein | Frühestes Datum, das die App lesen kann, je Sample-Typ |
| `samples` | ja | 0 bis 1000 Samples |
| `deleted` | ja | 0 bis 1000 Löschungen, jede mit `id` und `type` |

Alle Zeiten sind in UTC mit Millisekunden. Zeitzonen sind IANA-Namen, zum Beispiel `Europe/Berlin`. Jede ID ist eine UUID in Kleinbuchstaben.

### Erster Start und neue Installation

Nach dem ersten Start schickt die App die Historie, die neuesten Samples zuerst. Zwischen den Batches der Historie können neue Samples kommen. Für das Ende der Historie hat das Format kein Signal.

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

iPhone und Watch können Samples für dieselbe Nacht schreiben. Diese Samples können sich überschneiden, zähl also nicht alle Zeiten zusammen. Wähle für jede Nacht eine Quelle.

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
