"""Generate docs/AGENT_API.md — the MCP tool ↔ scope ↔ REST mapping.

The three agent transports (MCP tools, REST routes, and the docs describing
them) drift apart when any of them is maintained by hand. This generator
derives the one table OpenAPI cannot produce — which MCP tool needs which
token scope and which REST call it performs — from the code itself:

- the tool list and scopes come from each tool's declaration at its definition
  in ``mcp/tools_*.py``, read through ``athena.mcp.server.TOOL_SCOPES`` (a view
  derived from the declarations; registration is fail-closed on them, so it
  cannot under-report);
- each tool's REST calls are read from the tool bodies in ``mcp/tools_*.py``
  (which ``AthenaClient`` methods it calls) joined to the HTTP verb + path
  literals in ``client.py``;
- descriptions come from the registered FastMCP tools themselves, and each
  tool's hints from ``athena.mcp.server.tool_annotations``;
- the refusal-code table comes from ``athena.core.refusal_codes``, the one
  registry every REST refusal's ``code`` is drawn from.

It also writes docs/ANSWER_GLOSSARY.md and its packaged copy
(``src/athena/mcp/documents/``, served as ``athena://answers/glossary``) from
``athena.aegis.answer_glossary``: the fixed explanations lean desk and
work-context answers leave out.

And it writes the field reference in docs/DESK.md (the ``desk:fields`` block)
from ``athena.aegis.desk_models.DeskOut``, the model ``GET /desk`` is served
through, so the reference lists exactly the fields the desk carries.

Usage:
    python scripts/generate_agent_api.py            # rewrite the documents
    python scripts/generate_agent_api.py --check    # exit 1 if one drifted

``tests/test_agent_api_doc.py`` runs the check, so the gate fails when the
committed doc no longer matches the code.
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOL_MODULES = sorted((REPO / "src" / "athena" / "mcp").glob("tools_*.py"))
CLIENT = REPO / "src" / "athena" / "mcp" / "client.py"
DOC = REPO / "docs" / "AGENT_API.md"
GLOSSARY_DOCS = (
    REPO / "docs" / "ANSWER_GLOSSARY.md",
    REPO / "src" / "athena" / "mcp" / "documents" / "ANSWER_GLOSSARY.md",
)
DESK_DOC = REPO / "docs" / "DESK.md"
DESK_FIELDS = "desk:fields"
SOURCE = "scripts/generate_agent_api.py"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generated_blocks  # noqa: E402 — after the sys.path entry above

HTTP_VERBS = {"get", "post", "put", "patch", "delete"}

# Presentation order and labels for the scope groups (sentinels included:
# server.py declares READ_ONLY = "read" and ANY_WRITE_SCOPE = "write").
SCOPE_ORDER = ["read", "issue:write", "docs:write", "write", "admin"]
SCOPE_HEADINGS = {
    "read": "Read tools — scope: `read`",
    "issue:write": "Aegis write tools — scope: `issue:write`",
    "docs:write": "Mentor write tools — scope: `docs:write`",
    "write": "Cross-module write tools — scope: any write scope",
    "admin": "Operator tools — scope: `admin`",
}


def _fstring_template(node: ast.AST) -> str | None:
    """Render a path literal ("/issues") or f-string (f"/issues/{ref}") as a
    template string; None if the node is neither."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for piece in node.values:
            if isinstance(piece, ast.Constant):
                parts.append(str(piece.value))
            elif isinstance(piece, ast.FormattedValue):
                parts.append("{" + ast.unparse(piece.value) + "}")
        return "".join(parts)
    return None


def client_method_calls() -> dict[str, list[str]]:
    """Map each AthenaClient method to the HTTP calls its body performs,
    rendered as "VERB /path/{param}" strings."""
    tree = ast.parse(CLIENT.read_text())
    classes = [
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AthenaClient"
    ]
    if len(classes) != 1:
        raise SystemExit("client.py no longer defines exactly one AthenaClient")

    calls_by_method: dict[str, list[str]] = {}
    for method in classes[0].body:
        if not isinstance(method, ast.FunctionDef):
            continue
        found: list[str] = []
        for node in ast.walk(method):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            # self._client.<verb>("/path", ...)
            if (
                isinstance(func, ast.Attribute)
                and func.attr in HTTP_VERBS
                and isinstance(func.value, ast.Attribute)
                and func.value.attr == "_client"
                and node.args
            ):
                path = _fstring_template(node.args[0])
                if path is not None and path.startswith("/"):
                    found.append(f"{func.attr.upper()} {path}")
            # self._mutate(self._client.<verb>, "/path", ...)
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "_mutate"
                and len(node.args) >= 2
            ):
                verb_arg = node.args[0]
                if isinstance(verb_arg, ast.Attribute) and verb_arg.attr in HTTP_VERBS:
                    path = _fstring_template(node.args[1])
                    if path is not None and path.startswith("/"):
                        found.append(f"{verb_arg.attr.upper()} {path}")
        if found:
            calls_by_method[method.name] = found
    return calls_by_method


