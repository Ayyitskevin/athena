"""The documents an MCP-only agent reads: the boot block, the loop guide, the
glossary and the answer glossary, served as MCP resources at fixed
``athena://`` URIs.

An agent that reaches Athena only through ``athena-mcp`` cannot open the
repository's ``docs/``, and ``docs/`` is not in the installed wheel. So the
documents travel as package data beside this module
(``mcp/documents/*.md``, pinned by the wheel-manifest gate the field guide's
pages use) and are byte-identical copies of their ``docs/`` sources, which a
test holds: edit ``docs/`` and copy the file over in the same change.

A resource is read on request, so it costs a session nothing until an agent
asks for it, unlike a tool description. Every profile serves all of them.

The answer glossary is generated (``aegis/answer_glossary.py``, written by
``scripts/generate_agent_api.py``): the fixed explanations a lean desk or
work-context answer leaves out, read once instead of on every call (AD2).

Two more are read from Athena when asked (operator specification O3.2): the
work-query and embed vocabularies, as the server's parsers emit them. They
were tools a session listed on every call and almost never made.
"""

from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
from typing import Any, NamedTuple

from mcp.server.fastmcp import FastMCP

DOCUMENTS_DIR = Path(__file__).parent / "documents"
MIME_TYPE = "text/markdown"


class Document(NamedTuple):
    uri: str
    name: str
    filename: str
    description: str


DOCUMENTS: tuple[Document, ...] = (
    Document(
        uri="athena://docs/boot-block",
        name="boot-block",
        filename="AGENT_BOOT.md",
        description=(
            "The seat-boot block a seat's rules file carries, the wiring check, "
            "and the profiles a session can run with."
        ),
    ),
    Document(
        uri="athena://docs/loop-guide",
        name="loop-guide",
        filename="AGENT_GUIDE.md",
        description=(
            "The working loop: orient with the desk, find and claim work, show "
            "progress, complete or hand off, and what never to do."
        ),
    ),
    Document(
        uri="athena://docs/glossary",
        name="glossary",
        filename="GLOSSARY.md",
        description=(
            "Every word in a tool name, and the contract terms, with what each "
            "is not the same as."
        ),
    ),
    Document(
        uri="athena://answers/glossary",
        name="answer-glossary",
        filename="ANSWER_GLOSSARY.md",
        description=(
            "The fixed explanations lean my_desk and get_issue_work_context "
            "answers leave out, by schema and key path; explain=true returns "
            "them inline."
        ),
    ),
)


def read_document(filename: str) -> str:
    """One packaged document's text. A missing file means the package data did
    not ship; the read fails naming it rather than answering empty."""
    path = DOCUMENTS_DIR / filename
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise RuntimeError(
            f"athena-mcp document missing from the package: {filename}"
        ) from exc


def _asker(client: Any, method: str) -> Callable[[], str]:
    def read() -> str:
        return json.dumps(getattr(client, method)(), ensure_ascii=False)

    return read


def _reader(filename: str) -> Callable[[], str]:
    # No parameters: FastMCP registers a function with any as a URI template.
    def read() -> str:
        return read_document(filename)

    return read


class Help(NamedTuple):
    uri: str
    name: str
    #: The AthenaClient method that reads it.
    read: str
    description: str


HELP: tuple[Help, ...] = (
    Help(
        uri="athena://help/query",
        name="query-help",
        read="query_help",
        description=(
            "The work-query vocabulary search_work and count_work accept: every "
            "field, its values and the limits, as the server's parser emits it."
        ),
    ),
    Help(
        uri="athena://help/embeds",
        name="embed-help",
        read="embed_help",
        description=(
            "The embed vocabulary a page's athena blocks use: every kind, its "
            "keys and the limits, as the server's parser emits it."
        ),
    ),
)


def register_resources(mcp: FastMCP, client: Any = None) -> None:
    """Serve every document as a resource on ``mcp``, and, given the session's
    client, the vocabularies read from Athena (``HELP``)."""
    for document in DOCUMENTS:
        mcp.resource(
            document.uri,
            name=document.name,
            description=document.description,
            mime_type=MIME_TYPE,
        )(_reader(document.filename))
    if client is None:
        return
    for help_ in HELP:
        mcp.resource(
            help_.uri,
            name=help_.name,
            description=help_.description,
            mime_type="application/json",
        )(_asker(client, help_.read))
