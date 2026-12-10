# Release readiness evidence

This page records the evidence behind the `0.1.0a1` milestone. It is a checklist,
not a declaration that Athena is production-ready. The supported deployment
remains one Python 3.12 process/worker on a trusted local machine or tailnet;
direct public-internet, proxy-terminated, hostile multi-tenant, multi-process,
and HA use remain outside the security claim. The forge delivery route
(`POST /forge/{source_name}`) is hardened for untrusted signed input, but Athena
does not yet ship a supported public edge that makes it reachable from a
public forge; see [FORGE.md](FORGE.md).

Every count on this page (migrations, tools, tests, modules, coverage) is
what its dated entry measured at its evidence commit, not the present state.
For a database's present migrations, run `athena-doctor` on it; for the
packaged ones, count `src/athena/core/migrations/`.

## Decision

**Status: `HOLD` for a public production release; `PASS` for the local/tailnet
alpha the project actually claims to be.**

Re-affirmed 2026-12-10 for the `v0.1.0a1` tag (the first entry below), and
before that 2026-08-22 after the security-governance and runtime-provenance
baseline, and before that 2026-08-08 after the Final Sprint and depth cycle (the section
below), and before that 2026-07-31 after the Stage M–P expansion, the
adversarial review of the merged tree (grade 7/10 — see
docs/plans/archive/OPUS_REMEDIATION_GUIDE_ATHENA.md), the H-0/H-1/H-2 remediation waves, and the
release-candidate evidence hardening described below. The 2026-07-30
full-product gate passes locally at its named commit; the candidate evidence
section explicitly distinguishes its local draft rehearsal from pending hosted
verification. The remaining blockers below are **not waived by green tests** —
they are supply-chain, deployment-shape, and repository-settings items, and
accepting them is a human release owner's decision, not something a test can
make.

### 2026-12-10 release evidence (`v0.1.0a1`)

