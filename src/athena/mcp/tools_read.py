"""Read and search tools.

Registered by mcp.server.build_server."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Annotated, Any, Literal

from pydantic import Field

from athena.aegis import fleet_attention, fleet_metrics, fleet_work, issue_narrative
from athena.core import authorship, next_call, tokens
from athena.core.notification_commands import MAX_ACKNOWLEDGE_IDS
from athena.mcp import results
from athena.mcp.results import ListResult, listing, paged, window
from athena.mcp.server import (
    ADDS,
    ANY_WRITE_SCOPE,
    CONDUCTOR,
    ERASES,
    FULL_ONLY,
    KNOWLEDGE,
    OPERATOR,
    READS,
    READ_ONLY,
    SEAT,
    SETS,
    AttentionLimit,
    AttentionWindowHours,
    AutomationScheduleAt,
    AutomationScheduleInterval,
    AutomationTriggerType,
    BodyOffset,
    CommentChars,
    CommentListLimit,
    DelegationLimit,
    DelegationOffset,
    EventLimit,
    FleetActorLimit,
    FleetAgentId,
    FleetMetricDate,
    FleetMetricId,
    FleetWorkLimit,
    IdempotencyKey,
    IssueHistoryLimit,
    IssueListLimit,
    ListCursor,
    ListOffset,
    ProjectId,
    RunId,
    WaitSeconds,
    WatchKind,
    WatchTargetId,
    WriteHint,
)

# The page size the search tool asks /search for, and the inbox's REST cap.
SEARCH_LIMIT = 20
NOTIFICATION_LIST_CAP = 200


def _issue_ref(ref: str | None, issue_id: int | None) -> str:
    """One issue for a read that takes a key itself: `issue_id`, the number, or
    `ref`, which is where a key given as `issue_id` arrives (server.named_issue)
    and the name these two tools listed before every tool took a key. Exactly
    one, so a call that names two issues cannot silently read one of them."""
    if (ref is None) == (issue_id is None):
        raise ValueError(
            "issue_id is required, once: an issue's number or its key (ATH-12)"
        )
    return ref if ref is not None else str(issue_id)


def work_context_read(*, brief: bool, explain: bool) -> dict[str, bool]:
    """The options get_issue_work_context reads its packet with: lean unless
    ``explain`` (AD2), which makes exactly the call this tool made before AD2.
    A brief packet is read with its project's rules (D95), which
    :func:`read_once` then sends once a session."""
    options = {"brief": True, "rules": True} if brief else {}
    if not explain:
        options["lean"] = True
    return options


#: The packet a claim that acquires answers with as ``work`` (M2): the one
#: get_issue_work_context(brief=true) reads, so the two are one object.
BRIEF_WORK = work_context_read(brief=True, explain=False)


def as_answered(packet, *, explain: bool):
    """A work-context packet as this session is answered it: without the
    packet's own tag, which only the explained packet carries, as
    ``work_context_etag``."""
    # Beside an issue, `_etag` is the issue's (habit E3.1): a conductor took
    # the last `_etag` it saw here to claim_issue, and was refused 412. The
    # packet's own tag goes by the name claim_next_ready gives it, and only
    # the explained packet carries it: no tool takes it.
    if isinstance(packet, dict) and "_etag" in packet:
        own = packet.pop("_etag")
        if explain:
            packet["work_context_etag"] = own
    return packet


#: What a project page sent earlier says in its place (M5, D92): where it
#: went and the call that sends it again, for an agent that never saw it.
PAGE_SENT_HINT = (
    "this page was sent whole earlier in this session and has not changed "
    "since; this call sends it again"
)
#: The same for a brief packet's whole project block (D95).
RULES_SENT_HINT = (
    "this project's description and pages were sent whole earlier in this "
    "session and have not changed since; this call sends them again"
)


@dataclass
class SessionMemory:
    """What one athena-mcp process remembers of what it sent: one server is
    one agent session, and the tools that answer with a work context (the
    read and the claims) share it. The server keeps none of this."""

    #: The project pages this session was sent whole, as they were sent, by
    #: page id (M5, D92), and each project's description likewise, by
    #: ``("project", id)`` (D95).
    pages_sent: dict[Any, str] = field(default_factory=dict)


def _project_pages(packet: Any) -> list | None:
    """The work context's project pages (``project.pages.items``), or None."""
    if not isinstance(packet, dict):
        return None
    pages = ((packet.get("project") or {}).get("pages") or {}).get("items")
    return pages if isinstance(pages, list) else None


