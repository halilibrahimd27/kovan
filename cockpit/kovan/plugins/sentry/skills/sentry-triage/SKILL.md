---
name: sentry-triage
description: Fixing an error reported to Sentry — reading the event, reproducing it in a test, fixing the cause, and keeping events free of secrets and personal data. Read it when a milestone fixes a reported error.
---

# Fixing a reported error

## Read the event first
- The stack trace's top in-app frame is where it surfaced, not always where it started; follow the values back.
- Use the tags (release, environment, browser/OS), breadcrumbs (what happened just before) and how often and since
  when it occurs: an error that started with a release points at that release's diff.

## Fix the cause, prove it
1. Write a test that reproduces the event's conditions and fails on the current code.
2. Fix the cause (the wrong value, the missing check), not the symptom; do not wrap the call in a `try` that hides
   the error from Sentry.
3. The test passes; related paths with the same input shape are covered too.

## Keep the reporting healthy
- Do not change the DSN, environment, release naming or sampling rates unless the milestone asks.
- Expected failures (validation, 404) should not be reported as errors; unexpected ones must still reach Sentry.
- Never put secrets, tokens or personal data (e-mail, national ID, phone, full names) into messages, tags, extra
  data or breadcrumbs; scrub them before they are logged.

Say in your hand-off which event the fix addresses (the error type and the frame) and how the test reproduces it.
