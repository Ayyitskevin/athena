# Why each measured ceiling moved

Three files hold what a scripted agent's day costs, as measured values with no
headroom: `tests/agent_day_ceilings.json`, `tests/fleet_trial_ceilings.json`
and `tests/contract_agent_ceilings.json`. A test fails when a run costs more.

A ceiling is raised only with a stated reason, in the same pull request. The
reason is a line added at the end of that file's list below: what changed, by
how much, and what the agent gets for it. A change that lowers a measure adds
its line too.

Until 2026-12-08 these reasons were kept inside each file's `note`, a single
JSON string that had reached 23 KB. They are here word for word, oldest first.

## `tests/agent_day_ceilings.json`

- The scripted seat makes 22 calls where the report's hand-driven session made
  37: the script never mistypes an argument shape or re-reads the desk to look
  around.

- AD8 lowered the seat's tool_calls by 2 (22 to 20) and bytes_received by 156:
  the packet of an issue the seat holds carries your_lease with its
  generation, so the two get_issue_lease reads made only for it are gone. It
  raised work_context_full_bytes by 175 (6,980 to 7,155) and
  work_context_brief_bytes by 120 (1,204 to 1,324): the your_lease block
  itself, and the longer next_operation that names renew, complete and yield.

- AD6 lowered the seat's tool_calls by 1 (20 to 19) and bytes_received by 28:
  the open handoff Sol reclaims carries the conductor's reply, so the
  list_issue_comments read made to find it is gone.

- AD7 lowered the seat's tool_calls by 1 (19 to 18) and raised its
  bytes_received by 111: the slice's packets carry the outcome's goal and
  success criteria under work_order.inherited, so the get_issue read of the
  parent made to find them is gone; the two packets of the slice carry the
  inherited text (brief +356, 1,324 to 1,680).

- AD10 raised the seat's bytes_received by 80 (30,534 to 30,614), the
  conductor's by 97 (12,530 to 12,627) and desk_full_bytes by 80 (7,405 to
  7,485): the desk identity carries last_run, the run to continue, so a seat
  that restarts its MCP process can stay on one run.

- AD3 lowered the three listing sizes (from 50,540, 62,758 and 67,165 to
  33,873, 43,077 and 46,108): the listing drops pydantic's schema titles and
  the docstrings' source indentation, and descriptions keep what decides a
  call, with protocol prose left to the server instructions and the recipes
  they name; test_ad3_each_profiles_listing_is_within_its_target holds the
  specification's targets.

- AD10, AD11, AD12 and AD13's MCP halves raised the listings by what they add,
  kept under the targets by dropping "default": null from every listed schema
  (an omitted optional argument is already null): begin_run joins seat,
  list_spaces seat+knowledge, list_projects and list_fleet_seats conductor;
  complete_claim takes close_status and list_notifications group. Seat 33,873
  to 33,916, seat+knowledge 43,077 to 43,455, conductor 46,108 to 47,133.

- AD9 lowered the three listings (seat 33,916 to 33,758, seat+knowledge 43,455
  to 43,024, conductor 47,133 to 46,681): complete_claim's results and
  evidence and yield_claim's evidence now publish typed item schemas, and the
  listing writes a nullable plain type as type: [X, "null"] instead of an
  anyOf, which saves more than the item schemas cost.

- AD2 lowered the seat's bytes_received by 8,658 (30,614 to 21,956), the
  conductor's by 7,312 (12,627 to 5,315), desk_full_bytes by 4,231 (7,485 to
  3,254), work_context_full_bytes by 2,422 (7,155 to 4,733) and
  work_context_brief_bytes by 85 (1,680 to 1,595) with the same calls: my_desk
  and get_issue_work_context answer lean on MCP, without the fixed
  explanations athena://answers/glossary now holds once and without
  null-valued keys. It raised the three listings by 98 each (seat 33,758 to
  33,856, seat+knowledge 43,024 to 43,122, conductor 46,681 to 46,779) for the
  explain argument that restores the full answer on those two tools, with the
  get_issue_lease and my_desk descriptions shortened to keep the seat under
  its 34,000 target.

- AD5 lowered the conductor's tool_calls by 1 (6 to 5) and its bytes_received
  by 48 (5,315 to 5,267): the question its delegate asked is on its desk under
  asks.questions, so the get_attention_ranking read made to find it is gone.
  Every desk now carries that lane, empty or not: the seat's bytes_received
  rose by 61 (21,956 to 22,017) and desk_full_bytes by 61 (3,254 to 3,315).

- AD4 raised the seat's bytes_received by 116 (22,017 to 22,133), the
  conductor's by 212 (5,267 to 5,479) and desk_full_bytes by 116 (3,315 to
  3,431): each desk opens with next, its first moves in the fixed order, so an
  agent reads what to do first instead of ranking the lanes itself.

- AD12's grouped desk preview lowered the conductor's bytes_received by 230
  (5,479 to 5,249): its notifications fold one row per issue. It raised the
  seat's by 106 (22,133 to 22,239) and desk_full_bytes by 106 (3,431 to
  3,537): Sol's first desk previews notifications on separate issues, and a
  group of one row carries its count, verbs and unread_ids beside the row.

- The dogfood verdict raised instructions_bytes by 72 (1,836 to 1,908): the
  instructions say an argument a tool does not take is refused, never ignored,
  and that complete_claim closes the issue only with close_status, where they
  said it never closes it.

- K2 (docs/plans/archive/CONSOLIDATION_SPEC.md) raised bytes_received with the same
  calls: a completion's `next`, its close's and the ready lane's open handoff
  are calls ({tool, arguments, hint}) where they were sentences, and every
  answer's timestamps are RFC 3339 (one character longer than storage's shape)
  whatever route answered. Seat 22,239 to 22,464, conductor 5,249 to 5,252.

