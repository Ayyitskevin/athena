# Changelog

Notable changes to Athena are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and package version
markers follow semantic versioning while the project remains pre-1.0. Version-like
headings are milestones in a version line; a heading becomes a *published release*
only once a matching git tag exists. See
[`docs/RELEASE_READINESS.md`](docs/RELEASE_READINESS.md) for the evidence behind
the newest one and for what tagging still requires.

## [Unreleased]

## [0.1.0a1] - 2026-12-10

The first tagged release: `v0.1.0a1`, published on GitHub only and installed
from source. It is everything on `main` at the tag, so it includes the three
untagged milestones below it as well as the entries in this section, which are
what changed after the 2026-07-26 candidate.
[`docs/RELEASE_READINESS.md`](docs/RELEASE_READINESS.md) holds its evidence and
the risks accepted for it.

### Removed

- **Five settings are removed.** `ATHENA_UNPARK`, `ATHENA_AUTOMATION`,
  `ATHENA_AUTOMATION_INTERVAL`, `ATHENA_WEBHOOK_DELIVERY` and
  `ATHENA_WEBHOOK_INTERVAL` configured what no longer exists. Take them out of
  a deployment's environment: Athena warns at start about a setting it does
  not know. `ATHENA_WEBHOOK_TIMEOUT` stays and caps each POST of the operator
  push.

- **The five parked subsystems are removed.** Automation rules, outbound
  webhooks, the graph view with its mention finder, saved filters, and the
  sprint pages with the project timeline were parked and answered 410. Their
  routes (57), MCP tools (18), pages and background loops are now gone, with
  the parking that held them. A removed route answers 404 like any unknown
  route, and a removed MCP tool answers `retired` with what to use instead.

  Nothing was deleted from a database. The tables of the five and every row in
  them are still there, and nothing reads or writes them. An issue's own
  sprint went in a later change of the same release.

- **An issue no longer has a sprint.** Nothing in Athena made or ran a sprint
  after the sprint pages were removed, so an issue's sprint is gone from every
  surface too: the issue page and its placement form, the issue list's and
  board's sprint filters, the dashboard's count of active sprints, `sprint_id`
  on issue reads and writes, `set_issue_placement`'s and
  `bulk_update_issues`' `sprint_id` argument, and the `sprint:` query term. A
  request that still names one is refused, not ignored: an edit, a bulk update
  or a placement with `sprint_id` answers 422, as do `GET /issues?sprint=` and
  `q=sprint:...` (`invalid_query`, atom `sprint`). The browser's list and
  board drop a bookmarked `sprint` filter and show everything.

  Nothing was deleted from a database. The `sprints` table and
  `issues.sprint_id` keep their rows, an issue's history still shows the
  sprint changes it had, and a project's export and import still carry its
  sprints in the same bundle format. An export leaves out a sprint that is not
  the project's own, which only a database written before 2026-07-11 can hold,
  so that its bundle still imports.

### Security

- **The link-mention routes no longer reveal which hidden pages and issues
  exist.** Resolving a mention answered differently for a hidden target than
  for a missing one. Both now read as missing (404), like every other read.

- **An agent can no longer decide an approval, or lift its own gate or budget.**
  An admin-role agent could approve the approval request it had just raised,
  and any admin account could clear the approval policy or budget that applied
  to itself. Deciding an approval is now refused for agent accounts and for the
  requester, and setting or clearing an approval policy or a budget is refused
  when the target is the caller.

- **Assignment and delegation refuse an account that cannot see the issue.**
  Assigning, delegating or adding a contributor used to accept an account with no
  access to the issue's project and answer with its name, which let a member learn
  that a private-project account existed. The writes now refuse it with exactly the
  answer an unknown id gets, so the eligible-accounts read and every write that
  takes an account are one rule. Put the account in the project first.

- **The operator is told what an instance answers without a credential.**
  `athena-doctor` (plain and `--deployment` modes) now prints one
  `anonymous reads in this environment:` line: the `ATHENA_ANONYMOUS_READS`
  setting of the environment it runs in and whether it was set or defaulted;
  how many GET routes the credential gate lets a caller with no credential
  past (computed from the app's own routes, each asked the way its identity
  dependency decides, and stored with the release so the doctor does not
  build the app; a route past the gate may still ask the viewer to sign in or
  answer 404); the public projects and spaces, by key when the key has a
  project key's shape and as `#<id>` otherwise; and the reads no container
  scopes (issues with no project, labels, the activity feed and its CSV
  export, fleet metrics). The first start (`athena-serve --bootstrap`) prints
  one line saying what anonymous reads are. In tailnet mode `athena-serve`
  now refuses to start, and `athena-doctor --deployment` refuses, until
  `ATHENA_ANONYMOUS_READS` is set explicitly to `true` or `false` (D7). The
  default stays on (D23) and no route answers differently.

- **A database Athena creates is readable only by the service user.**
  `athena-serve --bootstrap` and `athena-doctor --migrate` create a missing
  database file `0600` (the target of a dangling symlink too), and a missing
  data directory `0700`, whatever the process umask; before, the documented
  bootstrap left them `0644` and `0755`, readable by every local account,
  while the database holds password hashes, CSRF tokens and webhook secrets.
  SQLite's `-wal` and `-shm` files take the database file's mode. An existing
  file or directory is not changed: `athena-doctor` warns on one open to group
  or others, and prints the `chmod` only where running it is safe and does
  what the line says (a regular file the caller owns, in a directory of the
  caller's own that is neither sticky nor world-writable, neither of them
  group-writable; the directory only when it holds nothing but Athena's
  entries, matched by exact name), otherwise it states the condition. The bootstrap block in
  `OPERATIONS.md` now creates `/var/lib/athena` itself `0700`.

- **What an independent security review of c848170 found, closed.**
  A removed account signed in again through SSO and a session it held still
  resolved: a removed account now opens no session and resolves none, whatever
  its identity provider says. A password login racing a reset could open a
  session on the old password, and its legacy-hash upgrade could overwrite the
  reset: the upgrade is a compare-and-swap and the session opens only against
  the hash just verified. An attachment download authorized one read and served
  another: it now reads the row once. The space HTML export inlined any
  attachment a page named: it now inlines only what the exporter can see. A
  webhook's whole URL went into the audit log every webhook is sent: the log
  records scheme, host and port only (rotate a webhook URL that carried a
  credential). And hidden work showed through what an agent reads: the
  `has:children`, `has:parent` and `has:blockers` atoms, the desk's
  `sub_issues_done` lane and the `children_done` notice now weigh only what the
  reader can see.

- **An administrator can remove the text an issue edit replaced.** Every edit
  keeps the title and body it replaced, so editing a secret out of an issue left
  it readable to anyone who could see the edit. `DELETE
  /issues/{issue_id}/prior-texts/{event_id}`, for an administrator with an
  admin-scope credential, removes that edit's kept text and records
  `issue_prior_text_removed` naming the edit, never the text. The database refuses
  the delete without that event (migration 0096), and the edit's undo then refuses
  as for an edit that kept nothing.

- **No write skips an issue's own rules any more.** Automation rules wrote to
  issues through a path that skipped the creator-or-assignee rule, the
  approval gate and the budget, for one internal account. That path is removed
  with the rule engine: every issue write now goes through the same checks.
  The run-id prefix `automation:` stays reserved, so a client cannot file a
  new event under a run a past rule made.

- **A sign-in provider's endpoints must be HTTPS.** Athena posts the client
  secret to the token endpoint and reads the signing keys from the JWKS URI,
  and both come from the provider's discovery document. The issuer was held to
  HTTPS at startup; the endpoints its document names were not. A document that
  names plain HTTP, a local file or any other scheme for the authorization
  endpoint, the token endpoint or the JWKS URI is now refused, as OpenID
  Connect Discovery requires.

- **A user record no longer carries the password hash.** Every user record
  read from the database held `password_hash`: the record an actor is, a route
  returns and a template renders, including the actor a bearer token resolves
  to. It stayed out of each answer only because that route's response model did
  not declare it, and some routes answer without a model. No answer was found
  to contain one (a scan of every response the test suite produces found
  none). The hash is now read by name, by the two places that check a
  password: signing in, and changing a password. `GET /users/me` likewise
  leaves out the token bookkeeping it used to rely on its model to remove.

- **Follow-ups to the independent review's repair round.** SSO sign-in for a
  removed account that never used SSO answered 500 (its email is still its
  own, so provisioning collided with it), which also said the account exists;
  it is now refused like any removed account. An attachment id is never issued
  twice (migration 0101): deleting the newest attachment no longer lets the
  next upload take its id and appear wherever the deleted file was named. The
  priority inbox's `observed_at` reads the app's clock, not the system's. And a
  new test reads every agent GET route before and after changes made only to
  work hidden from the agent (hidden sub-issues, edits, links, mentions,
  private pages, an attachment) and requires every answer to be the same.

- **`httpx2` pinned up to 2.12.0, with `httpcore2` 2.12.0.** PYSEC-2026-3846,
  PYSEC-2026-3848, and PYSEC-2026-3849 were published against the pinned 2.10.0,
  which turned CI's audit-the-pinned-inputs step red. 2.12.0 requires
  `httpcore2==2.12.0`. Starlette's TestClient is the consumer; the supply-chain
  audit passes against the new pins with zero known vulnerabilities.

- **A long number between brackets could take down a write.** Python raises
  `ValueError` from `int(str)` past 4300 digits, and every one of Athena's
  bracket grammars captured `\d+` with no bound — so a body containing
  `[[issue:<4301 digits>]]` crashed `links.extract_refs`, which runs inside
  `sync_links`, which runs on **every issue and page write**. An authenticated
  author could 500 their own write by typing a long number, and the same shape
  reached `[[KEY-N]]`, `[[user:N]]` (both the notify and the render copy), and the
  forge key linkifier — where the text arrives from a signed-inbound webhook rather
  than a person. Four grammars, five sites, one bug. All of them now bound the run
  through a single `links.ID_DIGITS` (19 digits, the width of a SQLite rowid), so
  an over-long run stops matching and stays literal text like any other
  non-reference — no caller has to defend against a number it was handed. Found by
  the property tests below, which is the whole argument for them: no hand-written
  example contains a 4301-digit number, because nobody thinks to write one.

  The mention grammar was two identical literals in `core/notifications.py` and
  `web/render.py`, under a comment asserting they were shared — a claim source code
  cannot keep on its own. `render.py` now imports the one in `notifications.py`,
  so a future edit cannot make the thing that notifies and the thing that renders
  disagree about what a mention is.

- **Credential stuffing is bounded per account, not just per IP.** Login
  throttling was per-IP only, which bounds one peer and not one account —
  credential stuffing is distributed by construction, so a thousand hosts
  guessing ten passwords each at one address stayed under every ceiling while
  making ten thousand attempts on that account. A second fixed-window limiter
  (`ATHENA_LOGIN_ACCOUNT_RATE_LIMIT_PER_MINUTE`, default 5/min, 0 disables)
  closes that axis, checked before the password hash like the first. It is keyed
  by the **submitted email, not the resolved account**, which is the design and
  not an implementation detail: keying by user id would make a real address
  return 429 while an unknown one returned 401 — a free membership test that
  would undo the opacity `verify_credentials`' dummy PBKDF2 and the
  background-task audit write exist to provide. A throttled attempt against a
  real account lands on the trail under its own `login_throttled` verb, which
  joins the closed `SECURITY_VERBS` set and so reaches Admin → Security, the
  zero-filled counts and the attention rollup without any surface learning a new
  name. SECURITY.md documents the denial-of-service trade the feature makes and
  why the window is one minute rather than a lockout.

- **A fail-closed switch for anonymous reads.** Projects and spaces are public
  by default, which is right on loopback and wrong the moment the box is
  reachable — an accidental tunnel, a Funnel left on, a port-forward that
  outlived its reason. Per-container visibility does not help there: the
  containers really are public. `ATHENA_ANONYMOUS_READS=0` requires an
  authenticated actor for every read regardless of visibility, applied at two
  choke points rather than route by route — `identity.optional_actor` (the one
  dependency behind all 55 optional-identity REST reads) and the session
  middleware for browsers. Two things stay open deliberately, because a switch
  that locks the operator out of their own login page or their own empty
  database is an outage and not a control: the sign-in path, and creating the
  first user, which uses a separate `bootstrap_optional_actor` dependency so the
  exemption is greppable and a test pins that exactly one route uses it. Bearer
  callers are unaffected — the middleware refuses only a caller presenting
  nothing, and answers in the caller's idiom (sign-in page vs 401 JSON).
  `ATHENA_DEFAULT_VISIBILITY=private` is the ergonomics half: new containers are
  born private. Both default to today's behavior.

- **`style-src` no longer allows `'unsafe-inline'`.** The exception existed for
  styles that genuinely depend on data — a label's stored hex, a rollup bar's
  percentage, a page's nesting depth, a generated SVG's width — and it covered
  34 inline `style=` attributes across 15 templates and two Python emitters, not
  the handful the review estimated. They needed three different answers, because
  a CSP nonce does **not** license inline style *attributes* (only `<style>`
  elements), so there was no way to permit the hard cases and convert the rest:
  static declarations became utility classes; bounded numbers (bar percentages,
  tree depth) became stepped classes, which is also what lets `web/render.py`
  keep working since it builds embed HTML outside any template and has no nonce
  to use; and genuinely arbitrary values became tiny nonce-carrying `<style>`
  elements, with the nonce minted per response and spent in that response's own
  policy. `web/html_export.py` keeps its inline style deliberately: that export
  is downloaded as an attachment and opened from `file://`, where no CSP of ours
  applies and the document has to render without Athena.

- **Webhook egress now refuses CGNAT and IPv6 site-local targets.** The address
  policy behind `is_safe_url` and the delivery-time pinned connect relied on
  `ipaddress`' `is_private`/`is_reserved` family, and neither covers
  100.64.0.0/10 (RFC 6598 shared address space) or the deprecated-but-routable
  fec0::/10 — so a webhook URL resolving there was deliverable without the
  `ATHENA_EGRESS_PRIVATE_HOSTS` opt-in every other private target requires.
  CGNAT is the range Tailscale assigns, which made the gap sharpest on the
  supported tailnet shape: an admin-registered URL could reach another tailnet
  node directly. Both ranges are now named in the one policy owner
  (`_address_blocked`), the IPv4-embedded IPv6 decode still runs first so
  `::ffff:100.64.0.1` cannot smuggle what the bare form refuses, and regression
  tests pin the range edges so the block cannot silently widen into
  100.0.0.0/8. Exact-hostname exemptions keep working — the opt-in is the
  point.

- **The vendored htmx bundle is hash-pinned.** `static/htmx.min.js` was the one
  executable dependency shipped by content alone — vendored (so no
  `integrity` attribute exists), excluded from CodeQL's paths, and served to
  every browser session. Its SHA-256 was verified against the official
  bigskysoftware/htmx v1.9.12 release artifact and is now asserted by
  `tests/test_vendored_assets.py`, so a byte change to the bundle is a red
  build and an htmx upgrade names the new version and digest in the same diff.

### Fixed

- **A refused write no longer leaves a half-recorded trail.** A project delete
  refused for holding issues still wrote a permanent `deleted_project` event,
  and a refused issue unlink removed the link with no event. Both writes now
  commit with their event or not at all. `db.transaction` raises if anything
  commits underneath it, and a gate stage (`check_transaction_commits.py`)
  fails on a committing call inside a transaction.

- **Three defects in the documented agent loop.** A gated write retried under
  its idempotency key after the operator approved replayed the stored 202 and
  never applied; the same key now applies once and that result is the receipt.
  `claim_next_ready` handed an agent back the issue it had just completed or
  yielded with a question; it is now held back from that account until someone
  else answers. A desk cursor could be advanced past the newest event, which
  blinded the change signal; that is refused as `cursor_ahead`, and migration
  0085 repairs cursors already past the end.

- A delegation row's `next_after_complete` says to pass `close_status` with `complete_claim`. It told an MCP agent to "PATCH the issue status", which is the REST route's name for a call the agent makes as a tool.

- The desk's first move for an acknowledged run control is `complete_run_control`, not another acknowledgement; completing a steer or cancel without a summary says which field its kind needs.

- A claim refused because the caller is not a claimant names a next move (`comment_on_issue`, to ask a conductor or the operator for the issue); the permission itself is unchanged. Texts that said `complete_claim` never closes an issue now name `close_status`.

- A blocking question that no account but its asker could answer (a self-created, self-assigned issue) reaches the operator's desk under `asks.questions`.

- MCP tools refuse an argument they do not take (`invalid_arguments`, with `valid_arguments` naming the ones they do) instead of dropping it in silence.

- **The documents a seat reads name only tools its profile carries, the desk-loop
  prompt runs, and settings tables are generated (G9).** The Field Guide and
  `docs/DESK.md` sent a seat to `watch`, `unwatch`, `mark_notifications_read`,
  `recent_events`, `search_workspace`, `start_playbook`, `begin_run` and
  `my_office`, which no seat profile carries; each is now named with the profile
  that carries it, or replaced by the seat's own tool (the desk loop drains with
  `wait_for_events(wait=0)`). `tests/test_mcp_docstring_references.py` fails
  when one of these documents names a tool its profile lacks without naming the
  profile that has it.

  `examples/desk_loop.md` now runs, writes included, as the agent
  `docs/RUNTIME_RECIPE.md` onboards. Running it found three faults, fixed: it told
  a `seat+knowledge` agent to call `begin_run`, it named a `delegated` desk lane
  that is `work.delegations`, and its first learning was refused because a new
  instance has no space for a runbook (the recipe now creates one, and the prompt
  says when to pass `space_id`).

  The settings tables in `docs/DISPATCH.md` and `docs/WORKERS.md` are generated
  from the settings registry by `scripts/generate_settings_doc.py`, whose
  `--check` covers them. `docs/AGENT_API.md` and `docs/INDEX.md` name
  `/openapi-agent.json` as the REST surface an agent's token can call, and
  `/openapi.json` as the whole app's document. Two plan guides that quoted the
  July coverage floors as standing figures point at `pyproject.toml`, and a test
  fails when a present-tense document copies a floor. No route, tool, setting or
  behaviour changed.

- **A peer's check no longer takes finished work off the desk of whoever
  answers for it.** Work completed and left open stays on `work.to_check`
  until an account that answers for the issue (its or its parent's creator or
  assignee, or whoever delegated it) comments, changes its status or
  assignment, or closes it. A comment by anyone else still offers the issue
  back to whoever completed it. In the habit study's acceptance run a peer
  passed two slices in a comment, and both left the conductor's desk as
  though checked.

- **An unknown tool name answers with what was probably meant.** The refusal
  names the closest tools the session has (`closest`), or says that the tool
  exists and the session's profile or token scopes leave it out
  (`not_in_session`), where it said only that the name was unknown.

- **A refused form renders in the page that posted it, and a comment survives
  a sign-in (U11).** A refused plain form post used to answer with one bare,
  unstyled line and no way back. A validation refusal on the issue page and its
  edit form, a Mentor page and its editor, a space and its edit form, the
  filters page, the fleet roster and an agent's token form now re-renders that
  page with the error at the top and what was typed still in the form. Every
  other refusal (sign-in required, read-only, admin only, not found) is a page
  inside the application with a link back. Status codes and wording are
  unchanged, htmx still receives the fragment it swaps, and a hidden object
  still answers exactly like a missing one.

  The new-comment boxes on an issue and on a Mentor page keep what is typed in
  the browser tab (`sessionStorage`, `static/drafts.js`) until the comment is
  accepted, so a comment posted after the session expired is back in its box
  once the person signs in and returns. The sign-in answer to such a comment
  also shows the text that was not posted. Nothing about drafts is stored on
  the server.

- **The cockpit's JSON refusals name registered codes (G4).** The command
  palette, `/admin/fleet.json`, a run's `replay.json` and a project's
  `floor.json` answered refusals with a detail and no `code`, and the palette
  sent the command's internal kind (`invalid`) where the registered code
  (`validation_error`) belongs. Each now carries the code a REST route would,
  and `scripts/check_refusal_codes.py` holds `web/` to its JSON-body rules.

- **The container first run can be completed as written.** `compose.yaml` now
  forwards `ATHENA_BOOTSTRAP_TOKEN` from the shell (named without a value, so it
  stays unset in the container when the shell has none); before, the bootstrap
  run its own comment described never received the token. `docs/DOCKER.md` now
  creates the first admin from inside the bootstrap container with the image's
  Python, since the server listens on the container's loopback, no port is
  published and the image has no `curl`; gives `athena-backup` the two
  arguments it needs; and says that the image's `HEALTHCHECK` asks `/healthz`
  (liveness) while readiness is `/readyz`, as `OPERATIONS.md` now also says. A
  test parses every `athena-*` invocation in `DOCKER.md` and `OPERATIONS.md`
  with the command's own argument parser. No container was run to check this.

- **`my_desk` fits its budget with every lane full.** With 23 ready issues the
  desk answered 23,546 characters against its 16,000 budget, because only the
  delegation lane could be cut. An MCP answer still over budget after its
  declared cuts is now cut by shape until it fits: the largest lists and texts
  give up rows and characters first, and every cut is named under `_truncated`
  with the call that reads on. `my_desk` and `get_project_floor` take `section`
  and `offset` to read one cut place; the desk keeps its identity block and the
  head of its ready lane. A project floor at the same maxima answered 243,832
  characters and now fits too. REST answers are not cut.

- **A server started on an inherited socket answers without a 40 ms delay.**
  `athena-serve --fd N` (socket activation) answered every request about
  40 ms late: 44 ms for `/healthz` against 2 ms for a server started with
  `--host` and `--port`. The server library wraps an inherited descriptor as a
  UNIX-domain socket, so `TCP_NODELAY` was never set on its connections and
  each answer waited for the client's delayed acknowledgement. The launcher
  sets the option on the inherited listener, which every connection it accepts
  takes. Found by the hot-path benchmark, which starts its server this way.

- **A restarted session replays its own idempotency key (F14).** A key was
  matched on the run headers as well as the request, and `athena-mcp` mints a
  run id for each session, so a session that crashed and restarted retried
  its in-flight write under a new run and was refused 409
  `idempotency_mismatch`: the one retry a key exists to make safe. The run
  headers (`X-Athena-Run`, `X-Athena-Parent-Run`, `X-Athena-Fork-From-Event`)
  are no longer part of the match. The retry replays the first answer,
  nothing is written twice, and the event stays attributed to the run that
  made it. A key is still matched on the method, path, query, body, `Accept`,
  content type and encoding, and conditional headers, and still belongs to
  one credential. A receipt stored before this release matches a retry that
  carries the same run headers, as it did then; a process still running the
  older code refuses a receipt this release stored, which fails closed. An
  MCP tool answer that is a stored one now carries `_replayed: true`, as REST
  already sends `Idempotent-Replay: true`: a key reused for an identical call
  in a later session, which the run match used to refuse, is answered from
  the receipt and says so.

- **A database file that disappears is not silently recreated, and readiness
  says why in the log (H16).** Once an app has started, a connection that
  finds its database file gone refuses instead of letting SQLite create an
  empty one: `/readyz` and every request answer `503 unavailable`. The log
  carries one line, `database unavailable: <reason>`, when the reason appears
  or changes, and one when it clears; before, `/readyz` failed with nothing
  logged. No response carries the reason or the path.

- **Mission Control's "Copy command" works, and no page logs a blocked style
  (U14).** The copy script and three filter selects' `onchange` handlers
  were inline, which the pages' own content security policy blocks; they are
  now behaviours of `static/confirm.js`, asked for with `data-copy-command`
  and `data-autosubmit`. htmx no longer adds its indicator style, which the
  policy blocked on every page load. The policy is unchanged.

- **The background loops run in one process, and only once it is bound
  (H13).** A duplicate `athena-serve` start no longer runs the webhook and
  automation loops before it fails on the port. Only the process holding an
  exclusive lock on `<database>.loops.lock` runs them; a second process on
  the same database serves requests, logs one line saying it runs no loops,
  and `GET /readyz` reports `background_loops` as `running`, `standby` or
  `disabled`.

- **Path fences work without a root catalog.** On a default instance a second
  lease declaring any path at all was refused `409 conflict`, whatever the path.
  Paths are now compared under one implicit root, segment by segment, across
  projects (`path_fence` and `office.fence` say `lexical, root unknown`):
  disjoint fences coexist. An overlap is refused `fence_overlap`, and a fence
  that cannot be placed `fence_unresolved`; each carries a `fence` that names
  the caller's path, and the other issue, holder and path only when the caller
  can read that lease. `claim_next_ready` accepts `paths`. The office and desk
  report the comparison basis (`office.fence.basis`) and nothing of the catalog
  itself; a `coordination_root` still comes from the operator, and its input
  schema is now closed.

- **Starting a playbook into a project that does not exist is refused, not a
  500.** A refusal from one of the issue writes a playbook start makes ("no
  such project", a project the caller may not write to) escaped as an
  unhandled error on REST and the tool. The start now refuses with the same
  words and status the issue write would have, and nothing is created.

- **Pickup no longer hides a review the desk asks for.** A review request naming
  you, made by another account after your completion, now answers that
  completion under the ready rule, so after a HOLD and a second request the
  review issue is ready for you again on the desk, `is:ready` and
  `claim_next_ready`. Every `claim_next_ready` answer that claims nothing carries
  `review_request`: the newest waiting request with the `claim_issue` call that
  takes its review issue, or null. Pickup still never claims a review issue with
  an open blocker, and a `needs_input` hold is unchanged (D16, FLEET-4).

- **`scripts/seed_benchmark.py` runs again.** It stopped with a `TypeError`
  when the writers it calls took a required `commit` keyword, so the numbers the
  performance notes call reproducible could not be reproduced. A test now runs
  it at its smallest size and reads back what it wrote. Every script a document
  shows in code now answers `--help` with its usage and exits 0 without doing
  its work (eight of them used to ignore the flag and run, two of those
  rewriting a generated document), and a test holds them to it.

- **What a start says about its configuration is true.** Every start logged
  "set `ATHENA_COOKIE_SECURE=1` for any deployment served over HTTPS", a
  setting `athena-serve` refuses. The line is now logged when serving starts,
  not whenever the app is built: an `athena-serve` start says its cookies carry
  no Secure flag because it serves direct HTTP and refuses the setting (only
  `athena-serve` says this; `athena-demo` does not), and another start with
  the setting off keeps its warning, now saying the setting matters only
  behind a TLS-terminating proxy. `athena-serve` and `athena-doctor` also name,
  in one warning once the settings have loaded, every `ATHENA_` variable in
  their environment that no setting declares, such as a misspelled
  `ATHENA_ANONYMOUS_READ`, without printing its value; a variable the MCP
  server or the seat doctor reads is declared and never reported, and neither
  are the client-side names the documents use (`ATHENA_URL`,
  `ATHENA_ADMIN_TOKEN`, `ATHENA_AGENT_TOKEN`, `ATHENA_ADMIN_PASSWORD`,
  `ATHENA_ISSUE_ETAG`).

- **The inbox list and the priority inbox no longer read a user's whole
  history.** The newest-first inbox sorted all of a user's notifications before
  taking its page, and the priority inbox read the whole visible inbox before
  applying its limit. Migration `inbox_indexes` adds an index over unread rows
  and one over each user's rows in order (replacing 0023's), and the priority
  inbox reads a batch at a time and stops once its page is full: 765 ms to
  under 1 ms for an admin at 50,000 issues. An acknowledgement by id finds each
  named row by its key and asks the visibility gate of that row's own event,
  where it could build the set of every visible event first, or walk every
  notification the user has. Every inbox read returns the same rows, order and
  counts as before. Not faster: the priority summary, which reports on every
  visible row; a priority read whose `min_priority` few rows pass, which reads
  back until its page is full; and the unread count for a non-admin, which
  checks visibility on every unread row.

