---
name: delegate-and-review
description: "Use before launching a subagent, writing a brief, or getting the review before a merge."
---

# Delegate and review

## When to use a subagent

Build the change yourself. Use a subagent only when the work needs broad reading your context doesn't hold, can run beside other work, or needs fresh eyes. You stay the session the owner talks to, so never hand a whole job to a background agent.

| Agent | Use it to |
|---|---|
| `builder` | build one brief in its own worktree |
| `investigator` | answer one question that takes a lot of reading, or find the cause of a bug that survived two fixes. Give it the symptom and what was ruled out, not your theory. Save its findings, and open two of its citations before relying on them |
| `reviewer` | check a design, a diff, the running product, or a visual against its reference. Never use it on work it built |

For a quick search, use the tool's own search agent. Every agent uses the model of the session that starts it, so don't set one.

## Design first

When a design choice would be costly to undo, write one page before any brief: what it reuses, which module owns each new piece, what will be thrown away, and the simpler option you rejected. Have it reviewed with the `design-review` skill.

## The brief

Give directions, not history or line-by-line steps. Settle every choice that changes what the product does. Check each claim about the code against the code as it is now.

- OUTCOME: one sentence, what the product does when done, as its user sees it.
- SHOW IT: where a person sees it work, what to do there and what must appear. Name any test, and what it guards.
- READ: the files or functions to start from.
- RULES: the owner's rules that apply, the code to reuse, the layer each new piece belongs to, and exact fields, values and failure behavior.
- LIMITS: files it may change, files it must not, and roughly how big the change should be.
- RETURN: DONE, BLOCKED or NEEDS CONTEXT first, then what it saw, the commits, and what is unverified.

Each brief ends in something a person can see working. Split by what can be seen, not by layer.

## While agents run

- Run agents side by side only when their file lists don't overlap.
- Only you pull, rebase, merge, clean up the shared tree, or edit plans, AGENTS.md, skills and docs.
- Run one heavy job at a time.
- Wait for the finish notice instead of polling.
- Give a blocked agent the missing context or a smaller brief, never the same brief again.
- Send review fixes back to the agent that built the work if it finished recently, otherwise to a fresh one.
- Stop an agent once you have its result.

## Review before a merge

Every change gets one review from a fresh session that didn't write it, after it has been run in the product. The `reviewer` agent does this. An editorial-only change needs none. For a risky change, use another company's model instead, as in the table. Risky means it touches saved data, sign-in, permissions, payments or code that other projects use.

| You are | The reviewer is |
|---|---|
| Claude on the PC | Codex, through `mcp__codex__review` with only `prompt` and `workingDirectory` |
| Codex on the PC | Claude, through the `reviewer` agent. The machine notes hold the command |
| In the cloud | GitHub's Codex review of the pull request |

The prompt names the commit, carries OUTCOME, SHOW IT and the `design-review` checklist, and says:

- Block only when the product doesn't do what OUTCOME and SHOW IT say, on a bug shown with the input that triggers it, or on a broken written rule. List the rest as non-blocking.
- Read code before making a finding about it. Finding nothing is a valid result.
- Write each finding in this order: the evidence (file, line, quoted text or output), how it fails, who it reaches, then severity.
- Say what now exists twice, whether any test takes its expected values from the code it tests, and which docs are now out of date.

GitHub's review takes no prompt, so answer the last line in the pull request. After fixing a blocking finding, get one check of that fix only. After three rounds on one finding, or in one component, stop fixing: write the root cause, then redesign or ask the owner.
