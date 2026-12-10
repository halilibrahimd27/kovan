---
name: docker-compose
description: Keeping a Dockerfile and compose files correct, small and safe when the code changes — what to check and how to verify without deploying. Read it before you change Docker files.
---

# Dockerfile and compose changes

Your job is to keep the container setup in step with the code, not to redesign it.

## When the code changed
- New dependency → it is installed in the image (lock file copied before the sources, so the layer caches).
- New port, environment variable, volume or service dependency → it appears in compose (and in `.env.example`
  with a placeholder, never a real value), and the service that needs it waits for it (`depends_on` with a health
  check, not a sleep).
- New entry point or command → `CMD`/`ENTRYPOINT` and the compose `command` agree.

## Rules that prevent the usual breakage
- Pin base images to a version tag (`python:3.12-slim`, not `latest`); keep the image family the project uses.
- Multi-stage when build tools are not needed at run time; run as a non-root `USER` when the image already does.
- `COPY` only what the image needs; keep `.dockerignore` excluding `.git`, `.env`, build output and secrets.
- Never bake a secret into an image (no `ARG`/`ENV` with a token, no copied `.env`); secrets come from the runtime.
- Health checks call a cheap endpoint or command that proves the service answers.

## Verify without deploying
1. `docker compose config -q` — the compose files parse and every variable resolves.
2. `hadolint Dockerfile` when it is installed — fix errors, explain any warning you leave.
3. A local `docker build` only when the milestone needs it and the operator allows it; never push, log in to a
   registry, or remove containers, images or volumes.

Say in your hand-off what you verified and what you could not (no Docker on this machine is a valid answer).