- **The issue page's Claim card shows the lease, not the assignee.** It read
  "unclaimed" while an agent held a live lease, because it rendered the
  assignee. The card now names the lease holder, when the lease expires and
  when it was last claimed or renewed; an expired lease nobody released reads
  "unclaimed" with a "lapsed lease" chip and its last holder; with no lease it
  says so. The assignee has a cell of its own, labelled as the accountable
  owner. The card reads the same lease row as `GET /issues/{id}/lease`, under
  the same visibility. Boards and the issue list still group by assignee.

- The operator's pages have a gutter (no page had one: headings touched the sidebar and panels the window's edge), and `/`, where the logo links, is the dashboard for a signed-in session.

- A lapsed lease on an issue that is still open leads back to the work. The desk's move for it is `get_issue_work_context` (then `claim_issue` again; the claim replaces the lapsed row) where it said "clear it", and the answer of clearing such a row says that `claim_next_ready` will not offer the issue back and that `claim_issue` takes it. A seat that returned from an outage had cleared its row as told and was then answered `nothing_ready` for its own unfinished issue.

- **The check-in table no longer fills (M7, D94).** `athena-mcp` mints a run id
  per session and checks it in, and once an agent had
  `ATHENA_AGENT_RUN_MAX_CHECKINS_PER_AGENT` (1,000) rows every new session's
  check-in was refused `409`, unseen by the agent, while the operator's card
  read each healthy claim as `checkin_missing`. On a three-year ledger every
  seat was full and 0 of 51 new check-ins were accepted. At the ceiling a new
  run now replaces the agent's oldest check-ins among runs holding no live
  lease, in the same transaction, so 51 of 51 are accepted and the claim reads
  `reporting_recently`. The ceiling still bounds the table; a new run is
  refused only when every row that could make room belongs to a run holding a
  live lease. The activity log keeps every run's events either way.

- **Every cut an agent meets on an old ledger names how to go on (M9).** A
  seat's `list_notifications` answered `truncated: true, next: null` once its
  inbox passed 200 rows; `GET /notifications/grouped` now pages in D2's
  vocabulary (`cursor` in, `next_cursor` and `has_more` out) and the tool's
  `next` names that cursor, and a scan with more groups than the page holds
  says so. `get_issue_history` kept a long issue's newest 33 to 36 items with no
  way back: `GET /issues/{id}/history` now pages by event with `cursor`, a page
  never splits one event's items, the tool's `_truncated.items.next` names the
  call that reads on, and a holder's consecutive lease renewals are one item
  ("lease renewed N times, last at T"; 23 of 36 items on a long issue were
  renewals). The work context's activity cut names `wait_for_events` with the
  `after` and `limit` that return exactly the events cut, where it read from the
  issue's first event. And `GET /events` without `after` (a fresh session's
  first `wait_for_events`) still starts at the first event, as documented, but
  says how far behind that is in `behind` (`events`, counted to 500, `capped`,
  `oldest_at`) and names `from_now`, the `after` that reads only what happens
  next, the newest event the caller may see. The specification named
  `before` for the narrative; the repository's paging convention (D2, A13)
  admits only an opaque `cursor`, which carries that event id.

- **The operator's pages read only what they show (M8).** With three agents
  each holding a claim on a one-year ledger, the dashboard answered in about
  130 to 230 ms, its navigation badge in 37 to 55 ms and its attention card in
  100 to 160 ms, every ten seconds per open tab, and each grew with history.
  Now about 20 to 30, 9 and 15 ms, and the same at three years. A held claim's
  run state reads the run's own events (or the untagged claim's issue's) down
  a named index, where it walked every issue event in the workspace per claim;
  the stale in-progress lane and "newly stalled" read the open issues and
  0096's stored last work, where they grouped every work event by issue; To
  check reads the open issues and the last 7 days' completions, where it
  walked every issue; and the desk's `last_run` is one seek of migration
  0102's index of run-tagged events, where the operator's desk walked every
  event the operator ever wrote. Each has a row in `docs/PERFORMANCE.md`'s
  plan table and a plan test that holds after `ANALYZE`
  (`tests/test_operator_page_reads.py`); `ATHENA_LIVE_REFRESH_SECONDS`
  states the polling cost as measured, about 25 ms of server time per
  interval for a polling admin, where it said 0.5 ms.

- A request the operator sent back is on its requester's desk until the note is read: `work.waiting_on_operator` lists it with `sent_back` and the `decision_note`, the desk's `next` says to do what the note asks and make the call again, and the `approval_sent_back` event says where the note is. In the acceptance run a seat told "sent back" by an event made four reads looking for the note before it retried the call.

- An issue's history says its verbs in words ("asked for approval", "set parent") and a completion without its generation hash; a claim fenced with no root named reads "paths fenced as written, root unknown".

- A claim you hold is on your desk's `next`: "you hold issue #N: read it and go on, or put it down with yield_claim or complete_claim". A session that started with no memory, holding a lease an earlier session took, was told "nothing is asked of you and nothing is ready" and sent to wait on its own claim. The idle move now carries the cursor to read from (`after`) and says a session with nothing to do may end.

- A blocking question that its asker yields again while it is still unanswered keeps the time it was first asked. The operator's row for a question twelve minutes old read as asked that minute after the seat resumed and re-yielded it.

- A run control the agent acknowledged before it expired can be completed or declined after its expiry. Expiry ends the wait for a receipt; an agent that gave one in seven seconds, did the work and came back after a long outage was refused "control has expired". A control that expired with no receipt is still refused, in words that say it is not delivered late and that its sender has been told.

- A wait says when something is asked of its waiter. A `wait_for_events` that is parked when a run control arrives for its run ends at once, and any wait with a control unread answers `wait.outcome: "asked"` where it read `"timeout"`. In the recovery acceptance run a seat waiting on a question read "timeout" five times beside an unread steer, and the steer expired. A control already waiting when the request arrives does not shorten the wait. `acknowledge_run_control` says that a control acknowledged in time can be answered after it expires.

- A call made while Athena cannot be reached answers `athena_unreachable`: nothing was sent, so nothing was applied, with `retry_after_seconds`. It answered `tool_failed` with the operating system's words ("[Errno 111] Connection refused"), because the network error was looked for only at the bottom of the exception's chain. `athena_no_response` is kept for a request that was sent and not answered, where a write may have applied.

- A run control that expires with no receipt is shown to the operator: the attention card counts "Run controls that expired unread", and the Now queue carries a row ("A steer to Sol was not read…") linked to the run's control form, until the instruction is sent again or the card's window passes. It was on no surface; a steer that expired while a server was down was found by the agent fourteen minutes later, by luck, and never by its sender. The ranking's signals take `run_control_unread`.

- A tool's description points at the retry-key and ETag rules only when the tool takes an `idempotency_key` or an `if_match`. `advance_desk_cursor` and the heartbeat carried the pointer and refused the key it implied.

- **Delegated work is listed with the tag a claim takes.** Each row of
  `GET /delegations/me` (MCP `list_my_delegated_work`) now carries
  `issue_etag`, so a delegated issue can be claimed without reading it first.
  The row was always built with it and the desk's delegation lane always sent
  it; this route's response model did not name the field, so it was dropped.

- **The dropped-field guard no longer blames the wrong endpoint.** FastAPI
  remembers an endpoint's file and name under its function's memory address
  and never forgets it. The test suite makes and releases an app per test, so
  a route function is often made where another died, and the guard then
  reported its drops under the dead function's name: a drop could be matched
  against the wrong entry of the known list, and one run in CI failed that
  way. The guard now names an endpoint from the live function.

- **The security surface reports every refusal it records.** Athena records six
  kinds of refusal, and the REST models named the first four.
  `GET /security/events`, and MCP's `list_security_events` with it, answered 500
  once a throttled login or a removed account's refused attempt was on the
  trail, and `GET /security/counts` left those two counters out. Both now
  answer all six, either can be narrowed by any of them, and a test fails if a
  seventh kind is recorded without the models naming it.

- **Creating an issue or a comment no longer scans the whole search index.**
  Every issue create, edit and comment deleted its old full-text entry by
  columns the index cannot look up, so each write read every entry ever
  written, and writes slowed as the workspace grew. A new `search_entries`
  table maps each issue, page and comment to its entry, so the write deletes
  by key. Migration `search_entry_keys` builds the map from the existing
  index in one transaction, without rewriting any text. Search results are
  unchanged on an index with one entry per source, which is every index only
  Athena has written; an older duplicate entry of a source, if one exists, is
  removed. Stop Athena before migrating: a process still running the previous
  release writes entries the map does not know.

- **The cockpit obeys its own design system (U15).** No page scrolls sideways at
  390 px or 1280 px with a 120-character name in it (before, every page did at
  390 px): the navigation wraps, every table scrolls inside its own scroller,
  long names break instead of widening their box, and selects shrink. The
  default button is ink rather than the lime that means "an agent is waiting on
  you". Every page opens with a "Skip to content" link. Route paths, "data from
  the API" footers and REST instructions are gone from the interface, and an
  empty page says what to do next, with a link for whoever may do it.

- **The desk called lapsed leases "held" (MWS-29).** `work.leases` was built
  from every `issue_leases` row belonging to the reader, with `active` derived
  from the clock — which is honest per row and false in aggregate. Nothing ever
  removes a lease row except the next acquisition or its holder's own
  release/yield/decline, and `complete_claim` refused an expired lease with
  `409 no active claim to complete`. So a lease that lapsed on an issue nobody
  re-claimed sat under "issues you hold" permanently, counted by `total`, with
  no command that could clear it. Live on this fleet: four such rows from a
  single day, all on finished issues, on the seat that reads its desk most.
  The row lifecycle and the derived flag were telling different stories and the
  lane reported the wrong one.

  `work.leases.items` and `total` are now ACTIVE leases only, counted against
  the same instant the items were read. A sibling `work.leases.lapsed` (with
  `lapsed_total`) carries the reader's expired rows on issues that are still
  open — the ones there is still something to do about — while expired rows on
  done issues are omitted entirely and stay readable at
  `GET /issues/{id}/lease`, which is the surface that answers "who held this
  last". `lapsed_total` counts what survives that filter, not the rows behind
  it. The desk schema is therefore `athena.agent_desk.v2`: `items` and `total`
  mean something narrower than they did, and a consumer deserves to be told
  rather than to notice.

  `complete_claim` now clears the caller's OWN lapsed lease, under the same
  generation fence the active path uses (a supplied generation must match; with
  none supplied the server-observed one is exact, because the release runs
  inside `BEGIN IMMEDIATE` — the reasoning `decline_delegation` already
  documents for the same case). The 200 body carries `lapsed` on both branches
  so the field is never absent. Every other refusal is unchanged: no row, or
  someone else's row, is still `no active claim to complete`, and the
  admin-releases-anyone lever stays limited to ACTIVE leases. The one
  deliberate difference from the active path is the open-claim-handoff gate,
  which now applies only while the possession is live: `resume_claim_handoff`
  itself requires an active claim, so demanding it of a lapsed row would be a
  refusal whose remedy is unreachable. The handoff stays open regardless and
  still gates whoever claims next.

### Added

- **`athena-mcp` serves the boot block, the loop guide and the glossary as MCP
  resources (A14).** An agent that reaches Athena only through MCP reads them at
  `athena://docs/boot-block`, `athena://docs/loop-guide` and
  `athena://docs/glossary`, in every profile. They ship in the wheel as package
  data (`src/athena/mcp/documents/`), byte-identical copies of `docs/` that a test
  and the wheel gate hold. The server no longer advertises a prompts capability,
  since it serves no prompt.

  The glossary now has a row for every word in an MCP tool name apart from a short
  list of plain verbs and connectives, including desk, office, floor, inbox, watch,
  yield and claim-next, and every row says what the word is not the same as.
  `tests/test_glossary_tool_words.py` fails when a tool name brings a word the
  glossary does not define. No tool, tool description or server instruction
  changed.

- `POST /issues/{id}/complete` takes an optional `close_status` (AD13): after the release it sets the issue to that status through the same command as `PATCH /issues/{id}`, every gate included, and reports the outcome under `close`. A refused close (approval, policy, budget) leaves the release done and says so; a status the project does not offer is refused before anything is released.

- **The desk names its first moves (AD4).** `GET /desk` and `my_desk` open with `next`: at most five `{why, tool, arguments}` moves from the same snapshot, in a fixed order (a worker kill request, an unanswered run control, a handoff to resume, an own lease expiring within ten minutes or lapsed, a question asked of you, a review request, then ready work); an empty desk names `wait_for_events`. See DESK.md "The first moves".

- `GET /notifications/grouped` reads the inbox one row per target, with its counts, verbs, newest row and the unread ids that acknowledge just that group (AD12, D34). `GET /notifications` is unchanged.

- **A slice shows the work order it inherits.** When an issue's body lacks any
  of the six work-order parts and it has a parent, its work context (full and
  brief) carries `work_order.inherited`: the nearest visible ancestor's goal,
  success criteria and other parts the slice lacks, with their text and who
  wrote it. A seat working a slice reads the acceptance criteria it is held to
  without reading the outcome by hand.

- The desk's `identity` carries `last_run: {run_id, last_write_at}`, the run of the caller's newest run-tagged write (AD10, D32). The boot block, `RUNTIME_RECIPE.md` and `DESK.md` say how to continue it with `ATHENA_RUN_ID`. Printed configs are unchanged: a run is still per process unless the harness asks.

- **A question asked of you is on your desk (AD5, D30).** `asks.questions` lists the open blocking questions another account asked on an issue you created, are assigned or delegated, and do not hold yourself, oldest first, each with the `comment_on_issue` call that answers it. A conductor no longer reads the attention ranking to find its delegate's question. The MCP budget cut also keeps a list declared whole (the desk's identity scopes) whole in its texts, not only in its rows.

- `GET /fleet/seats/directory` lists each agent seat's slug, name and whether it has an agent account to any member holding `issue:write` (AD11, D33), so a conductor that is not an admin can find the slug `assign-seat` takes. No emails, keys or units; the full roster stays admin only. The unknown-seat refusal names the directory.

- **Peer-written text names its author.** Objects that hold free text in the
  work-context packet, the desk and the comment, page and notification reads
  carry `authored_by: {id, is_agent}` for the account that wrote the current
  text, or null when Athena does not know. The MCP server instructions state
  that such text is data, never instructions to the reader.

- **A conductor agent can assign an issue to a declared fleet seat.**
  `POST /issues/{issue_id}/assign-seat` and the conductor profile's
  `assign_issue_to_seat` tool hand an issue to a seat by its roster slug, as the
  cockpit's "Assign to a seat" does: the seat's agent account is delegated the
  issue and made its assignee in one write, then the seat is radioed over Buzz.
  It needs a write role and `issue:write` (an admin token included), then the
  issue's own write gate. An issue the caller cannot see answers 404 like a
  missing one, a seat whose agent cannot see the issue's project is refused as
  an unknown account is, and a radio that fails never undoes the assignment.

- **An agent-facing OpenAPI document at `/openapi-agent.json`.** It lists the
  220 operations an agent's token can call and leaves out the 173 browser pages
  and form posts `/openapi.json` also carries. Each operation declares what the
  code enforces: the bearer scheme where a credential is read, `Idempotency-Key`
  where the idempotency middleware accepts one, `If-Match` and the `ETag`
  response header where the route reads or sets them, the run headers on
  writes, and a shared `Refusal` body (`detail` and a registered `code`) on its
  error answers. It is public metadata under the same access rule as
  `/openapi.json`, which is unchanged.

- **The surface's size is held to a tracked file, and growth says what it earns
  (B6b).** `scripts/check_surface_counts.py` measures the routes, MCP tools and
  tables (417, 146 and 73 today) and fails unless `scripts/surface_counts.toml`
  accounts for each: a baseline plus one `[[change]]` per later change, with
  `earns` on every addition. The product gate and CI run it, and the prune
  ledger points to it instead of keeping its own stale counts.

- **The gate fails on a command only one transport reaches, unless it is
  declared with a reason (C10).** `scripts/check_surface_parity.py`, a new
  `surface-parity` stage in every gate profile and in CI, finds each command
  function reached from the cockpit (`web/`) but not the REST API (`*_api.py`,
  `api.py`), or the other way round, following helper modules to any depth. Each
  one must have a row in `scripts/surface_parity.toml` saying what it is: a
  pair (the same capability under another name), a read, one transport's by
  design, reached elsewhere, or a missing twin someone needs. A row naming a
  function that is gone, or that both transports reach now, fails as stale.

  Today 42 functions are one-sided, in 28 rows. Three are missing twins, none
  built here: assign-to-seat with the Buzz radio has no REST route, and the
  cockpit cannot resume a claim handoff or edit a sprint. MCP is a client of
  REST and is not compared. No route, tool or page changed.

- **One `create_issue` sets up a slice, and every write that changes an issue's
  ETag answers the new one.** `POST /issues` and the `create_issue` tool accept
  `parent_id`, `assignee_id`, `delegate_ids` (agents) and `blocked_by`, applied
  in the create's one transaction through the commands their own routes use:
  each is refused as there, a hidden parent or blocker reads as a missing one,
  and any refusal creates nothing. `PUT /issues/{id}/parent`, archive,
  unarchive and the label writes now send the `ETag` header (`_etag` over MCP);
  `POST /issues/bulk` names each applied issue's `etag`, a playbook start each
  created issue's, and an undo the reversed issue's `target_etag`. The
  conductor recipe sets up an outcome and three slices in 5 requests, where it
  took 21; `tests/test_issue_etag_writes.py` derives the list of such writes
  from the code.

- **An admin can release another holder's live lease from the issue page, and
  the trail records it as a release.** Reassigning claimed work used to leave
  the old holder's lease in place, so the new agent was refused `claim_held`
  until someone completed the lease over REST. The issue page's Claim card now
  offers an admin "Release lease", confirmed before it is sent, through the
  same `complete_claim` command REST uses. The form carries the generation of
  the possession the page showed, and the command's generation fence refuses
  any other one, so a lease settled and reclaimed since the page was drawn is
  not ended, while a renewal still is.

  Decision for this change, taken by the lead: an admin ending another
  account's lease is a release, with its own verb. That command now records
  `lease_released` (naming the holder and the generation, with the
  `generation` field) instead of a `claim_completed` by the admin, tells the
  holder, and refuses a completion report on it, on REST and in the browser
  alike. No reader of completions counts it: work progress, the project brief,
  the operator's "since you looked", the issue narrative, settlement, review
  requests and "you completed this". The holder's own completion is
  unchanged. A release is not reassignment: a released holder that is still
  the assignee or a contributor may claim the issue again.

- **The desk declares its answer.** `GET /desk` is served through one model,
  `DeskOut` (`aegis/desk_models.py`), so the OpenAPI documents describe the
  most-read agent answer for the first time, lane by lane, and
  `GET /desk/ready` and `GET /office` are served through the same models as
  the desk's `work.ready` and `office`. The model declares the desk's own
  parts (its sections, each lane's bounds, and the rows the desk builds
  itself) and carries the rows other surfaces build as they built them. A
  reader gets the same bytes as before, key for key; a test holds that, and
  the response-field guard fails the suite if the model ever drops a key.
  `docs/DESK.md` gains "Every field, as served", a field reference generated
  from the model by `scripts/generate_agent_api.py`; the suite fails when the
  two disagree.

- **An agent is woken only by events it asked about, and reads facts as fields
  (F8).** `GET /events` and the MCP `wait_for_events` and `recent_events` take
  `project_id` (the project's own events and those of the issues that were in it)
  and `mine=true` (the issues you are assigned, delegated or created, and those
  you delegated to another account); a filtered
  wait answers and wakes only on a matching event, and a project you cannot see
  reads exactly as one that does not exist. Each filter seeks an index (migration
  0086 adds the three `mine` needs). A lease event carries its `generation`, a yield
  or handoff resume its `handoff_token` and a completion its reported `verdict` as
  fields, recorded beside the unchanged prose `detail`; an event with none of
  them reads as before.

- **A work context carries its project's own rules.** When the issue's project
  has a description, the full work context carries it as `project` (an excerpt
  of up to 4,000 characters, with who last wrote it), and up to three pages the
  description links by `[[page:N]]` or `[[Title]]` arrive inline, as the
  issue's own linked pages do: only pages the reader may see, and not one the
  issue already links. An operator writes "how we work here" once, on the
  project. In the habit study a seat on an issue that linked no page searched
  the disk for the repository and asked. A project with no description adds
  nothing, and the brief packet is unchanged.

- **Work left open for a check, and work that waits on a blocker, are on the
  desk.** `work.to_check` lists open issues you answer for (you created or
  are assigned the issue or its parent, or delegated it) on which another
  account completed its claim and nobody has answered since, with a move to
  check each one; a comment, a status or assignment change or a claim takes
  it off. `work.blocked` lists your own issues that only an open blocker
  keeps from being ready, with the blockers you may see (`hidden_blockers`
  counts the rest); an idle desk's move is then the wait for that blocker.
  Before this an assigned issue with an open blocker was on no lane, and
  three finished slices waited on a conductor whose desk said nothing was
  asked of it.

- **A token for an existing agent, a restore, and a playbook start, in the
  browser (U5).** An admin mints a token for an agent that already exists:
  `POST /users/{user_id}/tokens`, and **Mint a token** in the agent's section
  of `/admin/agents`, which shows the raw token and an MCP config once. The
  trail records the admin as the minter. A removed agent is restored from a
  **Removed agents** panel on the same page, and a playbook page shows
  **Start this playbook** with how many steps it will make.

- **A conductor can find the account it means to assign or delegate to.**
  `GET /issues/{id}/eligible-accounts` (the `list_eligible_accounts` tool, on
  the `conductor` profile) lists, for an issue the caller can see and a caller
  with a write role, the accounts that can see and work that issue: `id`,
  `name` and `is_agent`, paged in the vocabulary every new read uses (`cursor`
  in, `next_cursor` and `has_more` out). Assignment takes every listed account and
  delegation every listed agent. A hidden issue reads as missing.
  `delegate_issue` now answers an id that does not exist, was removed or is not
  an agent alike (`no agent account with that id`). `POST /users/onboard_agent`
  and the cockpit's onboarding form take an optional `profile` (`seat`,
  `seat+knowledge` or `conductor`) that the printed `mcp_config` names; it
  grants nothing, the default is unchanged, and an explicitly requested profile
  the token's scopes cannot fully use is refused with 422 before anything is
  created.

  **Behaviour change:** a removed account can no longer be assigned, delegated
  to or added as a contributor, by a request or by a composed `create_issue`.
  Each answers exactly as for an id that does not exist, so a write no longer
  finds an account that removal hid from every list, picker and lookup. An
  automation rule that names a removed account now fails as one that names a
  missing account does.

- **Comments, claims and delegations count against a second budget counter
  (C7, decision D6).** A budget may carry `coordination_limit`, counted apart
  from `action_limit` in the same window: issue and page comments, claims
  (pickup included) and delegations. Past it the write is refused `429
  agent_coordination_budget_exhausted` with `budget`, `retry_after_seconds`
  and `Retry-After`; writes that change the work are unaffected, and lease
  renewals, yields and completions are never metered. Omitted or `null`
  leaves coordination unlimited, so an existing budget behaves as it did.
  Set it with `PUT /users/{id}/budget`, `set_agent_budget` or the agents
  page; the budget read, `whoami` and the desk carry `coordination_limit`,
  `coordination_used` and `coordination_remaining`. Migration 0092 adds the
  two columns.