- The conversation specification (docs/plans/archive/CONVERSATION_SPEC.md, Q1, Q4, Q5,
  Q7) raised five measures with the same calls. instructions_bytes by 202
  (1,908 to 2,110): the instructions say how to ask a person, which a fresh
  agent in the mock run did as a comment nobody was shown. Each listing by 127
  (seat 33,856 to 33,983, seat+knowledge 43,122 to 43,249, conductor 46,779 to
  46,906): yield_claim opens with asking and wait_for_events states its 25
  second ceiling. bytes_received (seat 22,464 to 22,901, conductor 5,252 to
  5,386) and desk_full_bytes by 67 (3,537 to 3,604): each desk read carries
  the work.sub_issues_done lane (an open issue of the reader's whose every
  sub-issue is done), and a reader's own open question carries `answered`.

- Q3 of the conversation specification raised the seat's bytes_received by 36
  (22,901 to 22,937) with the same calls: an approval carries `ask_again`
  (false unless the operator sent the request back), 18 bytes on each approval
  an answer holds.

- Q8 of the conversation specification raised each listing by 8 (seat 33,983
  to 33,991, seat+knowledge 43,249 to 43,257, conductor 46,906 to 46,914):
  heartbeat_agent_run says athena-mcp checks the session's run in by itself,
  where it told the agent to call it repeatedly.

- The acceptance run of that specification then lowered them (seat 33,991 to
  33,883, seat+knowledge 43,257 to 43,095, conductor 46,914 to 46,806): a
  write that takes neither idempotency_key nor if_match no longer carries the
  one-line pointer to the retry-key rules, which two fresh agents read as
  "takes idempotency_key" on advance_desk_cursor and were refused; 54 bytes
  each on advance_desk_cursor and heartbeat_agent_run, and on open_my_notebook
  in seat+knowledge. The recovery specification (docs/plans/archive/RECOVERY_SPEC.md,
  R1, R5) moved six measures with the same calls. bytes_received (seat 22,937
  to 23,094, conductor 5,386 to 5,456) and desk_full_bytes by 157 (3,604 to
  3,761): a desk read while holding a claim names that claim as a move (157
  bytes), where a session with no memory was told nothing was asked of it, and
  the idle move carries the cursor to read from and says a session may end (70
  bytes). The seat and seat+knowledge listings rose by 18 (33,883 to 33,901,
  43,095 to 43,113) and the conductor's fell by 58 (46,806 to 46,748): six
  pointers to documents an agent cannot open are gone, heartbeat_agent_run
  names its usage keys where it pointed at one of those documents, and
  wait_for_events says an omitted `after` starts at the first event and that
  `wait` is in the answer only when it waited.

- R2.1 of the same specification raised the conductor's listing by 22 (46,748
  to 46,770): get_attention_ranking's signals take run_control_unread, a
  control that expired with no receipt, which the operator's card said nothing
  about.

- The acceptance run of that specification (R2.3) raised the three listings by
  91 (seat 33,901 to 33,992, seat+knowledge 43,113 to 43,204, conductor 46,770
  to 46,861): wait_for_events names the outcome asked, where a seat waiting in
  a loop read "timeout" five times beside a steer and never opened it, and
  acknowledge_run_control says a control acknowledged in time can be answered
  after it expires, where a seat hurried a steer because nothing said so. The
  seat listing is 8 bytes under its 34,000 target.

- The habit specification (docs/plans/archive/HABIT_SPEC.md, E1, E2, E3) lowered seven
  measures with the same calls. The three listings (seat 33,992 to 33,519,
  seat+knowledge 43,204 to 42,779, conductor 46,861 to 46,496): yield_claim
  lists an evidence item as a string or an object, with the object's shape
  written out once, on complete_claim, where the seat's listing carried it
  twice; `ref` leaves get_issue and get_issue_work_context, whose issue_id
  takes the key; and the generation, the handoff token and a question's
  attempted work and resume instructions are optional. Against that, every
  issue_id is listed as an integer or a string, since it takes a key (ATH-12)
  on every tool. instructions_bytes by 38 (2,110 to 2,072): the instructions
  say an issue's ETag has one value in one sentence, where they explained a
  second `_etag` beside it, and say once that issue_id is a number or a key.
  The seat's bytes_received by 258 (23,094 to 22,836), and
  work_context_full_bytes and work_context_brief_bytes by 86 each (4,733 to
  4,647, 1,595 to 1,509): the lean work context no longer carries the packet's
  own tag, which no tool takes and which a conductor passed to claim_issue as
  the issue's (412); explain=true carries it as work_context_etag. The seat
  listing is 481 bytes under its 34,000 target. E4 and E5 of the habit
  specification moved six measures with the same calls. bytes_received (seat
  22,836 to 22,480, conductor 5,456 to 3,686) and desk_full_bytes by 695
  (3,761 to 3,066): a lean desk leaves out a lane with nothing in it, where
  every read carried each empty lane's bounds; against that, the seat's two
  completions that leave their issue open each name who checks it now
  (to_check_by, and the words in the hint). The three listings rose by 160
  (seat 33,519 to 33,679, seat+knowledge 42,779 to 42,939, conductor 46,496 to
  46,656): wait_for_events says it goes on from the session's last answer and
  what `after` is still for (120), where 41 of 68 waits in the habit study
  re-read events the agent had been given, and my_desk says a lane with
  nothing in it is left out (40). The seat listing is 321 bytes under its
  34,000 target and 313 under where the habit specification started.

- E6, E7 and E8 of the habit specification raised five measures with the same
  calls. The seat's bytes_received by 518 (22,480 to 22,998) and
  work_context_full_bytes by 259 (4,647 to 4,906): a full work context carries
  its project's description and the pages it links (E8), where a seat whose
  issue linked no page searched the disk for the repository and asked; the
  day's project has a one-line description and links no page, so each of the
  seat's two full reads carries 259 bytes of it. The brief packet does not.
  The three listings by 79 (seat 33,679 to 33,758, seat+knowledge 42,939 to
  43,018) and, with delegate_issue and assign_issue, by 304 for the conductor
  (46,656 to 46,960): complete_claim leads with its two endings (E7.1), where
  four agents read twice that it does not close, and delegate_issue and
  assign_issue say what each is for (E6.2), where a conductor used both "to be
  sure". The seat listing is 242 bytes under its 34,000 target and 234 under
  where the habit specification started.

