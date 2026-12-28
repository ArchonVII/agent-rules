# First version

**Goal:** replace the owner's two private rules and skills repos with this one, and use it to start new repos.

**Approved:** every line of `global/`, `skills/` and `agents/`, and which hooks stay, on 27 December 2026. The repo is "private until scrubbed". Nothing is installed on or removed from the PC without the owner's yes.

**Works now:** `install`, `check` and `new-repo`, tested against made-up home folders. Nothing has been loaded in Claude, Codex or Antigravity.

**Next, once the owner says yes to the PC:**

1. On the PC, run `python agentrules.py install` and read the list. Folders such as `~/.claude/skills` may lead into an old checkout; replace the link with a real folder.
2. Write `~/.agents/machine-notes.md` from the old machine notes.
3. Take the old hook entries out of the apps' settings before updating the old skills checkout, because its hooks run straight from there. Then remove the old skills and agents that `check` lists.
4. Run `install --apply`, trust the hooks in Codex, and run `check`.
5. Try a normal task in each app, and one refused command in each.

**Still to test on the PC:**

- Does Claude's command tool still halve doubled backslashes on Windows? If so, carry over the old hook that blocks them. If not, drop it.
- Does the session program attach to the right process in the Claude desktop app? It must never attach to the whole app.
- Do hooks run in the Codex and Antigravity desktop apps, and with the tool names their pages list?

**Later:** the Unreal and web additions for new repos, publishing the skills cloud sessions download, the weekly cleanup sweep, then making this repo public with a clean history and archiving the old two.

**Waiting on the owner:** a review of this version, and a yes to install it on the PC.
