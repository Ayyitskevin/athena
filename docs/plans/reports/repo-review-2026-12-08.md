# Athena after the engagement: review round 3

Date: 2026-12-08. Reviewed: `main` at `8c36a32`. Compared with `99a0286`
(2026-11-19), the commit the first review graded, so the numbers cover the 64
pull requests #466 to #529.

This is a reviewer's check of where the repository stands and a ranked list of
what to do next. It measures first: every claim below names a count, a run or
a file, and [the method](#method-and-what-was-not-checked) says how each was
taken and what was not checked. Item IDs begin `Z`.

## Verdict

The engineering is good and the product question is open.

- **As code, about 8 out of 10.** 7,428 tests pass in 8 minutes, coverage is
  93%, 97% of functions annotate every parameter, there are no skipped tests
  and no TODOs, and a wider lint rule set found nothing alarming.
- **As a product bet, about 5.** In the only controlled comparison, Athena
  lands the same work as a shared folder at 1.35 times the price, and nothing
  measured so far shows it winning. The repository holds no evidence of real
  use since an August snapshot of 64 issues.
- **The trend is the risk.** The source grew by a third in 17 days against a
  vision that says "leanness is the moat". Each change had a stated reason,
  and together they added 15 lines for every line removed.

The next step is not another feature. It is real use, a tag, and a cut.

Grades for what this review measured, beside round 2's
([`repo-review-2026-11-22-round2.md`](repo-review-2026-11-22-round2.md)).
Security, data, the browser pages and performance were not re-graded.

| | Round 2 | Now | Why |
|---|---|---|---|
| Tests | 8.5 | 8.5 | 1,657 more tests and none skipped; one is flaky (B5) and one reads the live checkout (B4) |
| CI and gate | 8 | 7.5 | The gate takes about a third of the time it did; the inner loop runs everything (B3) and scheduled failures go unseen (B6) |
| Architecture | 8 | 7.5 | Layering is sound (D3); five functions are overloaded (D1) and untyped answers lose fields (B1, D2) |
| Craft | 8 | 8 | Typed, linted, no TODOs; a wider rule set found nothing unsafe |
| Documentation | 8 | 7 | Accurate where a test executes it; 282,000 words, a stale roadmap, history in the wrong places (C4, E2) |
| Release | not graded | 5 | Never tagged; the owner's checklist is four months old (E1) |
| Size discipline | not graded | 5 | C1 to C3 |
| Product evidence | not graded | 5 | A1 to A5 |

## What the engagement changed

| | 2026-11-19 | 2026-12-08 | Change |
|---|---|---|---|
| Source lines (`src/`) | 79,113 | 106,248 | +34% |
| Test lines | 117,410 | 186,585 | +59% |
| Script lines | 9,512 | 15,250 | +60% |
| Documentation lines (`docs/`) | 16,560 | 28,504 | +72% |
| Lines added and removed | | 140,685 and 9,427 | 15 to 1 |
| Tests | 5,771 (11-22) | 7,428 | +29% |
| Local product gate | 34:54 (11-28) | 13:06 after K1; its tests now take 8:18 | |
| MCP tools | 146 (11-25) | 126 | −20 |
| Routes | 417 (11-25) | 425 | +8 |
| Tables | 73 (11-25) | 76 | +3 |

Of the 106,248 source lines, 73,157 are code. Docstrings are 15,016 lines,
comment lines 6,063 and blank lines 12,012.

What the measured work bought, from the raw runs
([`x1-runs.csv`](../../../evals/measured/results/x1-runs.csv), Sonnet seats
with hooks):

| X1, one week of Tally | Runs | Issues passing | Seat | Operator | Total |
|---|---|---|---|---|---|
| Shared folder | 5 | 40 of 40 | $1.08, 64 calls | $1.00, 21 calls | $2.07 |
| Athena, baseline | 3 | 22 of 24 | $1.54, 133 calls | $1.80, 77 calls | $3.33 |
| Athena, round 2 | 6 | 45 of 48 | $1.30, 88 calls | $1.82, 72 calls | $3.12 |
| Athena, round 3 | 3 | 23 of 24 | $1.33, 94 calls | $1.35, 54 calls | $2.69 |
| Athena, round 4 | 8 | 63 of 64 | $1.36, 88 calls | $1.45, 57 calls | $2.80 |

The cost of a week fell 16%, from 1.61 to 1.35 times the folder's. That gain
is real: seat calls fell by a third and operator calls by a quarter.

## Findings

### A. The product question is open

**A1. Athena has not beaten a folder on anything an operator can see.** The
same work lands in both conditions. Athena costs 1.35 times as much in X1 and
1.4 times in X5, the messier week ($3.98 against $2.83, five runs against
two). The one quality difference goes the wrong way: `delete` was built wrong
in 7 of 21 Athena runs before P5 and 1 of 8 after, and in none of 8 folder
runs.

**A2. The experiments so far cannot show Athena's case.** Every run used two
or three well-behaved agents on 8 to 12 issues. The folder's agents honoured
the approval, the steer and the blocker order every time, so enforcement never
mattered. Athena's two observed advantages were under failure: a push that got
a question answered within a minute, and a ready lane that stopped a dying
agent from holding three issues. Nothing has tested an agent that ignores the
rules, a larger fleet, or work that spans weeks.

**A3. The gains were tuned on the test.** M, N and P requirements were each
derived from transcripts of the Tally workload and then re-measured on Tally.
X5 uses the same codebase. There is no held-out workload, so some of the 16%
may not transfer.

**A4. One headline number was optimistic.** Round three reported the operator
at about $1.35 from three runs. All eleven runs since P1 to P4 give $1.42,
which is 1.4 times the folder and not 1.3. X5 has not been re-run since round
two.

**A5. There is no real use.** The prune ledger's August snapshot (64 issues,
93 events) is the last evidence of a live instance. The pilot kit merged on
2026-11-30 and the pilot has not started. The 64 pull requests of this
engagement were planned in specification files and a session's task list, not
in Athena.

