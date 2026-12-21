# Empfänger

[English](receiver.md)

Stand: Entwurf. Bis zum ersten Release der App kann sich der Empfänger ändern.

Der Empfänger folgt dem neuen [Datenformat](format.de.md) noch nicht: Er prüft jedes Sample, bevor er mit `200` antwortet, er hat keine Statusanfrage, und er benutzt `batch_id` nicht so, wie Regel 3 es sagt. Issue #7 ändert das.

Der Empfänger nimmt die Batches der Bodyhook-App an und speichert sie in einer SQLite-Datenbank. Er folgt den Regeln im [Datenformat](format.de.md). Scores berechnet er noch nicht.

Der Empfänger spricht reines HTTP. TLS beherrscht er nicht. Die App schickt jeden Batch über HTTPS, also stelle einen Reverse-Proxy mit Zertifikat vor den Empfänger, zum Beispiel Caddy oder nginx. Der Token steht in jeder Anfrage, veröffentliche den Empfänger deshalb nie ohne TLS.

## Mit Docker starten

Du brauchst Docker mit Compose und `openssl` für den Token.

1. Erzeuge einen Token und speichere ihn in der Datei `.env` neben `compose.yaml`. Compose liest diese Datei. Git ignoriert sie, und nur du kannst sie lesen. Die App braucht denselben Token.

   ```sh
   echo "BODYHOOK_TOKEN=$(openssl rand -hex 32)" > .env
   chmod 600 .env
   ```

   Wenn ein anderes Programm den Port 8000 belegt, hänge einen freien Port an die Datei an. Nimm diesen Port in den Schritten 3 und 4. Nur Compose liest `BODYHOOK_PORT`. Der Empfänger liest ihn nicht, und der Port im Container bleibt 8000.

   ```sh
   echo "BODYHOOK_PORT=8767" >> .env
   ```

2. Baue das Image und starte den Empfänger.

   ```sh
   docker compose up -d --build
   ```

3. Prüfe, ob er läuft.

   ```sh
   curl http://127.0.0.1:8000/health
   ```

   Die Antwort ist `{"status":"ok"}`.

4. Schicke den Beispiel-Batch.

   ```sh
   curl -X POST http://127.0.0.1:8000/ingest \
     -H "Authorization: Bearer $(grep '^BODYHOOK_TOKEN=' .env | cut -d= -f2)" \
     -H "Content-Type: application/json" \
     --data-binary @examples/batch.json
   ```

   Die Antwort ist `{"saved":14,"unusable":0,"deleted":1}`. Wenn du dieselbe Datei noch einmal schickst, bleibt die Datenbank gleich.

5. Sieh dir die Samples an.

   ```sh
   docker compose exec receiver python -c "import sqlite3; print(sqlite3.connect('/data/bodyhook.sqlite3').execute('SELECT type, count(*) FROM samples GROUP BY type').fetchall())"
   ```

Der Container läuft als Nutzer ohne Root-Rechte. Die Datenbank liegt im Volume `data`, das unter `/data` eingebunden ist. Sie bleibt erhalten, wenn du den Container neu startest oder neu baust. Compose bindet den Port an `127.0.0.1`, also erreicht nur dieser Rechner ihn. Dein Reverse-Proxy schickt die Anfragen an diesen Port.

Docker behält für den Empfänger höchstens drei Logdateien mit je 10 MB.

Gib dem Reverse-Proxy eigene Zeitlimits für Verbindungen und für Request-Header. Der Empfänger beendet eine Anfrage nur, wenn er die Header hat und der Body zu lange braucht (siehe `408` unten). Untätige Verbindungen, die keine vollständige Anfrage geschickt haben, schließt er nicht.

Zum Beenden führst du `docker compose down` aus. Nimm `-v` nur dazu, wenn du die Datenbank löschen willst.

## Ohne Docker starten

