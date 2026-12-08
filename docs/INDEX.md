# Docs index — one line per document

Sixty-odd documents is too many to skim and too few to search well. This page
is the map: one honest line each, grouped by the question you arrived with.
When a one-liner and the document disagree, the document wins — fix the line.
Every document under `docs/` is reachable from here — listed by name, or inside a
directory listed below with its rule — and every link resolves;
`tests/test_docs_index.py` fails otherwise.

## Start here

| Doc | One line |
|---|---|
| [VISION.md](VISION.md) | The north star — mission control for a one-person agent fleet — and the five steering rules every change is measured against. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | The design of record: what we're building and why, for anyone (human or agent) joining later. |
| [../AGENTS.md](../AGENTS.md) | How we build in this repo: the cardinal rule, module lanes, the gate, branch/PR contract. Read before writing. |
| [QUICKSTART.md](QUICKSTART.md) | Two honest install paths: a disposable demo, or the instance you keep (bootstrap admin, onboard your agent). |
| [OPERATIONS.md](OPERATIONS.md) | The operator runbook: deployment gate, env vars, health, logs, startup refusals, upgrade, first-user bootstrap, API token minting/scopes/revocation. |
| [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md) | Keeping the instance's data and getting it back: storage integrity, growth and retention, the matched recovery bundle, restore, and the three exports. |
| [API_CALLERS.md](API_CALLERS.md) | For a script or agent calling REST directly: delegation pickup, claiming and yielding, durable retry keys, guarded issue edits. |
| [GLOSSARY.md](GLOSSARY.md) | The shared terms (account, seat, claim, lease, run, approval, …) and every word in an MCP tool name, each with what it is not the same as and its owner, plus the link to the decision records. Served by `athena-mcp` as `athena://docs/glossary`. |

## Working as an agent (the product surfaces)

