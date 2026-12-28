#!/usr/bin/env python3
"""Install the shared rules on this machine, and check that they still match.

  python agentrules.py install            show what would change
  python agentrules.py install --apply    change it, keeping a backup
  python agentrules.py check [REPO ...]   compare installed files with this repo
  python agentrules.py new-repo PATH      write a starter AGENTS.md there
  python agentrules.py cloud [refresh]    set up a cloud session; cloud-rules.sh runs it

`install` writes only what this repo owns. In the apps' settings files it adds or
replaces its own hook entries and leaves every other entry alone. `check` reports
what it finds and changes nothing. Its exit code is 1 when something is off.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
WINDOWS = os.name == "nt"
# Instruction files past this crowd out the work. The owner's limit; Antigravity
# stops reading a file at 24,000 (https://antigravity.google/docs/rules).
MAX_BYTES = 16_000
# Seconds. Above the 40 the guard gives its own network lookups, because a hook
# that times out lets the command through in Codex and Antigravity.
GUARD_TIMEOUT = 60
# Skills that need a program on the owner's PC.
PC_ONLY = {"decisions-api"}
CLOUD_SCRIPT = ".agents/hooks/cloud-rules.sh"
REFRESHED = (
    "The owner's shared rules changed after this machine was built. This is the current "
    "version. It replaces what you loaded from ~/.claude/CLAUDE.md.\n\n"
)
CSC = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
OURS = re.compile(r"[\\/]\.agents[\\/](hooks|bin)[\\/]")


class Stop(Exception):
    """A problem that ends the command, in words for the person running it."""


def read(path):
    with open(path, "rb") as f:
        return f.read()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def files_under(*parts):
    """Paths relative to ROOT, with forward slashes, in a stable order."""
    top = os.path.join(ROOT, *parts)
    found = []
    for folder, dirs, names in os.walk(top):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            path = os.path.relpath(os.path.join(folder, name), ROOT)
            found.append(path.replace(os.sep, "/"))
    return found


# --- what gets installed ----------------------------------------------------


def parse_agent(path):
    """(name, description, may write, instructions) from agents/<name>.md."""
    text = read(path).decode("utf-8")
    m = re.fullmatch(
        r'---\nname: (\S+)\ndescription: "([^"\\]+)"\nwrites: (yes|no)\n---\n\n(.+)', text, re.S
    )
    if not m:
        raise Stop(f"{path} is not in the shape the other agents use")
    return m[1], m[2], m[3] == "yes", m[4]


def subagent_rules():
    text = read(os.path.join(ROOT, "skills", "subagent-rules", "SKILL.md")).decode("utf-8")
    return text.split("---\n", 2)[2].strip() + "\n"


def agent_files(path):
    """One agent as the three apps want it. The rules for subagents are written
    into each, because only Claude can load a skill for an agent by itself."""
    name, description, writes, body = parse_agent(path)
    body = f"{body.rstrip()}\n\n{subagent_rules()}"

    claude = [f"name: {name}", f'description: "{description}"', "model: inherit"]
    if writes:
        claude.append("isolation: worktree")
    else:
        claude.append("disallowedTools: Edit, Write, NotebookEdit, Agent")
    antigravity = [f"name: {name}", f'description: "{description}"', "mainAgent: false"]
    if not writes:
        # A name Antigravity doesn't know can hang the agent, so keep to its list:
        # https://antigravity.google/docs/hooks
        antigravity.append("tools: [read_file, run_command, search_web, send_message]")
    if "'''" in body:
        raise Stop(f"{path} contains ''', which ends a TOML string")
    codex = (
        f"name = {json.dumps(name)}\n"
        f"description = {json.dumps(description)}\n"
        f"developer_instructions = '''\n{body}'''\n"
    )
    return {
        f".claude/agents/{name}.md": "---\n" + "\n".join(claude) + f"\n---\n\n{body}",
        f".codex/agents/{name}.toml": codex,
        f".gemini/config/agents/{name}.md": "---\n" + "\n".join(antigravity) + f"\n---\n\n{body}",
    }


def wanted():
    """{path under the home folder: bytes} for every file this repo owns."""
    out = {}
    core = read(os.path.join(ROOT, "global", "AGENTS.md"))
    for folder in (".agents", ".codex", ".gemini"):
        out[f"{folder}/AGENTS.md"] = core
    out[".claude/CLAUDE.md"] = read(os.path.join(ROOT, "global", "CLAUDE.md"))
    out[".gemini/GEMINI.md"] = read(os.path.join(ROOT, "global", "GEMINI.md"))
    for path in files_under("skills"):
        for folder in (".agents", ".claude"):  # Codex and Antigravity share the first
            out[f"{folder}/{path}"] = read(os.path.join(ROOT, path))
    for path in files_under("agents"):
        for target, text in agent_files(os.path.join(ROOT, path)).items():
            out[target] = text.encode("utf-8")
    for path in files_under("hooks"):
        out[f".agents/{path}"] = read(os.path.join(ROOT, path))
    return out


def wanted_in_cloud():
    """What a Claude cloud session gets. No guard: its machine is thrown away, and
    the guard would refuse web lookups there without the PC's private list."""
    def text(name):
        return read(os.path.join(ROOT, "global", name)).decode("utf-8")

    # One file, because the imports in CLAUDE.md name files that are only on a PC.
    claude = "\n".join(line for line in text("CLAUDE.md").splitlines() if not line.startswith("@"))
    rules = [part.strip() for part in (text("AGENTS.md"), claude, text("cloud-notes.md"))]
    out = {".claude/CLAUDE.md": ("\n\n".join(rules) + "\n").encode("utf-8")}
    for path, data in wanted().items():
        parts = path.split("/")
        if parts[0] == ".claude" and parts[1] in ("skills", "agents") and parts[2] not in PC_ONLY:
            out[path] = data
    out[CLOUD_SCRIPT] = read(os.path.join(ROOT, "cloud-rules.sh"))
    return out


