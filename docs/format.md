# Bodyhook data format, version 1

[Deutsch](format.de.md)

Status: draft. The format can change until the first release of the app.

This document tells you what the Bodyhook app sends and how a receiver must reply. The [JSON schema](../schema/bodyhook-v1.schema.json) contains the same rules for a program. [`examples/batch.json`](../examples/batch.json) is a full batch with invented values.

## Terms

| Term | Meaning |
|---|---|
| app | The Bodyhook app on the iPhone |
| receiver | The program at the URL that the user enters in the app |
| sample | One entry from Apple Health, for example one heart rate or one workout |
| batch | One JSON object with samples and deletions |

## Request

The app sends each batch with HTTPS:

```http
POST /your/path HTTP/1.1
Authorization: Bearer <token>
Content-Type: application/json; charset=utf-8
```

The user enters the URL and the token in the app. The app does not obey redirects, because a redirect can send the token to a different server.

## Reply

The app sends one batch at a time. It sends the next batch only after the receiver replies with `200`.

| Status | Meaning | What the app does |
|---|---|---|
| `200` | The receiver saved the full batch. | It sends the next batch. |
| `400` | The batch is not valid, or the receiver does not know the version. | It stops and shows the error. |
| `401`, `403` | The token is incorrect. | It stops and asks the user for the token. |
| `413` | The batch is too large. | It divides the batch and sends the parts. |
| `429`, `5xx`, no reply | The receiver is not available. | It sends the same batch again later. |

The app ignores the body of a `200` reply. For an error, the receiver can send `{"error": "text"}`, and the app shows the text.

## Rules for a receiver

1. Save the full batch before you reply with `200`. The app does not send these samples again.
2. Use `id` as the key. If a sample with the same `id` arrives again, replace the saved sample.
3. Remove each sample that is in `deleted`. If you do not have the sample, ignore the deletion.
4. Ignore fields and sample types that you do not know.
5. If `version` is not `1`, reply with `400`.

## Batch

