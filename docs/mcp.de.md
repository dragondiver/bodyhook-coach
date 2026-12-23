# MCP-Server

[English](mcp.md)

Stand: Entwurf. Bis zum ersten Release kann sich der MCP-Server ändern.

Der MCP-Server gibt einem KI-Modell die [Scores](scores/README.de.md). Er läuft im selben Prozess wie der [Empfänger](receiver.de.md), unter dem Pfad `/mcp`, mit streamable HTTP. Er liest nur.

**Gesundheitsdaten gehen an den KI-Anbieter.** Der KI-Anbieter ist die Firma, die das Modell betreibt. Ruft ein Modell ein Werkzeug auf, geht das Ergebnis an den KI-Anbieter. Das Ergebnis sind Gesundheitsdaten: Scores, Puls, Herzfrequenzvariabilität, Schlafzeiten und Workouts. Lies die Datenschutzbedingungen des KI-Anbieters, bevor du einen Client verbindest.

Der Code berechnet die Scores. Das Modell darf sie nicht berechnen oder schätzen. Bodyhook Coach ist kein Medizinprodukt. Er stellt keine Diagnose.

`/mcp` gibt es nur, wenn du dafür einen Token oder einen Anmeldedienst setzt (siehe [Einstellungen](#einstellungen)). Ohne sie ist der Empfänger wie vorher.

## Werkzeuge

Beide Werkzeuge lesen nur. Ihre Namen und Beschreibungen sind englisch.

| Werkzeug | Eingabe | Ergebnis |
|---|---|---|
| `get_day` | `date` (`YYYY-MM-DD`), Standard ist heute | Recovery, Sleep und Strain eines Tages: Zahl, Messwerte, Bewertung, Gründe und Formelversion |
| `get_trend` | `end_date`, Standard ist heute. `days`, 1 bis 28, Standard ist 28 | Für jeden Tag: die drei Zahlen, Gründe und Formelversionen, ohne Messwerte |

Heute ist der Tag in der Zeitzone des [Profils](profile.de.md). Ein Datum in der Zukunft ist ein Fehler.

Ein fehlender Wert ist `null`, und ein Grund sagt, warum. Jeder Grund hat einen Code und einen Text in der Sprache des Profils. Die [Score-Dokumente](scores/README.de.md) beschreiben die Codes. Ein Tag ohne Workout hat Strain 0.

Ein Grund hat auch das Feld `measurement`: `hrv`, `sleeping_heart_rate`, oder `null`, wenn der Grund den ganzen Score oder Tag betrifft. Ein Messwert mit einem Grund steckt nicht in der Recovery-Zahl. Eine Recovery-Zahl kann also aus nur einem Messwert stammen. Vergleiche Tage nicht direkt, wenn hinter ihren Zahlen verschiedene Messwerte stehen. Haben beide Messwerte denselben Code, steht für jeden ein Grund in der Liste, mit seinen eigenen Zählern.

Jedes Ergebnis hat `data_received_at`, die Zeit, zu der der Coach zuletzt Daten erhalten hat. Es zählen nur Batches, die der Coach verarbeitet hat. Ein Tag hat in zwei Fällen den Grund `day_not_complete`:

- Die Zeit in `data_received_at` liegt vor dem Ende des Tages. Ein Tag endet um Mitternacht in der Zeitzone des Profils.
- Mindestens ein Batch wartet auf die Verarbeitung. Dazu zählt ein fehlgeschlagener Batch, der die Warteschlange anhält. Ein wartender Batch kann Samples jedes Tages enthalten, deshalb hat dann jeder Tag des Ergebnisses den Grund.

Die Zahlen des Tages bleiben als Zwischenstand stehen. Der Grund verschwindet, wenn die App nach dem Ende des Tages Daten geschickt hat und kein Batch wartet.

Recovery hat keine Zahl, solange der Coach nicht genug Nächte hat (siehe [Recovery](scores/recovery.de.md)). Das Ergebnis sagt, wie viele Nächte vorhanden und wie viele nötig sind.

Der Coach berechnet immer nur ein Ergebnis auf einmal, und er berechnet jedes aus den Samples. Für einen Client, der die Verbindung geschlossen hat, startet er keine Berechnung. Auf einem kleinen Rechner kann ein Verlauf über 28 Tage einige Sekunden dauern. Der Empfänger nimmt währenddessen Batches an.

## Einstellungen

| Variable | Bedeutung |
|---|---|
| `BODYHOOK_MCP_TOKEN` | Ein fester Token für Claude Code und Skripte. Dieselben Regeln wie für `BODYHOOK_TOKEN`: 32 Zeichen oder mehr, ohne Leerzeichen. Er muss sich von `BODYHOOK_TOKEN` unterscheiden. |
| `BODYHOOK_OIDC_ISSUER` | Die Adresse deines Anmeldedienstes. Sie muss mit `https://` beginnen. Schreibe sie genau so, wie der Dienst sie in `/.well-known/openid-configuration` im Feld `issuer` schreibt. |
| `BODYHOOK_OIDC_AUDIENCE` | Die Audience, die der Access-Token haben muss. |
| `BODYHOOK_OIDC_SUBJECTS` | Die Benutzer-IDs, die lesen dürfen, durch Kommas getrennt. |
| `BODYHOOK_PUBLIC_URL` | Die öffentliche Basisadresse des Coachs, zum Beispiel `https://coach.example.com` oder `https://example.com/coach`. |

Setze die drei Variablen `BODYHOOK_OIDC_...` zusammen oder gar nicht. Mit ihnen ist `BODYHOOK_PUBLIC_URL` nötig und muss mit `https://` beginnen. Mit unvollständigen oder ungültigen Einstellungen startet der Coach nicht. Er startet auch, wenn der Anmeldedienst nicht erreichbar ist.

Der Token der App öffnet `/mcp` nicht. Der MCP-Token öffnet `/ingest` nicht.

Unter `/mcp` nimmt der Coach nur die `Host`-Namen `localhost`, `127.0.0.1`, `[::1]` und den Host von `BODYHOOK_PUBLIC_URL` an. Setze deshalb `BODYHOOK_PUBLIC_URL`, wenn ein Client den Coach unter einem anderen Namen erreicht.

## Profil

Die Scores brauchen das [Profil](profile.de.md). Der Coach liest die Datei bei jedem Werkzeugaufruf, eine Änderung braucht also keinen Neustart. Fehlt die Datei oder ist sie ungültig, liefern die Werkzeuge einen Fehler, der sagt, was nicht stimmt. Der Empfänger läuft weiter.

Mit Docker Compose ist die Datei `config/profile.local.toml` neben `compose.yaml`. Compose hängt den Ordner `config` nur lesend unter `/config` ein. Weder Git noch das Image enthalten die Datei.

```sh
cp profile.example.toml config/profile.local.toml
chmod 755 config
chmod 644 config/profile.local.toml
```

Der Prozess im Container hat die Benutzer-ID 10001, er muss die Datei also lesen können. Mit dem Modus `644` kann sie auch jeder Benutzer des Rechners lesen. Nutzen andere Personen den Rechner, gib die Datei der Benutzer-ID 10001:

```sh
sudo chown 10001 config/profile.local.toml
sudo chmod 600 config/profile.local.toml
```

## Start

Schreibe einen Token und die öffentliche Adresse in die Datei `.env` neben `compose.yaml`, lege die Profildatei an und starte neu. `BODYHOOK_PUBLIC_URL` ist für den Zugriff über den Reverse-Proxy nötig. Ohne sie antwortet der Coach dort mit `421`.

```sh
echo "BODYHOOK_MCP_TOKEN=$(openssl rand -hex 32)" >> .env
echo "BODYHOOK_PUBLIC_URL=https://coach.example.com" >> .env
docker compose up -d --build
```

## Reverse-Proxy

Stelle einen Reverse-Proxy mit TLS vor den Coach (siehe [Empfänger](receiver.de.md)). Der Token steht in jeder Anfrage.

Hat der Coach einen eigenen Hostnamen, leite alle Pfade weiter. Beispiel für Caddy:

```
coach.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Mit einem Pfad-Präfix, zum Beispiel `https://example.com/coach`, muss der Proxy zwei Dinge tun:

1. `/coach/...` an den Coach weiterleiten und `/coach` entfernen.
2. Mit einem Anmeldedienst: `/.well-known/oauth-protected-resource/coach/mcp` an den Coach weiterleiten und den Pfad behalten. Dieser Pfad liegt an der Wurzel des Hosts, nicht unter `/coach`.

```
example.com {
    handle_path /coach/* {
        reverse_proxy 127.0.0.1:8000
    }
    handle /.well-known/oauth-protected-resource/coach/mcp {
        reverse_proxy 127.0.0.1:8000
    }
}
```

Ohne Präfix ist der Pfad `/.well-known/oauth-protected-resource/mcp`.

Prüfe es. Mit dem festen Token schickst du eine Anfrage mit dem Token. Die Antwort ist `200` mit den zwei Werkzeugen. Eine Antwort `421` sagt, dass `BODYHOOK_PUBLIC_URL` fehlt oder einen anderen Host nennt.

```sh
curl -i https://coach.example.com/mcp \
  -H "Authorization: Bearer <BODYHOOK_MCP_TOKEN>" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Mit einem Anmeldedienst prüfst du auch die Metadaten. Der erste Befehl liefert die Metadaten. Ihr Feld `resource` muss die Adresse sein, die dein Client benutzt, mit `/mcp`. Der zweite Befehl liefert `401` mit `resource_metadata` im Header `WWW-Authenticate`. Ohne Anmeldedienst gibt es keine Metadaten: Der erste Befehl liefert `404`.

```sh
curl https://coach.example.com/.well-known/oauth-protected-resource/mcp
curl -i -X POST https://coach.example.com/mcp
```

## Claude Code verbinden

Claude Code schickt den festen Token als Header.

```sh
claude mcp add --transport http bodyhook https://coach.example.com/mcp \
  --header "Authorization: Bearer <BODYHOOK_MCP_TOKEN>"
```

Claude Code speichert den Token in seiner Konfigurationsdatei.

## claude.ai verbinden

claude.ai meldet sich mit deinem eigenen OAuth-Client bei deinem Anmeldedienst an. Den festen Token benutzt es nicht. Siehe den [Hilfeartikel](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp).

1. Registriere bei deinem Anmeldedienst einen Client mit der Redirect-URI `https://claude.ai/api/mcp/auth_callback`.
2. Füge in claude.ai einen eigenen Connector mit der Adresse `https://coach.example.com/mcp` hinzu.
3. Trage in den erweiterten Einstellungen die Client-ID und das Client-Secret ein.
4. Verbinde und melde dich an.

Das Projekt hat diese Schritte am 22. Dezember 2026 getestet, mit einem eigenen Zitadel-Projekt und einem Pfad-Präfix hinter Tailscale Funnel. Die Anmeldung und ein Werkzeugaufruf haben funktioniert.

## ChatGPT verbinden

Das Projekt hat diese Schritte nicht getestet. Sie stammen aus der Dokumentation von OpenAI.

ChatGPT kann feste Zugangsdaten benutzen, der Anmeldedienst braucht also keine dynamische Client-Registrierung ([eigener MCP-Server](https://developers.openai.com/api/docs/guides/custom-mcp-server)). Füge den Server `https://coach.example.com/mcp` hinzu und trage Client-ID und Client-Secret ein. ChatGPT zeigt eine Redirect-URI ([Anmeldung](https://developers.openai.com/plugins/build/auth)). Übertrage diese Adresse in den Client bei deinem Anmeldedienst. Sie kann bei jeder Verbindung anders sein. Die Quellen sind sich nicht einig, ob die Tarife Plus und Pro einen eigenen MCP-Server hinzufügen können.

## Zitadel einrichten

Der Coach arbeitet mit jedem Anmeldedienst, der OIDC unterstützt und Access-Token als signierte JWTs ausstellt. Diese Schritte benutzen [Zitadel](https://zitadel.com). Lege für den Coach ein eigenes Projekt an. Dann öffnet ein Token für einen anderen Server von dir den Coach nicht.

1. Lege ein neues Projekt an.
2. Lege im Projekt eine Anwendung vom Typ **Web** an.
3. Wähle den Response Type **Code** und die Grant Types **Authorization Code** und **Refresh Token**.
4. Wähle die Authentication Method **Post**.
5. Trage die Redirect-URI deines Clients ein, zum Beispiel `https://claude.ai/api/mcp/auth_callback`.
6. Wähle in den Token-Einstellungen den Access-Token-Typ **JWT**. Einen Token vom Typ Bearer kann der Coach nicht prüfen.
7. Speichere Client-ID und Client-Secret. Zitadel zeigt das Secret nur einmal.
8. Schalte in der Instanz die Selbstregistrierung aus.
9. Richte für deinen Benutzer einen zweiten Faktor ein.

Setze dann die Variablen in `.env`:

```sh
BODYHOOK_OIDC_ISSUER=https://<instance>.zitadel.cloud
BODYHOOK_OIDC_AUDIENCE=<project ID>
BODYHOOK_OIDC_SUBJECTS=<your user ID>
BODYHOOK_PUBLIC_URL=https://coach.example.com
```

Die Audience ist die **Projekt-ID** (Zitadel nennt sie auch Resource ID). Das Subject ist deine **Benutzer-ID**. Beide stehen im Access-Token, in den Feldern `aud` und `sub`. Kopiere nie einen Token in eine Webseite oder ein Issue.

## Wenn die Anmeldung nicht klappt

Bekommt ein Client `421`, hat er einen Hostnamen benutzt, den der Coach nicht annimmt. Setze `BODYHOOK_PUBLIC_URL`, oder lass den Reverse-Proxy den Hostnamen dieser Adresse schicken.

Bekommt ein Client `403`, hat er einen `Origin`-Header geschickt, den der Coach nicht annimmt. Ein Browser schickt diesen Header. Der Coach nimmt den Origin von `BODYHOOK_PUBLIC_URL` und die Origins von `localhost`, `127.0.0.1` und `[::1]` an.

Das Log des Coachs sagt, warum er einen Token abgelehnt hat, zum Beispiel `ExpiredSignatureError` (abgelaufen), `InvalidAudienceError` (falsche Audience), `InvalidIssuerError` oder `the discovery document names another issuer` (falscher `BODYHOOK_OIDC_ISSUER`), `DecodeError` (kein JWT, zum Beispiel Token-Typ Bearer) oder `this user is not allowed (...1234)`. Das Log enthält keinen Token. Der Client bekommt nur `401`.

Der Coach behält die Schlüssel des Anmeldedienstes eine Stunde lang. Nach einem unbekannten Schlüssel fragt er den Anmeldedienst erneut, aber höchstens einmal in 30 Sekunden. Eine Anfrage an den Anmeldedienst endet nach 10 Sekunden, und der Coach liest höchstens 1 MiB einer Antwort.
