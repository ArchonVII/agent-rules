# First version

**Goal:** replace the owner's two private rules and skills repos with this one, and use it to start new repos.

**Approved:** every line of `global/`, `skills/` and `agents/`, and which hooks stay, on 27 December 2026. The switch on the PC on 28 December 2026. The repo was scrubbed, then made public on 28 December 2026.

**Works now:** the PC runs on this repo. The command lines of Claude, Codex and Antigravity load the rules, and the guard refuses what it should in each.

**Cloud:** a real Claude cloud session loaded the rules, skills and agents through `cloud-setup.sh` on 28 December 2026. The two old repos no longer publish.

**Next, each with the owner's yes:**

1. Install the latest version on the PC.
2. Archive the two old repos. First check what on the PC still depends on them.

**Learned on the PC:**

- Claude 2.1.352 passed doubled backslashes on intact in the one case tested, so the old hook that blocks them can probably go.
- In Codex's desktop app the session program attaches to a process all its sessions share. Leftover programs close with the app, not with each session.
- Codex asks the owner to trust a hook entry again after any change to it.

**Not tested:** the desktop windows of the three apps.

**Later:** the Unreal and web additions for new repos, and the weekly cleanup sweep.