def tool_client_methods() -> dict[str, list[str]]:
    """Map each @tool(...) / @mutation_tool(...) function to the client methods
    its body calls (in first-seen order, deduplicated).

    Tool functions, with their declarations, live in ``mcp/tools_*.py``;
    ``server.py`` checks the declarations and ``build_server`` calls the
    registrars.
    """
    if not TOOL_MODULES:
        raise SystemExit("mcp/tools_*.py is missing; tool bodies have nowhere to live")
    tools: dict[str, list[str]] = {}
    for path in TOOL_MODULES:
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            if not any(
                isinstance(name, ast.Name) and name.id in ("tool", "mutation_tool")
                for name in (
                    d.func if isinstance(d, ast.Call) else d
                    for d in node.decorator_list
                )
            ):
                continue
            if node.name in tools:
                raise SystemExit(f"MCP tool {node.name} is defined more than once")
            methods: list[str] = []
            for call in ast.walk(node):
                if (
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id == "client"
                    and call.func.attr not in methods
                ):
                    methods.append(call.func.attr)
            tools[node.name] = methods
    return tools


def registered_descriptions() -> dict[str, str]:
    """First docstring line of every registered tool, via the real registry."""
    sys.path.insert(0, str(REPO / "src"))
    from athena.mcp.server import build_server  # after sys.path

    import asyncio

    server = build_server(None, scopes=None)  # type: ignore[arg-type]
    listed = asyncio.run(server.list_tools())
    pairs = [(t.name, t.description or "") for t in listed]
    summaries: dict[str, str] = {}
    for name, desc in pairs:
        first = (desc.strip().splitlines() or [""])[0].strip()
        if first and first[-1] not in ".!?:":
            first += " …"
        summaries[name] = first
    return summaries


def _hints(annotations) -> str:
    """One tool's MCP annotations, as words."""
    if annotations.readOnlyHint:
        return "read-only"
    words = [
        word
        for word, hinted in (
            ("destructive", annotations.destructiveHint),
            ("idempotent", annotations.idempotentHint),
        )
        if hinted
    ]
    return ", ".join(words) or "additive"


