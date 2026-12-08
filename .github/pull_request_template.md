## Outcome

<!-- What user/operator outcome does this change produce? -->

## Why

<!-- State the problem, invariant, or evidence that motivated the change. -->

## Boundaries

<!-- What deliberately did not change? Note migrations, auth, schema, API, or deployment effects. -->

## Verification

<!--
Paste the gate receipt (AGENTS.md, "Definition of done"): the profile you ran
and the commit it ran on (its `COMMIT:` and `PROFILE:` lines), then its closing
lines, from `STAGES RUN:` to the verdict, or attach the file written by
`scripts/gate.sh --json <path>`. Done means the product profile:
`PRODUCT GATE PASS`. A `quick` or `changed` receipt is PARTIAL and says so.
-->

- [ ] Gate receipt: profile, commit, and closing lines (or the `--json` file), pasted below
- [ ] Ran it: how the app was started and which changed route was exercised (done item 2)
- [ ] Relevant artifact, security, migration, or UI checks
- [ ] Second reader, when more than 400 lines under `src/athena` changed: who read the diff, and where each finding is answered

```text
```

## Risk and rollback

<!-- Identify the highest-risk assumption and how to detect/reverse a bad result. -->

## AI assistance

<!-- Name material AI assistance and the human-owned decision/verification boundary. -->
