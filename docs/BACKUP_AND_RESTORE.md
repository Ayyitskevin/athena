# Backup, restore and export

How to keep an Athena instance's data and get it back: what is stored
and how it grows, the matched recovery bundle, restoring one, and the
three exports. Running the instance day to day is
[OPERATIONS.md](OPERATIONS.md); this was part of it until 2026-12-08.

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
| Run bindings, approval requests, lease generations | For ever. They are small and each is evidence of a decision. | Nothing. |
| The tables of the removed subsystems (automation rules and their schedule state, webhooks, saved filters) | For ever. Nothing reads or writes them. | Nothing. |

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
  [Deploy Preflight](OPERATIONS.md#deploy-preflight) with the new values.
- Anything that points at the old address from outside: an agent's
  `ATHENA_BASE_URL`, an OIDC redirect URL, a forge's webhook target.

Accounts, tokens and forge sources are rows in the database and arrive
with it: a token minted on the old host works on the new one. Do not start both
hosts on copies of the same database and leave both running: the copies
diverge, and each host pushes the same requests to you.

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