def render() -> str:
    sys.path.insert(0, str(REPO / "src"))
    from athena.mcp.server import TOOL_SCOPES, tool_annotations

    methods = client_method_calls()
    tool_methods = tool_client_methods()
    descriptions = registered_descriptions()

    # Fail loud on any mismatch between the three sources: a tool the AST pass
    # found but TOOL_SCOPES does not know (or vice versa) means the tool
    # modules changed shape and this generator must be updated with them.
    ast_tools = set(tool_methods)
    scoped_tools = set(TOOL_SCOPES)
    if ast_tools != scoped_tools:
        missing = sorted(scoped_tools - ast_tools)
        extra = sorted(ast_tools - scoped_tools)
        raise SystemExit(
            f"tool inventory drifted: in TOOL_SCOPES only {missing}; "
            f"decorated only {extra}"
        )
    unregistered = sorted(scoped_tools - set(descriptions))
    if unregistered:
        raise SystemExit(f"tools not registered with FastMCP: {unregistered}")

    lines = [
        "# Agent API — MCP tools, scopes, and the REST calls behind them",
        "",
        "<!-- GENERATED FILE — do not edit by hand. -->",
        "<!-- Regenerate: python scripts/generate_agent_api.py -->",
        "<!-- Drift check: tests/test_agent_api_doc.py (runs in the gate) -->",
        "",
        "Tools that access Athena use the REST API with the session's bearer",
        "token — never around it. `begin_run` and `current_run` only set or read",
        "local run identity without HTTP. This table maps the tool surface;",
        "the REST surface an agent's token can call is `/openapi-agent.json`,",
        "with the scope, headers and refusal body of each operation, and",
        "`/openapi.json` (browse it at `/redoc`) is the whole app's document,",
        "browser routes included. This page adds the two columns neither has:",
        "which **token scope** each MCP tool requires, and which REST call(s)",
        "it performs.",
        "",
        "At runtime the tool list is normally scope-filtered using the token's",
        "scopes ([RUNTIME_RECIPE.md](RUNTIME_RECIPE.md)); `admin` implies every scope.",
        "If the identity probe is unavailable, presentation fails open; REST",
        "enforcement remains the boundary. A tool shown as *(client-side)*",
        "composes other calls or local state instead of one fixed route.",
        "",
        "Every tool answers one JSON object, as one text block and as structured",
        "content. A list is `{items, count, truncated, next}`; when `truncated` is",
        "true, `next` holds the arguments that continue it. A call with nothing to",
        "return answers `{found: false}` (a read) or `{applied: true}` (a write).",
        "The Hints column is the tool's MCP annotations: *read-only*, or for a",
        "write whether it is *destructive* and *idempotent*.",
        "",
        "## Reported claim completion",
        "",
        "`complete_claim` also accepts mutually exclusive `candidate_submission` and",
        "`review_candidate_id` for exact-version tracking under your own active lease.",
        "Submission requires an immutable declared identity and an explicit nullable",
        "`expected_previous_candidate_id`; review targets the current candidate from",
        "a distinct issue and account. Both compose with release in one request.",
        "See [exact-version closeout](CLOSEOUT_RECIPE.md#exact-version-submission-and-review)",
        "for the grammar, visibility, stale-version and historical-retry boundaries.",
        "These associations grant no acceptance or external-action authority.",
        "",
        "`complete_claim` and `POST /issues/{id}/complete` accept optional",
        "`verdict` (`PASS`, `PASS-WITH-NOTES`, `HOLD`, `BLOCKED`), `findings`",
        '(`P1`/`P2`/`P3` to non-negative integers; a missing key is "not stated"),',
        "`results`, `unfinished`, `uncertainty`, and typed, source-qualified",
        "`evidence` (each item may add `digest`, `bytes`, `locator`; each result a",
        "`subject` list; kinds include `attachment` and `forge_event`, whose `ref` is a",
        "row id, and `note`, which a plain string is kept as). Only shape is",
        "validated, except that an attachment on the same issue",
        "with a `digest` is shown as `matches stored attachment` or `unverified",
        "reference` (a mismatch is shown, never refused).",
        "They are actor-reported data, not a verified success verdict.",
        "Optional `usage` reports model, token and cost data since the previous",
        "report. It is reported by the agent, not metered by Athena, and limits",
        "nothing. See the [usage grammar and example](CLOSEOUT_RECIPE.md#optional-reported-usage)",
        "for its accepted fields, bounds and cost/currency pairing.",
        "`not_assessed` means the condition was not evaluated; for example, an",
        "integration check was never run. `inconclusive` means an evaluation was",
        "attempted but did not establish `met` or `not_met`; for example, an",
        "integration check ran but timed out before producing a result.",
        "Reported `not_met` results and `unrun` evidence do not block lease release",
        "under the existing generation rules. Issue status and gates are unchanged.",
        "Omitted fields retain the legacy response and event detail. References are",
        "inert text: never submit credentials or secret-bearing URLs.",
        "New report text and yield evidence refuse recognized credential shapes",
        "without redaction; this accident guard is not a security boundary.",
        "Existing stored history is not scanned or rewritten. See",
        "[CLOSEOUT_RECIPE.md](CLOSEOUT_RECIPE.md#optional-reported-completion) for",
        "the bounded grammar, evidence scopes, example, and preservation limits.",
        "",
    ]

    by_scope: dict[str, list[str]] = {s: [] for s in SCOPE_ORDER}
    for name in sorted(TOOL_SCOPES):
        by_scope[TOOL_SCOPES[name]].append(name)

    for scope in SCOPE_ORDER:
        names = by_scope[scope]
        if not names:
            continue
        lines += [f"## {SCOPE_HEADINGS[scope]}", ""]
        lines += [
            "| MCP tool | REST call(s) | Hints | Summary |",
            "|---|---|---|---|",
        ]
        for name in names:
            rest_calls: list[str] = []
            for m in tool_methods[name]:
                rest_calls.extend(methods.get(m, []))
            rest = (
                "<br>".join(f"`{c}`" for c in dict.fromkeys(rest_calls))
                if rest_calls
                else "*(client-side)*"
            )
            summary = descriptions[name].replace("|", "\\|")
            hints = _hints(tool_annotations(name))
            lines.append(f"| `{name}` | {rest} | {hints} | {summary} |")
        lines.append("")

    lines += refusal_code_lines()
    lines += [
        "---",
        "",
        f"*{len(TOOL_SCOPES)} tools. Generated from `mcp/tools_*.py` (each "
        "tool's declared scope and hints, and its body) and `mcp/client.py` "
        "(verb + path literals); the registration path is fail-closed, so a "
        "tool missing here cannot exist in the server either.*",
        "",
    ]
    return "\n".join(lines)


