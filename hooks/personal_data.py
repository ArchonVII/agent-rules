"""Stop the owner's personal identifiers from leaving the machine.

Agents see the owner's address in their context, and some have put it in a
User-Agent header or a `?email=` parameter because a service asked for contact
details.

Text is refused when an identifier appears within WINDOW characters of a network
marker (User-Agent, curl, fetch(, ?email=, mailto:, ...). Local uses pass, such
as `git -c user.email=...` or a doc that names the address. Text that always
leaves the machine, a web search or fetch, is refused on any identifier. File
writes are checked because a script is written first and run later, and the
later run shows no address.

Identifiers live in ~/.claude/pii-identifiers.txt, one regular expression per
line, `#` comments allowed. That file stays out of every repo. When it is
missing or any line can't be used, everything that may leave the machine is
refused; other edits, including the one that fixes the list, still work.
"""

import os
import re

WINDOW = 200  # chars on either side of the identifier to look for a marker
OVERRIDE = "owner-approved-pii"
ID_FILE = os.path.join(os.path.expanduser("~"), ".claude", "pii-identifiers.txt")

# Markers that mean "this text is, or builds, an outbound request". `http://`
# is deliberately absent: plain links sit next to addresses in issue bodies
# and docs all the time, and those are not egress of the address itself.
MARKERS = re.compile(
    r"(User-Agent|user_agent|useragent|--user-agent|(?<![\w-])-A\s|"
    r"(?<!user\.)(?<![\w.])email=|[?&]email=|mailto:|"
    r"\bcurl\b|\bwget\b|Invoke-WebRequest|Invoke-RestMethod|\biwr\b|\birm\b|"
    r"\bfetch\(|urlopen|requests\.(get|post|put|patch|head)|httpx\.|urllib3|"
    r"smtplib|sendmail|\bContact:|\bFrom:\s)",
    re.I,
)

def load_identifiers():
    """(compiled identifier regex, None), or (None, what is wrong with the list)."""
    try:
        with open(ID_FILE, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        return None, "is missing"
    except Exception:  # any read or decode failure means an unusable list
        return None, "can't be read"
    patterns = []
    for n, line in enumerate(lines, 1):
        line = line.strip()
        if line and not line.startswith("#"):
            try:
                re.compile(f"(?:{line})", re.I)
            except Exception:  # re.error, OverflowError, RecursionError, ...
                return None, "has an invalid pattern on line %d" % n
            patterns.append(line)
    if not patterns:
        return None, "has no identifiers"
    try:
        return re.compile("|".join(f"(?:{p})" for p in patterns), re.I), None
    except Exception:  # e.g. two lines sharing a group name
        return None, "has patterns that can't be combined"


def find(text, id_re, always_outbound):
    """(identifier, text around it) for the first one that would leave, or None."""
    for m in id_re.finditer(text):
        if always_outbound:
            return m.group(0), text[max(0, m.start() - 60) : m.end() + 60]
        near = text[max(0, m.start() - WINDOW) : m.end() + WINDOW]
        if MARKERS.search(near):
            return m.group(0), near
    return None


def verdict(text, always_outbound=False):
    """None to allow, or ("deny", reason)."""
    if not text or OVERRIDE in text:
        return None
    id_re, problem = load_identifiers()
    if problem:
        if not always_outbound and not MARKERS.search(text):
            return None
        return "deny", (
            f"This may send data off the machine, and ~/.claude/pii-identifiers.txt {problem}, "
            "so it can't be checked. Local edits still work, including fixing that file."
        )
    hit = find(text, id_re, always_outbound)
    if not hit:
        return None
    near = re.sub(r"\s+", " ", hit[1])[:300]
    return "deny", (
        f"This sends the owner's personal identifier off the machine.\n"
        f"Matched: {hit[0]}\nNear: ...{near}...\n"
        "Leave the field out, even when a service asks for contact details. If the service "
        "then refuses, ask the owner. If the owner approved this exact send, add the token "
        f"{OVERRIDE} and retry."
    )