Du brauchst [uv](https://docs.astral.sh/uv/).

```sh
export BODYHOOK_TOKEN=$(openssl rand -hex 32)
uv sync
uv run pybabel compile -d src/bodyhook_coach/locale
uv run uvicorn --factory bodyhook_coach.app:create_app --port 8000
```

Der Schritt `compile` baut die deutschen Texte. Git enthält die kompilierten Dateien nicht. Die Variable gilt nur in dieser Shell. Setze sie in einer neuen Shell noch einmal, oder trage sie in die Unit-Datei deines Dienstes ein.

## Einstellungen

Der Empfänger liest Umgebungsvariablen.

| Variable | Standard | Bedeutung |
|---|---|---|
| `BODYHOOK_TOKEN` | keiner | Pflicht. Ohne sie, oder mit weniger als 32 Zeichen, startet der Empfänger nicht. Der Token darf keine Leerzeichen und keine Nicht-ASCII-Zeichen enthalten. |
| `BODYHOOK_DB` | `bodyhook.sqlite3` | Pfad der SQLite-Datei. Das Docker-Image setzt `/data/bodyhook.sqlite3`. |
| `BODYHOOK_MAX_BODY_MB` | `20` | Größter Body, den der Empfänger liest, in Megabyte. |

## Endpunkte

`POST /ingest` nimmt einen Batch an. `GET /health` antwortet mit `200`, wenn die Datenbank funktioniert. Er braucht keinen Token und zeigt keine Daten.

| Status | Wann |
|---|---|
| `200` | Der Empfänger hat den Batch gespeichert. Die Daten liegen auf der Platte. |
| `400` | Der Body ist kein JSON in UTF-8, `format` ist nicht `bodyhook`, `version` ist nicht `1`, oder `samples` oder `deleted` ist keine Liste. |
| `401` | Der Token fehlt oder ist falsch. Der Empfänger prüft ihn, bevor er den Body liest. |
| `408` | Der Empfänger hat den ganzen Body nicht innerhalb von 60 Sekunden erhalten. Die App schickt den Batch später noch einmal. |
| `413` | Der Body ist größer als `BODYHOOK_MAX_BODY_MB`, mit oder ohne `Content-Length`, oder `samples` oder `deleted` hat mehr als 1000 Einträge. |
| `503` | Die Datenbank kann den Batch nicht speichern, zum Beispiel weil die Platte voll ist. Der Empfänger hat nichts von diesem Batch gespeichert. |

Jeder Fehler hat den Body `{"error": "Text"}`. Die Sprache des Textes kommt aus dem Header `Accept-Language`: Deutsch (`de`) oder Englisch (`en`). Standard ist Englisch.

## Was der Empfänger speichert

Der Empfänger speichert einen Batch in einer Transaktion. Er verarbeitet zuerst `samples`, dann `deleted`. Wenn etwas fehlschlägt, speichert er nichts von dem Batch.

- `samples` hat eine Zeile für jedes Sample: `id`, `type`, `start`, `end`, das ganze Sample als JSON und den Zeitpunkt des Empfangs. Das JSON behält alle Felder, auch Felder, die der Empfänger nicht kennt. Der Empfänger speichert auch Samples unbekannter Typen.
- Ein Sample, das noch einmal ankommt, ersetzt das gespeicherte Sample. Der Zeitpunkt des Empfangs ändert sich nur, wenn sich der Inhalt geändert hat.
- `rejected_samples` enthält die Samples, die der Empfänger nicht verwenden kann, mit einem Grund-Code und dem Sample als JSON. Ein Sample ist unbrauchbar, wenn es nicht zum Schema passt, wenn ein Datum nicht existiert, wenn `end` vor `start` liegt oder wenn es keine brauchbare `id` hat. Ein unbrauchbares Sample hält die anderen Samples nicht auf. Die Antwort ist trotzdem `200`.
- Ein späteres unbrauchbares Sample entfernt kein gespeichertes Sample mit derselben `id`.
- Ein Eintrag in `deleted` entfernt das Sample mit dieser `id` aus beiden Tabellen. Ein Eintrag, der kein Objekt mit `id` und `type` ist oder eine falsche `id` hat, wird übersprungen.

Der Empfänger erkennt Duplikate nicht an `batch_id`.

## Logs

Das Log enthält Batch-IDs, Sample-IDs, Typen, Anzahlen und Gründe. Es enthält nie Gesundheitswerte und nie den Token. Die Zeilen des Logs sind auf Englisch.

## Grenzen

Der Empfänger liest den ganzen Body in den Speicher, bevor er den Batch prüft. Er liest und prüft einen Batch nach dem anderen. Eine zweite Anfrage mit richtigem Token wartet, bevor ihr Body gelesen wird. Die Wartezeit zählt nicht für die 60 Sekunden. `GET /health` antwortet währenddessen. Ein Body von 20 MB mit Millionen Zahlen braucht etwa 260 MB Speicher. Sechs parallele Bodys von 10 MB mit Zahlen brachten den Prozess auf etwa 260 MB. Ein Batch mit 1000 Samples braucht etwa 0,2 Sekunden für die Prüfung.

## Datenbank sichern

```sh
docker compose exec receiver python -c "import sqlite3; sqlite3.connect('/data/bodyhook.sqlite3').backup(sqlite3.connect('/data/backup.sqlite3'))"
docker compose cp receiver:/data/backup.sqlite3 ./backup.sqlite3
docker compose exec receiver rm /data/backup.sqlite3
```
