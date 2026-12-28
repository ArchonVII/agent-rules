"""A branch is deleted only after its work has landed.

A branch, local or on a remote, may be deleted only when its tip is already on
the remote's default branch, or is (or is behind) the head of a merged pull
request. A branch whose work never landed can still be abandoned: when its
plain deletion is the whole command, the owner is asked. Anything else, including
"could not tell", is refused.

Why the state is checked before the command runs: a session once ran a merge
piped into `tail`, then `;` and the cleanup. The merge failed, the pipe hid its
exit status, and deleting the remote branch closed the open pull request. A
merge chained in front of a deletion has not run yet, so the chain is refused.

Also refused: `git push --prune`/`--mirror`, `gh pr close --delete-branch` and
`gh api` DELETE on a branch ref, none of which can be verified here.

`git worktree remove --force` discards uncommitted and untracked work, so the
owner is asked. It is asked about only as the whole command, on a full path,
where git lists changes; where git lists none, the plain form works, so the
forced one is refused with that advice.

How commands are read: only a plain top-level git or gh command is parsed, after
`cd`/`Set-Location`/`pushd`/`popd` with literal paths, with `git -C` and literal
branch names. Anything else that looks like a branch deletion is refused, not
followed: inside `( )` or `$( )`, or run by another program (`xargs`, `env`,
`bash -c`, `pwsh -Command`, `eval`, ...). Following nested shells opened new
holes each time it was tried.

This is not a sandbox. It does not see shell functions, aliases, scripts run
from a file, a program named by a variable, or `-c remote.*.push`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time

STEP_TIMEOUT = 20  # seconds for one git/gh call; ls-remote and gh reach the network
# All calls together. Long enough for two network lookups per branch, and under
# the hook timeout agentrules.py sets, because Antigravity lets a command through
# when its hook times out.
TOTAL_BUDGET = 40
SHA_LEN = 10
SHELL_CD = {"cd", "set-location", "sl", "chdir", "pushd", "push-location"}
POPD = {"popd", "pop-location"}
SAME_SHELL = {
    "eval",
    "iex",
    "invoke-expression",
    "source",
    ".",
}  # run text in this shell
# Programs that only print or search text: a deletion-shaped argument is data.
TEXT_ONLY = {
    "echo",
    "printf",
    "write-output",
    "write-host",
    "grep",
    "egrep",
    "fgrep",
    "rg",
    "findstr",
    "select-string",
    "sls",
}
REDIRECT = re.compile(r"^[0-9*]?(>>?|<|&>)")
CD_WORD = re.compile(
    r"\b(cd|set-location|sl|chdir|pushd|popd|push-location|pop-location)\b", re.I
)
# A git or gh command that could delete a branch, anywhere in a piece of text.
# Used only where the guard does not parse (see "How it reads commands"); a
# match refuses, so it errs toward matching.
DELETION_SHAPE = re.compile(
    r"\bgit(\.exe)?\b[^;&|\n]*?\b("
    r"branch\b[^;&|\n]*\s(-[a-z]*d\b|--delete\b)"
    r"|push\b[^;&|\n]*(\s(-[a-z0-9]*d\b|--delete\b|--prune\b|--mirror\b)|\s\+?:)"
    r"|update-ref\b[^;&|\n]*\s(-d|--delete)\b"
    r"|worktree\s+remove\b[^;&|\n]*\s(-[a-z]*f\b|--force\b))"
    r"|\bgh(\.exe)?\b[^;&|\n]*\b(pr\s+close\b[^;&|\n]*\s(-d\b|--delete-branch\b)"
    r"|api\b[^;&|\n]*\bDELETE\b)",
    re.I,
)
PLAIN = "run it as its own plain command (`git branch -D <name>`, `git push origin --delete <name>`, `git worktree remove --force <full path>`) so it can be checked"

# Codex and Antigravity don't say which folder one command runs in, so a missing
# branch can mean the wrong repository was looked at.
ELSEWHERE = "if it is already gone there is nothing to do, and if it is in another folder use `git -C <full path>`"

HEREDOC = re.compile(
    r"<<-?\s*(?P<quote>['\"]?)(?P<end>\w+)(?P=quote)(?P<rest>[^\n]*)\n"
    r"(?P<body>.*?)\n\s*(?P=end)[ \t]*(?=\n|$)",
    re.S,
)
HERE_STRING = re.compile(r"@(?P<quote>['\"])\r?\n(?P<body>.*?)\n(?P=quote)@", re.S)
SUBSTITUTION = re.compile(r"(?<!\\)(\$\([^)]*|`[^`]*)")

OPEN, CLOSE = object(), object()


class Unresolved:
    """A repository location the guard cannot work out, with the reason."""

    def __init__(self, reason):
        self.reason = reason


class Unknown(Exception):
    """A lookup could not complete; the deletion is refused."""


def segments(command: str, powershell: bool = False) -> list:
    """Split a shell command into simple commands (lists of words) and markers.

    Quote-aware: separators inside quotes do not split, and quotes are removed
    from words. Bash escapes with a backslash (inside double quotes only before
    a double quote, backslash, `$` or backtick); PowerShell escapes with a
    backtick and keeps backslashes, so Windows paths survive. An escaped
    newline continues the line. Redirections (`2>&1`, `> file`) are dropped.
    `(` and `)` yield OPEN/CLOSE; a parenthesis after the start of a command
    is a substitution, so that command gets a `$()` word. PowerShell's `{` and
    `}` (script blocks) separate commands; in Bash they stay in the word.
    Heredoc and here-string bodies are dropped first: they are data, such as
    commit messages, not commands.
    """
    escape = "`" if powershell else "\\"
    separators = ";\n{}" if powershell else ";\n"
    command = HEREDOC.sub(r"\g<rest>", command)
    command = HERE_STRING.sub("''", command)

    out: list = []
    words: list[str] = []
    word: list[str] = []
    in_word = False
    quote = ""
    i = 0
    n = len(command)

    def end_word() -> None:
        nonlocal word, in_word
        if in_word:
            words.append("".join(word))
        word, in_word = [], False

    def end_segment() -> None:
        nonlocal words
        end_word()
        kept, skip = [], False
        for w in words:
            if skip:
                skip = False
            elif REDIRECT.match(w):
                skip = REDIRECT.sub("", w) in ("", "&")  # the target is the next word
            else:
                kept.append(w)
        if kept:
            out.append(kept)
        words = []

    while i < n:
        c = command[i]
        nxt = command[i + 1] if i + 1 < n else ""
        if quote:
            if c == quote:
                quote = ""
            elif (
                c == escape and quote == '"' and nxt and (powershell or nxt in '"\\$`')
            ):
                i += 1
                word.append(nxt)
            else:
                word.append(c)
            i += 1
            continue
        if c in "'\"":
            quote, in_word = c, True
        elif c == escape and nxt in ("\n", "\r"):
            i += 3 if command[i + 1 : i + 3] == "\r\n" else 2  # line continuation
            continue
        elif c == escape and nxt:
            i += 1
            word.append(nxt)
            in_word = True
        elif c in separators or c == "|":
            end_segment()
            if c == "|" and nxt == "|":
                i += 1
        elif c == "(":
            if words or in_word:
                word.append("$()")  # an argument computed by the parenthesised command
                in_word = True
            end_segment()
            out.append(OPEN)
        elif c == ")":
            end_segment()
            out.append(CLOSE)
        elif c == "&":
            prev = command[i - 1] if i else ""
            if (prev and prev in "<>") or nxt == ">":
                word.append(c)
                in_word = True
            else:
                end_segment()
                if nxt == "&":
                    i += 1
        elif c in " \t\r":
            end_word()
        else:
            word.append(c)
            in_word = True
        i += 1
    end_segment()
    return out


def computed(word: str, powershell: bool = False) -> bool:
    """Whether the shell computes this word: a substitution, variable or expansion."""
    return bool(re.search(r"[$`*?\[]" if powershell else r"[$`*?\[{]", word))


def to_path(base, arg: str) -> str:
    if computed(arg):
        raise Unknown(f"'{arg}' is built from a substitution")
    arg = os.path.expanduser(arg)
    m = re.match(r"^/([a-zA-Z])(/.*)?$", arg)
    if os.name == "nt" and m:
        arg = f"{m.group(1).upper()}:{m.group(2) or '/'}"
    if not os.path.isabs(arg):
        if not isinstance(base, str):
            raise Unknown(base.reason if base else "the working directory is not known")
        arg = os.path.join(base, arg)
    return os.path.normpath(arg)


def program(word: str) -> str:
    name = os.path.basename(word.replace("\\", "/")).lower()
    return name[:-4] if name.endswith(".exe") else name


def move(here, args):
    """Where `cd`/`Set-Location`/`pushd` with these arguments leaves the shell."""
    if "-" in args:
        return Unresolved("`cd -` returns to a directory the guard does not track")
    rest = [a for a in args if not a.startswith("-")]
    if not rest:
        return os.path.expanduser("~")
    try:
        return to_path(here, rest[0])
    except Unknown as e:
        return Unresolved(f"the directory changed to is not known: {e}")


def find_deletions(command: str, cwd, powershell: bool = False):
    """Yield ("local"|"remote", repo, remote, branch), ("worktree", args) and
    ("refuse", reason).

    A directory change earlier in the same command moves the repository the
    later commands act on, so top-level `cd`, `Set-Location`, `pushd` and
    `popd` are followed. Commands inside `( )` run in a subshell: they are not
    parsed and never move the tracked directory.
    """
    # The shell runs the substitutions in a heredoc whose end word is not quoted
    # and in a double-quoted here-string. In Bash that includes backticks around a
    # command in a commit message.
    if powershell:
        texts = [m["body"].replace("`", "") for m in HERE_STRING.finditer(command) if m["quote"] == '"']
        advice = "use `@'` and `'@`"
    else:
        texts = [m["body"] for m in HEREDOC.finditer(command) if not m["quote"]]
        advice = "quote the end word (`<<'EOF'`)"
    for text in texts:
        if any(DELETION_SHAPE.search(m[0]) for m in SUBSTITUTION.finditer(text)):
            yield ("refuse", f"a branch deletion in quoted text that the shell would run: {advice} if it is only text")
    here = cwd
    pushed: list = []
    depth = 0
    for item in segments(command, powershell):
        if item is OPEN:
            depth += 1
            continue
        if item is CLOSE:
            depth = max(0, depth - 1)
            continue
        text = " ".join(item)
        shaped = bool(DELETION_SHAPE.search(text))
        if depth:
            if shaped:
                yield ("refuse", f"a branch deletion inside `( )` or `$( )`: {PLAIN}")
            continue
        if shaped and any("$(" in w or (not powershell and "`" in w) for w in item):
            yield (
                "refuse",
                f"a branch deletion inside a command substitution: {PLAIN}",
            )
            continue
        words, repo = item, here
        while words and re.match(r"^[A-Za-z_]\w*=", words[0]):
            if re.match(r"^GIT_(DIR|WORK_TREE)=", words[0], re.I):
                repo = Unresolved(
                    f"{words[0].split('=')[0]} is not followed by this guard"
                )
            words = words[1:]
        if not words:
            continue
        prog, args = program(words[0]), words[1:]
        if prog in SHELL_CD:
            if prog in ("pushd", "push-location"):
                pushed.append(here)
            here = move(here, args)
        elif prog in POPD:
            here = (
                pushed.pop() if pushed else Unresolved("popd's directory is not known")
            )
        elif prog == "gh":
            yield from gh_deletions(args)
        elif prog == "git":
            yield from git_deletions(repo, args, powershell)
        else:
            if prog in SAME_SHELL and CD_WORD.search(text):
                here = Unresolved(
                    f"a directory change inside `{words[0]}` is not followed"
                )
            if shaped and prog not in TEXT_ONLY:
                yield (
                    "refuse",
                    f"`{words[0]}` runs a branch deletion this guard does not follow: {PLAIN}",
                )


def git_deletions(repo, args, powershell=False):
    i = 0
    while i < len(args) and args[i].startswith("-"):
        opt = args[i]
        if opt == "-C" and i + 1 < len(args):
            try:
                repo = to_path(repo, args[i + 1])
            except Unknown as e:
                repo = Unresolved(f"git -C {args[i + 1]}: {e}")
            i += 2
            continue
        if opt in ("-c", "--namespace", "--config-env") and i + 1 < len(args):
            i += 2
            continue
        if opt.startswith(("--git-dir", "--work-tree")):
            repo = Unresolved(f"git {opt.split('=')[0]} is not followed by this guard")
            i += 1 if "=" in opt else 2
            continue
        i += 1
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1 :]
    if sub == "worktree" and rest[:1] == ["remove"]:
        if any(a == "--force" or re.match(r"^-[a-z]*f", a) for a in rest[1:]):
            yield ("worktree", rest[1:])
        return
    if sub == "branch":
        targets = branch_targets(rest)
    elif sub == "push":
        targets = yield from push_targets(rest)
    elif sub == "update-ref" and ("-d" in rest or "--delete" in rest):
        ref = next((a for a in rest if a.startswith("refs/heads/")), "")
        targets = (
            [("local", None, ref[len("refs/heads/") :])]
            if ref.startswith("refs/heads/")
            else []
        )
    else:
        return
    for kind, remote, name in targets:
        if computed(name, powershell) or (remote and computed(remote, powershell)):
            yield (
                "refuse",
                f"`{name}` in `git {sub}` is computed by the shell; name the branch literally",
            )
        else:
            yield (kind, repo, remote, name)


def branch_targets(rest):
    opts = [a for a in rest if a.startswith("-") and a != "--"]
    names = [a for a in rest if not a.startswith("-")]
    deleting = any(
        a == "--delete" or (not a.startswith("--") and re.search(r"[dD]", a))
        for a in opts
    )
    remote_tracking = any(
        a in ("-r", "--remotes") or re.match(r"^-[a-zA-Z]*r", a) for a in opts
    )
    if not deleting or remote_tracking:
        return []
    return [("local", None, n) for n in names]


def push_targets(rest):
    """A generator that yields refusals and returns the deletion targets."""
    delete_flag = False
    positional = []
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--delete" or re.match(r"^-[a-zA-Z0-9]*d[a-zA-Z0-9]*$", a):
            delete_flag = True
        elif a in ("--prune", "--mirror"):
            yield (
                "refuse",
                f"git push {a} deletes every remote branch missing locally; push named branches instead",
            )
        elif a in ("-o", "--push-option", "--repo"):
            i += 1
        elif not a.startswith("-"):
            positional.append(a)
        i += 1
    if not positional:
        return []
    remote, targets = positional[0], []
    for spec in positional[1:]:
        spec = spec.lstrip("+")
        if delete_flag:
            dst = spec
        elif spec.startswith(":"):
            dst = spec[1:]
        else:
            continue  # an ordinary push: a source before the colon, even a computed one
        if dst.startswith("refs/tags/"):
            continue
        if dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/") :]
        if dst:
            targets.append(("remote", remote, dst))
    return targets


def gh_deletions(args):
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in ("-R", "--repo") else args[1:]
    if args[:2] == ["pr", "close"] and any(
        a in ("-d", "--delete-branch") for a in args
    ):
        yield (
            "refuse",
            "gh pr close --delete-branch deletes a branch whose work never landed. "
            "Close without deleting, and ask the owner before abandoning work",
        )
    if args[:1] == ["api"]:
        joined = " ".join(args)
        if (
            re.search(r"(-X|--method)\s*=?\s*DELETE", joined, re.I)
            and "refs/heads" in joined
        ):
            yield (
                "refuse",
                "deleting a branch ref through gh api cannot be verified here",
            )


_deadline = None
_pr_cache: dict = {}


def run(cmd, cwd):
    """(returncode, stdout, stderr); raises Unknown when the call cannot complete."""
    global _deadline
    if _deadline is None:
        _deadline = time.monotonic() + TOTAL_BUDGET
    left = _deadline - time.monotonic()
    if left < 1:
        raise Unknown(
            f"the checks ran out of time ({TOTAL_BUDGET} s); retry when git and GitHub answer"
        )
    try:
        r = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=min(STEP_TIMEOUT, left),
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        raise Unknown(f"`{' '.join(cmd[:5])}` timed out")
    except OSError as e:
        raise Unknown(f"could not run {cmd[0]}: {e}")
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def git(repo, *args):
    return run(["git", "-C", repo, *args], None)


def has_commit(repo, sha):
    return git(repo, "cat-file", "-e", f"{sha}^{{commit}}")[0] == 0


def is_ancestor(repo, a, b):
    return git(repo, "merge-base", "--is-ancestor", a, b)[0] == 0


def default_ref(repo, remote):
    rc, out, _ = git(repo, "rev-parse", "--abbrev-ref", f"{remote}/HEAD")
    if rc == 0 and out and out != f"{remote}/HEAD":
        return out
    for name in ("main", "master"):
        if (
            git(repo, "rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{name}")[0]
            == 0
        ):
            return f"{remote}/{name}"
    return None


def pull_requests(repo, branch):
    """The pull requests whose head is `branch`: (list, None) or (None, error)."""
    rc, out, err = run(
        [
            "gh",
            "pr",
            "list",
            "--head",
            branch,
            "--state",
            "all",
            "--limit",
            "30",
            "--json",
            "number,state,headRefOid,url",
        ],
        repo,
    )
    if rc != 0:
        return None, err or out or f"gh exited {rc}"
    try:
        return json.loads(out or "[]"), None
    except ValueError:
        return None, f"gh returned unreadable output: {out[:200]}"


class NotLanded(str):
    """Why a branch's work has not landed, once git and GitHub have both answered."""


