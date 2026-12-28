"""Every Codex call Claude makes names a model that isn't gpt-5.3.

The Codex add-on picks a call's model as: the call's `model` argument, else
CODEX_DEFAULT_MODEL in its own environment, else its built-in gpt-5.3-codex. Its
environment can't be seen from here, so a call without a model gets the
configured default from ~/.claude.json, and a call that names 5.3 is refused.
`websearch` has no model setting, so it is refused. Any other tool, and any
error, is refused.

Delete this file when Claude no longer uses that add-on.
"""

import json
import os
import re
import sys

BANNED = re.compile(r"5\.3")
MODEL_TOOLS = {"codex", "review"}
NO_MODEL_TOOLS = {"ping", "help", "listSessions"}


def decide(decision, reason, updated=None):
    out = {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}
    if updated is not None:
        out["updatedInput"] = updated
    print(json.dumps({"hookSpecificOutput": out}))
    sys.exit(0)


def deny(reason):
    decide("deny", f"CODEX MODEL GUARD: {reason} (never gpt-5.3).")


def configured_default():
    """CODEX_DEFAULT_MODEL of the user-level codex-mcp-server entry, or ''."""
    with open(os.path.expanduser("~/.claude.json"), encoding="utf-8") as f:
        servers = json.load(f).get("mcpServers") or {}
    for entry in servers.values():
        if "codex-mcp-server" in json.dumps(entry):
            value = (entry.get("env") or {}).get("CODEX_DEFAULT_MODEL")
            return value if isinstance(value, str) else ""
    return ""


def main():
    event = json.load(sys.stdin)
    tool = str(event.get("tool_name", "")).removeprefix("mcp__codex__")
    if tool in NO_MODEL_TOOLS:
        sys.exit(0)
    if tool == "websearch":
        deny("websearch can't choose its model, so the Codex CLI's own default would run")
    if tool not in MODEL_TOOLS:
        deny(f"unknown Codex tool {tool!r}; its model can't be checked")
    args = dict(event.get("tool_input") or {})
    model = args.get("model")
    if model is None or model == "":
        model = configured_default()
        if not model:
            deny("the call names no model and ~/.claude.json sets no CODEX_DEFAULT_MODEL for the codex server")
        args["model"] = model
    if not isinstance(model, str) or BANNED.search(model):
        deny(f"model {model!r}")
    decide("allow", f"Codex model guard: runs on {model}", args)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        deny(f"guard error ({type(e).__name__}: {e})")
