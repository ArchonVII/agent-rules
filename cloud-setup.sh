#!/bin/bash
# The setup script for a Claude cloud environment. Paste it into the environment's
# "Setup script" box. It loads the shared rules, skills and agents, installs
# nothing else and holds no key. It always exits 0, so a failed download never
# stops a session from starting.
#
# It fetches file by file because a cloud session can be refused a repo's archive,
# even a public one (https://code.claude.com/docs/en/cloud-environments#github-proxy).
export url=${AGENT_RULES_URL:-https://raw.githubusercontent.com/ArchonVII/agent-rules/main}
tmp=$(mktemp -d)
get() { curl -fsSL --retry 3 --max-time 60 --create-dirs "$url/$1" -o "$1"; }
export -f get
if ! (set -eo pipefail
  cd "$tmp"
  get cloud-files.txt
  xargs -P 8 -I '{}' bash -c 'get "$1"' _ '{}' < cloud-files.txt
  python3 agentrules.py cloud); then
  mkdir -p ~/.claude
  echo "The owner's shared rules failed to load when this machine was built." \
    "Say so at the top of your first response." > ~/.claude/CLAUDE.md
fi
rm -rf "$tmp"
exit 0
