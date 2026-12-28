"""`git add` names its files, so a commit never picks up someone else's work."""

import re

from branches import program, segments

EVERYTHING = {"--all", ".", "./", ":/", "*"}
TAKES_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}


def verdict(command, powershell=False):
    """None to allow, or ("deny", reason)."""
    for words in segments(command, powershell):
        if not isinstance(words, list) or program(words[0]) != "git":
            continue
        i = 1
        while i < len(words) and words[i].startswith("-"):
            i += 2 if words[i] in TAKES_VALUE else 1
        if words[i : i + 1] != ["add"]:
            continue
        for word in words[i + 1 :]:
            if word in EVERYTHING or re.match(r"-[a-zA-Z]*A", word):
                return "deny", (
                    f"`git add {word}` stages everything, including work that isn't yours. "
                    "Stage your own files by name."
                )
    return None
