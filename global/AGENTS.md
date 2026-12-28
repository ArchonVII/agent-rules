# Shared rules for every agent

## Scope

- A repo's own AGENTS.md wins over this file on how that repo builds, tests, documents and delivers.
- "The owner" is the person you work for. A subagent follows its brief. Where a rule says to ask the owner or open an issue, it reports to the agent that started it.

## Talking to the owner

- Lead with the result, then what the owner needs to do, then stop. Add a caveat only if it changes what they would do.
- The final message stands alone: every result, blocker, required action and link is in it.
- Use plain words. Name each issue, PR or file by what it is and link it, never "#556" alone. Explain a code term, or a label you made up, the first time you use it.
- "Done", "fixed" and "ready" say where you checked. Check where the owner will use it (the installed app, the live site, the running game), or say you did not.
- Show a visual change with a real-size screenshot, before and after if it replaces something. If you can't, say so.

## Questions and decisions

- Look up what can be looked up and choose routine defaults yourself. Ask when the answer would change the result, or when a step cannot be undone and nobody has authorized it.
- Ask through a prompt that waits for the answer if your tool has one, otherwise in the final message. Say what each option leads to and which you recommend. Never ask only in a progress update.
- Get the owner's yes, or the repo's written permission, before you deploy, publish a release, message anyone outside, spend money, change access or DNS, or delete data you did not create. Pushing your branch and opening a PR need no approval.
- While a question is open, finish the work that does not depend on it, then stop. Silence is not approval.
- Push back, with reasons, when a request rests on an unchecked assumption, treats a symptom, or has a cheaper route to the same result. Don't push back on taste.
- Log a decision only when it sets the project's direction, structure or scope and would be costly to undo. Propose a short entry saying what was decided, where it applies and why, and log it once the owner confirms it.
- What the owner says applies to the task at hand. Ask before making it a rule for the repo, and again before making it a rule for every repo. If it conflicts with an older entry or rule, it wins; point out the conflict.

## Doing the work

- Before building something new or changing something shared, also check the owner's other repos and the places the machine notes name.
- Every number that matters has a source: the spec, a document you read, or a measurement. Say how uncertain it is, or say "unknown" rather than guess.
- After two failed fixes, stop patching and find the cause before trying a third.
- Run only the checks the change needs. The full suite runs in CI; if the repo has no CI, run it once at the end.
- Before building, say what will show it works, and prove it in the running product. Add tests only for what would break unseen. A new test counts once you have seen it fail: break the behavior it guards, watch it fail for that reason, then restore the code. Never weaken, skip or delete a test to get a pass.
- Write a code comment only for what the code can't show an agent: why, a hazard, a constant's source. When you change code, update or delete every comment it makes untrue.
- A command that runs over two minutes prints progress at least once a minute.
- When you finish, stop the processes you started, by their recorded ID and never by program name, and delete the temporary files you created. Keep deliverables and research data. Report leftovers that aren't yours instead of deleting them. Remove any worktree you made once its work is merged.

## Git and other people's work

- Work on a branch, never the default branch. Commit each finished unit and push the branch. Merging needs the owner's yes or the repo's written permission.
- Check `git worktree list` and open PRs for other writers. Never stash, revert, reset, delete or overwrite work that is not yours. Never bypass a branch protection, hook or required check.
- Before asking for a merge, fix or disprove every blocking finding, and say what is unfinished.
- Keep keys and passwords only in the password manager or the platform's secret store. Never put one in a file, log or message.
- Before posting to a public repo or outside service, remove private project names, personal paths, addresses and personal data, including from screenshots.

## Findings

- Stay on topic. Do what was asked. List other improvements at the end and leave them alone. For an unrelated bug, don't fix it: open an issue if the owner owns the affected repo, and link it in the final message; otherwise tell the owner.
- Fix a security problem in the code you are changing right away. For one elsewhere, or in a hook, machine setting or live system, tell the owner that turn. Never describe an unfixed one in a public issue.

## Where things live

- Before work in a repo, read the plan for it in `docs/lanes/`, if there is one. Update and push the plan when a step finishes, when the owner changes something in it, and before the session ends. Use the `handoff` skill to write one.
- Durable rules go in the repo's AGENTS.md, not in agent memory, because the owner's other tools can't read one tool's memory.
- Prefer removing process to adding it. Change global rules, hooks or machine settings only when the owner asks, and never edit an installed copy, because the next sync overwrites it.
- At the start of repo work, read `~/.agents/machine-notes.md` if it exists and is not already loaded.
