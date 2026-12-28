# Agent rules

One set of rules, skills, agents and safety hooks for Claude, Codex and Antigravity. The apps load installed copies of these files. This repo is the only place to change them.

| Folder | What it holds | Installed in |
|---|---|---|
| `global/` | The shared rules, and the short extra file Claude and Antigravity each need. `cloud-notes.md` is for cloud sessions and never installed on a PC | `~/.agents`, `~/.claude`, `~/.codex`, `~/.gemini` |
| `skills/` | Instructions an agent loads when the task calls for them | `~/.agents/skills` for Codex and Antigravity, `~/.claude/skills` for Claude |
| `agents/` | Three helper agents, written once and turned into each app's format | each app's agents folder |
| `hooks/` | A guard that refuses harmful commands, and a program that ends a session's leftover processes on Windows | `~/.agents/hooks` |
| `templates/` | A starter AGENTS.md for a new repo, and what goes in the private machine notes | nowhere |

## Use it

It needs Python 3.9 or later and nothing else.

```
python agentrules.py install            show what would change
python agentrules.py install --apply    change it, keeping a backup in ~/.agents/backups
python agentrules.py check [REPO ...]   compare the installed files with this repo
python agentrules.py new-repo PATH      write a starter AGENTS.md there
```

`install` leaves every hook, skill and agent it did not write alone, and `check` lists them. After installing, open `/hooks` in Codex and trust the new entries, or Codex skips them.

Two files stay private and are never committed: `~/.agents/machine-notes.md` and `~/.claude/pii-identifiers.txt`, one regular expression per line for each address the guard must keep on the machine. Without the second one the guard refuses every web search.

The `playwright-cli` skill comes from its maker: run `playwright-cli install --skills`.

## Cloud sessions

A Claude cloud session has none of the PC's files. Paste `cloud-setup.sh` into the cloud environment's setup script, once. Each new machine then downloads the files named in `cloud-files.txt` from this repo's `main` and gets the rules with `cloud-notes.md`, the skills that don't need the PC, and the three agents. It doesn't get the guard.

Claude reuses a built machine for about two days, so a small hook downloads the files again whenever a session starts and gives Claude the new rules if they changed. If that fails, the session keeps the saved copy and is told so. A skill deleted from this repo stays until the machine is rebuilt.

The download needs no login, so it works only while this repo is public.

## What the guard does

It runs before a tool call and refuses:

- deleting a drive, the home folder or the current folder
- force-pushing or deleting the main branch, and deleting any branch whose work has not been merged (when that is the whole command, Claude and Antigravity ask you instead)
- staging every change at once (`git add .`, `git add -u`, `git commit -a`)
- dropping or emptying database tables, and a few commands that wipe disks
- reading key and credential files, including `.env` (the example copies are fine)
- sending a listed personal address off the machine

Forcing the removal of a Git worktree asks the owner in Claude and Antigravity. Codex can't ask from a hook, so there it is refused.

It reads the text of a command and is not a sandbox. A force push that names no branch (`git push --force` alone) is not refused, because the text doesn't say which branch it hits. Codex web searches don't go through hooks, so nothing checks those. If the guard fails, the call is refused, with one gap: on Windows, Codex runs the command if Python itself can't start.

## Credits

Some ideas in `design-review`, `write-tests` and the investigator agent came from [Matt Pocock's skills](https://github.com/mattpocock/skills), and the data and state check in `design-review` from [Lauren Tan's pstack](https://github.com/cursor/plugins/tree/main/harness/pstack/claude-code). Both are under the MIT license. The wording here is this repo's own.