- The follow-ups from the habit specification's acceptance run (E11, E13)
  raised the three listings with the same calls. Each by 56 (seat 33,758 to
  33,814): complete_claim's evidence items may be strings, kept as kind note
  (E13), where a builder who finished with two lines of evidence was refused.
  seat+knowledge and the conductor by 792 more (43,018 to 43,866, 46,960 to
  47,808): unlink_issues joins them beside link_issues (E11), where a
  conductor that could block an issue and not unblock it filed two new issues
  in place of removing one link. The seat listing is 186 bytes under its
  34,000 target and 178 under where the habit specification started.

- The operator specification (docs/plans/archive/OPERATOR_SPEC.md, O1) raised
  seat+knowledge's listing by 663 (43,866 to 44,529): detach_label joins it
  beside attach_label (O1.2), where a profile that could label an issue could
  not unlabel it. It added listing_bytes_operator, the operator profile's
  listing for an admin token (77,875: the conductor's set plus the 31 tools an
  operator drives a fleet with, O1.1), measured as the others are; nobody
  plays it in the day. Before it, an operator's own session listed full, about
  120,000 bytes.

- M9 of the measured specification (docs/plans/archive/MEASURED_SPEC.md) lowered three
  listings with the same calls (seat 33,814 to 33,811, seat+knowledge 44,529
  to 44,526, operator 77,875 to 77,872) and held the conductor's at 47,808:
  list_notifications and get_issue_history take `cursor`, the read past a
  200-row inbox scan and past a cut narrative, where both answered truncated
  with no way on; it is listed as plain text (the route bounds it), and the
  two descriptions are shorter by what it costs.

- M4 of the measured specification (docs/plans/archive/MEASURED_SPEC.md, D93) lowered
  the seat's bytes_received by 356 (22,998 to 22,642) and desk_full_bytes by
  356 (3,066 to 2,710) with the same calls: an agent's claim, comment, yield
  or completion on an issue marks its own unread notifications about that
  issue read, so the notice of Sol's assignment to the issue it claimed in the
  seed is no longer on its first desk to acknowledge.

- M5 of the measured specification lowered the conductor's bytes_received by
  121 (3,686 to 3,565) with the same calls: the desk's grouped notification
  preview carries each group's newest event as verb, by, at and detail with
  the detail's authored_by, where it repeated the whole row (the notification
  and event ids, the actor id, a second timestamp and the target the group
  already names). Sol's first desk previews no notifications since M4, so
  desk_full_bytes does not move. M1 of the measured specification (D89) moves
  none of these measures: each ready item now carries the opening of its
  issue's body (about 300 characters with clipped, the call that reads the
  rest and authored_by), but Sol's first desk has nothing ready (it holds
  ATH-1) and no other desk the day reads lists a ready issue, and
  claim_next_ready's answer does not carry the lane. On a desk that lists
  ready work an opening adds its text and about 80 bytes, 150 when it is cut
  (tests/fleet_trial_ceilings.json records the rise there).

- The ready lane's issue_etag (each item carries the If-Match a direct
  claim_issue takes, so a seat asks about a queued issue with claim_issue and
  yield_claim and no get_issue between) lowered each listing by 1 (seat 33,814
  to 33,807, seat+knowledge 44,529 to 44,522, conductor 47,808 to 47,801,
  operator 77,875 to 77,865, the ceilings having stood a few bytes above the
  measured listings): claim_issue's description names my_desk work.ready among
  the places that tag comes from, paid for by saying the renewal threshold is
  3 by default where it said 3 unless the operator set it. No desk the day
  reads lists ready work, so no answer moves. That wording said the two names
  were one value, which tests/test_mcp_surface_slim.py keeps for the server
  instructions alone, and lost the same value the claim_issue description must
  say: restoring it, and saying the lease is 30 minutes, or lease_seconds,
  raised each listing by 2 (seat 33,807 to 33,809, seat+knowledge 44,522 to
  44,524, conductor 47,801 to 47,803, operator 77,865 to 77,867), 1 byte over
  where the listings stood before the ready lane's issue_etag and still under
  the ceilings that stood then. Integrating the measured specification's lanes
  (M9's cursor text, then M1's issue_etag sentence on claim_issue) sets the
  four listings to what the two measure together: 33,812 / 44,527 / 47,809 /
  77,873. The conductor's is 1 byte above its ceiling before the lanes
  (47,808), the issue_etag sentence's net cost; M2 lowers all four when it
  lands.

- The measured specification (docs/plans/archive/MEASURED_SPEC.md, M2) lowered six
  measures. The seat's tool_calls by 2 (18 to 16) and bytes_received by 2,603
  (22,998 to 20,395): a pickup answers with the claimed issue's brief work
  context as work, read in athena-mcp (D90), and the slice's carries the
  inherited contract and the generation the seat goes on, so the full and the
  brief work-context reads that followed the pickup are gone; the two pickups
  carry their work. The four listing ceilings fall to their measurements (seat
  33,814 to 33,670, seat+knowledge 44,529 to 44,385, conductor 47,808 to
  47,664, operator 77,875 to 77,728), each measured 138 bytes lower and 6 to 9
  below its ceiling before: the coordination_root selector's schema
  description, listed on claim_issue, keeps what decides a call and drops the
  implementer's note that the claim command validates it again (183 bytes),
  and claim_issue and claim_next_ready say their acquisition answers with work
  (45). work_context_brief_bytes is now measured on the slice pickup's work,
  the same object as get_issue_work_context(brief=true), and is unchanged.

- M3 of the same specification lowered the seat's tool_calls by 1 (16 to 15)
  and bytes_received by 1,378 (20,395 to 19,017): Sol's second pickup takes
  back its own answered question, and a claim by a handoff's own author
  resumes it in the same call (D91), so the answer carries the handoff resumed
  with Nova's reply and the resume_claim_handoff call and its answer are gone.
  It raised the four listing ceilings by 50 (seat 33,670 to 33,720,
  seat+knowledge 44,385 to 44,435, conductor 47,664 to 47,714, operator 77,728
  to 77,778), still 94 to 97 under where this specification started:
  claim_issue says it resumes your own open handoff and claim_next_ready that
  yours comes back resumed as resumed_handoff, where in the measured runs 6 of
  18 refusals were a seat resuming before its claim or completing before its
  resume.

