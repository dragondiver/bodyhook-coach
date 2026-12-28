# Empfänger

[English](receiver.md)

Stand: Entwurf. Bis zum ersten Release der App kann sich der Empfänger ändern.

Der Empfänger nimmt die Batches der Bodyhook-App an und speichert sie in einer SQLite-Datenbank. Er folgt den Regeln im [Datenformat](format.de.md). Beim Eingang eines Batches berechnet er keine Scores. Der [MCP-Server](mcp.de.md) im selben Prozess berechnet sie, wenn ein Client fragt.

Der Empfänger arbeitet in zwei Schritten. Zuerst speichert er jeden Batch so, wie er ankam, und antwortet mit `200`. Dann verarbeitet ein Worker die gespeicherten Batches, einen nach dem anderen. Die App fragt den Stand der Verarbeitung mit einer Statusanfrage ab.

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

   Die Antwort ist `{"stored":true}`. Wenn du dieselbe Datei noch einmal schickst, ist die Antwort gleich, und der Empfänger speichert nichts Neues.

5. Frage den Status ab. Der Empfänger verarbeitet den Batch im Hintergrund, warte also einen Moment. Die `installation_id` ist die aus `examples/batch.json`.

   ```sh
   curl "http://127.0.0.1:8000/ingest?installation_id=ad45f23d-3b1a-41df-987f-d2803bab6c39" \
     -H "Authorization: Bearer $(grep '^BODYHOOK_TOKEN=' .env | cut -d= -f2)"
   ```

   Die Antwort enthält `"batches_pending":0`, wenn der Empfänger den Batch verarbeitet hat.

6. Sieh dir die Samples an.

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

