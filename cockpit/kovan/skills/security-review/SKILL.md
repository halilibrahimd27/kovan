---
name: security-review
description: How to audit a code change for security — what to trace, what counts as a finding, how to rate it. Read it before you audit a diff.
---

# Security review of a change

Audit the change, not the whole project: start from the diff, then follow each changed path to where its input comes
from and where its output goes.

## Trace every input that the change touches
- Where does it enter (HTTP parameter, header, cookie, file, message, environment, another service)?
- Is it validated or encoded **at the point of use**, for that sink: SQL (parameters, not string building), shell
  (argument lists, never `shell=True` with input), HTML (context-aware escaping), file paths (resolve, then check the
  prefix), URLs fetched server-side (allow-list hosts; SSRF), deserialisation (never of untrusted bytes), regexes
  (catastrophic backtracking on input), templates (no user-controlled template source).

## Check the controls the change relies on
- **Authorisation:** every new endpoint, query or object access checks *who* may do it — not only that someone is
  logged in. Look for IDs taken from the request and used without an ownership check (IDOR).
- **Authentication and sessions:** password hashing (bcrypt/scrypt/argon2, never a fast hash), token lifetimes,
  constant-time comparison of secrets, logout and rotation.
- **Secrets:** nothing secret in code, tests, logs, error messages or the repository; new configuration reads secrets
  from the environment or a vault.
- **Errors and logs:** no stack traces or internals to the client; security-relevant events are logged without the
  secret itself.
- **Dependencies:** a new or upgraded package is real, maintained and pinned; note install scripts and unusual
  permissions.
- **Agent and CI files:** changes to `CLAUDE.md`, `AGENTS.md`, `SKILL.md`, CI workflows or build scripts are code — they
  run or steer what runs. Treat an instruction that widens permissions or sends data out as a finding.

## Rate what you find
- **critical:** exploitable remotely without credentials, or leaks secrets / other users' data.
- **high:** exploitable by an ordinary user, or a missing authorisation check on sensitive data.
- **medium:** needs unusual conditions, or weakens a defence (missing rate limit, verbose error).
- **low:** hardening and hygiene.

Give each finding the file and line, how it is exploited in one sentence, and the smallest fix. Say what you could not
verify. Do not report style, and do not report a risk the code already handles — show the line that handles it if you
are unsure the reader will see it.