- The first half of M5 (read once a session) raised the four listing ceilings
  by 49 (seat 33,720 to 33,769, seat+knowledge 44,435 to 44,484, conductor
  47,714 to 47,763, operator 77,778 to 77,827), still 45 to 48 under where
  this specification started (and the seat 39 under its measured listing
  then): get_issue_work_context takes repeat, the call a stub names to send a
  project page again, since a seat has no get_page (D92). The description says
  nothing more; the stub says the page was sent earlier in the session and
  names the call. The day's project links no page, so its reads are unchanged;
  tests/test_read_once.py measures a project that links a 1,600-character
  conventions page: a second read of a work context is 3,091 bytes where the
  first was 4,602. M3 was then narrowed (D91 reworded: a claim by the
  handoff's author resumes it once it is answered, by the ready rule's
  definition; unanswered, the question stays open on the operator's list,
  where a session that claims the issue only to look had withdrawn it). It
  raised the seat's bytes_received by 30 (19,017 to 19,047) with the same 15
  calls: every claim answer carries `waiting`, null unless the claimant's own
  question waits for an answer, 15 bytes on each of Sol's two pickups (its
  question was answered, so its second pickup still resumes it). It raised the
  four listing ceilings by 36 (seat 33,769 to 33,805, seat+knowledge 44,484 to
  44,520, conductor 47,763 to 47,799, operator 77,827 to 77,863), still 9 to
  12 under where this specification started: claim_issue and claim_next_ready
  say the own handoff is resumed once it is answered, where they said it was
  resumed. With all of the measured specification's lanes together (M1 to M9),
  every ceiling is what they measure as one: the seat 15 calls and 18,691
  bytes (18 and 22,998 before the lanes), the conductor 3,565, the desk 2,710,
  and the four listings 33,809 / 44,524 / 47,806 / 77,870, each below where it
  stood before the lanes.

- Round two of the measured specification (D95 to D97) raised three measures
  with the same calls, each for a stated reason. The seat's bytes_received by
  518 (18,691 to 19,209) and work_context_brief_bytes by 259 (1,509 to 1,768):
  over MCP the brief work context carries its project (D95), 259 bytes for the
  day's one-line description on each of Sol's two pickups. Once a claim
  answered with the brief packet, measured seats stopped reading the full one,
  the only place the project's conventions reached them (sessions that read it
  fell from 4 to 7 a run to 1 or 2), and commits under the harness's default
  author rose from none to 2, 3 and 9 a run. A project block this small is
  cheaper sent again than named, so it is whole on both pickups; one that
  links a page is one stub after the session's first claim
  (tests/test_claim_carries_project_rules.py measures a 1,300-character
  conventions page: the first claim carries it, later ones a stub). The four
  listings by 44 (seat 33,809 to 33,853, seat+knowledge 44,524 to 44,568,
  conductor 47,806 to 47,850, operator 77,870 to 77,914):
  get_issue_work_context says brief=true keeps project, its rules, whole once
  a session. The seat listing is 147 bytes under its 34,000 target. The
  conductor's bytes and the desk do not move: no desk the day reads lists a
  comment's notice unread, an answered question of the reader's own or a
  queued body past 300 characters.

- The review's fixes (docs/plans/reports/repo-review-2026-12-08.md, Z7) raised
  every listing with the same calls (seat 33,853 to 33,863, seat+knowledge
  44,568 to 44,578, conductor 47,850 to 47,860, operator 77,914 to 77,955):
  list_my_delegated_work says each row carries the issue_etag a claim takes,
  which the row always held and its REST model dropped, 10 bytes; and
  list_security_events names the two refusal verbs it could not be narrowed by
  and answered 500 for (login_throttled, removed_account_refused), 31 bytes on
  the operator's listing. The seat listing is 137 bytes under its 34,000
  target.

- The third review's Z17 (docs/plans/reports/repo-review-2026-12-08.md) lowered
  listing_bytes_operator by 38,874 (77,955 to 39,081), with every other
  measure unchanged: the operator profile is built on no other profile and
  carries 40 tools where it carried 77. In the 29 measured Athena runs the
  operator's sessions made 1,469 calls and used 17 of the 77; the profile is
  those, 19 levers for a bad day, and the four tools those point at. The 37
  that left are in `full`. No tool's description changed, so no other
  listing moved.

## `tests/fleet_trial_ceilings.json`

- The reviewer's scratch run against a live demo (2026-11-22) counted the same
  142 calls and 39 acknowledgements and 382,369 bytes: its longer ids and
  names, and put-down drains that re-read each seat's feed from its first
  cursor, account for the difference.

- F2 lowered bytes_received by 1,177 (from 359,252): the desk's ready-lane and
  not_offered meanings were shortened when they gained the review-request
  answer, and each desk read carries 107 fewer characters.

- C5 raised bytes_received by 440 (conductor 160, review 280): every review
  request row now carries reported_verdict and fulfillment_event_id.

