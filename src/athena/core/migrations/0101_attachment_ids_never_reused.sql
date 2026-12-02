-- 0101_attachment_ids_never_reused: an attachment id, once issued, is never
-- issued again.
-- FORWARD-ONLY: once applied anywhere, never edit this file -- add a new one.
--
-- WHY. attachments.id was a plain INTEGER PRIMARY KEY, so deleting the newest
-- attachment let the next upload take its id. Every body that still named the
-- deleted file (`![shot](/attachments/7)` in a page, its versions, an issue, a
-- comment, a draft) then showed the new file instead: whoever uploaded it, to
-- whatever issue or page. And two reads of one id inside a request could
-- straddle a delete and an upload and see two different attachments (the
-- independent review's V1; the download now reads its row once). AUTOINCREMENT
-- issues ids above every id ever issued, so a stale reference stays dead.
--
-- SEEDING. AUTOINCREMENT remembers ids from now on; it cannot know ids issued
-- and deleted before. The sequence starts above the highest id that still
-- exists AND the highest id any stored body names, so a reference already
-- written to a deleted file is never revived. Numbers above 10^9 in a body are
-- not attachment ids (none was ever issued that high) and are ignored, so a body
-- cannot push the sequence to its limit. An id that was deleted before this
-- migration and that no body names may still be issued once more.
--
-- COST. The table is copied (metadata only: blobs stay on disk under their
-- stored names) and every body that mentions /attachments/ is scanned once.
--
-- Nothing here is looked up by this file's number.

CREATE TABLE attachments_0101 (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    target_kind  TEXT    NOT NULL,                       -- 'issue' | 'page'
    target_id    INTEGER NOT NULL,
    filename     TEXT    NOT NULL,                       -- original name, DISPLAY ONLY (never a path)
    content_type TEXT    NOT NULL,
    byte_size    INTEGER NOT NULL,
    sha256       TEXT    NOT NULL,                       -- integrity / dedup visibility
    stored_name  TEXT    NOT NULL UNIQUE,                -- random on-disk name; the safe handle
    uploaded_by  INTEGER NOT NULL REFERENCES users(id),
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

INSERT INTO attachments_0101 (
    id, target_kind, target_id, filename, content_type, byte_size, sha256,
    stored_name, uploaded_by, created_at
)
SELECT
    id, target_kind, target_id, filename, content_type, byte_size, sha256,
    stored_name, uploaded_by, created_at
FROM attachments;

-- Dropping the old table drops its index and 0043's trigger with it; both are
-- recreated below, word for word, on the new table.
DROP TABLE attachments;
ALTER TABLE attachments_0101 RENAME TO attachments;

CREATE INDEX idx_attachments_target ON attachments (target_kind, target_id);

CREATE TRIGGER idempotency_authz_attachment_authority_changed
AFTER UPDATE OF target_kind, target_id, uploaded_by ON attachments
WHEN NEW.target_kind IS NOT OLD.target_kind
    OR NEW.target_id IS NOT OLD.target_id
    OR NEW.uploaded_by IS NOT OLD.uploaded_by
BEGIN
    UPDATE idempotency_authorization_state
       SET revision = revision + 1 WHERE singleton = 1;
END;

-- The sequence: above every id still present and every id a body names.
DELETE FROM sqlite_sequence WHERE name = 'attachments';
WITH RECURSIVE
    texts(rest) AS (
        SELECT body FROM pages WHERE body LIKE '%/attachments/%'
        UNION ALL SELECT body FROM page_versions WHERE body LIKE '%/attachments/%'
        UNION ALL SELECT body FROM page_drafts WHERE body LIKE '%/attachments/%'
        UNION ALL SELECT body FROM page_comments WHERE body LIKE '%/attachments/%'
        UNION ALL SELECT body FROM issues WHERE body LIKE '%/attachments/%'
        UNION ALL SELECT body FROM issue_drafts WHERE body LIKE '%/attachments/%'
        UNION ALL SELECT body FROM comments WHERE body LIKE '%/attachments/%'
    ),
    scan(rest, named) AS (
        SELECT rest, NULL FROM texts
        UNION ALL
        SELECT
            substr(rest, instr(rest, '/attachments/') + 13),
            CAST(substr(rest, instr(rest, '/attachments/') + 13, 12) AS INTEGER)
        FROM scan
        WHERE instr(rest, '/attachments/') > 0
    ),
    highest(n) AS (
        SELECT MAX(id) FROM attachments
        UNION ALL
        SELECT MAX(named) FROM scan WHERE named BETWEEN 1 AND 1000000000
    )
INSERT INTO sqlite_sequence (name, seq)
SELECT 'attachments', MAX(n) FROM highest HAVING MAX(n) IS NOT NULL;
