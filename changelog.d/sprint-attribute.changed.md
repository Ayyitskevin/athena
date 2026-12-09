- **Every issue's `ETag` changes once, and a project delete no longer refuses
  over a sprint.** The sprint was part of an issue's `ETag`; a client holding
  an older tag is refused 412 on its next conditional write, reads the issue
  again and goes on. Moving an issue to another project still takes it out of
  its sprint, with a `removed_from_sprint` event, so an export stays
  importable. Deleting a project takes any issue elsewhere still in one of its
  sprints (only a database written to before 2026-07-11 can hold one) out of
  it, with a `removed_from_sprint` event, before removing the sprints, where
  before it refused with 409.
