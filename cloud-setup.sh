#!/bin/bash
# The setup script for a Claude cloud environment. Paste it into the environment's
# "Setup script" box. It runs this repo's cloud-rules.sh, which loads the shared
# rules, skills and agents. It holds no key, and it always exits 0, so a failed
# download never stops a session from starting.
export AGENT_RULES_URL=${AGENT_RULES_URL:-https://raw.githubusercontent.com/ArchonVII/agent-rules/main}
script=$(mktemp)
if ! { curl -fsSL --retry 3 --max-time 60 "$AGENT_RULES_URL/cloud-rules.sh" -o "$script" &&
  bash "$script"; }; then
  mkdir -p ~/.claude
  echo "The owner's shared rules failed to load when this machine was built." \
    "Say so at the top of your first response." > ~/.claude/CLAUDE.md
fi
rm -f "$script"
exit 0