- C6 raised bytes_received by 708 (conductor 149, design 150, build 205,
  review 204) with the same 142 calls and 39 acknowledgements: each my_desk
  answer's office carries `fence` with the comparison basis only, +627 over 11
  desk reads (the leases lane's meaning text is 7 characters shorter); the
  builder's lease, its claimed and renewed events and their notification say
  path_fence `lexical, root unknown` where they said `unresolved` (+99); and
  the work context's how_to_claim text is shorter, -18 over 14 reads net of
  the builder's lease in it.

- F12 lowered bytes_received by 105,650 (29.4%, from 359,223) with the same
  142 calls and 39 acknowledgements: every answer's text is sent as compact
  JSON instead of indented JSON (conductor -40,729 from 137,236; design
  -16,008 from 59,870; build -18,709 from 65,330; review -30,204 from 96,787).
  It is whitespace alone: each role's answers rendered as dd594b1 sent them
  total exactly the old ceilings, so no answer in this recipe is cut
  differently.

- C9 lowered tool_calls by 16 (conductor 73 to 57): one create_issue sets up a
  slice with its parent, assignee, delegate and blocker, so the recipe's setup
  is 5 calls where it was 21, and the four work-context reads made only for an
  ETag are gone.

- F7 lowered tool_calls by 36 and single_acks from 39 to 0: each put-down
  acknowledges what the desk previewed in one through_id call instead of one
  call per notification, and the conductor no longer lists its inbox to find
  the ids. single_acks now counts calls made with notification_id.

- W3 raised bytes_received with the same calls: every work-context answer
  carries the work_order report, and the conductor writes the outcome and its
  slices with the six-part template, so their bodies are longer.

- F8 raised bytes_received by 1,961 (conductor 811, design 359, build 452,
  review 339) with the same 90 calls: every claimed, lease_renewed,
  claim_completed, claim_yielded and claim_handoff_resumed event the agents'
  unfiltered drains read now carries its `generation` (and a yield or resume
  its `handoff_token`, a completion that reported one its `verdict`) as a
  field beside the unchanged detail. The trial's drains stay unfiltered, as
  the recipe requires for advancing the desk cursor, and it makes no positive
  wait, so the recipe's project-filtered wait adds no call here.

- A12 lowered tool_calls by 2 (design 18 to 17, build 22 to 21) and raised
  bytes_received by 219: the design and build seats no longer call current_run
  before a heartbeat, because the heartbeat reports on the session's run, and
  every claim_issue answer carries issue_etag beside the lease, about 91 bytes
  each (build 2, review 2).

- F11 raised bytes_received by 64 (build 48,020 to 48,084) with the same 88
  calls: the builder's approval_required answer carries events_after, and its
  hint names it.

- A13 raised bytes_received by 1,708 (conductor 306, design 505, build 522,
  review 375) with the same 88 calls: every expiry in a packet has its
  expires_in_seconds beside it, an empty asks.review_requests lane is present
  on each desk read, and timestamps are RFC 3339 UTC, one character longer
  than the stored shape.

- W4 raised bytes_received by 113 (review) with the same 88 calls: the answer
  to the reviewer's HOLD names the call that records the rule that would have
  prevented it.

- W5 raised bytes_received by 350 (conductor 70, design 70, build 70, review
  140) with the same 88 calls: each of the ten work-context reads carries the
  learnings lane, empty here.

- G10 raised bytes_received by 234 (conductor) with the same 88 calls: the
  issue reads and issue lists the conductor makes carry authored_by, who wrote
  each issue's current text.

- AD8 and AD6 raised bytes_received by 1,070 (design) with the same 88 calls:
  the design seat's work-context reads of the slice it holds carry your_lease
  (its generation, until and open_handoff_token), and the open handoff its
  second pickup returns carries the operator's answer under replies. The
  trial's scripted seats read the generation from the claim answer already, so
  no call goes.

- AD12 raised bytes_received by 233 (conductor) with the same 88 calls: when
  the conductor closes the last open slice, the outcome gets one children_done
  event, which the conductor's unfiltered drain reads. Being its own act it
  reaches no inbox; approval_consumed no longer notifies anyone, which this
  recipe's acknowledgements did not count.

- AD10 raised every role's bytes_received (conductor +94, design +170, build
  +168, review +170; total 235,740 to 236,342): each desk read carries
  identity.last_run, the run to continue.

- AD2 lowered every role's bytes_received (conductor 71,665 to 58,013, design
  46,650 to 30,789, build 48,844 to 32,824, review 69,183 to 47,237; total
  236,342 to 168,863) with the same 88 calls: my_desk and
  get_issue_work_context answer lean on MCP, without the fixed explanations
  athena://answers/glossary now holds once and without null-valued keys.

- AD5 raised every role's bytes_received (conductor +122, design +183, build
  +183, review +183; total 168,863 to 169,534): each desk read carries the
  asks.questions lane, the questions the reader can answer.

- AD4 raised every role's bytes_received (conductor +208, design +282, build
  +282, review +336; total 169,534 to 170,642): each desk read opens with
  next, its first moves.

- AD12's grouped desk preview lowered every role's bytes_received (total
  170,642 to 163,696): each desk read folds its notification preview one row
  per issue.

- K2 (docs/plans/archive/CONSOLIDATION_SPEC.md) raised every role's bytes_received
  with the same calls (conductor +15, design +292, build +106, review +84;
  total 163,696 to 164,193): a completion's `next`, its close's and the ready
  lane's open handoff are calls ({tool, arguments, hint}) where they were
  sentences, and every answer's timestamps are RFC 3339 (one character longer
  than storage's shape) whatever route answered.

- The conversation specification (docs/plans/archive/CONVERSATION_SPEC.md) raised
  bytes_received with the same 88 calls (conductor +134, design +992, build
  +201, review +201; total 164,193 to 165,721): each desk read carries the
  work.sub_issues_done lane (an open issue of the reader's whose every
  sub-issue is done), and a reader's own open question carries `answered`; the
  design seat's pickup of the issue it asked about carries the blocking
  question and the conductor's reply in open_handoff, where it carried a
  token.

- Q3 of the conversation specification raised the build seat's bytes_received
  by 18 (31,890 to 31,908; total 165,721 to 165,739) with the same 88 calls:
  an approval carries `ask_again` (false unless the operator sent the request
  back), 18 bytes on each approval an answer holds.

- The acceptance run of that specification lowered bytes_received by 48
  (design 32,419 to 32,401, build 31,908 to 31,896, review 45,195 to 45,177;
  total 165,739 to 165,691) with the same 88 calls: a delegation row's
  next_after_complete says to pass close_status with complete_claim, where it
  told an MCP agent to PATCH the issue status; 6 bytes shorter on each
  delegation row a seat's desk carries.

- The recovery specification (docs/plans/archive/RECOVERY_SPEC.md, R1.2) raised
  bytes_received by 350 (conductor 56,217 to 56,357, design 32,401 to 32,471,
  build 31,896 to 31,966, review 45,177 to 45,247; total 165,691 to 166,041)
  with the same 88 calls: the idle move carries the cursor to read from and
  says a session may end, 70 bytes on each of the five idle desk reads, where
  two sessions guessed the cursor and two waited minutes because nothing said
  they could stop.

