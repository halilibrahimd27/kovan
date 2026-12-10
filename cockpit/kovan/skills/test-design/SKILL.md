---
name: test-design
description: How to write tests that would catch a broken implementation — mutation thinking, boundaries, one behaviour per test. Read it before you add or judge tests.
---

# Tests that catch real breakage

A test earns its place when it **fails on a plausible wrong implementation**. Passing on the right code is not enough.

## For every acceptance criterion
1. Name the behaviour in one sentence; that is the test name (`test_div_rejects_zero_divisor`).
2. Write down two or three wrong implementations someone could ship: an off-by-one, a swapped operator, a missing
   branch, an ignored argument, a check done after the side effect. Make sure at least one assertion fails on each.
   Values that hide mistakes: `0`, `1`, equal operands (`sub(0, 0)` passes for `a + b` too), empty input.
3. Cover the edges the criterion implies: empty, one, many; the boundary and one past it; invalid input and the
   exact error it must raise (type *and* message when the message is part of the contract).

## Keep tests honest
- One behaviour per test; arrange–act–assert; no logic (loops, ifs) that could hide a failure.
- Assert on outcomes the user sees (return value, response, stored row, emitted event), not on private calls.
- No sleeps or real network; inject time and randomness. A flaky test is a failing test.
- Run the new tests once against a deliberately broken copy of the code when you can (and restore it): a test you
  have never seen fail has not proven anything. Say so in your hand-off when you could not do it.

## When you judge someone else's tests
Check each criterion has a test that would fail without the change. Missing negative cases, assertions that only
check "no exception", and tests that mirror the implementation line by line are the usual gaps.
