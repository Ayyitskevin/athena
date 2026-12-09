- **Deleting a project takes its sprints with it.** A project that still held
  a sprint was refused deletion with "delete its sprints first", and nothing
  can delete a sprint any more. The sprints a project holds are now removed in
  the same transaction as the project. A project that holds an issue is still
  refused, so no issue is left pointing at a removed sprint.
