- **What needs the operator no longer counts what was removed.** The attention
  summary loses the cards `failing_automation_rules` and `failing_webhooks`,
  the ranked queue loses the signals `failing_automation_rule` and
  `failing_webhook`, and `/metrics` loses those two `athena_attention` rows
  and every `athena_parked` row. `GET /users/me` no longer carries `parked`,
  and the refusal code `parked` is gone. The dashboard's "In flight" panel of
  active sprints is gone, and so is its count of active sprints.