def refusal_code_lines() -> list[str]:
    """The reference table of refusal codes, one row per registry entry."""
    sys.path.insert(0, str(REPO / "src"))
    from athena.core.refusal_codes import (
        MCP_REFUSAL_CODES,
        REFUSAL_CODES,
    )

    lines = [
        "## Refusal codes",
        "",
        "Every 4xx and 5xx JSON body from a REST route carries a top-level `code`",
        "from this registry (`core/refusal_codes.py`), beside an unchanged",
        "`detail`. Branch on `code`, never on the `detail` text. Over MCP a",
        "refused call returns the same object with `isError` true, plus",
        "`status_code` and, where this table names one, `next`: the tool call",
        "that resolves it. A 202 `approval_required` is not an error: it comes",
        "back with `isError` false, `applied: false` and `next`.",
        "",
        "| Code | Status | Meaning | Next |",
        "|---|---|---|---|",
    ]
    for entry in REFUSAL_CODES.values():
        statuses = ", ".join(str(status) for status in entry.statuses)
        meaning = entry.meaning.replace("|", "\\|")
        follow = (
            f"`{entry.next.tool}`: {entry.next.hint}".replace("|", "\\|")
            if entry.next is not None
            else ""
        )
        lines.append(f"| `{entry.code}` | {statuses} | {meaning} | {follow} |")
    lines += [
        "",
        "### MCP-side codes",
        "",
        "These failures never got an HTTP answer from Athena: bad tool arguments,",
        "a check the MCP client makes itself, or no response at all. No REST route",
        "answers with them. A tool call that fails this way is the same one object,",
        "with `isError` true and `status_code` null.",
        "",
        "| Code | Status | Meaning | Next |",
        "|---|---|---|---|",
    ]
    for mcp_entry in MCP_REFUSAL_CODES.values():
        meaning = mcp_entry.meaning.replace("|", "\\|")
        follow = (
            f"`{mcp_entry.next.tool}`: {mcp_entry.next.hint}".replace("|", "\\|")
            if mcp_entry.next is not None
            else ""
        )
        lines.append(f"| `{mcp_entry.code}` | none | {meaning} | {follow} |")
    lines.append("")
    return lines


def render_answer_glossary() -> str:
    """docs/ANSWER_GLOSSARY.md, from the constants the answers carry."""
    sys.path.insert(0, str(REPO / "src"))
    from athena.aegis import answer_glossary  # after sys.path

    return answer_glossary.render()


def render_desk_doc(text: str | None = None) -> str:
    """docs/DESK.md with its field reference regenerated from the desk's model."""
    sys.path.insert(0, str(REPO / "src"))
    from athena.aegis import desk_models  # after sys.path

    current = DESK_DOC.read_text() if text is None else text
    try:
        return generated_blocks.splice(
            current,
            {DESK_FIELDS: desk_models.render_fields()},
            prefix="desk:",
            source=SOURCE,
        )
    except ValueError as exc:
        raise SystemExit(f"{DESK_DOC.relative_to(REPO)}: {exc}") from None


def main() -> int:
    documents = [(DOC, render())]
    glossary = render_answer_glossary()
    documents += [(path, glossary) for path in GLOSSARY_DOCS]
    documents.append((DESK_DOC, render_desk_doc()))
    if "--check" in sys.argv[1:]:
        stale = [
            path
            for path, content in documents
            if (path.read_text() if path.exists() else "") != content
        ]
        for path in stale:
            sys.stderr.write(
                f"{path.relative_to(REPO)} is stale — regenerate with "
                "`python scripts/generate_agent_api.py`\n"
            )
        if stale:
            return 1
        print(
            "docs/AGENT_API.md, the answer glossary and the desk's field "
            "reference match the code"
        )
        return 0
    for path, content in documents:
        path.write_text(content)
        print(f"wrote {path.relative_to(REPO)} ({len(content.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    # --help answers without doing the work (tests/test_scripts_runnable.py).
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if the document drifted, write nothing",
    )
    parser.parse_args()
    raise SystemExit(main())
