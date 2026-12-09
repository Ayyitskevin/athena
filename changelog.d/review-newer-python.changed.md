- **The suite runs every day on Python 3.13 and 3.14.** Only Python 3.12 was
  ever run. A daily workflow now installs the same pinned set on the next two
  interpreters and runs the suite, and a failure opens an issue. Athena still
  supports Python 3.12 only: a newer one needs a pinned, audited set of its
  own. The first runs passed on both but for two differences on 3.14, now
  handled: the test-map recording forces the coverage tracer that records
  which test ran a line, and a deeply nested recovery manifest, which 3.14's
  JSON parser reads where earlier ones gave up, is still refused cleanly.