def landed(repo, remote, branch, tip):
    """Return None when tip has landed, else the reason it is not known to have."""
    base = default_ref(repo, remote)
    if base and has_commit(repo, tip) and is_ancestor(repo, tip, base):
        return None
    key = (os.path.normcase(repo), branch)
    if key not in _pr_cache:
        _pr_cache[key] = pull_requests(repo, branch)
    prs, err = _pr_cache[key]
    if prs is None:
        return f"could not confirm with GitHub: {err}"
    for pr in prs:
        if pr.get("state") != "MERGED":
            continue
        head = pr.get("headRefOid") or ""
        if head == tip or (
            has_commit(repo, tip)
            and has_commit(repo, head)
            and is_ancestor(repo, tip, head)
        ):
            return None
    if not base:
        return "no default branch found to compare with; run `git remote set-head <remote> --auto`"
    heads = [p.get("headRefOid") or "" for p in prs if p.get("state") == "MERGED"]
    if not all(has_commit(repo, sha) for sha in [tip, *heads]):
        return f"tip {tip[:SHA_LEN]} can't be compared here until its commits are fetched"
    where = f"not on {base}"
    if prs:
        seen = ", ".join(
            f"{p.get('state', '?').lower()} PR {p.get('url', '#' + str(p.get('number')))}"
            f" (head {str(p.get('headRefOid', ''))[:SHA_LEN]})"
            for p in prs
        )
        return NotLanded(
            f"tip {tip[:SHA_LEN]} is {where} and is not the head of a merged pull request; found {seen}"
        )
    return NotLanded(
        f"tip {tip[:SHA_LEN]} is {where} and no pull request has this branch as its head"
    )