| Doc | One line |
|---|---|
| [AGENT_GUIDE.md](AGENT_GUIDE.md) | One page for an agent at session start: orient, find work, claim, show progress, complete or hand off, and what never to do. Served by `athena-mcp` as `athena://docs/loop-guide`. |
| [AGENT_BOOT.md](AGENT_BOOT.md) | The canonical seat-boot block for an agent's rules file, the wiring check, and the sqlite escape-hatch policy. Served by `athena-mcp` as `athena://docs/boot-block`. |
| [AGENT_API.md](AGENT_API.md) | **Generated** map of every MCP tool to its required scope and the REST call(s) behind it — regenerate, never edit. |
| [ANSWER_GLOSSARY.md](ANSWER_GLOSSARY.md) | **Generated** from the answers' own constants: the fixed explanations lean desk and work-context answers leave out, by schema and key path. Served by `athena-mcp` as `athena://answers/glossary` and at `GET /agent/glossary`. |
| [DESK.md](DESK.md) | `GET /desk` / `my_desk()` — who you are, what is asked of you, what you hold, what changed: one bounded read. |
| [OFFICE.md](OFFICE.md) | The cubicle inside the desk: one chair per agent, fenced paths, checkout hint. |
| [WORK_CONTEXT.md](WORK_CONTEXT.md) | The bounded read packet for one issue: the issue, neighbours, blockers, runbook — prefer it over five separate reads. |
| [PROJECT_BRIEF_SPEC.md](PROJECT_BRIEF_SPEC.md) | The compact visible project briefing: section counts, clipping, historical reports and visibility/authority limits. |
| [ATOMIC_PICKUP_SPEC.md](ATOMIC_PICKUP_SPEC.md) | Atomic ready-work selection and acquisition, account-wide pickup guard, project filter and historical retry receipts. |
| [COORDINATION_RELIABILITY_SPEC.md](COORDINATION_RELIABILITY_SPEC.md) | The accepted review-and-implementation spec for trustworthy coordination views at revocation, expiry, concurrent-write and bounded-list edges. |
| [EVIDENCE_MANIFEST.md](EVIDENCE_MANIFEST.md) | When freezing or reviewing evidence: versioned documentary bindings through existing attachments and references, never approval. |
| [DOCUMENTARY_READER.md](DOCUMENTARY_READER.md) | The local prototype reader for evidence manifests (`scripts/documentary_review/`): what it checks, and that it is outside the server, MCP and any adoption. |
| [CONTINUATION.md](CONTINUATION.md) | When resuming or encountering clipped evidence: select the smallest new delta and recover exact bytes or report PARTIAL. |
| [CAPABILITY_BASELINE.md](CAPABILITY_BASELINE.md) | Before adopting a source feature: distinguish source presence, dated observations and unknown live capability. |
| [QUERY.md](QUERY.md) | The work query language (GitHub-shaped, not Jira) — same syntax in the search box, REST, and saved filters. |
| [RUNS.md](RUNS.md) | Runs are a projection of the append-only activity log: begin, tag writes, heartbeat, replay, lineage. |
| [RUN_CONTROLS.md](RUN_CONTROLS.md) | Steering a live run by recorded request — between "let it run" and the blunt levers. |
| [RUN_LEARNINGS.md](RUN_LEARNINGS.md) | Closing the Trust/Learn loop: corrections feed back into Mentor as durable context agents read next time. |
| [WORKERS.md](WORKERS.md) | The worker registry and the cooperative kill: proving a *process* exists, beyond user + token + run. |
| [AGENT_BUDGETS.md](AGENT_BUDGETS.md) | Durable per-agent budgets — the "bounded" leg of attributable/reversible/bounded. |
| [APPROVALS.md](APPROVALS.md) | Human-in-the-loop gates on risky action kinds — the operator's Intervene step. |
| [ANSWERABILITY.md](ANSWERABILITY.md) | Asks and answers per agent, deliberately never a score. |
| [ACTIVE_WORK.md](ACTIVE_WORK.md) | Which agents hold which leases right now, with the evidence behind each claim. |
| [DISPATCH.md](DISPATCH.md) | Handing work to an external executor (Icarus): control plane here, execution fleet there, no shared store. |
| [FLEET_METRICS.md](FLEET_METRICS.md) | Fleet throughput metrics — the first accepted vertical slice. |
| [RUNTIME_RECIPE.md](RUNTIME_RECIPE.md) | Wiring a real agent runtime (MCP config, token) to close the operator loop — Athena ships no runtime on purpose. |
| [CONDUCTOR_RECIPE.md](CONDUCTOR_RECIPE.md) | A member conductor coordinates architect, builder and independent reviewer accounts through existing scoped tools, with explicit ownership and evidence. |
| [CLOSEOUT_RECIPE.md](CLOSEOUT_RECIPE.md) | Completing a claim: the optional reported completion, usage and exact-version submission grammar, and how to inspect closeout debt before acting. |
| [REVIEW_REQUEST_SPEC.md](REVIEW_REQUEST_SPEC.md) | Named review requests, pickup, fulfillment and recovery after candidate replacement. |
| [REVIEW_QUEUE_SPEC.md](REVIEW_QUEUE_SPEC.md) | Exact-version submissions and linked reviews, bounded queue/history, visibility and authority boundaries. |
| [../examples/desk_loop.md](../examples/desk_loop.md) | A prompt you can hand an agent verbatim: desk → claim one thing → work → learn → put it down. |

## The knowledge module (Mentor)

| Doc | One line |
|---|---|
| [EDITING.md](EDITING.md) | Editing and leaving: drafts, versions, and never losing a keystroke. |
| [EMBEDS.md](EMBEDS.md) | Live embeds — a fenced block on a page renders real issues at view time. |
| [GRAPH.md](GRAPH.md) | The link graph behind `[[wikilinks]]` and `[[ATH-12]]` refs, and what reads it. |
| [OUTGOING_LINKS_SPEC.md](OUTGOING_LINKS_SPEC.md) | How a reader's outgoing links are resolved, ordered and measured. |
| [BACKLINKS_SPEC.md](BACKLINKS_SPEC.md) | Which sources appear under “Referenced by” on an issue or page, and how its read cost is measured. |
| [RUNBOOK_LINK_IDENTITY_SPEC.md](RUNBOOK_LINK_IDENTITY_SPEC.md) | Saved `[[Title]]` links bind to the page they resolved to, so a rename or a reused title never retargets them. |
| [PLAYBOOKS.md](PLAYBOOKS.md) | Docs that *start* work: a page that files the issues it describes. |
| [SUBSCRIPTIONS.md](SUBSCRIPTIONS.md) | Watches and notifications: subscribing your inbox to a target. |
| [PLANNING.md](PLANNING.md) | The timeline and live rollups drawing sprints and typed dependencies together. |

## Trust, audit, and safety