# --- hook entries in each app's settings ------------------------------------


def hook_entries(home):
    """{settings file: {event: [groups]}} for Claude and Codex, and the whole
    named entry for Antigravity."""
    python = "python" if WINDOWS else "python3"
    hooks = os.path.join(home, ".agents", "hooks").replace("\\", "/")
    job = os.path.join(home, ".agents", "bin", "session-job.exe").replace("\\", "/")

    def claude(script, *args):
        return {
            "type": "command",
            "command": python,
            "args": ["-I", f"{hooks}/{script}", *args],
            "timeout": GUARD_TIMEOUT,
            "onFailure": "block",
        }

    guard = f'{python} -I "{hooks}/guard.py"'
    codex_guard = {"type": "command", "command": f"{guard} codex || exit 2", "timeout": GUARD_TIMEOUT}
    if WINDOWS:
        # Codex doesn't say which Windows shell runs this, and `||` is an error in one.
        codex_guard["commandWindows"] = f"{guard} codex"
    refusal = json.dumps({"decision": "deny", "reason": "the safety guard could not start"})
    refusal = refusal if WINDOWS else f"'{refusal}'"  # cmd.exe prints quotes, sh strips them

    entries = {
        ".claude/settings.json": {
            "PreToolUse": [
                {
                    "matcher": "Bash|PowerShell|Read|Write|Edit|MultiEdit|NotebookEdit|WebFetch|WebSearch",
                    "hooks": [claude("guard.py", "claude")],
                },
                {"matcher": "mcp__codex__.*", "hooks": [claude("codex_model.py")]},
            ]
        },
        ".codex/hooks.json": {
            "PreToolUse": [{"matcher": "^(Bash|apply_patch)$", "hooks": [codex_guard]}]
        },
        ".gemini/config/hooks.json": {
            "PreToolUse": [
                {
                    "matcher": "^(run_command|read_file|write_file|edit_file|search_web)$",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f"{guard} antigravity || echo {refusal}",
                            "timeout": GUARD_TIMEOUT,
                        }
                    ],
                }
            ]
        },
    }
    if WINDOWS:
        # Quoted only when it must be: PowerShell prints a quoted path instead of running it.
        program = f'"{job}"' if " " in job else job
        attach = {"type": "command", "command": f"{program} attach --announce", "timeout": 30}
        for path in (".claude/settings.json", ".codex/hooks.json"):
            entries[path]["SessionStart"] = [{"hooks": [attach]}]
    return entries