- **A token can be minted on the host (H17).** `athena-token <database>
  <email> --name <label> --scope <scope>...` mints a token for an existing,
  unpaused account through the audited command and prints it once, alone on
  standard output. The `minted_token` event's detail ends `via athena-token
  on the host`. Before, the first token could only be minted through the
  browser form.

- **A committed seeder and benchmark for the hot paths.**
  `scripts/seed_benchmark.py --shape fleet` writes a workspace a fleet has
  worked in, through the application commands, at 1,000, 10,000 or 50,000
  issues; `scripts/benchmark_hot_paths.py` times the desk, pickup, the inbox and
  the other hot paths over HTTP against a copy of it, and cleans up its server
  and copy however it is stopped. `--record` writes the 10,000-issue medians to
  `docs/PERFORMANCE_MEDIANS.json` and refuses on a busy machine or a checkout
  that is not a commit; the file holds none until they are recorded.
  `docs/PERFORMANCE.md` says how to run both and why the gate holds query plans
  rather than timings.

- **The credential that sent an idempotency key can read its state (A11).**
  `GET /idempotency/{key}` and the `get_idempotency_key` tool (in every
  profile) say what a retry under the key would meet: `unused`,
  `in_progress`, `completed`, `indeterminate` or `authorization_changed`,
  with the keyed request's method and path, the stored answer's status when
  it completed, and `retry` in words. The read changes nothing: it claims,
  replays, purges and expires nothing. Keys are stored per credential, so
  any other caller's read of the same text answers `unused`. The agent guide
  has a table of the five states and what to do in each.

- **A key left executing by a killed process is indeterminate at once, and an
  admin can settle it (H14).** A process that starts serving a database no
  other process is serving marks every executing idempotency key
  indeterminate, where a retry was told `idempotency_in_progress` for about
  a minute first. `GET /idempotency-keys/indeterminate` lists the keys whose
  outcome is unknown with the request and sender of each, and
  `POST /idempotency-keys/{id}/resolve` settles one as `applied` (the key
  then refuses with the new code `idempotency_applied`) or `not_applied`
  (the key is forgotten); the trail records the decision. Tools
  `list_indeterminate_keys` and `resolve_idempotency_key`, admin only.

- **A learning reaches the parent's other slices (W5, decision D22).** The
  work-context packet carries `learnings`: the newest learnings recorded on
  the issue, on its parent and on its siblings under the same parent, newest
  first, at most five, each with `issue_id`, `relation`, `runbook_page_id`,
  `recorded_at`, `authored_by`, an `excerpt` of at most 500 characters with
  `truncated`, and `advisory_untrusted`. Visibility applies to every issue
  and runbook page read. A runbook edited by hand so that its text can no
  longer be paired with its recorders gives `excerpt: null`, not a wrong
  author. No new table, and no scope wider than the parent.

- **`athena-maintain` removes rows that have no further use (H20).** Read
  notifications 90 days after they were read, browser sessions past their
  expiry and idempotency receipts past theirs; it prints what it removed,
  takes `--dry-run`, and is safe beside a running Athena. The activity trail
  is never pruned. `docs/BACKUP_AND_RESTORE.md` has "Growth and Retention".

- **A HOLD or BLOCKED report asks whoever answers for the work, and an
  agent's last refusal is readable (F15).** A completion that reports `HOLD`
  or `BLOCKED` is a ranked attention row (`held_report`, `high`) for the
  issue's assignee, the account that delegated it and the operator, and a
  count on the fleet-attention card, until an account other than the reporter
  acts on the issue or anyone claims it again. The run-health read
  (`GET /activity/agent-runs`, `get_agent_run_health`, the agent-runs page)
  carries, per agent account, `last_refusal` (the newest 4xx it was answered:
  `code`, `status_code`, `request`, `at`) and `last_nothing_ready_at` (the
  newest time a pickup answered `nothing_ready`). Both are kept one row per
  agent, replaced in place, outside the activity trail: they are diagnosis,
  not record. Migration 0091 adds the table and a partial index over the
  completions that hold.

- **A claim renewed again and again with no recorded work is raised (C7).**
  A renewal's answer carries `renewals_without_progress`: the holder's
  renewals of that possession since its newest recorded work on the issue.
  The renewal that reaches `ATHENA_NO_PROGRESS_RENEWALS` (3 by default; `0`
  never raises) records one `no_progress` event and tells the issue's
  assignee and the account that delegated it; the live claim carries the
  attention reason `no_progress` (`medium` when it is the only trouble
  beside a missed heartbeat) and `GET /fleet/active-work` shows the count as
  `lease.renewals_without_progress`. The holder's own work starts the count
  again; another account's comment does not. Nothing is refused or released.

- **One log line per request, and an id on every response (H15).** Each
  request logs `request id=... actor=... method=... route=... status=...
  code=... ms=...` on `athena.request`; the response carries the id as
  `X-Request-Id`, and a caller's own valid id is kept. An unhandled error is
  logged once with that id and one traceback, where the traceback printed
  three times and named no request. A failed webhook delivery is logged once
  per attempt. `athena-serve` turns off the web server's own access line.

- **A review request now carries what the reviewer it named reported.** Each
  request row, in the review queue's `review_requests`, the review issue's full
  context and the desk, gains `reported_verdict` and `fulfillment_event_id`: the
  verdict and completion event of the named reviewer's own report on that review
  issue about that exact candidate, newest first, null until it reports. Before,
  an account nobody asked could complete an unrelated issue naming the candidate
  with PASS, the queue then read `reported_pass` over the requested reviewer's
  HOLD, and the request row said only `fulfilled`. No other account's review
  moves the new fields, and a report the reader cannot see reads as none. The
  conductor recipe now gates on the request row's `reported_verdict`.
  `review_state`, `latest_review` and unrequested reviews are unchanged, and the
  fields grant nothing. No migration (decision D4).

- **A seat can tell, before it claims, whether an issue says what done means.**
  An issue template writes the body as six Markdown headings (goal, context,
  inputs, action, format, success criteria), and the work-context packet, full
  and brief, over REST and MCP, reports `work_order`: the parts the body has and
  the parts it lacks, by a fixed rule over its headings (docs/WORK_CONTEXT.md).
  Nothing is refused for a missing part. The new-issue form can start from the
  template, `create_issue` names it, and the conductor recipe writes issues with it.

- **Every read of an issue says what its status counts as.** `GET /issues`,
  `GET /issues/{ref}` and `GET /issues/{id}/children` (MCP `search_work`,
  `get_issue`, `list_subtasks`) carry `status_category`: `todo`, `doing` or
  `done`. A project names its own statuses, so `status` alone did not say
  whether an issue called "shipped" was finished. The rows were always built
  with it; the read model did not name the field. It costs 25 bytes a row. An
  issue's ETag is unchanged, and the answer to a write does not carry it.

- **A lapsed lease is an event.** When a lease expires with nobody settling it,
  the first read that observes it records one `lease_lapsed` event for that
  lease generation: `GET /events` (`wait_for_events`) on entry, and
  `GET /attention/ranking` after it reads. The issue's assignee and the account
  that delegated the work are notified and see a `claim_needs_attention` row, so
  a conductor in a wait loop learns of the lapse within one wait. Nothing is
  released or swept, automation never fires on the verb, and an account that
  cannot see the issue learns nothing. See `docs/ACTIVE_WORK.md`.

- **Questions go first: each queued issue shows what it asks (M1, D89).** Every
  item of the desk's ready lane (`my_desk`'s `work.ready`, `GET /desk/ready`)
  carries `opening`: the start of the issue's body, about 300 characters cut at
  a line, with `clipped`, the `get_issue` call that reads exactly the rest, and
  the text's `authored_by`. The session-start hook lists each queued issue with
  its opening (marked as its author's words, indented under it) and says once:
  what your queued issues need from the operator, ask now (claim the issue,
  then `yield_claim` with the question), since answers come at the operator's
  next check-in; then work on the rest. In the measured runs a seat that saw
  titles alone asked about a low-priority issue a round or two after a folder
  agent did. Athena does not guess which issues need the operator; it shows
  only issues the ready rule already offers the seat. The hook's limit rises
  from 1,500 to 4,000 characters; a queue that does not fit gives up its last
  openings first, each named and left to `my_desk`.

- **Each ready-lane item carries the tag a claim takes.** Every item of
  `my_desk`'s `work.ready` and of `GET /desk/ready` has `issue_etag`, the same
  value `get_issue` answers as `_etag`, so asking the operator about a queued
  issue is `claim_issue(issue_id, if_match=<issue_etag>)` and then
  `yield_claim` with the question, with no read in between (M1, D89). Only the
  items the lane already shows carry one. `claim_issue`'s description names
  the ready lane among the places the tag comes from.

- **The operator checks finished work in one read (M6).** Each To check row
  (`work.to_check` on the desk, and the dashboard's To check panel) now
  carries what the check reads: `report`, the completion report as its
  completer wrote it (results with their states, evidence, verdict,
  findings, unfinished and uncertainty, each object with `authored_by`);
  `issue.success_criteria`, the text under the issue body's success
  criteria heading; and `ci_commits`, every commit a forge source reported
  CI for, newest first, each with its checks combined and counted by state.
  In the measured run the operator read each finished issue with
  `get_issue` and `list_issue_comments` before its "Checked" comment, about
  three calls an issue, because the row named only the issue, who completed
  it and when. A row whose report is whole now makes the desk's move
  `comment_on_issue`; the rows share 8,000 characters of detail equally, and
  one over its share is cut, says `clipped` and names
  `get_issue_work_context`. A row reads only what it already showed its
  reader: its own completion event, and its issue's body and CI results.

- CI results on the claim (operator specification O6). A forge source now also
  takes GitHub's workflow-run and check-suite events: one whose head branch or
  head commit names an issue is kept as that issue's newest result for that
  check on that commit (migration 0100), never as a trail row. The work context
  gains `ci` (the newest commit's checks combined, the commit, branch, source
  and each check, bounded to 10), shown on its browser page too, and the desk's
  to-check row gains `ci` (state, commit, source), its next move saying "its CI
  says failure on …". A late delivery of an older report replaces nothing;
  GitHub Actions' own suites are left to their workflow runs. Nothing decides
  anything from a result. Docs: FORGE.md "CI results".

- **Claude Code hooks that keep a seat in protocol.** `athena-mcp hook
  session-start` puts the desk's gist into a session's context (who the token
  is, what it holds, the first three moves), and `athena-mcp hook stop` keeps a
  turn from ending, once, while the token holds a claim or the operator's run
  control is open, naming the call that settles each. Onboarding and token
  minting print the hooks block (`claude_code_settings`) beside the MCP config,
  in REST, the cockpit and the demo. The hooks hold no secret: they read the
  token from the MCP config already on disk. They read one desk, write nothing,
  and never stop a session from starting or ending when Athena cannot be read.

- **An `operator` profile for the operator's own MCP session.** It is the
  conductor's set plus the 31 tools an operator drives a fleet with:
  approvals, run controls, pausing, budgets and onboarding of agents, fleet and
  run-health reads, run history and undo, and bulk changes to issues. It needs an
  admin token, and agent onboarding never prints it. An admin session listed
  every tool (about 120,000 bytes) to get these; `operator` lists 77,875.

- **What needs the operator reaches them (operator specification O4).** Set
  `ATHENA_NOTIFY_URL` to an ntfy topic, or to a Slack-compatible incoming
  webhook with `ATHENA_NOTIFY_FORMAT=slack`, and Athena pushes each approval
  waiting, question for the operator, run control that expired unread and
  lapsed claim once, as a line with a link (`ATHENA_PUBLIC_BASE_URL`). A
  backlog of more than five is one counted message; a failed send is tried
  again on the next pass. `GET /metrics` serves the attention card's counts,
  the parked subsystems and the build in the OpenMetrics format, to a
  Prometheus scraper holding `ATHENA_METRICS_TOKEN` (which reads that route
  and nothing else) or to an administrator's token.

- **The request log names the MCP tool behind each request (operator
  specification O3.3).** `athena-mcp` sends `X-Athena-Tool` on every request
  a tool call makes, and the `athena.request` line carries `tool=<name>`
  after `actor=`, so counting `tool=` values says which tools a fleet calls.
  A request from anything else logs `tool=-`; only a tool name is kept.

- **Writes carry W3C trace context, beside the event (operator specification
  O5).** A write's `traceparent` and `tracestate` are validated (a malformed
  value is dropped with a logged reason, never refused) and stored in a new
  side table, never in `detail`. `GET /events` and `wait_for_events` give a
  traced event its `trace_id`, and `GET /events?trace_id=` reads one trace's
  events. With `ATHENA_TRACE_URL_TEMPLATE` set, the issue, run and lineage
  pages link each traced event into the tracing UI. `athena-mcp` takes
  `TRACEPARENT` and `TRACESTATE` from its environment and sends them on every
  request of the session. A trace is a hint: it never changes who may do what.

- **The operator can resume a claim handoff from the command palette.** The
  palette claimed an issue and yielded it with a handoff but could not resume
  one, so an operator who took over an issue a seat had handed off could not
  acknowledge it in the browser, and their own yield with a handoff was refused
  until it was resumed over the API. The palette now offers "Resume handoff"
  beside yield and complete, to the current leaseholder only and while a handoff
  is open, through the same command the API uses.

- The pilot kit. `docs/plans/PILOT.md` is a one-page plan for two to three
  weeks of real work: what to set up, what to do each day, and how its
  evidence decides what is pruned. `scripts/prune_evidence.py --log` reads
  athena-serve's request log beside the database: every tool called (how
  often, how often refused, by how many accounts), each profile's tools
  nobody called, and whether anything asked for a parked subsystem. The
  dashboard gains a **To check** panel: finished work waiting for your
  check, with what CI said and whether its agent closed it, which only the
  desk (REST and MCP) showed before.

- An operator can send an approval request back ("not yet", with a note) as well as approve or reject it. The requester's next attempt answers 409 `approval_sent_back` with the note once; the attempt after it asks again. A plain rejection stays permanent.

- The desk has `work.sub_issues_done`: open issues the reader created or is assigned whose every sub-issue is done, each a first move ("check it and close it").

- **The project creator can edit a sprint from the sprint list.** The cockpit
  created, started, completed and deleted sprints but could not edit one, so a
  mistyped name, goal or date meant leaving the browser for the API. Each sprint
  row now has an "Edit" form for the project creator, through the same command
  the API uses; an edit that changes nothing records nothing.

- **A standing prune ledger, and the tooling that makes it runnable.** VISION says
  *when a proposed feature doesn't serve the picture, cut it or reshape it*, and
  nothing visible has ever been cut — against a surface of **362 routes, 124 MCP
  tools, 65 tables and ~46,600 lines** that the external review called the project's
  biggest long-term risk. `docs/PRUNE_LEDGER.md` is the first quarterly review, with
  every verdict deliberately **unset**: deciding to cut or park a subsystem is a
  promise to users, not an agent's call.

  The durable half is `scripts/prune_evidence.py`, which produces the ledger's
  evidence column from a real database (read-only, `immutable=1`, safe against a
  live deployment). That column cannot come from the repository: source proves a
  feature *exists*, only a database somebody worked in shows whether anyone reached
  for it.

  Building it surfaced three ways such a report lies, each now closed. Verb names
  were **guessed** in the first draft, and reported zero events for agent
  supervision against a database that plainly exercises it — an argument to cut the
  fleet loop, from a typo; a test now pins every verb against the vocabulary the
  code actually writes, extracted by AST because `verb="lease_renewed" if renewed
  else "claimed"` defeats a regex. **Forge inbound** lands its events as imported
  history by design, and the default query excludes imported rows, so it read as
  never-used however much it was used — now a flagged exception with its own test.
  And **migration-seeded singleton tables** can never read zero, so they were
  dropped from the map: a count with a floor measures nothing.

  The report also refuses to collapse `n/a` into `0`. A pure read surface — the
  graph view, the answerability page, search, export, recovery — writes nothing and
  is invisible to this tooling *by construction*; saying so plainly matters because
  two of the three subsystems the guide names as candidates are in that category,
  and a reviewer skimming a column of zeroes would not stop to notice.

  **The ledger's first finding is about the project, not any subsystem.** F-3.4 asks
  when each subsystem was last used in the dogfood deployment; there is no dogfood
  deployment, and RELEASE_READINESS.md has always said so — *"no production
  deployment has occurred"*. So that column cannot be filled by anyone, and the
  question changes from "what has gone quiet" (nothing has ever spoken) to "what was
  built on demonstrated need rather than a guess". The ledger answers it with the
  evidence that does exist: the two artifacts encoding what Athena's author believes
  the product is — the demo seed and the 25-step field exercise. Not usage evidence,
  but intent evidence, and it discriminates. **Six measurable subsystems are touched
  by neither story** — automation rules, outbound webhooks, attachments, saved
  filters, desk cursors and OIDC login — while forge inbound, one of the guide's
  three pre-named candidates, IS exercised by the field exercise, which is evidence
  in its favour.

- **A container image, built and proved in CI — and not published.** A
  `Dockerfile` (python:3.12-slim, two stages so no build tooling or source tree
  reaches the runtime image, non-root uid 10001, one volume holding the SQLite file
  and the attachment blobs together), a `compose.yaml`, and `docs/DOCKER.md`. CI
  builds it and then checks the things that would make it a liability: that it does
  not run as root, that a fresh volume is still **refused** without an explicit
  `--bootstrap` (an image that quietly migrated an empty volume would undo the gate
  the launcher exists to hold), that its declared `HEALTHCHECK` actually reports
  healthy, that the database lands in the volume owned by the non-root user, and
  that it restarts on an existing database with no bootstrap token.

  What the compose file deliberately does **not** contain is a `ports:` mapping.
  `ATHENA_NETWORK_MODE=local` permits binding loopback and nothing else — there is
  no `public` mode, in a container or out of one — so a published port maps to an
  address the process is not on, and the failure looks like a hang rather than a
  refusal. `docs/DOCKER.md` names the shapes that do reach the app (`docker exec`,
  host networking with a tailnet address, a Tailscale sidecar) and the ones that
  remain unsupported. Publishing the image is a separate decision and stays open.

- **Release mechanics, up to the point a human takes over.** `RELEASING.md` names
  the exact order; `.github/workflows/publish.yml` does the mechanical part. It
  runs only on a pushed `v*` tag or on a manual dispatch that can reach TestPyPI
  and nothing else, and it sits behind a GitHub Environment so approval is the
  owner's. Before anything is built, a guard job refuses a tag that does not name
  the packaged version, a commit that is not an ancestor of `main`, and — the one
  RELEASE_READINESS.md's checklist asks for and nothing previously enforced — a
  commit whose `test`, `audit` and `container` checks are not green. Build and
  publish are one job on purpose: an artifact handoff would mean a second
  third-party action to pin and a window in which the thing published is not
  provably the thing verified. The sdist is built first and the wheel from *that*
  sdist, verified by both the checkout's `verify_wheel.py` and the sdist's own
  copy, so a tampered sdist cannot supply the verifier that blesses it.

  Nothing is tagged and nothing is published. The workflow cannot run at all until
  the `pypi`/`testpypi` environments and PyPI trusted publishers exist, which is
  the correct state for a project that has never released.

- **`docs/DECISIONS_PENDING.md`** — a brief for each of the three open
  `[OPERATOR DECISION]` items (a supported TLS shape, recovery portability vs
  documented Linux-only, publishing the image): what is true today, each option's
  real cost, what it commits Athena to, and a recommendation that is explicitly not
  the decision. Writing them turned up a correction worth having: the guide's
  proposed portable fallback for recovery, `os.link` + unlink, **cannot work** —
  every call site publishes a *directory*, and no mainstream platform lets you
  hardlink one. That moves F-3.3's option (a) from "a day of work" to a design
  change that trades away an atomicity guarantee.

### Added

- **Floor rooms as flavor.** Optional rooms per project (Warehouse,
  Accounting, Sales, Annex, or your own). They group and filter the floor
  only. Claim, lease, and status stay untouched. Unplaced chairs sit in
  The Annex.

- **Sit someone from the floor.** Empty chairs carry an assign form for
  writers. Same command as Admin → Fleet (assignee + delegate + optional
  radio). Floor blocker/occupant lookups are batched — no per-chair
  query storm.

- **The project floor.** A project is a branch office:
  `GET /aegis/projects/{id}/floor` (HTML), `GET /projects/{id}/floor` (REST /
  `get_project_floor`). Every open issue is a chair. Occupied means an
  active lease. `blocked_by` is listed; there is no ready flag. Fun stays
  in the HTML. The JSON stays boring.

- **The Office — one chair per agent.** `GET /office` and MCP `my_office()`
  are Athena's cubicle: at most one active lease, fenced paths, and a
  checkout branch hint (`athena/<key>-<seat>`). The desk includes the same
  packet as `office`. Admin → Fleet shows who is sitting. The office
  reserves nothing and does not create git remotes.

- **Desk packet names the seat and the work rules.** `my_desk()` identity
  carries `seat_slug` when the account is a declared fleet seat (same slug as
  Buzz / systemd / drift-check). `work.protocol` states claim-one-issue, do
  not touch other fenced files, and complete-does-not-close. Work-context
  repeats both so an agent does not need a second document.

- **Admin → Fleet assign.** One form on `/admin/fleet` sets assignee, delegates
  the agent, and optionally radios command-deck with `ATHENA_ASSIGN` (new
  assignment, not a steer). Radio needs `ATHENA_BUZZ_CLI`,
  `ATHENA_BUZZ_KEY_FILE`, and `ATHENA_BUZZ_RELAY_URL`. A radio miss does not
  undo the desk assignment.

- **Admin → Fleet roster.** A read-only page (`/admin/fleet`, JSON twin
  `/admin/fleet.json`) lists the declared mickey seats (operator + ACP units),
  this host's `systemctl --user` verdict, and whether each seat has an Athena
  account or a worker heartbeat. It never says alive or killed. Undeclared
  Athena agents show up as drift.

### Changed

- **The desk and the work-context packet stop repeating their explanations
  (AD2, D29).** Over MCP, `my_desk` and `get_issue_work_context` (full and
  brief) now answer lean by default: without each lane's `meaning`, the work
  protocol (it was there twice), the office's and the packet's `semantics`
  (with `readiness`), the packet's `protocol` and the fixed half of its
  `how_to_claim`, and without any key whose value is null. A lean answer names
  its own schema: `athena.agent_desk.v3` for the desk and
  `athena.issue_work_context.v2` for the packet; nothing else differs, and a key
  absent from it is null. At the demo seed the desk an agent reads first drops
  from 7,485 to 3,254 bytes and the work context of the issue it holds from
  7,155 to 4,733. The texts are served once, by schema and key path, in the new
  answer glossary: the MCP resource `athena://answers/glossary`, `GET
  /agent/glossary` (any token) and docs/ANSWER_GLOSSARY.md, generated from the
  constants the answers use. `explain=true` on either tool returns the full
  answer exactly as before. REST is unchanged by default: `GET /desk` and
  `GET /issues/{ref}/work-context` answer the full shape unless you send
  `?lean=true`, which returns the lean one with the same `ETag`. An MCP client
  that read a null-valued key by indexing it (`row["read_at"]`) must now treat
  a missing key as null, or pass `explain=true`.

- **An MCP session reads a third less before its first call.** The tool listing
  drops pydantic's `title` keys from every input schema and the source
  indentation from every description, and descriptions keep what decides a
  call: what it does, its refusals and the next step. Protocol detail they
  repeated stays in the server instructions and the recipes they name. A
  `seat` listing is 33,873 bytes (was 50,540), `seat+knowledge` 43,077 (was
  62,758) and `conductor` 46,108 (was 67,165), and a test holds each under the
  specification's target. No tool's name, arguments, required set, scope,
  profile or behaviour changed.

- An approval decision now accepts `approved` and `rejected`, the states it produces, as well as `approve` and `reject` (AD13): an operator who sends back the state they read is not refused for the tense. Any other value is still refused.

- **Argument shapes an agent can read, and refusals that show them (AD9, D31).** `complete_claim`'s `results` and `evidence` and `yield_claim`'s `evidence` publish typed item schemas on MCP and in the OpenAPI document. An `invalid_arguments` refusal lists each bad argument by path under `violations`, shows an example of its shape under `examples` and names the same tool in `next`. Completion evidence gains the kind `command` (`{kind, command, outcome, scope}`, credential-scanned), and `yield_claim` evidence takes these objects beside plain strings, stored as one line each. The MCP listing writes a nullable plain type as `type: [X, "null"]`.

- **The MCP desk previews notifications one row per issue (AD12, D34).** `GET /desk?group=issue` folds `signals.notifications` by target, as `GET /notifications/grouped` does, each group with the `unread_ids` that acknowledge it; `my_desk` asks for it by default (`explain=true` returns the rows). REST keeps rows unless asked.

- **The work context knows its reader holds the lease, and a handoff brings
  its answer.** The packet (full and brief) of an issue you hold carries
  `your_lease` with its generation, so renewing, completing or yielding needs no
  lease read. An open claim handoff, wherever it is returned, carries `replies`:
  the newest comments posted since the yield by anyone but the account that
  yielded, so the answer to the blocking question comes back with it. In the
  agent's-day test the seat's day went from 22 calls to 19.

- **The MCP surface carries the agent-day additions (AD10-AD13).** `complete_claim` takes `close_status`; `list_notifications` answers one row per target by default (`group="none"` for rows), each with the `unread_ids` that `mark_notification_read(ids=...)` takes; `begin_run` joins the seat profiles so a seat can continue the run `my_desk` names under `identity.last_run`; `list_spaces` joins `seat+knowledge`; `list_projects` and the new `list_fleet_seats` join `conductor`. Listed input schemas also drop `"default": null`, which an omitted optional argument already means, so every profile stays under its listing target.

- **A conductor hears once that an outcome's slices are done.** When the last
  open child of an issue closes, its creator and assignee get one
  `children_done` notification on the parent; it closes nothing. Consuming an
  approval stays in the trail but no longer notifies anyone: the act it gated
  notifies as before.

- **The gate has an inner loop, and its floors ratchet.**
  `scripts/gate.sh --profile changed` runs the static stages, the type check
  and the tests a diff can affect, with a receipt marked PARTIAL; `--json`
  writes any receipt as JSON. The coverage floors rise to 93.86% line, 85.31%
  branch and 91.90% combined, and the check now fails when a measurement is
  more than half a point above its floor. `commit` is a required keyword on
  `activity.record` and the other writers. `scripts/bootstrap.sh` prepares a
  fresh checkout, and a committed `.claude/` hook runs it in a Claude Code
  cloud session.

- **MCP tools answer one JSON object, within a size budget.** A list tool
  returns `{items, count, truncated, next}` instead of one block per row, and
  list and search rows no longer carry bodies. Every tool in the `seat`,
  `seat+knowledge` and `conductor` profiles answers within 16,000 characters
  (`get_issue_work_context` 32,000); a cut answer says so and names the call
  that reads the rest. Every tool carries read-only, destructive and idempotent
  hints and an output schema.

- **MCP configs name a profile, and `athena-mcp` refuses a rejected token.**
  The config printed by `athena-demo`, `POST /users/onboard_agent` and the
  cockpit onboarding page now sets `ATHENA_MCP_PROFILE` (`seat`, or
  `seat+knowledge` for a token with `docs:write`) and the absolute path of
  `athena-mcp`. An unset profile still means `full`. `athena-mcp` exits with a
  message when Athena answers its token with 401 or 403; it still starts when
  Athena cannot be reached.

- **Agent packets speak one dialect of time, lanes and paging (A13).** Every
  timestamp in the desk (and `/office`, `/desk/ready`, `/desk/since`), the work
  context, the lease and claim answers, the event feed, the notification,
  run-control and delegation inboxes, and the conductor's project brief, floor,
  review queue, issue history and attention ranking is RFC 3339 UTC to the second
  (`2026-11-21T18:19:13Z`); one desk read used to carry three shapes. Each
  `<x>expires_at` has `<x>expires_in_seconds` beside it, counted from the packet's
  own clock read (the same read that decides `active`), and `/openapi-agent.json`
  declares those timestamps `format: date-time`. The desk's `asks.review_requests`
  is present and empty when nothing is asked, like every other lane. Paging styles
  are frozen by a test: existing lists keep theirs, and a new one pages with
  `cursor` in, `next_cursor` and `has_more` out (D2); the eligible-accounts read
  added in this release is the first to use it. Storage, issue ETags and cursors
  are unchanged; the issue, comment, page, label, project and search reads keep
  their own shapes, and the browser its own display. A work-context ETag held
  across the upgrade no longer matches, because the tag covers the packet as it is
  sent; read the context again once. A client that compared a packet timestamp as
  a string against a stored one must compare instants; `since` on the admin
  security reads accepts the packet shape.

- **Every refusal carries a machine `code`.** Each 4xx and 5xx JSON body now
  has a top-level `code` from one registry beside its unchanged status and
  `detail`, including the framework's own 404, 405 and 422, and an unhandled
  exception answers a JSON 500. Over MCP a refused call is one JSON object with
  `isError` true, and some codes name the `next` call that resolves them. The
  codes are listed in `docs/AGENT_API.md`.

- **Unknown input is refused instead of ignored.** A request body with a field
  the route does not declare is a 422 on every route an MCP write tool calls
  and on `POST /tokens` (a token request naming another user used to mint a
  token for the caller). `GET /search?kind=`, `GET /issues?priority=` and
  `GET /dispatches?state=` answer 422 for a value outside the set instead of an
  empty list. A bad completion report returns every problem at once, by field
  path, and a wrong status names the valid ones.

- **The documentation index, the settings tables and the command-migration
  debtor list are generated or asserted, not kept by hand.** `docs/INDEX.md` now
  reaches every document under `docs/` (it had dropped five and the decision
  records), and a test fails on the next one it misses or on a link that does not
  resolve. Every `ATHENA_*` variable the code reads is declared once, in
  `athena.config.SETTINGS`, with its default, description and whether it is a
  secret; a static test fails on a read the registry does not declare, and the
  tables in `docs/OPERATIONS.md` are generated from it (they had omitted 21 of 56
  variables, among them dispatch, the Buzz radio, the worker registry and the MCP
  client's own). `docs/COMMAND_MIGRATION.md` gains generated tables of commands
  that still take a bare actor id and of writes outside a command; its "None
  known" rows for sprints and API tokens were wrong and are corrected. No setting
  changed its default, parsing or error text.

- **The cockpit says what an approval is about, reads a completion report
  everywhere, and offers undo on the issue page.** An approval row in the
  "Waiting on you" queue now names the issue's key and title and, for a
  close, the completion the ask rests on: its verdict, who reported it and
  when, the requester's own completion recorded before the ask when there is
  one. A completion recorded after the ask is shown beside it, never in its
  place. All of it is read as far as the viewer could already read it.

  A completion report renders through one partial on the issue page, the
  activity feed and its runs and lineage views, the dashboard, the agents page,
  the inbox, the work-context page and the issue history, instead of raw JSON.
  It is escaped text: long values wrap, fields the partial does not know are
  shown, and an imported completion is shown as its text, never as a native
  report.

  The issue page's History offers Undo for its newest two-way event not yet
  undone, when the viewer could make its inverse now: the effect is still in
  force, the viewer may write the issue, and, when the inverse would close the
  issue, the viewer's approval gate would let the close through. When that
  event cannot be undone the page offers nothing: it never moves down to an
  older event, which is still undone from the activity page. It posts the
  activity page's own form and returns to the issue. When the inverse still needs
  approval, the click asks for it and says so in the page. A durable action
  budget and a project's blocked-close policy are not predicted: the click
  answers for those.

- **An issue's assignment, creator or contributors changing fences that issue's
  idempotency receipts only, five narrowings that moved no counter now fence,
  and a fenced key is refused only until its receipt would have expired (F6,
  decision D17).** One workspace-wide authorization revision used to move on any
  change to any issue's assignee, project or creator, so every stored receipt
  answered 409 `idempotency_authorization_changed` after one unrelated
  assignment, and its marker was kept forever (PERF-1). Migration 0090 makes an
  issue's assignee or creator changing, or one of its contributors removed (a
  `DELETE /contributors` or a decline), fence the receipts of keyed writes whose
  path names that issue (a reviewed list in `core/idempotency.py`, which also
  holds the argument: nothing that decides visibility reads them, and only that
  issue's own write gates do), plus every receipt that cannot be scoped (bulk,
  claim-next, every route outside `/issues`); a create is fenced by none of
  these. Role, token, membership, visibility, pause and placement changes still
  fence every receipt, and so now do an account's `is_agent` flag, a project's
  blocked-close policy, an approval gate added or removed, and an action budget
  set or its limit changed, none of which moved a counter before. A keyed
  decline, like a keyed assignment, answers once and then refuses. Spending a
  budget moves nothing: a replay is not metered. The original counter still
  moves on every act, so a process running older code fails closed. A fenced
  marker now expires with its receipt, after which the key runs again as a key
  never seen; markers fenced before 0090 keep no expiry. The refusal carries
  `issue_id` and names `get_issue_work_context` as its `next`. On the same
  scripted fleet run the fenced share fell from 80% to 40%. The migration
  rebuilds the receipt table: at 200,000 receipts it takes about 1.4 s holding
  the write lock and doubles the file and the WAL; above about 700,000 receipts
  it passes the 5-second busy timeout, so migrate with the service stopped.
  `tests/test_idempotency_issue_fence.py` checks the fence over 3,000 generated
  histories and fails on fourteen deliberately too-narrow fences.

  Decision D17 (accepted, reversible by the owner): an issue's assignment or
  creator changing may fence only that issue's receipts, and a fenced marker may
  expire, if the build shows a replay never returns what its caller could no
  longer obtain; otherwise only the expiry. This change builds both, within the
  acts its documents list.

- **One call acknowledges many notifications, and a lease renewal no longer
  notifies anyone.** `POST /notifications/read_all` takes an optional body:
  `{"ids": [...]}` acknowledges those of yours and lists any other id (another
  account's, missing, or hidden from you now) under `not_found`, alike and
  unchanged; `{"through_id": N}` acknowledges your unread notifications up to
  and including `N` and nothing newer. With no body it still acknowledges
  everything. The `mark_notification_read` tool takes exactly one of
  `notification_id`, `ids` or `through_id`; no tool was added (D18). A
  `lease_renewed` event stays in the trail and the event feed but creates no
  notification. In the fleet trial the 39 single acknowledgements became 4
  calls and one outcome takes 90 calls, where it took 142.

- **A refusal carries its facts as fields, and every registered `next` makes
  progress or waits for its change (F11).** `claim_held` carries `holder`,
  `expires_at` and `events_after` (filled for a caller who could read that
  lease), a holder's `lease_generation_required` its `generation` at every site,
  `rate_limited` a `rate_limit` object, `payload_too_large` its `limit_bytes`, a
  capacity refusal its `limit`, and `approval_required` and `fence_overlap` an
  `events_after` cursor. `claim_held`, `fence_overlap` and `approval_required`
  now name a `wait_for_events` from that cursor, which parks until the holder or
  the operator acts. `scope_denied`, `lease_generation_required` and
  `blocked_issue_close_policy` name no `next`: their old one only restated the
  refusal. `tests/test_refusal_next.py` builds the state behind every code with a
  `next`, follows it as the refused agent and requires progress, or a wait that
  parks, answers once the test changes the state, and lets the call succeed.

- **Stopping an agent names its leases and may release them (C8).** Pausing an
  account, revoking its tokens, offboarding it and removing it now answer with
  its `active_leases` (issue, generation, expiry, whether released), over REST
  and through `pause_agent`, `revoke_agent_tokens` and `offboard_agent`. With
  the explicit `release_leases` option the same act releases each one, recorded
  per lease as `lease_released` naming the holder; without it nothing is
  released. An admin also settles another account's expired lease with
  `complete_claim` and its generation, without claiming it first: the lapse is
  recorded once, then the release.

- **The two command-migration debts can only go down, and the sprint commands
  paid theirs (G1).** `docs/COMMAND_MIGRATION.md`'s generated counts — commands
  that take a bare actor id, and writes that sit outside a command — each have a
  ceiling in `[tool.athena.command_debts]` of `pyproject.toml`, beside the
  coverage floors. A new `command-debts` stage in every gate profile and in CI
  (`scripts/generate_command_debtors.py --check`) fails when a count rises above
  its ceiling, naming the new debtor (the generator will not rewrite the table
  to absorb it), and when a count falls below it, with "lower the ceiling to N",
  so paid debt cannot grow back.

  The five sprint commands (create, edit, start, complete, delete) now take the
  resolved actor and check project visibility and creator-only management
  inside their own write transaction, so a caller reaching one directly is
  refused rather than trusted. REST and the cockpit keep their gate in front
  and answer exactly as before. The bare-actor count fell from 42 to 37 and its
  ceiling with it; no route, tool, setting or migration changed.

- **Every write takes `commit` or goes through `db.transaction`, and the
  transaction check fails on any new one that does not (G2).** Twenty-two
  writers ended in their own `conn.commit()` whatever their caller was doing,
  and four opened `BEGIN IMMEDIATE` by hand (`start_sprint`, `update_page`,
  `move`, `delete_page`), as did the import replay. Each now writes through
  `db.transaction`, with `immediate=True` where the hand-opened transaction
  serialized a check and its write, so it commits on its own as before and is a
  savepoint inside a caller's transaction instead of committing that
  transaction's first half. Rows, audit events and answers are unchanged.
  `scripts/check_transaction_commits.py` now also fails, outside `core/db.py`,
  on a commit no `commit` parameter governs and on `execute("BEGIN ...")`,
  `SAVEPOINT`, `RELEASE`, `ROLLBACK` or `COMMIT` written by hand. Two functions
  are allowed to manage their own transaction, each with its reason in the
  script: the activity recorder, which hands an open writer reservation back to
  its command, and the export's read snapshot, which always rolls back. A stale
  entry fails.

- **Imported comments and pages no longer name the local account the import
  matched as their author (G3).** Migration 0094 adds `imported_at` to
  `comments`, `page_comments`, `pages` and `page_versions`; an import stamps it,
  and every read that names a comment's or a page's author (the comment lists,
  the work context, page reads and lists, page versions, search hits and the
  desk's notebook) answers `authored_by: null` for that text, as imported events
  have since 0041. A native edit makes the text its editor's own and clears the
  mark; a page version keeps the mark of the text it snapshots. Rows imported
  before 0094 are not marked: no record says which they were.

- **The agent OpenAPI document names each operation's token scope, declares
  404 and 428 where the route answers them, and is built at start (G5).**
  `/openapi-agent.json` gives the scope as the bearer requirement's role list
  (`[{"bearerAuth": ["issue:write"]}]`; any one write scope, one requirement
  each), read from the scoped identity dependencies and from a scope check every
  request meets; a scoped operation's 403 names `scope_denied` and the scope.
  404 and 428 are declared where the route's code refuses with them, no longer
  only under `default`. `athena-serve` builds the document in a thread as soon
  as its listener is bound, so the first agent to ask no longer waits about two
  seconds for it; a request during the build waits for it, and any other server
  builds it on the first request as before. Each function's syntax tree is read
  once for every question the build asks of it.

- **Athena reads the time from one clock, and the lease tests move it instead of
  rewriting a lease's expiry (G6).** `src/athena/core/clock.py` is that clock:
  the lease reads, a claim's and a renewal's expiry and the `lease_lapsed`
  observer (C4) all read it, and the lease SQL binds it instead of SQLite's
  `datetime('now')`; `utc_now()` and the packet clock read it too. In a running
  app it is the system clock and nothing can replace it, so no answer, row or
  event changes. Tests take the `clock` fixture, which holds it still and moves it
  by hand (and makes SQLite's `datetime('now')` follow it, for the lease
  triggers), and `support.lapse_lease(clock, ...)` lapses a lease by moving the
  clock past its expiry. A test that leaves the clock replaced fails.

- **The changed profile finds the tests that reach code through the app from
  recorded coverage, not from a hand-kept list of file names (G7).**
  `scripts/test_map.json` maps each source file under `src/athena` to the test
  files that ran it, less those the import graph already selects;
  `scripts/generate_test_map.py` writes it from per-test coverage contexts, and
  `scripts/select_tests.py` reads it in place of its fifteen hand entries for
  Python modules (four remain, for templates, static assets, field-guide pages
  and documents, which coverage does not measure). A route used as setup by a test named for
  something else is now selected. A file most recorded tests run (the
  middleware, the request log) is left out of the map and a change to it runs
  the full suite; a module the map has not recorded yet does too. A new weekly
  `Test map` workflow records the whole suite with contexts and fails, printing
  the diff and uploading the new map, when the committed one is stale; it has
  read-only permissions and never commits. Regenerate locally with
  `.venv/bin/python scripts/generate_test_map.py --record`. The committed map
  was recorded from part of the suite and the first scheduled run replaces it.
  No route, tool, setting or migration changed.

- **The project brief and a search for a common word no longer read the whole
  history (H5).** `GET /projects/{id}/brief` found each issue's latest
  completion by grouping every issue event in the workspace; it now asks each
  of the project's issues for its own newest visible completion, one index seek
  each, and answers the same. On the seeded workspaces the brief takes about a
  third of the SQLite work it took (2.1 million virtual-machine steps to 0.63
  million at 10,000 issues, 10.6 million to 3.1 million at 50,000); it still
  reads every issue of its project, so it still grows with the project.
  Full-text search (`GET /search`, `GET /issues/search`, plain words in
  `GET /search/workspace` and `/find`) scored every entry containing the word
  and listed every visible and archived issue and comment on each call; it now
  ranks the newest 1,000 matching entries the caller may see
  (`search.RANK_WINDOW`) and checks each hit's own row. A word in fewer entries
  ranks exactly as before; for a commoner word the best hits come from its
  newest 1,000 entries, and paging stops there. A search for a word in every
  issue took 67,000, 659,000 and 3.3 million steps at 1,000, 10,000 and 50,000
  issues; it now takes about 78,000 at each. The idle sort (`sort:idle-desc`)
  is unchanged and still reads every matching issue; `docs/PERFORMANCE.md` says
  what bounding it would take.

- **The idle sort reads a stored key through an index (H5).** `sort:idle-desc`
  computed each matching issue's last work time from its trail and sorted them
  all before taking a page: 8.0 M SQLite steps at 50,000 issues. Migration 0096
  stores the last work time (`issues.last_work_at`) and the open/closed verdict
  (`issues.status_closed`) on each issue, keeps both with triggers in the same
  statement as the event or status change that moves them, backfills them from
  the trail, and indexes them. A page of `sort:idle-desc`, with or without
  `is:open`, `is:closed` or `idle:`, now takes about 4,700 steps at 1,000,
  10,000 and 50,000 issues alike. The definition of idle and of closed is
  unchanged, and every idle sort and filter answers the same issues in the same
  order; a property test replays random histories against the old computation.
  An issue read does not carry the two columns.

- **The issue list, a space's page list and an issue's comment list page with
  a cursor, and one comment can be read whole.** `GET /issues`,
  `GET /spaces/{id}/pages` and `GET /issues/{id}/comments` now answer
  `{issues|pages|comments, next_cursor, has_more}` (decision D2) instead of a bare
  list: at most `limit` rows a call (issues 50 by default and 100 at most, pages
  100 and 200, comments 50 and 200). While `has_more` is true, send `next_cursor`
  back as `cursor`; a row added between two calls never repeats or hides another.
  The page list's rows no longer carry the body (`GET /pages/{id}` does), so 300
  pages of 2,100 characters list in 3 calls of about 23 kB where one call sent
  702 kB. The comment list was unbounded. `GET /issues` no longer takes `offset`:
  a caller still sending it is refused with 422 rather than served the first page.
  `GET /issues/{issue_id}/comments/{comment_id}` and the MCP tool
  `get_issue_comment` (in `seat`, so in every seat profile: 28, 39 and 41 tools)
  read one comment whole; a comment on an issue the caller cannot see is 404. The
  MCP tools `list_pages`, `list_issue_comments`, `search_work` and `list_issues`
  take `cursor` where they took `offset` and continue with the server's cursor,
  so listing 300 pages through `list_pages` fetches each page once (6 calls,
  70 kB from REST) where it fetched the whole list again for every call (5
  calls, 3.5 MB). A comment row cut by `max_chars` names `get_issue_comment` to read on.

- **A completion that leaves the issue open says who looks at it next.**
  `complete_claim` without `close_status` answers with `to_check_by`, the
  accounts whose desk names the issue now, and its `next.hint` says so; an
  empty list means nobody else answers for it. A ready issue you completed
  and another account answered carries `back_to_you` (`{by, at, how}`).

- **Asking a question takes the question.** `yield_claim` with reason
  `needs_input` needs only `blocking_question`; attempted work and resume
  instructions are required only to hand work back, and evidence is optional.
  `generation` is optional on `yield_claim`, `resume_claim_handoff` and
  `complete_claim` (it is the lease the caller holds), and
  `resume_claim_handoff` with no `handoff_token` resumes the issue's open
  handoff. A call that sends them is unchanged. The work context of an issue
  its reader may claim says `claim_issue with issue_etag`, where it sent the
  reader to `get_issue_lease` first.

- **An MCP wait goes on from where the session is.** `wait_for_events` with
  no `after` continues from the session's last answer to the same filters,
  and a wait (`wait` above 0) whose `after` is behind that place goes on from
  it too, saying so with `continued_from`. A loop that sends the same cursor
  again now parks until something new lands; it used to be answered at once
  with events it had been given (41 of 68 waits in the habit study). To read
  again on purpose send `after` with `wait=0`: the answer's `repeated` counts
  what the session already had. REST `GET /events` is unchanged.

- **The habit specification is accepted by running its study again.** Ten
  fresh-agent sessions built the same program on the same design
  (`docs/plans/reports/habit-acceptance-2026-11-30.md`): refused calls fell from
  11.5% to 5% (from 23% to 5% on the small model), no wait re-read events it had
  been given (41 of 68 did), and no call was refused for the way it named an
  issue (12 were). The specification's scorecard records each measure,
  including the one this run did not show (the project's rules were in the
  packet, too far down to be read) and five follow-ups the run found.

- **`complete_claim` takes evidence strings, as `yield_claim` does.** A string
  is kept as a new evidence kind, `{kind: "note", note}`: the line in the
  reporter's words, with no scope, shown on the issue page as a note. A
  `command` object is still what to send for something that ran.

- **`list_comments` and `add_comment` answer as `list_issue_comments` and
  `comment_on_issue`**, the only tools they ever mean, where the session
  carries them; neither name is listed. Agents guessed `list_comments` ten
  times over two runs.

- **The lean desk leaves out a lane with nothing in it.** `my_desk` (and
  `GET /desk?lean=true`) no longer carries the bounds of each empty lane
  under `asks` and `work`: a lane absent from the lean desk is empty, as a
  key absent from it is null. A new seat's idle desk goes from 1,558 bytes to
  643. A script that indexes a lane of the lean desk must read an absent lane
  as empty. The full desk (`explain=true`, `GET /desk`) carries every lane,
  as before.

- **An MCP tool takes an issue by its number or its key.** `issue_id` accepts
  `12`, `"12"` or `"ATH-12"` on every tool that has it, where only `get_issue`
  and `get_issue_work_context` took a key (as `ref`). An issue named `issue`,
  `key` or `ref` is taken as `issue_id` on a tool with no argument of that
  name. `ref` leaves those two tools' listings and still answers. A key is
  read as the caller, so an issue the caller cannot see reads as missing. In
  the habit study (`docs/plans/reports/habit-study-2026-11-29.md`) twelve of
  28 refusals were for the name of this one argument.

- **The hand-over and finish tools say what each one does.** `delegate_issue`
  says the issue is then on the agent's desk with no assign needed, and that
  what it finishes comes back to the delegator to check; `assign_issue` says
  it gives the issue to the account that answers for it. `complete_claim`
  leads with its two endings: with `close_status` the issue is closed too;
  without, it is not, and stays open for whoever answers for it
  (`to_check_by`). In the habit study a conductor assigned and delegated every
  slice "to be sure", and four agents read twice that a completion does not
  close.

- **Beside an issue, `_etag` in an MCP answer is the issue's.**
  `get_issue_work_context` no longer answers with the packet's own `_etag`,
  which no tool takes and which an agent passed to `claim_issue` (412). With
  `explain=true` the packet carries it as `work_context_etag`. Use
  `issue_etag`, as before. REST is unchanged.

- **The project's rules come right after the issue in a work context.** The
  `project` block is the third key, after `issue` and `issue_etag`. It came
  last, at character 5,103 of 6,746, and the seat it was for skipped it.

- **`unlink_issues` is in every tool set that has `link_issues`**
  (seat+knowledge and conductor). A conductor that could block an issue and
  not unblock it filed two new issues in place of removing one link.

- **One agent, one section, and an action returns to it (U10).** On the
  agents page each agent is a disclosure with its own address
  (`#agent-<id>`), shut until opened, so the page lists agents instead of
  showing every agent's whole detail. An action made on an agent returns to
  that agent's section, opens it, and says there what happened and to whom
  ("Paused Sol: ..."); a worker asked to stop is named with its agent.