- The habit specification (docs/plans/archive/HABIT_SPEC.md, E2, E3) lowered every
  role's bytes_received with the same 88 calls (conductor 56,357 to 56,143,
  design 32,471 to 32,299, build 31,966 to 31,752, review 45,247 to 44,861;
  total 166,041 to 165,055): the lean work context no longer carries the
  packet's own tag, which no tool takes and which a conductor passed to
  claim_issue as the issue's (412), 86 bytes on each of the ten work-context
  reads; and the packet of an issue its reader may claim says `claim_issue
  with issue_etag`, where it sent the reader to get_issue_lease first, 21
  bytes on six of them.

- E5 of the habit specification lowered every role's bytes_received with the
  same 88 calls (conductor 56,143 to 54,313, design 32,299 to 30,372, build
  31,752 to 29,812, review 44,861 to 43,704; total 165,055 to 158,201): a lean
  desk leaves out a lane with nothing in it, where each desk read carried
  every empty lane's bounds; against that, the five completions that leave
  their issue open each name who checks it now (to_check_by, and the words in
  the hint).

- M4 of the measured specification (docs/plans/archive/MEASURED_SPEC.md, D93) lowered
  the total to 87 calls and 158,017 bytes (from 88 and 158,201): an agent's
  claim, comment, yield or completion on an issue marks its own unread
  notifications about that issue read, so the design seat's put-down has
  nothing left to acknowledge (17 to 16 calls, 30,372 to 29,988 bytes) and
  build (29,812 to 29,756) and review (43,704 to 43,293) preview fewer
  notices. It raised the conductor's bytes_received by 667 (54,313 to 54,980)
  with the same 34 calls: its last desk previews the ten newest unread rows,
  and with the rows about the issue it commented on read, those ten reach a
  third issue's completion (15 unread where there were 22), one more group in
  the preview.

- M5 of the measured specification lowered every role's bytes_received with
  the same 87 calls (conductor 54,980 to 54,617, design 29,988 to 29,747,
  build 29,756 to 29,394, review 43,293 to 42,809; total 158,017 to 156,567):
  the desk's grouped notification preview carries each group's newest event as
  verb, by, at and detail with the detail's authored_by, where it repeated the
  whole row. The conductor stays 304 bytes over where M4 found it, for the
  reason M4 gives.

- M1 of the measured specification (D89) raised bytes_received with the same
  87 calls (design 29,747 to 30,431, build 29,394 to 30,054; total 156,567 to
  157,911): each ready item carries the opening of its issue's body with
  clipped and authored_by, so a seat sees what a queued issue asks before it
  claims any, where in the measured runs a seat that saw titles alone asked
  the operator about a low-priority issue one to two check-ins later than a
  folder agent. Design and build each read a desk with one issue ready twice,
  and each opening is that issue's whole body (254 and 242 characters; 342 and
  330 bytes on the desk).

- M5 then lowered bytes_received with the same 87 calls (design 30,431 to
  30,379, build 30,054 to 30,003, review 42,809 to 42,707; total 157,911 to
  157,706): a compact newest event whose detail is empty, as a comment's is
  (its words stay on the issue), carries neither the empty detail nor an
  authored_by for it, 51 bytes a group.

- The ready lane's issue_etag raised bytes_received with the same 87 calls
  (design 30,379 to 30,561, build 30,003 to 30,185; total 157,706 to 158,070):
  each ready item carries the If-Match a direct claim_issue takes, 91 bytes,
  so a seat asks the operator about a queued issue with claim_issue and
  yield_claim and no get_issue between (M1, D89); design and build each read a
  desk with one issue ready twice.

- Clipping the compact newest event's detail lowered bytes_received with the
  same 87 calls (conductor 54,617 to 54,432, review 42,707 to 42,657; total
  158,070 to 157,835): a detail over 200 characters is cut at a word, and a
  completion's (its lease generation and its report as JSON) is one line, its
  verdict and that the report is on the issue, each with clipped and the
  wait_for_events call that reads the event whole; with five unread
  completions carrying long reports the operator's desk had reached 38 KB of
  notification groups and the budget cut a To check row. The conductor now
  stands 119 bytes over where M4 found it.

- M2 of the measured specification (docs/plans/archive/MEASURED_SPEC.md) raised three
  seats' bytes_received with the same 88 calls (design 30,372 to 33,646, build
  29,812 to 33,376, review 43,704 to 47,324; total 158,201 to 168,659): each
  claim a seat makes that acquires answers with the issue's brief work context
  as work, read in athena-mcp (D90). The seats still read the full work
  context before work, as docs/CONDUCTOR_RECIPE.md has them do for the
  comments and the handoff the brief packet does not carry. The reason for the
  raise is measured: in the specification's runs 14 of 29 get_issue reads came
  straight after a claim that answered with the lease alone, and a call saved
  is worth more to a session than its bytes.

- M3 of the measured specification lowered the design seat's tool_calls by 1
  (17 to 16) and its bytes_received by 1,764 (33,646 to 31,882), and the
  total's (88 to 87 calls, 168,659 to 167,051 bytes): the design seat's second
  pickup takes back its own answered question, and a claim by a handoff's own
  author resumes it in the same call (D91), so the resume_claim_handoff call
  and its answer are gone. Every claim answer now says whether it resumed
  (`resumed`, `resumed_handoff`), which raised build's and review's
  bytes_received by 78 each (33,376 to 33,454, 47,324 to 47,402), 39 bytes on
  each of their two claims.

- M3's narrowing (D91: the author's claim resumes its handoff once it is
  answered; unanswered, the question stays open on the operator's list) raised
  bytes_received with the same 87 calls (design 31,882 to 31,923, build 33,454
  to 33,484, review 47,402 to 47,432; total 167,051 to 167,152): every claim
  answer carries `waiting`, null unless the claimant's own question waits for
  an answer, 15 bytes on each claim, and the ready lane's hint on a seat's own
  handoff says it is resumed once it is answered (the design seat's answered
  question is still resumed by its pickup). With all of the measured
  specification's lanes together (M1 to M9), every ceiling is what they
  measure as one: 86 calls (88 before the lanes) and 166,786 bytes (158,201).
  Design and build rise above either lane's own measure because their ready
  lanes carry M1's openings and issue_etag and their claims carry M2's work at
  once; the scripts still read the full work context after claiming, so those
  bytes buy them nothing here.

