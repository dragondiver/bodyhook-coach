#!/usr/bin/env bash
# Starts the image, sends examples/batch.json twice, waits for the processing, restarts the container
# and checks the data and the status.
# Usage: scripts/smoke.sh [IMAGE]    (default: bodyhook-coach, build it with: docker build -t bodyhook-coach .)
# It removes the container and the volume that it creates. It needs no secrets: it makes its own token.
set -euo pipefail

image="${1:-bodyhook-coach}"
here="$(cd "$(dirname "$0")/.." && pwd)"
name="bodyhook-smoke-$$"
token="$(openssl rand -hex 32)"
port="${SMOKE_PORT:-18000}"
url="http://127.0.0.1:${port}"

cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$name" >/dev/null 2>&1 || true
}
trap cleanup EXIT

fail() { echo "FAIL: $*" >&2; docker logs "$name" 2>&1 | tail -20 >&2 || true; exit 1; }

start() {
  docker run -d --name "$name" -p "127.0.0.1:${port}:8000" -v "$name:/data" \
    -e BODYHOOK_TOKEN="$token" --read-only --cap-drop ALL "$image" >/dev/null
  for _ in $(seq 1 50); do
    curl -fs "$url/health" >/dev/null 2>&1 && return 0
    sleep 0.2
  done
  fail "the receiver does not answer on $url/health"
}

status() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
fingerprint() {
  docker exec "$name" python -c "
import hashlib, sqlite3
db = sqlite3.connect('/data/bodyhook.sqlite3')
rows = db.execute('SELECT * FROM samples ORDER BY id').fetchall() + db.execute('SELECT * FROM rejected_samples ORDER BY key').fetchall()
print(len(rows), hashlib.sha256(repr(rows).encode()).hexdigest())"
}

start
[ "$(docker exec "$name" id -u)" != "0" ] || fail "the process runs as root"

installation="$(grep -o '"installation_id": *"[^"]*"' "$here/examples/batch.json" | cut -d'"' -f4)"
get_status() { curl -s "$url/ingest?installation_id=$installation" -H "Authorization: Bearer $token"; }
wait_processed() {
  for _ in $(seq 1 100); do
    case "$(get_status)" in *'"batches_pending":0'*) return 0 ;; esac
    sleep 0.2
  done
  fail "the receiver did not process the batch: $(get_status)"
}

send() { status -X POST "$url/ingest" -H "Authorization: Bearer $token" -H 'Content-Type: application/json' --data-binary "@$here/examples/batch.json"; }

[ "$(status "$url/ingest?installation_id=$installation")" = 401 ] || fail "status without token is not 401"
[ "$(send)" = 200 ] || fail "first send is not 200"
wait_processed
case "$(get_status)" in *'"batches_stored":1,'*'"samples_saved":14,'*) ;; *) fail "unexpected status: $(get_status)" ;; esac
first="$(fingerprint)"
sleep 1
[ "$(send)" = 200 ] || fail "second send is not 200"
wait_processed
case "$(get_status)" in *'"batches_stored":1,'*) ;; *) fail "the second send stored the batch again: $(get_status)" ;; esac
[ "$(fingerprint)" = "$first" ] || fail "the second send changed the database"
echo "after two sends: $first"

[ "$(status -X POST "$url/ingest" -H 'Authorization: Bearer wrong' --data-binary '{}')" = 401 ] || fail "wrong token is not 401"
[ "$(status -X POST "$url/ingest" --data-binary '{}')" = 401 ] || fail "missing token is not 401"
german="$(curl -s -X POST "$url/ingest" -H "Authorization: Bearer $token" -H 'Accept-Language: de' --data-binary '{')"
[ "$german" = '{"error":"Der Body ist kein gültiges JSON in UTF-8."}' ] || fail "no German error text: $german"

docker restart "$name" >/dev/null
for _ in $(seq 1 50); do curl -fs "$url/health" >/dev/null 2>&1 && break; sleep 0.2; done
[ "$(fingerprint)" = "$first" ] || fail "the data is gone after a restart"
case "$(get_status)" in *'"batches_stored":1,'*'"batches_pending":0'*) ;; *) fail "the status changed after a restart: $(get_status)" ;; esac
echo "after restart: same"
echo "OK"
