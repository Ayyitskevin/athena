- **The security surface reports every refusal it records.** Athena records six
  kinds of refusal, and the REST models named the first four.
  `GET /security/events`, and MCP's `list_security_events` with it, answered 500
  once a throttled login or a removed account's refused attempt was on the
  trail, and `GET /security/counts` left those two counters out. Both now
  answer all six, either can be narrowed by any of them, and a test fails if a
  seventh kind is recorded without the models naming it.
