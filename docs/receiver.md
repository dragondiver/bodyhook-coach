# Receiver

[Deutsch](receiver.de.md)

Status: draft. The receiver can change until the first release of the app.

The receiver takes the batches of the Bodyhook app and saves them in a SQLite database. It follows the rules in the [data format](format.md). It does not calculate scores when a batch arrives. The [MCP server](mcp.md) in the same process calculates them when a client asks.

The receiver works in two steps. First it stores each batch as it arrived and replies with `200`. Then a worker processes the stored batches, one after the other. The app asks for the state of processing with a status request.

The receiver speaks plain HTTP. It does not do TLS. The app sends each batch with HTTPS, so put a reverse proxy with a certificate in front of the receiver, for example Caddy or nginx. The token is in each request, so never publish the receiver without TLS.

## Start with Docker

You need Docker with Compose, and `openssl` for the token.

1. Make a token and save it in the file `.env` next to `compose.yaml`. Compose reads this file. Git ignores it, and only you can read it. The app needs the same token.

   ```sh
   echo "BODYHOOK_TOKEN=$(openssl rand -hex 32)" > .env
   chmod 600 .env
   ```

   If another program uses port 8000, add a free port to the file. Use this port in steps 3 and 4. Only Compose reads `BODYHOOK_PORT`. The receiver does not, and the port inside the container stays 8000.

   ```sh
   echo "BODYHOOK_PORT=8767" >> .env
   ```

2. Build the image and start the receiver.

   ```sh
   docker compose up -d --build
   ```

3. Check that it runs.

   ```sh
   curl http://127.0.0.1:8000/health
   ```

   The reply is `{"status":"ok"}`.

4. Send the example batch.

   ```sh
   curl -X POST http://127.0.0.1:8000/ingest \
     -H "Authorization: Bearer $(grep '^BODYHOOK_TOKEN=' .env | cut -d= -f2)" \
     -H "Content-Type: application/json" \
     --data-binary @examples/batch.json
   ```

   The reply is `{"stored":true}`. If you send the same file again, the reply is the same and the receiver stores nothing new.

5. Ask for the status. The receiver processes the batch in the background, so wait a moment. The `installation_id` is the one in `examples/batch.json`.

   ```sh
   curl "http://127.0.0.1:8000/ingest?installation_id=ad45f23d-3b1a-41df-987f-d2803bab6c39" \
     -H "Authorization: Bearer $(grep '^BODYHOOK_TOKEN=' .env | cut -d= -f2)"
   ```

   The reply has `"batches_pending":0` when the receiver has processed the batch.

6. Look at the samples.

   ```sh
   docker compose exec receiver python -c "import sqlite3; print(sqlite3.connect('/data/bodyhook.sqlite3').execute('SELECT type, count(*) FROM samples GROUP BY type').fetchall())"
   ```

The container runs as a user without root rights. The database is in the volume `data`, mounted at `/data`. It stays when you restart or rebuild the container. Compose binds the port to `127.0.0.1`, so only this computer can reach it. Your reverse proxy sends the requests to this port.

Docker keeps at most three log files of 10 MB each for the receiver.

Give the reverse proxy its own time limits for connections and for request headers. The receiver closes a request only if it has the headers and the body takes too long (see `408` below). It does not close idle connections that have sent no complete request.

To stop the receiver, run `docker compose down`. Add `-v` only if you want to delete the database.

## Start without Docker