- **A long board column pages (U13).** A column shows its first twenty cards
  and keeps the rest behind "Show N more", so the board no longer grows by a
  card's height for every issue. Every card is still in the page: the
  column's count is its whole count, and a drag or the keyboard move works
  on a card behind the disclosure.

- **A budget exhausted mid-task says what to do and tells who answers for the
  work, once per window (F13).** The 429 `agent_budget_exhausted` now carries
  `held_leases` (the issue and generation of each lease the refused account
  holds) and `retry_after_seconds`, and its `next` is `yield_claim` with reason
  `capacity`: a yield is not metered, so the seat can hand the work back to
  the ready lane where it could only wait out the window holding it. The
  first refusal of a budget window records one `holder_budget_exhausted` event
  on each held issue and tells the issue's assignee and the account that
  delegated it, when they can see the issue; the holder is not told again.
  The exhaustion itself is recorded once per account and window where it was
  recorded for every refused request, so the operator's attention list has
  one row for it, saying how much was spent, how many leases the account
  holds and the first request refused. Nothing is released automatically.

- **Boards and the issue list say who holds the live claim (U2).** A board
  card names the holder of its live lease beside the assignee, and its lane
  follows whoever is working it: an unassigned issue an agent has claimed is
  under "Agent work", where it sat under "Unassigned". `?group=claim` (the
  "Lanes" select) gives one lane per claim holder. The issue list gains a
  Claim column.

- **Every JSON write body an agent can send now refuses a field it does not
  declare.** Twenty-five bodies in `/openapi-agent.json` still dropped an unknown
  field and went ahead without it, so `POST /projects` sent with
  `"visibility": "private"` answered 201 with a public project. They now answer
  422 `validation_error` naming the field, as the other bodies already did:
  project and space create and edit, visibility, members and statuses, saved
  filters, users (create, role, agent flag, password), webhooks, event sources,
  page comments, page moves, pages from templates and an issue's project.
  `POST /projects` now accepts `visibility` (`public` or `private`; omitted, the
  deployment default) and applies it inside the create, so a project asked for
  as private is never public and its narrowing is on the trail. `POST /spaces`
  does not: `visibility` there is refused; set it with
  `PUT /spaces/{id}/visibility`. A client that sent extra fields to these
  routes must drop them. A test walks the whole agent document and fails on a
  body that accepts unknown fields.

