---
name: jenkinsfile
description: Changing a declarative Jenkinsfile safely — stages, agents, credentials and shared libraries — and checking it before it runs. Read it before you edit a Jenkinsfile.
---

# Jenkinsfile changes

Every build of the project runs this file. Change it only when the milestone needs a new or different step.

## Before you edit
- See whether it calls a shared library (`@Library(...)`, a single call like `standardPipeline(...)`): then the
  stages live in the library, and the change usually belongs in the parameters you pass, not in new stages.
- Note the `agent`, `tools`, `options` and `environment` blocks: new steps run in that environment.

## Rules that prevent the usual breakage
- Keep declarative syntax if the file uses it; do not mix in scripted blocks unless one already exists.
- Credentials only through `credentials('id')` / `withCredentials` with the IDs the file already uses; never write a
  secret, and never `echo` a credential (Jenkins masks it only in some places).
- A new test step publishes its reports (`junit`, coverage) in `post { always { … } }` so failures are visible.
- Do not change triggers, agents labels, deploy stages or approval (`input`) steps unless the milestone says so.
- Keep `sh` steps short and quoted; long logic belongs in a script in the repository that the step calls.

## Check before it runs
- Make sure every stage name, credential ID and tool name you reference already exists in the file or the library.
- If a Jenkins linter is available to you (`declarative-linter` over the CLI), use it; otherwise say that the file
  is unchecked and what to watch in the first build.
