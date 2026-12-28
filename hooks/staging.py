"""Files are staged by name, so a commit never picks up someone else's work."""

import re

from branches import program, segments

EVERYTHING = {"--all", ".", "./", ":/", "*"}
TAKES_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
UPDATE = re.compile(r"--update|-[a-zA-Z]*u[a-zA-Z]*")
# Only flags without a value may come before the `a`: `-ma` is the message "a".
COMMIT_ALL = re.compile(r"--all|-[einopqsvz]*a[a-zA-Z]*")


def stages_everything(sub, rest):
    """The word that makes this `git add` or `git commit` take every change, or None."""
    if sub == "commit":
        return next((w for w in rest if COMMIT_ALL.fullmatch(w)), None)
    if sub != "add":
        return None
    for word in rest:
        if word in EVERYTHING or re.match(r"-[a-zA-Z]*A", word):
            return word
    named = any(not w.startswith("-") or w.startswith("--pathspec-from-file") for w in rest)
    return None if named else next((w for w in rest if UPDATE.fullmatch(w)), None)


def verdict(command, powershell=False):
    """None to allow, or ("deny", reason)."""
    for words in segments(command, powershell):
        if not isinstance(words, list) or program(words[0]) != "git":
            continue
        i = 1
        while i < len(words) and words[i].startswith("-"):
            i += 2 if words[i] in TAKES_VALUE else 1
        if i == len(words):
            continue
        word = stages_everything(words[i], words[i + 1 :])
        if word:
            return "deny", (
                f"`git {words[i]} {word}` stages everything, including work that isn't yours. "
                "Stage your own files by name."
            )
    return None
