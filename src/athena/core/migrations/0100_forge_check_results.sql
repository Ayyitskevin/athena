-- 0100_forge_check_results: what a forge said its CI made of an issue's
-- commits (requirement O6 of docs/plans/OPERATOR_SPEC.md).
-- FORWARD-ONLY: once applied anywhere, never edit this file -- add a new one.
--
-- A registered forge source now also sends workflow-run and check-suite
-- events. One that names an issue (its head branch or head commit message
-- carries the issue's key, by the push rule) keeps one row per issue, source,
-- check and commit: the newest result the source stated for that check on
-- that commit. A run reported again (requested, in progress, completed, a
-- rerun) updates its row in place, so the row's id is the order in which a
-- commit was first reported, and the newest commit of an issue is the one on
-- its highest id.
--
-- WHY a state table and not the trail: a run reports three times and a push
-- starts a dozen checks, so landing each as history would bury the commits,
-- pull requests and comments the trail is for. These rows are what the source
-- says now, shown on the work context and the desk's to-check row. Nothing
-- decides anything from them: no status moves, no claim completes, nothing is
-- refused or allowed.
--
-- WHY the source by name and no foreign key: deleting a source keeps what it
-- already landed (the trail's own rule), so its results stay, named.
CREATE TABLE forge_check_results (
    id INTEGER PRIMARY KEY,
    issue_id INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
    source_name TEXT NOT NULL,
    -- The workflow's name for a workflow run, the CI app's for a check suite.
    name TEXT NOT NULL,
    -- The commit, as 40 or 64 lowercase hex.
    sha TEXT NOT NULL,
    branch TEXT,
    state TEXT NOT NULL
        CHECK (state IN ('pending', 'success', 'failure', 'cancelled', 'neutral')),
    url TEXT,
    -- The source's own time for the result, used only to keep a late delivery
    -- of an older report from replacing a newer one.
    said_at TEXT NOT NULL,
    reported_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (issue_id, source_name, name, sha)
);
