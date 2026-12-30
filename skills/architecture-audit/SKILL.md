---
name: architecture-audit
description: "Audit a repository for tangled responsibilities, God scripts, duplicated rules, hidden dependencies and unnecessary files. Use for a broad or focused architecture audit, or to reassess a previous audit."
---

# Architecture audit

Explain which changes are harder than they should be, what can go wrong and how to tell whether a repair would help. For an audit alone, leave tracked files and live systems unchanged. Use disposable local data and fake external effects. Follow the repo's instructions.

## Establish what you are reviewing

- Record the revision, supported variants, entry points, current work and relevant constraints. Compare the local checkout with the requested baseline. Inspect relevant open changes against their actual base. Distinguish proposed, merged, deployed and verified behavior. Look for interactions even when files differ.
- When checking another audit, read the original request and report. Separate what the reviewer tested, what they inferred and what they excluded. Recheck significant claims or omissions at their revision and the current one where practical. Do not attribute a later regression to the earlier review.
- Start with a recent change that crossed boundaries, or a documented operation if history is unavailable. Follow a real operation from each relevant entry point through validation, state changes, persistence, display and cleanup. Include cancellation, failure and retry. Name each rule's authoritative source, each writer and which instance or version it acts on.

## Look for decisions in the wrong place

- In a large file or mixed function, group fields and operations by reason to change and lifetime. Separate coordination from decisions. Trace circular imports, callbacks and forwarding layers to their actual effect. Show which unrelated edit or setup a split would eliminate.
- Search for the same decision expressed with different names, units, defaults or comparisons. Check configuration, schemas, UI, jobs, tests, generators and packaging. Use history to find repeated edits for the same reason. Give the range, paths and counting method for metrics.
- Before recommending removal, trace producers and consumers including dynamic registration, old data, external clients, rollback and build tools. Identify what unique failure a test catches. Preserve independent verification, necessary checks at trust boundaries and different rules that happen to look alike.

## Try to disprove the design

State what must stay true and why. Run an ordinary case, then change one thing. Select the most relevant contrasts below. Include an interaction across boundaries that existing tests exercise only separately.

| Risk | Experiment |
| --- | --- |
| Shared state | Switch A to B and back. Deliver A's delayed result after the switch. Check both instances. |
| Retry or interruption | Interrupt between durable steps. Retry immediately, then repeat with newer work saved in between. Check the original result, newer work, notifications and cleanup independently. Distinguish two fresh actions from a repeat of one action. |
| Misleading summary | Keep a total, count or status fixed while changing the underlying items, identities or order. Compare what was shown, accepted and stored. Check which promise the product actually makes. |
| Policy drift | Try below, at and above a limit through different callers. Compare real local storage with its test doubles. |
| Hardcoded assumptions | Try a second instance, a feature absent versus installed but empty, and a different supported variant. Count required edits to existing behavior separately from data, registration and tests. |
| Unintended work | Repeat a read, redraw or build. Change an unrelated input, then a relevant one. Count writes, events, rebuilds or retained resources. |
| Partial completion | Fail one item in a batch. Check its neighbors, subsequent jobs and a retry of the failed item. |

Run focused existing checks and try the running product where safe. Use an independent expected result. If blocked, name the missing evidence and the next practical check.

## Report

Lead with the highest-impact findings supported by evidence. Give a short ranked backlog, intentional separations and a coverage map showing what ran, what was read and what remains unchecked. A clean result needs examples of meaningful checks that passed and their limits.

For each finding give the user impact or maintenance cost, revision and code location, rule, baseline, controlled change, expected and observed results. Label reproduced behavior, source evidence and hypotheses separately. State any unresolved product choice.

Recommend the smallest repair, its owner, what should disappear, what must stay unchanged and a regression check. Measure progress by repeating the original change or failure. Fewer files alone cannot show that a competing decision went away.