- Round two of the measured specification raised two desk reads with the same
  86 calls (total 166,786 to 167,183). Design by 255 (32,112 to 32,367): the
  desk it reads once its question is answered names the claim that resumes it,
  claim_issue with the tag the ready lane shows and a sentence saying so,
  where it named a work-context read (in the measured runs a seat made that
  read, 6.5 to 9.5 KB, before each such claim, and the claim then answered
  with the work again); and the notice of the operator's answer says what was
  said (D97). Build by 142 (33,857 to 33,999): the notice of the reviewer's
  HOLD comment on its desk says what was said, with whose words it is. In the
  measured runs a comment's notice said only that someone commented, and a
  seat read each such thread with list_issue_comments (8 to 12 calls a run) to
  learn it. The scripts make the same calls either way, so these bytes buy
  them nothing here.

- P2 (operator round three) raised the conductor's bytes_received by 1,249
  (54,432 to 55,681; total 167,183 to 168,432) with the same 34 calls and no
  acknowledgements: once the conductor has answered the completions it
  delegated, its desk carries work.checked, the completions it answers for
  that were answered this week, with who answered, when and how, so a session
  with no memory need not open each thread to learn which were checked. With
  that lane switched off the run measures the old ceiling exactly.

- P5 (the work an issue blocks) raised bytes_received with the same 86 calls
  (conductor 55,681 to 56,356, design 32,367 to 33,687, build 33,999 to
  35,379, review 46,385 to 47,075; total 168,432 to 172,497): a work context's
  dependencies.blocks carries, for each open issue the read issue blocks, the
  opening of its body, so whoever builds a slice reads what the slice after it
  will be built on. In the measured runs `delete` was built as a marker line
  left in the entries file in 7 of 21 Athena runs and in none of 8 folder
  runs, where every agent read the issue built on it; an Athena seat saw that
  issue's title alone. The scripts make the same calls either way, so these
  bytes buy them nothing here.

- Sending status_category on issue reads (repo-review-2026-12-08, Z7; the
  owner's decision of 2026-12-08) raised the conductor's bytes_received by 150
  (56,356 to 56,506; total 172,497 to 172,647) with the same 86 calls: each
  row of the two list_subtasks answers the conductor reads, three slices each,
  says what its status counts as, 25 bytes a row. A project names its own
  statuses, so `status` alone did not say whether a slice was finished; the
  rows were always built with the category and the read model dropped it.

## `tests/contract_agent_ceilings.json`

- F2 lowered bytes_received by 616 (from 147,207): the desk's ready-lane and
  not_offered meanings were shortened when they gained the review-request
  answer.

- C6 raised bytes_received by 312 (from 146,591) with the same 56 calls: each
  my_desk answer's office carries `fence` with the comparison basis only, +324
  over 6 desk reads; the work context's how_to_claim text is shorter, -12 over
  2 reads.

- F12 lowered bytes_received by 37,423 (25.5%, from 146,903) with the same 56
  calls: every answer's text is sent as compact JSON instead of indented JSON.
  The whitespace removed is 44,315 bytes; the seat's my_desk reads, which the
  budget cut, now carry more of the desk within the same budget (+6,892 bytes
  as dd594b1 would have rendered them).

- W3 raised bytes_received with the same 56 calls: each work-context answer
  carries the work_order report.

- F8 raised bytes_received by 1,031 (from 109,686) with the same 56 calls: the
  lease events the two seats drain carry their generation, handoff token and
  verdict as fields.

- A12 lowered tool_calls by 1 (56 to 55) and bytes_received by 39: the seat
  renews on the generation alone, so it no longer re-reads the issue for an
  ETag; the renewal hint is longer and claim answers carry issue_etag.

- F11 kept tool_calls at 55 and lowered bytes_received by 1,368: a claim_held
  refusal is followed by one quiet wait from its events_after cursor and then
  claim_next_ready, where it was followed by a lease read; the holder's
  lease_generation_required names its generation as a field, so the renewal
  follows with no lease read.

- A13 raised bytes_received by 1,333 with the same 55 calls: expiry seconds,
  the empty review-request lane and the RFC 3339 timestamps in every packet
  the two seats read.

- A refusal keeps the packet conventions, which raised bytes_received by 28:
  the claim_held refusal Terra meets carries its expiry in the one shape with
  expires_in_seconds beside it.

- C7 raised bytes_received by 30 with the same 55 calls: the one renewal Sol
  makes answers with renewals_without_progress, the count a holder reads
  before its claim is raised.

- W5 raised bytes_received by 70 with the same 55 calls: the two work-context
  reads carry the learnings lane, empty here.

- G10 raised bytes_received by 240 (from 110,771) with the same 55 calls: the
  issue reads the two seats make carry authored_by, who wrote the issue's
  current text.

- AD8 and AD6 raised bytes_received by 792 with the same 55 calls: the work
  context of an issue the seat holds carries your_lease, and an open handoff
  carries replies posted since the yield.

- AD10 raised bytes_received by 416 (111,803 to 112,219): each desk read
  carries identity.last_run.

- AD9 raised bytes_received by 220 (112,219 to 112,439): the one
  invalid_arguments refusal now carries violations by path, an example of the
  argument's shape and next naming the same tool.

- AD2 lowered bytes_received by 28,531 (112,439 to 83,908) with the same 55
  calls: my_desk and get_issue_work_context answer lean on MCP, without the
  fixed explanations athena://answers/glossary now holds once and without
  null-valued keys.

- AD5 raised bytes_received by 366 (83,908 to 84,274): each desk read carries
  the asks.questions lane.

- AD4 raised bytes_received by 728 (84,274 to 85,002): each desk read opens
  with next, its first moves.

- AD12's grouped desk preview lowered bytes_received by 4,741 (85,002 to
  80,261): each desk read folds its notification preview one row per issue.

