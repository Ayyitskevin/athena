- **Deleting a project takes its sprints with it.** A project that still held
  a sprint was refused deletion with "delete its sprints first", and nothing
  can delete a sprint any more. The sprints a project holds are now removed in
  the same transaction as the project, each with a `sprint_deleted` event that
  keeps its name. A project that holds an issue is still refused, and so is
  one with an issue elsewhere still in one of its sprints (only a database
  written to before 2026-07-11 can hold one): take that issue out of the
  sprint first.