```json
{
  "format": "bodyhook",
  "version": 1,
  "batch_id": "cd613e30-d8f1-4adf-91b7-584a2265b1f5",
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

| Field | Required | Meaning |
|---|---|---|
| `format` | yes | Always `bodyhook` |
| `version` | yes | Always `1` |
| `batch_id` | yes | Stays the same when the app sends the batch again |
| `sent_at` | yes | Time at which the app made the batch |
| `time_zone` | yes | Time zone of the iPhone at `sent_at` |
| `sender` | yes | `installation_id` is random. A new installation of the app gets a new one. |
| `readable_since` | no | Earliest date that the app can read, for each sample type |
| `samples` | yes | 0 to 1000 samples |
| `deleted` | yes | 0 to 1000 deletions, each with `id` and `type` |

All times are in UTC with milliseconds. Time zones are IANA names, for example `Europe/Berlin`. Each ID is a UUID in lowercase letters.

### Missing data

In iOS 27, the user can share the full history or only a part of it. `readable_since` contains each sample type for which the user shared only a part. Samples before that date can exist, but the app cannot read them.

If the user refuses a sample type, iOS does not tell the app. As a result, a type without samples has two possible causes: there is no data, or the app has no permission.

## Sample

These fields are the same for all types:

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | UUID from Apple Health |
| `type` | yes | See the subsequent tables |
| `start`, `end` | yes | For a single measurement, the two times can be equal. |
| `time_zone` | no | Time zone of the sample, if Apple Health contains it |
| `user_entered` | no | `true` if the user typed the value |
| `source` | yes | `name` and `bundle_id` of the app or device that wrote the sample. `version` and `product_type` (for example `Watch7,5`) are optional. |

`source.name` can contain the name of a person, for example in the name of an Apple Watch. Remove it before you share data.

### Measurements

A measurement has a `value` and a `unit`. Each type always has the same unit.

| `type` | Apple Health | `unit` | Meaning |
|---|---|---|---|
| `hrv_sdnn` | `HKQuantityTypeIdentifierHeartRateVariabilitySDNN` | `ms` | Heart rate variability as SDNN |
| `heart_rate` | `HKQuantityTypeIdentifierHeartRate` | `count/min` | Heart rate |
| `resting_heart_rate` | `HKQuantityTypeIdentifierRestingHeartRate` | `count/min` | Resting heart rate |
| `respiratory_rate` | `HKQuantityTypeIdentifierRespiratoryRate` | `count/min` | Breaths per minute |
| `heart_rate_recovery_1min` | `HKQuantityTypeIdentifierHeartRateRecoveryOneMinute` | `count/min` | Decrease of the heart rate in the first minute after exercise |
| `sleeping_wrist_temperature` | `HKQuantityTypeIdentifierAppleSleepingWristTemperature` | `degC` | Wrist temperature during sleep |
| `active_energy` | `HKQuantityTypeIdentifierActiveEnergyBurned` | `kcal` | Active energy between `start` and `end` |
| `vo2max` | `HKQuantityTypeIdentifierVO2Max` | `mL/kg/min` | Estimated maximum oxygen uptake |
| `body_mass` | `HKQuantityTypeIdentifierBodyMass` | `kg` | Body weight |
| `workout_effort` | `HKQuantityTypeIdentifierWorkoutEffortScore` | `score` | Effort that the user entered for a workout |
| `workout_effort_estimated` | `HKQuantityTypeIdentifierEstimatedWorkoutEffortScore` | `score` | Effort that Apple estimated for a workout |

Apple Health can put many measurements into one sample. Then `points` contains each measurement, with `offset_s` in seconds after `start`. For `active_energy`, `value` is the sum of the points. For `heart_rate`, it is the average.

The two effort types have the optional field `workout_id`, the `id` of the workout. If the user connects the effort to a workout later, the app sends the sample again with the same `id`.

### Heartbeats

| `type` | Apple Health |
|---|---|
| `heartbeat_series` | `HKHeartbeatSeriesSample` |

`beats` contains the time of each heartbeat in seconds after `start`. `gaps` contains the index of each beat that comes after a gap in the recording. The first index is 0.

```json
{ "beats": [0.0, 1.021, 2.064, 3.07, 5.112, 6.15], "gaps": [4] }
```

In this example, the recording has a gap between 3.07 and 5.112, and beats can be missing there. Do not calculate an interval between these two beats. From the other intervals you can calculate RMSSD.

Apple Health has no link between a series and an `hrv_sdnn` sample. Use the times: the two samples overlap.

### Sleep

| `type` | Apple Health |
|---|---|
| `sleep` | `HKCategoryTypeIdentifierSleepAnalysis` |

Each sample is one part of a night. `stage` is one of these values: `in_bed`, `awake`, `asleep_unspecified`, `asleep_core`, `asleep_deep`, `asleep_rem`.

An iPhone and a watch can write samples for the same night. These samples can overlap, so do not add all durations. Select one source for each night.

### Workouts

| `type` | Apple Health |
|---|---|
| `workout` | `HKWorkout` |

| Field | Required | Meaning |
|---|---|---|
| `activity` | yes | Name of the activity, for example `hiking` or `traditional_strength_training`. It is `unknown` if the app does not know the code. |
| `activity_code` | yes | Number from `HKWorkoutActivityType`, for example `24` |
| `duration_s` | yes | Duration in seconds without pauses |
| `indoor` | no | `true` or `false`, if the source wrote it |
| `active_energy_kcal` | no | Active energy of the workout |
| `distance_m` | no | Distance in meters |
| `elevation_ascended_m` | no | Meters up |
| `elevation_descended_m` | no | Meters down |

Many workouts do not have all the optional fields. A missing elevation does not mean 0 meters. `indoor` is not reliable, because some apps write an incorrect value.

## Data that the app never sends

The app does not read coordinates, clinical records, ECGs or medications. It does not send scores. A receiver calculates them from the samples.

## Versions

The app can add fields and sample types without a new version. If the meaning of a field changes or a field goes away, `version` increases.
