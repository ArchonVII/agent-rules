---
name: write-tests
description: "Use when writing, reviewing or removing tests."
---

# Write, review and remove tests

## Writing a test

1. Name the mistake it should catch and who would notice. If nobody would, don't write it.
2. Test at the level where the mistake would show. For something a person does, go through the real flow. For a rule that must hold for every input, use generated inputs. For a rewrite, compare old and new on the same inputs. Use the real parts. Fake only what is outside the product, such as the network, the clock or a paid service, and copy the fake's behavior from a real response.
3. Take the expected value from the requirement, a worked example or a trusted source. Never copy it from the code's output or repeat the code's formula.
4. Watch it fail. For a bug, run it before the fix. For behavior that already works, break the code the way step 1 describes. It must fail on its assertion, not on a crash, timeout or setup error. Restore the code.
5. In the PR, give one line per new test or table of cases: what you broke and the failure you saw.

## Reviewing tests

1. Start from the product, not the test file. List the behaviors that matter most in the code under review.
2. Confirm the tests pass on unmodified code. One that doesn't is broken, so report it and draw no conclusions from it.
3. In a scratch copy, plant a realistic fault in each behavior: reverse a condition, skip a step, drop a save, use the wrong unit, return early. Use the repo's mutation tool if it has one.
4. Report the faults nothing caught first. They matter more than redundant tests.
5. Never call a test good from reading alone. Say "read, not proven" if you did not break the code.

## Acting on a missed fault

Add or strengthen a test only if a user would notice the fault or data would be wrong. Ignore layout positions, tuning values, log text, and changes that make no difference to the result. Prefer strengthening a test over adding one.

## Removing a test

Keep the suite lean, even when a removal saves no time, because agents copy the tests they find. Remove a test when the behavior is gone, when it cannot fail, when it fails after a rewrite that changes nothing a user would notice, or when another test catches the mistake it was written for. Combine tests that make the same check on different inputs into one table. Before removing one, plant that specific mistake and confirm another test fails. Shared catches of broad faults do not prove a duplicate. When removing several, check them together.
