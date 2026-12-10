---
name: docs-writing
description: How to update a project's documentation after a change — what to touch, how to write it so a newcomer can act on it. Read it before you edit README or docs.
---

# Documentation that matches the code

## What to touch
- Find every place the change makes wrong: README sections, usage examples, configuration tables, command help,
  CHANGELOG. Search for the old names and flags (`grep -rn`), not only the file you remember.
- Add a CHANGELOG entry when the project keeps one: what changed for the user, in their words.
- Do not document internals the user never sees, and do not restate what the code already says clearly.

## How to write it
- Lead with what the reader can do, then how: a one-line purpose, the command or snippet, the result they should see.
- Every example must run as written: real flags, real paths, realistic values. Run it when you can.
- Short sentences, active voice, one idea per paragraph; the same term for the same thing everywhere.
- Say the limits plainly (what is not supported, what needs a login or a secret), next to the feature, not in a
  separate caveats page nobody reads.
- Match the existing tone, headings and formatting of the project; keep line length and Markdown style consistent.
