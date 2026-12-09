# Page templates and the daily note

Two page-creation habits that let a space grow without ceremony: a page made
from a template, and one note a day. Both make ordinary pages through the
ordinary page command, so what they create is versioned, attributed and on the
activity trail like any other page.

- [Templates](#templates)
- [The daily note](#the-daily-note)
- [Limits, stated](#limits-stated)

What links a page to the rest of the workspace is in
[BACKLINKS_SPEC.md](BACKLINKS_SPEC.md) and
[OUTGOING_LINKS_SPEC.md](OUTGOING_LINKS_SPEC.md); how a saved `[[Title]]` link
keeps its page through a rename is in
[RUNBOOK_LINK_IDENTITY_SPEC.md](RUNBOOK_LINK_IDENTITY_SPEC.md).

## Templates

**A template is a page carrying the `template` label.** There is no template
table and no `is_template` column, and that is a deliberate choice against
schema:

- A template *is* a page — written, versioned, commented on, linked to, archived
  exactly like one. A separate table would have to re-grant every one of those.
- Marking one is already an audited, reversible, attributed write, because the
  label commands emit their own activity events. A new column would have needed a
  new command, a new verb, and a new undo compensator to reach the same standard.
- "Which pages are templates" is a *query*, and Athena already answers it.

The honest cost: a workspace already using a label called "template" for
something else will see those pages offered as templates. The label is the
marker, so that is a naming collision, not a data problem — detach the label and
the page stops being one.

Templates are listed per space (`GET /spaces/{id}/templates`), because a template
is offered where it is used. Creating from one copies the **body** and never the
labels — inheriting them would carry `template` across and make every page
created from a template a template itself, a self-replicating menu.

Substitution is `{{title}}` and `{{date}}`, and nothing else. A template language
is a programming language, and a page body is not a place to run one. An unknown
`{{...}}` is left exactly as written rather than erroring or blanking: it is
content, and the author may have meant it literally.

## The daily note

One button on a space: **Open today's note**. It finds or creates the page titled
with today's date, seeded from that space's `Daily Note Template` if it has one.

- **Idempotent by construction.** The lookup and the insert share one
  `BEGIN IMMEDIATE` transaction, so two concurrent first-visits serialize and the
  second finds the first's page. A daily note is exactly the surface a
  double-click or a prefetching browser hits twice.
- **Revisiting writes nothing.** No budget charge, no event. Visiting an existing
  note is a read; stamping `page_created` on every visit would turn a morning
  habit into audit noise and make the trail lie about when the page came to be.
  The REST endpoint returns **201** when it created the page and **200** when it
  found one, so a caller can tell the difference.
- **A space with no template still gets notes** — they simply start empty. The
  feature must not require setup you have not done yet.
- A page merely *named* `Daily Note Template` is not one. The label is the only
  rule; two rules for the same thing is how drift starts.

Paired with [live embeds](EMBEDS.md), the daily template is where the morning
page earns its keep — an embed directive in the template means every day's note
opens showing live work rather than a stale copy:

````markdown
# {{date}}

## Needs attention

```athena
kind: issues
q: is:open assignee:@me sort:priority-desc
limit: 10
```
````

## Limits, stated

- **Dates are UTC.** Athena stores no per-user timezone, and everything else
  durable here is UTC (`datetime('now')`, the activity trail). An operator west
  of Greenwich rolls over to a new daily note before their own midnight.
  Written down rather than papered over with a guess.
- **No template variables beyond title and date**, and no per-space default
  template other than the daily one.