The code released as `v0.1.0a1` is `90bcaeeba5101639150f1b105b368c595fe81547`
(the #539 squash merge). The tag goes on the commit that lands this entry and
the assembled changelog, which changes no file under `src/`. Environment:
Linux, CPython 3.12.3, exact `constraints/ci-py312.txt` graph. Local evidence
time: `2026-12-10`.

The product gate (`scripts/gate.sh`) passed on a tree identical to that
commit's: the #539 head `d6876db`, whose tree `main` took unchanged. Every
stage ran and passed: dependencies, lint, format, typecheck (mypy over **275**
source files), imports, ownership, transactions, imported-at, styles, routes,
surface parity, surface counts, command debts and coverage. The suite counted
**7,019 passed**; line 95.01629% (32,087/33,770), branch 87.45075%
(8,878/10,152), combined 93.26761% (40,965/43,922), above every configured
floor (94.74/87.03/92.91), excluded lines exactly 2. At that commit the schema
is at migration **0102**, the app serves **368** routes, the MCP server
registers **108** tools, and the code is 70,125 lines of a 74,500-line budget.

Hosted verification: every check passed at `90bcaee` itself, including test,
audit and container, the four coverage shards, and the three CodeQL analyses.
The publish workflow re-checks test, audit and container at the tagged commit.

The release is GitHub-only. No sdist or wheel goes to PyPI and no container
image is published (decided 2026-11-26, [DOCKER.md](DOCKER.md)); Athena installs
from source at the tag. The `pypi` environment requires the owner's review, so
the tag's Publish run stops before any upload, and the owner rejects it.

Tagged 2026-12-10: the owner published the pre-release
[`v0.1.0a1`](https://github.com/Ayyitskevin/athena/releases/tag/v0.1.0a1) at
`f27e900` (the #540 merge, whose evidence is this entry), where hosted CI
passed every check. The tag's Publish run
([48662634131](https://github.com/Ayyitskevin/athena/actions/runs/48662634131))
passed its guard (version, ancestry of `main`, and test, audit and container
green at the commit), and the owner rejected its `pypi` deployment: nothing
was built for PyPI or uploaded.

The owner accepted the residual risks below, as they stand at `90bcaee`, on
[issue #324](https://github.com/Ayyitskevin/athena/issues/324#issuecomment-7590323736)
(written by Claude Code and posted at the owner's instruction). The repository
settings are as the 2026-08-22 baseline left them, except that branch
protection or a ruleset on `main` is still not configured.

### 2026-08-08 depth-cycle refresh

Twelve pull requests (#327–#338) merged between the 2026-07-31 baseline and
this entry: the Final Sprint (the desk orientation read, playbooks, space
subscriptions, workspace search, the field guide, browser If-Match forms),
scope-filtered MCP registration, command-owned authorization for the last
three trusting command families, nested playbook checklists, related-items
co-citation, and the issue draft store. Two security movements deserve
naming: a read-scoped token could start a playbook and advance the desk
cursor (both fixed with regression tests when the scope audit found them),
and `cryptography` was pinned up to 50.0.0 after PYSEC-2026-3552 turned the
CI audit job red at `dfa0a25` — exactly what that gate exists to catch. The
risk-acceptance list shrank by one: "authorization still in some transports"
is repaired, not accepted.

Evidence commit: `1e06ac393a99270a3a7b05302b85845eea14647d` (the #338 squash
merge). Environment: Linux, CPython 3.12, exact `constraints/ci-py312.txt`
graph. Local evidence time: `2026-08-08T07:00Z`.

The exact required gate passed at that commit: Ruff check and format check,
mypy over all **172** runtime modules, all three architecture checkers (172
import-contract modules; write ownership including the new
`issue_drafts`/`page_drafts` personal-state entries; imported_at guards), the
process smoke, and the full coverage-gated suite — **3,394 passed, 0
skipped**; line 92.93600% (20,287/21,829), branch 83.47431% (5,329/6,384),
combined 90.79502% (25,616/28,213), above every configured floor
(92.6/82.3/90.3), excluded lines exactly 2. At that commit the schema was at
migration **0074**, and the MCP server registered **124** tools on an unlimited
token and **58** on a read-scoped one (scope-filtered registration is
presentation — the REST layer remains the boundary).

Hosted verification during the cycle: run
[`31239730553`](https://github.com/Ayyitskevin/athena/actions/runs/31239730553)
passed both the test and audit jobs at `49fdb90` (the first full run after
the cryptography pin bump), and the #338 PR head `542bc00` passed all six
checks including the three CodeQL analyses (run
[`31241783889`](https://github.com/Ayyitskevin/athena/actions/runs/31241783889)).
Checklist item B1 — hosted CI green at the exact commit to be tagged — must
still be re-checked at tag time, not inherited from this entry.

### 2026-07-31 deployment-hardening baseline

The deployment hardening now on `main` narrows the supported runtime to an
executable contract rather than a runbook convention:
`athena-serve` permits only direct numeric loopback or explicit Tailscale binds,
preflights exact `Host` authorities and durable administrator recovery, refuses
legacy actor-header trust and bootstrap credentials during normal startup, fixes
Uvicorn to one worker with proxy-header trust disabled, and installs the same
socket/authority boundary outside all application work. It rejects oversized
requests before cookie-controlled SQLite work and requires the live logical
schema to equal the packaged migration result. Bootstrap is loopback-only,
rehearses migration on an in-memory copy before writing the real file, and
requires the first administrator to set a bounded password before the normal
launcher can succeed.

Implementation commit:
`1596270e408692760f01828fbd089bcb8fe1b78c`
(`codex/deployment-preflight-hardening`).
Environment: Linux, CPython 3.12.3, exact
`constraints/ci-py312.txt` graph in fresh venv
`/tmp/athena-deployment-gate.K9CbwR/venv`.
Local evidence time: `2026-07-31T08:26Z`.

The exact required gate passed: dependency check and freeze diff, Ruff check and
format check (374 files), mypy (149 source files), all three architecture
checkers, and 2,833 tests. Coverage was 92.76827% line
(17,446/18,806), 83.03030% branch (4,658/5,610), and 90.53080%
combined (22,104/24,416), above every configured floor. The one previously
documented FastAPI/Pydantic alias warning remains.

The sdist-derived wheel was verified from both the checkout and extracted source:
69 migrations, 4 static assets, 49 templates, the required console script, and
149 import-contract modules. After installation outside the checkout, it passed
the real two-lifecycle bootstrap/restart smoke and the 22-step HTTP field
exercise. Artifact SHA-256:

- sdist: `d622cfe47df1e6ef231dd2c2b33b37e0eec0130978f23f3efcec6ceab6f61d07`
- wheel: `a946bb1733b635ac44d17806e38b3545550b690fa5dcc2e05b1f25a9058793d5`

Independent architecture and adversarial reviews both returned `PASS` with no
blocking finding. The adversarial authority matrix found no parser acceptance
among 69,156 libc legacy-IPv4 forms and no mismatch across 18,294 accepted DNS
names checked against Node's WHATWG URL parser. Exact-head Actions run
[`30616489205`](https://github.com/Ayyitskevin/athena/actions/runs/30616489205)
then passed every required step on evidence commit
`ef1b91e82bf2b21bb2d9b47636dee4b2f32ff869` in 17m14s, including coverage
evidence upload, the sdist-derived wheel build/install, and the external wheel
boot. That historical run emitted one non-failing maintenance annotation because
the then-pinned `actions/upload-artifact` v4.6.2 revision declared a Node 20
runtime and GitHub forced it onto Node 24. The merged hardening uses the official,
signature-verified v6.0.0 commit
`b7c566a772e6b6bfb58ed0dc250532a479d7789f`, whose immutable `action.yml`
declares `node24`; the existing artifact name, path, missing-file policy, hidden
file inclusion, retention, and workflow permissions are unchanged. Exact
PR-head CI remains the behavioral proof for both the uploaded archive and the
absence of that annotation. That evidence does not authorize a public release.
The public-release decision remains `HOLD`: Athena cannot observe whether a
proxy, tunnel, NAT rule, container publication, or Tailscale Funnel exposes an
otherwise allowed listener.

## Candidate evidence gate (2026-07-31, draft)

The release-evidence draft makes the required test job a prerequisite for one
candidate job. That job creates a 32-distribution hash-verified evidence/build
environment, audits the toolchain itself, retains the existing 63-subject
CI/build/bootstrap input SBOM, and builds exactly one sdist plus one wheel from
that sdist with `build --no-isolation`. The job snapshots the sdist once before
extraction and carries its SHA-256 through bundle promotion. Bounded raw and
semantic archive inspection rejects unsafe, duplicate, noncanonical, oversized,
or excessively compressed members—including hidden tar control metadata—and
requires one correctly named sdist root. Its `PKG-INFO`, pinned setuptools build
configuration, and complete installable `src/athena` payload must agree with the
wheel.

Fresh Linux/CPython 3.12 base and `[mcp]` environments then install that exact
wheel under `constraints/ci-py312.txt`. Athena verifies byte-identical installed
wheel metadata, pip's `direct_url.json` wheel path and SHA-256, the recursively
evaluated installed dependency closure (including propagated dependency extras),
the constrained versions, and the absence of unrelated installed packages. In
the local clean-room rehearsal, the base profile contained 29 third-party
runtime distributions and the MCP profile contained 41. `pip-audit` reported no
known advisories for either exact set.

Athena creates one CycloneDX 1.4 document per runtime profile with the
application root bound to the wheel SHA-256 and dependency edges bound to the
verified closure. The final allowlisted candidate directory contains exactly
seven regular files: the sdist, wheel, input SBOM, two runtime SBOMs, candidate
manifest, and `SHA256SUMS`. Final verification rechecks the input SBOM, both
installed environments, both runtime SBOMs, the wheel's complete `RECORD`, and
every manifest/checksum identity. The SBOM retains the exact producer Python
patch as provenance while the standalone verifier accepts another canonical
CPython patch within the wheel's declared Python 3.12 range on the same
platform. Both candidate environments must match that verifier's implementation,
exact patch, and platform. CI then force-reinstalls the copied bundle wheel into
both environments and runs the standalone verifier against those environments
before the directory is uploaded.

This is branch-local evidence until hosted CI succeeds for the final draft-PR
head. It is not a release attestation: runtime downloads remain version-pinned
rather than artifact-hash-locked, the candidate assertions are unsigned, and no
tag, publication, provenance attestation, or first-party code scan exists.

## Evidence (2026-07-30, full-product gate)

This run supersedes the Stage L evidence (2026-07-26, quoted below for the
record) — the tree has since gained Stages M–P (query grammar, live embeds,
knowledge graph, forge integration), the adversarial-review remediation waves
H-0/H-1, and wave H-2's `POST /labels` duplicate-race fix.

Commit: `2ed40b29485758acb5b0e48c4db0d000aacc966b` (`kimi/wave-h2-docs-reconciliation`;
the branch adds the H-2 documentation reconciliation and the `POST /labels`
409-on-race fix in the working tree).
Environment: Linux, CPython 3.12.13, exact `constraints/ci-py312.txt` graph in a
fresh venv (`/tmp/athena-gate-venv`).
Local evidence time: `2026-07-30T15:47Z`.

### Required gate

```bash
.venv/bin/python -m pip check
.venv/bin/python -m pip freeze --exclude-editable \
  | diff -u constraints/ci-py312.txt -
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy src/athena
.venv/bin/python scripts/check_import_contracts.py
.venv/bin/python scripts/smoke_app.py
.venv/bin/python scripts/field_exercise.py
ATHENA_PYTHON=.venv/bin/python scripts/coverage.sh /tmp/athena-h2-coverage
# Then the sdist-derived wheel recipe in CONTRIBUTING.md.
```

| Check | Observed evidence | Status |
|---|---|---|
| Dependency metadata | `pip check`: no broken requirements | PASS |
| Dependency freeze | exact constrained freeze diff empty | PASS |
| Ruff lint | `ruff check .` passed | PASS |
| Ruff formatting | 368 files already formatted | PASS |
| Whole-runtime typing | mypy: no issues in 148 source files | PASS |
| Import contracts | 148 runtime modules, no forbidden dependencies | PASS |
| Required suite | 2,633 passed, 0 skipped (`-ra` reports none) — the Stage L suite plus Stages M–P, the H-0/H-1 regressions, and the `POST /labels` duplicate-race regression added in this wave | PASS |
| Coverage (enforced) | line 16,730/18,022 = 92.83098% (floor 92.60); branch 4,401/5,306 = 82.94384% (floor 82.30); combined 21,131/23,328 = 90.58213% (floor 90.30); 2 excluded lines | PASS |
| Process smoke | fresh database, no-data metrics/active-work contracts, packaged assets, bounded stop | PASS |
| Field exercise | 22 steps over real loopback HTTP against a real reference executor, from the checkout **and** from the extracted sdist | PASS |
| Test warnings | 1 warning, accounted for below | ACCOUNTED |

### Distribution

| Check | Observed evidence | Status |
|---|---|---|
| Artifact counts | exactly one sdist and one sdist-derived wheel | PASS |
| Wheel runtime manifest | verified from the checkout **and** from the extracted sdist: 69 migrations, 4 static assets, 49 templates | PASS |
| Import contracts from sdist | 148 modules, no forbidden dependencies | PASS |
| sdist helper completeness | `scripts/` **and** `examples/` present; the field exercise runs from the extracted tree | PASS |
| Installed-wheel external boot | wheel installed with no dependency breakage; `athena.__file__` resolved inside `site-packages`; process smoke passed from `/tmp`; constrained editable install restored with an exact freeze | PASS |

Artifact SHA-256 (this run):

- sdist: `636fd30c3984f058ceddc6cea73ebee2b9d50330728a0d92e5dc7efee8e2b947`
- sdist-derived wheel: `39277d80031f8395162b6ec00b19e4ce8114d28782023fd913ca2f5efb0dc877`

Artifact hashes are inputs to a build, not a supply-chain guarantee: nothing here
is signed or attested (see blockers).

One environment note, for honesty rather than alarm: the long-lived `.venv312`
development venv has **drifted** from the constrained graph (it carries extra
`mcp-types` and `opentelemetry-api` installs, and `uv pip freeze` normalizes
distribution names differently from `pip freeze`). The gate above was therefore
run in a fresh venv built exactly as CI builds it, where the freeze diff is
empty. Recreate stale development venvs rather than trusting them for evidence.

## Evidence (2026-07-26, Stage L — superseded)

Commit: `091528f4d7438cc359c288b7324dace88960f528` (`origin/main` at Stage L start;
this branch adds only the packaging fix and this document).
Environment: Linux, CPython 3.12, exact `constraints/ci-py312.txt` graph.
Local evidence time: `2026-07-26T19:42:51Z`.

### What this gate caught

The gate is not ceremony — running it found a defect that every prior stage's
green suite had missed. `MANIFEST.in` shipped `scripts/` but not `examples/`, so
the **source distribution carried `scripts/field_exercise.py` while omitting the
`examples/icarus_executor.py` it spawns**: the release gate was unrunnable from a
source distribution. Fixed on this branch, and pinned by a test that asserts
`MANIFEST.in` ships whatever directory the exercise spawns from. The exercise now
passes from an extracted sdist, which is the evidence recorded above.

The 2026-07-30 re-run caught no new defect — it exists because four stages of
code landed after the first run, not because the gate found something. The
defects found *between* the runs were found by the adversarial review and its
remediation waves (H-0/H-1, and H-2's `POST /labels` duplicate-race 500), each
with its regression test, not by re-running this gate.

### Accounted-for test warning

One warning, from a pinned third-party interaction, not from Athena. Observed in
the 2026-07-30 run as:

```
tests/test_agent_budgets.py::test_concurrent_writes_cannot_both_spend_the_last_unit
pydantic 2.13.4 / _generate_schema.py: UnsupportedFieldAttributeWarning
  The 'alias' attribute with value 'X-Athena-Actor' was provided to the
  `Field()` function, which has no effect in the context it was used.
```

FastAPI 0.139.0 declares `authorization: str | None = Header(default=None)` and
`x_athena_actor: str | None = Header(default=None, alias="X-Athena-Actor")` on
Athena's actor-resolution dependencies (`core/identity.py`); pydantic warns
because the alias reaches its schema builder attached to a union member, where
pydantic itself would ignore it. (Which of the two Header aliases the warning
names has varied between runs — at Stage L it was `authorization`; the mechanism
is the same.) **FastAPI, not pydantic, applies that alias**, and the behavior
is verified rather than assumed: bearer credentials resolve their agent, the
actor header resolves only when explicitly trusted, and an invalid bearer is
refused with 401, across the whole suite. The warning is recorded here instead
of being silenced with a `filterwarnings` entry, because suppressing it would
hide the same class of warning if it ever appeared on a field Athena does own.

## Operational and security evidence

| Area | Evidence | Status |
|---|---|---|
| Configuration | Strict booleans, finite/ranged numerics, known log levels, all-or-none OIDC; malformed configuration aborts startup | PASS |
| Supported deployment | Candidate `athena-serve` contract: direct local/tailnet bind policy, exact accepted-socket and `Host` boundary, fixed single-worker server settings, durable-admin recovery, installed two-process bootstrap/restart smoke, independent architecture/adversarial review, and exact-head Actions `30616489205` | PASS |
| Schema/readiness | 69 contiguous packaged migrations, exact applied prefix and SHA-256 ledger checks; deployment doctor/launcher additionally require exact logical-schema equality; bootstrap dry-runs migration before the real write; `/readyz` fails closed without leaking detail | PASS |
| Restore | Candidate `quick_check`, private stages, file/directory sync, atomic replacement, sidecar-cleanup rollback, retained recovery on double failure | PASS |
| Attachments | Private atomic publication, metadata+audit transaction, no-follow descriptor download, observable attempt-all cleanup, deterministic reconciliation | PASS |
| Exports | Private unique JSON stage, file/directory sync, atomic replace, bounded portability snapshot | PASS |
| Cache policy | Cookie/session/authenticated/download/mutation responses use private/no-store policy while preserving `Vary` | PASS |
| Lifecycle | Both background tasks are cancelled and awaited; non-cancellation failures surface | PASS |
| Egress | SSRF guard (scheme, address class, DNS pin, no redirects) on every outbound POST; private-address egress is opt-in per exact hostname via `ATHENA_EGRESS_PRIVATE_HOSTS`, empty by default | PASS |
| Forge inbound | Signature verified before the payload is parsed on a route that declares no body model; bad/missing signature and unknown source collapse to one 401 (unknown sources pay the same HMAC work); the anonymous per-IP limiter is charged before any source lookup or body read; a closed three-event vocabulary; landed events are imported history, excluded from undo, lifecycle facts, handoffs, assignee facts, fleet metrics, the attention rollup, security counters, and the automation event scan | PASS |
| Command ownership | Every durable write in the Aegis project surface has a command owner, and the once-trusting command families (issue-comment, mentor page/comment, event-source) now authorize inside their own transactions; the remaining debt is enumerated in [`COMMAND_MIGRATION.md`](COMMAND_MIGRATION.md) | PASS |
| Workflow permissions | Top-level CI `contents: read`; job permissions scoped; checkout credentials disabled | PASS |
| Direct action references | Every workflow `uses:` reference pinned to a full commit SHA; actionlint passes | PASS |
| Dependency/security scan | The 32-distribution hash-locked evidence/build toolchain audits itself; `pip-audit` scans the exact 63 CI/build/bootstrap inputs and the verified 29-package base / 41-package MCP third-party runtime closures; no ignores or soft pass | PASS (local draft) |
| GitHub security settings | Private vulnerability reporting, Dependabot security updates, secret scanning, and push protection were enabled when verified 2026-08-22. Branch governance remains weak: only `test` and `container` are required, administrator enforcement is off, approving reviews are zero, and no repository ruleset requires CodeQL. | PARTIAL |
| SBOM / signing / provenance | The gate retains the exact 65-component input SBOM plus base/MCP CycloneDX graphs rooted at the candidate wheel SHA-256; the candidate remains unsigned, unattested, unpublished, and does not represent a first-party code scan | PARTIAL |

### Python supply-chain evidence (2026-07-31)

A fresh Linux/Python 3.12 environment installed pip 26.1.2, `pip-audit` 2.10.1,
`build` 1.5.0, setuptools 83.0.0, and their transitive tool dependencies
exclusively from the repository's 32-distribution hash-locked requirement file.
`pip check` passed, the toolchain self-audit reported no known vulnerabilities,
and the application-input scan reported zero known vulnerabilities across
exactly 65 subjects: 63 CI dependency pins, pip, and the setuptools build
backend.

`scripts/check_supply_chain.py` independently verified that input CycloneDX 1.4
document against the complete normalized name/version set.
`scripts/check_wheel_evidence.py` then verified the exact sdist-derived wheel,
its installed base and MCP closures, and the corresponding 29- and
41-component third-party advisory results before creating the two
wheel-SHA-rooted runtime SBOMs and seven-file candidate bundle. The documents
remain point-in-time records: UUIDs and timestamps vary, and a later run may
correctly fail when PyPI publishes new advisory data.

## Remaining blockers and residual risk

These are the reasons the decision above is `HOLD` for public production. None is
resolved by a green test run.

- **Supply chain.** The repository now has a fail-closed advisory gate, an exact
  input SBOM, and candidate-wheel-bound base/MCP dependency evidence, but the
  application constraint graph and runtime downloads are version-pinned rather
  than artifact-hash-locked. The SBOMs and checksums are unsigned assertions;
  no signature, provenance attestation, published release, or first-party code
  scan exists. The pinned
  `anomalyco/opencode` composite action resolves the latest OpenCode release at
  runtime, invokes `actions/cache@v4` by a mutable tag, and pipes an unpinned
  remote installer into Bash — the repository reference is immutable, its
  transitive execution is not reproducible.
- **Repository security automation is enabled, but merge governance is incomplete.**
  Private vulnerability reporting, Dependabot security updates, secret scanning,
  and push protection were enabled when inspected on 2026-08-22. Code scanning is
  active but is not a required merge check; administrator enforcement is off,
  approving reviews are zero, and no repository ruleset exists. Changing those
  controls is a separate repository-owner gate, not part of this code candidate.
- **Deployment shape.** The supported launcher now fails closed to direct
  loopback or explicit tailnet listeners, but it cannot infer external
  publication. Public-internet exposure, proxy termination, hostile
  multi-tenancy, multiple workers/processes, leader election, and HA recovery
  remain unsupported. Rate limits are in-process.
- **The project has an unauthenticated signed-inbound route** (Stage P).
  `POST /forge/{source_name}` is engineered to receive stranger-controlled bytes,
  but the repository does not yet provide a supported public edge for it. If a
  release owner creates an external exception, HMAC verification becomes the
  route's gate and the assumptions are substantial: there is deliberately no
  signature replay window (a valid redelivery lands again), and event-source
  secrets are stored **plaintext** because HMAC needs the shared value — a
  database leak that would expose only token hashes elsewhere exposes live source
  secrets here. The adversarial review already broke two documented guarantees
  by execution (an enumeration oracle; automation firing on imported history);
  both are fixed in wave H-0 with regression tests, but public operation has not
  had a supported deployment review.
- **Authorization moved inside the commands — reviewed once, not hardened.**
  The issue-comment, mentor page, mentor page-comment, and event-source
  commands each take a resolved actor and check visibility/ownership (or the
  admin gate) inside their own write transaction now; a direct caller inherits
  the enforcement instead of bypassing it (the closed debt is recorded in
  [COMMAND_MIGRATION.md](COMMAND_MIGRATION.md), and each family carries
  no-transport authorization tests). The residual honesty note: the moved gates
  have had one review pass, and wire-status parity rests on the pinned route
  tests.
- **Stages M–P landed after the original gate run.** The query grammar, live
  embeds, the knowledge graph, and the forge integration were built after the
  2026-07-26 evidence below was recorded, and the 7/10 adversarial review is the
  only hostile pass they have had. The review's verified defects are fixed
  (waves H-0/H-1, each with its regression test) and the documentation drift it
  named is reconciled (wave H-2, including this page), but "fixed once, reviewed
  once" is not "hardened".
- **Attachment recovery** still requires an operator-created matched
  database-plus-directory snapshot. Reconciliation detects but does not repair
  missing, tampered, or orphaned blobs.
- **Idempotency receipts and domain mutations remain separate transactions** with
  explicit indeterminate outcomes.
- **Legacy databases** created before migration checksums must trust the installed
  package when their ledger is first backfilled. Preserve a trusted
  package/archive and a matched pre-upgrade recovery pair.
- **The executor contract has exactly one implementation.** Dispatch is proven
  against `examples/icarus_executor.py`, written alongside it. A contract with one
  counterparty is usually still wrong in ways only a second one reveals.
- **One real deployment now exists, and it is small.** Since 2026-08-17 a single
  operator has run Athena on a tailnet host, driving it with five agent seats
  through scoped tokens and the MCP surface. As of 2026-08-21 that instance holds
  24 issues, 4 pages, 94 activity events, 8 users, and 8 tokens across a 900KB
  database. It has served continuously for three days, survived restarts, and its
  activity hash chain verifies end to end (`athena-doctor`: 94 entries, head
  matches) — including from a restored backup.

  What that evidences: the operator loop works against real agent traffic rather
  than a seeded fixture; the tailnet deployment boundary holds; backup, restore,
  and trail verification work on a live database.

  What it does NOT evidence, and these are the honest limits: **the data is three
  orders of magnitude smaller than the benchmark shape** the performance work is
  stated against (10k issues / 100k events), so no read ceiling in this document
  has been observed under real load. There is still no second host, no
  disaster-recovery rehearsal beyond a restore-into-scratch drill, no
  multi-operator use, and no public exposure. One instance run by the person who
  wrote it is the weakest possible form of production evidence — it is not
  nothing, and it is not much.

  The first deployment also immediately produced a finding, which is the argument
  for this bullet existing at all: the instance had been started through raw
  `uvicorn` rather than `athena-serve`, and therefore ran for three days with
  `ATHENA_ANON_RATE_LIMIT_PER_MINUTE` unset — a value `core/deployment.py`
  requires positive in tailnet mode and that only the launcher's preflight checks.
  Switching to the supported launcher surfaced it in one refusal. Synthetic
  evidence had not, and structurally could not.

## Promotion checklist

- [x] Evidence recorded against a named commit and environment.
- [x] Required gates encoded in CI without lowering observed coverage.
- [x] Focused regressions cover each operational behavior change.
- [x] Documentation separates implemented guarantees from unsupported modes.
- [x] Final local evidence replaced with observed results.
- [x] Distribution artifacts built, verified from both trees, and booted outside
      the checkout.
- [x] Draft PR opened without merging.
- [x] Hosted CI succeeds at the exact final PR head.
- [x] A human release owner explicitly accepts the residual risk above and applies
      the tag:

      ```bash
      git tag -a v0.1.0a1 -m "Athena 0.1.0a1 — local alpha" <merge commit>
      git push origin v0.1.0a1
      ```

      Until that tag exists, `0.1.0a1` is an untagged milestone and the CHANGELOG
      says so.