def check(kind, repo, remote, branch):
    """None when the deletion may run, else why not."""
    if not isinstance(repo, str):
        reason = repo.reason if repo else "the working directory is not known"
        return f"{reason}; run the deletion as its own command from the repository"
    if not os.path.isdir(repo):
        return f"{repo} is not a directory"
    try:
        if kind == "local":
            rc, tip, err = git(
                repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}"
            )
            if rc == 1 and not tip and not err:
                return f"no such branch in {repo}; {ELSEWHERE}"
            if rc != 0:
                return (
                    f"could not read the branch in {repo}: {err or f'git exited {rc}'}"
                )
            rc, up, _ = git(repo, "config", f"branch.{branch}.remote")
            remote = up if rc == 0 and up and up != "." else "origin"
        else:
            rc, out, err = git(repo, "ls-remote", remote, f"refs/heads/{branch}")
            if rc != 0:
                return f"could not read {remote}: {err or f'git exited {rc}'}"
            if not out:
                return f"{remote} has no such branch, as seen from {repo}; {ELSEWHERE}"
            tip = out.split()[0]
        return landed(repo, remote, branch, tip)
    except Unknown as e:
        return str(e)


def forced_removal(args, alone):
    """("ask"|"refuse", reason) for `git worktree remove --force` with these arguments."""
    what = "git worktree remove --force discards uncommitted and untracked work"
    if not alone:
        return "refuse", (
            f"{what}. Try `git worktree remove <path>` without --force first; if git "
            "refuses, run `git worktree remove --force <full path>` as the whole "
            "command, with nothing chained or piped, and the owner is asked"
        )
    paths = [a for a in args if a not in ("--force", "-f")]
    if len(args) != 2 or len(paths) != 1:
        return "refuse", f"{what}. Name one folder and give --force once"
    # git matches a relative path against the end of every worktree's path first,
    # so only a full path surely names the folder that is inspected here.
    if not re.match(r"([A-Za-z]:)?[\\/]", paths[0]):
        return "refuse", f"{what}. Give the worktree's full path"
    try:
        path = to_path(None, paths[0])
    except Unknown as e:
        return "refuse", f"{what}. {e}"
    if not os.path.isdir(path):
        return "refuse", f"{path} is not a directory"
    try:
        rc, out, err = run(
            ["git", "--no-optional-locks", "-C", path]
            + ["status", "--porcelain", "--untracked-files=all"],
            None,
        )
    except Unknown as e:
        return "refuse", f"could not read {path}: {e}"
    if rc != 0:
        return "refuse", f"could not read {path}: {err or f'git exited {rc}'}"
    changed = out.splitlines()
    if not changed:
        return "refuse", (
            f"git lists no changes in {path}, so --force is not needed: run "
            "`git worktree remove <path>` without it"
        )
    names = ", ".join(line.split(maxsplit=1)[-1] for line in changed[:3])
    return "ask", (
        f"Permanently delete the worktree folder {path}? Git lists {len(changed)} "
        f"changed or untracked files there, such as {names}. "
        "Files git ignores are deleted too. Its branch is kept."
    )