Starte nur einen Prozess und benutze nie `--workers N`. Jeder Prozess startet einen eigenen Worker, und zwei Worker an derselben Warteschlange brechen die Reihenfolge aus [Regel 9](format.de.md#regeln-für-einen-empfänger).

## Einstellungen

Der Empfänger liest Umgebungsvariablen.

| Variable | Standard | Bedeutung |
|---|---|---|
| `BODYHOOK_TOKEN` | keiner | Pflicht. Ohne sie, oder mit weniger als 32 Zeichen, startet der Empfänger nicht. Der Token darf keine Leerzeichen und keine Nicht-ASCII-Zeichen enthalten. |
| `BODYHOOK_DB` | `bodyhook.sqlite3` | Pfad der SQLite-Datei. Das Docker-Image setzt `/data/bodyhook.sqlite3`. |
| `BODYHOOK_MAX_BODY_MB` | `20` | Größter Body, den der Empfänger liest, in Megabyte. |
| `BODYHOOK_MAX_PENDING_MB` | `2048` | Größte Gesamtgröße der gespeicherten Batches, die auf die Verarbeitung warten, in Megabyte. Wenn ein neuer Batch nicht mehr passt, antwortet der Empfänger mit `503`. |
| `BODYHOOK_PROFILE` | `profile.local.toml` | Pfad der [Profil](profile.de.md)-Datei. Der Empfänger liest sie nicht. Der [MCP-Server](mcp.de.md) liest sie. |

Der [MCP-Server](mcp.de.md#einstellungen) hat weitere Variablen. Alle sind optional.

Der Standard von `BODYHOOK_MAX_PENDING_MB` fasst den ganzen Verlauf eines langjährigen Nutzers. Etwa 2,3 Millionen Samples sind als Batches etwa 0,8 GB. Das Limit lässt auf einer SD-Karte mit 32 GB Platz. Senke es, wenn die Karte klein ist. Ein Batch, den der Empfänger verarbeitet hat, zählt nicht mit.

## Endpunkte

`POST /ingest` nimmt einen Batch an. `GET /ingest` gibt den Status. `GET /health` antwortet mit `200`, wenn die Datenbank funktioniert. Er braucht keinen Token und zeigt keine Daten. Mit einer Anmeldung für MCP hat derselbe Prozess auch [`/mcp`](mcp.de.md).

### POST /ingest

Der Empfänger prüft den Token, die Größe des Bodys, ob das JSON lesbar ist, `format`, `version`, ob `samples` und `deleted` Listen sind und ob `batch_id`, `run_id` und `sender.installation_id` UUIDs in Kleinbuchstaben sind. Die Samples prüft er nicht. Er speichert den Body so, wie er ankam, und antwortet. Die Antwort ist `{"stored":true}`.

| Status | Wann |
|---|---|
| `200` | Der Empfänger hat den Batch gespeichert. Die Daten liegen auf der Platte. Er antwortet auch mit `200`, wenn er einen Batch mit dieser `batch_id` für diese `installation_id` schon einmal gespeichert hat. Dann speichert er nichts Neues. |
| `400` | Der Body ist kein JSON in UTF-8, `format` ist nicht `bodyhook`, `version` ist nicht `1`, `samples` oder `deleted` ist keine Liste, oder `batch_id`, `run_id` oder `sender.installation_id` fehlt oder ist keine UUID. |
| `401` | Der Token fehlt oder ist falsch. Der Empfänger prüft ihn, bevor er den Body liest. |
| `408` | Der Empfänger hat den ganzen Body nicht innerhalb von 60 Sekunden erhalten. Die App schickt den Batch später noch einmal. |
| `413` | Der Body ist größer als `BODYHOOK_MAX_BODY_MB`, mit oder ohne `Content-Length`, oder `samples` oder `deleted` hat mehr als 1000 Einträge. |
| `503` | Der Empfänger kann den Batch nicht speichern. Die Datenbank funktioniert nicht, zum Beispiel weil die Platte voll ist, oder die gespeicherten Batches, die auf die Verarbeitung warten, erreichen `BODYHOOK_MAX_PENDING_MB`. Die Antwort hat den Header `Retry-After` mit der Zahl der Sekunden (60). Der Empfänger hat nichts von diesem Batch gespeichert. |

### GET /ingest

Die Abfrage hat `installation_id` und, optional, `run_id`. Beide sind UUIDs in Kleinbuchstaben. Die Antwort ist der Status aus dem [Datenformat](format.de.md#status). Mit `run_id` sind die Zahlen die dieses Laufs. Ohne sie sind es die Summen der Installation. Die Antwort enthält Zahlen und keine Gesundheitswerte. Das [Schema](../schema/bodyhook-status-v1.schema.json) beschreibt sie.

| Status | Wann |
|---|---|
| `200` | Der Status. Für eine unbekannte `installation_id` oder `run_id` sind alle Zahlen `0`. |
| `400` | `installation_id` fehlt oder ist keine UUID, oder `run_id` ist keine UUID. |
| `401` | Der Token fehlt oder ist falsch. |
| `503` | Die Datenbank funktioniert nicht. Die Antwort hat den Header `Retry-After`. |

Der Status antwortet, während der Worker einen Batch verarbeitet.

Jeder Fehler hat den Body `{"error": "Text"}`. Die Sprache des Textes kommt aus dem Header `Accept-Language`: Deutsch (`de`) oder Englisch (`en`). Standard ist Englisch.

## Was der Empfänger speichert

Der Empfänger hat zwei Gruppen von Tabellen.

Die Warteschlange:

- `batches` hat eine Zeile für jeden gespeicherten Batch: `installation_id`, `batch_id`, `run_id`, den Zeitpunkt des Empfangs, den rohen Body und, nach der Verarbeitung, den Zeitpunkt der Verarbeitung und die Zahlen. Die Reihenfolge der Zeilen ist die Reihenfolge der Ankunft. Eine Zeile bleibt nach der Verarbeitung, damit der Empfänger jede `batch_id` und die Zahlen jedes Laufs kennt. Der rohe Body bleibt nicht: Der Worker löscht ihn, wenn er den Batch verarbeitet hat. SQLite nutzt den freien Platz wieder, aber die Datei wird nicht kleiner.
- `batch_unusable` hat für jeden verarbeiteten Batch die Zahl der unbrauchbaren Samples je Grund.

Das Ergebnis:

- `samples` hat eine Zeile für jedes Sample: `id`, `type`, `start`, `end`, das ganze Sample als JSON und den Zeitpunkt des Empfangs. Das JSON behält alle Felder, auch Felder, die der Empfänger nicht kennt. Der Empfänger speichert auch Samples unbekannter Typen.
- `rejected_samples` enthält die Samples, die der Empfänger nicht verwenden kann, mit einem Grund-Code und dem Sample als JSON.

Eine ältere Datenbank hat nur `samples` und `rejected_samples`. Der Empfänger legt die anderen Tabellen beim Start an. Die Daten der älteren Tabellen lässt er unverändert.

## Verarbeitung

Ein Worker läuft im Prozess des Empfängers. Er hat eine eigene Datenbankverbindung. Er verarbeitet einen Batch nach dem anderen, in der Reihenfolge der Ankunft, auch über verschiedene Läufe und Installationen hinweg. Beim Start verarbeitet er die Batches, die warten.

Der Worker verarbeitet zuerst `samples`, dann `deleted`. Er schreibt das Ergebnis eines Batches, markiert den Batch als verarbeitet und löscht den rohen Body in einer Transaktion. Wenn etwas fehlschlägt, behält der Empfänger nichts von dem Batch.

- Ein Sample, das noch einmal ankommt, ersetzt das gespeicherte Sample. Der Zeitpunkt des Empfangs ändert sich nur, wenn sich der Inhalt geändert hat. Wenn eine `id` zweimal in `samples` steht, gilt das letzte Sample.
- Ein Sample ist unbrauchbar, wenn es nicht zum Schema passt, wenn ein Datum nicht existiert, wenn `end` vor `start` liegt oder wenn es keine brauchbare `id` hat. Der Worker schreibt es in `rejected_samples` und zählt es mit seinem Grund-Code für den Lauf und für die Installation. Ein unbrauchbares Sample hält die anderen Samples nicht auf.
- Ein späteres unbrauchbares Sample entfernt kein gespeichertes Sample mit derselben `id`.
- Ein Eintrag in `deleted` entfernt das Sample mit dieser `id` aus beiden Tabellen. Ein Eintrag, der kein Objekt mit `id` und `type` ist oder eine falsche `id` hat, wird übersprungen. `deletions_applied` zählt die Einträge, die nicht übersprungen werden.

Wenn ein Batch fehlschlägt, versucht der Worker ihn noch einmal, bis zu fünfmal, mit fünf Sekunden Pause zwischen den Versuchen. Dann hält die Warteschlange an: Der Worker verarbeitet diesen Batch und jeden späteren Batch nicht. Der Status zeigt `batches_failed` und `last_error`. Der Fehlercode ist der Name des Fehlers, zum Beispiel `OperationalError`. Wenn der Empfänger neu startet, versucht er den fehlgeschlagenen Batch noch einmal.

Der Worker prüft ein Sample zuerst mit einem Schnelltest. Der Test akzeptiert nur Samples, die nach dem Schema gültig sind. Der Schema-Validator prüft jedes andere Sample und gibt den Grund-Code. Das Ergebnis und die Grund-Codes sind dieselben wie mit dem Validator allein.

## Logs

Das Log enthält Batch-IDs, Sample-IDs, Typen, Anzahlen und Gründe. Es enthält nie Gesundheitswerte und nie den Token. Die Zeilen des Logs sind auf Englisch.

## Grenzen

Der Empfänger liest den ganzen Body in den Speicher, bevor er den Rahmen des Batches prüft. Er liest einen Body nach dem anderen. Eine zweite Anfrage mit richtigem Token wartet, bevor ihr Body gelesen wird. Die Wartezeit zählt nicht für die 60 Sekunden. `GET /health` und der Status antworten währenddessen. Der Worker liest den rohen Batch und parst ihn. Ein Body von 20 MB mit Millionen Zahlen braucht etwa 260 MB Speicher. Sechs parallele Bodys von 10 MB mit Zahlen brachten den Prozess auf etwa 260 MB.

## Datenbank sichern

```sh
docker compose exec receiver python -c "import sqlite3; sqlite3.connect('/data/bodyhook.sqlite3').backup(sqlite3.connect('/data/backup.sqlite3'))"
docker compose cp receiver:/data/backup.sqlite3 ./backup.sqlite3
docker compose exec receiver rm /data/backup.sqlite3
```