### B. Defects found in this review

**B1. REST response models silently drop fields the code returns.** This is
the bug that hid P5's opening. A probe run over the whole suite found 95
dropped fields on 43 endpoints:

| Kind | Fields | Endpoints |
|---|---|---|
| Written for the reader, never delivered | 36 | 19 |
| Internal columns the model strips | 20 | 14 |
| Undeclared, and null in every test | 39 | 20 |

Two were confirmed by reading the code:

- `GET /security/counts` reports four of the six refusal counters.
  `login_throttled` and `removed_account_refused` are counted and dropped.
- `GET /delegations/me`, which the live MCP tool `list_my_delegated_work`
  reads, drops `issue_etag`, `how_to_claim`, `next_after_complete`, `runbook`
  and `complete_does_not_close_issue`. The desk carries all five for the same
  rows, because the desk has no response model.

Seven of the 36 duplicate a value the answer already carries (`project_key`
beside `key`). The other 29 need a decision each, among them `status_category` on issue
lists, a seat's `id`, `replay_export_command`, `observed_at`, `run_id`, and
what `assign_issue_to_seat` says about the radio.

**B2. A user's password hash travels in every user record.** `users.get_user`
selects every column, and ten routes in `core/users_api.py` return a record
that still holds `password_hash`. Only the response model removes it. About
25 routes answer JSON with no response model, the desk among them, so one of
them embedding a user record would publish the hash. None does today: a
second probe searched every response body in the suite, about 37,000 of them,
and found no password or token hash. The risk is the next route, not a
present leak.

**B3. The fast inner loop is not fast.** `scripts/test_map.json` was recorded
on 2026-11-25, 38 source commits and 45 test files ago. Replaying the last 36
merges that touched `src/` through the selector, 30 ran the full suite. The
other six selected 33 to 340 of 496 test files. `ready_queue.py`,
`comments.py` and `core/tokens.py` each force the full suite alone, because
they reach a module added after the map was recorded. The weekly `Test map`
job failed its last scheduled run, on 2026-12-03, and nothing acted on it.

