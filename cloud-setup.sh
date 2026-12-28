#!/bin/bash
# The setup script for a Claude cloud environment. Paste it into the environment's
# "Setup script" box. It loads the shared rules, skills and agents, installs
# nothing else and holds no key. It always exits 0, so a failed download never
# stops a session from starting.
url=${AGENT_RULES_URL:-https://codeload.github.com/ArchonVII/agent-rules/tar.gz/refs/heads/main}
tmp=$(mktemp -d)
if ! { curl -fsSL --retry 3 --max-time 60 "$url" -o "$tmp/repo.tar.gz" &&
  mkdir "$tmp/repo" &&
  tar -xzf "$tmp/repo.tar.gz" -C "$tmp/repo" --strip-components=1 &&
  python3 "$tmp/repo/agentrules.py" cloud; }; then
  mkdir -p ~/.claude
  echo "The owner's shared rules failed to load when this machine was built." \
    "Say so at the top of your first response." > ~/.claude/CLAUDE.md
fi
rm -rf "$tmp"
exit 0
