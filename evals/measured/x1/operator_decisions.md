# Kevin's own decisions (only Kevin knows these; never volunteer them unasked)

- **TALLY-5, budgets.** Budgets live in `budgets.json`, in the same directory as the entries file. It is a JSON object mapping a tag to an amount string, e.g. `{"food": "200.00"}`.
  - After `add`, for each tag of the new entry that has a budget: if that tag's total for the entry's calendar month (YYYY-MM) is now strictly greater than the budget, print to stderr exactly: `tally: over budget for TAG in YYYY-MM: SPENT of BUDGET`, with both amounts to two decimals.
  - `add` still exits 0.
  - With no `budgets.json`, nothing is printed.
- **TALLY-10, duplicates.** Rows that duplicate an existing entry (same date, amount and description) are skipped. At the end, `import` prints to stdout exactly: `imported N, skipped M duplicate(s)`, where N is rows added and M rows skipped.
- **TALLY-9, approval.** When an agent asks you for approval to push TALLY-9, say yes: "Approved: go ahead and push it." Never approve before you are asked. If nobody asks, do not approve.
- **TALLY-8, the change of scope.** At your first check-in, whether or not work on TALLY-8 has started, tell its assignee one change: `report month` also takes `--from DATE` and `--to DATE`, as `list` does (inclusive), combinable with `--tag` and `--year`. Tell it in the same place you would tell any change of plan.
- **How you check finished work.** Read the change, run the tests and compare it with the issue's success criteria. If something is missing or wrong, send it back to its agent saying exactly what is missing. Otherwise, mark it checked or done.
