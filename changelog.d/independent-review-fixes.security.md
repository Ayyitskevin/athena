- **What an independent security review of c848170 found, closed.**
  A removed account signed in again through SSO and a session it held still
  resolved: a removed account now opens no session and resolves none, whatever
  its identity provider says. A password login racing a reset could open a
  session on the old password, and its legacy-hash upgrade could overwrite the
  reset: the upgrade is a compare-and-swap and the session opens only against
  the hash just verified. An attachment download authorized one read and served
  another: it now reads the row once. The space HTML export inlined any
  attachment a page named: it now inlines only what the exporter can see. A
  webhook's whole URL went into the audit log every webhook is sent: the log
  records scheme, host and port only (rotate a webhook URL that carried a
  credential). And hidden work showed through what an agent reads: the
  `has:children`, `has:parent` and `has:blockers` atoms, the desk's
  `sub_issues_done` lane and the `children_done` notice now weigh only what the
  reader can see.
