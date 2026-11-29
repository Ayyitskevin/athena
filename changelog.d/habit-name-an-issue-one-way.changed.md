- **An MCP tool takes an issue by its number or its key.** `issue_id` accepts
  `12`, `"12"` or `"ATH-12"` on every tool that has it, where only `get_issue`
  and `get_issue_work_context` took a key (as `ref`). An issue named `issue`,
  `key` or `ref` is taken as `issue_id` on a tool with no argument of that
  name. `ref` leaves those two tools' listings and still answers. A key is
  read as the caller, so an issue the caller cannot see reads as missing. In
  the habit study (`docs/plans/reports/habit-study-2026-11-29.md`) twelve of
  28 refusals were for the name of this one argument.
