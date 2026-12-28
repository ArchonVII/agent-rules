# First version

**Goal:** replace the owner's two private rules and skills repos with this one, and use it to start new repos.

**Approved:** every line of `global/`, `skills/` and `agents/`, and which hooks stay, on 27 December 2026. The switch on the PC on 28 December 2026. The repo is "private until scrubbed".

**Works now:** the PC runs on this repo. The command lines of Claude, Codex and Antigravity load the rules, and the guard refuses what it should in each. The machine notes are written. An undo script is in `~/.agents/backups/before-agent-rules-2026-12-28` on the PC.

**Next, each with the owner's yes:**

1. Make this repo public, so that cloud sessions can download it.
2. Put `cloud-setup.sh` in the owner's cloud environments and check a new session.
3. Turn off publishing in the two old repos, then archive them and the old public copy. Two things on the PC still depend on them: one old hook for doubled backslashes runs from the old skills checkout, and the undo script needs the old generated copies.

**Learned on the PC:**

- Claude 2.1.352 passed doubled backslashes on intact in the one case tested, so the old hook that blocks them can probably go.
- In Codex's desktop app the session program attaches to a process all its sessions share. Leftover programs close with the app, not with each session.
- Codex asks the owner to trust a hook entry again after any change to it.

**Not tested:** the desktop windows of the three apps, and `cloud-setup.sh` in a real cloud environment.

**Later:** the Unreal and web additions for new repos, and the weekly cleanup sweep.
