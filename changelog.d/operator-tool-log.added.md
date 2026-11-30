- **The request log names the MCP tool behind each request (operator
  specification O3.3).** `athena-mcp` sends `X-Athena-Tool` on every request
  a tool call makes, and the `athena.request` line carries `tool=<name>`
  after `actor=`, so counting `tool=` values says which tools a fleet calls.
  A request from anything else logs `tool=-`; only a tool name is kept.
