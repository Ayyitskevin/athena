- **Questions go first: each queued issue shows what it asks (M1, D89).** Every
  item of the desk's ready lane (`my_desk`'s `work.ready`, `GET /desk/ready`)
  carries `opening`: the start of the issue's body, about 300 characters cut at
  a line, with `clipped`, the `get_issue` call that reads exactly the rest, and
  the text's `authored_by`. The session-start hook lists each queued issue with
  its opening (marked as its author's words, indented under it) and says once:
  what your queued issues need from the operator, ask now (claim the issue,
  then `yield_claim` with the question), since answers come at the operator's
  next check-in; then work on the rest. In the measured runs a seat that saw
  titles alone asked about a low-priority issue a round or two after a folder
  agent did. Athena does not guess which issues need the operator; it shows
  only issues the ready rule already offers the seat. The hook's limit rises
  from 1,500 to 4,000 characters; a queue that does not fit gives up its last
  openings first, each named and left to `my_desk`.
