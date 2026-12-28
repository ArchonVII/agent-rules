---
name: decisions-api
description: "Use when an agent or script needs a fast typed judgment about text or images (a yes/no probability, a pick from fixed options, or a score on ordered levels) through the OpenAI Decisions API, for example routing or triaging items, or verifying which written-out candidate a document shows."
---

# Decisions API

Ask the OpenAI Decisions API typed questions through `llm-gateway`. The gateway holds the key, validates the request, enforces the shared daily spending cap, and records each call that reserved spend. The machine notes say where its folder is.

## Before writing questions

Read `docs/decisions-guide.md` in the gateway's folder. It is the one home for question types, wording, evidence, batching, reading answers, and what is still unknown. Follow it; don't work from memory of it.

## Calling it

1. Write a request file in the shape shown in the `decide` section of the gateway's README: `label`, `privacy`, `evidence`, `questions`, optional `max_usd`. Use a `label` naming your repo and task (`<repo>:<task>`); it appears in the ledger.
2. Run `llm-gateway decide --input <file>` (or `--input -` with the JSON on stdin).
3. Check `ok`. On `false`, read `error.kind` and fix the request or stop. `budget_exceeded` means this request's worst case doesn't fit what's left of today's allowance. Check `llm-gateway decisions-usage`; a smaller request may still fit. Otherwise stop and tell the owner.
4. Read the answers as the guide's "Reading the answers" section says.
5. Report what the answers changed, with the call's `record_path`.

## Rules

- Never put a key in a request, argument or file. The gateway reads it from the environment.
- `private` and `secret` evidence is refused. Classify the data honestly; don't relabel it to get past the check.
- The gateway's `DECISIONS.md` records the daily cap.
