# Athena Operations

This is the operator runbook for a local or tailnet Athena deployment. Athena is
still local-alpha software. The checks in this runbook improve failure detection;
they do not make Athena ready for direct public-internet exposure.

## Supported Runtime and Deployment Shape

Athena currently supports Python 3.12 only: package metadata requires
`>=3.12,<3.13`, and CI runs on Python 3.12. Do not deploy it under Python 3.11,
3.13, or an untested alternate interpreter.

The supported deployment starts through `athena-serve`: one Athena application
process with one uvicorn worker, one SQLite database on local storage, and one
attachment directory on the same host. Its only network modes are direct
loopback (`local`, the default) and an explicitly declared Tailscale address
(`tailnet`). There is no public mode.

A reverse proxy, tunnel, NAT rule, container port publication, or Tailscale
Funnel can expose even a loopback listener, and Athena cannot infer that external
state. Those publication shapes are not supported by this contract. The runtime
socket and Host guards remain useful defense in depth, but are not public
reachability detection. Athena does not currently claim public-internet, hostile
multi-tenant, multi-process, or high-availability safety.

Exactly one process runs the webhook-delivery and automation loops: the one
holding the lock beside the database (see
[Background Loops](#background-loops-webhooks-and-automation)). A second process
on the same database serves requests without them. The request, login and token
rate limiters are in-process, so each process counts on its own; more than one
process remains outside the supported deployment shape.

## Running the Commands

This runbook writes its commands bare: `athena-serve`, `athena-doctor`,
`athena-backup`. They are console scripts installed into the Python environment
Athena runs from, so a shell finds them only when that environment's `bin`
directory is on its `PATH`. The systemd unit under `deploy/systemd/` starts
`.venv/bin/athena-serve` inside the checkout. With a checkout at `/opt/athena`
(an example path), either call a command by its full path,
`/opt/athena/.venv/bin/athena-doctor`, or put the directory first for the shell
session:

```bash
export PATH="/opt/athena/.venv/bin:$PATH"
athena-doctor /var/lib/athena/athena.db
```

Run a command that writes (backup, restore, migrate, token, maintain) as the
account the service runs as, with the service's environment file loaded when the
command reads settings, so the files it creates belong to that account and it
sees the same `ATHENA_*` values. In the container the commands are on the
image's `PATH`; run them through `docker compose exec athena`, as
[DOCKER.md](DOCKER.md) shows.

| Command | What it does | Where |
|---|---|---|
| `athena-serve` | Starts Athena after its deployment preflight. | [Deploy Preflight](#deploy-preflight), [Startup Refusals](#startup-refusals) |
| `athena-doctor` | Checks a database, a deployment or a recovery bundle; `--migrate` applies pending migrations. | [Deploy Preflight](#deploy-preflight), [Upgrade](#upgrade) |
| `athena-seat-doctor` | Checks one agent's wiring against a running Athena. | [Deploy Preflight](#deploy-preflight) |
| `athena-backup`, `athena-restore` | Take and restore a database snapshot or a matched recovery bundle. | [Backup and Restore](#backup-and-restore) |
| `athena-token` | Mints a token for an account, on the host. | [Admin Token Bootstrap](#admin-token-bootstrap) |
| `athena-maintain` | Removes rows that have no further use. | [Growth and Retention](#growth-and-retention) |
| `athena-export`, `athena-export-run` | Export a project or space, or one run's replay artifact. | [Selective Portability Export](#selective-portability-export), [Run Replay Artifact Export](#run-replay-artifact-export) |
| `athena-map-source`, `athena-import-dry-run`, `athena-import-manifest`, `athena-import` | Map, validate and replay an import bundle. | [Selective Portability Export](#selective-portability-export) |
| `athena-field-guide` | Seeds the agent Field Guide as pages. | [QUICKSTART.md](QUICKSTART.md) |
| `athena-mcp` | The MCP server an agent's client starts. | [AI Agent Access (MCP)](#ai-agent-access-mcp) |
| `athena-demo` | A disposable seeded instance for a reviewer. | [QUICKSTART.md](QUICKSTART.md) |

## Runtime Configuration

Athena reads configuration from environment variables at process start.
Every table of variables in this document is generated from the one registry
in `src/athena/config.py` (`SETTINGS`); `tests/test_settings_registry.py` fails
when the code reads a variable the registry does not declare. No Athena process
reads any other `ATHENA_` variable. `athena-serve` and `athena-doctor` name, in
a single warning on standard error and without printing its value, every one in
their environment except the client-side names these documents and the examples
tell you to set in your own shell (`ATHENA_URL`, `ATHENA_ADMIN_TOKEN`,
`ATHENA_AGENT_TOKEN`, `ATHENA_ADMIN_PASSWORD`, `ATHENA_ISSUE_ETAG`). It comes
once the settings have loaded, before any other refusal of the start; an invalid
value of a declared setting is refused while they load, so that refusal comes
first and the warning does not:

```text
athena-serve: warning: ATHENA_ANONYMOUS_READ is set but is not an Athena setting, so it has no effect; check the spelling against the settings tables in docs/OPERATIONS.md
```

<!-- BEGIN GENERATED settings:server (scripts/generate_settings_doc.py; do not edit by hand) -->
| Variable | Default | Secret | Use |
|----------|---------|--------|-----|
| `ATHENA_DB` | `athena.db` | no | SQLite database path. Use an absolute path for a long-running service. |
| `ATHENA_NETWORK_MODE` | `local` | no | Supported listener policy: `local` permits only loopback; `tailnet` additionally permits exact numeric addresses in Tailscale's `100.64.0.0/10` and `fd7a:115c:a1e0::/48` ranges. There is no `public` value. |
| `ATHENA_ALLOWED_AUTHORITIES` | *(derived for local; required for tailnet)* | no | Comma-separated exact HTTP `Host` authorities, each with the listener's port, such as `athena.tailnet.example:8000` or `[::1]:8000`. A numeric authority must equal the numeric bind; a DNS authority is an operator assertion. No wildcard, suffix, userinfo, path, browser-numeric final label, internationalized/punycode label, or port range is accepted. |
| `ATHENA_LOG_LEVEL` | `INFO` | no | Level for Athena's own logs (`athena.*`). At `INFO` startup logs the migrations it applied and which background loops started, every request logs one line, and the loops log any swallowed error. Set `WARNING` for a quieter server (no request lines) or `DEBUG` when diagnosing. |
| `ATHENA_BOOTSTRAP_TOKEN` | *(empty; bootstrap disabled)* | yes | One-time credential for the first `POST /users`. Generate 32 random bytes as URL-safe text, present it in `X-Athena-Bootstrap-Token`, then remove it and restart. Values must be 32–255 visible ASCII characters. |
| `ATHENA_TRUST_ACTOR_HEADER` | `false` | no | Legacy application-factory identity fallback. The supported `athena-serve` launcher refuses to start when this is enabled; use password/OIDC login or a bearer token. |
| `ATHENA_COOKIE_SECURE` | `false` | no | Adds the HTTPS-only `Secure` flag to browser cookies for retained raw-factory HTTPS experiments. The current direct-HTTP `athena-serve` contract refuses `true`; by decision there is no supported TLS/proxy mode (SECURITY.md). |
| `ATHENA_SESSION_TTL_DAYS` | `14` | no | Browser session lifetime. |
| `ATHENA_MAX_REQUEST_BODY_BYTES` | `1048576` | no | Request body cap. A nonzero supported-launcher value must be at least `16384`, which carries the bounded bootstrap/login credential envelope; `0` disables the cap and is allowed only in local mode. Tailnet mode requires a positive value. Also caps attachment uploads (the whole request must fit), so raise it for larger files. |
| `ATHENA_IDEMPOTENCY_TTL_SECONDS` | `86400` | no | Retention for completed API idempotency receipts. Expired completed receipts are removed lazily. |
| `ATHENA_IDEMPOTENCY_LEASE_SECONDS` | `60` | no | Freshness window for an executing idempotency owner. Expiry never grants automatic takeover. |
| `ATHENA_IDEMPOTENCY_WAIT_SECONDS` | `5` | no | How long an identical concurrent retry waits for the owner to publish a result before receiving `409 idempotency_in_progress`. |
| `ATHENA_IDEMPOTENCY_MAX_RESPONSE_BYTES` | `1048576` | no | Largest successful response Athena will retain for safe replay. An overflow is fail-closed and becomes indeterminate. |
| `ATHENA_TOKEN_RATE_LIMIT_PER_MINUTE` | `120` | no | Per-bearer-token request ceiling for API/agent traffic. `0` disables it and is refused in tailnet mode. |
| `ATHENA_AGENT_RUN_STALE_SECONDS` | `90` | no | Maximum check-in age still labeled `reporting_recently`; older reports are `stale`. |
| `ATHENA_NO_PROGRESS_RENEWALS` | `3` | no | Renewals of one lease with no recorded work by its holder before the claim is raised as `no_progress`. `0` never raises it. |
| `ATHENA_AGENT_RUN_MAX_CHECKINS_PER_AGENT` | `1000` | no | Durable check-in row ceiling per agent. Existing ids remain refreshable at the ceiling; a new id replaces the agent's oldest check-ins of runs holding no live lease, and receives `409` only when none is left. |
| `ATHENA_WORKER_STALE_SECONDS` | `90` | no | Maximum worker-heartbeat age still labeled `reporting_recently`; older workers are `stale`. Cooperative presence, never process liveness. |
| `ATHENA_WORKER_MAX_PER_AGENT` | `50` | no | Worker-registry ceiling per agent. Existing workers stay refreshable at the ceiling; a new one is refused. |
| `ATHENA_RUN_CONTROL_TTL_SECONDS` | `3600` | no | Lifetime of a run control when the operator names none (at least `60`). Expiry is derived at read time; nothing sweeps or writes. |
| `ATHENA_LEASE_ROOT_CATALOG` | *(empty)* | no | Optional JSON catalog of operator-declared coordination roots for lease path declarations, parsed once at startup and never resolved against the filesystem. See ACTIVE_WORK.md for its exact shape. |
| `ATHENA_SLOW_REQUEST_LOG_MS` | `1000` | no | Requests slower than this are logged at `WARNING` with their route template, method, status and duration. `0` disables it. |
| `ATHENA_ANON_RATE_LIMIT_PER_MINUTE` | `0` (off) | no | Per-client-IP ceiling used by optional-identity REST reads and each signed-inbound attempt (forge and Icarus callbacks). It is not a global browser-request ceiling. Keyed by the accepted direct peer, never forwarding headers. Tailnet mode requires a positive value. |
| `ATHENA_LOGIN_RATE_LIMIT_PER_MINUTE` | `10` | no | Per-client-IP cap on `POST /login` attempts, checked before the password hash (bounds brute force and pbkdf2 CPU). Over the limit returns `429` with `Retry-After`. Keyed by the accepted direct peer, never forwarding headers. `0` disables it and is refused in tailnet mode. |
| `ATHENA_LOGIN_ACCOUNT_RATE_LIMIT_PER_MINUTE` | `5` | no | Per-**account** cap on `POST /login` attempts, keyed by the submitted email address rather than the resolved user, so a real address and an unknown one are throttled identically and the limiter cannot be used to test whether an account exists. Closes the axis the per-IP limit above leaves open: credential stuffing is distributed by construction. `0` disables it. See SECURITY.md for the denial-of-service trade. |
| `ATHENA_ANONYMOUS_READS` | `true` | no | When `false`, REST reads require an authenticated REST actor and browser routes require a resolved browser session, regardless of container visibility. Signing in and first-user creation stay reachable so the switch cannot lock out the operator. Bearer and trusted-header credentials remain REST/MCP-only and never satisfy the browser gate. Swagger UI and ReDoc follow that browser rule; OpenAPI, liveness, readiness, and build identity remain public metadata. Tailnet mode refuses to start until this is set explicitly, either way. `athena-doctor` prints the state, how many GET routes the credential gate lets a caller with none past, the public projects and spaces, and the reads no container scopes. |
| `ATHENA_DEFAULT_VISIBILITY` | `public` | no | Visibility new projects and spaces are born with (`public` or `private`). Ergonomics, not enforcement: it does nothing for containers that already exist, and nothing at all when `ATHENA_ANONYMOUS_READS=false` has already closed reads. |
| `ATHENA_LIVE_REFRESH_SECONDS` | `10` | no | How often the self-refreshing cockpit panels (fleet attention, active claimed work, run controls, an issue page's supervision block, and the navigation badge on every page) re-ask the server for their own markup. `0` turns polling off — the pages still render and say so, they just stop updating themselves. Any other value must be 5–3600; the floor is a load bound: each polling admin costs about `25 ms / interval` of server time (the navigation badge about 9 ms, which every signed-in tab polls, and the dashboard's attention card about 15 ms; measured with three agents each holding a claim, on a one-year and a three-year ledger alike). |
| `ATHENA_EGRESS_PRIVATE_HOSTS` | *(empty)* | no | Exact hostnames (comma-separated, case-insensitive, no wildcards) outbound webhook/dispatch POSTs may reach even though they resolve to private, loopback, or link-local addresses. Empty keeps the SSRF policy absolute. Set it when your webhook receiver or execution fleet legitimately lives on your own machine, LAN, or tailnet — e.g. `127.0.0.1` — and name only hosts you operate. Delivery still pins the connection to the resolved address. |
| `ATHENA_WEBHOOK_DELIVERY` | `true` | no | Run the in-process webhook delivery loop. Exactly one process per deployment may run it — see Background Loops. |
| `ATHENA_WEBHOOK_INTERVAL` | `5` | no | Seconds between webhook delivery passes. |
| `ATHENA_WEBHOOK_TIMEOUT` | `5` | no | Cap in seconds on each outbound webhook POST, so one slow receiver cannot stall the loop. |
| `ATHENA_AUTOMATION` | `true` | no | Run the in-process automation rules loop. Same single-runner rule as webhook delivery. |
| `ATHENA_AUTOMATION_INTERVAL` | `5` | no | Seconds between automation passes. |
| `ATHENA_UNPARK` | *(empty)* | no | Parked subsystems to serve again, comma-separated (automation, webhooks, graph, saved_filters, sprints), or all. A parked subsystem's routes answer 410, its MCP tools are hidden and its loop does not run. |
| `ATHENA_ATTACH_DIR` | `attachments` | no | Directory for uploaded attachment blobs. Use an absolute path owned by the service user; keep it outside any web-served directory (files are reachable only through the target-visibility-gated download route). |
| `ATHENA_ATTACH_MAX_BYTES` | `10485760` | no | Per-attachment size cap (bounded by `ATHENA_MAX_REQUEST_BODY_BYTES`). |
| `ATHENA_METRICS_TOKEN` | *(empty)* | yes | A bearer secret that reads GET /metrics and nothing else, for a Prometheus scraper; 32-255 visible ASCII characters. Empty leaves the route to administrators' tokens. |
<!-- END GENERATED settings:server -->

Typed configuration fails closed at import/startup. Boolean settings accept only
`1`, `true`, `yes`, `on`, `0`, `false`, `no`, or `off` (case-insensitive).
Integer and floating-point settings must parse, meet their documented minimum,
and, for floats, be finite. `ATHENA_LOG_LEVEL` must be exactly one of
`CRITICAL`, `ERROR`, `WARNING`, `INFO`, or `DEBUG` after case normalization. A
typo or out-of-range value aborts startup instead of silently selecting a default.

Password hashes written by this release carry a marker proving whether the
verified plaintext was within the new 1024-byte password bound. New password
writes also reject carriage returns and line feeds, which the shipped HTML
password input strips and therefore cannot reproduce. A valid legacy
four-part hash has no such evidence, so password-only recovery retains the
historical `1048576`-byte request envelope (or an unlimited local envelope).
After a successful login, Athena rewrites a legacy hash with a `bounded` or
`unbounded` marker. Before lowering the body cap on an upgraded instance, log in
once with each recovery password: a bounded credential can then use the 16384-byte
floor; an unbounded credential needs rotation, the historical cap, or a separate
live admin token/OIDC recovery path.

A normal local run, after completing first-user bootstrap:

```bash
ATHENA_DB=/var/lib/athena/athena.db \
ATHENA_ATTACH_DIR=/var/lib/athena/attachments \
athena-serve --host 127.0.0.1 --port 8000
```

A direct tailnet run must bind an exact Tailscale address, declare the exact
browser-facing Host authority, and keep every request limit enabled:

```bash
ATHENA_DB=/var/lib/athena/athena.db \
ATHENA_ATTACH_DIR=/var/lib/athena/attachments \
ATHENA_NETWORK_MODE=tailnet \
ATHENA_ALLOWED_AUTHORITIES=athena.your-tailnet.ts.net:8000 \
ATHENA_ANON_RATE_LIMIT_PER_MINUTE=120 \
athena-serve --host 100.64.0.10 --port 8000
```

The numeric address range is only a declared socket policy; it does not prove
that Tailscale ACLs are correct or that Funnel is disabled. Verify both outside
Athena. `athena-serve` fixes one worker, disables reload and proxy-header trust,
removes the Server banner, and applies a bounded concurrency ceiling. It rejects
wildcard, ordinary LAN, public, link-local, and hostname bind targets.

Raw `uvicorn athena.main:app` is an unsupported development escape hatch. With
no explicit `ATHENA_ALLOWED_AUTHORITIES`, its outer request boundary rejects
every HTTP request. It also bypasses the database, attachment, administrator,
worker, and bootstrap preflight even when an allowlist is supplied. Do not use it
as a service command.

The most dangerous of those omissions is the **request-limit check**, because it
fails quietly rather than loudly. Supply an allowlist and raw `uvicorn` serves
perfectly well in tailnet mode while skipping the rule that
`ATHENA_ANON_RATE_LIMIT_PER_MINUTE` must be positive — and that variable defaults
to `0` (off), unlike the other four limits, which default positive. The result is
a tailnet-reachable instance with anonymous reads and signed-inbound attempts
entirely unthrottled, and nothing in the logs to say so. `athena-serve` refuses to
start at all in that state:

```
athena-serve: tailnet network mode requires positive request limits: ATHENA_ANON_RATE_LIMIT_PER_MINUTE
```

This is not hypothetical. It is exactly what a real tailnet deployment did for
three days before being switched to the supported launcher, which surfaced it in
one refusal on the first restart.

For socket-activating supervisors and lifecycle tests, `athena-serve --fd N`
accepts one already-listening IPv4/IPv6 stream descriptor and cannot be combined
with `--host` or `--port`. The launcher duplicates the descriptor only to verify
its address, type, and listening state, then constructs a fresh application
pinned to that exact `(IP, port)`. The operating-system listener is necessarily
already open and may queue connections, but Athena/Uvicorn does not accept or
process their requests until every preflight check succeeds.

`athena-serve` refuses `ATHENA_COOKIE_SECURE=1`: it currently speaks direct HTTP,
and the browser would refuse to send a Secure login cookie back. There is no
supported direct-TLS or proxy/origin contract, by decision: transport encryption
is the tailnet's ([SECURITY.md](../SECURITY.md#transport-encryption-is-the-tailnets-job)).
The setting remains available to explicitly unsupported raw-factory HTTPS
experiments.

Outbound integrations are off until configured. Dispatch to an external
executor ([DISPATCH.md](DISPATCH.md)) needs both Icarus settings; the Buzz
radio needs its CLI, key file and relay URL:

<!-- BEGIN GENERATED settings:integrations (scripts/generate_settings_doc.py; do not edit by hand) -->
| Variable | Default | Secret | Use |
|----------|---------|--------|-----|
| `ATHENA_ICARUS_URL` | *(empty)* | no | Dispatch executor base URL (`POST {URL}/dispatch`). Dispatch is refused unless this and `ATHENA_ICARUS_SECRET` are both set. See DISPATCH.md. |
| `ATHENA_ICARUS_SECRET` | *(empty)* | yes | Shared HMAC secret for dispatch and its callbacks, both directions. |
| `ATHENA_ICARUS_TIMEOUT_SECONDS` | `10` | no | Per-request timeout in seconds for outbound dispatch. |
| `ATHENA_BUZZ_CLI` | *(empty)* | no | Path of the Buzz CLI the radio shells out to. The radio is off unless this, `ATHENA_BUZZ_KEY_FILE` and `ATHENA_BUZZ_RELAY_URL` are all set. |
| `ATHENA_BUZZ_KEY_FILE` | *(empty)* | no | Path of the signing key file the Buzz CLI uses. Athena stores no Buzz secret; it passes this path, never the key. |
| `ATHENA_BUZZ_RELAY_URL` | *(empty)* | no | Buzz relay URL the radio posts to. |
| `ATHENA_BUZZ_ASSIGN_CHANNEL` | `3fc2b270-cd0b-4a6b-afcd-f10471caffb2` | no | Buzz channel that assignment directives go to; override it if the channel is recreated. |
| `ATHENA_NOTIFY_URL` | *(empty)* | yes | Where Athena pushes what blocks agents to the operator (operator specification O4.1): an ntfy topic URL, or a Slack-compatible incoming-webhook URL with ATHENA_NOTIFY_FORMAT=slack. Empty pushes nothing. A private address also needs ATHENA_EGRESS_PRIVATE_HOSTS. |
| `ATHENA_NOTIFY_FORMAT` | `ntfy` | no | How the push is posted: ntfy (the line as the body, with Title and Click headers) or slack (a JSON text field, which Slack, Mattermost and Discord's /slack endpoint take). |
| `ATHENA_NOTIFY_INTERVAL` | `60` | no | Seconds between passes of the operator push. |
| `ATHENA_TRACE_URL_TEMPLATE` | *(empty)* | no | Where an event's W3C trace opens (operator specification O5): an http(s) URL containing {trace_id}, e.g. https://grafana.example/explore?traceId={trace_id}. The issue, run and lineage pages link each traced event there. Empty links nothing. |
| `ATHENA_PUBLIC_BASE_URL` | *(empty)* | no | Base URL Athena writes into links it sends out (Buzz messages, fleet assignment); empty sends the issue key without a link. |
<!-- END GENERATED settings:integrations -->

The repository's own scripts read two more. They configure no running
Athena; they are listed so the registry has no unlisted entry:

<!-- BEGIN GENERATED settings:tooling (scripts/generate_settings_doc.py; do not edit by hand) -->
| Variable | Default | Secret | Use |
|----------|---------|--------|-----|
| `ATHENA_COVERAGE_WORKERS` | `4` | no | pytest-xdist workers for `scripts/coverage.sh` and the gate's test stages. At the default the suite needs about 1.5 GiB of memory; set fewer on a smaller machine. |
| `ATHENA_PYTHON` | `.venv/bin/python` in the checkout | no | Interpreter `scripts/coverage.sh` runs the suite with; `scripts/gate.py` sets it to its own. |
<!-- END GENERATED settings:tooling -->

## Health Checks

- `GET /healthz` is a cheap liveness check and does not touch SQLite.
- `GET /readyz` opens SQLite and requires the database migration ledger to match
  the exact packaged migration inventory, with no missing, unknown, future, or
  unpackaged entry and with every applied migration checksum matching its packaged
  file.
- `GET /version` is a process-start identity snapshot and does not touch SQLite. It
  reports the package version, full Git commit, startup tree state, and whether the
  process found a Git checkout. This is public operational metadata, not an
  authentication or readiness signal.

Example:

```bash
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/readyz
curl -fsS http://127.0.0.1:8000/version
```

After every checkout update and process restart, compare the running snapshot with
the deployed checkout:

```bash
python scripts/check_runtime_provenance.py \
  --url http://127.0.0.1:8000/version \
  --checkout /absolute/path/to/athena
```

The checker fails when the commits differ, either tree is dirty, the process did
not start from a checkout, or the response is malformed. The sanitized systemd
service/timer templates under `deploy/systemd/` make that comparison recurring;
render and verify them as described in `deploy/README.md` before installation.

The supported normal `athena-serve` preflight requires a current migration
ledger before Athena/Uvicorn accepts traffic. It does not silently upgrade a
long-running database; apply release migrations in the explicit offline flow
below. Bootstrap and raw development-factory startup still apply pending
migrations transactionally. A failing `/readyz` means the app cannot safely use
the configured `ATHENA_DB` path or its migration ledger does not match this
build. `/readyz` does not run SQLite's full integrity check and does not inspect
attachment blobs; use `athena-doctor` for those checks.

Why it fails is in the log, not in the probe's answer: one line,
`database unavailable: <reason>`, when the reason first appears or changes,
and one, `database is available again`, when it clears. A probe every few
seconds does not repeat it.

**A database file that disappears is not recreated.** Once an instance has
started, a connection that finds its database file gone refuses: `/readyz`
and every request answer `503 unavailable`, and the log names the missing
path. SQLite would otherwise create an empty file there, and the instance
would look alive while every request failed on a missing table and the
original loss sat hidden behind the new file. Restore the file
([Restore a matched pair](#restore-a-matched-pair)) and the instance recovers
without a restart. `athena-serve` already refuses to start on a missing
database unless `--bootstrap` is given.

## Logs

Athena writes its log to standard error; the process manager keeps it
(`journalctl -u athena`, `docker compose logs athena`). Every line starts with
the time, the level and the logger.

Each request leaves one line on `athena.request`, at `INFO`:

```text
2026-11-24 19:40:41,929 INFO athena.request: request id=5f0c2a9be41d7c33 actor=7 tool=claim_issue method=POST route=/issues/{issue_id}/claim status=409 code=lease_held ms=3.1
```

| Field | What it is |
|---|---|
| `id` | The request's id. The response carries it as `X-Request-Id`. A caller may send its own `X-Request-Id` (1 to 64 of `A-Z a-z 0-9 . _ -`) and it is kept; anything else is replaced. |
| `actor` | The id of the account a token or a browser session resolved to. |
| `tool` | The MCP tool `athena-mcp` made the request for (it sends `X-Athena-Tool`). Two tools can share a route and every session reads `/users/me` at startup, so routes cannot say which tools were called; this can. A request from anything else has none. |
| `method`, `route` | The method and the route's template. Never the raw path or the query string, so no title, search term or token reaches the log. A request no route matched has no route. |
| `status`, `code` | The status, and the registered refusal code of a 4xx or 5xx JSON answer. |
| `ms` | Time to the last byte, in milliseconds. |

A field with nothing to say is `-`. To see what one agent did, filter on its
account id (`actor=7 `); to see what it was refused, add `status=4`. To count
which tools a fleet calls, count `tool=` values. `athena-serve`
turns off the web server's own access line, which this one replaces.

An unhandled error is logged once, at `ERROR`, as `unhandled error id=... method=...
route=...` followed by one traceback. The caller's 500 carries the same id in
`X-Request-Id`, so a report of a failed request names the line to look for.

A webhook delivery that fails is logged once per attempt, at `WARNING`, on
`athena.core.webhooks`: `webhook delivery failed: webhook=3 event=812 failures=2
error=http 503`. The webhook's URL is not logged; its row keeps the same error.
Nor does the activity log hold it: registering, pausing, resuming and deleting a
webhook record where it points (scheme, host and port) and nothing that can
carry a credential (user info, path, query). Rows written before this change
hold the whole URL, and every webhook is sent the log: if a webhook URL carried
a credential, rotate it.

`ATHENA_LOG_LEVEL=WARNING` drops the request lines and keeps refusals to start,
slow requests, failed deliveries and errors.

## Parked subsystems

Five subsystems are parked by default (operator specification O3.1):
`automation` (rules), `webhooks` (outbound subscriptions), `graph` (the graph
view, related items and the unlinked-mention finder), `saved_filters` and
`sprints` (the sprint lifecycle and the timeline). A parked subsystem's routes
answer 410 with code `parked`, why, and what to use instead, before any other
work and the same for every caller; a page answers inside the shell. Its MCP
tools leave every listing (`GET /users/me` lists what is parked, and
`athena-mcp` reads it at startup), its background loop does not run, and the
cockpit stops linking to it. Code and tables stay.

`ATHENA_UNPARK` serves them again: a comma-separated list of those names, or
`all`. Routes and pages read it per request; the loops and each MCP session
read it when they start, so restart the server for a loop and start a new
agent session for its tools. An unknown name is ignored, so a typo parks.

## What needs you: a push, and /metrics

Four things stop an agent until a person acts: an approval it waits for, a
question it asked you, a run control that expired before it was read, and a
claim that lapsed. Athena can push each to you once, and serve the attention
card's counts to Prometheus.

**The push.** Set `ATHENA_NOTIFY_URL` to an ntfy topic
(`https://ntfy.sh/<a-topic-only-you-know>` or your own server's) and Athena
posts each one as a line with a link, every `ATHENA_NOTIFY_INTERVAL` seconds
(60). For Slack, Mattermost, Discord's `/slack` endpoint or another
Slack-compatible incoming webhook, also set `ATHENA_NOTIFY_FORMAT=slack`. Set
`ATHENA_PUBLIC_BASE_URL` so the link opens your cockpit; without it the line
names the path. A request asked again is pushed again; the same one is not. A
pass with more than five new ones sends one message that counts them, so
turning the push on over a backlog sends one message. A failed send is logged
(without the URL) and tried on the next pass. The post uses the webhook
poster's protections: the address is pinned, redirects are refused, and a
private address needs `ATHENA_EGRESS_PRIVATE_HOSTS` (a self-hosted ntfy on
your tailnet, for example). It runs as a background loop, below.

**The scrape.** `GET /metrics` answers in the OpenMetrics format:
`athena_attention{signal="..."}` per attention signal, `athena_needs_you`
(their sum, the cockpit's figure), `athena_parked{subsystem="..."}` (1 parked,
0 served) and `athena_build_info{version="..."}`. Give Prometheus
`ATHENA_METRICS_TOKEN` (generate it as you would the bootstrap token): it reads
this route and nothing else.

```yaml
scrape_configs:
  - job_name: athena
    authorization:
      credentials_file: /etc/prometheus/athena-metrics-token
    static_configs:
      - targets: ["athena.tailnet.example:8000"]
```

An administrator's token reads it too; anyone else is refused 401 or 403. An
alert on `athena_needs_you > 0` for ten minutes is the push's backstop.

## Background Loops (Webhooks, Automation and the Push)

Athena runs up to three in-process background loops: webhook delivery (pushes
new events to registered webhooks), the automation rules engine (drains new
activity events, claims bounded UTC schedule slots, and fires matching rules'
actions), and the operator push (above). Webhook delivery and automation
default on, and neither runs while its subsystem is parked (see
[Parked subsystems](#parked-subsystems)); the push runs while
`ATHENA_NOTIFY_URL` is set. Scheduled-rule configuration and recovery semantics are
documented in [AUTOMATION_SCHEDULES.md](AUTOMATION_SCHEDULES.md).

Each loop runs in exactly one process per deployment, and Athena holds itself
to that. `athena-serve` starts the loops only after its listener is bound, so a
second start that fails on a port already in use runs nothing. The process that
runs them is the one holding an exclusive lock on `<database>.loops.lock`, an
empty file it creates beside the database (mode 600). A second process on the
same database, on another port, serves requests without the loops and logs one
line saying so:

```text
background loops: not started, another process holds /var/lib/athena/athena.db.loops.lock; this process serves requests only
```

`GET /readyz` reports which a process is, as `background_loops`: `running` (it
holds the lock and runs each enabled loop), `standby` (it does not run them) or
`disabled` (no loop is enabled, so no lock is taken: both subsystems parked,
the default, or `ATHENA_WEBHOOK_DELIVERY=0` and `ATHENA_AUTOMATION=0`). The lock is taken once, at start. A standby process does
not take over when the holder exits: restart it to make it the one that runs
the loops. The lock is advisory and local, so it does not hold across hosts or
on a network filesystem that does not support `flock`; Athena's supported shape
remains one process and one worker on one host, and a second process is an
operator-managed arrangement, not a supported HA mode.

For maintenance, first remove or drain inbound traffic, then ask the process
manager for a normal graceful stop and wait for the Athena process to exit. The
FastAPI shutdown path cancels both background tasks together and awaits them.
Only after the process has exited should you replace the database or attachment
directory. Do not use an abrupt kill as the normal backup/restore procedure.

Event-rule actions remain best-effort and at-most-once. Scheduled target actions use
durable per-target receipts with at most three attempts and action-run deduplication;
catch-up and target/action budgets prevent unbounded restart bursts. A failing action
never wedges the engine, but it is no longer silent. Each failure is logged at `WARNING`
and recorded on the rule (`failure_count`, `last_error`, `last_error_at`), shown as a red badge in
**Admin → Automation** and returned by `GET /automation/rules`, so a misbehaving rule
is visible rather than quietly dropping events.


## Project Blocked-Close Policy

Migration 0060 adds an optional project policy, disabled by default, that refuses
agent closes while canonical dependency blockers remain unresolved. Configure it
from **Project → Access** or with the exact-ETag REST workflow documented in
[WORKFLOW_GATES.md](WORKFLOW_GATES.md). Only a human project creator/admin can
change the flag.

Refusals are HTTP 409 with code `blocked_issue_close_policy`; they never include
blocker identities. Event and scheduled automation preserve the refusal as visible
rule failure state. An eligible human issue writer can override only through the
focused issue PATCH/browser confirmation, and the exception is audited in the same
transaction as the status transition.

Operational recovery is to resolve the blocker, remove an incorrect dependency,
use the explicit human override, or disable the project policy from a fresh project
ETag. Before upgrading a material database across 0060, take the normal matched
database and attachment snapshot. Athena migrations are forward-only; application
rollback requires restoring the pre-upgrade database with the older build.

The same forward-only rule applies to migration0082's immutable review candidates
and associations. Retain the old build and a matched pre-upgrade database/attachment
snapshot. An old build refuses the newer migration ledger; restore a separate
pre-upgrade snapshot to use it again. Candidate history written after that snapshot
will be absent: this is not a lossless downgrade. Rehearse upgrades and restoration
on synthetic copies; repository delivery does not authorize a live migration or
restart. Migration 0083 adds exact-version review requests. Selective project exports omit these operational associations. Full database backups retain them. See [REVIEW_QUEUE_SPEC.md](REVIEW_QUEUE_SPEC.md) and [REVIEW_REQUEST_SPEC.md](REVIEW_REQUEST_SPEC.md).

## Single Sign-On (OIDC)

SSO is off only when all four connection settings are unset; in that state the
SSO routes 404 and the login page shows no SSO button. Supplying only some of the
four settings is rejected at startup with the missing variable names. Supplying
all four enables SSO. Local email+password login remains available — SSO is an
additional authentication path.

Complete the local [first-user bootstrap](#first-user-bootstrap) before the
first SSO login. Athena refuses fresh-account SSO provisioning until an
administrator exists, so a default-role member cannot consume the one
credentialed bootstrap grant and leave the instance with no administrator.
Already-linked identities continue to resolve normally.

<!-- BEGIN GENERATED settings:oidc (scripts/generate_settings_doc.py; do not edit by hand) -->
| Variable | Default | Secret | Use |
|----------|---------|--------|-----|
| `ATHENA_OIDC_ISSUER` | *(empty)* | no | The IdP's issuer URL; its `/.well-known/openid-configuration` is discovered from it. |
| `ATHENA_OIDC_CLIENT_ID` | *(empty)* | no | Client id registered with the IdP. |
| `ATHENA_OIDC_CLIENT_SECRET` | *(empty)* | yes | Client secret registered with the IdP. |
| `ATHENA_OIDC_REDIRECT_URL` | *(empty)* | no | This app's callback URL. Must exactly match what the IdP has registered. |
| `ATHENA_OIDC_ALLOWED_DOMAINS` | *(empty)* | no | Optional comma-separated email-domain allow-list for first-login auto-provisioning (e.g. `acme.com,acme.io`). Empty = any domain the IdP asserts. Set it to lock SSO to your organization. |
<!-- END GENERATED settings:oidc -->

The supported direct-HTTP launcher applies a stricter recovery check than the
general application factory: the issuer must be a visible-ASCII HTTPS URL
without credentials, query, or fragment, and `ATHENA_OIDC_REDIRECT_URL` must be
exactly `http://<allowed-authority>/auth/callback` for this listener. This proves
that the configured callback returns to Athena's declared boundary; it cannot
prove IdP discovery reachability, client registration, DNS, or possession of the
external account.

## Deploy Preflight

Run deployment mode before switching a service to a restored or migrated
database. The positional paths must exactly match the process environment:

```bash
ATHENA_DB=/var/lib/athena/athena.db \
ATHENA_ATTACH_DIR=/var/lib/athena/attachments \
athena-doctor /var/lib/athena/athena.db \
  --attach-dir /var/lib/athena/attachments \
  --deployment \
  --host 127.0.0.1 \
  --port 8000
```

The command runs SQLite's full `PRAGMA integrity_check` and foreign-key check,
requires the applied migration ledger to match the exact packaged inventory and
checksums, and requires the live logical schema to exactly match a freshly
migrated database from that inventory. With
`--attach-dir`, it also checks that the directory exists, is writable, and
reconciles its direct entries against the selected database. It fails on missing,
tampered, size-mismatched, unreadable, or non-regular blobs; orphan files; and an
unsafe storage root. Symlinks, FIFOs, devices, sockets, and directories are not
followed or hashed. Findings are reported as category counts, not blob names or
content.

`--deployment` additionally requires absolute matching paths, the configured
network/Host policy, no bootstrap token, actor-header trust off, at least one
active administrator, and at least one active administrator with a structurally
valid password hash, live admin-scoped token, or identity linked to the
preflighted OIDC issuer. It proves that a credential path is configured, not
that the operator still possesses the password/token or that the IdP is
reachable. Its `--host` and `--port` must exactly mirror the subsequent
`athena-serve` listener. For tailnet, pass that exact Tailscale numeric address
and port. The doctor has no `--fd` mode; for socket activation, inspect the
descriptor and pass its numeric address and port here.

Without `--deployment`, the check-up also walks the activity trail's hash
chain (migration 0072) in bounded windows and reports
`activity chain: ok (N entries verified; anchor event A; head …)` — or fails
naming the first broken link. A database that predates the chain reports
`not present` rather than failing. The walk is read-only: a broken chain is a
finding to investigate against a backup whose head hash you noted, never
something doctor repairs (see
[`TRAIL_INTEGRITY.md`](TRAIL_INTEGRITY.md)).

Every doctor mode emits a bounded scope receipt alongside its existing output.
On success it follows the existing check lines; on failure it precedes the
existing error line. It names the mode (`plain`, `deployment`, or
`recovery-bundle`), the escaped positional subject path, and each check as
`passed`, `failed`, or `not evaluated` with a short reason. Plain mode reports
attachments as not evaluated when `--attach-dir` is omitted. Deployment mode
reports the full activity-chain walk as not evaluated; its successful `ok`
therefore covers deployment configuration, database, attachments, administrator
recovery, and network checks only. Recovery-bundle mode reports the immutable candidate's
database, attachment, and activity-chain checks. Omitted checks are explicit
so the final `athena-doctor: ok` is not mistaken for the same coverage in every
mode.

`athena-doctor` detects but does not repair attachment divergence. Omitting
`--attach-dir` omits all attachment checks. It does not apply migrations unless
`--migrate` is passed.

For an intentional offline upgrade, gracefully stop Athena first, take a matched
database and attachment-directory recovery pair, and retain the older build.
Then apply the forward-only migrations:

```bash
athena-doctor /var/lib/athena/athena.db --migrate \
  --attach-dir /var/lib/athena/attachments
```

Run `athena-doctor --deployment --host <exact-ip> --port <exact-port>` after the
migration, start `athena-serve` with the same listener values, and follow it with
the service-level `/readyz` check. For a first install, use the dedicated
[First User Bootstrap](#first-user-bootstrap) flow instead.

### What the instance answers without a credential

Plain and deployment modes of `athena-doctor` also print one line of this shape
(here with anonymous reads on):

```text
anonymous reads in this environment: on (ATHENA_ANONYMOUS_READS is not set; the default is on); N of M GET routes let a caller with no credential past the credential gate (R of RM REST routes, B of BM browser routes, D OpenAPI documents); past the gate a route may still ask the viewer to sign in, or answer 404 for a hidden or absent row or for single sign-on that is not configured; public containers: P of PM projects (KEY, ...), S of SM spaces (KEY, #ID, ...); readable whatever a container's visibility: issues with no project: K; labels, the activity feed and its CSV export, and fleet metrics; set ATHENA_ANONYMOUS_READS=false to require a credential for every read
```

The setting is the one in the environment the doctor runs in, which is why the
line says so: run it with the service's environment to learn the service's.
It says whether the variable was set or left at its default, which stays on.

The route count comes from the application's own routes, each asked the way
its identity dependency decides: a REST route that requires a credential never
counts, one with an optional identity counts while anonymous reads are on, and
one with no identity dependency (health, readiness, version, the OpenAPI
documents) always counts; a browser route (a page, its JSON and CSV helpers,
the sign-in routes) counts when the browser-session gate lets a signed-out
request through. It is what the credential gate admits, not what answers: past
the gate a page may still answer a signed-out viewer with its own sign-in
prompt, and a route may answer 404 for a hidden or absent row or for single
sign-on that is not configured, so fewer routes answer than the count. The
doctor prints the count stored with the release (`athena.exposure`), so it does
not build the application; the test suite recomputes it from the routes and
fails when a route changes it.

Public projects and spaces are named by key when the key has a project key's
shape (a letter, then up to nine letters or digits), and as `#<id>` otherwise,
at most ten of each; a private one is never named. Some reads are scoped to no
container, so they answer a caller with no credential while anonymous reads are
on even when every project and space is private: issues with no project (the
line counts them), labels, the activity feed and its CSV export, and fleet
metrics.

The first start, `athena-serve --bootstrap`, prints one line saying what
anonymous reads are. In tailnet mode `athena-serve` refuses to start, and
`athena-doctor --deployment` refuses, until `ATHENA_ANONYMOUS_READS` is set
explicitly to `true` or `false`.

### The seat doctor — proving one agent's wiring

`athena-doctor` checks the server's side of the world; `athena-seat-doctor`
checks one **agent seat's** side — from wherever that seat actually runs.
It needs the `[mcp]` extra (`pip install athena[mcp]` — httpx lives there,
not in the base server install):

```bash
ATHENA_BASE_URL=http://100.x.y.z:8300 ATHENA_TOKEN=ath_... \
  athena-seat-doctor --expect-scopes read,issue:write
```

It walks the links in diagnostic order — `/healthz` (server there at all),
`/users/me` (token live, account usable, scopes as expected), `/desk` (the
agent surface answering) — and stops loudly at the first broken one, so the
failure names the layer. `--expect-scopes` is an exact-set assertion: a
narrower token silently breaks the seat, a wider one is authority nobody
reviewed. Run it after onboarding an agent, after any token rotation, and
after a deploy move; [`AGENT_BOOT.md`](AGENT_BOOT.md) names it as the
wire-first proof a seat must pass before its rules file adopts the boot block.

## Startup Refusals

`athena-serve` refuses to start, and `athena-doctor` fails, rather than serve a
database it cannot trust. Each refusal is one line on standard error that
states the condition, names the database file and the object it is about (a
migration file, a schema object), and ends with what to do. Every refusal
still refuses. The line is printed with control characters escaped, so nothing
a database or a path holds reaches the terminal raw.

A command is printed only where it runs exactly as printed and does what its
line says, in the state the line is printed for; otherwise the line states the
condition and names the section of this runbook to follow, and prints no
command. So a path holding a control character gets no command, a start
command carries the `--host` and `--port` of the start that was refused (and
none is printed for an inherited `--fd` listener, or by `athena-doctor`), and a
`chmod` names only the file or directory a write would fail on.
`tests/test_startup_refusals.py` runs every printed command in a scratch copy
of each state it is printed for. For example:

```text
athena-serve: database is missing migrations: 0084_title_link_bindings.sql, 0085_desk_cursor_repair.sql (database /var/lib/athena/athena.db); this Athena release has migrations the database has not applied; stop Athena first, then keep a copy of the database with its -wal and -shm files: `mkdir -m 700 /var/lib/athena/athena.db.kept && for f in /var/lib/athena/athena.db /var/lib/athena/athena.db-wal /var/lib/athena/athena.db-shm; do if [ -e "$f" ]; then cp -p "$f" /var/lib/athena/athena.db.kept/; fi; done`, then apply them: `athena-doctor /var/lib/athena/athena.db --migrate`
```

No remedy restores over the database in one step. Where the answer is a
restore, the line first says to stop Athena and keep a copy of the database
with its `-wal` and `-shm` files (a plain file copy: `athena-backup` opens the
database through SQLite, which fails on a damaged file), then points at
[Restore a matched pair](#restore-a-matched-pair). `mkdir` refuses an existing
copy, so the keep command never overwrites one.

| The line says | What it means | What to do |
|---|---|---|
| `database does not exist` | `ATHENA_DB` names no file. Normal start never creates a database. | If `ATHENA_DB` is wrong, set it to the existing database. For a new instance at that path, in one shell run the export and the bootstrap start below, then create the first user from that shell as [First User Bootstrap](#first-user-bootstrap) shows; the token lives in that shell, which is what lets it create the user |
| `database is not migrated: schema_migrations is missing`, `file is not a database`, `bootstrap refuses an existing database that is not recognized as Athena`, `bootstrap refuses an existing database without an applied Athena schema` | The file is not an Athena database. Bootstrap never takes over a file that holds other data. | `ATHENA_DB` is likely wrong: set it to the Athena database. For a new instance, choose a path in a directory of its own and follow [First User Bootstrap](#first-user-bootstrap); no path is printed |
| `database is missing migrations` | This release has migrations the database has not applied. Normal start never migrates. | Stop Athena, keep a copy, then apply them with the migrate command below (see [Deploy Preflight](#deploy-preflight)) |
| `schema_migrations checksum metadata is missing` | An older Athena wrote the migration ledger without checksums. The migration runner adds them. | Stop Athena, keep a copy, then the migrate command |
| `database has future migration`, `applied migration is not packaged`, `database has unknown applied migration` | A newer Athena release migrated this database. | Run that release; or stop Athena, keep a copy, and restore a backup taken with this release |
| `migration checksum mismatch` | The database applied different SQL under that file name than this release ships. | Run the release that applied it; or stop Athena, keep a copy, and restore |
| `database schema does not match the packaged Athena schema` | The schema was changed outside Athena's migrations; the line names each `missing`, `unexpected` or `changed` table, index, trigger or view. | Stop Athena, keep a copy, and restore a backup taken with this release |
| `... is not part of this release's schema` (when every difference is `unexpected`) | Something added a table, index, trigger or view that Athena does not make; nothing Athena needs is missing. | If you or a tool added it, stop Athena, keep a copy, and remove it; no restore is needed |
| `database integrity check failed`, `database foreign key check failed`, `database disk image is malformed` | SQLite reports the file damaged, or rows point at rows that do not exist. | Stop Athena, keep a copy, and restore a verified backup |
| any other line naming `schema_migrations` | The migration ledger is damaged (an invalid, duplicate or non-contiguous row). | Stop Athena, keep a copy, and restore |
| `invalid migration inventory entry`, `duplicate migration sequence`, `migration inventory is missing`, `migration is not valid UTF-8`, `no Athena migrations were found` | The installed package's own migration files are damaged. | Reinstall this Athena release from the wheel or checkout it came from |
| `... : database ... cannot be written` (`database file is not writable`, `data directory is not writable`, `attempt to write a readonly database`, `unable to open database file`) | Athena must write the database and create `athena.db-wal` and `athena.db-shm` beside it. `athena-serve` checks, before starting, whether the account it runs as could write them (what a write would meet, not the mode bits, so a root-run instance with a 0400 file still starts); `athena-doctor --deployment` only warns, since the account running it may be an operator account. | The line names only what a write would fail on: the file, `chmod u+w /var/lib/athena/athena.db`, or the directory, `chmod u+w /var/lib/athena`, printed when the account may run it (it owns the path, or is root). It prints no command when the path belongs to another account, the directory is shared (sticky or world-writable: give the database a directory of its own), the filesystem is mounted read-only (remount it read-write), or the modes already allow the write (an immutable attribute or a missing capability) |
| `... is a directory, not a database file` | `ATHENA_DB` names a directory. | Set `ATHENA_DB` to the database file itself |
| `... does not exist, so the data directory ... cannot be created` (from `--bootstrap` or `athena-doctor --migrate`) | Athena creates only the database's own directory. | Create it and the data directory as [First User Bootstrap](#first-user-bootstrap) does, or set `ATHENA_DB` to the existing database |
| `... is a symbolic link to ..., whose directory ... does not exist` | `ATHENA_DB` is a link into a directory that is missing. | Create that directory, or point the link or `ATHENA_DB` at the database |
| `a part of ... is a file, not a directory` | A component of the path is a file. | Set `ATHENA_DB` to a path inside a directory |
| `migration NNNN_name.sql failed` (from `--bootstrap` or `athena-doctor --migrate`) | That migration met a schema it does not expect. It was rehearsed on a private copy first and was not applied. | Stop Athena, keep a copy, restore a backup taken before the drift, then apply migrations as [Deploy Preflight](#deploy-preflight) shows. No migrate command is printed: in this state it would fail again |
| `bootstrap startup requires a database with zero users` | The database already has users. | Start it normally, without `--bootstrap` and without the token, with the same `--host` and `--port` the line carries |

The commands, with this runbook's path, for a start without `--host` or
`--port` (a refusal prints them with its own path and listener arguments):

- keep a copy (stop Athena first): `mkdir -m 700 /var/lib/athena/athena.db.kept && for f in /var/lib/athena/athena.db /var/lib/athena/athena.db-wal /var/lib/athena/athena.db-shm; do if [ -e "$f" ]; then cp -p "$f" /var/lib/athena/athena.db.kept/; fi; done`
  It never overwrites a copy: where `athena.db.kept` is there from an earlier
  refusal, the refusal names it and prints no command until it is moved
  elsewhere.
- migrate: `athena-doctor /var/lib/athena/athena.db --migrate`
- bootstrap, in one shell: `export ATHENA_BOOTSTRAP_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"`, then `athena-serve --bootstrap`
- start normally after bootstrap: `env -u ATHENA_BOOTSTRAP_TOKEN athena-serve`
- write access: `chmod u+w /var/lib/athena/athena.db` for the file, `chmod u+w /var/lib/athena` for the directory

## Attachment Storage Integrity

New uploads are written to a private, unique sibling staging file, flushed and
fsynced, then atomically replaced into their random server-owned name. The
containing directory is fsynced before the metadata-and-activity transaction
commits, so a reader that can resolve the committed row never receives a partially
written blob. Audit, notification, run-binding, insert, write, publication, and
commit failures roll back SQLite state and synchronously attempt to remove the new
blob. If that rollback cleanup also fails, both errors surface together and
reconciliation can detect the residual orphan. Downloads open the
server-generated name through a descriptor-anchored, no-follow regular-file check
rather than a pathname check followed by a second open.

SQLite and the filesystem are still separate durability domains. An abrupt
process or host failure in the narrow publication/commit window can leave an
orphan file, and external filesystem damage can leave a missing, size-mismatched,
or checksum-mismatched row. The deterministic reconciliation used by
`athena-doctor --attach-dir` reports those states and fails closed on symlinks and
other non-regular entries instead of following or hashing them.

Attachment deletion commits the metadata removal and its activity/notification
facts together before the filesystem unlink. If unlink or directory sync fails, the
operation raises rather than silently claiming complete cleanup; the audit event still
records the committed removal. An unlink failure can leave an orphan for doctor to
detect; a directory-sync failure after removal still raises because durability is
uncertain. Hard page deletion attempts blob, outgoing-link, and search cleanup
independently and reports every failure. Do not manually delete or merge files solely
from a category count.

An attachment id is never issued twice (migration 0101). Before it, deleting the
newest attachment let the next upload take its id, and a page or comment that
still named the deleted file showed the new one. The migration copies the
attachment table (metadata only; no blob moves) and starts the id sequence above
every id that exists and every `/attachments/N` a stored body names. An id
deleted before the migration that no body names may still be issued once more.
Keep the service stopped, preserve a recovery copy, and reconcile the database
with the intended attachment snapshot first.

## Growth and Retention

What the database keeps, and what removes it:

| Rows | Kept | Removed by |
|---|---|---|
| The activity trail and its hash chain | For ever. Every audit, undo, replay and export reads it, and the chain proves it is whole. | Nothing. No command prunes it. |
| Unread notifications | Until read. | Nothing. |
| Read notifications | 90 days after they were read. | `athena-maintain` |
| Browser sessions | Until they expire (`ATHENA_SESSION_TTL_DAYS`) or the user logs out. | Logging out; `athena-maintain` for one that expired without it. |
| Idempotency receipts | Until they expire (`ATHENA_IDEMPOTENCY_TTL_SECONDS`). A key whose outcome is unknown has no expiry and is kept. | `athena-maintain`. A keyed write also removes up to 100 expired receipts as it runs. |
| Run bindings, approval requests, lease generations, webhook state | For ever. They are small and each is evidence of a decision. | Nothing. |

`athena-maintain` is the only thing that removes rows for age, and no request
does it as a side effect. Run it on a schedule; once a day is plenty:

```bash
athena-maintain /var/lib/athena/athena.db
```

It prints what it removed, one line per kind, and is safe beside a running
Athena: it removes a few hundred rows per transaction, so a write waits behind
it for one short batch at most. `--dry-run` counts and removes nothing:

```bash
athena-maintain /var/lib/athena/athena.db --dry-run
```

`--read-notification-days` changes how long a read notification is kept (`0`
removes every read one). The database file does not shrink when rows are
removed: SQLite reuses the freed pages for later writes.

## Backup and Restore

By default, `athena-backup` snapshots only the SQLite database. It does **not**
include any blob under `ATHENA_ATTACH_DIR`. A database-only snapshot can be taken
online:

```bash
athena-backup /var/lib/athena/athena.db /backups/athena-$(date -u +%F).db
```

`athena-backup` uses SQLite's online backup API, so Athena may stay running
while that database-only backup is taken. It refuses to overwrite an existing
backup unless `--overwrite` is passed. Such a snapshot is not a complete recovery
point for an instance that has attachments.

For local retention, keep the newest matching snapshots in the destination
directory:

```bash
athena-backup /var/lib/athena/athena.db /backups/athena-$(date +%F).db --keep 14
```

With `--keep`, the default retention glob is `<source-db-stem>-*.db`
(`athena-*.db` for `athena.db`). Pass `--retention-glob 'name-*.db'` for another
file-name pattern. Retention never walks directories; it only deletes older
matching sibling files after the new backup succeeds.

### Create and verify a matched recovery bundle

A native recovery bundle binds one SQLite snapshot to exactly the attachment rows
visible in that snapshot. The service may remain online while it is captured:

```bash
SNAPSHOT_ID="$(date -u +%Y%m%dT%H%M%SZ)"
SNAPSHOT_DIR="/backups/athena-${SNAPSHOT_ID}"
athena-backup /var/lib/athena/athena.db "$SNAPSHOT_DIR" \
  --recovery-bundle \
  --attach-dir /var/lib/athena/attachments
athena-doctor "$SNAPSHOT_DIR" --recovery-bundle
```

The database snapshot is the membership authority. A post-snapshot upload and an
uncommitted published blob are correctly omitted; unrelated live orphan files are
also omitted. If a snapshot-visible blob is deleted, replaced, or changed before it
can be copied, the command fails without publishing the destination. Retry after
the concurrent operation completes. If capture repeatedly loses that race, drain
traffic and gracefully stop Athena before retrying.

The bundle has one exact, private layout: `manifest.json`, `athena.db`, and an
`attachments/` directory. Creation refuses an existing destination and never
combines bundle mode with overwrite or retention. It stages beside the destination,
checks the complete candidate, publishes it without clobbering a path that appeared
concurrently, and syncs the parent directory. If the command says publication
succeeded but parent-directory durability is uncertain, preserve the named bundle
and verify it; do not assume either success or absence. The SQLite staging file stays
descriptor-pinned while the online backup writes through `/proc/self/fd`; replacing
its temporary directory entry cannot redirect those writes to another file.

Athena does not recursively delete a failed staging tree: pathname deletion has no
inode precondition and could remove a concurrently substituted directory. Before
publication, an error therefore reports the exact private `.tmp` stage retained at
mode `0700`. A parent-path race detected immediately after publication is retracted
through the already-open parent descriptor and retains the same private stage. Inspect
that stage, preserve it while diagnosing the failure, and remove it explicitly only
after confirming its identity. Athena does not undo an external move of the parent
itself. On a prepublication failure, Athena does not move its candidate to the
requested name; that name may still exist if another actor won the no-clobber race,
so do not attribute it to Athena without inspection and verification. A reported
postpublication rollback failure also requires manual inspection. An operator
interrupt follows the same retention rule before the operation's final success
boundary: the CLI exits `130` and prints the retained stage path instead of hiding it
behind a traceback. If the destination exists across a caller-frame interrupt, the
CLI reports its ownership and durability as unknown rather than claiming success.

<a id="supported-platform"></a>**Supported platform: recovery is Linux-only, by
decision.** Bundle capture and scratch materialization require Linux with mounted
`procfs` and `renameat2(2)` no-replace support, and that is the supported contract,
not a gap waiting on a port: there is no portable primitive that publishes a
directory atomically without clobbering, and every off-Linux substitute gives up the
atomicity guarantee this path exists to provide. `athena-doctor` prints a warning in
every mode on any platform that lacks either primitive, so a macOS or BSD install
learns this when it is set up rather than when a restore fails. Decided 2026-11-26
(`docs/decisions/2026-11-26-owner-decisions.md`). Those primitives keep opened source
and destination directories descriptor-pinned across the operation. The commands
fail closed when that platform contract is unavailable. POSIX does not provide one
operation that atomically couples an ancestor-containment decision to a rename. Keep
the source root, destination parent, and their ancestors trusted and stable; do not
rename them while either command runs. Athena checks containment immediately before
and after publication and again after syncing the parent, and retracts a race it
observes. That is consistency and race detection, not a security boundary against a
malicious process with the same filesystem privileges: such a process can move a
completed artifact after the final check. POSIX also has no inode-conditioned rename,
so the same trust and stability precondition applies while Athena retracts a detected
publication; a reported rollback failure requires inspection of the destination
parent and its relevant directory entries rather than assumptions about either name.

`athena-doctor --recovery-bundle` is source-read-only. It rejects weak permissions,
unexpected files, malformed or inconsistent manifest data, SQLite corruption,
foreign-key or migration/schema drift, and missing, extra, non-regular, or changed
attachment blobs. It does not create SQLite sidecars or a writable probe in the
bundle. Before certifying the bundle, it also runs the existing bounded activity
chain verifier against the private immutable database candidate. The scope
receipt gives the number of verified entries, anchor event, checked-through
event, and count of pre-adoption rows that remain outside the chain claim. A
mismatch refuses the bundle and reports only its event id and reason code; it
does not print activity-row details, repair, or rechain. The bundle source stays
unchanged. This full walk runs during recovery bundle capture and verification,
and in plain doctor; it is not added to service startup or `/readyz`.

Capture still publishes a complete bundle when its chain walk finds a mismatch.
`athena-backup` warns on stderr with the event id, reason code, and a follow-up
`athena-doctor <bundle> --recovery-bundle` command. That strict check fails on the
broken chain and names the explicit emergency-drill flag; scheduled jobs still
stop before copying the bundle off-host, and the captured evidence remains at the
requested target. Other capture failures still prevent publication.

If all recent bundles have a broken chain and the live database is lost, an
operator may explicitly materialize one for emergency inspection:

```bash
athena-doctor "$SNAPSHOT_DIR" --recovery-bundle \
  --drill-dir "$DRILL_DIR" --accept-broken-chain
```

This flag is valid only with both `--recovery-bundle` and `--drill-dir`; automated
jobs must never use it. The doctor reports the chain check as failed with its
mismatch and states that the operator accepted it for this drill. The scratch
copy is not a verified recovery point: Athena does not repair or rechain it, and
the flag does not certify the bundle.

To enforce a local freshness policy, measure conservatively from capture start:

```bash
athena-doctor "$SNAPSHOT_DIR" --recovery-bundle \
  --max-recovery-point-age-seconds 900
```

One successful capture does not prove that a recurring 15-minute schedule exists.
Copy the complete directory to storage on another host or failure boundary, preserve
its modes, and run the same verifier there. The internal hashes prove consistency,
not authenticity or encryption: anyone able to rewrite both content and manifest can
forge them. Apply storage encryption and access control outside Athena, and retain
the matching Athena wheel/version with the bundle. The manifest's nonempty
`athena_version` value is provenance metadata, not a compatibility or authenticity
decision; the verifier reports it but relies on the exact packaged migration/schema
contract and content hashes for the checks it can actually prove.

Exercise data materialization into a new, absent scratch directory without touching
live paths:

```bash
DRILL_DIR="/var/tmp/athena-recovery-drill-${SNAPSHOT_ID}"
athena-doctor "$SNAPSHOT_DIR" --recovery-bundle \
  --drill-dir "$DRILL_DIR" \
  --max-data-recovery-seconds 120
```

The duration covers bundle verification and local database/attachment
materialization only. It is a data-recovery measurement, not RTO: it excludes host
and configuration recovery, service startup, readiness, network/DNS, and traffic
restoration. The scratch database must be byte-for-byte identical to the verified
bundle database; validating only its schema or attachment rows is insufficient. A
completed drill that exceeds the threshold is retained for inspection but exits
nonzero. Inspect and remove drill trees and any explicitly reported failed stages
under the operator's normal retention process; neither doctor nor backup deletes
them.

### Restore a matched pair

Restoration is an offline operation. Drain traffic, gracefully stop Athena, and
wait for the process to exit. Before changing either target, create a separate
pre-restore recovery pair of the current database and attachment directory. Keep
that pair until the restored instance has passed operator acceptance.

Select the exact matched recovery bundle first. Set `BACKUP_DIR` in the operator
shell to that directory, then materialize it once into a new writable scratch drill.
`BACKUP_DIR` may be read-only recovery media. Never pass its `athena.db` directly to
`athena-restore`: that legacy command opens its candidate through SQLite's normal
read-write path and may create transient sidecars. The byte-exact drill is the only
restore candidate used below, so verification and restoration leave the source
bundle untouched.

Copy the drill's verified attachment directory into a new private sibling directory
on the live attachment filesystem; do not merge it into the live directory:

```bash
: "${BACKUP_DIR:?set BACKUP_DIR to the selected matched snapshot directory}"
RESTORE_ID="$(date -u +%Y%m%dT%H%M%SZ)"
RESTORE_DRILL="/var/tmp/athena-restore-candidate-${RESTORE_ID}"
athena-doctor "$BACKUP_DIR" --recovery-bundle --drill-dir "$RESTORE_DRILL"
RESTORE_STAGE="/var/lib/athena/attachments.restore-${RESTORE_ID}"
mkdir -m 0700 -- "$RESTORE_STAGE"
cp --archive --no-dereference -- "$RESTORE_DRILL/attachments/." "$RESTORE_STAGE/"
```

Restore the matching database while Athena remains stopped. An existing target
requires `--force`:

```bash
: "${RESTORE_DRILL:?materialize and set RESTORE_DRILL first}"
athena-restore "$RESTORE_DRILL/athena.db" /var/lib/athena/athena.db --force
```

`athena-restore` first copies the candidate into a private sibling stage, runs
SQLite `quick_check`, and fsyncs it before touching the target. For a forced
restore it also takes a consistent recovery snapshot of the current target and
directory-syncs that recovery name before destructive work. It then removes stale
`-wal` and `-shm` sidecars, atomically replaces the database, and fsyncs the parent
directory. If sidecar cleanup or replacement fails, it automatically restores that
recovery snapshot. The command still exits with the original failure, so do not
proceed merely because automatic rollback succeeded.

Before swapping attachment directories, reconcile the restored database against
the candidate stage:

```bash
athena-doctor /var/lib/athena/athena.db --attach-dir "$RESTORE_STAGE"
```

If doctor fails, leave the service stopped and restore the explicit pre-restore
recovery pair. If it passes, rename the old directory aside and move the staged
directory into place on the same filesystem:

```bash
CURRENT_ATTACH_DIR=/var/lib/athena/attachments
PREVIOUS_ATTACH_DIR="/var/lib/athena/attachments.pre-restore-${RESTORE_ID}"
mv -- "$CURRENT_ATTACH_DIR" "$PREVIOUS_ATTACH_DIR"
mv -- "$RESTORE_STAGE" "$CURRENT_ATTACH_DIR"
athena-doctor /var/lib/athena/athena.db --attach-dir "$CURRENT_ATTACH_DIR"
```

Keep `PREVIOUS_ATTACH_DIR`, `RESTORE_DRILL`, and the pre-restore database snapshot
until acceptance. After the final doctor passes, start the single Athena process,
wait for startup, and then check readiness before restoring traffic:

```bash
curl -fsS http://127.0.0.1:8000/readyz
```

### Restore onto a new host or path

The steps above replace a database in place. To bring an instance up somewhere
it has never run (a new host, or a new directory on this one), there is nothing
to stop and nothing to keep aside, and the commands are the same ones in a
shorter order. Install the same Athena release the bundle was taken with, copy
the bundle directory to the new host, and run these as the account the service
will run as:

```bash
: "${BACKUP_DIR:?set BACKUP_DIR to the selected matched snapshot directory}"
RESTORE_DRILL="/var/tmp/athena-restore-candidate-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -m 0700 /var/lib/athena
athena-doctor "$BACKUP_DIR" --recovery-bundle --drill-dir "$RESTORE_DRILL"
athena-restore "$RESTORE_DRILL/athena.db" /var/lib/athena/athena.db
mkdir -m 0700 /var/lib/athena/attachments
cp --archive --no-dereference -- "$RESTORE_DRILL/attachments/." /var/lib/athena/attachments/
athena-doctor /var/lib/athena/athena.db --attach-dir /var/lib/athena/attachments
```

`athena-restore` needs no `--force` here because the target does not exist, and
it creates the database private to its owner (mode 600). The bundle holds the
database and its attachments and nothing else. What does not travel with it,
and must be set on the new host before the first start:

- The settings: every `ATHENA_*` variable in the service's environment file,
  with `ATHENA_DB` and `ATHENA_ATTACH_DIR` naming the new paths.
- The address: the listener's `--host` and `--port`, and for a tailnet instance
  the Host authorities it answers to. Run the preflight in
  [Deploy Preflight](#deploy-preflight) with the new values.
- Anything that points at the old address from outside: an agent's
  `ATHENA_BASE_URL`, an OIDC redirect URL, a forge's webhook target.

Accounts, tokens and webhook registrations are rows in the database and arrive
with it: a token minted on the old host works on the new one, and a registered
webhook is delivered to from the new one as soon as it starts. Do not start both
hosts on copies of the same database and leave both running: each would deliver
the same events.

### Recover from an interrupted restore

Do not start Athena while the database/attachment pair is uncertain. Preserve all
candidate, pre-restore, and dot-prefixed recovery files; do not choose one by
mtime and do not merge attachment trees.

- If `athena-restore` reports an ordinary sidecar-cleanup or replacement failure,
  it attempted to restore its consistent recovery snapshot. Keep the service stopped and run
  doctor against the intended original pair before doing anything else.
- If it says automatic recovery also failed, the error names the consistent
  recovery copy that was deliberately retained. Do not move or delete it. Prefer
  restoring the explicit pre-restore database snapshot, then reconcile it against
  the matching pre-restore attachment directory.
- If interruption happened after the database restore but before the attachment
  swap, either complete the staged-pair workflow after doctor passes or roll the
  database back to the explicit pre-restore snapshot. Never start with the new
  database and old attachments by accident.
- If interruption happened between the two attachment renames, the explicit
  `attachments.pre-restore-*` and `attachments.restore-*` names show both sides.
  Move the old directory back or finish the candidate move only after selecting
  the matching database and passing doctor.

The recovery gate remains: stopped service, one known matched pair, doctor against
the final paths, normal startup, then `/readyz`. A successful check supports this
local/tailnet recovery procedure; it is not a claim of public deployment readiness.

## Upgrade

A release may carry migrations. Normal start never applies one: `athena-serve`
refuses a database that is behind (`database is missing migrations`, in
[Startup Refusals](#startup-refusals)) until an operator applies them. So an
upgrade is five steps, and the database changes in exactly one of them.

1. Read the release's entries in `CHANGELOG.md` for anything that changes a
   setting, a default or a command.
2. Take and verify a matched recovery bundle
   ([Create and verify a matched recovery bundle](#create-and-verify-a-matched-recovery-bundle)).
   It is the only way back.
3. Drain traffic, stop Athena and wait for the process to exit.
4. Install the new release the way this instance was installed: update the
   checkout and its `.venv`, or rebuild the image ([DOCKER.md](DOCKER.md)).
5. Apply the migrations, then run the deployment preflight and start:

```bash
athena-doctor /var/lib/athena/athena.db --migrate
```

`--migrate` first rehearses every pending migration on a private in-memory copy
and applies nothing if one fails; it then applies them to the real file and
requires the result to equal the schema this release packages. A database that
is already current is left as it is. After the start, check readiness and that
the process is the build you installed:

```bash
curl -fsS http://127.0.0.1:8000/readyz
curl -fsS http://127.0.0.1:8000/version
```

Migrations are forward-only. There is no downgrade command, and the older
release refuses a database the newer one migrated (`database has future
migration`). To go back, stop Athena, reinstall the older release and restore
the bundle from step 2 ([Restore a matched pair](#restore-a-matched-pair));
everything written after the upgrade is lost.

## First User Bootstrap

The first user in an empty database is a one-time administrator grant. It requires
the process-configured `ATHENA_BOOTSTRAP_TOKEN`; the default empty value disables
HTTP bootstrap, so starting an empty instance on a reachable interface does not
hand ownership to the first caller.

Use one dedicated Bash terminal for the entire bootstrap lifecycle below. It
generates a fresh 32-byte token, prompts twice for the real administrator
password without echoing it, refuses a mismatch before any database write,
starts the launcher in the background, creates the account without placing the
password in a command argument, proves browser login, and then stops the
bootstrap process. Keep shell tracing disabled and store the password in your
password manager before continuing.

```bash
(
  set -euo pipefail

  install -d -m 700 /var/lib/athena /var/lib/athena/attachments
  export ATHENA_DB=/var/lib/athena/athena.db
  export ATHENA_ATTACH_DIR=/var/lib/athena/attachments
  athena_bootstrap_token="$(
    python -c 'import secrets; print(secrets.token_urlsafe(32))'
  )"
  export ATHENA_BOOTSTRAP_TOKEN="$athena_bootstrap_token"
  read -r -s -p 'New Athena administrator password: ' athena_admin_password
  printf '\n'
  read -r -s -p 'Confirm Athena administrator password: ' \
    athena_admin_password_confirm
  printf '\n'
  if [[ "$athena_admin_password" != "$athena_admin_password_confirm" ]]; then
    printf 'administrator passwords do not match\n' >&2
    unset ATHENA_BOOTSTRAP_TOKEN athena_bootstrap_token \
      athena_admin_password athena_admin_password_confirm
    exit 1
  fi
  unset athena_admin_password_confirm

  athena_bootstrap_pid=''
  athena_cookie_jar="$(mktemp)"
  cleanup() {
    if [[ -n "$athena_bootstrap_pid" ]] &&
       kill -0 "$athena_bootstrap_pid" 2>/dev/null; then
      kill -INT "$athena_bootstrap_pid" 2>/dev/null || true
      wait "$athena_bootstrap_pid" || true
    fi
    rm -f -- "$athena_cookie_jar"
    unset ATHENA_BOOTSTRAP_TOKEN athena_bootstrap_token athena_admin_password \
      athena_admin_password_confirm
  }
  trap cleanup EXIT
  trap 'exit 130' INT TERM

  athena-serve --bootstrap --host 127.0.0.1 --port 8000 &
  athena_bootstrap_pid=$!
  for ((attempt = 0; attempt < 100; attempt++)); do
    if curl -fsS http://127.0.0.1:8000/healthz >/dev/null 2>&1; then
      break
    fi
    if ! kill -0 "$athena_bootstrap_pid" 2>/dev/null; then
      wait "$athena_bootstrap_pid" || true
      printf 'athena-serve exited before bootstrap\n' >&2
      exit 1
    fi
    sleep 0.1
  done
  curl -fsS http://127.0.0.1:8000/healthz >/dev/null

  ATHENA_ADMIN_PASSWORD="$athena_admin_password" \
    python -c 'import json, os; print(json.dumps({
      "email": "admin@example.com",
      "name": "Admin",
      "password": os.environ["ATHENA_ADMIN_PASSWORD"],
    }))' |
    curl -fsS -X POST http://127.0.0.1:8000/users \
      -H "X-Athena-Bootstrap-Token: $ATHENA_BOOTSTRAP_TOKEN" \
      -H 'Content-Type: application/json' \
      --data-binary @- >/dev/null

  athena_login_status="$(
    ATHENA_ADMIN_PASSWORD="$athena_admin_password" \
      python -c 'import os, sys, urllib.parse; sys.stdout.write(urllib.parse.urlencode({
        "email": "admin@example.com",
        "password": os.environ["ATHENA_ADMIN_PASSWORD"],
      }))' |
      curl -sS -o /dev/null -c "$athena_cookie_jar" \
        -w '%{http_code}' -X POST http://127.0.0.1:8000/login \
        -H 'Origin: http://127.0.0.1:8000' \
        -H 'Content-Type: application/x-www-form-urlencoded' \
        --data-binary @-
  )"
  test "$athena_login_status" = 303
  curl -fsS -b "$athena_cookie_jar" \
    http://127.0.0.1:8000/admin/users >/dev/null

  kill -INT "$athena_bootstrap_pid"
  wait "$athena_bootstrap_pid"
  athena_bootstrap_pid=''
  rm -f -- "$athena_cookie_jar"
  athena_cookie_jar=''
  trap - EXIT INT TERM
  unset ATHENA_BOOTSTRAP_TOKEN athena_bootstrap_token athena_admin_password
)
```

The data directory and the database are private to the service user: the
database holds password hashes, CSRF tokens and webhook secrets in the clear.
The block creates `/var/lib/athena` and its `attachments` directory `0700`
(naming both, since `install -d` gives a parent it creates on the way the
umask's mode). `athena-serve --bootstrap` (and `athena-doctor --migrate`)
creates a missing database file `0600`, and a missing data directory `0700`,
whatever the process umask; SQLite creates `athena.db-wal` and
`athena.db-shm` with the database file's own mode. A directory or file that
already exists keeps its mode. A dangling symbolic link at the database path
gets its target created `0600` too. `athena-doctor` warns on a data directory,
database, `-wal` or `-shm` file open to group or others. It prints a command
only where running it as written is safe and does what the line says:
`chmod 600 /var/lib/athena/athena.db` for a regular file the account running the
doctor owns, in a directory of that account that is neither sticky nor
world-writable, when the file is not writable by its group or others; and
`chmod 700 /var/lib/athena` for that directory when it is not writable by its
group or others and holds nothing but Athena's entries (the database, its
`-wal`, `-shm` and `-journal` files, `athena.db.kept`, and the configured
attachment directory). Otherwise it states the condition and prints no command:
a shared directory such as `/tmp`, another account's directory or file, a
group-writable mode a service account may rely on, a directory holding other
entries (`lost+found`, backups, another application's files), a database path
that is a directory, or a path holding a control character. Paths in its lines
are printed with control characters escaped.

`--bootstrap` is refused outside local mode. Static policy, a read-only
recognition check, and a complete in-memory migration/schema rehearsal run
before any database write: the database must be missing, structurally empty, an
exact canonical empty migration ledger left by an interrupted first migration,
or a recognized Athena database with a valid migration prefix, exact resulting
packaged schema, and zero users. A populated, incompatible hybrid, or unrelated
SQLite file is left untouched. Athena then migrates the real file, runs full
SQLite and foreign-key integrity checks, reconciles attachment storage, and
rechecks the zero-user posture before Athena/Uvicorn accepts requests. The first
administrator must include a nonblank password no larger than 1024 UTF-8 bytes
and without carriage returns or line feeds, so normal startup has a durable
browser login path after the token is removed.

Present the token only in the dedicated header. Do not attach an
`Idempotency-Key`: before an actor exists there is no durable principal to own
such a receipt, so Athena rejects it with the same state-independent `401
authentication required` instead of silently ignoring the retry contract.

Athena always makes that first user an `admin`. Missing, malformed, wrong, and
unconfigured bootstrap credentials return the same `401 authentication required`
as an anonymous request after bootstrap; the response does not reveal whether the
database is empty or a token is configured. The bootstrap token grants nothing
after the first user exists.

The block stops the bootstrap process and destroys its shell variables after
proving login. In a normal service shell, export only the durable paths and
restart without `ATHENA_BOOTSTRAP_TOKEN`:

```bash
export ATHENA_DB=/var/lib/athena/athena.db
export ATHENA_ATTACH_DIR=/var/lib/athena/attachments
unset ATHENA_BOOTSTRAP_TOKEN
athena-serve --host 127.0.0.1 --port 8000
```

Normal startup refuses a lingering bootstrap token, a userless/adminless
database, or an active administrator with no configured recovery credential.
Password recovery additionally requires a browser-addressable email and a valid
bounded hash, or a legacy/unbounded hash carried under the historical 1 MiB body
envelope. A live admin-scoped token or a matching configured OIDC identity is an
alternative recovery path.
After the first user exists, creating users requires an admin actor. Browser
admins can create users, change roles, and set or reset browser passwords at
`/admin/users`.

## Roles

Athena has three user roles:

| Role | Behavior |
|------|----------|
| `admin` | Can manage users and perform normal writes. Admin is also required for user-admin API operations. |
| `member` | Can perform normal Aegis and Mentor writes and manage their own API tokens. |
| `viewer` | Can sign in and read, but cannot mutate state or manage tokens. |

The last admin cannot be demoted through either the web UI or REST API.

## Activity Export

The browser activity feed at `/aegis/activity` includes a CSV download for the
current audit filters. The export uses the same actor, event, kind, target, and
search filters as the page and is capped to the newest 1000 matching rows.

Issue activity is authorized against both the issue's current project and every
project whose facts an event contains. This prevents moving an issue from
republishing private status, sprint, or project history. Events created before
the event-scope migration, and issue events replayed from a selective portability
bundle, do not carry trustworthy historical scope; they fail closed to the admin
forensic view. New native events capture scope automatically. A non-admin who can
read the current issue but not its entire scoped trail sees the permitted activity
subset, while exact time-travel returns 403 instead of reconstructing partial state.

Project, space, and page IDs that have appeared in live rows or activity are
reserved permanently. Deleting the live target never lets SQLite recycle its ID
for a new public target, so old private audit rows cannot be rebound by numeric-ID
reuse. Selective imports allocate from the same monotonic sequences.

## Run Replay Artifact Export

Use `athena-export-run` when you need to freeze one tagged run for audit, agent
handoff, or incident review without replaying side effects:

```bash
athena-export-run /var/lib/athena/athena.db goal-123 /exports/run-goal-123.json
```

The artifact includes the run's events in `activity.id ASC` order, the
run/fork coordinates, a light ancestor/descendant lineage tree, and the
determinism contract that marks which fields are replay-safe facts. It does not
execute handlers or mutate the database. Existing artifact files are not replaced
unless `--overwrite` is passed.

## Selective Portability Export

Use `athena-export` when you need a portable JSON bundle for one project or one
space without taking a whole-database snapshot:

```bash
athena-export /var/lib/athena/athena.db project 1 /exports/project-1.json
athena-export /var/lib/athena/athena.db space 1 /exports/space-1.json
```

The V1 bundle includes the selected container, its child issues or pages, page
versions where applicable, labels, links, membership rows, comments, activity
rows, and an attachment manifest. It does not include raw attachment blobs,
password hashes, API tokens, sessions, OIDC transient state, idempotency records,
cooperative agent-run check-ins, operational claim handoffs, exact-version review
candidates/review associations, or webhook secrets. Native candidate associations
are not reconstructed from imported completion reports. Whole-database recovery
retains the operational rows and their source events.
Imported activity rows never synthesize actionable handoffs. Use a full SQLite
backup/restore when lease-era operational state must be preserved. Existing export
files are not replaced unless `--overwrite` is passed.

Use `athena-map-source` when you have a small source-system JSON export and want
to turn it into Athena's portability bundle format before any database write:

```bash
athena-map-source jira-project /imports/jira-issues.json /exports/jira-project.json
athena-map-source confluence-space /imports/confluence-pages.json /exports/confluence-space.json
athena-map-source jira-project /imports/jira-issues.json /exports/jira-project.json --report-path /exports/jira-project.report.json
```

The mapper is intentionally narrow. `jira-project` expects Jira issue-search style
JSON with an `issues` array. `confluence-space` expects Confluence content/search
style JSON with a `results` or `pages` array. The output is still only a bundle:
review it, then run the same dry-run, manifest, and import flow below. Users are
mapped by email, so create matching Athena users before dry-run. Missing source
emails become `@import.local` placeholders that dry-run will surface as missing
users. Raw attachment files are not imported by the mapper. Every mapped bundle
includes `source.mapping_report`; pass `--report-path` to write that report as a
standalone JSON file. Review `unmapped_fields` before import so custom Jira
fields, Confluence restrictions, external links, and source-only metadata are
handled deliberately instead of silently assumed.

Use `athena-import-dry-run` before planning a selective import into another
Athena database:

```bash
athena-import-dry-run /var/lib/athena/athena.db /exports/project-1.json
athena-import-dry-run /var/lib/athena/athena.db /exports/project-1.json --json
```

The dry-run is read-only. It validates the bundle schema, checks that referenced
users can be mapped by email in the target database, detects project name/key or
space key conflicts, reports labels that would be created or reused, summarizes
row counts, and warns about external links or attachment manifests that need a
replay plan. A blocked dry-run exits nonzero.

Use `athena-import-manifest` to write the replay plan that a future mutating
import should follow:

```bash
athena-import-manifest /var/lib/athena/athena.db /exports/project-1.json /exports/project-1.manifest.json
athena-import-manifest /var/lib/athena/athena.db /exports/project-1.json /exports/project-1.manifest.json --attachment-policy require-blobs
```

The manifest is also read-only against the target database. It embeds the dry-run
report, maps bundle user ids to target user ids by email, maps labels to existing
target ids or future create refs, assigns stable target refs for rows that would
be created, and lists replay operations in dependency order. The default
attachment policy is `skip`, because V1 bundles contain attachment metadata but
not raw blobs. `require-blobs` blocks manifests that contain attachment rows so an
operator cannot accidentally plan a lossy replay. Existing manifest files are not
replaced unless `--overwrite` is passed.

Use `athena-import` only after reviewing a ready manifest:

```bash
athena-import /var/lib/athena/athena.db /exports/project-1.json /exports/project-1.manifest.json
athena-import /var/lib/athena/athena.db /exports/project-1.json /exports/project-1.manifest.json --json
```

Replay takes a write lock, regenerates the manifest plan against the current
target database, and refuses to import if the reviewed manifest is blocked or
stale. It creates the selected project or space, child rows, membership, labels,
comments, issue dependencies, internal body backlinks, activity history, and FTS
search rows in one transaction. V1 still skips raw attachment blobs and external
cross-container links: the literal `[[issue:N]]` or `[[page:N]]` text remains in
the imported body, but backlinks are created only when both sides are part of the
same imported bundle. Regenerate the manifest after any target database change
that affects user, label, project, or space mapping.

## Browser Password Management

Signed-in users can change their own browser password at `/settings/password`.
They must provide the current password and confirm the replacement password.

## Browser Token Management

Signed-in users can open `/settings/tokens` to inspect their API tokens. Members
and admins can create and revoke their own tokens. Viewers can see their token
metadata, but the create and revoke controls are hidden and server-side writes
are rejected.

A newly created raw token is shown once. Athena stores only a hash, so a lost raw
token must be revoked and replaced.

### A token for an agent that has none

A token is self-service, and an agent whose tokens were revoked, or that was
restored after a removal, holds none to ask with. An admin mints one for it:

- **Cockpit:** `/admin/agents`, the agent's section, **Mint a token**. The raw
  token and a ready-to-paste MCP config are shown once, in that section.
- **REST:** `POST /users/{user_id}/tokens` with `{"scopes": [...], "name":
  "...", "profile": "..."}` (`name` and `profile` optional), as an admin. It
  answers as `POST /users/onboard_agent` does: `user`, `token` (with the raw
  `token.token`) and `mcp_config`. It takes no `Idempotency-Key`, because a
  replayed answer would hand the secret out again.

The trail records one `minted_token` event with the admin as its actor and the
agent it was for; the secret is never written. This is for agent accounts only:
a person mints their own tokens, and an admin holding a person's token would be
acting as them. The agent's role is not changed, so a token for a read-only
(viewer) agent can read and nothing else.

A removed agent is restored on the same page, under **Removed agents** (REST:
`POST /users/{user_id}/restore`). It comes back as a read-only viewer with no
token: give it a role at `/admin/users`, then mint it a token.

## One writer, and what waits for it

SQLite lets many readers and one writer work at once. A second writer waits
for the first, for up to five seconds.

- **A bearer-authenticated read does not wait.** A token's `last_used_at` is
  stamped at most once a minute, so a read takes no write lock unless that
  stamp is due. A due stamp waits a quarter of a second for a busy writer and
  is then skipped; the next request tries again. `last_used_at` is therefore
  accurate to the minute, which is finer than anything that reads it (the
  agents page warns about a live token unused for 30 days).
- **A write that waits five seconds for the lock answers `503 busy`** with
  `Retry-After: 1`, not a 500. Nothing that statement would have written was
  applied, so the same request can be sent again.
- A long writer is the thing to find when `busy` appears: a migration that
  rebuilds a table (see the note on migration 0090 below), or another process
  holding the database file.

**The write-ahead log.** The database runs in WAL mode, which is a property
of the file: Athena sets it once, on the first connection to a new database,
and afterwards reads two bytes of the file's header instead of asking SQLite
again on every connection. `athena.db-wal` grows with a burst of writes and
is cut back to at most 32 MiB by the next write after a checkpoint
(`journal_size_limit`); before, it kept the size of the largest burst it had
ever held. SQLite checkpoints on its own every 1,000 pages, so in ordinary
use the file stays near 4 MB. A `-wal` file that stays large means a reader
holding a snapshot open is keeping checkpoints from finishing.

## Token Scopes

Token scopes narrow a bearer token below the user's role. They never expand a
user's role: a viewer with an `admin` token is still read-only.

| Scope | Allows |
|-------|--------|
| `read` | Authenticate and read/list permitted resources, including the owner's token metadata. |
| `issue:write` | Write Aegis issue/project/label/comment/status state. |
| `docs:write` | Write Mentor space/page/version state. |
| `admin` | Full token authority, including user-admin API operations and token mint/revoke. Also satisfies write scopes. |

Default and legacy tokens use `admin` scope for compatibility. If a token includes
`admin` with any other scope, Athena stores it as just `admin` because admin
already includes the others.

API token creation accepts an optional `scopes` list:

```bash
curl -fsS -X POST http://127.0.0.1:8000/tokens \
  -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"name":"aegis-bot","scopes":["read","issue:write"]}'
```

Use the narrowest scope that matches the actor:

- A triage bot: `read`, `issue:write`
- A docs bot: `read`, `docs:write`
- An operator token for user/token administration: `admin`
- A dashboard or read-only integration: `read`

Browser admins can use `/admin/agents` to review agent token posture. The page
flags agent accounts with no live token, live `admin`-scoped tokens, live tokens
that have never been used, and live tokens unused for 30+ days. These warnings are
read-only; they do not change authentication or token behavior.

Bearer-token API traffic is rate limited per token by
`ATHENA_TOKEN_RATE_LIMIT_PER_MINUTE`. A rejected request returns `429`, a
`Retry-After` header, and rate-limit headers; the body's `rate_limit` carries the
same `limit`, `remaining` and `retry_after_seconds` as fields. Browser sessions are not
token-limited. `athena-serve` refuses the legacy `X-Athena-Actor` trust mode.


## Delegation Pickup

An authenticated actor with a `read`-scoped token can pull the issues where it is
currently a contributor:

```bash
curl -fsS 'http://127.0.0.1:8000/delegations/me?limit=50&offset=0' \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN"
```

MCP clients use `list_my_delegated_work`, which is a thin client over the same
REST route. The response includes the full issue description, accountable assignee,
labels, delegation actor and time, and a bounded preview of open blockers visible to
that same actor. It never reveals another contributor's inbox or a hidden blocker.

By default, the inbox excludes archived issues and every status in the owning
project's `done` category. Set `include_closed=true` to include done-category
work; archived issues remain excluded. `limit` defaults to 50 and is capped at
100; `offset` is bounded to SQLite's signed 64-bit range. Use `has_more` and
`next_offset` for paging. Results are deterministic:
urgent before high, medium, and low; within a priority, the oldest delegation appears
first.

This is pickup context, not a claim, lease, progress report, or liveness signal. The
response names its blocker scope as `visible_to_subject`; an empty blocker list
does not prove that no hidden blocker exists. The browser dashboard shows the same
self-service projection. Admins see a bounded open-delegation projection for every
agent at `/admin/agents`, including an explicit warning when an agent was added to
an issue in a private project it cannot access.

## Claiming and yielding delegated work

Before acquiring a lease, fetch `GET /issues/{id}` and copy its
response `ETag` header (exposed as `_etag` by the official client), or fetch Agent
Work Context and copy its JSON `issue_etag`. Do not use the context packet's
own tag (its `ETag` header; `work_context_etag` over MCP). Pass the root tag, including its quotes, as the only `If-Match`
field value:

```bash
curl -fsS -X POST http://127.0.0.1:8000/issues/42/claim \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN" \
  -H "If-Match: $ATHENA_ISSUE_ETAG" \
  -H 'Idempotency-Key: goal-123-claim-42' \
  -H 'X-Athena-Run: goal-123' \
  -H 'Content-Type: application/json' \
  -d '{}'
```

A free or expired acquisition omits `generation` as above and receives a fresh
opaque generation in the `201` lease body. An active same-holder renewal sends that
exact value in the JSON body, and needs no `If-Match` unless it also sends `paths`
or `coordination_root`; the generation remains stable for the possession:

```json
{"generation":"0123456789abcdef0123456789abcdef"}
```

Supplying `generation` always selects renewal mode, so a delayed request can never
silently acquire a later possession. The successful body also includes
`open_claim_handoff` when continuation context awaits acknowledgment. Claim and
lease-read responses are private and non-cacheable and carry no response `ETag`;
obtain a root issue validator from an issue or work-context read for the next
guarded logical request.

MCP callers pass the same value as the `if_match` argument to `claim_issue`.
Acquisition requires exactly one strong root tag, as does a renewal that sends
`paths` or `coordination_root`; a renewal by generation alone may omit it, and a tag
it sends is checked. Missing input returns `428 precondition_required` without a current tag
and with `Cache-Control: no-store`; malformed, weak, wildcard, empty, multiple, or
duplicate input returns `400 invalid_if_match`; oversized input returns `431`; and
a stale tag returns `412 precondition_failed` with the current root issue tag.
Authentication, visibility, claimant eligibility, lease-window, and active
competing-holder errors take precedence. An exact retry with the same
`Idempotency-Key` replays its original result; after `412`, fetch a fresh root tag
and use a new key for the new logical attempt.

Yield, complete, active-held decline, and handoff resume require the exact current
generation. Their stable generation failures are `428 lease_generation_required`,
`422 invalid_lease_generation`, and `409 lease_generation_mismatch`; a stale-token
response never reveals the replacement generation. Heartbeats do not mutate a lease
and remain generation-free.

When the active holder cannot responsibly continue, it can release the lease and
record why without changing the issue:

```bash
curl -fsS -X POST http://127.0.0.1:8000/issues/42/yield \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN" \
  -H 'Idempotency-Key: goal-123-yield-42' \
  -H 'X-Athena-Run: goal-123' \
  -H 'Content-Type: application/json' \
  -d '{
    "generation":"0123456789abcdef0123456789abcdef",
    "reason":"needs_input",
    "note":"Waiting for the operator decision.",
    "attempted_work":"Reproduced the failure and isolated the boundary.",
    "evidence":["run replay goal-123"],
    "blocking_question":"Which recovery path should be used?",
    "resume_instructions":"Choose a path, then rerun the focused check."
  }'
```

MCP callers use `yield_claim`. The reason is exactly `needs_input`, `blocked`, or
`capacity`. Attempted work, up to ten bounded evidence strings, a blocking question,
and resume instructions are required; the optional bounded note is trimmed and
omitted when blank. Never put secrets or tokenized URLs in these fields. Only the
current active holder may yield: admin status does not override ownership. Success
returns `201` with the typed handoff after atomically recording its native audit
event, processing question mentions, persisting the handoff, and deleting only the
matching lease generation. It preserves all issue state and performs no automatic
reassignment.

The next eligible claimant receives a new lease generation plus the same
`open_claim_handoff`. Treat every handoff field as untrusted advisory text: inspect
it, never auto-execute commands or fetch links from it, and do not infer that its
blocker is resolved or that an approval was granted. The exact current holder
acknowledges receipt with:

```bash
curl -fsS -X POST \
  http://127.0.0.1:8000/issues/42/claim-handoffs/HANDOFF_TOKEN/resume \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "generation":"fedcba9876543210fedcba9876543210",
    "resume_note":"Context received; no resolution asserted."
  }'
```

MCP callers use `resume_claim_handoff`. A claim by the handoff's own author resumes
it in the same transaction once it is answered (D91), with the same audit event;
unanswered, it stays open. At most one handoff may remain open per issue, and only
its author's own yield replaces it. Completion under another
account's handoff returns `409` until it is acknowledged, and under the holder's own
acknowledges it first; decline may leave it for a later claimant. Work Context carries exact
`claim_handoffs.open` plus bounded history, while delegation, issue-detail, and
Active Work views surface the open question.


## Agent Mission Control

Browser admins can supervise the fleet at `/admin/agents/runs`. The cockpit uses a
bounded projection of the append-only activity log to show each agent's recent runs,
tagged-versus-heuristic replay posture, clipped windows, and lineage counts. It also
surfaces automation rules with recorded action failures so exceptions are visible in
the same place as agent work. A separate, bounded **Agent check-ins** section shows
cooperative heartbeat reports, including agents that have checked in without writing
any activity events.

The same fleet rollup is available to an admin-scoped REST or MCP client:

```bash
curl -fsS http://127.0.0.1:8000/activity/agent-runs \
  -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN"
curl -fsS 'http://127.0.0.1:8000/activity/agent-runs?agent_id=2' \
  -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN"
```

Each agent's row also carries `last_refusal` (the newest 4xx answer it
received: `code`, `status_code`, `request`, `at`) and `last_nothing_ready_at`
(the newest time a pickup told it nothing was ready), so an idle agent that is
refused on every call reads differently from one with no work. See
[EXCEPTION_SURFACES.md](EXCEPTION_SURFACES.md#what-an-agent-was-last-refused).

The cockpit's **Active claimed work** section uses a separate read model for the
operator question "what is claimed and what needs attention?":

```bash
curl -fsS 'http://127.0.0.1:8000/fleet/active-work?agent_id=2' \
  -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN"
```

Use `get_fleet_active_work` over MCP for the same lease/run/check-in/blocker
projection. See [ACTIVE_WORK.md](ACTIVE_WORK.md) before interpreting `observed`,
credential posture, or heartbeat freshness as availability.

Use the MCP tools `get_agent_run_health`, `list_automation_rules`,
`get_automation_rule`, and `list_automation_failures` for the same read-only
supervision flow. Admins can also create, pause/resume, and delete automation rules
over MCP. Every automation tool requires an admin-role user acting through an
`admin`-scoped token. Failure counts are cumulative, not acknowledged incidents.
Run summaries are bounded recent history: an event proves that an agent acted, not
that its external process is still running.

Heartbeat headline state is agent-based: `latest_checkins` contains exactly one
newest report per agent, selected from that agent's full retained check-in history.
The `latest_*` totals summarize those rows. `checkins` remains a bounded recent
history window, and the unsuffixed check-in totals continue to summarize that window
for compatibility. A stale historical run therefore does not make a currently
reporting agent look stale; parallel and older run ids remain inspectable in history.

An agent can cooperatively report that it is still working under a client-chosen
run identifier:

```bash
curl -fsS -X PUT http://127.0.0.1:8000/agent-runs/heartbeat \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"run_id":"goal-123"}'
```

The caller must use bearer-token authentication, its user must be marked as an
agent, and the token must carry at least one write scope (`issue:write`,
`docs:write`, or `admin`). The body is intentionally strict: clients send only the
run id, never an actor id or timestamp. A request tagged with `X-Athena-Run` may
omit `run_id` (that run is reported); a `run_id` that differs from the header is
refused `422 run_id_mismatch`. MCP clients use `heartbeat_agent_run()` under the
same authentication and authorization rules; it reports on the session's run.

Athena records `first_seen_at` once and refreshes the server-owned `last_seen_at`
on every accepted PUT. Repeated PUTs are therefore intentional refreshes, not
durable-idempotency replays; do not attach an `Idempotency-Key`. A heartbeat is
`reporting_recently` until its age crosses the server-time threshold configured by
`ATHENA_AGENT_RUN_STALE_SECONDS` (90 seconds by default), then it is `stale`.
Client clock values cannot extend that window.

To bound durable operational state, each agent keeps at most
`ATHENA_AGENT_RUN_MAX_CHECKINS_PER_AGENT` distinct check-in rows (1,000 by
default). At the ceiling a new run id makes room (D94): in the same transaction,
Athena deletes that agent's oldest check-ins (least recently reported first)
among runs that hold no live lease, then records the new one. A run holds a
lease when a native `claimed` or `lease_renewed` event under it names the
current generation of a lease its agent still holds. Only when every row that
could make room belongs to such a run is the new id refused `409`
(`capacity_reached`, with the `limit`); refreshes of an existing id always
work. A deleted check-in is a finished session's last report: the activity log
keeps everything the run did, and a run that only ever checked in is no longer
found by a run control. `athena-mcp` mints a run id per session, so a seat
that works daily reaches the ceiling in about a year; nothing else prunes the
table. Use stable run identifiers rather than minting a new id for every
heartbeat.

Check-ins are cooperative status only. They do not prove an OS process is alive,
do not add activity-log events (avoiding heartbeat log spam), and do not
automatically finish a run, revoke a token, transfer or take over work, or trigger
any other lifecycle action. Operators must reconcile stale reports with the agent
and the underlying work before acting.

The check-in panel separates latest-per-agent headlines from bounded recent
history. The explicit `latest_*` totals use full retained history, while
`checkins` and the unsuffixed compatibility totals describe only the bounded
history rows. A heartbeat-only identifier remains an operational sidecar; it does
not become a replayable activity run unless activity events are later written with
that run id.

### Declared fleet seats

The Fleet roster (`/admin/fleet`, JSON twin `/admin/fleet.json`) compares the
seats you declared with what this host and Athena observe: each seat's systemd
unit, its Athena account and its worker report. "Assign to a seat" on that page
and on a project floor offers the declared seats that have an agent account, and
`seat_slug` in the desk, office and work-context packets is the slug of the seat
that declares the reader's email.

Seats are data (decision D27), kept in the `fleet_seats` table. An instance that
already had users when migration 0093 ran kept the eight seats the source once
listed; a new instance starts with none, and with none the page shows no "Roster
drift" alert: agents onboarded through the cockpit are listed as having no seat,
each with a **Declare a seat** form on its row. Once any seat is declared, an
agent account no seat declares is drift again, and its row keeps the same form.

An admin declares, edits and removes seats from the page's forms or over REST.
Each write is recorded on the trail (`declared_fleet_seat`, `edited_fleet_seat`,
`removed_fleet_seat`) and accepts an `Idempotency-Key`:

```bash
curl -fsS -X POST http://127.0.0.1:8000/fleet/seats \
  -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"slug": "sol", "name": "Sol", "email": "sol@agents.local", "kind": "seat",
       "unit": "buzz-acp-sol.service", "unit_scope": "user"}'
curl -fsS http://127.0.0.1:8000/fleet/seats -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN"
curl -fsS -X PATCH http://127.0.0.1:8000/fleet/seats/sol \
  -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"unit_scope": "system"}'
curl -fsS -X DELETE http://127.0.0.1:8000/fleet/seats/sol \
  -H "Authorization: Bearer $ATHENA_ADMIN_TOKEN"
```

The slug is the seat's key (Buzz, systemd, the checkout branch, `seat_slug`): it
is lower case, unique and never edited; remove the seat and declare another to
rename one. An email belongs to at most one seat. A taken slug or email is
refused `409 conflict`. `kind` is `operator`, `seat` or `local_ollama`;
`unit_scope` names the systemd manager that owns the unit (`user` for cloud
seats, `system` for the hardened local workers). Removing a seat keeps the
account it named. The list pages in the usual way (`cursor` in, `next_cursor`
and `has_more` out). Every seat route is admin only; there is no MCP tool for
them.

## Durable API Retry Keys

Authenticated REST mutations under Athena's durable-idempotency API roots accept an
`Idempotency-Key` header on `POST`, `PUT`, `PATCH`, and `DELETE`. Cooperative
`PUT /agent-runs/heartbeat` is the explicit exception described above: a key is
rejected because every call must refresh server-owned time. For supported writes,
use one stable, unique key for one exact logical request and reuse it only when
retrying that request:

```bash
curl -fsS -X POST http://127.0.0.1:8000/issues \
  -H "Authorization: Bearer $ATHENA_AGENT_TOKEN" \
  -H 'Idempotency-Key: run-42-create-issue-7' \
  -H 'Content-Type: application/json' \
  -d '{"title":"Investigate retry safety"}'
```

The key must be 1–255 visible ASCII characters. Athena fingerprints the method,
raw path and query, bounded raw request body, `Accept`, content type/encoding
and conditional headers. Reusing a key for different request bytes returns
`409`; it never replays the first success over a different mutation. Multipart
retries must preserve the raw boundary and bytes, not merely the same logical
fields.

The run headers (`X-Athena-Run`, `X-Athena-Parent-Run`,
`X-Athena-Fork-From-Event`) are not part of that match. They say which session
is asking, and `athena-mcp` mints a run id for each session unless
`ATHENA_RUN_ID` is set, so a session that crashed and restarted retries its
in-flight write under a new run. The retry replays the first answer; nothing is
written twice, and the event the write recorded stays attributed to the run
that made it. A receipt stored by a release that did match on the run headers
still matches a retry that carries the same ones.

The first worker commits an executing claim before it runs the route. An
identical concurrent request waits up to `ATHENA_IDEMPOTENCY_WAIT_SECONDS`.
When the owner succeeds without an intervening authorization change, Athena
stores the bounded response before sending its first byte. Waiters and later
retries receive the same status/body and safe response headers plus
`Idempotent-Replay: true`. Completed receipts survive process restarts and
expire after `ATHENA_IDEMPOTENCY_TTL_SECONDS`. A response that reports the write
was not applied is never a receipt: a 4xx, and the 202 `approval_required` of an
approval-gated write, release the key so the same request under the same key runs
again (see `docs/APPROVALS.md`).

Receipts are also fenced by authorization counters, which database triggers move
on the acts listed below. If a counter differs from the one captured by a key,
Athena purges the stored status, headers, and body, keeps a safety marker, and
returns `409` with `code: idempotency_authorization_changed`. The aim is that a
replay does not return a stored response its caller could not obtain by making
the same request now; it holds for the acts listed here, the fence fails closed
on them, and the exceptions are listed last.

What is fenced, and why:

- **Every receipt** after a workspace-wide act: a role, `is_agent` or pause
  change; a token's principal or scopes; a project's or space's visibility or
  owner, or its blocked-close policy; a membership removed; an approval gate
  added or removed for an account; an action budget set or its limit or window
  changed; and placement (an issue's project, a page's space, a sprint's
  project, a comment's or attachment's target). These decide what any account
  may read or do, and any response can embed what they hide: a parent, a link
  target, a blocker, a similar issue. This part is deliberately broad: an
  unrelated change of this kind blocks older receipts too.
- **One issue's receipts** after a per-issue act on that issue: its assignee or
  creator changes, or one of its contributors is removed (`DELETE /contributors`
  or a decline) (F6, decision D17). No visibility rule reads these, and only
  that issue's own write gates do, so such a change can refuse a fresh request
  only on that issue. It fences the receipts of keyed writes whose path names
  the issue (`/issues/{id}` and its reviewed sub-routes; the refusal carries that
  `issue_id`) and every receipt that cannot be scoped to one issue:
  `POST /issues/bulk`, `POST /issues/claim-next`, and every route outside
  `/issues`. A create (`POST /issues`) reads no existing issue's assignee,
  creator or contributors and is fenced by none of these acts. The reviewed list
  is `ISSUE_SCOPED_ROUTES` in `src/athena/core/idempotency.py`, with the argument
  for each act; a route not on it keeps the workspace-wide fence. A keyed write
  that is itself a per-issue act fences its own receipt: a keyed
  `PUT /issues/{id}/assignee` that hands the issue away, and a keyed decline,
  answer once and then refuse.
- **Nothing** (the exceptions). An issue's parent, sprint, status, text,
  blockers or lease, a contributor or member added, or a gate or budget removed,
  moves no counter. Nor does spending an action budget: every metered write
  spends, and a replay applies nothing and is not metered, so a receipt still
  replays after its caller's budget is spent while a fresh request answers 429
  `agent_budget_exhausted`. A replay also does not re-check the target's state:
  a fresh request may meet a 409 or 422 about the target as it is now (a lease
  someone else holds, a close the blocked-close policy refuses because a blocker
  was added since).

Processes still running the code from before migration 0090 compare only the
original counter, which still moves on every act above, so they keep failing
closed whatever order processes restart in.

Migration 0090 rebuilds the receipt table. Measured with ~300-byte responses, at
200,000 receipts it takes 1.4 s, the database grows from 77 MB to 154 MB and the
WAL to 154 MB, and it holds the write lock throughout; at 1,000,000 receipts it
takes 7.4 s. Writers wait at most 5 seconds for the lock, which the rebuild
passes at roughly 700,000 receipts (about `ATHENA_IDEMPOTENCY_TTL_SECONDS` x
keyed writes per second). Above that, stop the service, run the migration, and
start it again; leave the disk headroom for the copy either way.

A fenced marker expires when its receipt would have (`ATHENA_IDEMPOTENCY_TTL_SECONDS`
after the original success). Until then the key is refused; after it the key is
a key never seen, and the same request under it runs again. That is the
retention a completed receipt already had: a retry later than the TTL was never
protected against a duplicate, fenced or not. Markers fenced before migration
0090 kept no expiry, because their receipt's expiry was discarded with the
response; they stay refused.

A keyed access-changing mutation (an assignment, say) may return its fresh
success once and then be intentionally non-replayable. Reconcile the known
mutation before choosing a new key: read the target (for a write on an issue,
`get_issue_work_context` on the refusal's `issue_id` shows its activity), and
repeat under a new key only if the write was not applied; otherwise a new key
can apply it again.

There is one deliberate fail-closed boundary. Route mutations and receipt
finalization currently use separate SQLite transactions. If a worker fails,
returns a server error, exceeds the replay bounds, or outlives its lease, Athena
cannot prove whether the mutation committed. It returns
`409` with `code: idempotency_indeterminate` and never automatically lets a
new worker take over. Inspect the domain row and activity trail before manually
reconciling that key; blindly deleting the receipt and retrying can duplicate a
committed mutation. A fresh executing owner that merely needs longer than the
lease may still finalize its own fenced result.

A key left `executing` by a process that was killed has no owner. A process
that starts serving a database no other process is serving (it holds
`<database>.serving.lock`, as every serving process does, and found it free)
marks every such key indeterminate at once and logs how many, so a retry is
told `idempotency_indeterminate` straight away and not `idempotency_in_progress`
until the dead claim's lease runs out. With another process serving, nothing is
assumed about its keys.

An admin settles a key whose outcome is unknown:

- `GET /idempotency-keys/indeterminate` (tool `list_indeterminate_keys`) lists
  them, oldest first, each with the request's method and path, the issue it
  named if one, why it is unknown (`owner_lost`, `lease_expired`, or the
  failure that prevented recording), and the account and token that sent it.
- Read the target the method and path name: the issue's activity, the row the
  request would have made.
- `POST /idempotency-keys/{id}/resolve` (tool `resolve_idempotency_key`) with
  the key's text and `"outcome": "applied"` or `"not_applied"`. `not_applied`
  forgets the key, and the same request under it then runs. `applied` keeps
  the key refusing, now with `idempotency_applied`, so its sender learns the
  write landed and does not send it again under a new key. Neither replays an
  answer: the first request's answer was never stored.

The decision is one `resolved_idempotency_key` event on the trail, on the
account whose request it was, naming the outcome, the request and the key. A
key resolved as applied is kept; `athena-maintain` does not remove it.

One-time-secret creation explicitly rejects keys instead of copying secrets into
the replay table: `POST /tokens`, `POST /webhooks`, and their browser admin
forms. Browser/session routes are otherwise outside the idempotency contract;
never rely on a key to replay cookies, CSRF state, or HTML redirects. Invalid or
revoked bearer credentials cannot read an existing receipt, and a paused
account's keyed request receives the same audited 403 refusal as any of its
other actions — never a stored replay; pause/resume flips also bump the global
authorization revision, so pre-pause receipts stay fenced after a resume
instead of replaying under restored authorization. Each valid, supported
keyed bearer mutation—including a replay—consumes one token-rate-limit unit;
requests rejected earlier for key/route/body/secret policy do not.
Anonymous first-user creation with a key is rejected rather than silently
ignoring its retry contract.

The optional MCP `AthenaClient` and every mutation tool accept an optional
`idempotency_key`. For a retry-critical operation, choose 1-255 visible ASCII
characters as an opaque, non-secret key before the first attempt and reuse it
only with the exact same tool arguments and credential. The run may differ: a
restarted session retries under the run id its new launch minted. A tool
answer that Athena replayed from a stored receipt carries `_replayed: true`
(REST sends `Idempotent-Replay: true`), so a caller can tell the first call's
answer from a fresh one. Omitting
the field preserves ordinary keyless semantics: Athena deliberately does not
generate a key inside the tool call,
because a caller cannot recover that key if the MCP response itself is lost.
Token rotation also changes the receipt identity, so reconcile an uncertain call
before retrying it under a new credential.

`AthenaError` retains the HTTP status, method, path, server detail, machine code,
and raw `Retry-After` value for programmatic callers while preserving its existing
human-readable message. `idempotency_in_progress` may be retried after the stated
delay with the same key and exact request. `idempotency_indeterminate` and
`idempotency_authorization_changed` require reconciliation; `idempotency_applied`
means an operator reconciled it and the write landed; `idempotency_mismatch`
means the key was reused with a different request. The client never automatically
retries or silently substitutes a new key.

Across MCP, the failure remains an `isError` tool result whose text contains
`ATHENA_ERROR_JSON=<object>`; that compact object carries the same fields so an
MCP caller can branch on the code without parsing human prose.

## Issue Optimistic Concurrency

Issue creation and singleton reads emit a strong, opaque `ETag`. Guard core issue
edits and placement changes by copying that value exactly into `If-Match` on
`PATCH /issues/{id}` or `PUT /issues/{id}/assignee`, `/project`, or `/sprint`.
The header is optional for backward compatibility, but agent read-modify-write
loops should send it.

A stale strong tag returns `412` with `code: precondition_failed` and the
current `ETag` response header; refetch, merge deliberately, and retry with that
fresh tag. Malformed and oversized conditions return `400 invalid_if_match` and
`431 if_match_too_large`. Authorization and ordinary payload validation run
before tag comparison, and comparison plus mutation share one SQLite write
transaction, so two writers cannot both commit from the same tag. Other issue
sub-resource mutations are not yet conditional.

The official client exposes a successful response tag as `_etag`; its four
guarded issue methods accept `if_match`, and `AthenaError.current_etag` carries
the 412 response tag. When combining `If-Match` with `idempotency_key`, changing
the precondition changes the request fingerprint: use a new idempotency key for
the merged retry.

## Admin Token Bootstrap

Sign in with the first administrator's bootstrap password, open
`/settings/tokens`, and mint the narrowest token needed. Store the raw value
immediately; it is shown once. The supported launcher does not provide the old
headless `X-Athena-Actor` shortcut because that header proves no identity.

With no browser at hand, mint it on the host:

```bash
athena-token /var/lib/athena/athena.db operator@example.com \
  --name first --scope read --scope issue:write
```

- The account must already exist (the bootstrap creates the first one) and
  must not be paused. `--name` and at least one `--scope` (`read`,
  `issue:write`, `docs:write`, `admin`) are required: give the narrowest that
  fits.
- The token is printed once, alone on standard output, so it can be captured
  (`TOKEN=$(athena-token ...)`); what it is goes to standard error. Athena
  stores only its hash.
- It is the same audited mint as the form: a `minted_token` event by that
  account, whose detail ends `via athena-token on the host`, so the trail
  shows the credential was handed out on the machine and not asked for in a
  session. It works while Athena is running.
- Anyone who can run it can already read and write the database file. It
  grants nothing the host did not have.

## AI Agent Access (MCP)

Athena ships an optional **MCP server** so an AI agent can drive it through the
Model Context Protocol. It is a thin client over the REST API: every tool call
becomes an authenticated API call, so an agent acting over MCP is bound by the
same token scopes and leaves the same audit trail as any other client.

Install the extra and run it with a scoped token for a running Athena:

```bash
pip install -e ".[mcp]"

ATHENA_BASE_URL=http://127.0.0.1:8000 \
ATHENA_TOKEN=ath_... \
athena-mcp
```

The server speaks MCP over stdio (how desktop/agent clients launch tool servers).
Point your MCP client at the `athena-mcp` command with those two environment
variables. Give the agent the **narrowest token** that fits its job (e.g. a triage
bot gets `read`, `issue:write`); the MCP server never widens what the token allows.

The MCP server, and `athena-seat-doctor` for the first two, read these:

<!-- BEGIN GENERATED settings:client (scripts/generate_settings_doc.py; do not edit by hand) -->
| Variable | Default | Secret | Use |
|----------|---------|--------|-----|
| `ATHENA_BASE_URL` | `http://127.0.0.1:8000` for `athena-mcp`; required by `athena-seat-doctor` (or `--base-url`) | no | The Athena deployment the MCP server and the seat doctor call. |
| `ATHENA_TOKEN` | *(required)* | yes | The agent's bearer token. The MCP server never widens what it allows. |
| `ATHENA_MCP_PROFILE` | *(unset: `full`)* | no | The tool profile the MCP session carries (`seat`, `seat+knowledge`, `conductor` or `full`); an unknown name stops the server. See AGENT_BOOT.md. |
| `ATHENA_MCP_ALL_TOOLS` | *(unset: probe the token's scopes)* | no | `1` skips the startup scope probe and presents every tool. |
| `ATHENA_MCP_CHECKIN_SECONDS` | `45` | no | How often `athena-mcp` checks its own run in, from its first write until the process ends, so a live session's claim is not flagged as silent. `0` sends none. Keep it under `ATHENA_AGENT_RUN_STALE_SECONDS`. |
| `ATHENA_RUN_ID` | *(unset: a fresh `mcp-<hex>` id)* | no | The run identity the MCP session tags its writes with. |
| `ATHENA_PARENT_RUN_ID` | *(unset)* | no | Optional parent run of `ATHENA_RUN_ID`, for lineage. |
<!-- END GENERATED settings:client -->

The narrow token also buys a smaller session: at startup the server asks
`GET /users/me` for the token's scopes and **registers only the tools that token can
use**, so a read-scoped agent carries the read surface instead of dozens of
mutation tools whose only possible answer is 403. This is presentation, not
authorization — the REST layer stays the boundary — which is why an unreachable
or failing Athena at startup fails *open* to the full surface rather than
guessing. A token Athena rejects (401, or 403 for a paused or removed account)
is different: `athena-mcp` exits non-zero with a message naming the cause,
because every tool would fail the same way.
`ATHENA_MCP_ALL_TOOLS=1` skips the probe and presents everything, for harnesses
and for inspecting the catalogue with a narrow token.

It exposes tools for searching, reading and writing issues (create/update/assign/
comment), reading and writing Mentor pages, listing projects/users/spaces, and
reading the event feed. Admin-scoped tools also expose fleet run health plus complete
event/schedule automation-rule lifecycle management and recorded failure health. The
`mcp` extra is kept out of the base install, so the core app and its tests do not depend
on it.

Every mutation tool exposes the optional `idempotency_key` field. A caller that
may retry must create and retain a stable key before its first invocation; use the
same key only for an exact replay, and never place credentials or user content in
it. The MCP schema enforces the 1-255 visible-ASCII bound before dispatch. Read
tools do not accept keys. The four guarded issue mutation tools also accept
`if_match`; call `get_issue`, copy its `_etag` exactly, and follow the 412 merge
procedure above.

## Exposure Checklist

Before leaving laptop-only development:

- Use Python 3.12 and one Athena process/uvicorn worker.
- Start long-running instances through `athena-serve`, never raw Uvicorn.
- Set `ATHENA_DB` to an absolute path owned by the service user.
- Set `ATHENA_ATTACH_DIR` to an absolute local-storage path owned by the service
  user and keep it outside every statically served directory.
- Use direct loopback, or explicitly select `tailnet`, an exact Tailscale bind,
  and exact Host authorities on the listener port.
- Complete first-user bootstrap on loopback, then remove
  `ATHENA_BOOTSTRAP_TOKEN` and restart normally.
- Leave `ATHENA_TRUST_ACTOR_HEADER` unset; the launcher refuses it.
- Leave `ATHENA_COOKIE_SECURE` off; the current direct-HTTP launcher refuses it.
  Do not add TLS termination or a proxy without defining and reviewing a new
  supported deployment contract.
- Decide `ATHENA_ANONYMOUS_READS`: `false` requires a credential for every read;
  the default, on, lets anyone who reaches the listener read every public
  project and space. Tailnet mode refuses to start until it is set either way.
  `athena-doctor` prints the state, the GET routes the credential gate lets a
  caller with none past, the public containers and the reads no container
  scopes.
- Set `ATHENA_ANON_RATE_LIMIT_PER_MINUTE` (e.g. `120`) when optional-identity
  REST reads or signed-inbound endpoints need a direct-peer-IP ceiling. It does
  not globally limit anonymous browser pages.
- Keep exactly one webhook/automation runner; the supported shape is the single
  process above (see Background Loops).
- Keep `/readyz` in the service health check. The container image's
  `HEALTHCHECK` asks only `/healthz` (liveness), so a container deployment checks
  `/readyz` separately ([DOCKER.md](DOCKER.md#health)).
- Run `athena-doctor --deployment --host <exact-ip> --port <exact-port>` against
  the exact configured database, attachment directory, and subsequent listener
  before returning local/tailnet traffic to a restored, moved, or upgraded
  instance.
- Store a verified recovery bundle away from the service host; the default
  database-only `athena-backup` invocation does not include attachment blobs.
- Verify Tailscale ACL and Funnel state externally; Athena cannot observe them.
- Do not publish loopback through a proxy/tunnel or treat this checklist as
  approval for direct public-internet exposure.
