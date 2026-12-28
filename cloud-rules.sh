#!/bin/bash
# Loads this repo's rules, skills and agents into a Claude cloud session.
#   cloud-rules.sh            when the machine is built; cloud-setup.sh runs it
#   cloud-rules.sh refresh    at every session start, as a hook, because Claude reuses
#                             a built machine for about two days
#                             (https://code.claude.com/docs/en/cloud-environments#environment-caching)
#
# It fetches file by file because a cloud session can be refused a repo's archive,
# even a public one (https://code.claude.com/docs/en/cloud-environments#github-proxy).
export url=${AGENT_RULES_URL:-https://raw.githubusercontent.com/ArchonVII/agent-rules/main}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# Seconds. A session waits for this, so give up early. If the hook's own limit cuts it
# off, the saved copy is untouched, because nothing is written until all files arrived.
get() { curl -fsSL --retry 1 --connect-timeout 5 --max-time 10 --create-dirs "$url/$1" -o "$1"; }
export -f get
if cd "$tmp" && get cloud-files.txt &&
  xargs -P 8 -I '{}' bash -c 'get "$1"' _ '{}' < cloud-files.txt; then
  python3 agentrules.py cloud "$@" && exit 0
fi
[ "$1" = refresh ] || exit 1
echo "The owner's shared rules could not be refreshed, so this session has the copy saved when its machine was built. Say so once if the task is about those rules."
