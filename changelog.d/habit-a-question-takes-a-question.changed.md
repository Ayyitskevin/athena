- **Asking a question takes the question.** `yield_claim` with reason
  `needs_input` needs only `blocking_question`; attempted work and resume
  instructions are required only to hand work back, and evidence is optional.
  `generation` is optional on `yield_claim`, `resume_claim_handoff` and
  `complete_claim` (it is the lease the caller holds), and
  `resume_claim_handoff` with no `handoff_token` resumes the issue's open
  handoff. A call that sends them is unchanged. The work context of an issue
  its reader may claim says `claim_issue with issue_etag`, where it sent the
  reader to `get_issue_lease` first.