def is_ours(handler):
    words = [handler.get("command", ""), handler.get("commandWindows", ""), *handler.get("args", [])]
    return any(OURS.search(str(w)) for w in words)


def load_settings(path):
    if not os.path.exists(path):
        return {}
    try:
        data = json.loads(read(path).decode("utf-8-sig"))
    except ValueError as e:
        raise Stop(f"{path} is not valid JSON ({e}). Fix it first; nothing was changed.")
    if not isinstance(data, dict):
        raise Stop(f"{path} does not hold a JSON object; nothing was changed.")
    return data


def merged(path, settings, events):
    """The settings with this repo's hook entries put in place of its old ones."""
    settings = json.loads(json.dumps(settings))
    if path.startswith(".gemini/"):  # Antigravity keeps each owner's hooks under a name
        settings["agent-rules"] = events
        return settings
    hooks = settings.setdefault("hooks", {})
    for event in list(hooks):
        groups = []
        for group in hooks[event]:
            keep = [h for h in group.get("hooks", []) if not is_ours(h)]
            if keep:
                groups.append({**group, "hooks": keep})
        hooks[event] = groups
        if not groups:
            del hooks[event]
    for event, groups in events.items():
        hooks[event] = hooks.get(event, []) + groups
    return settings


def other_hooks(path, settings):
    """The hook commands in a settings file that this repo does not own."""
    if path.startswith(".gemini/"):
        return [name for name in settings if name != "agent-rules"]
    return [
        f"{event}: {' '.join([h.get('command', ''), *map(str, h.get('args', []))]).strip()}"
        for event, groups in settings.get("hooks", {}).items()
        for group in groups
        for h in group.get("hooks", [])
        if not is_ours(h)
    ]


# --- comparing and installing -----------------------------------------------


def record_path(home):
    return os.path.join(home, ".agents", "agent-rules.json")


def load_record(home):
    """{path: digest} of what the last install wrote."""
    return load_settings(record_path(home)).get("files", {})


def compare(home):
    """(changes, settings): changes is [(state, path, new bytes or None)]."""
    record, want, changes = load_record(home), wanted(), []
    for path, data in want.items():
        full = os.path.join(home, path)
        if not os.path.exists(full):
            changes.append(("missing", path, data))
        elif read(full) != data:
            state = "out of date"
            if path not in record:
                state = "not from this repo"
            elif digest(read(full)) != record[path]:
                state = "edited here"
            changes.append((state, path, data))
    for path in record:
        if path not in want and os.path.exists(os.path.join(home, path)):
            changes.append(("no longer in the repo", path, None))
    for path, events in hook_entries(home).items():
        now = load_settings(os.path.join(home, path))
        new = merged(path, now, events)
        if new != now:
            text = json.dumps(new, indent=2, ensure_ascii=False) + "\n"
            changes.append(("hook entries differ", path, text.encode("utf-8")))
    return changes


