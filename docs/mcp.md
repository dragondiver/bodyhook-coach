# MCP server

[Deutsch](mcp.de.md)

Status: draft. The MCP server can change until the first release.

The MCP server gives an AI model the [scores](scores/README.md). It runs in the same process as the [receiver](receiver.md), at the path `/mcp`, with streamable HTTP. It only reads.

**Health data goes to the AI provider.** The AI provider is the company that runs the model. When a model calls a tool, the result goes to the AI provider. The result is health data: scores, heart rate, heart rate variability, sleep times and workouts. Read the privacy terms of the AI provider before you connect a client.

The code calculates the scores. The model must not calculate or estimate them. Bodyhook Coach is not a medical device. It gives no diagnosis.

`/mcp` exists only if you set a token for it or a sign-in provider (see [settings](#settings)). Without them, the receiver is the same as before.

## Tools

Both tools only read. Their names and descriptions are in English.

| Tool | Input | Result |
|---|---|---|
| `get_day` | `date` (`YYYY-MM-DD`), default today | Recovery, sleep and strain of one day: number, measurements, rating, reasons and formula version |
| `get_trend` | `end_date`, default today. `days`, 1 to 28, default 28 | For each day: the three numbers, reasons and formula versions, without measurements |

Today is the day in the time zone of the [profile](profile.md). A date in the future is an error.

A missing value is `null`, and a reason says why. Each reason has a code and a text in the language of the profile. The [score documents](scores/README.md) describe the codes. A day without a workout has strain 0.

A reason also has the field `measurement`: `hrv`, `sleeping_heart_rate`, or `null` if the reason is about the whole score or day. A measurement with a reason is not in the recovery number. So a recovery number can come from one measurement only. Do not compare days directly if different measurements are behind their numbers. If both measurements have the same code, the list has one reason for each, with its own counts.

Each result has `data_received_at`, the time when the coach last received data. It counts only batches that the coach has processed. A day has the reason `day_not_complete` in two cases:

- The time in `data_received_at` is before the end of the day. A day ends at midnight in the time zone of the profile.
- At least one batch waits for processing. This includes a failed batch that stops the queue. A waiting batch can hold samples of any day, so each day of the result has the reason.

The numbers of the day stay as an interim state. The reason goes away when the app has sent data after the end of the day and no batch waits.

Recovery has no number until the coach has enough nights (see [recovery](scores/recovery.md)). The result says how many nights are available and how many are necessary.

The coach calculates one result at a time, and it calculates each result from the samples. It does not start a calculation for a client that has closed the connection. On a small computer, a trend of 28 days can take some seconds. The receiver takes batches meanwhile.

## Settings

| Variable | Meaning |
|---|---|
| `BODYHOOK_MCP_TOKEN` | A fixed token for Claude Code and scripts. The same rules as for `BODYHOOK_TOKEN`: 32 characters or more, without spaces. It must be different from `BODYHOOK_TOKEN`. |
| `BODYHOOK_OIDC_ISSUER` | The address of your sign-in provider. It must start with `https://`. Write it exactly as the provider writes it in `/.well-known/openid-configuration`, field `issuer`. |
| `BODYHOOK_OIDC_AUDIENCE` | The audience that the access token must have. |
| `BODYHOOK_OIDC_SUBJECTS` | The user IDs that may read, separated by commas. |
| `BODYHOOK_PUBLIC_URL` | The public base address of the coach, for example `https://coach.example.com` or `https://example.com/coach`. |

Set the three `BODYHOOK_OIDC_...` variables together or not at all. With them, `BODYHOOK_PUBLIC_URL` is necessary and must start with `https://`. The coach does not start with settings that are not complete or not valid. It starts when the sign-in provider is down.

The token of the app does not open `/mcp`. The MCP token does not open `/ingest`.

The coach accepts only the `Host` names `localhost`, `127.0.0.1`, `[::1]` and the host of `BODYHOOK_PUBLIC_URL` at `/mcp`. So set `BODYHOOK_PUBLIC_URL` if a client reaches the coach under another name.

## Profile

The scores need the [profile](profile.md). The coach reads the file at each tool call, so a change needs no restart. If the file is missing or not valid, the tools return an error that says what is wrong. The receiver continues.

With Docker Compose, the file is `config/profile.local.toml` next to `compose.yaml`. Compose mounts the folder `config` read-only at `/config`. Git and the image do not contain the file.

```sh
cp profile.example.toml config/profile.local.toml
chmod 755 config
chmod 644 config/profile.local.toml
```

The process in the container has the user ID 10001, so it must be able to read the file. With the mode `644`, each user of the computer can read it too. If other persons use the computer, give the file to the user ID 10001:

```sh
sudo chown 10001 config/profile.local.toml
sudo chmod 600 config/profile.local.toml
```

## Start

Add a token and the public address to the file `.env` next to `compose.yaml`, make the profile file and start again. `BODYHOOK_PUBLIC_URL` is necessary for access through the reverse proxy. Without it, the coach answers `421` there.

```sh
echo "BODYHOOK_MCP_TOKEN=$(openssl rand -hex 32)" >> .env
echo "BODYHOOK_PUBLIC_URL=https://coach.example.com" >> .env
docker compose up -d --build
```

## Reverse proxy

Put a reverse proxy with TLS in front of the coach (see [receiver](receiver.md)). The token is in each request.

If the coach has its own host name, forward all paths. Example for Caddy:

```
coach.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

With a path prefix, for example `https://example.com/coach`, the proxy must do two things:

1. Forward `/coach/...` to the coach and remove `/coach`.
2. With a sign-in provider: forward `/.well-known/oauth-protected-resource/coach/mcp` to the coach and keep the path. This path is at the root of the host, not below `/coach`.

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

Without a prefix, the path is `/.well-known/oauth-protected-resource/mcp`.

Check it. With the fixed token, send a request with the token. The reply is `200` with the two tools. A reply `421` says that `BODYHOOK_PUBLIC_URL` is missing or names another host.

```sh
curl -i https://coach.example.com/mcp \
  -H "Authorization: Bearer <BODYHOOK_MCP_TOKEN>" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

With a sign-in provider, check the metadata too. The first command gives the metadata. Its field `resource` must be the address that your client uses, with `/mcp`. The second command gives `401` with `resource_metadata` in the header `WWW-Authenticate`. Without a sign-in provider, there are no metadata: the first command gives `404`.

```sh
curl https://coach.example.com/.well-known/oauth-protected-resource/mcp
curl -i -X POST https://coach.example.com/mcp
```

## Connect Claude Code

Claude Code sends the fixed token as a header.

```sh
claude mcp add --transport http bodyhook https://coach.example.com/mcp \
  --header "Authorization: Bearer <BODYHOOK_MCP_TOKEN>"
```

Claude Code saves the token in its configuration file.

## Connect claude.ai

claude.ai signs in through your sign-in provider with your own OAuth client. It does not use the fixed token. See the [help article](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp).

1. Register a client at your sign-in provider with the redirect URI `https://claude.ai/api/mcp/auth_callback`.
2. In claude.ai, add a custom connector with the address `https://coach.example.com/mcp`.
3. In the advanced settings, enter the client ID and the client secret.
4. Connect and sign in.

The project tested these steps on 22 December 2026, with a separate Zitadel project and a path prefix behind Tailscale Funnel. The sign-in and a tool call worked.

## Connect ChatGPT

The project did not test these steps. They come from the documentation of OpenAI.

ChatGPT can use static credentials, so the sign-in provider needs no dynamic client registration ([custom MCP server](https://developers.openai.com/api/docs/guides/custom-mcp-server)). Add the server `https://coach.example.com/mcp` and enter the client ID and the client secret. ChatGPT shows a redirect URI ([authentication](https://developers.openai.com/plugins/build/auth)). Copy this address into the client at your sign-in provider. It can be different for each connection. The sources do not agree if the plans Plus and Pro can add a custom MCP server.

## Set up Zitadel

The coach works with each sign-in provider that supports OIDC and issues access tokens as signed JWTs. These steps use [Zitadel](https://zitadel.com). Make a separate project for the coach. Then a token for another server of yours does not open the coach.

1. Make a new project.
2. In the project, make an application of the type **Web**.
3. Select the response type **Code** and the grant types **Authorization Code** and **Refresh Token**.
4. Select the authentication method **Post**.
5. Enter the redirect URI of your client, for example `https://claude.ai/api/mcp/auth_callback`.
6. In the token settings, select the access token type **JWT**. The coach cannot check a token of the type Bearer.
7. Save the client ID and the client secret. Zitadel shows the secret one time.
8. In the instance, switch off the self-registration.
9. Set up a second factor for your user.

Then set the variables in `.env`:

```sh
BODYHOOK_OIDC_ISSUER=https://<instance>.zitadel.cloud
BODYHOOK_OIDC_AUDIENCE=<project ID>
BODYHOOK_OIDC_SUBJECTS=<your user ID>
BODYHOOK_PUBLIC_URL=https://coach.example.com
```

The audience is the **project ID** (Zitadel also calls it resource ID). The subject is your **user ID**. Both are in the access token, in the fields `aud` and `sub`. Never copy a token into a website or an issue.

## When the sign-in fails

A client that gets `421` used a host name that the coach does not accept. Set `BODYHOOK_PUBLIC_URL`, or let the reverse proxy send the host name of this address.

A client that gets `403` sent an `Origin` header that the coach does not accept. A browser sends this header. The coach accepts the origin of `BODYHOOK_PUBLIC_URL` and the origins of `localhost`, `127.0.0.1` and `[::1]`.

The log of the coach says why it rejected a token, for example `ExpiredSignatureError` (expired), `InvalidAudienceError` (wrong audience), `InvalidIssuerError` or `the discovery document names another issuer` (wrong `BODYHOOK_OIDC_ISSUER`), `DecodeError` (not a JWT, for example the token type Bearer) or `this user is not allowed (...1234)`. The log has no token. The client gets only `401`.

The coach keeps the keys of the sign-in provider for one hour. It asks the sign-in provider again for a key that it does not know, but not more than one time in 30 seconds. A request to the sign-in provider ends after 10 seconds, and the coach reads at most 1 MiB of a reply.