def _page_digest(page: dict) -> str:
    """One page as it was sent, by content: any change to it, a cut
    included, is a different page."""
    text = json.dumps(page, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _whole_text(excerpt: Any) -> bool:
    """Whether a text excerpt carries its whole text: not clipped by the
    packet, nor by this answer's budget."""
    return (
        isinstance(excerpt, dict)
        and excerpt.get("truncated") is False
        and isinstance(excerpt.get("text"), str)
        and len(excerpt["text"]) == excerpt.get("total_chars")
    )


def _sent_whole(page: Any) -> bool:
    """Whether a page item carries its whole body."""
    return (
        isinstance(page, dict)
        and _whole_text(page.get("body"))
        and not page.get("unchanged")
    )


def _described(project: Any) -> tuple[tuple[str, int], str] | None:
    """A project block's own words (its name, key and description, with whose
    they are) as the memory's key and their digest, or None when the block is
    a stub or its description is not whole."""
    if not isinstance(project, dict) or not _whole_text(project.get("description")):
        return None
    own = {key: value for key, value in project.items() if key != "pages"}
    return ("project", project["id"]), _page_digest(own)


def read_once(
    packet: Any,
    sent: dict[Any, str],
    *,
    again: bool,
    under: tuple[str, ...] = (),
) -> Any:
    """The work context with each project page this session was already sent
    whole, and that has not changed since, as a stub that names the call that
    sends it again (M5 of docs/plans/archive/MEASURED_SPEC.md, D92).

    A project's conventions page travels with every work context of its
    issues: about a quarter of a 6.6 KB packet, read 1.73 times per issue in
    the measured runs. ``sent`` is this athena-mcp process's memory, by page
    id, of the page as it was sent; the server keeps nothing, so a new session
    (or a restart) is sent every page whole. A page is remembered only as the
    answer carried it after its budget, and only whole; a changed page differs
    from what was remembered and is sent whole again. ``again`` (repeat=true,
    or explain=true, which answers what REST answers) sends every page whole.

    A brief packet carries its project so that a session is sent its rules
    once (D95): when its description and every page were sent whole and are
    unchanged, the whole block is one stub. ``under`` is where the packet
    sits in the tool's answer: a claim's is its ``work``."""
    pages = _project_pages(packet)
    if pages is None:
        return packet
    if not again:
        issue_id = packet["issue"]["id"]
        project = packet["project"]
        known = [
            isinstance(page, dict)
            and page.get("id") in sent
            and sent[page["id"]] == _page_digest(page)
            for page in pages
        ]
        described = _described(project)
        if (
            packet.get("brief") is True
            and all(known)
            and described is not None
            and sent.get(described[0]) == described[1]
        ):
            packet["project"] = _shorter(project, _project_stub(project, issue_id))
        else:
            project["pages"]["items"] = [
                _shorter(page, _page_stub(page, issue_id)) if seen else page
                for page, seen in zip(pages, known, strict=True)
            ]

    def remember(answer: dict[str, Any]) -> None:
        shown: Any = answer
        for step in under:
            shown = shown.get(step) if isinstance(shown, dict) else None
        for page in _project_pages(shown) or ():
            if _sent_whole(page):
                sent[page["id"]] = _page_digest(page)
        described = _described((shown or {}).get("project"))
        if described is not None:
            sent[described[0]] = described[1]

    results.when_sent(remember)
    return packet


def _project_stub(project: dict, issue_id: int) -> dict:
    """A brief packet's project block sent earlier, in place: what names it,
    who wrote that, that it is unchanged, and the call that sends it again."""
    stub = {key: project[key] for key in ("id", "key", "name") if key in project}
    if authorship.KEY in project:
        stub[authorship.KEY] = project[authorship.KEY]
    stub["unchanged"] = True
    stub["next"] = next_call.call(
        "get_issue_work_context",
        RULES_SENT_HINT,
        issue_id=issue_id,
        brief=True,
        repeat=True,
    )
    return stub


def _shorter(page: dict, stub: dict) -> dict:
    """The stub, where it is shorter than the page it stands for: a page of a
    line or two is cheaper sent again than named."""
    return (
        stub if results.serialized_size(stub) < results.serialized_size(page) else page
    )


def _page_stub(page: dict, issue_id: int) -> dict:
    """A project page sent earlier, in place: what names it, who wrote its
    title, that it is unchanged, and the call that sends it again."""
    stub = {"kind": "page", "id": page["id"], "title": page.get("title")}
    if authorship.KEY in page:
        stub[authorship.KEY] = page[authorship.KEY]
    stub["unchanged"] = True
    stub["next"] = next_call.call(
        "get_issue_work_context", PAGE_SENT_HINT, issue_id=issue_id, repeat=True
    )
    return stub


def _comment_row(row: dict, include_body: bool, max_chars: int) -> dict:
    """A comment as a list row: an excerpt by default, or its body up to
    ``max_chars``, marked when cut and naming the call that reads the rest of
    it (get_issue_comment, from where the cut ends)."""
    body = row.get("body") or ""
    if not include_body:
        shaped = results.summary(row)
        shaped["excerpt"] = body[: results.EXCERPT_CHARS]
        shaped["body_chars"] = len(body)
        return shaped
    if len(body) <= max_chars:
        return row
    more = {
        "tool": "get_issue_comment",
        "arguments": {
            "issue_id": row["issue_id"],
            "comment_id": row["id"],
            "body_offset": max_chars,
        },
    }
    return {
        **row,
        "body": body[:max_chars],
        results.TRUNCATED_KEY: {"body": {"total_chars": len(body), "next": more}},
    }


def register_read_tools(
    tool, mutation_tool, client, memory: SessionMemory | None = None
) -> None:
    #: Where this session's waits have read to, by the filters of the read
    #: (habit E4.1). One server is one session, so this is the session's.
    wait_places: dict[tuple, int] = {}
    pages_sent = (memory or SessionMemory()).pages_sent

    # --- search & read ------------------------------------------------------

    @tool(scope=READ_ONLY, profiles=KNOWLEDGE)
    def search(
        query: str, kind: str | None = None, offset: ListOffset = 0
    ) -> ListResult:
        """Full-text search of issues and pages (kind='issue' or 'page' narrows):
        ranked hits with title and snippet."""
        hits = client.search(query, kind=kind, limit=SEARCH_LIMIT, offset=offset)
        return paged(hits, limit=SEARCH_LIMIT, offset=offset)

    @tool(scope=READ_ONLY, profiles=(SEAT, OPERATOR))
    def search_work(
        q: str, limit: IssueListLimit = 50, cursor: ListCursor | None = None
    ) -> ListResult:
        """Find issues with a work query: `field:value` atoms joined by AND, `-`
        negates one, e.g. `is:open assignee:@me sort:priority-desc`. Fields:
        is:(open|closed|archived|unassigned), has:(blockers|parent|children|
        labels), status:, priority:, label:, project:(id|KEY|none),
        sprint:(id|none), assignee:(id|@me|none), sort:(created|id|priority|
        status)-(asc|desc). Bare words and "quoted phrases" match title and
        body. Archived issues need is:archived. An unknown field is an error
        naming it, never an empty result."""

        def fetch(rows: int) -> results.CursorPage:
            page = client.search_work(q, limit=rows, cursor=cursor)
            summaries = [results.summary(row) for row in page["issues"]]
            return summaries, page["next_cursor"], page["has_more"]

        return results.cursor_page(fetch, limit=limit)

    @tool(scope=READ_ONLY, profiles=FULL_ONLY)
    def count_work(q: str) -> dict:
        """How many issues a work query matches, ignoring paging — so a bounded
        page can be reported as "50 of 340" rather than as the whole answer."""
        return client.count_work(q)

    @tool(scope=READ_ONLY, profiles=FULL_ONLY)
    def read_page_embeds(page_id: int) -> ListResult:
        """Resolve a Mentor page's live embeds to DATA, as you.

        A page can carry ```athena blocks that show real work — an issue list, a
        count, a single issue — rendered fresh whenever anyone looks. This returns
        what those blocks resolve to for YOUR visibility, as structured rows
        rather than the HTML a browser gets.

        Use it on an issue's runbook page to see the live work the runbook points
        at, instead of re-deriving it from the prose around it. Each result has a
        `kind` and either its data or an `error` saying why that block did not
        render. Nothing here is stored on the page: the page holds the directive,
        the data is resolved per reader."""
        return listing(client.page_embeds(page_id))

    @tool(scope=READ_ONLY, profiles=FULL_ONLY)
    def link_graph(
        kind: str, id: int, depth: int | None = None, max_nodes: int | None = None
    ) -> dict:
        """The link neighbourhood around an issue or page, as you can see it.

        `kind` is "issue" or "page". Returns positioned nodes and edges — the same
        graph the browser draws, as data rather than a picture. Adjacency is
        undirected: what points here and what this points at are both neighbours.

        Bounded on purpose: depth 2 and 40 nodes by default. When the ceiling
        bites, `truncated` is true and `total` says how many visible nodes were
        within range — so a partial neighbourhood is never mistaken for the whole
        one. Nodes you cannot see are absent, and do not conduct a path.

        Use it to orient before editing: what already references this runbook, and
        what does it reach."""
        return client.link_graph(kind, id, depth, max_nodes)

    @tool(scope=READ_ONLY, profiles=FULL_ONLY)
    def related_items(kind: str, id: int, limit: int | None = None) -> dict:
        """What cites what this cites, but is NOT linked to it yet.

        `kind` is "issue" or "page". Co-citation over the same links the graph
        walks, derived at read time: each item shares at least one
        link-neighbour with the focus, ranked by how many (`shared`), and
        everything already linked directly is deliberately absent — backlinks
        and outgoing links answer that. This answers the question they cannot:
        what belongs to the same cluster with no edge saying so yet.

        Bounded (10 by default); `truncated`/`total` disclose what the bound
        cut. Nodes you cannot see are absent AND do not raise anyone's score.

        Use it before starting work an issue describes: the runbook nobody
        linked, the sibling issue solving the same subsystem."""
        return client.related_items(kind, id, limit)

    @tool(scope=READ_ONLY, profiles=FULL_ONLY)
    def project_timeline(
        project_id: ProjectId,
        max_per_lane: int | None = None,
        max_items: int | None = None,
    ) -> dict:
        """A project's roadmap: sprint lanes, the issues in them, and the declared
        dependencies between those issues — as positioned data, the same picture
        the browser draws.

        Lanes run in date order (sprints with dates first, then undated ones, then
        the backlog), but lane WIDTH is not a duration — sprint dates are optional,
        so the order is the only time claim made. Each card carries its issue's
        status and category, so you can see what is done without another lookup.

        Bounded on purpose: each lane draws its first few issues and the whole
        picture has a ceiling. `truncated` and the per-lane `shown`/`total` say
        what was left out, and `edges_outside` counts dependencies whose other end
        is not on this picture — nothing is silently dropped. Issues you cannot
        see, and archived ones, are absent.

        This is a read. To move an issue between sprints use the issue's own
        sprint assignment; nothing here schedules or reorders work."""
        return client.project_timeline(
            project_id, max_per_lane=max_per_lane, max_items=max_items
        )

    @tool(scope=READ_ONLY, profiles=FULL_ONLY)
    def unlinked_mentions(kind: str, id: int, limit: int | None = None) -> dict:
        """Documents whose text NAMES this issue/page without linking to it.

        `kind` is "issue" or "page". A page is named by its title; an issue by its
        key (ATH-12), never its title. Each result carries the source and an
        excerpt showing the mention in context.

        This is a READ. It proposes edges and creates none — use `link_mention` to
        take one. Occurrences inside code fences, inline code, existing [[refs]],
        and link targets are deliberately not mentions.

        Use it after writing a page: find the docs that already talk about it and
        connect them, instead of hoping someone links it later."""
        return client.unlinked_mentions(kind, id, limit)

    # Writes EITHER module depending on source_kind; the route still enforces
    # the precise scope, this only decides presentation. Not idempotent: it
    # rewrites the next unlinked mention. Not destructive: a page keeps the
    # version it replaced and an issue the body it replaced (F10).
    @mutation_tool(
        scope=ANY_WRITE_SCOPE,
        profiles=FULL_ONLY,
        hints=WriteHint(destructive=False, idempotent=False),
    )
    def link_mention(
        source_kind: str,
        source_id: int,
        target_kind: str,
        target_id: int,
        if_match: str | None = None,
    ) -> dict:
        """Rewrite the SOURCE document so its first unlinked mention of the target
        becomes a real reference.

        This edits `source_id` — not the target — through the ordinary page/issue
        command, so it keeps the text it replaced, records an edit event, and is
        attributed to you like any other write. It rewrites ONE occurrence; call
        again for the next. For an issue source, if_match (the issue's `_etag`)
        is required, as for any issue body edit: without it the call is refused
        428.

        Refused with 409 if the mention is no longer there (the body changed under
        you). That is deliberate: editing anyway would rewrite text you never
        read."""
        return client.link_mention(
            source_kind, source_id, target_kind, target_id, if_match=if_match
        )

    @tool(scope=READ_ONLY, profiles=SEAT)
    def list_my_delegated_work(
        include_closed: bool = False,
        limit: DelegationLimit = 50,
        offset: DelegationOffset = 0,
    ) -> dict:
        """Issues delegated to you (open ones unless include_closed), each
        with its assignee, who delegated it, its visible open blockers and its
        issue_etag to claim it. Page with has_more and next_offset. Claims
        nothing."""
        inbox = client.list_my_delegated_work(
            include_closed=include_closed,
            limit=limit,
            offset=offset,
        )
        for item in inbox.get("items", []):
            item["issue"] = results.summary(item["issue"])
        return inbox

    # An admin read: the route carries the admin dependency
    # (aegis/fleet_work_api.py).
    @tool(scope=tokens.ADMIN_SCOPE, profiles=OPERATOR, hints=READS)
    def get_fleet_active_work(
        agent_id: FleetAgentId | None = None,
        limit: FleetWorkLimit = fleet_work.DEFAULT_LIMIT,
        attention_state: Literal["needs_attention", "observed"] | None = None,
    ) -> dict:
        """Admin-only view of agent-held issue claims. Joins each lease to its
        exact tagged claim run, cooperative check-in, visible blockers, and replay
        readiness. Reporting is an observation, never proof that a process is alive
        or executing work; use attention_reasons to steer by exception.

        Rows needing attention are returned FIRST, and attention_state='needs_attention'
        returns only those. `examined_count` says how many rows the attention
        decision saw: on a clipped fleet, a summary of "0 need attention" means
        "none of these did", not "none exist"."""
        return client.get_fleet_active_work(
            agent_id=agent_id, limit=limit, attention_state=attention_state
        )

    @tool(scope=READ_ONLY, profiles=(SEAT, OPERATOR))
    def get_issue(
        ref: str | None = None,
        issue_id: int | None = None,
        body_offset: BodyOffset = 0,
    ) -> dict:
        """Get one issue; issue_id is its number or its key ('ATH-12'). Its
        `_etag` is the if_match a guarded update takes. A long body is cut;
        body_offset reads on."""
        issue = client.get_issue(_issue_ref(ref, issue_id))
        return results.from_offset(issue, "body", body_offset)

    # The one packet read before work: the issue, its twenty newest comments and
    # recent activity in one answer. On the budget test's issue (sixty comments),
    # 16,000 leaves the description 938 characters beside twenty comment excerpts
    # and three events; 32,000 leaves it 16,936. The rest is one get_issue away.
    @tool(scope=READ_ONLY, profiles=(SEAT, OPERATOR), budget=32_000)
    def get_issue_work_context(
        ref: str | None = None,
        issue_id: int | None = None,
        brief: bool = False,
        explain: bool = False,
        repeat: bool = False,
    ) -> dict:
        """A bounded, current packet: one visible issue (issue_id: its number
        or key) and its visible supporting docs. brief=true keeps
        issue, issue_etag, project (its rules, whole once a session),
        dependencies, warnings and work_order. work_order
        names the six body parts present and missing; check success_criteria
        before you claim. claim_handoffs.open is the handoff awaiting resume.
        Not a claim or lease; it does not guarantee readiness, unblocked
        status, liveness or replayability. explain=true inlines
        athena://answers/glossary."""
        packet = client.get_issue_work_context(
            _issue_ref(ref, issue_id),
            **work_context_read(brief=brief, explain=explain),
        )
        return read_once(
            as_answered(packet, explain=explain),
            pages_sent,
            again=repeat or explain,
        )

    @tool(scope=READ_ONLY, profiles=(CONDUCTOR, OPERATOR))
    def get_issue_history(
        issue_id: int,
        limit: IssueHistoryLimit = issue_narrative.DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> dict:
        """An issue's run narrative; each item cites its source."""
        older = {} if cursor is None else {"cursor": cursor}

        # A page that leaves older events out names the read that goes on
        # below it (M9): before, the budget cut it with no way back.
        def read_on(answer: dict, asked: int) -> dict | None:
            below = answer.get("next_cursor")
            if below is None:
                return None
            arguments = {"issue_id": issue_id, "cursor": below}
            if asked != issue_narrative.DEFAULT_LIMIT:
                arguments["limit"] = asked
            return {"tool": "get_issue_history", "arguments": arguments}

        return results.cursor_object(
            lambda rows: client.get_issue_history(issue_id, limit=rows, **older),
            limit=limit,
            field="items",
            reader=read_on,
        )

    @tool(scope=READ_ONLY, profiles=(CONDUCTOR, OPERATOR))
    def get_issue_prior_text(
        issue_id: int, event_id: int, body_offset: BodyOffset = 0
    ) -> dict:
        """The title and body one edit replaced, as they were. event_id is the
        issue_edited event an `edit` item of get_issue_history names in
        prior_text.next; a field the edit left alone is null. body_offset reads
        on a cut prior_body. The operator's undo restores it."""
        answer = client.get_issue_prior_text(issue_id, event_id)
        return results.from_offset(answer, "prior_body", body_offset)

    @tool(scope=READ_ONLY, profiles=CONDUCTOR)
    def get_attention_ranking(
        signals: list[fleet_attention.AttentionSignal] | None = None,
        window_hours: AttentionWindowHours = fleet_attention.DEFAULT_WINDOW_HOURS,
        limit: AttentionLimit = 20,
    ) -> dict:
        """The bounded "Now" queue you may see: your claim and control rows,
        claims and blockers on issues you answer for (assignee, or delegator of
        the holder), and a HOLD or BLOCKED report there as `held_report` until
        someone else acts. Each row cites source, reason and freshness, and
        labels a next action it never takes. A lapsed lease you answer for is
        recorded once as a `lease_lapsed` event."""
        return client.get_attention_ranking(
            signals=signals,
            window_hours=window_hours,
            limit=limit,
        )

    @tool(scope=READ_ONLY, profiles=OPERATOR)
    def get_fleet_metrics(
        start: FleetMetricDate | None = None,
        end: FleetMetricDate | None = None,
        project_id: FleetMetricId | None = None,
        actor_id: FleetMetricId | None = None,
        actor_limit: FleetActorLimit = fleet_metrics.DEFAULT_ACTOR_LIMIT,
    ) -> dict:
        """Read bounded issue throughput for this token's visible scope. Dates are
        UTC YYYY-MM-DD bounds in [start,end); provide both or neither. Created and
        completed are typed event flow, and completion attribution belongs to the
        event performer. Cycle timing requires a full-visibility admin token;
        partial-visibility responses mark it unavailable."""
        return client.get_fleet_metrics(
            start=start,
            end=end,
            project_id=project_id,
            actor_id=actor_id,
            actor_limit=actor_limit,
        )

    @tool(scope=READ_ONLY, profiles=(SEAT, OPERATOR))
    def list_issue_comments(
        issue_id: int,
        limit: CommentListLimit = 40,
        cursor: ListCursor | None = None,
        include_body: bool = False,
        max_chars: CommentChars = 4_000,
    ) -> ListResult:
        """One issue's comments, oldest first, each an excerpt;
        include_body=true gives bodies up to max_chars, get_issue_comment one
        whole."""

        def fetch(rows: int) -> results.CursorPage:
            page = client.list_issue_comments(issue_id, limit=rows, cursor=cursor)
            shaped = [
                _comment_row(row, include_body, max_chars) for row in page["comments"]
            ]
            return shaped, page["next_cursor"], page["has_more"]

        return results.cursor_page(fetch, limit=limit)

    @tool(scope=READ_ONLY, profiles=(SEAT, OPERATOR))
    def get_issue_comment(
        issue_id: int, comment_id: int, body_offset: BodyOffset = 0
    ) -> dict:
        """One comment whole; a long body is cut and body_offset reads on."""
        return results.from_offset(
            client.get_issue_comment(issue_id, comment_id), "body", body_offset
        )

    @tool(scope=READ_ONLY, profiles=(SEAT, OPERATOR))
    def wait_for_events(
        after: int | None = None,
        wait: WaitSeconds = 25,
        kind: str | None = None,
        target: int | None = None,
        actor_id: int | None = None,
        actor_type: Literal["agent", "human"] | None = None,
        run_id: str | None = None,
        parent_run_id: str | None = None,
        verb: str | None = None,
        project_id: ProjectId | None = None,
        mine: bool = False,
        limit: EventLimit = 50,
    ) -> dict:
        """Events you may read, ascending, in place of a sleep loop: it holds
        up to `wait` seconds (25 at most; 0 answers at once) until one lands.
        It goes on from this session's last answer to the same filters (at
        first, from the first event): `after` is only to start elsewhere or,
        with wait=0, to read again.
        project_id or mine=true (issues you are assigned, delegated or
        created) narrows what answers. Returns {events, next_after, has_more}
        and, when it waited, wait: {outcome, ...}; outcome is event, asked (a
        run control waits: see _asked), timeout (next_after is your cursor) or
        capacity (back off, then wait again).
        It first records a lapsed lease you answer for as one `lease_lapsed`
        event. A filtered read can omit events, so its next_after cannot
        justify advancing the desk cursor."""
        # Where this session is in each read (habit E4). Three of four agents
        # that waited sent their first cursor again and again: 41 of 68 waits
        # answered at once with events the agent had already been given.
        read = (
            kind,
            target,
            actor_id,
            actor_type,
            run_id,
            parent_run_id,
            verb,
            project_id,
            mine,
        )
        place = wait_places.get(read, 0)
        behind = place > 0 and (after is None or after < place)
        # Left out, or behind while waiting: go on. Behind with wait=0 is a
        # deliberate second read, answered from where it asked.
        goes_on = behind and (after is None or wait > 0)
        answer = client.wait_for_events(
            after=place if goes_on else after,
            wait=wait,
            kind=kind,
            target=target,
            actor_id=actor_id,
            actor_type=actor_type,
            run_id=run_id,
            parent_run_id=parent_run_id,
            verb=verb,
            project_id=project_id,
            mine=mine,
            limit=limit,
        )
        if not isinstance(answer, dict):
            return answer
        if goes_on:
            answer["continued_from"] = place
        elif behind:
            # Asked for again, on purpose: say how much of it is not news.
            answer["repeated"] = sum(
                1 for event in answer.get("events") or [] if event["id"] <= place
            )
        reached = answer.get("next_after")
        if isinstance(reached, int) and reached > place:
            wait_places[read] = reached
        return answer

    @tool(scope=READ_ONLY, profiles=SEAT)
    def get_idempotency_key(key: str) -> dict:
        """After a keyed write timed out or was refused idempotency_in_progress
        or idempotency_indeterminate: what a retry under your key would meet
        (`state`, the request, and `retry` in words)."""
        return client.get_idempotency_key(key)

    @tool(scope=READ_ONLY, profiles=(SEAT, OPERATOR))
    def list_notifications(
        unread: bool = False,
        limit: int = 50,
        offset: ListOffset = 0,
        group: Literal["issue", "none"] = "issue",
        # Plain text in the listing: the route bounds it, and every byte of a
        # seat's listing is paid each session (M9 holds the listing ceiling).
        cursor: str | None = None,
    ) -> ListResult:
        """Your inbox: mentions, watched changes, delegations, lapsed
        leases. Default: one row per target with count, unread, verbs, newest
        row and unread_ids (ids for mark_notification_read); group="none"
        lists rows. target_state "completed_by_you": you completed a claim on
        it since."""

        def resume(kept: int) -> dict[str, object]:
            return {"offset": offset + kept}

        if group == "issue":
            # One grouped read scans the newest 200 rows (from `cursor`). Past
            # them, `next` names the cursor that groups the following 200 (M9):
            # it used to say truncated with no next on every inbox over 200.
            answer = client.list_notification_groups(
                unread=unread,
                limit=min(offset + limit + 1, NOTIFICATION_LIST_CAP),
                cursor=cursor,
            )
            groups = answer["items"]
            page = groups[offset : offset + limit]
            if len(groups) > offset + limit:
                # More groups in this scan than the page holds.
                return listing(
                    page, truncated=True, next=resume(len(page)), resume=resume
                )
            if answer.get("has_more") and answer.get("next_cursor"):
                # Older rows of a listed target are not counted here; the next
                # scan counts them.
                below: dict[str, object] = {"cursor": answer["next_cursor"]}
                if offset:
                    below["offset"] = 0
                return listing(page, truncated=True, next=below, resume=resume)
            return listing(page, resume=resume)
        if cursor is not None:
            raise ValueError(
                'cursor pages the grouped inbox; with group="none" use offset'
            )
        return window(
            lambda rows: client.list_notifications(unread=unread, limit=rows),
            limit=limit,
            offset=offset,
            cap=NOTIFICATION_LIST_CAP,
        )

    # An acknowledgement moves a marker forward; what it acknowledges stays
    # readable.
    @mutation_tool(scope=ANY_WRITE_SCOPE, profiles=(SEAT, OPERATOR), hints=SETS)
    def mark_notification_read(
        notification_id: WatchTargetId | None = None,
        ids: Annotated[
            list[WatchTargetId] | None,
            Field(min_length=1, max_length=MAX_ACKNOWLEDGE_IDS),
        ] = None,
        through_id: WatchTargetId | None = None,
        idempotency_key: IdempotencyKey | None = None,
    ) -> dict | None:
        """Mark your notifications read, after handling them. Pass exactly one:
        notification_id (one read or not yours: 404), ids (answers {count,
        not_found}) or through_id (every unread one up to that id; answers
        {count}). It acknowledges reading, not completion."""
        given = [
            name
            for name, value in (
                ("notification_id", notification_id),
                ("ids", ids),
                ("through_id", through_id),
            )
            if value is not None
        ]
        if len(given) != 1:
            raise ValueError("pass exactly one of notification_id, ids or through_id")
        if notification_id is not None:
            return client.mark_notification_read(
                notification_id, idempotency_key=idempotency_key
            )
        return client.acknowledge_notifications(
            ids=ids, through_id=through_id, idempotency_key=idempotency_key
        )

    @mutation_tool(scope=ANY_WRITE_SCOPE, profiles=FULL_ONLY, hints=SETS)
    def watch(target_kind: WatchKind, target_id: WatchTargetId) -> None:
        """Subscribe YOUR inbox to a target so you learn it changed without
        re-reading it.

        'space' is the one to reach for when a space is your fleet's shared
        memory: it delivers the space's own lifecycle events AND every event on
        every page inside it — created, edited, archived, commented, deleted.
        That is a firehose by design. Per-watch priority, mute, and digest
        preferences shape the read-time projection without creating delivery or
        a second event store; `unwatch` alone stops future fan-out. 'page' follows
        one document, 'issue' one work item.

        Watching twice is a no-op. Watching something you cannot see subscribes
        you to nothing you can read: the inbox filters by visibility at read
        time, so the notifications simply never surface."""
        return client.watch(target_kind, target_id)

    # Destructive: deletes the watch's preference with it.
    @mutation_tool(scope=ANY_WRITE_SCOPE, profiles=FULL_ONLY, hints=ERASES)
    def unwatch(target_kind: WatchKind, target_id: WatchTargetId) -> None:
        """Unsubscribe YOUR inbox from a target you are watching. Errors 404 if
        you were not watching it — the refusal distinguishes "stopped" from
        "was never subscribed", which a silent success would blur."""
        return client.unwatch(target_kind, target_id)

    # Liveness: every call refreshes last-seen (and usage counts again). The
    # session's own timer sends the same PUT (mcp/checkins.py).
    @mutation_tool(scope=ANY_WRITE_SCOPE, profiles=SEAT, hints=ADDS)
    def heartbeat_agent_run(
        run_id: RunId | None = None, usage: dict | None = None
    ) -> dict:
        """Report usage for this session's run (omit run_id); athena-mcp
        checks the run in by itself. Optional usage is the work since your
        last report (keys: model, input_tokens, output_tokens, cached_tokens,
        estimated_cost with currency, reported_at). Takes no idempotency key:
        report each usage interval only once."""
        return client.heartbeat_agent_run(run_id, usage)

    # In the seat profiles (AD10, D32): a seat continues the run my_desk names
    # under identity.last_run instead of scattering one slice over processes.
    @tool(scope=READ_ONLY, profiles=SEAT)
    def begin_run(
        run_id: RunId,
        parent_run_id: RunId | None = None,
        fork_from_event_id: int | None = None,
    ) -> dict:
        """Tag later writes with run_id: continue my_desk's identity.last_run,
        or start new work. Returns the active identity."""
        return client.set_run(
            run_id,
            parent_run_id=parent_run_id,
            fork_from_event_id=fork_from_event_id,
        )

    @tool(scope=READ_ONLY, profiles=SEAT)
    def current_run() -> dict:
        """The run identity this session stamps on writes."""
        return client.current_run()

    # An admin read: the route carries the admin dependency
    # (core/activity_api.py).
    @tool(scope=tokens.ADMIN_SCOPE, profiles=OPERATOR, hints=READS)
    def get_agent_run_health(agent_id: int | None = None) -> dict:
        """Read the admin-only fleet cockpit rollup: each agent's bounded recent
        runs, cooperative check-ins, replay posture, lineage counts, and totals.
        Check-ins are self-reports; they do not prove an OS process is alive.
        Each agent also has last_refusal (the newest 4xx it was answered: code,
        status_code, request, at) and last_nothing_ready_at (when a pickup last
        answered nothing_ready); both null when none is kept. Diagnosis only."""
        return client.get_agent_run_health(agent_id=agent_id)

    # An admin read: the route carries the admin dependency
    # (aegis/automation_api.py).
    @tool(scope=tokens.ADMIN_SCOPE, profiles=FULL_ONLY, hints=READS)
    def list_automation_rules() -> ListResult:
        """List every admin-only automation rule with its event or schedule
        configuration, progress, failure health, and enabled state."""
        return listing(client.list_automation_rules())

    # An admin read: the route carries the admin dependency
    # (aegis/automation_api.py).
    @tool(scope=tokens.ADMIN_SCOPE, profiles=FULL_ONLY, hints=READS)
    def get_automation_rule(rule_id: int) -> dict:
        """Get one admin-only automation rule by id, including schedule progress,
        configuration errors, failure health, and enabled state."""
        return client.get_automation_rule(rule_id)

    @mutation_tool(scope=tokens.ADMIN_SCOPE, profiles=FULL_ONLY, hints=ADDS)
    def create_automation_rule(
        name: str,
        trigger_verb: str,
        action_type: str,
        conditions: dict | None = None,
        action_params: dict | None = None,
        target_kind: str = "issue",
        trigger_type: AutomationTriggerType = "event",
        schedule_at: AutomationScheduleAt | None = None,
        schedule_every_seconds: AutomationScheduleInterval | None = None,
        idempotency_key: IdempotencyKey | None = None,
    ) -> dict:
        """Create an admin-only automation rule. Event rules use trigger_type='event'
        and an activity trigger_verb. Schedule rules use trigger_type='schedule',
        trigger_verb='scheduled', canonical UTC schedule_at (YYYY-MM-DDTHH:MM:SSZ),
        and optional schedule_every_seconds; omit the interval for a one-shot rule.
        conditions select issues and action_params configure the requested action."""
        return client.create_automation_rule(
            name=name,
            trigger_verb=trigger_verb,
            action_type=action_type,
            conditions=conditions,
            action_params=action_params,
            target_kind=target_kind,
            trigger_type=trigger_type,
            schedule_at=schedule_at,
            schedule_every_seconds=schedule_every_seconds,
            idempotency_key=idempotency_key,
        )

    @mutation_tool(scope=tokens.ADMIN_SCOPE, profiles=FULL_ONLY, hints=SETS)
    def set_automation_rule_enabled(
        rule_id: int,
        enabled: bool,
        idempotency_key: IdempotencyKey | None = None,
    ) -> dict:
        """Arm or disarm an admin-only automation rule without deleting its
        configuration or history."""
        return client.set_automation_rule_enabled(
            rule_id,
            enabled,
            idempotency_key=idempotency_key,
        )

    @mutation_tool(scope=tokens.ADMIN_SCOPE, profiles=FULL_ONLY, hints=ERASES)
    def delete_automation_rule(
        rule_id: int, idempotency_key: IdempotencyKey | None = None
    ) -> dict | None:
        """Permanently delete an admin-only automation rule. Disable it instead when
        the operator may need to resume the same rule later."""
        return client.delete_automation_rule(
            rule_id,
            idempotency_key=idempotency_key,
        )

    # An admin read: the route carries the admin dependency
    # (aegis/automation_api.py).
    @tool(scope=tokens.ADMIN_SCOPE, profiles=FULL_ONLY, hints=READS)
    def list_automation_failures() -> ListResult:
        """Read the admin-only exception list of automation rules whose actions have
        failed. Failure counts are cumulative; inspect the rule before intervening."""
        return listing(client.list_automation_failures())

    @tool(scope=READ_ONLY, profiles=FULL_ONLY)
    def list_run_events(
        run_id: str, before_id: int | None = None, limit: int = 100
    ) -> ListResult:
        """Replay one run: exactly the activity events tagged with this run id,
        newest first (page older history with before_id). Use it to review what
        a run — yours or another agent's — actually did."""
        events = client.list_run_events(run_id, before_id=before_id, limit=limit)
        if len(events) < limit or not events:
            return listing(events)
        return listing(events, truncated=True, next={"before_id": events[-1]["id"]})

    @tool(scope=READ_ONLY, profiles=FULL_ONLY)
    def get_run_lineage(run_id: str) -> dict:
        """Read a tagged run's causal tree: ancestors, the focal run's replayable
        events, and descendant runs spawned from it."""
        return client.get_run_lineage(run_id)

    @tool(scope=READ_ONLY, profiles=FULL_ONLY)
    def get_run_replay(run_id: str) -> dict:
        """Export one run as its portable replay ARTIFACT: the events in replay
        order plus lineage placement and a determinism contract, frozen from one
        consistent snapshot. Use list_run_events for a quick look; use this when
        handing a run to another agent or preserving it for audit. Hidden or
        unknown runs are a clean not-found."""
        return client.get_run_replay(run_id)
