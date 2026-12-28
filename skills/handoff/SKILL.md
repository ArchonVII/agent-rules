---
name: handoff
description: "Use when work will outlive this session, or when resuming, updating or finishing it."
---

# Hand off work

1. Keep one file per piece of unfinished work, in `docs/lanes/`. Work that ends in this session needs none.
2. Write for someone who has seen none of this conversation. Keep it to a page.
3. Put these in it, in this order:
   - the goal
   - what the owner approved, in their words, with its limits
   - what works now and how to run it, with the branch and pull request
   - the next step
   - what is waiting on the owner
   - what was tried and failed, and why
4. Leave out what Git, the code or AGENTS.md already says.
5. Wait for running work to finish before writing. If something must keep running, say what it is, where, and how to stop it.
6. Rewrite what is no longer true. Don't add to the end.
7. When the work is done, move lasting facts to AGENTS.md or the docs, and delete the file in the same pull request.
