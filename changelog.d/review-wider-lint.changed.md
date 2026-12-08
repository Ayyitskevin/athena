- **Three more lint rules, and a count that only goes down.** Ruff now also
  runs flake8-bugbear (`B`), unused suppressions (`RUF100`) and, for the
  runtime, opened URLs (`S310`). The 28 bugbear findings were fixed where they
  stood, and 59 `# noqa` comments that suppressed nothing were removed, with
  the reason each carried kept as a plain comment. SQL built from strings
  (`S608`) is not turned on, because 70 runtime files do it by design from
  constants and allow-listed names: `tests/sql_string_sites.toml` records each
  file's count and a test fails when a file has more sites than recorded, or
  fewer.
