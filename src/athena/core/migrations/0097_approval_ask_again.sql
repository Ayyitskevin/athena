-- 0097_approval_ask_again: an operator can send an approval request back
-- (requirement Q3 of docs/plans/CONVERSATION_SPEC.md, decision D44).
-- FORWARD-ONLY: once applied anywhere, never edit this file -- add a new one.
--
-- 0063 gave a request three states and made a rejection permanent for that
-- exact intent, so that an agent told "no" stops instead of asking again. It
-- left the operator no way to say "not yet": in a mock run a close was
-- rejected with "do this first, then ask again", the agent did it, and each of
-- its three later attempts was answered with the old rejection. No new request
-- could be made, and the operator closed the issue by hand.
--
-- ask_again marks a rejection as sent back. The requester's next attempt is
-- refused once, with the operator's note, and that delivery is recorded in
-- consumed_at: a decision is used once, as an approval is. After it the intent
-- can be asked again and gets a new pending request. A row with ask_again = 0
-- is the permanent rejection it always was, and every row that exists before
-- this migration is one.
--
-- The state CHECK is unchanged: a sent-back request is a rejected one, so the
-- live unique index (state != 'rejected' AND consumed_at IS NULL) still admits
-- the request that follows it.
ALTER TABLE approval_requests
    ADD COLUMN ask_again INTEGER NOT NULL DEFAULT 0
    CHECK (ask_again IN (0, 1));
