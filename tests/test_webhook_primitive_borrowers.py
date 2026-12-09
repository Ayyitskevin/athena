"""Pin which modules send or check an outbound POST through ``core/outbound``.

The SSRF guard, the signature and the pinned poster live in one module. Every
module that uses one is recorded here, so a new sender of outbound POSTs is
noticed when it appears.
"""

from __future__ import annotations

import ast
from pathlib import Path

from athena.core import outbound


OUTBOUND_PRIMITIVE_USERS = {
    "athena.aegis.icarus_commands": {
        "Poster",
        "is_safe_url",
        "sign",
        "urllib_poster",
    },
    "athena.aegis.dispatch_api": {"verify"},
    # The operator push posts to one operator-set URL (O4.1).
    "athena.aegis.operator_push": {"urllib_poster"},
    "athena.core.event_sources": {"sign"},
}

_PRIMITIVES = frozenset().union(*OUTBOUND_PRIMITIVE_USERS.values())


def test_outbound_primitives_keep_their_security_contract() -> None:
    for module, primitives in OUTBOUND_PRIMITIVE_USERS.items():
        for name in primitives:
            assert callable(getattr(outbound, name)), f"{module} uses {name}"

    safe, _ = outbound.is_safe_url("http://127.0.0.1/dispatch")
    assert safe is False

    signature = outbound.sign("secret", b"body")
    assert signature
    assert outbound.verify("secret", b"body", signature) is True


def test_every_user_of_an_outbound_primitive_is_recorded() -> None:
    source_root = Path(__file__).resolve().parents[1] / "src" / "athena"
    found: dict[str, set[str]] = {}

    for path in sorted(source_root.rglob("*.py")):
        dotted = "athena." + str(path.relative_to(source_root).with_suffix("")).replace(
            "/", "."
        ).removesuffix(".__init__")

        tree = ast.parse(path.read_text())
        uses = {
            node.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "outbound"
            and node.attr in _PRIMITIVES
        }
        if uses:
            found[dotted] = uses

    assert found == OUTBOUND_PRIMITIVE_USERS
