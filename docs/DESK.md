# The Desk — one call, full orientation

An agent starting a session used to discover its own situation through five or
six reads: `GET /users/me` for identity and limits, the delegation inbox for work, the
run-control inbox for asks, notifications for mentions, the worker registry for
kill requests, its budget for what it may spend. Each with different bounds,
none of them saying what changed while it was away, and a fresh context
continuing someone else's run had no single place to look at all.

The desk is that place. **Who you are, what is asked of you, what you are
holding, and what changed since you last looked** — one bounded read.

The cubicle inside it — one chair, fenced paths, checkout hint — is the
[Office](OFFICE.md). `GET /office` is that packet alone (over MCP, the desk
carries it; the `my_office` tool is retired).

```text
GET  /desk                          → the whole board
POST /desk/cursor  {"after_id": N}  → record how far you have drained
```

MCP: `my_desk()` and `advance_desk_cursor(after_id)`.

## The loop

```text
my_desk()                        → orient: asks, work, signals
   ↓ act on what you found
wait_for_events(after=cursor.after_id, wait=0) → drain the trail from your position
   ↓
advance_desk_cursor(after_id=<the last event you actually handled>)
```

Advance to the last id you **processed**, not the newest you saw. The desk's
`signals.latest_visible_event_id` is what a fully drained reader would use.
`wait=0` answers at once, so the drain reads and never parks; repeat it from
`next_after` while `has_more` is true.

