"""The safety guard that Claude, Codex and Antigravity run before a tool call.

Usage: guard.py claude|codex|antigravity, with the app's hook payload on stdin.

Each app has its own payload and its own way to say no. This file turns the
payload into one of four kinds of check, and the answer back into what the app
expects. The rules are in the other modules and know nothing about the apps.

A fault here must refuse the call. Every app lets a call through when its hook
fails in an unexpected way, so the modules are imported inside the try block.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python -I leaves it out


def checks(app, payload):
    """The (kind, text) pairs to check: command, outbound, written or read."""
    if app == "antigravity":
        call = payload["toolCall"]
        name, args = call["name"], call.get("args") or {}
        fields = {
            "run_command": ("command", "CommandLine"),
            "read_file": ("read", "Path"),
            "write_file": ("written", "Content"),
            "edit_file": ("written", "Replacement"),
            "search_web": ("outbound", "query"),
        }
    else:
        name, args = payload["tool_name"], payload.get("tool_input") or {}
        fields = {
            "Bash": ("command", "command"),
            "PowerShell": ("command", "command"),
            "Read": ("read", "file_path"),
            "Write": ("written", "content"),
            "Edit": ("written", "new_string"),
            "MultiEdit": ("written", "edits"),
            "NotebookEdit": ("written", "new_source"),
            "WebFetch": ("outbound", "url", "prompt"),
            "WebSearch": ("outbound", "query"),
        }
        if name == "apply_patch":
            added = [l[1:] for l in args["command"].splitlines() if l.startswith("+")]
            return [("written", "\n".join(added))]
    kind, *keys = fields.get(name, (None,))
    found = []
    for key in keys:
        value = args.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            if kind != "written":
                raise TypeError(f"{name}.{key} is not text")
            value = json.dumps(value, ensure_ascii=False)
        found.append((kind, value))
    return found


def decide(app, payload):
    """None to allow, or ("deny" | "ask", reason)."""
    import branches
    import credentials
    import destructive
    import personal_data
    import staging

    # Only Claude names the shell. The others run PowerShell on Windows.
    powershell = payload.get("tool_name") == "PowerShell" or (
        app != "claude" and os.name == "nt"
    )
    cwd = payload.get("cwd") or os.getcwd()
    for kind, text in checks(app, payload):
        if kind == "command":
            answer = (
                destructive.verdict(text)
                or credentials.command_verdict(text, powershell)
                or staging.verdict(text, powershell)
                or personal_data.verdict(text)
                or branches.verdict(text, cwd, powershell)
            )
        elif kind == "read":
            answer = credentials.file_verdict(text)
        else:
            answer = personal_data.verdict(text, always_outbound=kind == "outbound")
        if answer:
            return answer
    return None


def reply(app, answer):
    """Tell the app, and return the exit code it expects."""
    if answer is None:
        if app == "antigravity":
            print("{}", flush=True)
        return 0
    decision, reason = answer
    if app == "antigravity":
        decision = "force_ask" if decision == "ask" else "deny"
        print(json.dumps({"decision": decision, "reason": reason}), flush=True)
        return 0
    if decision == "ask" and app == "claude":
        output = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": reason,
        }
        print(json.dumps({"hookSpecificOutput": output}), flush=True)
        return 0
    if decision == "ask":  # Codex runs the command when a hook answers "ask"
        reason += "\nThis app can't put that to the owner. Ask them to run the command."
    sys.stderr.buffer.write(f"BLOCKED: {reason}\n".encode("utf-8", "replace"))
    sys.stderr.buffer.flush()
    return 2


def main():
    app = sys.argv[1] if len(sys.argv) == 2 else ""
    try:
        if app not in ("claude", "codex", "antigravity"):
            raise ValueError("name the app: claude, codex or antigravity")
        answer = decide(app, json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except BaseException as e:
        answer = "deny", f"the safety guard failed ({type(e).__name__}: {e}), so nothing was run."
    try:
        code = reply(app, answer)
    except BaseException:
        code = 2
    # A failed flush at interpreter shutdown would change the exit code.
    os._exit(code)


if __name__ == "__main__":
    main()