# The owner's yes covers one named branch, so only these spellings lead to the
# question. A push can carry other refs along, and options can change its meaning.
_NAME = r"\w[\w./-]*"
ONE_DELETION = re.compile(
    r"""git(?:[ ]+-C[ ]+(?:"[^"$`]+"|'[^']+'|[\w./\\:~-]+))?[ ]+"""
    rf"(?:branch[ ]+(?:-D|--delete[ ]+--force)|push[ ]+{_NAME}[ ]+(?:--delete|-d))[ ]+{_NAME}"
)


def verdict(command, cwd, powershell=False):
    """None to allow, or ("deny" | "ask", reason)."""
    problems = []
    for item in find_deletions(command, cwd, powershell):
        if item[0] == "refuse":
            problems.append(item[1])
            continue
        if item[0] == "worktree":
            answer, reason = forced_removal(
                item[1], alone=len(segments(command, powershell)) == 1
            )
            if answer == "ask":
                return "ask", reason
            problems.append(reason)
            continue
        kind, repo, remote, branch = item
        reason = check(kind, repo, remote, branch)
        if reason:
            where = f"on {remote}" if kind == "remote" else "(local)"
            if ONE_DELETION.fullmatch(command.strip()) and isinstance(reason, NotLanded):
                return "ask", (
                    f"Abandon the unmerged work on branch '{branch}' {where} and delete it? "
                    f"The {reason}."
                )
            problems.append(f"deleting branch '{branch}' {where}: {reason}")
    if not problems:
        return None
    return "deny", "\n".join(
        ["Nothing is deleted before its work has landed."]
        + [f"- {p}" for p in problems]
        + [
            "Run a merge as its own command and confirm it, e.g. "
            "`gh pr view <number> --json state,headRefOid` reads MERGED with the branch's tip; "
            "then delete in a separate command. To abandon unmerged work, run "
            "`git branch -D <name>` or `git push <remote> --delete <name>` as the whole "
            "command, and the owner is asked."
        ]
    )