def redirected(home, paths):
    """Folders on the way to these paths that lead somewhere else, such as a
    junction into another checkout. Writing through one would change that place."""
    real_home, found = os.path.realpath(home), set()
    for path in paths:
        folder = os.path.dirname(path)
        while folder:
            real = os.path.realpath(os.path.join(home, folder))
            expected = os.path.join(real_home, *folder.split("/"))
            if os.path.normcase(real) != os.path.normcase(expected):
                found.add(f"{folder} -> {real}")
            folder = os.path.dirname(folder)
    return sorted(found)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".new"
    with open(temporary, "wb") as f:
        f.write(data)
    # realpath, so that a settings file that is itself a link stays one.
    os.replace(temporary, os.path.realpath(path))


def build_session_job(source, target):
    os.makedirs(os.path.dirname(target), exist_ok=True)
    command = [CSC, "-nologo", "-optimize", "-r:System.Management.dll", f"-out:{target}", source]
    r = subprocess.run(command, capture_output=True, text=True)
    if r.returncode:
        raise Stop(f"session-job did not build:\n{r.stdout}{r.stderr}")


def install(home, apply):
    changes = compare(home)
    job = os.path.join(home, ".agents", "bin", "session-job.exe")
    build = WINDOWS and (
        not os.path.exists(job) or any("session-job" in path for _, path, _ in changes)
    )
    for state, path, data in changes:
        print(f"{'remove' if data is None else 'write':7}{path}  ({state})")
    if build:
        print("build  .agents/bin/session-job.exe")
    if not changes and not build:
        print("Everything already matches.")
        return 0
    links = redirected(home, [path for _, path, _ in changes])
    if links:
        raise Stop(
            "These folders lead somewhere else, so installing would change files there. "
            "Replace each link with a real folder first:\n  " + "\n  ".join(links)
        )
    if not apply:
        print("\nNothing was changed. Add --apply to do this.")
        return 0

    backup = os.path.join(home, ".agents", "backups", time.strftime("%Y-%m-%d-%H%M%S"))
    saved = 0
    for _, path, _ in changes:
        full = os.path.join(home, path)
        if os.path.exists(full):
            os.makedirs(os.path.dirname(os.path.join(backup, path)), exist_ok=True)
            shutil.copy2(full, os.path.join(backup, path))
            saved += 1
    if build:
        build_session_job(os.path.join(ROOT, "hooks", "session-job", "session-job.cs"), job)
    # Settings come last, so an app never points at a guard that isn't there yet.
    for _, path, data in changes:
        full = os.path.join(home, path)
        if data is None:
            os.remove(full)
        else:
            write(full, data)
    record = {"files": {path: digest(data) for path, data in wanted().items()}}
    write(record_path(home), (json.dumps(record, indent=2) + "\n").encode("utf-8"))
    print(f"\nInstalled. {saved} replaced files are saved in {backup}" if saved else "\nInstalled.")
    print("Open Codex's /hooks list and trust the new entries, or they won't run.")
    return 0


def too_big(path):
    size = len(read(path))
    return f"{path} is {size:,} bytes, over the {MAX_BYTES:,} limit" if size > MAX_BYTES else None


