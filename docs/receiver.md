# Receiver

[Deutsch](receiver.de.md)

Status: draft. The receiver can change until the first release of the app.

The receiver does not follow the new [data format](format.md) yet: it checks each sample before it replies with `200`, it has no status request, and it does not use `batch_id` as rule 3 says. Issue #7 changes that.

The receiver takes the batches of the Bodyhook app and saves them in a SQLite database. It follows the rules in the [data format](format.md). It does not calculate scores yet.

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

   The reply is `{"saved":14,"unusable":0,"deleted":1}`. If you send the same file again, the database stays the same.

5. Look at the samples.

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

## Settings

The receiver reads environment variables.

| Variable | Default | Meaning |
|---|---|---|
| `BODYHOOK_TOKEN` | none | Required. The receiver does not start without it, or with fewer than 32 characters. It must not contain spaces or non-ASCII characters. |
| `BODYHOOK_DB` | `bodyhook.sqlite3` | Path of the SQLite file. The Docker image sets `/data/bodyhook.sqlite3`. |
| `BODYHOOK_MAX_BODY_MB` | `20` | Largest body that the receiver reads, in megabytes. |

## Endpoints

`POST /ingest` takes a batch. `GET /health` replies with `200` if the database works. It needs no token and shows no data.

| Status | When |
|---|---|
| `200` | The receiver saved the batch. The disk has the data. |
| `400` | The body is not JSON in UTF-8, `format` is not `bodyhook`, `version` is not `1`, or `samples` or `deleted` is not a list. |
| `401` | The token is missing or incorrect. The receiver checks it before it reads the body. |
| `408` | The receiver did not get the whole body within 60 seconds. The app sends the batch again later. |
| `413` | The body is larger than `BODYHOOK_MAX_BODY_MB`, with or without `Content-Length`, or `samples` or `deleted` has more than 1000 entries. |
| `503` | The database cannot save the batch, for example because the disk is full. The receiver saved nothing from this batch. |

Each error has the body `{"error": "text"}`. The language of the text comes from the `Accept-Language` header: German (`de`) or English (`en`). English is the default.

## What the receiver saves

The receiver saves a batch in one transaction. It first processes `samples`, then `deleted`. If anything fails, it saves nothing of the batch.

- `samples` has one row for each sample: `id`, `type`, `start`, `end`, the full sample as JSON, and the time of receipt. The JSON keeps all fields, also fields that the receiver does not know. The receiver also saves samples of unknown types.
- A sample that arrives again replaces the saved sample. The time of receipt changes only if the content changed.
- `rejected_samples` has the samples that the receiver cannot use, with a reason code and the sample as JSON. A sample is unusable if it does not match the schema, if a date does not exist, if `end` is before `start`, or if it has no usable `id`. One unusable sample does not stop the other samples. The reply is still `200`.
- A later unusable sample does not remove a saved sample with the same `id`.
- An entry in `deleted` removes the sample with this `id` from both tables. An entry that is not an object with `id` and `type`, or has an incorrect `id`, is skipped.

The receiver does not use `batch_id` to find duplicates.

## Logs

The log has batch IDs, sample IDs, types, counts and reasons. It never has health values or the token. Log lines are in English.

## Limits

The receiver reads the whole body into memory before it checks the batch. It reads and checks one batch at a time. A second request with a correct token waits before its body is read. The waiting time does not count for the 60 seconds. `GET /health` answers meanwhile. A body of 20 MB with millions of numbers needs about 260 MB of memory. Six parallel bodies of 10 MB with numbers took the process to about 260 MB. A batch with 1000 samples needs about 0.2 seconds to check.

## Back up the database

```sh
docker compose exec receiver python -c "import sqlite3; sqlite3.connect('/data/bodyhook.sqlite3').backup(sqlite3.connect('/data/backup.sqlite3'))"
docker compose cp receiver:/data/backup.sqlite3 ./backup.sqlite3
docker compose exec receiver rm /data/backup.sqlite3
```
