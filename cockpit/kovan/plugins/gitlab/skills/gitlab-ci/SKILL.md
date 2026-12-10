---
name: gitlab-ci
description: Changing .gitlab-ci.yml safely — stages, rules, caches, artifacts and secrets — and checking it before it reaches a pipeline. Read it before you edit GitLab CI configuration.
---

# GitLab CI changes

A broken `.gitlab-ci.yml` stops every pipeline of the project, so change it only when the milestone needs it.

## Before you edit
- Find where jobs come from: `include:` (local files, templates, other projects), `extends:` and YAML anchors. A job
  you do not see in the file may be defined in an included one; change it where it is defined.
- Note the `stages:` order and the `rules:`/`only:` conditions: a job you add must run where it is needed (merge
  requests, the default branch, tags) and nowhere else.

## Rules that prevent the usual breakage
- Keep the project's style: `rules:` or `only/except`, not a mix in one job.
- New tools go into the job's image or `before_script`, pinned; cache by lock file (`cache:key:files`).
- Artifacts: name what later jobs need, set `expire_in`; test reports go to `artifacts:reports:junit`.
- Never write a secret in the file: use the CI/CD variables the project already defines (by name), and never echo
  them. Do not add `when: manual` gates or `allow_failure: true` to make a red job green.
- Jobs that deploy are not yours to change unless the milestone says so.

## Check before it reaches a pipeline
1. `glab ci lint` when glab is available (it validates against the real instance, includes resolved).
2. Otherwise check the YAML parses and every `extends`/`needs`/`dependencies` name exists.

Say in your hand-off which jobs you changed, on which events they run, and how you checked it.
