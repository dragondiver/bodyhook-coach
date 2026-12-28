# Bodyhook data format, version 1

[Deutsch](format.de.md)

Status: draft. The format can change until the first release of the app.

This document tells you what the Bodyhook app sends and how a receiver must reply. The [JSON schema](../schema/bodyhook-v1.schema.json) contains the same rules for a program. [`examples/batch.json`](../examples/batch.json) is a full batch with invented values. [`examples/status.json`](../examples/status.json) is a status reply.

## Terms

| Term | Meaning |
|---|---|
| app | The Bodyhook app on the iPhone |
| receiver | The program at the URL that the user enters in the app |
| sample | One entry from Apple Health, for example one heart rate or one workout |
| batch | One JSON object with samples and deletions |
| stored | The receiver has the batch on disk. It has not checked the samples. |
| processed | The receiver has checked the samples of the batch and applied the samples and deletions. |

## Request

The app sends each batch with HTTPS:

```http
POST /your/path HTTP/1.1
Authorization: Bearer <token>
Content-Type: application/json; charset=utf-8
```

The app asks for the state of processing with a `GET` to the same URL (see [Status](#status)).

The user enters the URL and the token in the app. The app does not obey redirects, because a redirect can send the token to a different server.

## Reply

The app sends one batch at a time. It sends the next batch only after the receiver replies with `200`. `200` means that the receiver stored the batch. It does not mean that the receiver checked the samples. The receiver processes stored batches later (see [Processing](#processing)).

| Status | Meaning | What the app does |
|---|---|---|
| `200` | The receiver stored the full batch. | It sends the next batch. |
| `400` | The receiver cannot read the batch, or it does not know the version. | It stops and shows the error. |
| `401`, `403` | The token is incorrect. | It stops and asks the user for the token. |
| `413` | The batch is too large. | It divides the batch and sends the parts. Each part has a new `batch_id`. If one sample is too large, it stops and shows the error. |
| `408`, `429`, `5xx`, no reply | The receiver is not available, or it cannot store more batches (rule 11). | It sends the same batch again later. It waits as long as `Retry-After` says, or else as long as its own wait time. It does not give up early, because a slow receiver can stay full for a long time. |
| all others | The URL is probably incorrect. | It stops and shows the error. |

The app ignores the body of a `200` reply. The unusable samples do not appear in this reply. The app reads them from the status. For an error, the receiver can send `{"error": "text"}`, and the app shows the text.

## Rules for a receiver

1. Save the batch before you reply with `200`. The app does not send these samples again. A stored batch survives a restart of the receiver.
2. Use the `id` of the sample as the key. If a sample with the same `id` arrives again, replace the saved sample.
3. Use `batch_id` only to recognize a batch that you stored already. `batch_id` is valid for one `installation_id`. If the same pair arrives again, reply with `200` and do not store the batch a second time. The batch keeps its place in the order (rule 9). It keeps the `run_id` of its first copy. A copy from another run does not move the batch. It counts for the run of its first copy. Keep each `batch_id` of an installation. Keep it as long as you keep the data of this installation. This includes the time after you delete the raw batch. Do not use `batch_id` to find duplicate samples.
4. When you process a batch, process `samples` first, then `deleted`. If an `id` is in `samples` two times, the last sample applies.
5. Remove each sample whose `id` is in `deleted`. If you do not have the sample, ignore the deletion.
6. Ignore fields and sample types that you do not know.
7. If you cannot use a sample, for example because `end` is before `start`, write it to the log and continue. Count it in the status with a reason (see [Status](#status)). The batch is still processed. If a sample with the same `id` is already saved, keep the saved sample. A sample that you cannot use never changes the reply to the `POST`.
8. Before you reply with `200`, check only this:
   - the token, before you read the body
   - the size of the body
   - that the JSON is readable
   - that `format` and `version` are correct
   - that `samples` and `deleted` are lists

   Reply with `400` if the JSON is not readable, or if `format` or `version` is incorrect. After a `400`, the app sends no more data until the user starts it again. Check each sample when you process the batch.
9. Process stored batches in the order in which they arrived, one after the other. A deletion in a later batch must come after the sample that it deletes. If processing a batch fails, try it again. Do not process a later batch before it. If it keeps failing, stop the queue and report it in the status (see [Processing](#processing)).
10. Answer the status request at any time, also while you process batches (see [Status](#status)).
11. If you cannot store more batches, reply with `503` and the header `Retry-After`. The reason can be a full disk or your limit for stored batches. Store nothing from this batch. The app sends the batch again later.

## Processing

The receiver stores a batch, replies with `200` and processes it later. The processing can take much longer than the transfer. The app does not wait for it. It sends all batches first, and then it asks for the status. It can ask at any time, also hours later.

The app shows that processing is still going on until the status says that nothing is pending. Then it shows the result. The result is the one of the run that the app asked for.

A run is all batches that the app sends after one start by the user. Each batch of a run has the same `run_id`. The receiver processes all batches in one order, also those of different runs (rule 9). A run can wait for an older run.

If the receiver restarts, it keeps each stored batch. It continues with the first batch that it did not process.

If processing a batch fails, for example because of a database error, the receiver tries the batch again. It does not process a later batch before this batch (rule 9). If the batch keeps failing, the receiver gives up trying and the queue stops. The status then shows `batches_failed` and `last_error`. The app does not wait for ever. It shows that the receiver cannot process the batches and that the user must check the receiver.

## Status

The app sends a `GET` to the URL that the user entered, with the same `Authorization` header, and adds the query parameter `installation_id`. For the result of one run, it adds `run_id` too. The URL stays the one of the `POST`, so a path prefix of a reverse proxy works without a change. The receiver checks the token and replies with one JSON object. With `run_id`, the numbers are the ones of this run. Without `run_id`, they are the totals of the installation.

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

| Field | Meaning |
|---|---|
| `run_id` | The `run_id` of the request, or `null` for the totals of the installation |
| `batches_stored` | Number of batches that the receiver stored for this run or installation. A batch with the same `batch_id` counts once. |
| `batches_processed` | Number of these batches that the receiver processed |
| `batches_pending` | `batches_stored` minus `batches_processed`. A failed batch counts as pending. |
| `batches_failed` | Number of stored batches that the receiver tried again and again and gave up, and that are not processed. Because of rule 9, this is `0` or `1`. It describes the whole queue, in each status request, also in a request with `run_id`. |
| `samples_saved` | Number of samples that the receiver saved or replaced while it processed |
| `deletions_applied` | Number of entries in `deleted` that the receiver processed |
| `samples_unusable` | For each reason, the number of samples that the receiver could not use. A reason is a short code. It never contains a value from the sample. See [Reason codes](#reason-codes). |
| `last_processed_at` | Time at which the receiver processed the last batch, or `null` if it processed none |
| `last_error` | A short code for the reason of the failed batch, or `null` if `batches_failed` is `0`. It describes the whole queue like `batches_failed`. It never contains a value from a sample. |

A run is complete when `batches_pending` is `0` and the queue is not blocked (`batches_failed` is `0`). If `batches_failed` is greater than `0`, the queue is blocked and `batches_pending` does not go down. The app then shows the error and does not wait. This is also true when the failed batch belongs to another run or to another installation. A run that the user stops is complete under the same rule. A run that the app resumes after a stop sends batches that the receiver stored already. These batches count for the run of their first copy, so the resumed run can show fewer batches than it sent. The status contains no health values. For an `installation_id` or a `run_id` that the receiver does not know, all numbers are `0` and `last_processed_at` is `null`. A request without a valid `installation_id`, or with an invalid `run_id`, gets `400`. A wrong token gets `401`. The schema of the reply is [`schema/bodyhook-status-v1.schema.json`](../schema/bodyhook-status-v1.schema.json).

The receiver keeps the numbers of a run as long as it keeps the data of the installation. A restart does not reset them.

The app does not obey redirects on the `GET`, as for the `POST`. It reacts to each reply like this:

| Status | Meaning | What the app does |
|---|---|---|
| `200` | The status. | It shows "still processing" while `batches_pending` is greater than `0` and `batches_failed` is `0`. If `batches_failed` is greater than `0`, it shows the error, also when `batches_pending` is `0`. Else it shows the result. |
| `400` | The request is incorrect. | It shows an error of the app. |
| `401`, `403` | The token is incorrect. | It stops and asks the user for the token. |
| `404`, `405` | The receiver has no status, for example an older receiver. | It shows that it cannot check the result. |
| `408`, `429`, `5xx`, no reply | The receiver is not available. | It asks again later. |
| all others | The URL is probably incorrect. | It stops and shows the error. |

### Reason codes

The receiver of this repository uses these codes in `samples_unusable`:

| Code | Meaning |
|---|---|
| `not_an_object` | The entry in `samples` is not a JSON object. |
| `no_id` | The sample has no `id`, or the `id` is not a UUID in lowercase letters. |
| `date` | `start` or `end` is a date or time that does not exist, for example February 30. |
| `end_before_start` | `end` is before `start`. |
| `not_storable` | The receiver cannot write the sample as JSON, for example because a number is too large. |
| `schema:<rule>:<path>` | The sample does not match the [JSON schema](../schema/bodyhook-v1.schema.json). |

The last line is a group of codes. `<rule>` is the keyword of the schema that failed, for example `const`, `type`, `pattern` or `required`. `<path>` is the place in the sample, with `/` between the parts. It is empty if the rule applies to the sample itself. For example, `schema:const:unit` means an incorrect unit, and `schema:required:` means a missing field. A code has at most 200 characters.

A receiver can send other codes. The app shows them as "other reason".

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

| Field | Required | Meaning |
|---|---|---|
| `format` | yes | Always `bodyhook` |
| `version` | yes | Always `1` |
| `batch_id` | yes | Stays the same when the app sends the same batch again |
| `run_id` | yes | New for each run. Stays the same for all batches of a run, also for the parts of a divided batch. |
| `sent_at` | yes | Time at which the app made the batch |
| `time_zone` | yes | Time zone of the iPhone at `sent_at` |
| `sender` | yes | `installation_id` is random. A new installation of the app gets a new one. |
| `readable_since` | no | Earliest date that the app can read, for each sample type |
| `samples` | yes | 0 to 1000 samples |
| `deleted` | yes | 0 to 1000 deletions, each with `id` and `type` |

All times are in UTC with milliseconds. Time zones are IANA names, for example `Europe/Berlin`. Each ID is a UUID in lowercase letters.

### First start and new installation

After the first start, the app sends the history, the newest samples first. New samples can arrive between the batches of the history. The format has no signal for the end of the history. The app knows when it has sent the last batch. It then asks for the status.

A new installation of the app sends the history again. The receiver replaces the samples, because each `id` stays the same. If the user deleted samples in Apple Health between the two installations, the receiver does not get these deletions.

### Missing data

In iOS 27, the user can share the full history or only a part of it. `readable_since` contains each sample type for which the user shared only a part. Samples before that date can exist, but the app cannot read them.

If the user refuses a sample type, iOS does not tell the app. As a result, a type without samples has two possible causes: there is no data, or the app has no permission.

## Sample

These fields are the same for all types:

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | UUID from Apple Health |
| `type` | yes | See the subsequent tables. All types have lowercase letters, digits and `_`. |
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

The unit `score` is `appleEffortScore` in HealthKit. The two effort types have the optional field `workout_id`, the `id` of the workout. If the app finds the connection only later, it sends the sample again with the same `id`. This part is planned, but not tested with real data.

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

An iPhone and a watch can write samples for the same night. These samples can overlap, so do not add all durations. Build the blocks for each source. Where blocks of two sources overlap, use one of them (rule: [scores overview](scores/README.md#main-sleep)).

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

The app can add fields and sample types without a new version. If the meaning of a field changes, a field goes away or `stage` gets a new value, `version` increases.
