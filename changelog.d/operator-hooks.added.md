- **Claude Code hooks that keep a seat in protocol.** `athena-mcp hook
  session-start` puts the desk's gist into a session's context (who the token
  is, what it holds, the first three moves), and `athena-mcp hook stop` keeps a
  turn from ending, once, while the token holds a claim or the operator's run
  control is open, naming the call that settles each. Onboarding and token
  minting print the hooks block (`claude_code_settings`) beside the MCP config,
  in REST, the cockpit and the demo. The hooks hold no secret: they read the
  token from the MCP config already on disk. They read one desk, write nothing,
  and never stop a session from starting or ending when Athena cannot be read.