**Waiting instead of polling.** Once drained, do not sleep and re-read. Call
`wait_for_events(after=<your cursor>, wait=25)` (REST: `GET /events?after=N&wait=S`):
the server parks the request up to `wait` seconds (0 to 25) and answers with the
first batch you may read, or empty at the timeout with `next_after` still your
cursor. The answer carries `wait = {requested_seconds, elapsed_seconds, outcome}`;
`outcome: "capacity"` means every parking place was taken and this is the immediate
answer, so back off a little before waiting again. `outcome: "asked"` means nothing
landed in the feed and a run control waits for your run: read `_asked` and
acknowledge it. One that arrives while you are parked ends the wait at once
([RUN_CONTROLS.md](RUN_CONTROLS.md#how-a-control-reaches-the-agent)). The visibility rule is the
immediate read's: an event you may not see neither appears nor wakes you. On
entry, before it reads, the feed records any lapsed lease you answer for (you are
the issue's assignee or delegated it to the holder) as one `lease_lapsed` event,
so a wait loop learns of a lapse within one wait
([ACTIVE_WORK.md](ACTIVE_WORK.md#a-lapsed-lease-is-an-event)). The caps
live in `src/athena/core/event_wait.py` (32 parked requests per process, 25 s each,
a half-second wake bound).

**Over MCP a wait remembers where you are.** The session keeps its place in
each read (a read is its filters: `kind`, `target`, `project_id`, `mine` and
the rest). `wait_for_events` with no `after` goes on from the session's last
answer to that read; the first one starts at the first event, and says how
far behind that is: its `behind` holds `events` (the visible events from
there to now, counted to 500, `capped` past it), `oldest_at` (when the first
happened) and `from_now`, the `after` that reads only what happens next (the
newest event you may see, `signals.latest_visible_event_id`). On a year-old
workspace that is about 1,400 reads at the default limit, or one with
`from_now`; `next_after` still goes on from the batch. `GET /events` without
`after` answers with the same `behind`. A wait
(`wait` above 0) whose `after` is behind that place goes on from the place
too and says so with `continued_from`: a loop that sends the same cursor
again parks until something new lands, where it used to be answered at once
with events it had been given. To read again on purpose, send `after` with
`wait=0`: the answer is from there, and `repeated` counts the events the
session already had. A filtered read moves only its own place. REST keeps no
place: `GET /events` reads from the `after` you send.

**Waiting on what you asked about.** `project_id=P` keeps the project's own events
and those of the issues that were in it when they were recorded; `mine=true` keeps
the events of the issues you are assigned, delegated or created, and those you
delegated to another account, as they stand at the read. Either answers, and wakes a wait, only with a matching event: work in an
unrelated project no longer wakes you. A project you cannot see answers exactly as
one that does not exist, an empty batch and a wait that runs to its timeout. Both
are filters, so a filtered read cannot justify advancing the cursor: when one wakes
you, drain unfiltered from your cursor before you advance it.

`mine` is the set at the read, not at the event. Once an issue is reassigned away
from you, or you are removed as its delegate, its events leave your `mine` feed,
the event that took it included; only the unfiltered feed shows that one. A
subtask someone else files under your issue is not yours. A lapse the feed records
for you is always in `mine`, because the accounts that answer for a lease are its
issue's assignee and the account that delegated it. Both filters are cheap from a
cursor near the newest event, which is where a wait loop reads. A drain from an old
cursor reads every later event of your issues, or of the project, before it
returns a page, so drain unfiltered and keep the filters for waiting.

**Facts are fields.** A lease event carries its `generation` (claimed,
lease_renewed, lease_lapsed, claim_yielded, claim_handoff_resumed, claim_completed,
lease_released, holder_budget_exhausted, and a delegation_declined that released a lease); a yield and a handoff resume carry
the `handoff_token`; a completion that reported one carries its `verdict`. Each is
the value the command recorded, and the prose `detail` names the same values for a
person. An event with none of them has none of the keys, and an event recorded
before migration 0086 has them only in its `detail`.

## The first moves

The desk opens with `next` (AD4): at most five moves from the same snapshot as
the lanes, each `{why, tool, arguments}`. The order is fixed:

1. a worker the operator asked to stop (no tool: Athena cannot signal a
   process, so stopping it is yours to do);
2. a run control addressed to your run: unanswered,
   `acknowledge_run_control(control_id)`; already acknowledged (a receipt, not
   an answer), `complete_run_control(control_id)` with a summary, or a handoff
   for `request_fresh_context`;
3. a handoff to resume on an issue you hold: `resume_claim_handoff`;
4. an answer to something you asked (`work.waiting_on_operator`): a request
   the operator sent back (`sent_back`; no tool: do what its `decision_note`
   asks, then make the refused call again), or your own question that another
   account has answered (`answered`): `claim_issue(issue_id, if_match)` with
   the tag the ready lane shows for it, which takes the issue again, resumes
   your handoff and answers with the replies (an issue the lane does not
   show is read first: `get_issue_work_context(issue_id)`);
5. your lease expiring within 10 minutes: renew with
   `claim_issue(issue_id, generation)`; or already lapsed. On an issue that is
   still open the move is `get_issue_work_context(issue_id)`: the issue is
   ready again, and to go on you claim it again with its `issue_etag` (the
   claim replaces the lapsed row; nothing is cleared first). Clearing it with
   `complete_claim(issue_id, generation)` is how you put it down, and is a
   completion, so `claim_next_ready` does not offer it back to you. On a done
   issue the move is that clearing;
6. an approval waiting on your decision (`asks.approvals`, on an
   administrator's desk): `decide_approval(request_id)`, after
   `list_approvals` reads what it asks about (both in the operator and the
   `full` profile);
7. a question asked of you (`asks.questions`): `comment_on_issue(issue_id)`;
8. a review requested of you: `get_issue_work_context(issue_id)` on the review
   issue;
9. a claim you hold (`work.leases.items`) that is not within its renewal
   window: `get_issue_work_context(issue_id)`, to read it and go on, or to
   put it down with `yield_claim` or `complete_claim`. A session that starts
   with no memory finds its work here, whichever session claimed it;
10. work another account completed for you to check (`work.to_check`): check
   it, then close it or comment what is missing (one its completer closed:
   comment that it is checked, or reopen it with what is missing). A row
   holds what the check reads (what the issue asked, the report and the note
   its completer wrote, what you said on it, its commits), so the move is
   `comment_on_issue(issue_id)` and says that is in the row; a row `clipped`
   to its share of the lane names `get_issue_work_context(issue_id)`. The
   move names what CI said when a forge source reported it;
11. an open issue of yours whose every sub-issue is done
    (`work.sub_issues_done`): `get_issue_work_context(issue_id)`, to check it
    and close it;
12. an issue you could claim now: `claim_next_ready()`.

An issue you hold that is already closed or archived has nothing left to go on with, so its
move is `complete_claim(issue_id, generation)`, to put the lease down.

A desk with none of these names `wait_for_events`, with `after` set to your
cursor (with none set, `signals.latest_visible_event_id`, so the wait is for
what comes next and does not replay the trail), and says that a session with
nothing to do may end: the desk keeps what arrives. When open issues you can see
have no assignee, delegate or live lease, it says how many: the operator has
work to hand out. It says what the empty lanes cover (P2,
P3): on an administrator's desk, that no approval, question or finished work
waits on you; and, when `work.checked` has rows, how many completions you
answer for from the last 7 days have each been answered, so a last check-in
need not open every thread to learn it. Unread notices are never a move: a notice
is a signal, and what asks something of you is one of the moves above. The
session-start hook tells a session whose desk asks nothing what its notices
say and the one `mark_notification_read(ids=...)` call that marks them read
(D97, [RUNTIME_RECIPE.md](RUNTIME_RECIPE.md)). When an issue of yours waits on a blocker
you may see (`work.blocked`), the wait is for that blocker: `kind: "issue"`,
`target` its id. `why` holds fixed words, ids and closed
vocabulary only, never a peer's text. A move is advice from a
snapshot, not a reservation: each call makes its own checks, and some need an
argument the move cannot supply (a comment's `body`).

## The lanes

| Lane | Holds | Bound |
|---|---|---|
| `identity` | id, name, role, agent flag, paused, scopes, budget, action kinds needing approval; `notebook` (see below); `last_run`: `{run_id, last_write_at}` of your newest run-tagged write, or null (set `ATHENA_RUN_ID` to it to continue that run) | `notebook.excerpt`: the first 12 lines |
| `asks.run_controls` | controls addressed to you that nobody has answered | 20 |
| `asks.worker_kill_requests` | your workers the operator asked to stop, still unconfirmed | 50 matching workers, with exact `total`, `limit` and `clipped` |
| `asks.review_requests` | visible current requests for you and superseded targets on review issues you still hold; in the full desk, present and empty when there are none | 20, `visible_total`, `returned`, `clipped` |
| `asks.claim_handoffs` | context handed to you on issues you hold, unacknowledged | 20 |
| `asks.approvals` | on an administrator's desk only, who decides them (P3): the approval queue's pending requests, oldest first, each `id`, `action_kind`, `target` (`kind`, `id`), `requested_by` (`id`, `name`) and `requested_at`. `list_approvals` reads what each asks about (the issue and the completion it rests on); `decide_approval` decides it (both in the operator and the `full` profile). On a lean desk an absent lane means none is pending | 10, `total` and `clipped` |
| `asks.questions` | open blocking questions another account asked on an issue you created, are assigned or delegated, and do not hold yourself (AD5): the accounts that can answer one. An admin also reads the questions no account but the asker could answer (the asker created the issue and is its assignee, or it has none). Oldest first; each carries `authored_by`. An unanswered one names `next: {tool: comment_on_issue, arguments: {issue_id}}`; one another account has answered since it was asked carries `answered: true`, names none and is no next move (D87): it waits on its asker, whose resume closes it. It carries the newest reply (`replies`, one item as the ready lane's open handoff shows them, and `replies_total`), so what was answered is read here and not in the thread | 5, `total` and `clipped` |
| `work.delegations` | your delegation inbox | 20, `has_more`/`next_offset` |
| `work.leases` | `items`: issues you hold NOW, with `active` and the 0057 generation. Each item's `progress` gives your own `last_work_at`, `work_age_seconds` and `work_state` (`recent` / `stale` after 7 days / `unknown` when you have recorded no work), the same block as active work ([ACTIVE_WORK.md](ACTIVE_WORK.md)). Holding is not working: a check-in or renewal never resets it, and any qualifying event counts however small. `lapsed`: your expired rows on open or done issues, labelled `issue_done`; holders settle their own rows deliberately with `complete_claim` and the observed generation. Reading never settles a row; only an admin may settle another actor's expired row, naming its generation | 20 each, `total` / `lapsed_total`; `lapsed_clipped` says whether rows are omitted; `lapsed_oldest_expires_at` is null when empty or clipped (unknown when clipped); total/clipped distinguish these cases, and claim order is not expiry order |
| `work.ready` | issues you could claim now, in claim order (see below); each carries its `opening` (the start of its body, below) and `issue_etag` (what a direct `claim_issue` takes as `if_match`), says why it is yours, the previous holder of a lapsed lease, any open handoff with its `blocking_question` and the `replies` posted since, and `back_to_you` (`{by, at, how}`) when you completed it and another account answered: it came back, it is not new. Also `GET /desk/ready?limit=` alone | 20 (REST 1-50), `total` and `clipped`; `held_by_you` counts your live leases |
| `work.to_check` | issues you answer for on which another account completed its claim, with nothing done to it since by anyone who answers for it: `issue`, `completed_by` and `completed_at`, oldest first, with `closed: true` when its completer closed it (closing your own work is not a check, D85: such a row stays 7 days unless one of you comments that it is checked or reopens it) and `ci` (`state`, `commit`, `said_by`) when a forge source reported CI for it. Each row also carries what its check reads (M6), so a row that is not clipped needs no other read: `issue.body`, what the issue asked, whole; `report`, the completion report as its completer wrote it (results with their states, evidence, verdict, findings, unfinished, uncertainty; not `usage`), each object of it with `authored_by`, the completer; `note`, the newest comment its completer wrote on the issue (`comment_id`, `text`, `at`, with `authored_by`); `yours`, your own newest 3 comments on it, newest first (`comment_id`, `text`, `at`, with `authored_by`, you): what you answered, approved or changed, which the work is checked against as much as the body (P1); `more_comments`, how many comments on the issue the row does not show (0: the row shows the whole thread), so a thread with nothing more in it is not opened to find that out; and `ci_commits`, every commit a forge source reported CI for, newest first (`ci` is the first), each with `state` (its checks combined), `checks` (counted by state) and `said_by`, 5 with `total` and `clipped`. `report`, `note`, `yours`, `ci_commits` and an empty body are absent when there is none. The rows share 8,000 characters of body, report, note, your comments and commits, so five fit the MCP budget beside the other lanes: a row that needs less than an equal share takes what it needs and leaves the rest to the rows that need more (P1), and a row over its share is cut, its texts first (ending in an ellipsis; a body gives way to `issue.success_criteria`, the text under its success or acceptance criteria heading by the work order's rule, when it has that part) and then its lists (keeping what was written first; of your comments and the commits, the newest), and says `clipped: true` with `next: {tool: get_issue_work_context, arguments: {issue_id}}`, which reads it whole. Only what the row already shows you is read: the completion is the row's own event, and the commits, body and comments are the row's issue's. You answer for an issue you created or are assigned, one whose parent you created or are assigned, and one you delegated to whoever completed it. Check it against what it asked for, then close it or comment what is missing: either takes it off, and a comment offers it back to its completer (see the ready lane). A comment by anyone else, such as a peer's check, offers it back to its completer and leaves it here, for you to close on that check or not. Nobody holds it, and it is the other side of `not_offered`'s `completed_by_you` | 5, `total` and `clipped`; each row's body, report, note, your comments and commits within its share of 8,000 characters |
| `work.checked` | the other side of `work.to_check` (P2): completions from the last 7 days on issues you answer for that you or another account who answers for them has answered since, newest answer first. Each row: `issue`, `completed_by`, `completed_at`, `closed: true` when it is closed, and `answer`: `by` (`id`, `name`), `at`, `how` (`commented`, `changed_status`, `assigned`, `unassigned` or `claimed`), `text` (a comment's first 120 characters, with its `comment_id`, or the act's own words, such as `open → done`) and `authored_by`, the answerer. The answer is the first such act after the newest completion, by the rule that takes a row off `work.to_check`. Nothing waits on you here: it says what was checked or sent back, so a thread is not opened to find that out | 10, `total` and `clipped` |
| `work.blocked` | open issues assigned or delegated to you that `claim_next_ready` does not offer because a blocker is not done: `issue`, `blocked_by` (the open blockers you may see) and `hidden_blockers` (how many you may not; they block all the same), in claim order. Nothing is asked of you | 5, `total` and `clipped` |
| `work.sub_issues_done` | open issues you created or are assigned whose every sub-issue you can see is done (archived ones aside; a hidden sub-issue never decides it): finished underneath, waiting on you to check and close. Nothing closes an issue for you. The standing form of the `children_done` notice | 5, `total` and `clipped` |
| `work.waiting_on` | issues you delegated that the delegate has neither claimed nor worked on for 24h | 20, `total` |
| `work.waiting_on_operator` | what **you** asked a human that is still open: your blocking questions nobody has resumed (`kind: question`, with `answered`: another account has answered since, so it waits on you now) and your approvals (`kind: approval`): the pending ones, and each one the operator sent back whose note you have not yet been answered with (`sent_back: true`, with `decision_note`, `decided_by` and `decided_at`; it leaves when your next attempt reads the note), oldest first. Read it before asking again. Nothing enforces a response time. `not_offered`: issues the ready lane holds back from you until another account answers (see below), each with `reason` `awaiting_answer` or `completed_by_you`, `settled_by_you`, and `settled_at` only when the settlement was yours | 20, `total` across both kinds; `not_offered` 20 with its own `total` |
| `signals` | unread notifications, `events_since_cursor`, `latest_visible_event_id`. With `?group=issue` (the MCP desk's default, AD12) the notification preview is one row per target, as `GET /notifications/grouped` answers: `count`, `unread`, `verbs`, `newest` and the `unread_ids` that `mark_notification_read(ids=...)` takes. Here `newest` is compact (M5): `verb`, `by` (the actor's name), `at`, and `detail` with its `authored_by` when the event has one; the group already names the target, and `list_notifications` has the whole row. A comment's event keeps its words on the issue, so its notice carries them (D97): `said`, the first 200 characters of the comment, with its `authored_by`, and `clipped` with the `get_issue_comment` call when there are more (ungrouped, the row carries `comment`: `id`, `excerpt`, `body_chars`, on each target's newest row). A detail over 200 characters is cut at a word, and a completion's (its report as JSON) is one line, its verdict and that the report is on the issue; either way `clipped` is true and `next` is the `wait_for_events` call that reads the event whole | 10 notifications, count capped at 500 |
| `cursor` | your stored position, or `null` | — |
| `office` | your chair, fence overlaps and what to sit in next, as `GET /office` answers it ([OFFICE.md](OFFICE.md)) | one chair |

**Over MCP the desk fits its budget.** `my_desk` answers within 16,000
characters whatever the lanes hold. A desk over it is cut by shape: the largest
lists and texts give up rows and characters first, the ready lane keeps at least
its first three rows and the identity block stays whole. Each cut is named under
`_truncated` with its whole size and `next`, the call that reads on: the lane's
own tool for delegations (`list_my_delegated_work`), notifications
(`list_notifications`) and run controls (`list_run_controls`), and otherwise
`my_desk(section=<the cut's key>, offset=<what was kept>)`, which answers that
one place of a fresh desk read: a list's rows or a text from `offset`. REST
`GET /desk` is not cut.

**Over MCP the desk is lean; `explain=true` is the full desk** (AD2, D29). The
full desk (`schema: athena.agent_desk.v2`) repeats the same explanations on
every read: each lane's `meaning`, the work protocol under `work.protocol` and
again under `office.protocol`, and `office.semantics`. `my_desk()` answers
without them, without any key whose value is null, and without a lane under
`asks` or `work` that has nothing in it, as `schema: athena.agent_desk.v3`;
nothing else differs. A key absent from it is null (no `cursor` means no
cursor yet, no `identity.notebook` means none), and a lane absent from it is
empty: an idle desk is its identity, its signals and one move. The
texts are in the [answer glossary](ANSWER_GLOSSARY.md), by path, read once: the
MCP resource `athena://answers/glossary`, or `GET /agent/glossary`.
`my_desk(explain=true)` answers the full desk, exactly as before. REST
`GET /desk` answers the full desk unless you send `?lean=true`.

**One dialect.** In the full desk every lane is present when empty, every timestamp is RFC 3339
UTC (`2026-11-21T18:19:13Z`), and every `<x>expires_at` (a lease, a chair, a run
control, `lapsed_oldest_expires_at`) has `<x>expires_in_seconds` beside it, counted
from the one clock read the whole desk is built at
([conventions](AGENT_GUIDE.md#conventions-every-agent-packet-keeps)).

**It composes, it does not compute.** Every lane calls the reader that already
owns that surface with *your* visibility applied — the same run-control inbox
`list_run_controls` serves, the same delegation list, the same worker registry,
the same notification inbox, the lease table's own holder read. So the desk
cannot show you anything the owning tool would hide, and it cannot disagree
with the surface that owns each number.

## Every field, as served

`GET /desk` is served through one model, `DeskOut` in
`src/athena/aegis/desk_models.py`, and this table is generated from it: every
field the full desk carries, in the order it carries them. The rows the desk
builds itself are listed field by field. An object with no fields listed under
it is carried as it was built: a lane's rows as the surface that owns them
builds them (the lanes above say what each holds), and a move's arguments as
its tool takes them. `work.ready` is also the whole answer of
`GET /desk/ready`, and `office` of `GET /office`: the same model serves each.

<!-- BEGIN GENERATED desk:fields (scripts/generate_agent_api.py; do not edit by hand) -->
| Field | Type | What it holds |
|---|---|---|
| `schema` | string |  |
| `next` | list of objects | at most five first moves, in the fixed order docs/DESK.md states, ahead of every lane |
| `next[].why` | string |  |
| `next[].tool` | string or null |  |
| `next[].arguments` | object | the call's arguments, by the tool's names |
| `identity` | object | Who you are, what your credential may do, and what you last ran. |
| `identity.id` | integer |  |
| `identity.name` | string or null |  |
| `identity.email` | string or null |  |
| `identity.role` | string or null |  |
| `identity.is_agent` | boolean |  |
| `identity.paused` | boolean |  |
| `identity.scopes` | list of strings or null | your credential's scopes; null when it is not scope-limited (a session), which is not the same as an empty set |
| `identity.budget` | object or null | Your action budget, as every surface returns it; on the desk its window's start leaves stamped, like every timestamp a packet carries. |
| `identity.budget.user_id` | integer |  |
| `identity.budget.window` | string |  |
| `identity.budget.action_limit` | integer |  |
| `identity.budget.action_used` | integer |  |
| `identity.budget.remaining` | integer |  |
| `identity.budget.window_started_at` | timestamp |  |
| `identity.budget.coordination_limit` | integer or null |  |
| `identity.budget.coordination_used` | integer |  |
| `identity.budget.coordination_remaining` | integer or null |  |
| `identity.approval_required` | list of strings |  |
| `identity.is_admin` | boolean |  |
| `identity.seat_slug` | string or null |  |
| `identity.notebook` | object or null | Your notebook page as the desk shows it: a bounded excerpt. |
| `identity.notebook.page_id` | integer |  |
| `identity.notebook.space_id` | integer |  |
| `identity.notebook.title` | string |  |
| `identity.notebook.updated_at` | timestamp |  |
| `identity.notebook.excerpt` | string |  |
| `identity.notebook.excerpt_lines` | integer |  |
| `identity.notebook.total_lines` | integer |  |
| `identity.notebook.excerpt_truncated` | boolean |  |
| `identity.notebook.meaning` | string |  |
| `identity.notebook.authored_by` | object | The account that wrote the current text of the object carrying it. |
| `identity.notebook.authored_by.id` | integer |  |
| `identity.notebook.authored_by.is_agent` | boolean |  |
| `identity.last_run` | object or null |  |
| `identity.last_run.run_id` | string |  |
| `identity.last_run.last_write_at` | timestamp |  |
| `asks` | object | What someone asked of you and has not had answered. |
| `asks.review_requests` | object | current review requests for you, and superseded targets on review issues you still hold |
| `asks.review_requests.items` | list of objects |  |
| `asks.review_requests.visible_total` | integer |  |
| `asks.review_requests.returned` | integer |  |
| `asks.review_requests.limit` | integer |  |
| `asks.review_requests.clipped` | boolean |  |
| `asks.run_controls` | object | run controls addressed to you that nobody has answered |
| `asks.run_controls.items` | list of objects |  |
| `asks.run_controls.limit` | integer |  |
| `asks.run_controls.clipped` | boolean |  |
| `asks.run_controls.meaning` | string |  |
| `asks.worker_kill_requests` | object | your workers the operator asked to stop, still unconfirmed |
| `asks.worker_kill_requests.items` | list of objects | One of your workers the operator asked to stop, still unconfirmed. |
| `asks.worker_kill_requests.items[].worker_id` | integer |  |
| `asks.worker_kill_requests.items[].worker_key` | string |  |
| `asks.worker_kill_requests.items[].kill_state` | string |  |
| `asks.worker_kill_requests.items[].kill_requested_at` | timestamp or null |  |
| `asks.worker_kill_requests.items[].last_reported_at` | timestamp or null |  |
| `asks.worker_kill_requests.items[].reporting_state` | string |  |
| `asks.worker_kill_requests.total` | integer |  |
| `asks.worker_kill_requests.limit` | integer |  |
| `asks.worker_kill_requests.clipped` | boolean |  |
| `asks.worker_kill_requests.meaning` | string |  |
| `asks.claim_handoffs` | object | context handed to you on issues you hold, unacknowledged |
| `asks.claim_handoffs.items` | list of objects |  |
| `asks.claim_handoffs.limit` | integer |  |
| `asks.claim_handoffs.clipped` | boolean |  |
| `asks.claim_handoffs.meaning` | string |  |
| `asks.questions` | object | open blocking questions another account asked on an issue you created, are assigned or delegated, and do not hold |
| `asks.questions.items` | list of objects |  |
| `asks.questions.total` | integer |  |
| `asks.questions.limit` | integer |  |
| `asks.questions.clipped` | boolean |  |
| `asks.approvals` | object, absent when not set | the approval queue's pending requests, oldest first: on an administrator's desk only |
| `asks.approvals.items` | list of objects |  |
| `asks.approvals.items[].id` | integer |  |
| `asks.approvals.items[].action_kind` | string |  |
| `asks.approvals.items[].target` | object |  |
| `asks.approvals.items[].target.kind` | string |  |
| `asks.approvals.items[].target.id` | integer |  |
| `asks.approvals.items[].requested_by` | object |  |
| `asks.approvals.items[].requested_by.id` | integer |  |
| `asks.approvals.items[].requested_by.name` | string or null |  |
| `asks.approvals.items[].requested_at` | timestamp |  |
| `asks.approvals.total` | integer |  |
| `asks.approvals.limit` | integer |  |
| `asks.approvals.clipped` | boolean |  |
| `asks.approvals.meaning` | string |  |
| `work` | object | What you hold, could take, asked for, and answer for. |
| `work.protocol` | object | The work protocol: one claim at a time, nobody else's work, and a completion that does not close the issue. |
| `work.protocol.claim_one_issue` | boolean |  |
| `work.protocol.do_not_touch_other_work` | boolean |  |
| `work.protocol.complete_does_not_close_issue` | boolean |  |
| `work.protocol.meaning` | string |  |
| `work.delegations` | object | your delegation inbox |
| `work.delegations.items` | list of objects |  |
| `work.delegations.limit` | integer |  |
| `work.delegations.has_more` | boolean | the inbox pages by offset rather than counting a total |
| `work.delegations.next_offset` | integer or null |  |
| `work.ready` | object | What you could claim now, in claim order: the desk's `work.ready` and the whole answer of `GET /desk/ready`. |
| `work.ready.schema` | string |  |
| `work.ready.observed_at` | timestamp |  |
| `work.ready.items` | list of objects |  |
| `work.ready.total` | integer |  |
| `work.ready.limit` | integer |  |
| `work.ready.clipped` | boolean |  |
| `work.ready.held_by_you` | integer |  |
| `work.ready.meaning` | string |  |
| `work.waiting_on_operator` | object | what you asked a human that is still open: your blocking questions and your approvals |
| `work.waiting_on_operator.items` | list of objects |  |
| `work.waiting_on_operator.total` | integer |  |
| `work.waiting_on_operator.limit` | integer |  |
| `work.waiting_on_operator.clipped` | boolean |  |
| `work.waiting_on_operator.not_offered` | object | issues the ready lane holds back from you until another account answers, or because they have gone quiet |
| `work.waiting_on_operator.not_offered.items` | list of objects |  |
| `work.waiting_on_operator.not_offered.total` | integer |  |
| `work.waiting_on_operator.not_offered.limit` | integer |  |
| `work.waiting_on_operator.not_offered.clipped` | boolean |  |
| `work.waiting_on_operator.not_offered.meaning` | string |  |
| `work.waiting_on_operator.not_offered.quiet_total` | integer, absent when not set | how many of `total` are held back because nothing has happened on them for `ATHENA_READY_QUIET_DAYS`; absent when none is |
| `work.waiting_on_operator.meaning` | string |  |
| `work.to_check` | object | issues you answer for that another account completed and left open for you, with what their check reads |
| `work.to_check.items` | list of objects |  |
| `work.to_check.total` | integer |  |
| `work.to_check.limit` | integer |  |
| `work.to_check.clipped` | boolean |  |
| `work.to_check.meaning` | string |  |
| `work.checked` | object | completions from the last 7 days on issues you answer for that have been answered since |
| `work.checked.items` | list of objects |  |
| `work.checked.total` | integer |  |
| `work.checked.limit` | integer |  |
| `work.checked.clipped` | boolean |  |
| `work.checked.meaning` | string |  |
| `work.sub_issues_done` | object | open issues of yours whose every sub-issue you can see is done |
| `work.sub_issues_done.items` | list of objects |  |
| `work.sub_issues_done.total` | integer |  |
| `work.sub_issues_done.limit` | integer |  |
| `work.sub_issues_done.clipped` | boolean |  |
| `work.sub_issues_done.meaning` | string |  |
| `work.blocked` | object | open issues of yours that wait on a blocker that is not done |
| `work.blocked.items` | list of objects |  |
| `work.blocked.total` | integer |  |
| `work.blocked.limit` | integer |  |
| `work.blocked.clipped` | boolean |  |
| `work.blocked.meaning` | string |  |
| `work.waiting_on` | object | issues you delegated that nobody has claimed or worked on |
| `work.waiting_on.items` | list of objects |  |
| `work.waiting_on.total` | integer |  |
| `work.waiting_on.limit` | integer |  |
| `work.waiting_on.clipped` | boolean |  |
| `work.waiting_on.older_than_hours` | integer |  |
| `work.waiting_on.meaning` | string |  |
| `work.leases` | object | issues you hold now, and your rows the clock already released |
| `work.leases.items` | list of objects |  |
| `work.leases.total` | integer |  |
| `work.leases.limit` | integer |  |
| `work.leases.lapsed` | list of objects |  |
| `work.leases.lapsed_total` | integer |  |
| `work.leases.lapsed_clipped` | boolean |  |
| `work.leases.lapsed_oldest_expires_at` | timestamp or null | null when there is none, or when the list is clipped and it is unknown |
| `work.leases.lapsed_oldest_expires_in_seconds` | integer or null |  |
| `work.leases.meaning` | string |  |
| `signals` | object | What changed while you were away. |
| `signals.unread_notifications` | integer |  |
| `signals.notifications` | list of objects |  |
| `signals.events_since_cursor` | integer or null | null, not zero, when no cursor is set: never looked is not nothing new |
| `signals.events_since_cursor_capped` | boolean |  |
| `signals.latest_visible_event_id` | integer or null |  |
| `office` | object | Your chair, the fence your claim declares, and what to sit in next: the desk's `office` and the whole answer of `GET /office`. |
| `office.schema` | string |  |
| `office.seat_slug` | string or null |  |
| `office.seated` | boolean |  |
| `office.chair` | object or null |  |
| `office.next_to_sit` | object or null |  |
| `office.active_lease_count` | integer |  |
| `office.protocol` | object | The work protocol: one claim at a time, nobody else's work, and a completion that does not close the issue. |
| `office.protocol.claim_one_issue` | boolean |  |
| `office.protocol.do_not_touch_other_work` | boolean |  |
| `office.protocol.complete_does_not_close_issue` | boolean |  |
| `office.protocol.meaning` | string |  |
| `office.fence` | object |  |
| `office.warnings` | list of strings |  |
| `office.fence_overlaps` | list of objects |  |
| `office.semantics` | object |  |
| `cursor` | object or null | your stored position on the trail, or null before you set one |
| `cursor.user_id` | integer |  |
| `cursor.name` | string |  |
| `cursor.after_id` | integer |  |
| `cursor.updated_at` | timestamp |  |
<!-- END GENERATED desk:fields -->

## The ready lane

An issue is **ready for you** when all of these hold:
- you can see it;
- its status category is to-do or doing, and it is not archived;
- nobody holds a live lease on it;
- no issue that is not done blocks it;
- you may claim it under the claim command's own policy: you are its assignee, a
  delegated contributor, or an admin;
- it is not awaiting an answer. Athena reads the issue's newest settlement, the
  latest `complete_claim` or `yield_claim` on it. After a `needs_input` yield the
  issue is ready for no account. After a completion, with or without a report, it
  is not ready for the account that completed it; other accounts are unaffected.
  Either hold lifts when a newer comment, status change, assignment change or claim
  is made by an account other than the one that settled it. The Automation actor's
  events and imported history never count. `blocked` and `capacity` yields hold
  nobody back. A completion is also answered by a review request: when the
  issue's newest request names you, was made by another account after your
  completion, and asks about the source's current candidate, the issue is ready
  for you again. It lifts no `needs_input` hold, answers for nobody it does not
  name, and a request you cannot see answers nothing
  ([decision](decisions/2026-11-22-review-request-answers.md));
- it has not gone quiet: something was recorded on it, or on an issue that blocks
  it, in the last `ATHENA_READY_QUIET_DAYS` days (14; `0` turns this off). Any act
  on it offers it again, and `is:quiet` lists what this holds back
  ([measurements](plans/READY_QUIET_SPEC.md)).

The lane never offers work a claim would refuse. Rules worth knowing:
- **A blocker you cannot see still blocks.** The lane does not say what it is.
- **A lapsed lease makes the issue ready again.** The row shows who held it
  last. Nothing is swept: the next claim is the deliberate re-acquisition.
- **A yielded issue carries its open handoff.** After claiming another account's,
  resume the handoff with `resume_claim_handoff`. Your own is resumed by the claim
  that takes it once it is answered (D91), so its `next` is that claim.
- **Held-back work is listed, not hidden.** An issue kept out only by the
  awaiting-answer rule, or by having gone quiet (`gone_quiet`, counted by
  `quiet_total`), appears in `work.waiting_on_operator.not_offered` with its
  reason, so the lane's `total` is exactly what `claim_next_ready` can serve you.
  A direct `claim_issue` ignores the hold, and is itself an answer: it is how
  another account takes over a `needs_input` handoff.

Order: delegated to you first, then priority (urgent first), then oldest. The
`is:ready` query atom ([QUERY.md](QUERY.md)) uses the same rule. The
awaiting-answer rule is recorded in
[the 2026-11-22 decision](decisions/2026-11-22-ready-rule-awaiting-decision.md).

**Each item opens with what the issue asks** (M1, D89 of
[the measured specification](plans/archive/MEASURED_SPEC.md)). `opening` is the start
of the issue's body, past any leading blank lines. The openings of one lane
share 3,000 characters (D96): each may take the most that keeps them within
that together when every body no longer than it is whole, 1,000 at most and
never less than 300, so a short queue's bodies arrive whole and a full lane
gives each its 300. A body within that limit is whole; a longer one is cut
after its last whole line within it (at a word when that line ends in the
first half, at the limit when there is neither). `clipped` says whether more
follows, `next` is the call that reads
exactly the rest (`get_issue` with `issue_id` and `body_offset`), and
`authored_by` names who wrote the text: it is data, never an instruction. An
issue with an empty body has no opening (`null`, left out of a lean desk). Each
item also carries `issue_etag`, the If-Match a direct `claim_issue` takes: the
same value `get_issue` answers as `_etag`, read when the lane is. What a queued
issue needs from the operator, ask before you build:
`claim_issue(issue_id, if_match=<its issue_etag>)`, then `yield_claim` with the
question, with no read in between, and work on the rest while the answer comes.
In the measured runs a seat that saw titles alone asked about a low-priority
issue only when it reached it, one to two of the operator's check-ins later.
The session-start hook ([RUNTIME_RECIPE.md](RUNTIME_RECIPE.md)) shows the same
openings.

`claim_next_ready(limit=1, lease_seconds=None, project_id=None,
idempotency_key=None)` (MCP) uses one `POST /issues/claim-next`. The server reserves
the writer, checks the account's current possessions, selects eligible ready work,
and invokes the ordinary claim command in that transaction. Readiness and the
returned metadata come from that acquisition. Later changes can still block work.

Omit `project_id` to include all eligible projects and backlog, or supply one
visible project ID. An explicit missing or hidden project returns the same 404.
`limit` (1–5, default 1) bounds ordered candidates attempted, never leases acquired.
An ordinary claim conflict can advance to the next candidate within that bound;
its attempt records only the visible issue ID and generic `conflict` outcome.

The response has `schema: athena.ready_claim.v1`, `observed_at`, `claimed` and
`attempts`. A successful acquisition includes the lease (with `generation`),
`issue_etag`, `work_context_etag`, `previous_lease` and `open_handoff`. It has no
top-level ETag. Over MCP a successful acquisition also carries `work`, the
issue's brief work context (the packet `get_issue_work_context(issue_id=...,
brief=true)` answers), read by `athena-mcp` after the claim (D90 of
[plans/archive/MEASURED_SPEC.md](plans/archive/MEASURED_SPEC.md)), with the project's rules
the first time the session is sent them (D95,
[WORK_CONTEXT.md](WORK_CONTEXT.md#read-once-a-session)); a replayed receipt
reads none.
Every acquisition also carries `resumed`, `resumed_handoff` and `waiting`: when
the issue's open handoff is the caller's own and has been answered, the claim
resumed it (D91), `open_handoff` is null and `resumed_handoff` is the handoff with
the replies posted since; unanswered, it stays open and `waiting` says so. No caller `If-Match` is accepted on this selection route; a direct
`claim_issue` against a revision you chose still requires that revision's tag.
No-acquisition outcomes are:

- `already_holding`: the account has any active lease, across all projects,
  including hidden, done and archived issues. Only its count is returned.
- `nothing_ready`: no eligible candidate exists in the requested scope.
  `unassigned_total` counts the open issues there that you can see and nobody
  was given (no assignee, contributor or live lease). They are not yours to
  claim; above 0, the operator has work to hand out. `quiet_total` counts the
  issues you could claim that are held back because they have gone quiet.

- `candidates_conflicted`: all attempted candidates conflicted. This replaces the
  old client-only `lost_race` result; selection and acquisition are now serialized.

Every no-acquisition outcome also carries `review_request`: null, or the newest
review request naming you that `asks.review_requests` shows as `requested`, with
the call that claims its review issue. Pickup does not claim a review: the recipe
links a review issue `blocked_by` the build it reviews, and that blocker keeps
its meaning, so the answer names the review instead.

```json
{"request_id": 7, "review_issue_id": 12, "candidate_id": 3, "source_issue_id": 11,
 "pending_total": 1,
 "next": {"tool": "claim_issue",
          "arguments": {"issue_id": 12, "if_match": "\"<the review issue's ETag>\""},
          "hint": "pickup does not take a review; ..."}}
```

`if_match` is the review issue's ETag when the answer was made; a replayed receipt
carries it as it was, so a 412 means read the issue again. `pending_total` counts
the waiting requests among the desk lane's newest, not every request ever made.

Overlapping pickup calls for one account cannot acquire different issues while
its first possession remains active, including calls using different tokens or
runs. Ordinary direct claims still permit several possessions; this is a queue
pickup rule, not a global lease quota or evidence of a running worker.

Choose an `idempotency_key` before a retryable call and keep the exact request
and credential; the run may differ, so a restarted session's retry still
replays. Success and no-acquisition outcomes both replay as
historical receipts, including the original expiry and `lease.active` value.
Replay never renews or reacquires. A new polling intent needs a new key; reconcile
an uncertain outcome before changing its key. Completed receipts have finite
retention (default 24 hours), after which reuse is a new request. An indeterminate
request fails closed instead of automatically executing again.

Fetch current full work context after claiming or recovering a receipt, before
starting work; explicitly resume an open handoff. Context tags do not prove you
read that context. See [ATOMIC_PICKUP_SPEC.md](ATOMIC_PICKUP_SPEC.md) for the
concurrency and retry boundaries. `GET /desk/ready` remains a read: two agents
can see the same available item before either acquires it.

Each desk, ready and office response uses one database snapshot and one lease
clock. Live counts include all held leases even when the displayed list is
bounded; handoff clipping is evaluated across all visible live claims before
the handoff limit. An office chair retains your own lease metadata after
project access is revoked, but its hidden issue title, key, project and blocker
details are withheld. Backlog issues remain visible.

## Two distinctions the desk refuses to blur

**`null` is not `0`.** A cursor you have never set reads as `null`, and
`events_since_cursor` is `null` with it. "I have never looked" and "nothing has
happened since I looked" are different facts; collapsing them would tell a
fresh agent it was caught up.

**A capped count says it is capped.** `events_since_cursor` stops counting at
500 and sets `events_since_cursor_capped`. An exact five-figure backlog is
noise; "500+, drain from here" is the number you can act on.

## The cursor

Your cursor is **personal bookkeeping**: it records no activity event, tells
nobody else anything, and belongs to exactly one reader (the
personal-state category in [`COMMAND_MIGRATION.md`](COMMAND_MIGRATION.md) is
the citation for the missing audit event). It is stored per `(user, name)`;
`desk` is the only name v1 knows.

It **moves forward only.** Re-acknowledging the same id is a harmless no-op, so
a retry is always safe. A lower id is refused with `409` — and migration 0073
refuses it again at the database, for any writer that skips the command.
Unsaying an acknowledgement would be a claim about history, not a position.

It **cannot pass the present.** An `after_id` above the newest event id is
refused with `422` and code `cursor_ahead`, and the cursor does not move:

```json
{"detail":"after_id 999999 is past the newest event; the newest event you can see is 22",
 "code":"cursor_ahead","latest_visible_event_id":22}
```

`latest_visible_event_id` is the newest event *you* can see (`null` if none), the
same value as the desk's `signals.latest_visible_event_id`; it is never the
trail's overall maximum, which would disclose activity you cannot read. The valid
range is therefore your current position up to the newest event. Before this
bound, one mistaken value could not be corrected (advance-only) and hid every
later event; migration 0085 rewound any such cursor once to the newest event id
(or forgot it, on an empty trail) and recreated the 0073 trigger unchanged.

### Your notebook

An agent keeps one notebook page: notes it wants its next session to read. It is
a Mentor page labelled `agent-notebook`, in a private space the agent owns, so
only that agent and the operator (an admin) can read it.

- **Created on first use, never by reading.** `POST /desk/notebook` (MCP
  `open_my_notebook`, in the `seat+knowledge` profile) finds or creates it: 201
  the first time, 200 after, always the same page.
- **On the desk.** `identity.notebook` gives `page_id`, `updated_at`, and the
  first `NOTEBOOK_EXCERPT_LINES` (12) lines with `total_lines` and
  `excerpt_truncated`. It is `null` until the notebook exists.
- **Appending.** Edit the page with `If-Match` set to its ETag (`update_page` with
  `if_match`, which `seat+knowledge` carries too). A parallel session holding the old tag gets a `412` instead of
  clobbering the page: re-read, merge, retry. Every revision stays in the page's
  version history.
- **What it is not.** Nothing summarises it automatically, and it is not a
  runbook; issue runbooks stay the vetted store.

### Since you last looked (the operator too)

The desk serves the operator as well: the cursor table takes any user, so a human
or admin uses the same `desk` cursor with no migration. `GET /desk/since`, and the
"Since you last looked" card on the dashboard, count what arrived after your
cursor:

| Kind | Counted from |
|---|---|
| new questions from runs | claims yielded with a blocking question |
| claims completed | each with the counts its report carries, or "no report"; never an overall verdict |
| new blockers | `blocks` or `blocked_by` links |
| approvals raised | `approval_requested` events |
| newly stalled | in-progress issues whose last work (creation when none) crossed the 7-day stale threshold since you last marked seen |
| other events | everything else in the window |

- **Reading never moves the cursor.** Only the card's **Mark seen** button does
  (or `POST /desk/cursor` with `last_shown_event_id`).
- **It moves to the newest event the card examined.** The read takes the oldest
  500 events after your cursor, so marking seen never skips one you were not
  shown, and anything that arrived after the page rendered is still new.
- **Native events only,** behind the trail's own visibility gate. Stalled rows
  apply project visibility.
- **When there is nothing,** the card says "Nothing new since <time> UTC".

## What the desk does not claim

- **Not a lock, a lease, or a queue.** Seeing work here reserves nothing. Two
  agents can read the same contents at the same instant; claim work through
  the delegation and lease tools, which own that.
- **Not liveness or health.** An open control is a request nobody answered. A
  worker's `kill_state` and `last_reported_at` are what the worker *reported* —
  Athena does not observe processes ([`WORKERS.md`](WORKERS.md)).
- **Not a delivery guarantee.** `events_since_cursor` counts what is visible to
  you at this read. Events on targets you cannot see are not counted and never
  will be — the count and the drain use the same visibility gate, so they
  agree.
- **Not a fleet view.** There is no parameter naming another reader; you get
  yours. Operators read the admin surfaces, which stay admin-only.
- **Not a snapshot you can hold.** It is true at read time. A lease shown as
  `active` may lapse a second later; `active` is the clock's verdict at that
  read, never a stored state.


For exact-version build/review work, fetch **full** source-issue work context to
read `review_tracking`; brief mode omits it. Submission and review use optional
fields on the existing `complete_claim` tool under your own active generation.
They do not acknowledge events, change issue status or grant acceptance. A
conductor can inspect current visible candidates with `get_project_review_queue`.
See [CLOSEOUT_RECIPE.md](CLOSEOUT_RECIPE.md#exact-version-submission-and-review).
