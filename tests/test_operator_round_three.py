"""The operator checks, and stops, in fewer reads (P1 to P4).

WHY: in the measured runs (docs/plans/archive/MEASURED_SPEC.md, round three) the
operator cost about 1.8 times what it cost with a shared folder, on 3.5 times
the calls, and the extra calls had four sources:

- P1: a To check row carried what the issue asked and what its completer
  said, not what the operator itself had said on it (an answer, an approval,
  a change of scope), so a check-in with no memory opened each such thread
  to compare the work with its own words.
- P2: at the last check-in the desk was empty and the operator read every
  issue's thread to learn that each completion had been checked.
- P3: the desk never named the approval queue, so the operator asked
  ``list_approvals`` in nearly every session; none was ever pending.
- P4: three questions asked within ten seconds were three pushes, and the
  two after the first opened a second session that found them answered.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from support import ADMIN, bearer, bootstrap, make_app, onboard_agent

from athena.aegis import desk, fleet_attention, operator_push, ready_queue
from athena.core import db


def _ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def _workspace(client) -> dict:
    """Ann the operator (an administrator), Sol a seat, and project ATH."""
    bootstrap(client)
    sol = onboard_agent(client)
    project = _ok(
        client.post("/projects", json={"key": "ATH", "name": "Athena"}, headers=ADMIN),
        201,
    )
    return {"sol": sol, "project": project}


def _filed(client, made, *, title="Budgets", body="Warn over budget.") -> dict:
    return _ok(
        client.post(
            "/issues",
            json={
                "title": title,
                "body": body,
                "project_id": made["project"]["id"],
                "assignee_id": made["sol"]["user"]["id"],
            },
            headers=ADMIN,
        ),
        201,
    )


def _said(client, headers, issue, body) -> dict:
    return _ok(
        client.post(
            f"/issues/{issue['id']}/comments", json={"body": body}, headers=headers
        ),
        201,
    )


def _completed(client, made, issue) -> None:
    seat = bearer(made["sol"])
    read = client.get(f"/issues/{issue['id']}", headers=seat)
    held = _ok(
        client.post(
            f"/issues/{issue['id']}/claim",
            json={},
            headers={**seat, "If-Match": read.headers["etag"]},
        ),
        201,
    )
    _ok(
        client.post(
            f"/issues/{issue['id']}/complete",
            json={"generation": held["generation"]},
            headers=seat,
        )
    )


# ------------------------------------------------------------------- P1 ----
def test_a_to_check_row_carries_what_its_checker_said(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        seat = bearer(made["sol"])
        issue = _filed(client, made)
        _said(client, seat, issue, "Where do budgets live?")
        answer = "Budgets live in budgets.json; warn `over budget for TAG`."
        _said(client, ADMIN, issue, f"  {answer}\n")
        _said(client, seat, issue, "Done: budgets.json, exact warning.")
        _completed(client, made, issue)

        found = _ok(client.get("/desk", headers=ADMIN))
        (row,) = found["work"]["to_check"]["items"]
        (mine,) = row["yours"]
        assert mine["text"] == answer
        assert isinstance(mine["comment_id"], int) and mine["at"]
        assert mine["authored_by"] == {"id": 1, "is_agent": False}
        # The note is the completer's newest; its question is the one comment
        # the row does not show.
        assert row["note"]["text"] == "Done: budgets.json, exact warning."
        assert row["more_comments"] == 1
        assert "clipped" not in row
        assert found["next"][0]["tool"] == "comment_on_issue"

        # The seat's own desk has no such row to carry anything.
        assert not _ok(client.get("/desk", headers=seat))["work"]["to_check"]["items"]


def test_yours_is_the_newest_few_and_the_rest_are_counted(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        issue = _filed(client, made)
        for n in range(ready_queue.TO_CHECK_YOURS_LIMIT + 2):
            _said(client, ADMIN, issue, f"decision {n}")
        _completed(client, made, issue)

        (row,) = _ok(client.get("/desk", headers=ADMIN))["work"]["to_check"]["items"]
        newest = ready_queue.TO_CHECK_YOURS_LIMIT + 1
        assert [c["text"] for c in row["yours"]] == [
            f"decision {n}"
            for n in range(newest, newest - ready_queue.TO_CHECK_YOURS_LIMIT, -1)
        ]
        assert row["more_comments"] == 2


def test_a_short_row_lends_its_share_to_a_long_one():
    """The lane's characters go where they are needed: a row that needs less
    than an equal share leaves the rest to the rows that need more."""
    assert ready_queue._shares([100, 9_000, 200], 8_000) == [100, 7_700, 200]
    assert ready_queue._shares([5_000, 5_000], 8_000) == [4_000, 4_000]
    assert ready_queue._shares([1_000, 3_000, 6_000], 8_000) == [1_000, 3_000, 4_000]
    assert sum(ready_queue._shares([9_000] * 5, 8_000)) <= 8_000


# ------------------------------------------------------------------- P2 ----
def test_a_checked_completion_moves_to_the_checked_lane(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        first = _filed(client, made, title="Budgets")
        second = _filed(client, made, title="Import")
        _completed(client, made, first)
        _completed(client, made, second)

        check = "Checked (4fc8007): budgets.json read, warning exact. " + "x" * 200
        _said(client, ADMIN, first, check)
        # Closing each after its check, as the measured operator's work ended:
        # the first act after the completion is the answer, not the later one.
        for issue in (second, first):
            _ok(
                client.patch(
                    f"/issues/{issue['id']}", json={"status": "done"}, headers=ADMIN
                )
            )

        found = _ok(client.get("/desk", headers=ADMIN))
        assert not found["work"]["to_check"]["items"]
        lane = found["work"]["checked"]
        assert lane["total"] == 2 and lane["clipped"] is False
        closed, checked = lane["items"]  # newest answer first
        assert checked["issue"]["id"] == first["id"]
        assert checked["completed_by"]["name"] == "Sol"
        answer = checked["answer"]
        assert answer["by"] == {"id": 1, "name": "Ann"}
        assert answer["how"] == "commented" and isinstance(answer["comment_id"], int)
        assert answer["text"].startswith("Checked (4fc8007): budgets.json read")
        assert answer["text"].endswith("…")
        assert len(answer["text"]) <= ready_queue.CHECKED_SAID_CHARS + 1
        assert answer["authored_by"] == {"id": 1, "is_agent": False}
        assert closed["issue"]["id"] == second["id"]
        assert closed["closed"] is True
        assert closed["answer"]["how"] == "changed_status"
        assert "comment_id" not in closed["answer"]
        assert "done" in closed["answer"]["text"]

        # The idle move says what the empty lanes cover.
        (move,) = found["next"]
        assert move["tool"] == "wait_for_events"
        assert "the 2 completions you answer for from the last 7 days" in move["why"]
        assert "(no approval, question or finished work waits on you)" in move["why"]

        # A seat answers for neither: its desk shows none of it.
        seat_desk = _ok(client.get("/desk", headers=bearer(made["sol"])))
        assert seat_desk["work"]["checked"]["items"] == []
        assert "approvals" not in seat_desk["asks"]


def test_the_completers_own_comment_does_not_check_it(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        issue = _filed(client, made)
        _completed(client, made, issue)
        _said(client, bearer(made["sol"]), issue, "Also covered the empty file.")

        found = _ok(client.get("/desk", headers=ADMIN))
        assert [r["issue"]["id"] for r in found["work"]["to_check"]["items"]] == [
            issue["id"]
        ]
        assert found["work"]["checked"]["items"] == []


def test_a_lean_desk_drops_an_empty_checked_lane(tmp_path):
    app, _ = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        _filed(client, made)
        lean = _ok(client.get("/desk?lean=true", headers=ADMIN))
        assert "checked" not in lean["work"]
        assert "approvals" not in lean["asks"]


# ------------------------------------------------------------------- P3 ----
def test_a_pending_approval_is_on_the_administrators_desk(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        made = _workspace(client)
        sol = made["sol"]
        _ok(
            client.put(
                f"/approvals/policies/{sol['user']['id']}",
                json={"action_kind": "issue.close"},
                headers=ADMIN,
            )
        )
        issue = _filed(client, made)
        asked = client.patch(
            f"/issues/{issue['id']}", json={"status": "done"}, headers=bearer(sol)
        )
        assert asked.status_code == 202, asked.text

        found = _ok(client.get("/desk", headers=ADMIN))
        lane = found["asks"]["approvals"]
        (request,) = lane["items"]
        assert lane["total"] == 1
        assert request["action_kind"] == "issue.close"
        assert request["target"] == {"kind": "issue", "id": issue["id"]}
        assert request["requested_by"] == {"id": sol["user"]["id"], "name": "Sol"}
        move = found["next"][0]
        assert move["tool"] == "decide_approval"
        assert move["arguments"] == {"request_id": request["id"]}
        assert "list_approvals" in move["why"]
        assert desk.APPROVALS_MEANING == lane["meaning"]

        # Decided, it leaves the lane.
        _ok(
            client.post(
                f"/approvals/{request['id']}/decision",
                json={"decision": "approve"},
                headers=ADMIN,
            )
        )
        assert _ok(client.get("/desk", headers=ADMIN))["asks"]["approvals"] == {
            **lane,
            "items": [],
            "total": 0,
        }


# ------------------------------------------------------------------- P4 ----
class _Poster:
    def __init__(self):
        self.sent: list[bytes] = []

    def __call__(self, url, body, headers):
        self.sent.append(body)
        return True, None


def _row(source_id: int, next_action: str = "operator-link"):
    return fleet_attention.AttentionRankItem(
        signal="awaiting_input",
        severity="high",
        source_kind="issue",
        source_id=source_id,
        owner_id=None,
        reason=f"question {source_id}",
        freshness="2026-12-05 16:32:00",
        examined=1,
        total=1,
        next_action=next_action,
        link="/admin/agents",
    )


def _push(conn, rows, poster) -> int:
    def due(_conn, *, now=None):
        return [row for row in rows if not operator_push._sent(_conn, row)]

    original = operator_push.due
    operator_push.due = due
    try:
        return operator_push.run_pass(
            conn, url="https://ntfy.example/ops", fmt="ntfy", base="", poster=poster
        )
    finally:
        operator_push.due = original


def test_a_push_waits_for_the_one_before_it(tmp_path):
    app, db_file = make_app(tmp_path)
    with TestClient(app) as client:
        bootstrap(client)
    conn = db.connect(db_file)
    try:
        poster = _Poster()
        assert _push(conn, [_row(5)], poster) == 1
        # Two more questions ten seconds later wait out the hold.
        assert _push(conn, [_row(5), _row(9), _row(10)], poster) == 0
        assert len(poster.sent) == 1
        # Past it, what still waits goes; one answered meanwhile never does.
        conn.execute(
            "UPDATE operator_pushes SET sent_at = datetime('now', ?)",
            (f"-{operator_push.HOLD_SECONDS + 1} seconds",),
        )
        conn.commit()
        answered = _row(10, next_action="none")
        waiting = [
            row
            for row in (_row(9), answered)
            if operator_push.waits_on_the_operator(row)
        ]
        assert _push(conn, waiting, poster) == 1
        assert poster.sent[-1].startswith(b"question 9")
    finally:
        conn.close()
