---
name: design-review
description: "Use to check the shape of a design before it is built, or of a change before it is merged."
---

# Design review

Read the repo's AGENTS.md, the design or diff, and the existing code around it. Answer each question with a finding or "none". Change nothing.

1. **Reuse:** does something in the repo, or a library it already has, do this job? Name it.
2. **Size:** which parts could go with the outcome still met? Look for options, layers and settings nothing uses.
3. **Boundaries:** does each new piece do one job, in the module that owns that job? Input, state and drawing in one class is a finding.
4. **Duplication:** is any logic, constant or rule now written in two places?
5. **Scope:** does it change anything the outcome doesn't need?
6. **Data and state:** is outside data checked once, where it enters? Can the data hold a state the rules forbid? Does any state have two writers? Is a retry safe?
7. **Test-only code:** does the product carry a mode or flag that only a test uses?
8. **Names and comments:** does any name or comment say something the code doesn't do?

Propose the smallest change that fixes each finding. `delegate-and-review` says how to write a finding and when it blocks.
