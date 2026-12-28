"""Commands that destroy something for good, or print a key.

Each pattern is tried line by line, ignoring case. This is a text check, not a
sandbox: a dangerous string inside quotes is refused too.
"""

import re

# A compound command is several commands, and every pattern below reads the one
# string. Two failures follow from scanning it whole:
# a wildcard runs past a separator and reads a later, unrelated word as an
# earlier command's argument, and an end-of-line anchor stops matching the
# moment anything is chained after the dangerous command. Each pattern is
# therefore written to stay inside one segment: SEG spans text that cannot
# cross a separator, and END is where a command may end. A line break ends a
# command too: every pattern is tried on each line separately.
SEG = r"[^;&|]*"
END = r"\s*([;&|]|$)"
FLAGS = re.IGNORECASE | re.ASCII


def _p(pattern):
    return re.compile(pattern, FLAGS)


# rm, and PowerShell's Remove-Item and its aliases. Only whole roots are refused;
# deleting a named folder is ordinary cleanup.
RECURSIVE = r"(-[rfvi]*r[rfvi]*|--recursive|-rec[a-z]*|/s)"
ROOT = r"""["']?(/|/\*|/[a-z]/|[a-z]:[\\/]*|(~|\.|\$home|\$env:userprofile)([\\/]\*?)?)["']?"""
DELETE_TREE = _p(
    r"(?<![\w-])(rm|remove-item|ri|rmdir|rd|del)(?=\s)(?="
    + SEG
    + r"\s"
    + RECURSIVE
    + r"(\s|$))"
    + SEG
    + r"\s"
    + ROOT
    + r"(\s|[;&|]|$)"
)


def option(names):
    """An option anywhere in the rest of the segment: git, npm and docker all
    accept options after the arguments, so order must not matter."""
    return r"(?=" + SEG + r"\s[\"']?(" + names + r")([\"'\s;&|=)]|$))"


# `git push`, with git's own options such as `-C <folder>` in between.
# Each word can match in only one way, or a long command could hang the check.
WORD = r"""("[^"]*"|'[^']*'|[^\s"'])+"""
VALUED = r"(-c|--git-dir|--work-tree|--namespace)\s"
GIT = (
    r"""(?<![\w-])git(\.exe)?["']?\s+(("""
    + VALUED
    + r"\s*"
    + WORD
    + r"|(?!"
    + VALUED
    + r")-"
    + WORD
    + r")\s+)*"
)
PUSH = GIT + r"push\b"
FORCE = option(r"--force|--force-with-lease|-[a-z]*f[a-z]*")
# The shared branch as the target of a push. `fix/main`, `main-menu`, the source in
# `main:other` and the log range `origin/main..HEAD` are something else.
SHARED = r"""["']?([^\s:;&|]*:)?(refs/heads/|heads/)?(main|master)(?![\w./:-])"""

# A table name, bare or quoted; the shell may need the quotes escaped.
TABLE = r"""(\\?"[^"\\]+\\?"|\\?`[^`\\]+\\?`|\[[^\]]+\]|[^\s;"'`)\[\\.]+)"""

