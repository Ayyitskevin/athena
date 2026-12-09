- **Five settings are removed.** `ATHENA_UNPARK`, `ATHENA_AUTOMATION`,
  `ATHENA_AUTOMATION_INTERVAL`, `ATHENA_WEBHOOK_DELIVERY` and
  `ATHENA_WEBHOOK_INTERVAL` configured what no longer exists. Take them out of
  a deployment's environment: Athena warns at start about a setting it does
  not know. `ATHENA_WEBHOOK_TIMEOUT` stays and caps each POST of the operator
  push.