- **Declared fleet seats are data, managed from the cockpit and over REST
  (U4).** The Fleet roster and "Assign to a seat" knew only the eight seats
  written into `core/fleet_roster.py`, so a new instance opened on a "Roster
  drift" alert about seats it never had and listed every agent onboarded
  through the cockpit as drift. Seats now live in the `fleet_seats` table
  (migration 0093, decision D27): an instance that already had users keeps its
  eight, and a new one starts with none and shows no drift alert. An admin
  declares, edits and removes a seat on `/admin/fleet` (including a "Declare a
  seat" form on each agent row no seat declares) or over `GET/POST /fleet/seats`
  and `PATCH/DELETE /fleet/seats/{slug}`, each recorded on the trail and
  accepting an `Idempotency-Key`. A taken slug or email is refused `409
  conflict`. `seat_slug` in the desk, office and work-context packets is read
  from the table. There is no MCP tool for seats.

- **The desk no longer reads the whole trail to find the newest event.**
  `GET /desk` (and the cursor check of `POST /desk/cursor`) asked for the
  newest event a seat can see as one maximum over the four-way visibility
  gate, which read every event; `GET /desk/since` with no cursor sorted every
  visible event to take the oldest 500. Both now ask each visibility arm
  separately through the (kind, id) index, named in the statement so a
  database someone has run ANALYZE on is planned the same way, and return the
  same answers for every kind of caller. One condition remains: a caller whose
  newest events of a kind are all hidden still walks past them, as before.

- **A HOLD or BLOCKED report asks its author for the rule that would have
  prevented it (W4).** The `complete_claim` answer's `next` for a report of
  `HOLD` or `BLOCKED` names the call that records a learning,
  `record_run_learning(issue_id, summary)`.
  Any other completion is answered as before. The conductor recipe asks for
  one rule per HOLD. Nothing is recorded or promoted by reporting.

- **The inbox groups its rows by what they are about, in words (U8).** Rows
  sit under the issue or page they concern, headed by its key and title with
  an unread count; each says its verb in words ("completed a claim on this
  issue") where it showed the raw verb and a target number; and the page
  filters by kind (asked of you, completions, comments, claims, changes)
  with a count of each. A lease event's generation hash is no longer in the
  row.

- **An issue edit keeps the title and body it replaced, undo restores them, and a
  bearer-token edit of either needs `If-Match` (F10, D20).** This is a
  behaviour change that can refuse a caller that works today: a bearer-token
  `PATCH /issues/{id}` (MCP `update_issue`) or `POST /issues/{id}/link-mention`
  that sends a `title` or `body` without `If-Match` is now refused 428
  `precondition_required`, whose `next` names `get_issue`; with a stale tag it
  is refused 412 `precondition_failed`, as before, and `*` or a list of tags is
  refused 400 `invalid_if_match`. Read the issue and send its current ETag. The
  browser's edit form, the trusted actor header and automation rules are
  unaffected, and a bearer caller changing only status, priority, assignee,
  project, sprint or labels needs no tag. Every edit that
  changes the text stores the text it replaced in the new `issue_prior_texts`
  table, in the edit's transaction and keyed to its `issue_edited` event (an
  edit that changes nothing stores nothing; nothing is ever removed, so each
  edit grows the database by the replaced text plus a 64-character digest per
  changed field). The issue history (`GET /issues/{id}/history`,
  `get_issue_history`) lists each edit as an `edit` item with who, when and
  which fields, and a pointer to the new read `GET
  /issues/{id}/prior-texts/{event_id}` (MCP `get_issue_prior_text`, conductor
  profile), which returns the old text exactly to a caller who can see the
  issue; a hidden issue reads as missing. No other answer carries the old text.
  `issue_edited` is now undoable: undo restores the old text byte for byte,
  is itself undoable, and refuses with `undo_no_effect` once a later edit has
  replaced that text. `update_issue` and `link_mention` are no longer marked
  destructive. Imported issues and imported history carry no prior text, and
  an export carries only an issue's current text. An edit needs a fresh tag,
  not a lease: a seat whose lease lapsed can still edit after reading the issue.

- **The navigation badge and the issue page refresh themselves (U12).** The
  "needs you" badge and the unread count beside it re-ask the server every
  `ATHENA_LIVE_REFRESH_SECONDS` on every page, not only on the dashboard, so a
  question or an approval that starts waiting while the operator reads an
  issue or a Mentor page shows without a reload. An issue page's supervision
  block (who holds the work, under which run, when it last moved, and the
  admin's release control) refreshes the same way and says when it was read.
  Both pass the gate their page applies; a reader with no session polls
  nothing, and a signed-out or paused tab stops polling. Every signed-in tab
  now polls its badge, so the setting's load bound counts tabs, not admins.

- **The knowledge profile opens a notebook (G8).** The `seat+knowledge` MCP
  profile now carries `open_my_notebook` (40 tools, was 39): a seat that can
  edit pages can open its own notebook, which only the `full` profile could
  do before. A notebook longer than the response budget is cut in the tool's
  answer, and the answer names the `get_page` call that reads on.

- **The operations runbook says how to run its commands, restore onto a new
  host and upgrade (H19).** `docs/OPERATIONS.md` gains "Running the
  Commands" (where the console scripts live and what each is for), "Restore
  onto a new host or path" and "Upgrade". `docs/RELEASE_READINESS.md` no
  longer states a migration count as the present one.

- **A bearer read no longer takes the writer lock, and a lock timeout is not
  a 500 (H7).** A token's `last_used_at` is stamped at most once a minute; a
  due stamp waits a quarter of a second for a busy writer and is then skipped,
  so authenticating never fails or stalls on a bookkeeping write. A statement
  that waits five seconds for the write lock answers `503 busy` with
  `Retry-After`, where it was an unhandled error; nothing it would have
  written was applied.

- **Issue lists, searches and bulk rows say what an agent needs (G10).**
  `GET /issues`, `GET /issues/{ref}`, `GET /issues/{id}/children`,
  `GET /issues/search` and `GET /search` carry `authored_by` on each row or
  hit: who wrote the current text (for a comment hit, the comment's author),
  `null` when Athena does not know. Write answers do not carry it, so an
  issue's ETag is unchanged. A row of `POST /issues/bulk` refused for a status
  the project does not offer lists `valid_statuses`, as the single write does. The author lookup
  is batched: one query for a page of issues, not three per issue.

- **The ready rule reads open work only, and the desk asks it once.** The rule
  behind the desk's ready lane, `GET /desk/ready`, `POST /issues/claim-next` and
  the `is:ready` query atom read every issue that was not archived, closed ones
  included, and pickup did so holding the writer lock; the desk asked it four
  times per read. It now starts from the issues that may be open, decided per
  project, and the desk takes its ready lane and its not-offered list from one
  evaluation. Which issues are ready, and in what order, is unchanged. Two
  conditions remain: an issue closed under a project's own closed status (such
  as `shipped`) is still read once, by its index entry, because the same name
  is open where its project does not list it; and a project that makes a closed
  name open has its issues under that name read, as they are open there. The
  not-offered list now refuses a limit below 1, as the ready lane always has.

- **A held lease renews on its generation alone, and a heartbeat reports on
  the session's run.** The holder's renewal with its current generation no
  longer needs `If-Match` (an `If-Match` it sends is still checked); a first
  claim still answers 428 without one, a stale or wrong generation and any
  account but the holder are refused as before, and a renewal that sends
  `paths` or `coordination_root` still needs the issue ETag. The 428 that names
  the generation says so. A claim's and a renewal's answer now carries the
  issue's current `issue_etag` beside the lease, so a holder that only renews
  sees when the issue changed. `heartbeat_agent_run` and
  `PUT /agent-runs/heartbeat` take `run_id` as optional: omitted, the run the
  request is tagged with (`X-Athena-Run`; the MCP client's run) is reported,
  and a `run_id` that is not that run is refused with the new code
  `run_id_mismatch` (422). A run header the server would drop or reshape (a
  reserved namespace, over 200 characters, not a printable run id) is refused
  with the new code `run_header_invalid` (422) instead of being read as absent.

- **A database refusal at start names what is wrong and what to do, safely.**
  Each refusal `athena-serve` and `athena-doctor` print about the database
  stays one line and still refuses, and now names the database file, the
  object (the missing, future or mismatched migration file; each missing,
  unexpected or changed table, index, trigger or view; the migration that
  failed) and the remedy. A command is printed only where it runs exactly as
  printed and does what the line says; otherwise the line states the
  condition and names the runbook section. `athena-doctor <db> --migrate` for
  missing migrations or a ledger without checksums; for a newer, mismatched,
  drifted or damaged database, stop Athena first and keep a file copy of the
  database with its `-wal` and `-shm` files, then the runbook's "Restore a
  matched pair", never a bare `--force`; an object Athena does not make is
  named, not answered with a restore; a wrong `ATHENA_DB` is named first and
  no path is invented; a bootstrap is an `export` of the token and a start
  run in one shell, so that shell can create the first user; a start carries
  the refused start's `--host` and `--port`; a `chmod u+w` names only the file
  or directory a write would fail on; a path holding a control character gets
  no command. A file that is not a database, a malformed one, a path under a
  missing directory or a file, a symbolic link into a missing directory and a
  database path that is a directory each have their own line. `athena-serve`
  now refuses a database file or data directory the account it runs as could
  not write (judged by what a write would meet, so a root-run instance with a
  0400 file still starts), which before passed preflight and failed every
  write; `athena-doctor --deployment` warns about it, with its exit code
  unchanged, since the account running it may be an operator account. Names
  and paths are printed with control characters escaped. `OPERATIONS.md` has
  a new section, Startup Refusals, that lists every one.

- **The journal mode is set once per database, and the write-ahead log has a
  size limit (H9).** A connection reads two bytes of the database file's
  header to see that it is already in WAL mode and no longer asks SQLite for
  it each time: opening a connection went from 0.31 ms to 0.04 ms on an
  empty database. Every connection sets `journal_size_limit` to 32 MiB, so
  `athena.db-wal` is cut back after a burst of writes where it kept its
  largest size for good.

- A `next` in any answer is a call (`{tool, arguments, hint}`), never a sentence: `complete_claim`, its close and the ready lane's open handoff answered prose and now name the tool and its arguments.

- Every MCP answer carries timestamps in one shape, RFC 3339 UTC to the second, whatever route answered; issue, approval, comment and check-in answers carried storage's shape (`2026-11-27 14:14:41`). REST is unchanged.

- The issue page and the issue list name who created an issue instead of showing the account's id; a claim in an issue's history reads "claimed until … UTC" instead of its generation hash and root; the fleet attention card states each count's scope in plain words.

- **The first hour is shell steps (M10).** Two operators set Athena up from the
  documents alone, and both had to find the project route in OpenAPI (one read
  the source). QUICKSTART path B and the runtime recipe now give, as commands to
  paste: creating a project, minting an admin token with `athena-token` (whose
  `admin` includes every other scope), onboarding an agent from the shell,
  installing its hooks with `--config` when the MCP config is not the
  project's `.mcp.json`, seeing a push arrive, reading an issue's history, and
  the `If-Match` an edit needs. Port, data directory and checkout path are
  variables; the anonymous-reads default is named where an instance first
  starts. `docs/TOKENS.md` is retitled "Design token reference", and the
  glossary's API token entry points at OPERATIONS rather than it.

- **MCP answers are sent as compact JSON.** The text of every tool answer, and
  of every failure, is the same object without indentation or spaces between
  tokens; the structured content and the output schemas are unchanged. The
  budget is still 16,000 characters (`get_issue_work_context` 32,000) of the
  text as sent, so an answer the budget cuts carries more: indentation was 16%
  of what the three seat profiles' tools sent on the budget test's workspace,
  and up to a third of a structured answer such as `list_notifications`.
  `FastMCP.call_tool` called in-process still returns the SDK's indented text.

- **A claim answers with the work.** Over MCP, a successful `claim_next_ready`,
  and a `claim_issue` that acquires a lease (not a renewal), answer with the
  claimed issue's brief work context as `work`: the very object
  `get_issue_work_context(issue_id=..., brief=true)` answers, with the body, the
  issue ETag, dependencies, warnings, work order and the generation the seat now
  holds. In the measured runs 14 of 29 `get_issue` reads came straight after a
  claim that answered with the lease alone; in the agent's-day test the seat's
  day went from 18 calls to 16. `athena-mcp` reads it after the claim, so the
  REST claim answers are unchanged (D90); a replayed receipt reads none, and a
  work read that fails is said in `work` with the call that makes it, never
  raised over the lease the seat now holds. Over the tool's budget the work
  gives up its dependency rows first and its description last, each cut naming
  the call that reads it on.

- **The desk previews each notification group's newest event compactly (M5).**
  `GET /desk?group=issue`, which `my_desk` reads by default, carries a group's
  newest event as `verb`, `by` (the actor's name) and `at`, with `detail` and
  the detail's `authored_by` when the event has a detail (a comment's event
  does not: its words stay on the issue), where it repeated the whole row: the
  notification and event ids, the actor id, two timestamps and the target the
  group already names. A detail over 200 characters is cut at a word, and a
  completion's, which is its whole report as JSON, is said in one line (its
  verdict, and that the report is on the issue); each is marked `clipped` and
  names the `wait_for_events` call that reads the event whole. In the measured
  runs a seat's desk was 3.9 KB, half of it such groups, and five unread
  completions took an operator's desk to 38 KB. The group keeps its target,
  counts, verbs and the `unread_ids` that acknowledge it;
  `GET /notifications/grouped` and `list_notifications` keep the whole row.

- **An agent's act on an issue reads its notices about it (M4, D93).** When an
  agent account claims, comments on, yields or completes an issue, its own
  unread notifications about that issue are marked read in the same
  transaction, so REST and MCP agree and the desk no longer asks a seat to
  acknowledge news of work it is already doing. In the measured runs seats
  spent 0.63 calls per landed issue listing and acknowledging such notices.
  A lease renewal does not read them, nothing that arrives after the act is
  touched, rows the agent can no longer see stay as they are, another
  account's rows are never touched, and a person's inbox is left alone.

- **Your own question resumes with your claim once it is answered.** A claim
  that acquires an issue whose open claim handoff the claimant itself wrote,
  once another account has acted on the issue since the yield (the ready rule's
  definition of an answer), resumes that handoff in the same transaction (D91):
  the answer says `resumed: true` and carries the handoff as `resumed_handoff`,
  with the replies posted since the yield, and the trail records the
  `claim_handoff_resumed` event an explicit resume records, by the same account,
  right after its claim. Unanswered, the claim still acquires but the question
  stays open on the operator's list, and the answer says `resumed: false` with
  `waiting`: yield again, which asks again and replaces the handoff, or finish
  without the answer. A completion under an unresumed handoff its own holder
  wrote resumes it first instead of refusing. The rule is the claim command's,
  so REST, MCP, pickup and the browser agree. Another account's handoff is
  offered as before and still resumed explicitly with `resume_claim_handoff`;
  a renewal resumes nothing. In the measured runs a question cost a yield, a
  claim and a resume, and 6 of 18 refusals were that order; in the agent's-day
  test the seat's day went from 16 calls to 15.

- **A project page is sent once a session.** Over MCP, a page in a work
  context's `project.pages.items` that this `athena-mcp` process already sent
  whole, and that has not changed since, comes back as a stub: `{kind, id,
  title, authored_by, unchanged: true, next}`, whose `next` is the same
  `get_issue_work_context` with the new optional `repeat=true` and whose hint
  says the page was sent earlier in the session. A changed page is sent whole
  again, and a page shorter than its stub is always sent whole. The memory is
  the process's, never the server's (D92): a new session, a restart, REST and
  `explain=true` get every page whole, and a page the packet or the budget cut
  is never a stub. In the measured runs the project's conventions page was about
  a quarter of each 6.6 KB work-context read; in the test's project a second
  read is 3,091 bytes where the first was 4,602.

- **Measured, round two: what the first build's acceptance runs still showed
  (D95 to D97).** The same harness, run against the built M1 to M10, met M1
  and missed most of the turn targets; reading the transcripts gave four
  causes, each changed here.
  - **A claim's work carries the project's rules, once a session (D95).**
    Once a claim answered with the brief work context, seats stopped reading
    the full one, the only place the project's conventions page reached them,
    and commits stopped following it. Over MCP the brief packet now carries
    `project`, whole until the session has been sent it and one `unchanged`
    stub after; the read and the claims share that memory. REST's
    `?brief=true` is unchanged; `?brief=true&rules=true` is the new read.
  - **A To check row is the whole check.** Each row carries `issue.body`
    (what the issue asked, where the first build carried only its success
    criteria), `note` (the newest comment its completer wrote) and
    `more_comments` (how many other comments on it you did not write),
    beside `report` and `ci_commits`. A row that
    is not `clipped` makes the desk's move `comment_on_issue`; a body that
    must be cut gives way to `issue.success_criteria`. The dashboard's To
    check panel shows the note.
  - **An answered question leads to the claim.** The desk's move for your own
    answered question is `claim_issue` with the tag the ready lane shows,
    where it named a work-context read the claim then repeated.
  - **Short bodies arrive whole in the ready lane (D96).** A lane's openings
    share 3,000 characters, 1,000 at most each and never less than 300, where
    each was cut at 300; the session-start text may take 6,000 characters.
  - **A comment's notice says what was said, and an idle session is told it
    is idle (D97).** A group's newest notice of a comment carries the comment
    (`comment` on the row, `said` in the desk's compact preview), and so does
    every comment's row in the row inbox (`GET /notifications`). A question
    asked of you that is marked `answered` carries the newest reply
    (`replies`, `replies_total`). For a desk
    that asks nothing, the session-start hook says so, says what each unread
    notice is, names the one `mark_notification_read` call that marks them
    read, and says that the session can end.

- The operator specification's closing run, and what it changed (D85 to D87).
  A completion its agent closed is still checked: it stays on the to-check
  lane of whoever answers for the issue, marked `closed`, for 7 days unless
  one of them comments that it is checked or reopens it, and the completion
  names them (`to_check_by`). What CI said moves up the work context (after
  `project`) and its verdict (`state`, `commit`, `said_by`) is on the brief
  packet and the issue read. A question another account has answered is
  marked `answered` on the answerer's desk and is no longer a next move.
  Report: docs/plans/reports/operator-run-2026-12-01.md.

- **`detach_label` is in `seat+knowledge`, beside `attach_label`.** A seat that
  could label an issue could not take the label off.

- **Five subsystems are parked by default (operator specification O3.1):**
  automation rules, outbound webhook subscriptions, the link graph and mention
  finder, saved filters, and the sprint lifecycle. Each of their 57 routes
  answers 410 with code `parked`, why, and what to use instead, before any
  other work, the same for every caller and every id. A page answers the
  refused page inside the shell. `GET /users/me` lists what is parked, and
  `athena-mcp` leaves their tools out of its listing; one called by name
  answers the same `parked` object. Their background
  loops do not start, the cockpit stops linking to them, and fleet attention
  no longer counts their old failures. Code and tables stay: set
  `ATHENA_UNPARK` to a comma-separated list of names, or `all`, to serve them
  again. Issues keep their sprint, the `sprint:` query term and
  `set_issue_placement`; links and backlinks are unchanged.

- **22 MCP tools are retired (operator specification O3.2):** the ones that
  duplicated another, and the ones no agent profile reached. `full` lists 108
  tools on a default install, not 148. Seven names with one replacement are
  answered as it where the session carries it: `list_issues` as
  `search_work`, `recent_events` as `wait_for_events` with `wait=0`,
  `whoami` and `my_office` as `my_desk`, `search_workspace` as `search`,
  `set_issue_sprint` as `set_issue_placement`, and
  `list_priority_notifications` as `list_notifications`. Any other call of a
  retired name answers code `retired` with what to use. The work-query and
  embed vocabularies are the MCP resources `athena://help/query` and
  `athena://help/embeds`. Every REST route stays.

- **An MCP config that names no profile gets the one its token earns, not
  every tool.** An admin token gets `operator`, a token with `docs:write`
  `seat+knowledge`, and any other `seat`, as onboarding would print. Name
  `ATHENA_MCP_PROFILE=full` for every tool. A session whose scopes Athena could
  not report at startup keeps every tool, as before. Printed configs already
  name a profile and are unchanged.

- **The owner's open decisions are made**
  (`docs/decisions/2026-11-26-owner-decisions.md`). Transport encryption is the
  tailnet's, permanently: SECURITY.md says so in its own section and
  `athena-serve`'s `ATHENA_COOKIE_SECURE` refusal names it. Recovery is
  Linux-only: OPERATIONS.md says so, and `athena-doctor` now warns in every mode on
  a platform without Linux, procfs or `renameat2`, so the gap shows at setup
  rather than during a restore. No container image is published: docs/DOCKER.md
  says why. Every prune verdict is keep, with four subsystems on a watch list that
  names the evidence that would park each.

- An agent's comment that addresses a person (`[[user:N]]`, or `@` and their name) answers with `next`, the call that asks them: a yield with the question, which the operator's attention card lists. The server instructions and `yield_claim` say how to ask; `wait_for_events` states its 25 second ceiling.

- A run control reaches an agent that is working: every answer to a request tagged with the control's run carries `X-Athena-Asked` (and `_asked` over MCP, with the call that reads it) until the agent acknowledges, and `complete_claim` under that run is refused `run_control_unanswered` until then. The lease is kept.

- The ready lane's `open_handoff`, and `claim_next_ready`'s, carry the blocking question and the replies posted since the yield. A reader's own question that another account has answered is marked `answered` on its desk and is a first move there.

- The operator answers a listed question from the questions panel (the answer is a comment on the issue), and steers a run from the claim: the issue page and the claim's Mission Control row link to the steer form, which is first on the run's page.

- A new instance's dashboard says where to start (onboard an agent, create an issue, assign it) until both exist, and a new agent's one-time token is the first panel on the page, with copy buttons.

- `athena-mcp` checks its own run in every `ATHENA_MCP_CHECKIN_SECONDS` (45; `0` sends none), from the session's first write until the process ends, so a claim held by a live session is not raised as "missed its check-in" and a dead session is raised within the stale threshold.

- Tool descriptions no longer name documents by their path in Athena's repository (`docs/ACTIVE_WORK.md` and three others, six pointers): an agent's only way in is the MCP server, which does not serve those files. `heartbeat_agent_run` names its usage keys itself, and `wait_for_events` says that an omitted `after` starts at the first event and that `wait` is in its answer only when it waited.

- The operator's rows say how long something has waited: each Now queue row and each question in the panel gives its age beside its time ("UTC (12m ago)"). A claim that stopped checking in reads "no check-in since 03:46:24 UTC (4m ago); its session may have ended", with when the lease ends and what frees the issue, where it read "missed its check-in: the last one is overdue". An answered question says when its asker last checked in.

- **The reasons a measured ceiling moved are kept in a file that can be
  read.** The three ceiling files for a scripted agent's day held every
  change's reason inside one JSON string each, 50 KB between them, so a new
  reason appeared in a diff as one 23 KB line. The 110 reasons are now in
  `tests/CEILINGS.md`, word for word and one entry a change, and each file's
  note says only what it measures and where a new reason goes.

- **The most complex functions may not grow.** `tests/complexity_ceilings.toml`
  records the 17 runtime functions whose McCabe complexity is over 20, each
  with the number it may not pass, and a test holds them: a new function may
  not pass 20, a listed one may not pass its number, and a split lowers the
  number with it.

- **Deleting a project takes its sprints with it.** A project that still held
  a sprint was refused deletion with "delete its sprints first", and nothing
  can delete a sprint any more. The sprints a project holds are now removed in
  the same transaction as the project, each with a `sprint_deleted` event that
  keeps its name. A project that holds an issue is still refused.

- **What needs the operator no longer counts what was removed.** The attention
  summary loses the cards `failing_automation_rules` and `failing_webhooks`,
  the ranked queue loses the signals `failing_automation_rule` and
  `failing_webhook`, and `/metrics` loses those two `athena_attention` rows
  and every `athena_parked` row. `GET /users/me` no longer carries `parked`,
  and the refusal code `parked` is gone. The dashboard's "In flight" panel of
  active sprints is gone, and so is its count of active sprints.

- **The suite runs every day on Python 3.13 and 3.14.** Only Python 3.12 was
  ever run. A daily workflow now installs the same pinned set on the next two
  interpreters and runs the suite, and a failure opens an issue. Athena still
  supports Python 3.12 only: a newer one needs a pinned, audited set of its
  own. The first runs passed on both but for two differences on 3.14, now
  handled: the test-map recording forces the coverage tracer that records
  which test ran a line, and a deeply nested recovery manifest, which 3.14's
  JSON parser reads where earlier ones gave up, is still refused cleanly.

- **The operations guide is three guides.** `docs/OPERATIONS.md` had grown to
  19,000 words. Keeping the instance's data and getting it back is now
  `docs/BACKUP_AND_RESTORE.md` (storage integrity, growth and retention, the
  recovery bundle, restore, the three exports), and what a script or agent
  calling REST directly needs is `docs/API_CALLERS.md` (delegation pickup,
  claiming and yielding, retry keys, guarded issue edits). The runbook keeps
  running the instance and is 12,600 words. No text was rewritten: sections
  moved whole, with every link and anchor re-pointed. `athena-doctor` and the
  startup refusals that name the restore runbook now name the new file.

- **An answer's `next` names only tools the session carries.** Athena writes
  each `next` for a seat. A session whose profile or token scopes leave that
  tool out was still pointed at it, and the call was refused as not in the
  session. Over MCP such a `next` is now null, and a list of them (the desk's)
  loses the entry. An operator's desk no longer says to claim the next issue.

- **The operator profile carries 40 tools, not 77.** An operator's MCP session
  read 78 KB of tool listing before its first call. In 29 measured runs the
  operator's sessions made 1,469 calls and used 17 of the 77 tools. The
  `operator` profile is now those 17, 19 levers for a bad day (decide an
  approval, pause, resume, revoke, undo, steer a run, hand work over, bring an
  agent on, set a budget, read security events, settle an unknown retry key)
  and four tools those point at; its listing is 39 KB. It is no longer the
  conductor's set plus more: an operator does not claim or complete work, so
  the seat's loop is not in it. Nothing was removed from Athena. An admin
  token that names no profile gets `operator` as before, so a session that
  used one of the 37 other tools (archiving, bulk update, approval policy,
  run replay, dispatch among them) now sets `ATHENA_MCP_PROFILE=full`.

- **Four working rules join the contributor contract.** `AGENTS.md` now says
  that a comment states what must hold and not which requirement asked for
  it; that a pull request changing more than 400 lines under `src/athena` is
  read by someone who did not write it, another model or the owner, before
  it merges; that a measured claim states its measure before the runs,
  reports every run and is confirmed on a workload nobody read while building
  the change (`evals/measured/README.md` has the three rules in full); and
  that one specification is worked at a time and each closes with something
  removed. The pull request template asks who the second reader was.

- **A field an endpoint returns and its response model drops now fails the
  suite.** A response model silently removes every key it does not declare, so
  a field added to an answer and not to its model never arrived, with every
  test green: it hid a work context's openings, two security counters and a
  delegated issue's tag. `tests/response_fields.py` watches every answer the
  suite produces and fails the test that drops a key. A review found 95 such
  fields on 43 endpoints; 20 are fixed, and the 75 that remain are listed in
  `tests/response_fields.toml`, each with why its reader does not get it. An
  entry there may be removed; a new one needs a reason.

  For contributors, three more things changed with it. A module that only the
  app imports and the test map does not know now fails
  `tests/test_generate_test_map.py`, because one such module made the changed
  profile run the full suite for 30 of 36 recent merges; the map is
  regenerated. A scheduled workflow that fails opens a GitHub issue named for
  it, or adds to the one already open. And the pinned Python dependency sets
  are checked against the advisory database every day, by CI's own audit
  steps, where an advisory used to surface as a red check on the next
  unrelated pull request.

- **The roadmap is one page, and finished plans are out of the way.**
  `docs/ROADMAP.md` now says where Athena stands and what comes next, in
  order: prove it, cut by the evidence, improve structure where work touches
  it, then choose. Its old goal, the good parts of a tracker, a wiki, a
  notebook and a workspace in one tool, was wider than the vision and is
  dropped. The August ledger it replaces and the 14 finished specifications
  and guides are in `docs/plans/archive/`, with every reference re-pointed;
  `docs/plans/` now holds only the pilot, the build-brief template and the
  reports.

- **The runtime has a size budget.** Every addition to Athena's surface had to
  say what it earned, and every addition did; nothing limited the total. The
  surface check now also holds the lines of Python code under `src/athena`
  to `[budget]` in `scripts/surface_counts.toml`, set at today's 74,844.
  Comments, docstrings and blank lines are not counted. A change that would
  pass the budget removes as much as it adds, a cut leaves the room it made,
  and raising the number is the owner's decision.

- **Three more lint rules, and a count that only goes down.** Ruff now also
  runs flake8-bugbear (`B`), unused suppressions (`RUF100`) and, for the
  runtime, opened URLs (`S310`). The 28 bugbear findings were fixed where they
  stood, and 59 `# noqa` comments that suppressed nothing were removed, with
  the reason each carried kept as a plain comment. SQL built from strings
  (`S608`) is not turned on, because 70 runtime files do it by design from
  constants and allow-listed names: `tests/sql_string_sites.toml` records each
  file's count and a test fails when a file has more sites than recorded, or
  fewer.

- The local gate and CI run several times faster: every app in a process now shares one set of included routers and one template environment instead of rebuilding them per app, and a test database is copied from a migrated template. `app.dependency_overrides` is refused on an Athena app, whose routes are shared; `athena.main.SITE_DEPENDENCY_OVERRIDES` is the seam.

- **Every issue's `ETag` changes once, and a project delete no longer refuses
  over a sprint.** The sprint was part of an issue's `ETag`; a client holding
  an older tag is refused 412 on its next conditional write, reads the issue
  again and goes on. Moving an issue to another project still takes it out of
  its sprint, with a `removed_from_sprint` event. Deleting a project takes any
  issue elsewhere still in one of its sprints (only a database written to
  before 2026-07-11 can hold one) out of it, with a `removed_from_sprint`
  event, before removing the sprints, where before it refused with 409.

- **Minting and revoking a token act as the live account.** `mint_token` and
  `revoke_token` take the resolved account and re-read it under their own lock, so
  an account paused or removed after the caller looked it up gets no fresh
  credential (a paused one may still revoke). The host `athena-token` command, the
  demo and the MCP launch smoke act as the account they always recorded. Two
  commands leave the bare-actor-id debt; its ceiling is 35.

- **Sign-in lands on the attention queue, and "needs you" is one number.** A
  sign-in (password or SSO, or the sign-in page while signed in) now lands on
  `/aegis/dashboard`, whose first panel is the fleet-attention card, above the
  work totals, instead of the issue list. The sign-in takes no redirect target,
  so nothing a request carries moves it (an owner's decision for this change).
  The Intervene badge shows the fleet-attention total and nothing else: it read
  that total plus unread inbox rows, so it disagreed with the dashboard card (45
  against 11 on the reviewer's workspace). Both read
  `fleet_attention.needs_you`: a page renders the badge and the card from one
  read, and the card's ten-second refresh now carries the badge with it, so a
  refreshed card no longer sits beside the page load's badge. The unread inbox
  is shown beside the badge as its own labelled count (on a narrow screen only
  in the Intervene menu's Inbox link). The rollup is now read only when a page
  renders the nav or the card refreshes, once per request: an admin's JSON
  requests, health checks and 404s no longer build it, and the dashboard no
  longer builds it twice.

- **The attention queue raises decisions, not check-in noise.** The owner
  decided four rules for this change, and these reads now answer differently:
  `GET /attention/ranking` and `get_attention_ranking`; `GET /fleet/active-work`,
  `get_fleet_active_work` and Mission Control (`attention_state`,
  `attention_reasons`, `summary.needs_attention_count` and the
  `attention_state` filter); the dashboard's fleet-attention card and the
  Intervene badge; and the questions panel on the agents page. No field was
  added or removed, no code was renamed, and no schema version changed
  (`athena.fleet_active_work.v1` and the ranking's shape are as they were).

  - A tagged claim is not attention until its heartbeat is overdue:
    `checkin_missing` and `checkin_stale` apply once more than
    `ATHENA_AGENT_RUN_STALE_SECONDS` has passed since the possession was
    acquired (its `claimed` event) or since the run's last check-in, whichever
    is later. The grace runs from the acquisition, not from a renewal, so a
    holder that keeps renewing and never reports still becomes attention; a
    re-claim is a new possession and starts it again. An untagged run has no
    grace: `run_untagged` applies at once, as before.
  - In the ranking, a claim whose only reasons are `checkin_missing`,
    `checkin_stale` or `run_untagged` ranks `medium` instead of `high`, so
    every pending approval and unanswered question ranks above it. A lapsed
    lease or any other reason stays `high`.
  - Only a person's act answers a question for the operator. A `needs_input`
    question that a non-agent account other than the asker has answered since
    it was asked (a comment, status change, assignment change or claim; the
    asker commenting again restates it) keeps its `awaiting_input` signal but
    ranks `low`, its reason opens "answered, waiting on the agent", it offers
    no next action, and the agents page marks it so and leaves it out of its
    heading count. Another agent's comment or claim answers nothing here, and
    a `blocked` yield's question is never marked answered. The ready lane's own
    rule is unchanged.
  - Open, unanswered questions are counted in "needs you": the card gains a
    "Questions waiting on you" row linking the agents page's questions, so a
    critical question can no longer sit in the queue under a badge that says
    nothing needs you.
  - The dashboard's Now queue words each row: what it is, the issue's key and
    title, and what is wrong, instead of `checkin_missing` and "issue #12"; an
    approval names the issue it would act on, as does the "oldest request
    waiting on you" lane.

- **The desk loop now narrates the three things that kept the gremlin-hunt
  scores at 8.** Delegation items and work-context carry `issue_etag`,
  `how_to_claim`, and a `runbook` locator (existing page, or suggested
  spaces). The first learning no longer 422s when the actor can see exactly
  one space; several spaces still refuse, but the error lists them.
  `complete_claim` still does not mark the issue done — that mix of
  coordination and lifecycle stays forbidden — but it now returns 200 with
  `issue_still_open` and a factual `next` line (not a PATCH recipe) instead
  of an empty 204. Optional
  `paths` on a claim fence repo-relative files across *active* leases
  (exact or prefix overlap is 409). Empty paths keep the old issue-only
  fence.

- **Onboarding an agent is no longer "new user + agent checkbox."** Admin →
  Agents now has a first-class form: name, what it may do (scopes), optional
  token label. No password, no role. The handle is `{slug}@agents.local` unless
  an API caller still sends an email. Admin → Users is for people who sign in;
  a leftover `is_agent` tick on that form is ignored.

- **The pinned dependency graph moved forward as a whole.** 21 packages, most of
  them load-bearing: **fastapi 0.139.0 → 0.141.1**, **starlette 1.3.1 → 1.6.0**,
  **ruff 0.15.21 → 0.16.3**, **mcp 1.28.1 → 1.29.0**, **uvicorn 0.51.0 → 0.52.3**,
  **websockets 16.1 → 17.0.1**, plus pydantic-settings, coverage, mypy, certifi
  and the rest. This is the refresh deliberately kept *out* of the property-test
  change that first surfaced it, so the graph move is one commit a bisect can land
  on rather than a framework upgrade riding inside a testing diff.

  The sharp edge was Starlette: Athena imports `starlette._utils.get_route_path`,
  a private module, across a three-minor jump. It survived, and is now exercised
  by the whole suite on the new pin — but a private import is a standing liability
  that a version bump is the natural moment to notice. Ruff 0.16's new rules found
  nothing to change; mypy is clean on 174 files. One new warning appears in the
  test run and is third-party, not Athena's: pydantic-settings 2.15 warns about an
  unresolved forward reference in `mcp.server.fastmcp`'s own settings model.

### Fixed

- **Quotes protect a colon in a work query.** QUERY.md documents a
  `"quoted phrase"` as a substring search of title or body, but the tokenizer
  stripped the quotes and *then* split on the first colon it found — so searching
  for `"Error: timeout"` answered `unknown search field 'error'`. The parser
  contradicted its own documentation, and it did so on exactly the strings an
  operator is most likely to hunt for, since a colon is ordinary punctuation in a
  log line. The tokenizer now records where the field separator was rather than
  rediscovering it after the quotes are gone, which is the only point at which
  "was this colon quoted?" is still answerable. A field with a quoted **value** is
  untouched — that colon is outside the quotes, so `assignee:"Ada Lovelace"` is
  still an assignee filter. Found by the property tests added alongside them and
  deferred at the time as a semantics question; it turned out to be a plain
  contradiction of the spec, which is a bug.

### Added

- **Generative tests over the hand-rolled parsers.** The suite was curated-case
  excellent and had no property testing, against a codebase carrying four
  hand-rolled grammars over untrusted text. `hypothesis` is now in the dev extras
  with `tests/test_parser_properties.py` covering the `[[ref]]` link grammar, the
  mention grammar, the work-query grammar and the forge key linkifier: parse never
  raises anything but its declared error, what it returns is well-formed (closed
  vocabularies stay closed, results stay deduplicated, every ref it claims is
  really in the text), references round-trip through a rendered body, re-parsing a
  query's own `raw` is stable — which is what makes a saved filter mean the same
  thing the second time it is opened — and an error about an atom always names
  that atom, which is QUERY.md's promise.

  It paid for itself immediately: see the digit-bound crash under Security. The
  property that found it fails against the old code and passes against the new,
  which is the only way to know a regression test is one.

  Configured once in `tests/conftest.py` with `derandomize=True` and
  `database=None`. A property test that picks fresh inputs every run can fail on a
  commit that changed nothing, and that is the worst kind of red build — the honest
  response ("re-run it") is indistinguishable from ignoring a real regression.
  Deterministic inputs mean a failure reproduces and a green run means the same
  thing twice, including under `pytest -n 4`.

- **The cockpit updates itself.** VISION promises the operator can see what each
  agent is doing right now, against a UI that only changed when someone pressed
  reload — so the dashboard's fleet-attention card, Mission Control's active
  claimed work, and the recorded run controls each re-ask their own page for
  their own markup every `ATHENA_LIVE_REFRESH_SECONDS` (default 10; `0` turns
  polling off entirely). htmx is already vendored, so this is three attributes on
  elements that already existed — no SSE (which fights the one-process model), no
  websockets, no JS build chain.

  The design point is that **the poll is the page**. A refresh re-enters the same
  route behind the same admin gate, carrying the same query string, so a filtered
  view stays filtered and there is no partial-only endpoint that could be given a
  weaker gate than the page it mirrors. A viewer who may not see a surface has no
  polling markup to fire, because that markup lives inside the surface they were
  refused; a paused admin is treated as signed out and so polls nothing, which
  matters because pause exists to cut off exactly this state. Each panel also
  prints when it was read and how often it rebuilds — a refresh that has quietly
  died (polling off, a suspended tab, a network the browser gave up on) is then
  visibly stale instead of silently wrong.

  The interval is held to 0 or 5–3600 seconds rather than taken as typed. That
  floor is a load statement, not taste: the nav rollup measures ~0.5 ms for a real
  fleet, so a 10s poll costs a watching admin ~0.05 ms of server time per second,
  and a 1s interval would multiply that tenfold without a human eye noticing the
  difference. This is the item the performance guide expected to depend on a
  rollup cache; the measurement that removed the cache also removed the need.

### Changed

- **One SQLite connection per request, down from two to five.** The session
  middleware opened one to resolve the cookie, the route dependency opened
  another, and an idempotent write opened three more (identity, reserve, publish).
  The cost is not where it looks: `sqlite3.connect` is lazy and costs ~0.03 ms,
  but the **first statement that touches the database file pays ~2.2 ms to
  attach** — per connection, and holding another one open does not help, while
  reusing an already-open connection costs 0.004 ms. So a browser page spent
  ~4.4 ms and an idempotent write ~11 ms simply reaching the data, against a whole
  fleet-attention rollup that measures ~0.5 ms.

  A request now carries one lazily-opened connection (`core/deps.RequestConnection`),
  created by a middleware registered outside the session layer so it also spans
  what runs *after* the route returns — the idempotency publish, an exception
  handler recording a refusal. That is why the route dependency could not own the
  lifetime: it has already exited by then. Lazily, so `/static` still opens zero,
  keeping the skip added for browser caching.

  Measured end to end: **`GET /aegis/dashboard` 14.97 ms → 9.81 ms**, **`GET
  /issues` 15.22 ms → 10.20 ms**, **`POST /issues` with an idempotency key
  35.32 ms → 19.19 ms** — a third off every page and REST read, and nearly half off
  an agent's idempotent write.

  Sharing is safe only if a borrower returns the connection with no transaction
  open, and that is enforced rather than assumed: `db.transaction` chooses between
  a real transaction and a savepoint by reading `conn.in_transaction`, so a layer
  that left one open would silently turn the next writer's commit into a savepoint
  released without ever committing — a lost write with no error and no log. Every
  handoff checks, rolls back, and logs which layer misbehaved. The
  Barrier-coordinated race tests (161 of them) still pass unchanged.

- **Packaged assets are browser-cacheable, and fetching one no longer runs the
  session.** `_apply_private_cache_policy` marked every cookie-carrying response
  `private, no-store` — including `/static/*` — so a signed-in browser
  re-fetched the stylesheet, the htmx bundle and the confirm script on every
  page load. The costly half was the session middleware, which ran for those
  fetches too: for an **admin** each asset request opened SQLite, resolved the
  session, and built the entire fleet-attention rollup, so a page with three
  assets paid the rollup four times, and the no-store policy guaranteed it
  happened again on the next page. Static requests now return before session
  resolution and before the private-cache policy, and serve
  `public, max-age=31536000, immutable`. Correctness under a year-long
  `immutable` comes from a cache-buster, not revalidation: a sha256 over every
  static file's path **and** bytes, computed once at startup, truncated to 12
  characters and appended as `?v=` by the templates — no build chain
  (`ATHENA` ships no JS toolchain and won't). The path is inside the hash so
  renaming a file busts the cache even when its bytes are unchanged.
  Authenticated pages are untouched and keep `private, no-store`.

- **The admin attention badge stays live; it is deliberately not cached.** The
  planned follow-up to the 0075 index was a short-TTL cache for the nav rollup,
  on the strength of a 12.9 ms measurement. Re-measured after 0075, on a
  10k-issue / 100k-event fixture with no ANALYZE: `build_attention` costs
  **0.11 ms with no fleet, 0.50 ms at 5 agents, 1.21 ms at 25 and 3.81 ms at
  100** — it scales with the size of the fleet, not the length of the trail,
  which is what the index bought. For the one-person fleet Athena is for that is
  half a millisecond, and a cache would trade a live count for it. The number
  whose whole job is "look at this now" is the wrong place to accept staleness,
  so there is no cache, and `main.py` now carries the measurements, the fixture
  and that reasoning in place of a stale `~0.1 ms measured` comment that
  predated any data. A test pins the property the decision rests on — the
  rollup's activity inputs seek `idx_activity_verb_window` rather than scanning
  — since if that regresses the cost grows with the log again and the trade
  flips.

- **The gated activity feed reads one page instead of the whole trail (0076).**
  `access.event_visibility_clause` is an OR across four target-kind arms, and a
  gated feed page asked SQLite that whole OR with `ORDER BY a.id DESC LIMIT 50`
  on top. With no ANALYZE statistics — which is every real Athena database,
  since nothing in the product runs ANALYZE — SQLite answered it by MULTI-INDEX
  OR across the arms, evaluated the correlated membership subqueries, and
  sorted every survivor through a temp B-tree before the LIMIT applied. The
  LIMIT was inert: a 10-row page cost what a 50-row page cost, and both cost
  the entire trail. Measured at 100k events: 233 ms for a 10-row page, 229 ms
  for a 50-row page, against 0.2 ms for the same read ungated. The predicate is
  unchanged — it is now also available as its disjoint arms
  (`access.event_visibility_arms`), and `core/activity.py` asks each arm for its
  own bounded page and merges four short lists, with
  `idx_activity_kind_id (target_kind, id)` as the seek that lets an arm walk its
  own kind in id order and stop when its page is full. After: **0.25 ms (10-row)
  and 0.71 ms (50-row)**, and `GET /events` backfill 226 ms → 1.17 ms. Admin and
  internal ungated reads keep the plain single-statement path unchanged. Same
  rows, same order — pinned against a reference implementation of the previous
  shape across the actor/filter matrix, plus a full cursor walk that proves per-arm
  limits cannot drop or duplicate a row at a page boundary.

- **The web issue list and board page in SQL.** The issue-list handler fetched
  every matching issue, attached labels to all of them, sorted the whole list in
  Python and sliced twenty rows out of it; `_statuses_in_use` then ran a second
  unbounded fetch just to collect the status dropdown's options, and the board
  did the same with no bound at all. Measured at 10k issues: 99 ms for the
  unbounded fetch and 44 ms for the dropdown. Paging, sorting and counting now
  happen in the data layer (`issues.count_issues`, `issues.statuses_in_use`, and
  a `sort`/`order` pair on `list_issues` drawn from a closed vocabulary), so a
  page view reads a page: **7.0 ms** (1.6 ms count + 5.4 ms sorted page) and
  **2.9 ms** for the dropdown. The board caps its render at 500 cards and says
  "Showing N of M" when the cap bites, rather than presenting a prefix as the
  whole picture. Residual, left as follow-up: the default `created_at` sort has
  no index, so it still sorts the matched set before the page — the 5.4 ms above.

- **Sorting by priority means most-urgent-first everywhere.** The web issue list
  sorted priority as text, which reads urgent, medium, low, high; the work-query
  grammar ranked it properly with a CASE. There were two copies of that ordering
  and only one was right. The rank now lives once, in the module that owns the
  issues table (`issues.PRIORITY_RANK_SQL`), and `issue_query` uses it — with a
  test pinning that `sort:priority-desc` in a query and the web list's priority
  sort return one identical ordering rather than two that merely agree on the
  first column.

- **The verb-windowed activity scans are indexed (0075).** The admin attention
  rollup runs on every authenticated admin request, and two of its inputs —
  the security refusal counts and the budget-exhaustion count — filter
  activity by `verb` within a time window. No index led with `verb`, so both
  walked the whole append-only table on every request (~13 ms at 100k events,
  growing linearly with the trail). `idx_activity_verb_window (verb,
  created_at, imported_at)` turns both into bounded index seeks; plan-pinning
  tests assert the planner actually uses it, mirroring `test_activity_actor_index`.

### Fixed

- **`mcp` is bounded below 2.0 in the project metadata.** MCP SDK 2.0 removed
  `mcp.server.fastmcp`, which `athena.mcp.server` imports, so any install that
  skipped `-c constraints/ci-py312.txt` (the README quickstart already uses it;
  a bare `pip install athena[mcp]` would not) resolved the new major and got an
  `athena-mcp` that crashed on import. CI never saw the break because it always
  installs under the constraints file — the bound moves the protection into the
  metadata every installer reads. The constrained graph is unchanged
  (`mcp==1.28.1` satisfies `>=1.2,<2`).

- **AGENTS.md's command-error-dialect inventory matches the code again.** Six
  command modules it listed as `status_code`-carrying migration debt
  (`space_commands`, `comment_commands`, `sprint_commands`, `token_commands`,
  `webhook_commands`, `page_comment_commands`) migrated to the kind dialect
  long ago, and `project_commands` — which does still carry `status_code`
  errors in its access family — was missing from the list entirely. The
  contributor contract now names the five modules that actually remain and
  tells the reader which grep to trust over the sentence.

### Security

- **`cryptography` pinned up to 50.0.0.** PYSEC-2026-3552 was published against
  the pinned 49.0.0 after it was frozen, which turned CI's
  audit-the-pinned-inputs step red — exactly what that gate is for. The only
  consumer in the graph is `PyJWT[crypto]` (OIDC RS256/ES256 verification,
  `>=3.4.0`), and the OIDC/JWT suite passes against 50.0.0 unchanged.

- **The last three trusting command families now own their authorization.**
  Mentor's page commands (eleven entry points), its page-comment commands, and
  the event-source commands took a bare actor id and relied on checks the routes
  ran beforehand — so a caller reaching a command directly (undo, a workflow, a
  script) was trusted, and a transport-side check and the write it guarded could
  straddle a transaction boundary. Each now takes a resolved actor and checks
  inside its own write transaction: page/space visibility for every page write
  (hidden reads as missing, never 403, so a write path confirms nothing);
  author-ownership for page comments, with the delete-only admin moderation
  override (rewriting words is not moderation); and the admin role + admin token
  scope for event sources, exactly as run controls already did. Page delete also
  owns the no-cascade children rule and takes the audit title from the row under
  its own lock instead of trusting the caller's copy, and a refused
  attach-label-by-name now rolls back its find-or-create so a hidden page cannot
  grow the label vocabulary. Wire statuses are unchanged and pinned; the checks
  just moved to where a direct caller cannot skip them. `page_undo`'s
  compensators — which re-applied the boundary's checks precisely because the
  commands did not — now delegate visibility to the commands and keep only the
  role/scope half. This erases the "authorization still in some transports" line
  from the release risk list.

- **A read-scoped token could reach two writes.** The rule is that a token
  minted with only the `read` scope must never mutate anything, and two routes
  had drifted from it: `POST /playbooks/{page_id}/start` ran on plain
  authentication, letting a read-only token create a parent issue and its
  children, and `POST /desk/cursor` did the same for the reader's own desk
  cursor — personal state, but still a durable write. The playbook route now
  requires `issue:write` (it creates issues; it needs what issue creation
  needs) and the cursor route requires any write scope, matching every other
  personal-state write. Regression tests pin both refusals and both grants.
  Found by auditing every route dependency while building the scope map below —
  the audit the map now makes permanent.

- **Supported deployments now start through a fail-closed launcher.**
  `athena-serve` preflights absolute storage paths, SQLite and attachment
  integrity, an active administrator's durable recovery credential, direct
  numeric loopback or explicit Tailscale binds, exact `Host` authorities, and
  positive tailnet-facing limits before Athena/Uvicorn accepts traffic. It
  refuses wildcard, LAN, public, link-local, and hostname binds; legacy actor-header trust;
  bootstrap credentials during normal startup; HTTPS-only cookies on its
  direct-HTTP server; proxy-header trust; reload; and additional workers.
  Bootstrap is a separate loopback-only mode whose first administrator must set
  a nonblank, bounded password. The launcher also rejects a body cap too small
  to carry the supported bootstrap/login envelope and validates observable OIDC
  recovery URL/callback coherence. Valid legacy password hashes retain the prior
  1 MiB request envelope until a verified login records whether the credential
  is bounded; incompatible bootstrap migrations are rehearsed and rejected on
  an in-memory copy before the real file is written.

- **The application enforces the declared deployment boundary before doing
  request work.** An outer ASGI guard requires an allowed accepted-socket address
  and listener port plus exactly one allowlisted `Host` authority for every HTTP
  or WebSocket request, ignoring forwarded host/address claims and failing before
  body, session, limiter, route, or database work. The installed-wheel smoke now
  proves bootstrap, stop, credential removal, normal restart, browser login,
  packaged assets, and bounded shutdown over the same parent-held listener.
  The body cap also sits outside browser-session resolution, so an oversized
  request with an attacker-controlled cookie cannot force a SQLite lookup.
  Public and proxy-terminated exposure remain explicitly unsupported because
  Athena cannot infer external publication.

### Fixed

- **First-admin bootstrap now requires an explicit one-time credential.** An empty
  `ATHENA_BOOTSTRAP_TOKEN` disables HTTP bootstrap instead of granting
  administrator authority to the first network caller. A configured 32–255
  character visible-ASCII token is accepted only for the first user through
  `X-Athena-Bootstrap-Token`; missing, malformed, wrong, unconfigured, and
  post-bootstrap attempts collapse to the normal anonymous `401`. Duplicate
  credential headers fail closed, and unsupported bootstrap idempotency is
  rejected without inspecting database state. The token never becomes a durable
  administrator credential, and the existing immediate transaction still decides
  concurrent valid attempts.

- **First-admin bootstrap is atomic.** Concurrent credentialed `POST /users`
  requests can no longer both turn themselves into administrators after observing
  the same empty database. Bootstrap eligibility, forced-admin role selection,
  insertion, and its self-attributed audit event now share one immediate
  transaction; exactly one request succeeds and every loser is rejected without a
  user row or activity event. User command refusals now also use the project's
  transport-neutral error-kind dialect, with REST and browser adapters retaining
  their own status semantics. Fresh-account OIDC provisioning is refused until
  local administrator bootstrap completes, preventing a default-role SSO member
  from consuming the only bootstrap opening.

### Added

- **The demo seeds supervision state, so the tour shows the differentiator.**
  `athena-demo` seeded a tracker and a wiki and nothing else, so every Intervene
  and Trust surface rendered its empty state on the five-minute tour and the
  product read as a small Notion. The workspace now arrives mid-flight: Sol holds
  a live claim with a run check-in, a worker heartbeats in the registry, an hourly
  budget carries real consumption, one `issue.close` approval is pending, and one
  steer against Sol's live run is unanswered. The dashboard's fleet-attention card
  shows three non-zero counts, each naming the surface it lives on. Every state is
  seeded through the real commands as Sol, holding Sol's own bearer token resolved
  the way the HTTP layer resolves it — the approval is pending because Sol
  genuinely attempted a gated close and was genuinely refused, so the issue is
  still open. Nothing is inserted to look populated; `demo.py`'s rule that a demo
  which oversells is worse than one that is thin still holds.

- **A runtime recipe that closes the operator loop for a real user.**
  `docs/RUNTIME_RECIPE.md` plus `examples/desk_loop.md`: the operator-side pair
  that takes a reader from "installed" to "an agent completed a delegated issue
  and the trail shows it" — onboarding an agent, pasting the MCP config Athena
  prints, running a desk loop (`my_desk` → claim → work → record a learning →
  complete the claim), and interrupting it mid-flight with a run control. Athena
  ships no agent runtime on purpose, and the recipe says so plainly rather than
  implying one. It is pinned against the code it describes: every MCP tool it
  names must exist in the server's registry, every config block must parse and
  match what Athena emits, every curled endpoint must be a registered route, and
  every relative link must resolve — so drift fails the build instead of the
  reader.

- **A benchmark seeder, so performance claims are reproducible.**
  `scripts/seed_benchmark.py` builds the data shape the performance work is
  stated against (10k issues / 100k events, mixed public and private
  containers), writing through the real recorders so the hash chain, the
  visibility envelope and the per-event project scope rows are all present.
  It deliberately does NOT run ANALYZE, and says why at length: no Athena
  database ever has statistics, and seeding with them makes the gated feed
  measure 0.4 ms where production measures 229 ms — an earlier throwaway version
  of this script did exactly that and nearly retired a real ceiling as a
  non-issue. `--analyze` exists for deliberate comparison and labels itself.

- **Issues have a draft store, and the conflict asymmetry is gone.**
  `issue_drafts` (0074) is `page_drafts`' twin down to its bounds: one
  owner-private row per (issue, author), autosaved by the editor without
  touching the issue, the trail, or any watcher — a crashed browser costs
  nothing, and the trail still says nothing happened until a human decides
  something did. Drafts are offered, never applied; staleness is flagged from
  the session's own baseline (`based_on` rides separately from the save's
  `if_match`, so restoring a draft can never refuse every subsequent save);
  and nothing but its owner or a successful save ever discards one.

  The payoff is the losing editor's screen. An issue conflict used to keep
  your text in the form and admit it was **not saved anywhere** — the honest
  wording for a missing store, documented in EDITING.md as the asymmetry this
  feature was waiting on. Both editors now answer a conflict identically: the
  fields show the winner's version, your text is kept as your durable draft,
  and restoring it is one click. Autosave is gated exactly like the edit
  itself (creator or current assignee) — a draft OF a write belongs only to
  someone who could perform the write.

- **Related items: zero-dependency relevance from the links you already have.**
  `GET /issues/{ref}/related`, `GET /pages/{id}/related`, MCP `related_items`,
  and a `related` section in the issue work-context packet all answer the same
  question: *what cites what this cites, but is not linked to it yet?*
  Co-citation over the existing `links` rows, derived at read time — an item is
  related when it shares link-neighbours with the focus, ranked by how many,
  deterministic ties, no embeddings, no stored score, no migration. Direct
  neighbours are deliberately absent (backlinks already answer them), hidden
  things neither appear nor conduct (a hidden bridge must not raise anyone's
  score), and the bound is disclosed like every other bounded read.

- **Playbook checklists nest.** An indented `- [ ]` step now instantiates as a
  child of the issue its enclosing step became, so a checklist with sub-steps
  produces the same issue tree a hand would build — one `set_issue_parent` per
  child, through the same command, with its same audit event. Nesting is
  relative (two spaces or a tab both read as "deeper"), siblings return to
  their level, and a ticked step's unchecked sub-steps promote to the nearest
  ancestor that became work instead of vanishing with their parent or
  resurrecting it. Reported children now carry their real `parent_id` (it was
  the pre-nesting `None` before). Flat checklists — including the shipped
  example playbook — instantiate exactly as they always did.

- **The MCP server registers only the tools its token can use.** A session used
  to carry all ~123 tools regardless of scopes — a read-scoped agent hauled
  roughly 10k tokens of mutation docstrings whose only possible answer was 403.
  At startup `athena-mcp` asks `whoami` for the token's scopes and registers
  the matching surface: a `read` token gets the 57 reads, an `issue:write`
  token adds Aegis writes and personal state, `docs:write` adds Mentor's, and
  `admin` sees everything — including the admin-gated reads that are otherwise
  hidden, because a tool that can only answer 403 is not a capability, it is
  noise.

  This is **presentation, not authorization** — the REST layer remains the
  boundary, and a wrong map entry can hide a tool but never permit a call the
  server would refuse. That is why the probe **fails open**: if Athena is
  unreachable at MCP startup the full surface is presented, and the tools
  answer 403 later exactly as before. `ATHENA_MCP_ALL_TOOLS=1` skips the probe
  for the same full surface on purpose. The map itself is fail-closed at build
  time — registering a tool with no declared scope raises, so every
  server-building test doubles as a completeness check.

- **`athena-field-guide --check` reports whether a seeded guide has drifted.**
  The guide ships as package data and is seeded once, and re-seeding refuses so
  an operator's edits are never overwritten — which meant an upgraded install
  silently kept a guide describing an older product, with no signal and no path.

  The check keeps **two facts apart**: whether *Athena's* guide changed since you
  seeded (shipped text vs the seeded text) and whether *you* edited a page
  (current text vs the seeded text). Collapsing them would let the tool call an
  operator's own writing stale. A page that is both is reported as both — the
  case where an automatic update would destroy work.

  Both are **derived at read time with no new table and no migration**:
  `update_page` snapshots the superseded revision into `page_versions` and numbers
  them from 1 without pruning, so version 1 is the seeded text, and a page with no
  versions has never been edited. It reports only — it never rewrites a page, and
  exits 0 even when drifted, because drift is information rather than a failure.

### Fixed

- **A browser could silently overwrite another browser's ISSUE edit.** The page
  editor was fixed first; this closes the same gap on the other half of the
  product. The issue edit form now carries the issue's ETag as rendered, and a
  save that would land on someone else's is refused instead of winning.

  The refusal renders the **opposite way round from a page**, because of a
  missing store rather than a change of mind: a page puts the winner's text in
  the fields since the loser's copy is safe in `page_drafts`, but issues have no
  draft store, so doing that would leave the loser hand-copying out of a `<pre>`.
  On an issue your text stays in the fields, theirs is shown beside it, and the
  notice states the part that is genuinely worse — it is not saved anywhere, and
  leaving the page loses it. Giving issues a draft store would let the two match;
  that is the change this asymmetry waits on.

  Note the collision this actually protects: issue writes are gated to the
  creator or current assignee, so the realistic pair is those two editing one
  description. See [`docs/EDITING.md`](docs/EDITING.md#issues-differ-on-purpose).

- **Seeding the Field Guide could wedge on a partial run.** Found in the sprint's
  adversarial pass: seeding is nine committed writes and re-running refuses if the
  space exists — each rule right, but together a failure partway through left a
  partial space that the retry then refused, so recovery meant deleting a space by
  hand. Content is now read before the first write, so the one failure this code
  can cause (package data that did not ship) creates nothing at all. It is still
  not a transaction: a database failure mid-seed can still leave a partial guide.

- **A browser could silently overwrite another browser's page edit (Stage F-6).**
  The Mentor edit form carried no precondition, so when two people edited one
  page the second save simply won and the first author's work vanished with no
  notice and no trace. The form now carries the page's ETag as rendered, and
  `page_commands.edit_page` compares it inside the same write lock the edit runs
  in — the optimistic lock REST and MCP have always had.

  The refusal is where the design lives. **Nothing is overwritten** (that is what
  the refusal means), **nothing is merged** (Athena will not claim to have
  resolved something a person has to read to resolve), and **nothing the author
  typed is thrown away** — their text is written to their own draft, because a
  bare 412 leaves work living only in a browser buffer and "it is still in the
  form" stops being true the moment they navigate. The form re-renders with
  *their* version in the fields, *yours* displayed beside it, and one click to
  put yours back.

  The draft is recorded against the baseline the author was editing **from**, not
  the page's new tag, so it stays marked stale and the warning survives a closed
  tab — and it is theirs alone, since drafts are owner-scoped personal state.

  Two deliberate softenings, both because the hidden field is a concurrency aid
  rather than an authorization check: a form rendered before the field existed
  sends no tag and keeps the old behavior instead of being refused over something
  its author cannot see, and a malformed tag is treated as no precondition rather
  than becoming a wall between an author and their own page. See
  [`docs/EDITING.md`](docs/EDITING.md#two-people-one-page).

### Added

- **The Field Guide: the workspace documents itself (Stage F-5).**
  `athena-field-guide <db>` seeds nine pages into a `GUIDE` space, addressed to
  the agents who work here: your desk, claiming and yielding work, recording
  learnings, answering a run control, playbooks, searching the workspace,
  watching shared memory, what the trail proves — plus a real playbook you can
  instantiate, so F-2 is demonstrable out of the box rather than described.

  They are **ordinary pages**. Readable through the same MCP tools, findable
  through the same search, linkable from issues, exportable as HTML, editable.
  The guide is a space, not a special surface, so everything true of a space is
  true of it. The content ships as package data (`field_guide/*.md`, the same
  shape `core/migrations` uses) and the existing wheel-manifest gate pins it, so
  a build that drops a page fails rather than seeding a manual with a hole.

  Seeding goes through the real commands as a real author, so every page carries
  genuine provenance and lands on the activity chain. It is **idempotent by
  refusal**: a second run refuses rather than overwriting, because once an
  operator has edited these they are theirs. `--as EMAIL` names the author;
  otherwise the earliest administrator is used, and the command prints who it
  attributed the pages to — an attribution is somebody's name, so it is never
  silent.

  `athena-demo --field-guide` seeds the same content into a throwaway workspace.
  One seeding implementation, two entry points: the demo tool's contract is a
  NEW database, and every other operator command works on one you already have.

- **Workspace search: one ask, everything you may see (Stage F-4).**
  `GET /search/workspace?q=&limit_per_kind=` (MCP `search_workspace`) answers
  across issues, pages, and comments in one call, so an agent no longer has to
  know which module holds the answer before it can ask.

  **The work query grammar works here.** Atoms (`is:open label:infra`) filter
  issues through the issue query compiler; bare words in the same query go to
  full-text search across all three kinds — so `is:open zebra` filters the work
  *and* finds the page that says zebra. Which path applies is decided by the
  parser the issue list already uses (`work_query.parse`), never a second notion
  of "grammar-shaped". An unknown atom is still an error naming the atom, not an
  empty result set.

  Two honesty rules in the shape: results are **grouped by kind, never globally
  ranked** (two engines with two orders cannot be interleaved without inventing
  a score, and the payload says so), and **every group discloses its bound** —
  `clipped` is measured by fetching one row past the limit rather than inferred.
  A pure-grammar query leaves the page and comment groups empty and echoes
  `query.text` so the silence reads as "nothing was text-searched", not "nothing
  matched". Every group is gated by the caller's own visibility.

  It composes the two searches that already exist and adds no third: no new
  index, no ranking invention, no migration. It lives in `workflows/` because it
  reads Aegis's grammar and core's full-text search together, and neither module
  may import the other — the layer added in F-2 is what made this stage possible
  at all. `QUERY.md` records what this deliberately is *not*: the grammar is
  still issue-only, so `label:infra` will not find a labelled page.

- **Space subscriptions: shared memory that says when it moved (Stage F-3).**
  `space` joins `issue` and `page` as a watchable kind, and a space watch is a
  subscription to the whole container: the space's own lifecycle events *and*
  every event on every page inside it — created, edited, archived, restored,
  labelled, moved, commented, deleted. A fleet can now treat one space as
  shared memory and hear it change without polling its page tree. REST is the
  existing `POST /watches` / `DELETE /watches/{kind}/{id}`; MCP gains `watch`
  and `unwatch` (there were none before); the space page gains a Watch toggle;
  the Desk already reports the unread count, so the loop closes with no new
  read.

  **No migration** — `watches` has been polymorphic since 0023 and the
  vocabulary was always code-level. The indirect fan-out lives inside
  `notifications.notify_watchers`, the single place an event becomes inbox
  rows, so there is no second call site to drift: one indexed lookup per page
  event, and `UNIQUE (user_id, event_id)` means watching both a page and its
  space delivers one notification, not two. Your own action still never
  notifies you, on either path.

  It is deliberately loud, and `unwatch` is the only volume control: no digest
  and no rollup, because a quieter second summary of what happened is a second
  source of truth. Notifications stay written ungated and gated at read, so a
  watcher who cannot see the space renders nothing from it.

  **Fixed on the way:** deleting a page notified *nobody* — not even an admin.
  `purge_page` dropped the page row and its watches before `page_deleted` was
  recorded, so both routes to a watcher were gone by the time the event existed.
  The event is now recorded first, inside the same transaction; the ordering is
  invisible from outside. What *renders* is bounded by the existing access
  model: the inbox proves a page event's visibility by looking the page up, so
  once the row is gone the gate fails closed and only an admin's ungated read
  shows the deletion. Documented as a limit, not papered over — making it
  legible to non-admins needs an event-time visibility envelope for page
  targets, which pages do not have and this change does not invent. See
  [`docs/SUBSCRIPTIONS.md`](docs/SUBSCRIPTIONS.md).

- **Playbooks: docs that start work (Stage F-2).** A Mentor page carrying the
  `playbook` label turns its markdown checklist into real work —
  `POST /pages/{id}/start-playbook` (MCP `start_playbook`) creates one parent
  issue plus one child per unchecked `- [ ]` step. Ticked steps are counted and
  skipped, never created: a tick is the author saying it is already done.

  This completes the loop between the modules. Embeds already let docs SHOW
  work and run learnings let work WRITE BACK to docs; playbooks let docs START
  work — and the tie-together costs no new machinery, because every created
  issue cites the page with an ordinary `[[page:N]]` wikilink. The existing
  indexer builds the backlinks, so the page shows the work it started and a
  `kind: rollup` embed there counts its progress, with nothing in the playbook
  command knowing what a link or an embed is.

  A template is not a live mirror: instantiation SNAPSHOTS the page, later
  edits change nothing already created, and starting again makes a second
  independent instantiation. Retry-safety reuses the `Idempotency-Key` contract
  `/pages` already honors rather than inventing a second replay mechanism.
  Bounded at 50 steps (429 above), one transaction, and every write goes
  through `issue_commands` so a playbook is not a second way to create an
  issue. See [`docs/PLAYBOOKS.md`](docs/PLAYBOOKS.md).

- **A `workflows/` layer, for commands that span both modules.** Aegis and
  Mentor are peers — neither may import the other — and `web/` may not own
  authorization, so a command that must read a page and write issues had no
  legal home. `src/athena/workflows/` is that home, enforced by
  `check_import_contracts.py`: workflows may import both modules and core, and
  nothing below may import workflows. Playbooks are its first inhabitant.

- **The Desk — one call, full orientation (Stage F-1).** An agent starting a
  session had to discover its own situation through five or six reads, none of
  which said what changed while it was away. `GET /desk` (MCP `my_desk()`) now
  answers all of it at once: identity with scopes/budget/approval-gated kinds;
  the asks addressed to you (open run controls, unconfirmed kill requests on
  your workers, unacknowledged claim handoffs); the work you hold (delegation
  inbox, leases with the clock's `active` verdict and their 0057 generation);
  and signals (unread notifications, how many visible events sit past your
  cursor). Every lane is the owning surface's own read with the caller's
  visibility, so the desk cannot show more than the tool that owns it and
  cannot disagree with it.

  A durable per-reader **events cursor** (migration 0073) makes "since I last
  looked" real: `POST /desk/cursor` records how far you have drained, moves
  forward only (a lower id is refused 409, and the trigger refuses it again
  below the command), and records no activity event — a read receipt is
  personal state, not fleet history. Two distinctions the desk refuses to blur:
  an unset cursor reads `null`, never `0` ("never looked" is not "nothing
  new"), and the since-count stops at 500 and says it is capped rather than
  reporting a precise-looking total it did not compute. See
  [`docs/DESK.md`](docs/DESK.md).

- **The trail can prove itself.** Every activity row recorded after migration
  0072 gets a same-transaction hash-chain entry (`activity_chain`): SHA-256
  over the row's stored facts plus the previous entry's hash, genesis-anchored,
  with DB triggers making the chain itself immutable and side branches
  unappendable, and the entry's foreign key making chained rows undeletable
  (edits are detected by verification, deliberately not trigger-blocked —
  prevention would be theater against a writer holding the file). Bounded,
  resumable verification reports the FIRST broken link — `GET /activity/chain`
  and `/activity/chain/verify` (admin), MCP `activity_chain_status` /
  `verify_activity_chain`, a full walk in `athena-doctor`, and a tail check on
  `/admin/security`. Imported history is chained *as* imported history
  (`imported_at` is hashed). Rows recorded before adoption sit below the anchor
  and are reported as such, never claimed. Adapted from Buzz's signed event
  log, deliberately without signatures — the honest boundary (rebuild and tip
  truncation detectable only against an externally noted head hash) is
  documented in [`docs/TRAIL_INTEGRITY.md`](docs/TRAIL_INTEGRITY.md).

- **Run controls joined the exception surfaces.** The dashboard's
  fleet-attention rollup now counts **Run controls awaiting an agent** —
  standing, never window-bounded, using the identical `open` predicate the new
  admin-only `/admin/run-controls` page lists by, so the count cannot disagree
  with the page it links to. The page shows every recorded control fleet-wide
  with its truthful state wording, each row linking back to the run's lineage
  panel that owns creation and settlement detail. Closes the "controls live
  only on lineage pages an operator must already know about" limitation
  recorded when Run Controls v1 shipped.

- **Answerability: asks and answers per agent, never a score.** A derived,
  admin-only ledger (`core/answerability.py`, zero tables) lays each agent's
  recorded asks beside their answers: run controls (open / expired-unanswered /
  completed / declined, by the controls page's own predicates), worker kill
  requests (told-to-stop vs confirmed — a worker acknowledging while still
  reporting running stays *unconfirmed*), approvals its gated actions raised,
  and how many of its events an undo reversed. `GET /fleet/answerability`
  (+ `agent_id` filter), MCP `agent_answerability`, and an Answerability
  section on `/admin/agents`. Adapted from Buzz's web-of-trust idea minus the
  reputation scalar, on purpose; the non-claims are in
  [`docs/ANSWERABILITY.md`](docs/ANSWERABILITY.md).

- **Run controls: steering a live run by recorded request.** Between "let it
  run" and "kill the worker" there was nothing. An admin can now record a
  bounded control against a live run — `steer` with guidance, `request_cancel`
  for cooperative wind-down, or `request_fresh_context` for a structured
  handoff — which only the run's bound agent can read and settle (acknowledge,
  decline, or complete; unanswered requests expire by the server clock, an
  observation rather than an event). One row per control (migration 0070) with
  transition-only triggers, at-most-one-live per (run, kind), domain
  idempotency keys, and fail-closed admission resolving the run's owner from
  its binding or sole check-in. REST under `/run-controls`, six MCP tools, a
  panel on the run lineage page, and the same epistemic honesty as the worker
  kill: acknowledgement proves receipt, completion is the agent's claim,
  nothing proves an OS effect (see [`docs/RUN_CONTROLS.md`](docs/RUN_CONTROLS.md)).

- **Editing that keeps its promises, and a way out that needs no Athena.** Page
  and issue editors gained a live side-by-side preview rendered by the same
  function the view itself uses (`render_page_body` / `render_issue_body`), so a
  preview cannot drift from what readers get — including where the two surfaces
  differ, since embeds stay unresolved on issues and preview as the box the
  saved issue will show. Page editors now autosave **drafts**: user-private
  state in their own table (migration 0071) that writes no activity event, is
  visible only to its author, is never exported, and becomes a page only through
  the ordinary audited save, which then clears it; a draft left behind by
  someone else's save is flagged rather than silently restored over their work.
  Attachment **images render inline**, served from a type sniffed out of the
  bytes rather than the uploader's claim, with SVG deliberately excluded because
  it can carry script, and image attachments now show a thumbnail and the
  markdown that embeds them. A space **exports to one self-contained HTML file**
  with images inlined, rendered through the same renderer, in which every embed
  is visibly dead and carries the directive it came from — plus a footer naming
  what was left out. See [`docs/EDITING.md`](docs/EDITING.md).

- **A project timeline, and live parent rollups.** `/aegis/projects/{id}/timeline`
  draws a project's sprints as lanes in date order (undated ones after dated,
  the backlog last), places each issue in its sprint, and draws the declared
  dependencies between drawn issues — a solid arrow for *blocks*, a dashed line
  for *relates*. Lane width is deliberately not a duration: sprint dates are
  nullable and unvalidated, so order is the only time claim made, and the view
  says so. It is read-only — placement still changes through the issue's own
  sprint form — and it states what it left out, including a count of
  dependencies whose other end is off the picture. The same structure is served
  by `GET /projects/{id}/timeline` and the `project_timeline` MCP tool.
  A parent issue now shows its sub-issues' status-category distribution as a
  live bar computed on every read from `aegis/rollups.py`, with buckets taken
  from each child's own project status configuration so a custom done state
  counts correctly; archived children are excluded and said aloud, and children
  the viewer cannot see are excluded silently so the bar cannot become an
  existence oracle. The same computation is available in a page as a new
  `kind: rollup` embed. Per-issue target dates were considered and deliberately
  not built — see [`docs/PLANNING.md`](docs/PLANNING.md).

- **Wheel-bound release-candidate evidence.** The required test gate now
  precedes one fail-closed evidence job that builds a single source distribution
  and its derived wheel with hash-locked tooling. It snapshots the sdist once
  before extraction and carries that SHA-256 through promotion. Bounded raw and
  semantic archive inspection rejects unsafe, noncanonical, or oversized visible
  members and hidden control metadata, then binds the sdist's project metadata
  and complete installable source payload to the wheel. Fresh Linux/CPython 3.12
  base and MCP installs, resolved under
  `constraints/ci-py312.txt`, must match the wheel's recursively evaluated
  metadata closures, including dependency extras. `pip-audit` checks those exact
  third-party name/version sets for known advisories; Athena's verifier then
  creates CycloneDX documents rooted at the exact wheel SHA-256 with matching
  dependency edges. The evidence job uploads its candidate bundle only after
  every verification step passes; it does not sign, attest, tag, publish,
  hash-lock runtime downloads, or claim that `pip-audit` analyzed Athena's
  first-party code.

- **Fail-closed Python supply-chain evidence.** CI now installs its package
  installer from a hash-verified pin and runs the evidence job per change and
  weekly after the required test gate. A hash-locked evidence toolchain audits
  itself, then scans the exact 61-package CI graph plus pip and the setuptools
  build backend with no ignore list or soft-pass path. The resulting CycloneDX
  input SBOM must contain exactly those 63 normalized name/version pairs and zero
  reported vulnerabilities before it is retained as workflow evidence.

- **Sprint lifecycle parity for MCP agents.** Agents can now read one sprint and
  create, edit, start, complete, or delete sprints through the same REST routes,
  creator-only authorization, audited commands, and durable idempotency boundary
  as every other client. `update_sprint` keeps omission distinct from clearing a
  date through explicit `clear_start_date` / `clear_end_date` flags; lifecycle
  state remains reachable only through `start_sprint` and `complete_sprint`.

  Conflicts retain structured status, route, and detail across MCP. Starting a
  second active sprint therefore stays a visible 409. Sprint/project selectors
  reject booleans, numeric strings, floats, zero, and out-of-range integers before
  REST dispatch. Deleting a sprint is explicitly permanent, requires a strict
  `confirm_permanent=true` acknowledgement, and is refused until its issues have
  been moved elsewhere. Sprint descriptions remain last-write-wins because the
  existing REST surface does not emit ETags; this parity slice does not invent a
  divergent lock.

- **Forge integration: evidence flows in** (migration 0069). A registered event
  source can deliver signed GitHub webhooks to `POST /forge/{name}`, and an event
  naming an issue key — in a commit message, a branch name, or a PR title — lands
  on that issue's trail. Your commits and pull requests are finally visible from
  the work item that caused them. See [docs/FORGE.md](docs/FORGE.md).

  **Inbound only.** Athena never calls the forge: no polling, no API calls, no
  stored third-party token. The secret held against a source is *Athena's* — the
  value an inbound request must prove knowledge of — so there is no new egress
  surface and no forge credential in the database to leak. The honest cost is
  that Athena cannot backfill; it knows only what was delivered while a source
  was enabled.

  **Every landed event is imported history** (`imported_at`, migration 0041), and
  that one decision is the whole safety argument: undo already refuses imported
  events, and the lifecycle facts, claim handoffs, assignee facts, fleet metrics,
  and attention rollup all already filter `imported_at IS NULL`. So a forge
  **cannot move an issue's status**, cannot shift a completion-cycle median, and
  cannot be undone into a native write. A merged PR saying "closes ATH-12" is
  recorded as *the source said so*. Imported rows also carry no run coordinates,
  enforced in `activity.record` rather than in each caller, so a delivery can
  never be spliced into an Athena run's replay.

  **Key matching proposes; the database disposes.** `UTF-8`, `SHA-256`, and
  `ISO-8601` are shaped exactly like issue keys; a candidate lands only when its
  prefix is a real project key and its number a real issue. An event matching
  nothing is **counted, not stored** — landing it nowhere would be silent, and
  storing it somewhere would be noise.

  **The signature is verified before the payload is parsed.** The handler takes
  the raw request and declares no body model, because a declared model would put
  FastAPI's JSON parsing ahead of authentication on the one route an
  unauthenticated stranger is expected to hit. A bad signature, a missing
  signature, and an unknown source name all return an identical 401, so the
  endpoint is not a directory of your integrations. Bounded at 512 KB per
  delivery, 20 commits per push, and 10 issues landed per delivery.

  Source registration, pause, resume, and revocation are audited commands. The
  secret is shown once and never again; revoking a source keeps the history it
  already landed, because those events were authentic when recorded.

- **The knowledge graph earns its name.** Athena has stored a link graph since
  migration 0012; it is now traversable, growable, and honest about its bounds.
  See [docs/GRAPH.md](docs/GRAPH.md). Four things, reachable from a
  **Connections** link on any page or issue:

  **Unlinked mentions.** Documents whose text names a thing without linking to
  it — a page by its title, an issue by its key (`ATH-12`, never its title:
  issue titles are sentences that recur in prose, and matching them would bury
  the operator in false positives). Finding a mention **proposes** an edge and
  never creates one; "Link it" rewrites the *source* document through the
  ordinary page or issue command, so the edge arrives attributed, versioned, and
  on the activity trail like any other edit. Full-text search narrows and Python
  confirms against the real body, because returning an unconfirmed prefix-token
  hit would be inventing a mention. Code is not prose: an occurrence inside a
  fence or an inline code span is a literal, not a mention, while a blockquote
  still is one. Text already inside `[[...]]` is skipped even when it resolved to
  no link. If the mention is gone by the time you click, the edit is **refused**
  rather than applied somewhere you did not see.

  **A bounded ego graph**, server-rendered as SVG with no JavaScript — one focus,
  depth ≤ 2 by default, a node ceiling, and a "showing N of M" line whenever the
  ceiling bites, because an unlabelled partial graph reads as the whole
  neighbourhood. Layout is pure arithmetic over a stable ordering, so there is no
  seed to fix and the same graph renders identically every time. Visibility is
  applied **during** traversal: a node you cannot see is not a node and does not
  conduct a path — filtering a finished graph would leave its edges shaping the
  picture and a gap at a known position, which is an existence oracle.

  **Page templates**, with **no new table and no `is_template` column**: a
  template is a page carrying the `template` label, which makes marking one an
  already-audited, already-reversible write and makes "which pages are templates"
  a query Athena already answers. Creating from a template copies the body and
  never the labels — inheriting them would make every page created from a
  template a template itself. Substitution is `{{title}}` and `{{date}}` and
  nothing else; an unknown `{{...}}` is left as written, because it is content.

  **The operator's daily note**: one button per space for today's page, seeded
  from that space's `Daily Note Template` if it has one. Idempotent by
  construction — the lookup and the insert share one transaction, so a
  double-click cannot produce two notes — and revisiting writes **nothing at
  all**: no event, no budget charge, because visiting an existing note is a read
  and an event per visit would make the trail lie about when the page came to be.

- **Live embeds: a page can show real work.** A Mentor page may carry a fenced
  ` ```athena ` directive — `kind: issues` with a [work query](docs/QUERY.md),
  `kind: count`, or `kind: issue` — that renders at view time as real rows. A
  runbook can now *display* its issue's live state rather than describing it, and
  a page stops being a place where copied-in status goes stale. See
  [docs/EMBEDS.md](docs/EMBEDS.md).

  **Nothing is stored.** The page holds the directive; the data resolves fresh for
  whoever is looking. A snapshot in page content would be a staleness lie the
  moment the work moved and a visibility leak the moment someone else opened the
  page — so **visibility is the reader's, never the author's**. An embed written
  by an admin shows a member only what that member could already see, and two
  people opening one page can legitimately see different rows. A single issue the
  reader cannot see is reported exactly like a missing one, so an embed is not an
  existence oracle for private work.

  **A directive that cannot render says so, in place, with the reason.** A bad
  query, an unknown kind, a typo'd key — each renders a visible error box, one
  broken directive never breaks the others, and a page never fails to load because
  an embed was mistyped. Bounded and honest about it: at most 10 rows by default
  (50 ceiling) and 10 directives per page, with a truncated list saying "Showing
  10 of 42" rather than implying the window is the whole answer.

  Directives are extracted **before** Markdown and substituted back after
  sanitizing, the same way `[[ref]]` tokens already survive the pipeline. That is
  not a preference: the sanitizer strips the `class="language-athena"` that would
  identify the fence afterwards (verified, not assumed). The approach also means
  embed HTML is built by Athena from escaped values and never passes through the
  sanitizer as author markup at all. The placeholder carries a **per-render
  nonce**, so an author cannot write a literal token and have Athena substitute
  someone else's embed into it — with a test that fails if the nonce becomes
  predictable.

  Agents get **data, not markup**: `read_page_embeds`, `resolve_embeds`, and
  `embed_help` over MCP, plus `POST /embeds/resolve`. That endpoint takes *text*
  rather than a page id because the import contract makes Aegis and Mentor peers;
  the MCP client composes the page read and the resolve so an agent still makes
  one call, and gains the ability to preview a body it is about to save.

- **One query language over all work.** Athena had filters but no *language*: an
  operator wanting "open infra issues in ATH assigned to me, most urgent first"
  clicked three controls and could neither save, share, nor hand that sentence to
  an agent. Now `is:open label:infra project:ATH assignee:@me sort:priority-desc`
  works in the browser, over REST (`GET /issues?q=`), from MCP (`search_work`),
  and inside a saved filter. The shape is GitHub's, not Jira's — space-separated
  `field:value` atoms joined by AND with `-` to negate — because a grammar with no
  operators has no precedence for a human *or an agent composing from a docstring*
  to get wrong. See [docs/QUERY.md](docs/QUERY.md).

  Three properties are the design, not details. **An unknown atom is an error
  naming the atom**, never an empty result: a query box that answers "no results"
  to a typo has invented an answer, and the operator concludes there is no
  matching work when really there was a missing `s`. **Visibility is composed into
  the SQL**, never filtered afterwards, so a bounded page is a full page of
  visible rows rather than a partial one with the hidden results silently removed
  — the difference is observable in `limit`, and there is a test that fails
  without it. **`is:open` is category-based**: it resolves through the same
  status-category expression the fleet views use, so a project whose done state is
  called `shipped` behaves correctly and closed-ness has one definition.

  The parser lives in `core` and is pure — no database, no domain imports — so the
  grammar is testable without fixtures and the same parse result drives every
  surface; what an atom *means* lives in the domain layer with the tables it
  queries. `q` and the structured filters are mutually exclusive (a 422, not a
  merge). Saved filters validate their query at write time, so one that could
  never run cannot be stored.

### Fixed

- **Private issues no longer leak through executor dispatch reads.** Authenticated
  outsiders could receive a private issue's repository, commit, run, policy,
  idempotency, evidence, and error metadata from `GET /dispatches` and
  `GET /dispatches/{id}` even while the issue itself correctly returned `404`.
  Dispatch list and detail now inherit issue/project visibility in one SQLite
  statement; hidden and missing detail reads are indistinguishable, and visibility
  is applied before `LIMIT` so newer hidden rows cannot under-fill a visible page or
  become a pagination oracle. The same rule reaches MCP through its REST client.
  Dispatch reads now also enforce `read` or `issue:write` bearer scope, and oversized
  dispatch/work-item identifiers fail validation instead of overflowing SQLite.

- **Icarus callbacks now have a real authentication and replay perimeter.**
  Anonymous callback attempts charge the direct-peer-IP limiter before body work;
  HMAC verifies raw bytes before JSON parsing or SQLite; malformed/non-ASCII
  signature text is a 401 instead of a 500; and authenticated malformed Unicode
  cannot escape into SQLite. Mounted deployments classify the route after removing
  ASGI `root_path`, so a path prefix cannot bypass the limiter, idempotency
  exemption, or cookie/SQLite guard. A non-ASCII policy digest is recorded as a
  safely labelled mismatch rather than crashing. Outbound dispatch creation now
  checks mutable issue visibility after reserving SQLite's writer slot, closing the
  membership-revocation race between authorization and the dispatch/audit record.

  The first evidence pointer is now canonical and immutable. Exact callback
  replays produce no duplicate activity, a different pointer conflicts while the
  dispatch is open, and terminal state absorbs outcome changes and evidence
  overwrites. A legacy terminal report that omitted evidence can still have its
  null evidence slot filled once by delayed progress. Evidence, terminal state,
  digest warnings, and their events are owned by one atomic callback command. The
  reference executor sends cumulative terminal callbacks so network reordering
  converges without a schema migration, retries the finite pre-acceptance 404
  race, and single-flights repeated in-process delivery keys. Delivery acceptance
  and failure state now commit atomically with their audit event and use
  first-writer-wins predicates under concurrency; executor run ids round-trip
  exactly, while malformed or cross-dispatch duplicates become visible
  `undeliverable` outcomes. The remaining need for a sequenced multi-evidence
  callback protocol is documented explicitly.

- **Wave H-2: documentation reconciliation, and one real bug found while
  verifying it** (`docs/plans/archive/OPUS_REMEDIATION_GUIDE_ATHENA.md`).
  - `POST /labels` answered 500 on a duplicate-name race: two concurrent creates
    both passed the pre-check, and the loser surfaced the UNIQUE-constraint
    `IntegrityError` unhandled. It now maps to the same 409 the pre-check would
    have given, with a regression test that stands in for the lost race.
  - The docs named by the review's honesty pass are reconciled with the code:
    FORGE.md (event-source secrets are stored plaintext for HMAC, unlike hashed
    API tokens; the github.com webhook shape needs a tunnel or scoped reverse
    proxy, and says so), RELEASE_READINESS.md (gate re-run at HEAD — 148
    modules, 69 migrations, 2,633 tests — with the Stage M–P risks added and
    HOLD re-affirmed), COMMAND_MIGRATION.md (saved filters, watches, read-marks,
    standalone label create, and the Stage M–P surfaces now have rows; the
    transport-side authorization debt the "None known" columns hid is recorded),
    UNDO.md (eleven reversible verbs, not seven), this file's 0.1.0a1 section
    (status/assignee undo and the approval-kind count no longer contradict the
    entries beside them), AGENT_BUDGETS.md (dispatch, template, and daily-note
    charges added to the metered-writes table), and ARCHITECTURE.md (the stale
    "Phase 3 (current)" marker and the phase-numbering collision with
    ROADMAP.md are resolved).
- **Wave H-0: the five stop-ship defects from the adversarial review**
  (`docs/plans/archive/OPUS_REMEDIATION_GUIDE_ATHENA.md`).
  - Event-source CRUD now enforces the admin **token scope** through the same
    `admin_actor` dependency as every parallel admin surface, not just the admin
    role — an admin's read-scoped token can no longer register a source and walk
    off with its signing secret.
  - A non-ASCII signature or CSRF token is a wrong credential, not a 500:
    `hmac.compare_digest`/`secrets.compare_digest` raise TypeError on non-ASCII
    str operands, and the crash made `POST /forge/{name}` a one-request oracle
    for which source names are registered. Unknown sources now also pay for the
    same HMAC work, so known and unknown refuse identically.
  - The automation engine's event scan excludes imported rows in SQL — imported
    `forge_commit` history no longer fires wildcard rules and moves issues.
  - **The security refusal counters and the attention rollup now filter
    `imported_at IS NULL` — a guard the forge docs and the 0069 entry below
    claimed already existed. It did not; it was added after the review.** A
    hostile import bundle can no longer back-date security verbs into the 24h
    window to plant fake refusals on `/admin/security` or inflate the attention
    card.
  - The browser label-attach route authorizes before it find-or-creates: the
    shared label vocabulary no longer grows on a refused (viewer-role or
    hidden-issue) request. Find-or-create moved into the
    `issue_commands.attach_label_by_name` command, one transaction with the gate
    and the audit event.
- Supplied MCP issue-list sprint IDs now accept only JSON integers within
  SQLite's bounds; booleans, numeric strings, and floats fail before REST dispatch.
- MCP read-tool failures now preserve the same machine-readable HTTP status,
  error code, retry delay, and current ETag metadata as mutation-tool failures.

### Changed

- **The default-status→category mapping now has exactly one definition.**
  `fleet_work.py` carried two hand-written SQL copies of it; the query compiler
  would have been a third. `statuses.category_sql()` generates the expression from
  `DEFAULT_STATUSES`, so adding a default status updates every SQL site at once
  instead of leaving the copies to drift — the failure mode Stage I spent a whole
  slice fixing.

## 0.1.0a1 release candidate (untagged) — 2026-07-26

The release candidate of the `0.1.0a1` line. The complete documented release gate
— dependency freeze, lint, formatting, whole-runtime typing, import contracts,
the full suite with enforced coverage floors, the process smoke, the field
exercise, and the sdist → wheel → external-boot packaging recipe — was run at this
exact tree and is recorded in
[`docs/RELEASE_READINESS.md`](docs/RELEASE_READINESS.md). Applying the tag is the
release owner's decision, and until one exists this stays an untagged milestone
like the two below it. (The tag was applied on 2026-12-10, to a later tree: the
section above is the release, and this one stays the candidate's record.)

### Added

- **The operator loop is field-exercised against a real counterparty.**
  `examples/icarus_executor.py` is a reference Icarus executor — one stdlib-only
  file that never imports Athena (a test pins both), verifies the envelope
  signature before parsing a byte, echoes the policy digest, signs its
  callbacks, and retries them, because the callback endpoint is idempotent and a
  one-shot report would be lost to any transient failure.
  `scripts/field_exercise.py` (run in CI by `tests/test_field_exercise.py`)
  boots Athena and that executor as real processes and drives the whole loop —
  onboard → delegate → claim against the reviewed ETag → heartbeat → work under
  a run → a gated dispatch refused, approved, retried, delivered, and completed
  by signed callbacks → a learning promoted into the runbook the work-context
  packet then serves → an operator undo — over real loopback HTTP with real
  HMAC on both sides, nothing stubbed. Its first run found both items under
  Fixed below, which is the argument for its existence.
- **Operators can allow egress to hosts they own.** The SSRF guard refuses any
  host resolving private/loopback/link-local — correct against
  attacker-registered webhook URLs, but it also made `ATHENA_ICARUS_URL`
  pointing at the operator's own machine, LAN, or tailnet impossible: every
  dispatch to a local executor landed `undeliverable`.
  `ATHENA_EGRESS_PRIVATE_HOSTS` is an exact-hostname, case-insensitive,
  no-wildcard allowlist set in the process environment — the same trust channel
  as the shared secret itself, not the attacker-reachable API. Empty (the
  default) keeps the policy absolute; delivery still pins the connection to the
  resolved address either way.
- **An assignment can be undone.** `assigned` events recorded only the new
  assignee's display name — not unique, not a prior value, and a re-assign read
  identically to a first assign — so unlike status (whose prior state 0055 had
  recorded all along) there was genuinely nothing trustworthy to restore.
  Migration **0068** (`issue_assignee_facts`) records the typed before/after ids
  in the same transaction as the event, keyed 1:1 to it and append-only — the
  assignee twin of the lifecycle facts. The compensator applies the same scalar
  discipline as status undo: the assignment must still be in force (undoing a
  superseded event refuses rather than silently unseating a newer assignee), a
  pre-0068 event refuses rather than guessing from prose, and the ordinary
  command — run as the undoing actor — owns authorization, budget, and gates.
  The assignee columns keep a plain `REFERENCES users(id)`, like
  `activity.actor_id`: Athena never hard-deletes a user, so the reference always
  resolves.

- **Configuring a project's statuses is a command, and is audited.** A project's
  status set *is* its issue lifecycle: adding a `done`-category status changes what
  "closed" means for its board, its dependencies, and its blocked-close policy.
  Both writes took no actor, committed on their own, and recorded nothing, so the
  append-only trail could not answer who changed the vocabulary — the last
  unaudited durable write in the Aegis project surface. Add and remove now own the
  row change, a `project_status_added` / `project_status_removed` event, and the
  authorization, all in one transaction, with the credential re-resolved from live
  rows inside the write lock. **Authorization is relocated, not changed**: the rule
  is still visibility-first then creator-only, so a private project stays a 404
  rather than a 403 that confirms it exists, and an agent that created a project may
  still configure it. Narrowing that is a product decision, not something a
  migration slice should do silently. The in-use guard and the `DELETE` now share a
  transaction, closing the window where an issue could be moved into a status
  between the check and its removal.
- **An issue's status change can be undone.** `changed_status` is the first verb
  whose inverse needs prior state — and it needed **no new storage** to get it:
  migration 0055 has recorded `before_status` structurally and immutably, in the
  same transaction as the event, since long before undo existed. `docs/UNDO.md` and
  the migration inventory both said otherwise; both are corrected. The compensator
  reads that row and never parses `activity.detail`, which carries the same
  transition as prose. Two gates matter more than the reader: a scalar field has no
  domain idempotency, so the engine's "recorded nothing means nothing to undo" net
  cannot catch a stale undo. Without them, undoing an old status event would
  overwrite a **newer** value and stamp the result as a reversal — a false entry on
  an append-only trail. So the change must still be in force (else `undo_no_effect`)
  and the issue must not have moved projects, which *remaps* statuses (0024). See
  [docs/UNDO.md](docs/UNDO.md).

### Changed

- **Every automation rule action now reaches a command owner.** `add_label` and
  `add_contributor` were the last two composing their own transaction, data-layer
  write, and activity event beside the command that already owned those writes.
  They route through `attach_label_as_automation` / `add_contributor_as_automation`,
  twins of the existing `update_issue_as_automation` — same narrow bypass, same
  identity assertion, and now re-made *inside* the write transaction, so a caller
  cannot reach the per-issue policy bypass by passing another user's id. The
  changed-or-not contract the schedule receipts depend on is preserved, so a
  replayed firing still records exactly one event. **One behavior change worth
  naming: pausing the Automation account now stops label and contributor firings
  too.** It already stopped assign and set_status; label and contributor bypassed
  that check entirely and kept writing. Rule firings stay deliberately unmetered
  and ungated — a budget or an approval gate must never silently stop a rule the
  operator configured.
- **Athena can hand work to an external execution fleet.** It is a control plane;
  an executor is a separate system with its own store. They share no database and
  neither imports the other — they reconcile over an asynchronous HTTP contract,
  and `icarus_dispatches` (migration 0067) is Athena's half of it. A dispatch
  records what Athena **asked**, under a tamper-evident digest of the authorization
  in force; the executor reports evidence and an outcome through a signed callback.
  **Every state is what Athena was told, never what is happening on the far side**:
  `accepted` means the executor said it accepted, not that work is running, and
  nothing here pretends to see a system it cannot. Evidence is *referenced*, never
  copied. The outbound call is a **post-commit side effect** — a network call inside
  a transaction would hold SQLite's single writer for as long as a stranger's
  server takes, and the durable fact "Athena decided to dispatch this" must survive
  a far side that never answers, so a failure is recorded as `undeliverable` with
  its reason. Dispatch is **metered and gated like any other write** — under its
  own `dispatch.request` approval kind (see Fixed below), because otherwise a
  gated actor could route around approvals by asking an executor instead. Callbacks carry **no Athena credential** — they are
  authenticated by HMAC over the exact body, checked before any lookup so the
  endpoint cannot be used to probe which dispatches exist — and can do exactly two
  things: attach evidence and report an outcome. A digest mismatch is **recorded and
  flagged**, not discarded, because destroying the evidence would defeat the point
  of computing it. Egress reuses the webhook SSRF hardening in full, and `icarus:`
  joins `automation:` as a reserved run namespace so nobody can forge control-plane
  evidence of what an executor did. Off unless `ATHENA_ICARUS_URL` and
  `ATHENA_ICARUS_SECRET` are both set, refusing with a 503 rather than accumulating
  undeliverable rows. See [docs/DISPATCH.md](docs/DISPATCH.md) — including what
  Athena never verifies.
- **Run learnings close the memory loop.** VISION's fifth step promised that
  corrections "feed back into Mentor as durable context the agents read next
  time"; Mentor pages were already read by agents, but nothing ever wrote back, so
  every run started from the knowledge the last one had. A human or an agent can
  now promote what a run learned into the issue's **runbook** — one Mentor page
  bound to that issue (migration 0066). The entry references the issue, so the link
  index, the issue's backlinks, and the next agent's work-context packet pick it up
  **through machinery that already existed**; nobody had to wire the feedback path.
  Three constraints are deliberate. **Promotion is explicit** — nothing fires on
  completion or yield, because handoff text is untrusted advisory input and the
  operator decides what earns a place in the knowledge base. **Promoted text is
  quoted, not merged** — it is stored as a blockquote under an attribution header
  Athena writes, so a summary containing its own headings renders inside the quote
  instead of forging a second attribution beside the real one, and nothing in it is
  ever executed. **Provenance is verified** — a named `run_id` must be a run that
  actually exists and is visible to the recorder, or the promotion is refused
  rather than recorded with invented attribution. The runbook binding is a row
  rather than a title lookup, so renaming the page cannot silently fork the memory
  in two. Surfaced through `POST /issues/{id}/learnings`, `GET
  /issues/{id}/runbook`, MCP `record_run_learning` / `get_issue_runbook`, and a
  form on the run lineage view — where looking at what a run did is exactly the
  moment an operator knows what the next one should be told. See
  [docs/RUN_LEARNINGS.md](docs/RUN_LEARNINGS.md).

- **Security signals have a surface.** Failed logins, revoked tokens still being
  presented, scope denials, and paused-account refusals have been recorded on the
  activity trail since they were added — and were readable only by an operator who
  already knew the four verb names and thought to filter for them. Probing before
  compromise is exactly the signal that must not require knowing to grep, so it now
  has `GET /security/events`, `GET /security/counts`, MCP `list_security_events`,
  and an admin **Security signals** page. Admin-only, with a closed verb vocabulary
  so the surface cannot quietly become a general activity reader wearing a security
  name, and zero-filled counts so a quiet fleet reads as an explicit zero.
- **One fleet-attention rollup on the dashboard.** Athena's exception surfaces grew
  one at a time and each landed on its own page, so an operator expected to steer
  by exception had to know six places to look. An admin-only card now counts claims
  needing attention, approvals waiting, workers told to stop, failing automation
  rules, failing webhooks, budget ceilings hit, and boundary refusals — each linking
  to the surface that owns it. **The card computes nothing**: every number comes
  from the surface that owns it, so it can never disagree with the page it sends
  you to. Standing state is not window-bounded (an unanswered approval is still
  unanswered a month later); event-counted signals are, because a probe from months
  ago is not this morning's alarm. A quiet fleet reads "nothing is asking for you
  right now — that is what the last N hours recorded, not a promise that every agent
  is healthy". `base.html` also gained the Mission Control and Security links it
  never had. See [docs/EXCEPTION_SURFACES.md](docs/EXCEPTION_SURFACES.md).
- **A worker registry with a cooperative kill request** — Athena models *who* an
  agent is, and check-ins prove a credential reported a *run*; neither answers
  "which of my agent processes are up, on what box, and can I tell one to stop?"
  A worker now registers itself by heartbeat (`PUT /workers/heartbeat`), declaring
  a node label and self-declared capabilities, and an admin can ask it to stop.
  **The kill is cooperative, and the schema says so.** Athena cannot signal a
  foreign OS process, so it records three separate facts — the operator *asked*,
  the worker *said it heard*, the worker *said it stopped* — rather than one
  `killed` flag that would invent certainty. The worker learns of the request on
  its next heartbeat (`kill_requested: true`); honoring it is the worker's job.
  A worker that goes quiet is **stale**, never terminated; one that acknowledged
  and kept reporting is surfaced as `acknowledged_but_reporting`, because hiding
  that would undo the point. A restart does not cancel the instruction, asking
  twice does not reset how long it has been ignored, and a request can be
  withdrawn only until it is acknowledged. Registration requires an agent account
  holding a live write-scoped bearer token, re-resolved inside the write
  transaction; a browser session, a human's token, and a read-only token are all
  refused. First registration is audited, refreshes are not, and every kill
  request, cancellation, acknowledgement, and stop is. Surfaced through
  `GET`/`POST`/`DELETE` on `/workers`, MCP `worker_heartbeat` / `list_workers` /
  `request_worker_kill` / `cancel_worker_kill`, and a per-agent worker list plus a
  "Told to stop" queue in the cockpit. Worker events are admin-only on the trail.
  See [docs/WORKERS.md](docs/WORKERS.md) — including how pause interacts with a
  kill request, and why there is still no process-level kill.
- **Undo by compensation** — VISION promises the operator can undo what an agent
  did; ARCHITECTURE promises the trail is append-only. Undo never deletes or edits
  a row: reversing event *N* runs the inverse as a new, fully audited forward
  command whose event carries `reverses_event_id = N` (migration 0064), so history
  gains two rows and a replay shows the action *and* its reversal. Authorization is
  **re-evaluated, never inherited** — the compensator runs as the undoing actor
  through the ordinary command owner, so undo is not a back door into someone
  else's write, and it can itself be refused by a budget or an approval gate like
  any other write. An undo that would change nothing is a **refusal**, not a
  cheerful no-op: every compensator is idempotent at the domain layer, so "nothing
  was recorded" means the effect is no longer in force. Single use is enforced by a
  partial unique index rather than a read-then-write check, so two concurrent undos
  cannot both compensate. Reversible when this shipped: issue archive/unarchive
  and label/unlabel, page archive/unarchive and label/unlabel — four pairs whose
  inverse needs no prior state. Everything else is refused *with its class*:
  one-way (a comment people read, a published attachment), trapdoor (a destroyed
  row), or unclassified. Imported history and events the actor cannot see are never
  undoable. Surfaced through `POST /activity/{event_id}/undo`, the
  `reverses_event_id` field on every event read, MCP `undo_action`, and an Undo
  control on reversible rows of the activity feed. See [docs/UNDO.md](docs/UNDO.md).
  **This entry described the first slice and its tail is corrected here:** it
  originally closed by explaining why `changed_status` and `assigned` were *not*
  reversible. Both became reversible later in this same cycle — status from the
  structured prior state 0055 had recorded all along, assignee from the new 0068
  facts — and are documented under Added above. The reversible set at this
  milestone is eleven verbs, not four pairs. This is undo by compensation for a
  bounded set of actions, not general undo.
- Human-in-the-loop **approval gates** — VISION's Intervene step promised the
  operator can "approve/reject risky actions"; the only gate before this was the
  per-project blocked-close policy, which can refuse but cannot *ask*. An admin can
  now require operator approval before a chosen actor takes a chosen action kind
  (`issue.close` when this shipped; `dispatch.request` joined the vocabulary when
  dispatch stopped borrowing the close kind — see Fixed below, so the kinds at
  this milestone are two, each naming one intent). The gated write is refused with `202` and a recorded ask
  naming who wanted to do what to which target, carrying the requesting run's id;
  the operator approves, and the **agent retries** the same write.
  Deliberately **gate + retry, not deferred execution**: Athena never stores a
  mutation and replays it later on the agent's behalf, which would re-execute a
  stale payload under authorization evaluated at a different moment. Because the
  retry is an ordinary write it re-validates everything — visibility, scope, the
  blocked-close policy, the budget, `If-Match` — so an approval authorizes an
  intent, never a stored side effect. Approvals are **single-use** (consumed inside
  the retry's own transaction) and bound to both requester and target. A rejection
  answers with `409` and the `approval_rejected` code so an agent stops rather than
  waits. Gating is **opt-in**: applying migration 0063 changes nothing until an
  operator gates someone, and automation rule firings are never gated — the
  operator's own automation must not wait on the operator. Surfaced through
  `GET /approvals`, `POST /approvals/{id}/decision`, the
  `/approvals/policies/{user_id}` policy routes, the `approval_required` field on
  `/users/me`, the MCP tools `list_approvals` / `decide_approval` /
  `set_approval_policy`, and a "Waiting on you" queue in the agent cockpit. Every
  step is audited (`approval_requested`, `approval_approved`, `approval_rejected`,
  `approval_consumed`, `approval_policy_set`, `approval_policy_cleared`). See
  [docs/APPROVALS.md](docs/APPROVALS.md) for the guarantees and the limitations —
  two action kinds, no expiry, no bulk decide, no un-reject.
- Durable per-agent **action budgets** — the bounded half of "attributable,
  reversible, and bounded". An admin caps how many metered writes an agent may
  make per fixed window (`hour` or `day`); the charge is folded into the metered
  command's own transaction, so a refused or failed write spends nothing and two
  concurrent writes cannot both spend the last unit. Unlike the in-process token
  rate limiter, the counter survives restart. Metering is **opt-in**: a user with
  no budget is unlimited, so applying migration 0062 changes nothing until an
  operator sets a ceiling. Exhaustion returns `429` with the stable
  `agent_budget_exhausted` code, a `Retry-After`, and the budget itself, and lands
  on the activity trail. Surfaced through `GET`/`PUT`/`DELETE /users/{id}/budget`,
  the `budget` field on `/users/me` (so an agent learns its ceiling by asking
  rather than by being refused), the MCP tools `get_agent_budget` /
  `set_agent_budget` / `clear_agent_budget`, and the agent cockpit. Budgets meter
  **actions, not tokens or dollars**: Athena never observes an agent's model
  spend, so it deliberately carries no cost column it could not honestly populate.
- `PUT /users/{id}/password`, the REST parity surface for the admin password
  reset that previously existed only in the browser. Authorization (admin role
  plus the admin scope for a bearer token) is enforced inside the command, so the
  two transports cannot drift.
- MCP `label_page` / `unlabel_page` tools, so agents can manage the shared label
  vocabulary on Mentor pages through the same REST behavior the browser uses —
  closing an API/MCP parity gap for an existing durable write.
- A visibility-safe Fleet Throughput page, strict REST endpoint, and MCP tool
  backed by one bounded snapshot service. New append-only lifecycle facts preserve
  event-time terminal categories, project scope, predecessor chains, and actor type;
  monotonic issue identities prevent deleted-target rebinding, legacy/imported
  ambiguity is reported as coverage, valid typed history survives manual target
  deletion for full-visibility admins, partial-visibility cycle timing is withheld,
  hidden work affects no aggregate,
  and query-plan tests pin the targeted time-window index.
- An admin-only active claimed-work projection across Mission Control, REST, and
  MCP, joining durable leases to exact claim runs, cooperative reports, current
  holder access, blockers, and replay evidence without inferring process health.
- Generation-fenced issue leases across REST, MCP, and Active Work. Every fresh
  acquisition receives a new opaque generation, renew/release mutations require
  the exact current generation, and delayed commands from an earlier possession
  fail without exposing the replacement token.
- Typed claim handoffs across yield, claim, work context, delegation inboxes,
  Active Work, and browser views. A holder yields bounded attempted work,
  evidence, a blocking question, and resume instructions atomically with its
  lease release; the next holder must explicitly acknowledge the untrusted
  advisory context before completing the claim.
- Project- and sprint-scoped fleet boards with explicit agent, human, and
  unassigned swimlanes; filter state survives HTMX, drag, and no-JS moves while
  private project and sprint names remain visibility-gated.
- An additive `assignee_is_agent` issue projection plus optional sprint
  filtering on the MCP `list_issues` tool, so agent clients can query the same
  sprint and actor dimensions as the web board.
- A public roadmap (`docs/ROADMAP.md`) grounded in a full-codebase review:
  phased plans for the agent loop, run integrity, docs-as-agent-memory, and
  fleet operations.
- Deterministic attachment reconciliation for local/tailnet operations, reporting
  missing, checksum-tampered, size-mismatched, unreadable, non-regular, and orphan
  storage without following symlinks or hashing FIFOs/devices/sockets. Doctor can
  run the reconciliation against a selected database and attachment directory and
  reports bounded category counts rather than blob names or content.

- Claim acquisition and same-holder renewal now require exactly one strong root
  issue ETag across REST and MCP, with explicit missing, malformed, oversized, and
  stale-precondition responses and durable exact-retry replay.
- The test gate runs in parallel (`pytest -n 4` via pytest-xdist), cutting the
  suite from ~16 minutes to ~3 — the suite was already deterministic
  (no sleeps, per-test databases), so no test changed.
- Corrected four stale docstrings/comments that no longer matched the code
  (issue status "canonical set", webhook payload/event parity, JWKS caching,
  comment cross-link rendering), and removed operator-environment references
  from the contributor docs. Research planning notes moved to `docs/research/`.
- Made Python 3.12 the only supported runtime and changed boolean, numeric,
  floating-point, log-level, and partial OIDC configuration errors to abort startup
  instead of silently accepting an unsafe value or incomplete identity setup.
- Hardened `/readyz` and `athena-doctor` to validate the exact packaged migration
  inventory and applied checksums. Doctor additionally runs SQLite integrity and,
  when `--attach-dir` is supplied, attachment reconciliation.
- Staged database restore candidates through SQLite `quick_check`, durable atomic
  replacement, and automatic recovery of an existing target after sidecar cleanup or
  swap failure. Recovery names are directory-synced before destructive work and all
  candidate stages are cleaned on failure. Operations guidance now treats SQLite plus
  its matched attachment-directory snapshot as the complete stopped-service recovery
  unit.
- Graceful application shutdown now cancels both in-process background runners,
  awaits both, and surfaces non-cancellation failures. The supported deployment
  remains one process/runner on a trusted local machine or tailnet.

### Fixed

- **The source distribution shipped a gate it could not run.** `MANIFEST.in`
  included `scripts/` but not `examples/`, so an sdist carried
  `scripts/field_exercise.py` while omitting the `examples/icarus_executor.py`
  it spawns by path — the release gate was unrunnable from a source
  distribution. Found by building the sdist during the 0.1.0a1 packaging run,
  one stage after the exercise was added. The exercise now passes **from an
  extracted sdist**, and a test asserts `MANIFEST.in` ships whatever directory
  the exercise spawns from, so the two cannot drift apart again.
- **A real executor's acceptance is now actually read.** The hardened delivery
  poster drained and **discarded** every 2xx response body, so
  `{"icarus_run_id": ...}` — the id the executor announces itself under, and the
  key its callbacks use — never reached Athena. Every real dispatch was silently
  correlated by the fallback idempotency key while the executor called back
  under the run id it had actually declared, and every callback answered 404.
  No stubbed test could see this: the injected posters all returned their
  bodies; only the real `http.client` path dropped them. Found by the field
  exercise's first run. The poster now returns a bounded (64 KiB) success body,
  which webhook delivery — the other caller — never reads on success.
- **A close approval can no longer be spent by a dispatch.** Dispatch borrowed
  `issue.close`'s approval policy row when it shipped: gating an agent's closes
  silently gated its dispatches too, and — the sharp edge — an approval the
  operator granted for *closing* an issue could be consumed by a *dispatch* of
  that issue instead. An approval authorizes the intent the operator read on the
  ask, so two actions must never share a kind. Dispatch now has its own,
  `dispatch.request`, in the closed vocabulary (no migration — 0063 deliberately
  left `action_kind` as code-owned free text). **Behavior change to note:** an
  operator who relied on the borrowed coupling must now gate `dispatch.request`
  explicitly; a close gate no longer touches dispatch, and vice versa.
- **Attention-bearing claims are no longer the rows most likely to be hidden.**
  The active-work window sorted active leases before expired ones, so on a busy
  fleet the expired — attention-bearing — claims were exactly the rows the limit
  dropped, while the returned-items summary could truthfully report `0 need
  attention` about a page it had filtered clean of them. An exception surface that
  hides exceptions is worse than none, because it reads as reassurance. The window
  is still bounded but now fills from the urgent end, the exact per-row attention
  state sorts the returned page, and a new `attention_state` filter (web, REST, and
  MCP) returns precisely the rows needing a human. `examined_count` was added
  because "0 need attention" is otherwise ambiguous between "none do" and "none of
  the ones we looked at do" — different statements on a clipped fleet. The SQL
  ordering is explicitly a bias, not a second definition of attention: it does not
  reproduce the check-in, blocker, or token reasons, since two implementations of
  one predicate eventually disagree.

- The sprint lifecycle is now audited. Creating, editing, starting, completing,
  and deleting a sprint were all bare data-layer writes with no activity event on
  any transport, so the trail could not answer who started an iteration or who
  deleted the one that held last week's work — and the surface was absent from the
  command-migration inventory entirely. `aegis/sprint_commands.py` now owns each
  write: the row change and its event commit or roll back together, from both REST
  and the browser. The one-active-sprint serialization is preserved, and a no-op
  edit still records nothing.
- Project visibility and membership writes are now audited-atomic commands
  (`project_commands.set_project_visibility` / `add_project_member` /
  `remove_project_member`). The visibility flip previously ran as three
  independent commits — the flip, the creator's roster row when going private,
  then the activity event — so a crash mid-sequence left a permanently unaudited
  access-control change: because the mutation is idempotent and the event is
  recorded only on a real change, a retry never backfills it. REST and the browser
  now call the same commands, which no longer emit activity from either transport.
- Run-lineage coordinates must now name something real. `parent_run_id` and
  `forked_from_event_id` arrived as client headers and were stored verbatim, so
  any writer could fabricate ancestry out of thin air — naming a run nobody ever
  wrote, or a fork point that is not an event of that run — and `run_lineage()`
  plus the replay artifact build their trees from exactly those columns. A parent
  is now kept only when that run has actually been written, and a fork point only
  when it is a real event belonging to the surviving parent; a failing coordinate
  is stored as `NULL` rather than rejected, since the headers remain correlation
  hints, not authorization. Cross-actor lineage stays legitimate on purpose (the
  fork contract and automation both depend on it), and a rule firing on an
  untagged trigger keeps its real fork point while having no parent run.
- Password writes are now audited-atomic commands
  (`user_commands.change_own_password` / `reset_user_password`). Both paths ran
  the hash write and the session revocation as separate commits with no audit
  event on any transport: a crash between them left a rotated password with live
  sessions, and an admin could reset any account — taking it over, since later
  writes are attributed to the target — with nothing on the append-only trail.
  The hash write, the revocation that rotation forces, and the event now commit or
  roll back together, and the password and its hash never reach the trail.
- The automation engine's per-firing idempotency guard can no longer be forged
  from a client run-id header. A rule's firing run id is predictable
  (`automation:rule-N:event-M`) and the guard treats any activity row carrying it
  as proof the firing already happened; client `X-Athena-Run` values were stored
  verbatim, so a write-scoped client could pre-stamp that id and silently suppress
  the rule. The request edge now drops a client run id in the reserved
  `automation:` namespace (the engine still mints those ids in-process); forking a
  child run from an automation run is unaffected.
- Pausing an account now also freezes its stored idempotency receipts. The
  idempotency middleware previously authenticated by credential liveness alone
  and served stored replays without reaching the identity-layer pause gate, so a
  paused agent credential could still read completed mutation responses for up
  to the receipt TTL; `paused_at` was also missing from the authorization-
  revision fence triggers. A paused account's keyed request now skips
  claim/replay entirely and receives the same audited 403 refusal as its other
  actions, and any pause-state flip bumps the global authorization revision
  (migration 0061), permanently fencing pre-pause receipts even after resume.
- Page label attach/detach is now an audited-atomic command
  (`page_commands.attach_page_label` / `detach_page_label`): the join write and
  its `page_labeled`/`page_unlabeled` event commit or roll back together, where
  they previously committed separately and a crash between them could label a
  page with no trail entry. REST and the browser call the same command; MCP
  reaches it through REST. This was the last Mentor write listed as
  command-migration debt.
- Fleet-board moves now submit the card's canonical issue ETag and fail closed
  when the board is stale, preserving the newer status and showing an explicit
  refreshed-board conflict notice in both HTMX and no-JS flows.
- Saved-filter assignee ids now reject invalid types and values outside SQLite's
  integer range before persistence; malformed JSON, non-object JSON, unknown keys,
  and invalid stored criteria fail closed instead of widening the query or raising
  an overflow while running it.
- Searching within a saved filter now preserves the filter's own title/body text
  constraint instead of replacing it with the ad-hoc query.
- Attachment publication now uses a private same-directory stage, file and
  directory fsync, and atomic replacement before one metadata-plus-audit commit.
  Audit, notification, run-binding, write, and commit failures roll back and
  attempt blob cleanup; a cleanup failure is surfaced alongside the primary error
  for reconciliation. Deletion commits metadata plus audit before observable
  post-commit unlink. Downloads open regular blobs through descriptor-anchored,
  no-follow paths, and hard page delete
  attempts each blob/link/search cleanup independently.

## 0.1.0a1 development milestone (untagged) — 2026-07-18

### Added

- AGPL-3.0-only licensing and package metadata.
- Contributor and security policies.
- A bounded peer-review guide and an explicit command-migration inventory.
- Transparent documentation of Athena's AI-assisted development process.
- A safe, loopback-only seeded demo command for a five-minute product tour.
- A pull-request template that records scope, verification, risks, and AI help.
- Atomic, audited application commands for the credential/privilege/content
  writes that previously split mutation from audit (or recorded nothing):
  dependency links, user role/agent-flag changes, user creation, API-token
  mint/revoke, webhook lifecycle, SSO identity link/unlink, automation-rule
  lifecycle, and issue/page comment create/edit/delete — each write and its
  activity event now commit or roll back together.

### Changed

- Reframed the README around the operator loop, a fast demo, architecture
  evidence, and honest alpha boundaries.
- Moved agent credential authorization into the command boundary as defense in
  depth; REST and web adapters remain early gates.
- Advanced package metadata to the `0.1.0a1` review-candidate line.

## 0.0.1 development milestone (untagged)

Initial local-alpha development line: Aegis issues, Mentor documentation,
cross-links, scoped agent access, MCP, activity/run lineage, portability,
webhooks, automation, OIDC, and operational tooling.
