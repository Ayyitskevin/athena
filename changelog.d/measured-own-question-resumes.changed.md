- **Your own question resumes with your claim once it is answered.** A claim
  that acquires an issue whose open claim handoff the claimant itself wrote,
  once another account has acted on the issue since the yield (the ready rule's
  definition of an answer), resumes that handoff in the same transaction (D91):
  the answer says `resumed: true` and carries the handoff as `resumed_handoff`,
  with the replies posted since the yield, and the trail records the
  `claim_handoff_resumed` event an explicit resume records, by the same account,
  right after its claim. Unanswered, the claim still acquires but the question
  stays open on the operator's list, and the answer says `resumed: false` with
  `waiting`: yield again, which asks again and replaces the handoff, or finish
  without the answer. A completion under an unresumed handoff its own holder
  wrote resumes it first instead of refusing. The rule is the claim command's,
  so REST, MCP, pickup and the browser agree. Another account's handoff is
  offered as before and still resumed explicitly with `resume_claim_handoff`;
  a renewal resumes nothing. In the measured runs a question cost a yield, a
  claim and a resume, and 6 of 18 refusals were that order; in the agent's-day
  test the seat's day went from 16 calls to 15.