**B4. One test reads the live checkout.**
`test_version_reports_the_running_checkout_without_opening_the_database`
compares the app's commit with `git rev-parse HEAD` at test time. A commit
made while the gate runs fails it, which happened on the P5 gate.

**B5. One test is flaky, and has failed `main` twice.**
`test_a_killed_benchmark_leaves_no_server_and_no_scratch` failed the push run
of `cd54867` (2026-11-25) and the weekly run of 2026-12-07, both with
`ProcessLookupError`. Its helper `_alive` reads `/proc/<pid>/stat` and catches
`FileNotFoundError`, and a process that exits between the open and the read
raises `ProcessLookupError` instead. Catching `OSError` fixes it.

**B6. Scheduled CI fails quietly.** Nothing told anyone about the weekly
failure above or the test map's. On `main`, 47 of the last 50 push runs
passed: the flaky test, 30 new advisories against a pinned tool, and a broken
packaged home page after #524.

**B7. Pinned Python dependencies are not watched.** Dependabot covers GitHub
Actions only. The last two lock refreshes (`httpx2`, `filelock`) each began
with a red audit.

### C. Size against the vision

**C1. Nothing limits growth.** `scripts/surface_counts.toml` makes every
addition say what it earns, and every addition did. It has no ceiling. The
result is 425 routes, 126 tools, 76 tables, 72 `ATHENA_*` settings, 16
commands and 102 migrations for "one operator, zero ops".

**C2. Parked is not removed.** The five parked subsystems are still 4,656
source lines and 7,063 test lines, built and tested on every run. Parking
them added 375 source lines and removed 36.

**C3. A change costs three times its size.** Over the last 25 merges, each
source line came with 1.6 test lines and 0.6 documentation lines. P5 was 57
source lines, 143 test lines, 89 documentation lines and edits to byte
ceilings. 107 of 496 test files read the documents, so a wording change can
fail a test far from the code. (107 is the count of test files that name a
document.)

**C4. Records are kept in the wrong place.** Three ceiling files hold 50 KB of
change history inside JSON `note` strings. About 440 source lines cite a
requirement or decision ID, and 47 cite a study. Comments that tell history go stale when
the specification is archived.

**C5. An agent pays for the surface before it works.** The seat profile's tool
listing is 33.9 KB and the operator's is 77.9 KB, about 19,000 tokens a
session.

### D. Structure

**D1. Five functions hold too much.** 3,406 functions have a median of 15
lines, which is healthy. The exceptions:

| Function | Lines | Branch points |
|---|---|---|
| `main.create_app` | 719 | 70 |
| `middleware.__call__` | 381 | 57 |
| `issue_narrative._build` | 342 | 56 |
| `issue_commands._update_issue` | 268 | 63 |
| `lease_commands.complete_claim` | 224 | 53 |

80 functions are over 100 lines and 31 take more than ten parameters. Nothing
in the gate measures this.

**D2. Payloads are untyped at the source.** About 1,000 functions return a
bare `dict`. The models that describe an answer live in another module and nothing
ties the two together, which is how B1 happens. The most-read agent answer,
the desk, has no model at all.

**D3. The layering is sound.** The import graph has five small cycles, the
largest of five modules inside `mcp/`. The median module reaches 22 others.
This does not need work.

### E. Release and housekeeping

**E1. Nothing has ever been released.** There are no tags and no releases.
Issue #324, the owner's checklist for `0.1.0a1`, has been open since
2026-08-01. 187 changelog fragments wait for it.

**E2. Two top-level documents are stale.** `ROADMAP.md` was last changed on
2026-08-28. Its opening goal (the good parts of Jira, Confluence, Obsidian
and Notion in one tool) is wider than `VISION.md`, which says to stay lean and
lists what to refuse. `docs/plans/` holds 123,000 words
of finished specifications beside the live ones. `OPERATIONS.md` is 19,000
words.

**E3. Only Python 3.12 is supported or tested** (`>=3.12,<3.13`).

**E4. 320 branches are on the remote.**

### F. Process

