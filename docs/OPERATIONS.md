# Athena Operations

This is the operator runbook for a local or tailnet Athena deployment. Athena is
still local-alpha software. The checks in this runbook improve failure detection;
they do not make Athena ready for direct public-internet exposure.

## Supported Runtime and Deployment Shape

Athena supports Python 3.12, 3.13 and 3.14: package metadata requires
`>=3.12,<3.15`, and CI runs the suite on each, from one pinned dependency set.
Do not deploy it under Python 3.11, 3.15, or an untested alternate
interpreter.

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

Exactly one process runs the background loop: the one holding the lock beside
the database (see [Background loop](#background-loop-the-operator-push)). A
second process on the same database serves requests without it. The request, login and token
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
| `athena-seat` | Uses an enrolled Codex conversation or transfers its binding with operator confirmation. | [Conversation seats](#conversation-seats) |
| `athena-seat-doctor` | Checks one agent's wiring against a running Athena. | [Deploy Preflight](#deploy-preflight) |
| `athena-backup`, `athena-restore` | Take and restore a database snapshot or a matched recovery bundle. | [Backup and Restore](BACKUP_AND_RESTORE.md#backup-and-restore) |
| `athena-token` | Mints a token for an account, on the host. | [Admin Token Bootstrap](#admin-token-bootstrap) |
| `athena-maintain` | Removes rows that have no further use. | [Growth and Retention](BACKUP_AND_RESTORE.md#growth-and-retention) |
| `athena-export`, `athena-export-run` | Export a project or space, or one run's replay artifact. | [Selective Portability Export](BACKUP_AND_RESTORE.md#selective-portability-export), [Run Replay Artifact Export](BACKUP_AND_RESTORE.md#run-replay-artifact-export) |
| `athena-map-source`, `athena-import-dry-run`, `athena-import-manifest`, `athena-import` | Map, validate and replay an import bundle. | [Selective Portability Export](BACKUP_AND_RESTORE.md#selective-portability-export) |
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
| `ATHENA_EGRESS_PRIVATE_HOSTS` | *(empty)* | no | Exact hostnames (comma-separated, case-insensitive, no wildcards) outbound POSTs (a dispatch, the operator push) may reach even though they resolve to private, loopback, or link-local addresses. Empty keeps the SSRF policy absolute. Set it when your push receiver or execution fleet legitimately lives on your own machine, LAN, or tailnet — e.g. `127.0.0.1` — and name only hosts you operate. Delivery still pins the connection to the resolved address. |
| `ATHENA_WEBHOOK_TIMEOUT` | `5` | no | Cap in seconds on each POST of the operator push, so one slow receiver cannot stall the loop. |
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
([Restore a matched pair](BACKUP_AND_RESTORE.md#restore-a-matched-pair)) and the instance recovers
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

A push to the operator that fails is logged once per attempt, at `WARNING`,
without its URL (see [the push](#what-needs-you-a-push-and-metrics)).

`ATHENA_LOG_LEVEL=WARNING` drops the request lines and keeps refusals to start,
slow requests, failed sends and errors.

## Removed subsystems

Five subsystems were removed on 2026-12-09, after a cycle parked with nothing
asking for them: automation rules, outbound webhook subscriptions, the graph
view with related-items routes and the unlinked-mention finder, saved filters,
and the sprint lifecycle with the project timeline. What an upgrade from an
Athena that had them meets:

- **Their routes answer 404**, as any unknown path does, and their pages are
  gone. Their MCP tools answer `retired` with what to use instead.
- **Their tables and rows stay.** No migration drops them, and nothing reads or
  writes them: rules, webhooks and saved filters made earlier are inert. A
  webhook that was registered receives nothing more.
- **An issue no longer has a sprint.** No route, tool, page or query term
  reads or sets one. An edit, a bulk update or a placement that names
  `sprint_id` answers 422, and so do `GET /issues?sprint=` and the `sprint:`
  query term; the browser's issue list and board drop a bookmarked `sprint`
  filter and show everything. The `issues.sprint_id` column and the `sprints`
  table keep their rows, an issue's history still shows the sprint changes it
  had, and a project's export and import still carry its sprints (the bundle
  format is unchanged). Moving an issue to another project still takes it out
  of its sprint, with a `removed_from_sprint` event. An export carries an
  issue's sprint only when it is the project's own, so an issue that a
  database written before 2026-07-11 left in another project's sprint leaves
  in none, and the bundle still imports. Deleting a project removes its
  sprints, each with a `sprint_deleted` event, and first takes any issue
  elsewhere still in one of them out of it, with a `removed_from_sprint`
  event; only a database written to before 2026-07-11 can hold such an issue.
- **Every issue's `ETag` changes once.** The sprint was part of it. A client
  holding an older tag is refused 412 on its next conditional write, reads the
  issue again, and goes on, as after any other change.
- **Upgrade `athena-mcp` with the server.** An older `athena-mcp` in the
  `full` profile reads the missing `parked` as nothing parked, lists the 18
  removed tools again, and each call answers 404. An older one also sends
  `sprint_id` with every `set_issue_placement`, even `null`, so each
  placement through it answers 422 and changes nothing.
- **Five settings are gone:** `ATHENA_UNPARK`, `ATHENA_AUTOMATION`,
  `ATHENA_AUTOMATION_INTERVAL`, `ATHENA_WEBHOOK_DELIVERY` and
  `ATHENA_WEBHOOK_INTERVAL`. One still set has no effect, and Athena says so
  in a warning at startup. `ATHENA_WEBHOOK_TIMEOUT` stays: it caps each POST of
  the operator push.
- **`GET /users/me` no longer carries `parked`, and `/metrics` no longer
  carries `athena_parked`**; the attention card and `athena_attention` lose the
  failing-rule and failing-webhook signals.
- **The Automation account stays** where an earlier Athena made it
  (`automation@athena.system`), with its past acts in the trail. Nothing acts
  as it now.

To get the same effects: an agent or a scheduled job makes the change through
the API, where approvals and budgets apply; `GET /events` with a cursor
(`wait_for_events` over MCP) replaces a webhook; a bookmarked `/aegis/issues`
query or `search_work` replaces a saved filter; backlinks and outgoing links
replace the graph.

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
(without the URL) and tried on the next pass. The post is protected as every
outbound POST is: the address is pinned, redirects are refused, and a
private address needs `ATHENA_EGRESS_PRIVATE_HOSTS` (a self-hosted ntfy on
your tailnet, for example). It runs as a background loop, below.

**The scrape.** `GET /metrics` answers in the OpenMetrics format:
`athena_attention{signal="..."}` per attention signal, `athena_needs_you`
(their sum, the cockpit's figure) and `athena_build_info{version="..."}`. Give
Prometheus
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

## Background loop (the operator push)

Athena runs one in-process background loop: the operator push (above), while
`ATHENA_NOTIFY_URL` is set.

It runs in exactly one process per deployment, and Athena holds itself to
that. `athena-serve` starts it only after its listener is bound, so a second
start that fails on a port already in use runs nothing. The process that runs
it is the one holding an exclusive lock on `<database>.loops.lock`, an empty
file it creates beside the database (mode 600). A second process on the same
database, on another port, serves requests without the loop and logs one line
saying so:

```text
background loops: not started, another process holds /var/lib/athena/athena.db.loops.lock; this process serves requests only
```

`GET /readyz` reports which a process is, as `background_loops`: `running` (it
holds the lock and runs the loop), `standby` (it does not run it) or `disabled`
(the push is off, so no lock is taken: the default). The lock is taken once, at
start. A standby process does not take over when the holder exits: restart it
to make it the one that runs the loop. The lock is advisory and local, so it does not hold across hosts or
on a network filesystem that does not support `flock`; Athena's supported shape
remains one process and one worker on one host, and a second process is an
operator-managed arrangement, not a supported HA mode.

For maintenance, first remove or drain inbound traffic, then ask the process
manager for a normal graceful stop and wait for the Athena process to exit. The
FastAPI shutdown path cancels the background task and awaits it.
Only after the process has exited should you replace the database or attachment
directory. Do not use an abrupt kill as the normal backup/restore procedure.

## Project Blocked-Close Policy

Migration 0060 adds an optional project policy, disabled by default, that refuses
agent closes while canonical dependency blockers remain unresolved. Configure it
from **Project → Access** or with the exact-ETag REST workflow documented in
[WORKFLOW_GATES.md](WORKFLOW_GATES.md). Only a human project creator/admin can
change the flag.

Refusals are HTTP 409 with code `blocked_issue_close_policy`; they never include
blocker identities. An eligible human issue writer can override only through the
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

### Conversation seats

On a trusted POSIX workstation, install Athena with the `[mcp]` extra in
a virtual environment. Use its `athena-seat` command for Codex conversations
that share one OS account. The command uses the adjacent `athena-mcp`.
It guards against accidental seat mix-ups. Anyone with that OS account can
read the files or supply the conversation ID, so give mutually untrusted
agents separate OS accounts.

The operator first declares the seat in Athena and checks it with
`athena-seat-doctor`. Use a dedicated, active agent with exactly `read` and
`issue:write` scopes. Keep these files outside the repository in
`~/.local/share/athena-seat-clients/openai/` (directory mode 0700, regular
files mode 0600, all owned by the user). The examples are fictional.

- `client.json` contains the trusted server origin and every shared account
  ID to exclude, for example
  `{"base_url":"https://board.example","shared_account_ids":[77]}`.
  Use an empty list only if there are no shared accounts. Use HTTPS or a
  trusted local or private network. Neither tool arguments nor
  `ATHENA_BASE_URL` select the server.
- `threads.json` maps each enrolled `CODEX_THREAD_ID` to its unique seat
  slug, numeric account ID and tool profile (`seat` or `conductor`), for example
  `{"11111111-1111-4111-8111-111111111111":{"seat":"builder","id":21,"profile":"seat"}}`.
- `builder.token` holds the corresponding scoped token. Keep one file per
  slug. Never paste tokens or private enrollment files into chat or Git.

Run `athena-seat --status` inside the conversation for an offline check.
Use `athena-seat my_desk`, `athena-seat list-tools` or
`athena-seat TOOL '{"key":"value"}'` for board work. Each call verifies
the desk before forwarding a tool. Set `ATHENA_RUN_ID` for a work slice.
Otherwise the client uses a stable digest of the conversation ID.
If communication fails after a call, check the target before retrying.
A write can succeed even when its reply never arrives.

To replace a conversation, finish outstanding work in the old one first.

1. In the new conversation run `athena-seat --request-move builder`.
   This creates a local request valid for ten minutes. It grants no access.
2. In your own interactive terminal outside Codex, check the code against
   the intended recipient, run the printed `athena-seat --approve-move CODE`
   command and confirm the seat and ID. Cancel with Ctrl-C if unsure.
3. In the new conversation check `athena-seat my_desk` and confirm identity,
   run and claims before continuing. If the request expired or the settings
   changed, inspect the configuration and request a new code.

A move replaces one conversation across projects and saves the previous
mapping privately. It does not revoke tokens, stop running processes, or
transfer issue leases. To correct a move, request another transfer. Restoring
the whole backup can overwrite later changes to other seats.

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
[Restore a matched pair](BACKUP_AND_RESTORE.md#restore-a-matched-pair). `mkdir` refuses an existing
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

## Backup, restore and export

Keeping the instance's data and getting it back has a guide of its own,
[BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md): attachment storage
integrity, growth and retention, the matched recovery bundle, restore,
and the activity, run-replay and portability exports.

## Upgrade

A release may carry migrations. Normal start never applies one: `athena-serve`
refuses a database that is behind (`database is missing migrations`, in
[Startup Refusals](#startup-refusals)) until an operator applies them. So an
upgrade is five steps, and the database changes in exactly one of them.

1. Read the release's entries in `CHANGELOG.md` for anything that changes a
   setting, a default or a command.
2. Take and verify a matched recovery bundle
   ([Create and verify a matched recovery bundle](BACKUP_AND_RESTORE.md#create-and-verify-a-matched-recovery-bundle)).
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
the bundle from step 2 ([Restore a matched pair](BACKUP_AND_RESTORE.md#restore-a-matched-pair));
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
database holds password hashes, CSRF tokens and signing secrets in the clear.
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


## Calling the API

What a script or agent needs beyond a token is in
[API_CALLERS.md](API_CALLERS.md): picking up delegated work, claiming
and yielding it, retry keys, and guarded issue edits.

## Agent Mission Control

Browser admins can supervise the fleet at `/admin/agents/runs`. The cockpit uses a
bounded projection of the append-only activity log to show each agent's recent runs,
tagged-versus-heuristic replay posture, clipped windows, and lineage counts. A
separate, bounded **Agent check-ins** section shows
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

Use the MCP tool `get_agent_run_health` for the same read-only supervision
flow; it requires an admin-role user acting through an `admin`-scoped token.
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
reading the event feed. Admin-scoped tools also expose fleet run health. The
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

- Use Python 3.12, 3.13 or 3.14 and one Athena process/uvicorn worker.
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
- Keep exactly one process running the operator push; the supported shape is the
  single process above (see Background loop).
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
