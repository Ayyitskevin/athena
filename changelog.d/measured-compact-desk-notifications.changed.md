- **The desk previews each notification group's newest event compactly (M5).**
  `GET /desk?group=issue`, which `my_desk` reads by default, carries a group's
  newest event as `verb`, `by` (the actor's name) and `at`, with `detail` and
  the detail's `authored_by` when the event has a detail (a comment's event
  does not: its words stay on the issue), where it repeated the whole row: the
  notification and event ids, the actor id, two timestamps and the target the
  group already names. In the measured runs a seat's desk was 3.9 KB, half of
  it such groups. The group keeps its target, counts, verbs and the
  `unread_ids` that acknowledge it; `GET /notifications/grouped` and
  `list_notifications` keep the whole row.