**F1. No one reviews.** Of 231 commits in the period, 166 are the agent's. 11
sampled pull requests had no review between them, and the median pull request
merged 15 minutes after it opened. The gate is thorough, and B1 passed it
through several pull requests. An independent security review did happen once
(#524) and found real defects.

**F2. Nine specifications in 17 days.** Most closed with an acceptance run.
One removed anything: the operator specification retired 22 tools.

## Where the repository should go

Stop building and find out whether Athena earns its size. In order:

1. **This week: repair, tag, start.** Fix section B, tag `0.1.0a1`, and begin
   the pilot on real work. Add no features.
2. **During the pilot: measure Athena's own case.** Run the two experiments in
   Z4. They are the first that could show Athena beating a folder.
3. **After the pilot: cut by its evidence.** Delete what nobody reached for.
   A target worth setting before the data arrives: under 100 tools, the
   operator listing under 40 KB, and source code no larger than today.
4. **Then choose.** If enforcement or scale wins in Z4, invest there. If
   nothing wins, Athena is a well-made personal tool: keep it small, and stop
   spending on it.

## The list

Size: S is hours, M is a day or two, L is several days. "Owner" needs Kevin;
"agent" does not.

### Prove it before building more

| ID | What | Why | Size | Who |
|---|---|---|---|---|
| Z1 | Freeze features until the pilot reports | C1, F2, A1 | none | owner |
| Z2 | Start the pilot (`PILOT.md`) | A5 | S to set up | owner |
| Z3 | Tag `0.1.0a1` and close #324 | E1 | S | owner |
| Z4 | Two experiments against the folder: an agent that breaks the rules (pushes before approval, edits outside its claim), and a fleet of six or more on 30 or more issues with two crashes | A2 | L | agent |
| Z5 | A held-out workload that is not Tally, run on the baseline tree and on `main` | A3 | M | agent |
| Z6 | Re-run X5 on `main`; restate the operator's cost from all eleven runs | A4 | S | agent |

### Fix what this review found

**Built on 2026-12-08, the day of the review.** What each came to:

- **Z7:** 20 of the 95 dropped fields are fixed where they were made. The
  security counters and a delegated row's `issue_etag` are sent. The other 75
  are listed with a reason each in `tests/response_fields.toml`. One was worse
  than B1 says: `GET /security/events` answered 500, not a short list, once
  either newer kind of refusal was on the trail. `status_category` on issue
  lists was left for the owner, who chose on 2026-12-08 to send it. Every read
  of an issue now carries it (the list, the single read, the sub-issues), which
  leaves 73 listed. Measured, it costs 25 bytes a row, not the 30 guessed here.
- **Z8:** `tests/response_fields.py` fails the test that drops an unlisted key.
- **Z9:** done as written. No answer had carried a hash.
- **Z10:** the map is regenerated and a module it does not know fails a test.
  The same 36 merges now run the full suite 22 times (30 before) and select a
  subset 14 times (6 before). The subsets are still large, a median of about
  350 of 501 test files, because the core modules are run by most tests. A
  fast inner loop needs more than a fresh map.
- **Z11 to Z14:** done as written. Z14 is a daily run of CI's own audit steps,
  not Dependabot, which would rewrite locks that are refreshed by a recorded
  procedure.

| ID | What | Why | Size | Who |
|---|---|---|---|---|
| Z7 | Deliver or delete each of the 36 dropped reader fields, starting with the security counters and delegated work | B1 | M | agent |
| Z8 | A test-mode guard: an answer with a key its model lacks fails, unless the key is on a short internal list | B1, D2 | S | agent |
| Z9 | Select `password_hash` only where a password is checked | B2 | S | agent |
| Z10 | Regenerate the test map, and fail a pull request when the map is older than the modules it maps | B3 | S | agent |
| Z11 | Make the `/version` test compare with the commit read at start | B4 | S | agent |
| Z12 | Catch `OSError` in the flaky test's `_alive` helper | B5 | S | agent |
| Z13 | Send a failed scheduled run to the operator, or open an issue | B6 | S | agent |
| Z14 | Watch the pinned Python sets: Dependabot for pip, or a weekly refresh job | B7 | S | agent |

### Cut, on the pilot's evidence

| ID | What | Why | Size | Who |
|---|---|---|---|---|
| Z15 | Delete the parked subsystems the pilot never needed | C2 | M | owner decides |
| Z16 | A size budget in the gate: source code may not grow without an equal cut | C1 | S | owner decides |
| Z17 | Shrink the operator profile to the tools the pilot used plus the emergency set | C5 | M | agent |
| Z18 | Rewrite `ROADMAP.md`; move finished specifications to an archive; split `OPERATIONS.md` | E2 | M | agent |
| Z19 | Move ceiling history out of JSON notes into the changelog | C4 | S | agent |
| Z20 | Delete merged remote branches | E4 | S | owner |

**Built on 2026-12-08:**

- **Z16:** the surface check holds the lines of Python code under `src/athena`
  to `[budget]` in `scripts/surface_counts.toml`, set at that day's 74,844.
  Comments, docstrings and blank lines are not counted. Adopted when merged.
- **Z18:** `docs/ROADMAP.md` is one page. The August ledger and the 14 finished
  specifications and guides are in `docs/plans/archive/`. `OPERATIONS.md`
  (19,235 words) is three guides: it keeps running the instance (12,636), and
  `BACKUP_AND_RESTORE.md` and `API_CALLERS.md` take the rest.
- **Z19:** the 110 reasons are in `tests/CEILINGS.md`, word for word. "Into the
  changelog" was the wrong home: the changelog is for readers of a release.
- **Z17, built on 2026-12-09 at the owner's word, ahead of the pilot.** The
  operator profile is built on no other and carries 40 tools where it carried
  77; its listing is 39,081 bytes where it was 77,955. The evidence is the
  measured runs, not the pilot: in 29 Athena runs the operator's sessions made
  1,469 calls and used 17 tools. The profile is those, 19 levers for a bad
  day, and four tools those point at. Nothing was deleted: the other 37 are
  in `full`. Athena writes an answer's `next` for a seat, so a session is no
  longer pointed at a tool it does not carry: run against a live server, the
  operator's desk had named `claim_next_ready`. `PILOT.md` now has the pilot
  check the cut.
- **Z15, built on 2026-12-09 at the owner's word, ahead of the pilot.** The
  code of the five parked subsystems is deleted, with the parking that held
  it: automation rules, outbound webhooks, the graph view with the related
  routes and the mention finder, saved filters, and the sprint lifecycle with
  the timeline. Routes went from 425 to 368, tools from 126 to 108, and lines
  of code from 74,843 to 69,709; the budget came down from 74,844 to 74,500.
  What answered 410 now answers 404, and a removed tool answers `retired`. No
  migration was written: the 8 tables stay, with their rows. An issue keeps
  its sprint (placement, the board, the `sprint:` term, exports), since those
  were never parked, and deleting a project now takes its leftover sprints
  with it, because nothing else can remove one. The SSRF guard, the pinned
  POST and the signature that webhooks shared with dispatch, the operator push
  and forge sources are in `core/outbound.py`. Left for the owner: whether to
  drop the tables, and whether an issue's sprint goes too.
- **An issue's sprint went the same day, at the owner's word.** No route, tool,
  page or query term reads or sets it; a request that names one is refused 422
  rather than ignored. The column and the `sprints` table stay as data, a move
  to another project still takes an issue out of its sprint so an export stays
  importable, and a project's delete takes an issue elsewhere out of its
  sprints instead of refusing. Dropping the eight tables and the column waits
  for the pilot.
- **Z20 waits for the owner.** Of 320 remote branches, 293 are merged with
  their tip still the merged head.

### Structure, as the code is touched

| ID | What | Why | Size | Who |
|---|---|---|---|---|
| Z21 | Split the five functions in D1, with a complexity ceiling that only goes down | D1 | L | agent |
| Z22 | One typed model per agent answer, from which REST, MCP and the reference table are all built: desk and work context first | D2, C3 | L | agent |
| Z23 | Generate more documents from code and pin less prose with tests | C3 | M | agent |
| Z24 | Wider lint as ratchets: `B`, `S608` (232 sites, none unsafe on inspection), `RUF100` (33 unused) | craft | S | agent |
| Z25 | Test on Python 3.13 and 3.14 | E3 | S | agent |
| Z26 | Comments state what must hold, not which requirement asked for it | C4 | as touched | agent |

**Built on 2026-12-08:**

- **Z21, the ceiling only.** `tests/complexity_ceilings.toml` records the 17
  functions over a McCabe complexity of 20, as ruff counts it (the branch
  counts in D1 came from another measure and run higher). None may grow and no
  new function may pass 20. The splits themselves wait: each adds lines, and
  the budget of Z16 has no room until something is cut.
- **Z21, the splits, built on 2026-12-10** once the cuts had made room. The
  five functions in D1 are each a short sequence of named steps, in the
  order they ran, and none is over a complexity of 9: `create_app` (was
  45), the idempotency middleware's `__call__` (43), the narrative's
  `_build` (29), `_update_issue` (27) and `complete_claim` (27). Their lines
  leave `tests/complexity_ceilings.toml`, which now lists 11 functions. No
  behaviour changed; the code grew by 296 lines, to 69,828 of the 74,500
  budget.
- **Z22 and Z23 are not started,** for the same reason and because this
  section's heading means it: they are done where other work touches the code.
- **Z22, the desk first, built on 2026-12-10.** `GET /desk` is served through
  one model, `DeskOut`, which declares the desk's sections, each lane's bounds
  and the rows the desk builds itself, and carries other surfaces' rows as
  they built them. `GET /desk/ready` and `GET /office` are served through the
  same models as the desk's lanes, and `docs/DESK.md`'s field reference is
  generated from it. The bytes a reader gets did not change. Next: the rows
  each surface owns, typed by that surface and taken by the desk, and the work
  context's builder returning its model.
- **Z24:** `B`, `RUF100` and, for the runtime, `S310` are on. `S608` is held
  as a count per file in `tests/sql_string_sites.toml`. Turning on `S310`
  found that a sign-in provider's endpoints were not held to HTTPS; they are.
  The 33 unused suppressions counted here were 59 once the rules were on.
- **Z25:** the suite runs daily on 3.13 and 3.14 and passes on both, but for
  the release-evidence tests, which refuse an interpreter the wheel excludes.
  Two real differences on 3.14 were found and handled.
- **Z26:** a rule in `AGENTS.md`.

### Process

| ID | What | Why | Size | Who |
|---|---|---|---|---|
| Z27 | A second reader on every pull request over a set size: another model, or the owner weekly | F1 | S | owner decides |
| Z28 | An evidence rule: state the measure before the runs, report every run, keep one workload unseen | A3, A4 | S | agent |
| Z29 | One specification at a time, and each closes with something removed | F2 | none | owner |

**Written on 2026-12-08:** Z27 (over 400 changed lines under `src/athena`),
Z28 and Z29 are rules in `AGENTS.md`, with Z28's three in full in
`evals/measured/README.md`. Z27 and Z29 are adopted when merged.

## Method and what was not checked

- **Size, structure and history** come from `git`, Python's `ast` module and
  the repository's own scripts, run on `8c36a32`.
- **Measured runs** were recomputed from each run's `metrics.json`. The tables
  are now in [`evals/measured/results/`](../../../evals/measured/results/),
  because the raw runs existed only in a session's scratch directory.
- **The dropped-field probe** wrapped FastAPI's response serializer for one
  full run of the suite (7,428 passed) and compared each answer's keys before
  and after its model. It sees only what the tests exercise.
- **The hash probe** wrapped the test client for a second full run (7,428
  passed) and searched every response body for `password_hash`, `token_hash`
  or a stored hash. Its only matches were the secret a webhook or an event
  source shows once when it is created, which is intended.
- **The selector replay** ran `scripts/select_tests.py` over the files of each
  of the last 36 merges that touched `src/`. A single edit mid-work may select
  fewer tests than a whole merge does.

Not checked: security was not re-audited, no agent sessions were run for this
review, the browser pages were not walked, and most of the code was measured
and not read. The grades are judgements.