def check(home, repos):
    problems = [f"{path}: {state}" for state, path, _ in compare(home)]
    if WINDOWS and not os.path.exists(os.path.join(home, ".agents", "bin", "session-job.exe")):
        problems.append(".agents/bin/session-job.exe: missing")
    instructions = [
        os.path.join(home, path)
        for path in (
            ".agents/AGENTS.md",
            ".agents/machine-notes.md",
            ".claude/CLAUDE.md",
            ".codex/AGENTS.md",
            ".gemini/AGENTS.md",
            ".gemini/GEMINI.md",
        )
    ]
    for repo in repos:
        if not os.path.isdir(repo):
            raise Stop(f"{repo} is not a folder")
        instructions += [os.path.join(repo, name) for name in ("AGENTS.md", "CLAUDE.md")]
    problems += filter(None, (too_big(p) for p in instructions if os.path.exists(p)))

    def exists(path):
        return os.path.exists(os.path.join(home, path))

    if exists(".codex/AGENTS.override.md"):
        problems.append(".codex/AGENTS.override.md hides the shared rules from Codex")
    if not exists(".claude/pii-identifiers.txt"):
        problems.append(".claude/pii-identifiers.txt is missing, so the guard refuses all web lookups")
    if not exists(".agents/machine-notes.md"):
        problems.append(".agents/machine-notes.md is missing; templates/machine-notes.md shows what goes in it")

    notes = []
    want = wanted()
    for folder in (
        ".agents/skills",
        ".claude/skills",
        ".gemini/config/skills",
        ".claude/agents",
        ".codex/agents",
        ".gemini/config/agents",
    ):
        if exists(folder):
            for name in sorted(os.listdir(os.path.join(home, folder))):
                mine = any(p == f"{folder}/{name}" or p.startswith(f"{folder}/{name}/") for p in want)
                if folder == ".gemini/config/skills" and f".agents/skills/{name}/SKILL.md" in want:
                    problems.append(f"{folder}/{name} hides the shared skill from Antigravity")
                elif not mine:
                    notes.append(f"{folder}/{name}")
    for path in hook_entries(home):
        notes += [f"{path}  {hook}" for hook in other_hooks(path, load_settings(os.path.join(home, path)))]

    print("\n".join(problems) if problems else "Everything matches.")
    if notes:
        print("\nAlso installed, not from this repo:\n  " + "\n  ".join(notes))
    return 1 if problems else 0


def new_repo(path):
    target = os.path.join(path, "AGENTS.md")
    if not os.path.isdir(path):
        raise Stop(f"{path} is not a folder")
    if os.path.exists(target):
        raise Stop(f"{target} already exists; nothing was changed")
    text = read(os.path.join(ROOT, "templates", "AGENTS.md")).decode("utf-8")
    write(target, text.replace("<repo>", os.path.basename(os.path.abspath(path))).encode("utf-8"))
    print(f"Wrote {target}. Fill in what only this repo knows, and delete the rest.")
    return 0


def cloud(home, refresh):
    if WINDOWS:
        raise Stop("This is for a cloud session. On the PC, use install.")
    files = wanted_in_cloud()
    settings = os.path.join(home, ".claude", "settings.json")
    hook = {
        "type": "command",
        "command": f'bash "{home}/{CLOUD_SCRIPT}" refresh',
        "timeout": 30,  # seconds; the session waits for it, and starts without it after that
    }
    events = {"SessionStart": [{"matcher": "startup|resume", "hooks": [hook]}]}
    new = merged(".claude/settings.json", load_settings(settings), events)
    files[".claude/settings.json"] = (json.dumps(new, indent=2) + "\n").encode("utf-8")

    changed = []
    for path, data in files.items():
        full = os.path.join(home, path)
        if not os.path.exists(full) or read(full) != data:
            write(full, data)
            changed.append(path)
    if not refresh:
        print(f"Wrote {len(changed)} files under {home}")
    elif changed:
        # Claude may have read the old files before this hook ran.
        out = {"hookEventName": "SessionStart", "reloadSkills": True}
        if ".claude/CLAUDE.md" in changed:
            out["additionalContext"] = REFRESHED + files[".claude/CLAUDE.md"].decode("utf-8")
        print(json.dumps({"hookSpecificOutput": out}))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--home", default=os.path.expanduser("~"), help="home folder to work on")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install").add_argument("--apply", action="store_true")
    commands.add_parser("check").add_argument("repos", nargs="*", metavar="REPO")
    commands.add_parser("new-repo").add_argument("path", metavar="PATH")
    commands.add_parser("cloud").add_argument("refresh", nargs="?", choices=["refresh"])
    args = parser.parse_args(argv)
    home = os.path.abspath(args.home)
    try:
        if args.command == "install":
            return install(home, args.apply)
        if args.command == "check":
            return check(home, args.repos)
        if args.command == "cloud":
            return cloud(home, args.refresh)
        return new_repo(args.path)
    except Stop as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