CHECKS = [
    (DELETE_TREE, "Recursive delete of a drive, home or the current folder."),
    (
        _p(PUSH + FORCE + SEG + r"\s" + SHARED),
        "Force push to main/master destroys shared history.",
    ),
    # A leading `+` forces that one branch without any flag.
    (
        _p(PUSH + SEG + r"\s[\"']?\+([^\s:;&|]*:)?" + SHARED),
        "Force push to main/master destroys shared history.",
    ),
    # A refspec built from a substitution cannot be resolved here. Refuse, but say
    # that the target is unknown rather than asserting it is main.
    (
        _p(PUSH + FORCE + SEG + r"[$`]"),
        "Force push whose target the guard could not determine: the refspec is built from a substitution. Name the branch literally.",
    ),
    # Deleting the shared branch destroys it as thoroughly as force-pushing over
    # it. An empty source before the colon is the delete refspec; `HEAD:main` is
    # an ordinary push.
    (
        _p(PUSH + option(r"--delete|-[a-z]*d[a-z]*") + SEG + r"\s" + SHARED),
        "Deleting main/master on the remote destroys the shared branch.",
    ),
    (
        _p(PUSH + SEG + r"\s[\"']?\+?:" + SHARED),
        "Pushing an empty source to main/master deletes the shared branch.",
    ),
    (
        _p(GIT + r"branch\b" + option(r"--delete|-[a-z]*d[a-z]*") + SEG + r"\s" + SHARED),
        "Deleting the local main/master branch.",
    ),
    (
        _p(GIT + r"update-ref\b" + option("--delete|-d") + SEG + r"\s" + SHARED),
        "Deleting the local main/master branch.",
    ),
    # A mirror push makes the remote match local refs exactly, so it deletes every
    # remote branch the local repository does not have, main included.
    (
        _p(PUSH + option("--mirror")),
        "A mirror push deletes every remote branch missing locally, main included.",
    ),
    # Database destruction
    (
        _p(r"DROP\s+(TABLE|DATABASE|SCHEMA)\b"),
        "DROP operations permanently destroy data.",
    ),
    (
        _p(r"TRUNCATE\s+TABLE\b"),
        "TRUNCATE permanently removes all rows.",
    ),
    # A statement that ends directly after the table name empties the table; a
    # WHERE clause puts something between them. A line break is no end, since the
    # WHERE may follow on the next line.
    (
        _p(r"DELETE\s+FROM\s+" + TABLE + r"(\." + TABLE + r")*\s*[;\"')]"),
        "DELETE without WHERE clause removes all rows.",
    ),
    # System-level danger
    (_p(r"chmod\b" + option("-R|--recursive") + SEG + r"\s0?777\b"), "Recursive 777 is a severe security vulnerability."),
    (_p(r"\bmkfs\."), "Filesystem formatting is irreversible."),
    (_p(r":\(\)\s*\{"), "Fork bomb detected."),
    (_p(r"\bdd\s+if="), "dd can overwrite entire disks."),
    # Docker
    (
        _p(r"docker\s+system\s+prune\b" + option(r"--all|-[a-z]*a[a-z]*")),
        "docker system prune -a removes ALL unused images, containers, volumes.",
    ),
    # Global npm install
    (
        _p(r"npm\s+(install|i|add)\b" + option("-g|--global")),
        "Global npm install affects system-wide packages. Prefer npx or local install.",
    ),
]

# Without a terminal, `wrangler secret put` reads the value from stdin; with
# nothing piped or redirected in, it stores an EMPTY secret and still prints
# Success. The segment must start the command (not follow a single `|`) and
# contain no `<`.
WRANGLER = _p(
    r"(^|[;&]|\|\|)[^;&|]*\bwrangler\s+([a-z]+\s+)?secret\s+put\b[^;&|<]*([;&|]|$)"
)
WRANGLER_MESSAGE = (
    "wrangler secret put with nothing piped in stores an EMPTY secret and still reports Success.\n"
    "Pipe the value in (<command that prints the value> | npx wrangler secret put NAME) "
    "or redirect a file (npx wrangler secret put NAME < value.txt)."
)

# credentials.py reads the file names in a plain command. These also catch a read
# inside quotes, `$( )` or a nested shell. No `>` before the name: `cat > .env`
# writes it.
READS = r"""\b(bat|cat|get-content|head|less|tail)\s([^;&|>]*[\s/\\"'<])?"""
NAME_ENDS = r"(?![\w.-])"
CHECKS_CREDENTIALS = [
    (
        _p(READS + r"(id_rsa|id_ed25519|id_ecdsa|id_dsa)" + NAME_ENDS),
        "Reading SSH private key.",
    ),
    (
        _p(READS + r"""[^\s;&|>"']*\.(pem|key)""" + NAME_ENDS),
        "Reading potential private key file.",
    ),
    (
        _p(
            READS
            + r"(credentials|\.npmrc|\.pypirc|\.netrc|application_default_credentials\.json)"
            + NAME_ENDS
        ),
        "Reading potential credential/secret file.",
    ),
    (
        _p(READS + r"(\.env(\.(?!(example|sample|template|dist)\b)\w+)?|\.dev\.vars)" + NAME_ENDS),
        "Reading a project settings file that can hold keys.",
    ),
]


def verdict(command):
    """None to allow, or ("deny", reason)."""
    # A line that ends in an escape goes on into the next one.
    lines = re.sub(r"(\\|(?<=\s)`)\r?\n", " ", command).splitlines()
    for pattern, message in CHECKS + CHECKS_CREDENTIALS:
        for line in lines:
            m = pattern.search(line)
            if m:
                # Naming the text that matched lets the agent check the refusal.
                return "deny", (
                    f"{message}\nMatched: {m.group(0)}\n"
                    "If this is really needed, ask the owner to run it."
                )
    if any(WRANGLER.search(line) for line in lines):
        return "deny", WRANGLER_MESSAGE
    return None
