- **A field an endpoint returns and its response model drops now fails the
  suite.** A response model silently removes every key it does not declare, so
  a field added to an answer and not to its model never arrived, with every
  test green: it hid a work context's openings, two security counters and a
  delegated issue's tag. `tests/response_fields.py` watches every answer the
  suite produces and fails the test that drops a key. A review found 95 such
  fields on 43 endpoints; 20 are fixed, and the 75 that remain are listed in
  `tests/response_fields.toml`, each with why its reader does not get it. An
  entry there may be removed; a new one needs a reason.

  For contributors, three more things changed with it. A module that only the
  app imports and the test map does not know now fails
  `tests/test_generate_test_map.py`, because one such module made the changed
  profile run the full suite for 30 of 36 recent merges; the map is
  regenerated. A scheduled workflow that fails opens a GitHub issue named for
  it, or adds to the one already open. And the pinned Python dependency sets
  are checked against the advisory database every day, by CI's own audit
  steps, where an advisory used to surface as a red check on the next
  unrelated pull request.