| Doc | One line |
|---|---|
| [TRAIL_INTEGRITY.md](TRAIL_INTEGRITY.md) | The hash chain over the activity log — tamper-evidence for the append-only trail. |
| [UNDO.md](UNDO.md) | Undo by compensation: reversing agent writes without mutating an append-only history. |
| [EXCEPTION_SURFACES.md](EXCEPTION_SURFACES.md) | The attention rollup and security signals — surfacing decisions, not noise. |
| [WORKFLOW_GATES.md](WORKFLOW_GATES.md) | The opt-in blocked-issue close policy (off by default). |
| [AUTOMATION_SCHEDULES.md](AUTOMATION_SCHEDULES.md) | Scheduled automation rules: trigger types, occurrence state, firing history. |

## Building and releasing Athena itself

| Doc | One line |
|---|---|
| [AI_DEVELOPMENT.md](AI_DEVELOPMENT.md) | How this repo is itself developed with AI agents, and what that provenance looks like. |
| [PERFORMANCE.md](PERFORMANCE.md) | Hot paths: the seeder and benchmark at three workspace sizes, [PERFORMANCE_MEDIANS.json](PERFORMANCE_MEDIANS.json), where the 10,000-issue medians are recorded (none yet), the plan and work tests the gate holds instead of timings, and where the bounds do not hold. |
| [COMMAND_MIGRATION.md](COMMAND_MIGRATION.md) | The one-command-owns-each-write migration: target shape, debtor list, how to pay debt down. |
| [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) | "Phosphor Ink" — the visual and IA system; read before touching `styles.css` or a template. |
| [TOKENS.md](TOKENS.md) | **CSS design tokens** (every value in `styles.css` §1) — *not* API tokens; those are in QUICKSTART.md and OPERATIONS.md. |
| [DOCKER.md](DOCKER.md) | Running Athena in a container under the same fail-closed deployment gate. |
| [FORGE.md](FORGE.md) | Commits, branches, and PRs visible from the work item that caused them. |
| [RELEASE_READINESS.md](RELEASE_READINESS.md) | The evidence behind `0.1.0a1` — a checklist, not a production claim. |
| [ROADMAP.md](ROADMAP.md) | Where Athena stands and what comes next, in order: prove it, cut by the evidence, then choose. One page; the August ledger of what was built is in `plans/archive/`. |
| [PRUNE_LEDGER.md](PRUNE_LEDGER.md) | What we cut and why — VISION.md's "cut or reshape" rule, made visible. |
| [DECISIONS_PENDING.md](DECISIONS_PENDING.md) | The briefs for three operator decisions, all decided 2026-11-26 and kept as the reasoning. |

## Subdirectories

| Path | One line |
|---|---|
| [decisions/](decisions/) | Dated decision records with their accepting sources; [its README](decisions/README.md) indexes every record. |
| [plans/](plans/) | What is planned and what was: the pilot (`PILOT.md`) and the build-brief template are live; `reports/` holds each push's dated report, the newest being the third review and its ranked list; `archive/` holds the 14 finished specifications and guides, kept for the record and not to be worked from; listed as a directory, not file by file. |
| [research/](research/) | Roadmap research notes feeding future work; listed as a directory, not file by file. |
| [evidence-convention/](evidence-convention/) | The inert evidence-manifest schema and its fictional examples and samples, read by EVIDENCE_MANIFEST.md and DOCUMENTARY_READER.md; listed as a directory, not file by file. |
| [assets/](assets/) | Images used by the docs (the operator-loop diagram); listed as a directory, not file by file. |

## Looking for something that isn't where you expected?

- **API bearer tokens** (minting, scopes, revocation): [QUICKSTART.md](QUICKSTART.md) path B and [OPERATIONS.md](OPERATIONS.md) — not [TOKENS.md](TOKENS.md), which is CSS.
- **The REST routes**: `/openapi-agent.json` is the REST surface an agent
  token can call (with the scope, headers and refusal body each operation
  takes), `/openapi.json` (browse at `/redoc`) the whole app's document,
  browser routes included and none of the headers Athena enforces, and
  [AGENT_API.md](AGENT_API.md) maps MCP tools to scopes and routes; `/aegis/*`
  browser paths are session+CSRF web routes, *not* the API an agent token can
  call.
- **How to contribute code**: [../AGENTS.md](../AGENTS.md), not this folder.