- The dogfood verdict raised bytes_received by 56 (80,261 to 80,317) with the
  same 55 calls: the one invalid_arguments refusal's next hint also names
  valid_arguments, the list an unknown argument's refusal carries now that
  every tool refuses an argument it does not take.

- K2 (docs/plans/archive/CONSOLIDATION_SPEC.md) raised bytes_received with the same
  calls: a completion's `next`, its close's and the ready lane's open handoff
  are calls ({tool, arguments, hint}) where they were sentences, and every
  answer's timestamps are RFC 3339 (one character longer than storage's shape)
  whatever route answered. 80,317 to 80,748.

- The conversation specification (docs/plans/archive/CONVERSATION_SPEC.md) raised
  bytes_received by 740 (80,748 to 81,488) with the same 55 calls: each desk
  read carries the work.sub_issues_done lane (an open issue of the reader's
  whose every sub-issue is done), and a reader's own open question carries
  `answered`, and the ready lane's open handoff carries its blocking question
  and the replies posted since, where it carried a token.

- Q3 of the conversation specification raised bytes_received by 36 (81,488 to
  81,524) with the same 55 calls: an approval carries `ask_again` (false
  unless the operator sent the request back), 18 bytes on each approval an
  answer holds.

- The acceptance run of that specification lowered bytes_received by 108
  (81,524 to 81,416) with the same 55 calls: a delegation row's
  next_after_complete says to pass close_status with complete_claim, where it
  told an MCP agent to PATCH the issue status; 6 bytes shorter on each of the
  18 delegation rows the day reads.

- The lapsed-lease fix that followed that run raised bytes_received by 52
  (81,416 to 81,468) with the same 55 calls: on the one desk the day reads
  with a lapsed lease on an open issue, the move names the way back to the
  work (get_issue_work_context, then claim_issue again) where it said to clear
  the row, which had led a seat to complete its own unfinished issue and be
  offered nothing; the longer sentence costs more than the generation argument
  it no longer carries.

- The recovery specification (docs/plans/archive/RECOVERY_SPEC.md, R1) raised
  bytes_received by 212 (81,468 to 81,680) with the same 55 calls: a desk read
  while holding a claim names that claim as a move, where a session with no
  memory was told nothing was asked of it, and the idle move carries the
  cursor to read from and says a session may end.

- The habit specification (docs/plans/archive/HABIT_SPEC.md, E3) lowered
  bytes_received by 172 (81,680 to 81,508) with the same 55 calls: the lean
  work context no longer carries the packet's own tag, which no tool takes and
  which a conductor passed to claim_issue as the issue's (412); 86 bytes on
  each of the two work-context reads.

- E5 of the habit specification lowered bytes_received by 2,975 (81,508 to
  78,533) with the same 55 calls: a lean desk leaves out a lane with nothing
  in it, where each of the day's desk reads carried every empty lane's bounds;
  against that, the six completions that leave their issue open each name who
  checks it now (to_check_by, and the words in the hint).

- M4 of the measured specification (docs/plans/archive/MEASURED_SPEC.md, D93) lowered
  bytes_received by 3,280 (78,533 to 75,253) with the same 55 calls: an
  agent's claim, comment, yield or completion on an issue marks its own unread
  notifications about that issue read, so the seats' desk reads no longer
  preview notices about the work they took and finished.

- M5 of the measured specification lowered bytes_received by 1,689 (75,253 to
  73,564) with the same 55 calls: the desk's grouped notification preview
  carries each group's newest event as verb, by, at and detail with the
  detail's authored_by, where it repeated the whole row.

- The ready lane's issue_etag raised bytes_received by 546 (73,564 to 74,110)
  with the same 55 calls: each ready item carries the If-Match a direct
  claim_issue takes (the issue's strong ETag, about 90 bytes as JSON), so a
  seat asks the operator about a queued issue with claim_issue and yield_claim
  and no get_issue between (M1, D89). The seats' desk reads list six ready
  items between them; their issues have no body, so M1's openings added
  nothing here.

- M2 of the measured specification (docs/plans/archive/MEASURED_SPEC.md) raised
  bytes_received by 9,184 (78,533 to 87,717) with the same 55 calls: each of
  the eight claims the two seats make that acquire (six pickups, two
  claim_issue) answers with the issue's brief work context as work, read in
  athena-mcp (D90), about 1,150 bytes each. The script still reads the full
  work context where the loop it plays does. The reason for the raise is
  measured: in the specification's runs 14 of 29 get_issue reads came straight
  after a claim that answered with the lease alone, and a call saved is worth
  more to a session than its bytes.

- M3 of the measured specification raised bytes_received by 351 (87,717 to
  88,068) with the same 55 calls: every claim answer says whether the claim
  resumed the claimant's own open handoff (D91), `resumed` and
  `resumed_handoff`, 39 bytes on each of the nine claims the two seats make;
  the one handoff in the script is Sol's, taken over by Terra, so it is still
  resumed explicitly.

- M3's narrowing (D91: the author's claim resumes its handoff once it is
  answered; unanswered, the question stays open on the operator's list) raised
  bytes_received by 135 (88,068 to 88,203) with the same 55 calls: every claim
  answer carries `waiting`, null unless the claimant's own question waits for
  an answer, 15 bytes on each of the nine claims. With all of the measured
  specification's lanes together (M1 to M9): 55 calls and 83,780 bytes, what
  they measure as one. Against 78,533 before the lanes, the rise is M2's brief
  work context on each acquiring claim and M1's openings and issue_etag on
  each ready item, less M4's and M5's lighter desks; the scripted seats still
  read the full work context after claiming, which a model need not.

- Sending status_category on issue reads (repo-review-2026-12-08, Z7; the
  owner's decision of 2026-12-08) raised bytes_received by 150 (83,780 to
  83,930) with the same 55 calls: each of the six get_issue answers the two
  seats read says what the issue's status counts as, 25 bytes a read. A
  project names its own statuses, so `status` alone did not say whether an
  issue was finished.
