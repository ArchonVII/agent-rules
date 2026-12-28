# Working on this repo

- `global/`, `skills/` and `agents/` hold wording the owner approved. Change it only when the owner asks, and show the old and new text.
- Before adding a rule, skill or hook, say what goes wrong without it. Prefer cutting one.
- Name a skill after its task. Codex may show the model only skill names, not descriptions.
- Keep private things out: people, private projects, personal paths, addresses and keys. PC facts go in the machine notes.
- Python uses the standard library only.
- Run `python -m unittest discover -s tests`. CI runs it on Windows and Linux. The Windows run is the only one that tests the session program and Windows paths.
- A failing hook must refuse the call. Codex and Antigravity let a call through when a hook crashes or times out, so test that case for any hook change.
- Merging needs the owner's yes. So does `install --apply` on the owner's PC, which changes what every agent there loads.

App behavior this repo depends on, to recheck when an app changes:

- Hooks: [Claude](https://code.claude.com/docs/en/hooks), [Codex](https://learn.chatgpt.com/docs/hooks), [Antigravity](https://antigravity.google/docs/hooks)
- Agents: [Claude](https://code.claude.com/docs/en/sub-agents), [Codex](https://learn.chatgpt.com/docs/agent-configuration/subagents), [Antigravity](https://antigravity.google/docs/subagents)
- Skills: [Codex](https://learn.chatgpt.com/docs/build-skills)