You need [uv](https://docs.astral.sh/uv/).

```sh
export BODYHOOK_TOKEN=$(openssl rand -hex 32)
uv sync
uv run pybabel compile -d src/bodyhook_coach/locale
uv run uvicorn --factory bodyhook_coach.app:create_app --port 8000
```

The `compile` step builds the German texts. Git does not contain the compiled files. The variable lives only in this shell. Set it again in a new shell, or put it in the unit file of your service.

Run one process, and never use `--workers N`. Each process starts its own worker, and two workers on the same queue break the order of [rule 9](format.md#rules-for-a-receiver).

## Settings

The receiver reads environment variables.

| Variable | Default | Meaning |
|---|---|---|
| `BODYHOOK_TOKEN` | none | Required. The receiver does not start without it, or with fewer than 32 characters. It must not contain spaces or non-ASCII characters. |
| `BODYHOOK_DB` | `bodyhook.sqlite3` | Path of the SQLite file. The Docker image sets `/data/bodyhook.sqlite3`. |
| `BODYHOOK_MAX_BODY_MB` | `20` | Largest body that the receiver reads, in megabytes. |
| `BODYHOOK_MAX_PENDING_MB` | `2048` | Largest total size of the stored batches that wait for processing, in megabytes. If a new batch does not fit, the receiver replies with `503`. |
| `BODYHOOK_PROFILE` | `profile.local.toml` | Path of the [profile](profile.md) file. The receiver does not read it. The [MCP server](mcp.md) does. |

The [MCP server](mcp.md#settings) has more variables. All are optional.

The default of `BODYHOOK_MAX_PENDING_MB` holds the full history of a long-time user. About 2.3 million samples are about 0.8 GB as batches. The limit leaves room on an SD card of 32 GB. Lower it if the card is small. Each batch that the receiver has processed does not count.

## Endpoints

`POST /ingest` takes a batch. `GET /ingest` gives the status. `GET /health` replies with `200` if the database works. It needs no token and shows no data. With a sign-in for MCP, the same process also has [`/mcp`](mcp.md).

### POST /ingest

The receiver checks the token, the size of the body, that the JSON is readable, `format`, `version`, that `samples` and `deleted` are lists, and that `batch_id`, `run_id` and `sender.installation_id` are UUIDs in lowercase letters. It does not check the samples. It stores the body as it arrived and replies. The reply is `{"stored":true}`.

| Status | When |
|---|---|
| `200` | The receiver stored the batch. The disk has the data. It also replies with `200` if it stored a batch with this `batch_id` for this `installation_id` before. It stores nothing new then. |
| `400` | The body is not JSON in UTF-8, `format` is not `bodyhook`, `version` is not `1`, `samples` or `deleted` is not a list, or `batch_id`, `run_id` or `sender.installation_id` is missing or is not a UUID. |
| `401` | The token is missing or incorrect. The receiver checks it before it reads the body. |
| `408` | The receiver did not get the whole body within 60 seconds. The app sends the batch again later. |
| `413` | The body is larger than `BODYHOOK_MAX_BODY_MB`, with or without `Content-Length`, or `samples` or `deleted` has more than 1000 entries. |
| `503` | The receiver cannot store the batch. The database does not work, for example because the disk is full, or the stored batches that wait for processing reach `BODYHOOK_MAX_PENDING_MB`. The reply has the header `Retry-After` with the number of seconds (60). The receiver stored nothing from this batch. |

### GET /ingest

The query has `installation_id` and, optional, `run_id`. Each is a UUID in lowercase letters. The reply is the status of the [data format](format.md#status). With `run_id`, the numbers are the ones of this run. Without it, they are the totals of the installation. The reply has counts and no health values. The [schema](../schema/bodyhook-status-v1.schema.json) describes it.

| Status | When |
|---|---|
| `200` | The status. For an unknown `installation_id` or `run_id`, all numbers are `0`. |
| `400` | `installation_id` is missing or is not a UUID, or `run_id` is not a UUID. |
| `401` | The token is missing or incorrect. |
| `503` | The database does not work. The reply has the header `Retry-After`. |

The status answers while the worker processes a batch.

Each error has the body `{"error": "text"}`. The language of the text comes from the `Accept-Language` header: German (`de`) or English (`en`). English is the default.

## What the receiver stores

The receiver has two groups of tables.

The queue:

- `batches` has one row for each stored batch: `installation_id`, `batch_id`, `run_id`, the time of receipt, the raw body, and, after processing, the time of processing and the counts. The order of the rows is the order of arrival. A row stays after processing, so the receiver knows each `batch_id` and the counts of each run. The raw body does not stay: the worker deletes it when it has processed the batch. SQLite reuses the free space, but the file does not become smaller.
- `batch_unusable` has, for each processed batch, the number of unusable samples for each reason.

The result:

- `samples` has one row for each sample: `id`, `type`, `start`, `end`, the full sample as JSON, and the time of receipt. The JSON keeps all fields, also fields that the receiver does not know. The receiver also saves samples of unknown types.
- `rejected_samples` has the samples that the receiver cannot use, with a reason code and the sample as JSON.

An older database has only `samples` and `rejected_samples`. The receiver adds the other tables when it starts. It keeps the data of the older tables as it is.

## Processing

One worker runs in the process of the receiver. It has its own database connection. It processes one batch at a time, in the order of arrival, also for different runs and installations. It processes the batches that wait when the receiver starts.

The worker processes `samples` first, then `deleted`. It writes the result of one batch, marks the batch as processed and deletes the raw body in one transaction. If anything fails, the receiver keeps nothing of the batch.

- A sample that arrives again replaces the saved sample. The time of receipt changes only if the content changed. If an `id` is in `samples` two times, the last sample applies.
- A sample is unusable if it does not match the schema, if a date does not exist, if `end` is before `start`, or if it has no usable `id`. The worker writes it to `rejected_samples` and counts it with its reason code for the run and for the installation. One unusable sample does not stop the other samples.
- A later unusable sample does not remove a saved sample with the same `id`.
- An entry in `deleted` removes the sample with this `id` from both tables. An entry that is not an object with `id` and `type`, or has an incorrect `id`, is skipped. `deletions_applied` counts the entries that are not skipped.

If a batch fails, the worker tries it again, up to five times, with five seconds between the tries. Then the queue stops: the worker does not process this batch or a later batch. The status shows `batches_failed` and `last_error`. The error code is the name of the error, for example `OperationalError`. When the receiver starts again, it tries the failed batch again.

The worker checks a sample with a quick test first. The test accepts only samples that are valid under the schema. The schema validator checks each other sample and gives the reason code. The result and the reason codes are the same as with the validator alone.

## Logs

The log has batch IDs, sample IDs, types, counts and reasons. It never has health values or the token. Log lines are in English.

## Limits

The receiver reads the whole body into memory before it checks the envelope of the batch. It reads one body at a time. A second request with a correct token waits before its body is read. The waiting time does not count for the 60 seconds. `GET /health` and the status answer meanwhile. The worker reads the raw batch and parses it. A body of 20 MB with millions of numbers needs about 260 MB of memory. Six parallel bodies of 10 MB with numbers took the process to about 260 MB.

## Back up the database

```sh
docker compose exec receiver python -c "import sqlite3; sqlite3.connect('/data/bodyhook.sqlite3').backup(sqlite3.connect('/data/backup.sqlite3'))"
docker compose cp receiver:/data/backup.sqlite3 ./backup.sqlite3
docker compose exec receiver rm /data/backup.sqlite3
```
