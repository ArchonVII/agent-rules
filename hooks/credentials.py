"""Credential and private-key files that an agent may not read.

The rules run on each reading of a path (see readings), because Windows opens
the same file under many spellings. Any reading that matches is refused.
"""

import ntpath
import os
import re

from branches import program, segments

SSH_KEYS = {"id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"}
TOKEN_FILES = {
    ".npmrc": "npm auth token file (.npmrc)",
    ".pypirc": "PyPI credentials (.pypirc)",
    ".netrc": "Network credentials (.netrc)",
}
# Settings files that hold a project's keys; the example copies hold none.
ENV_FILE = re.compile(r"(.*\.env|\.env\..+|\.dev\.vars(\..+)?)")
ENV_EXAMPLE = re.compile(r".*\.(example|sample|template|dist)")
# Programs that print a file. Codex has no read tool, so its reads come this way.
PRINTERS = {
    "bat",
    "cat",
    "gc",
    "get-content",
    "head",
    "less",
    "more",
    "tail",
    "type",
}


def readings(path):
    """The path as given, then as Windows opens it; lower-cased, `\\` -> `/`.

    r0 has nothing removed. r1 is the path Windows opens:
    os.path.abspath calls GetFullPathNameW, the normalization CreateFile itself
    applies, so `.`, `..`, doubled and trailing separators, drive-relative names
    and Windows' own trailing-dot and trailing-space rules come out exactly as
    Windows applies them (a hand-written copy of those rules got them wrong).
    Windows opens a path that starts with exactly `\\\\?\\` (backslashes) with
    no normalization at all, though GetFullPathNameW would still normalize it,
    so such a path is taken as given, without the prefix; `//?/` and `\\\\?/`
    are normalized like any other path. r2 is r1 with every component after the
    drive cut at its first `:`: a colon can't be part of a name, so it starts a stream (`::$DATA`,
    `:x.key`, `::$INDEX_ALLOCATION` on a directory).
    """
    r0 = path.replace("\\", "/").lower()
    if path.startswith("\\\\?\\"):
        full = path[4:]
    else:
        full = os.path.abspath(path)
    r1 = full.replace("\\", "/").lower()
    drive, tail = ntpath.splitdrive(r1)
    r2 = drive + "/".join(c.split(":", 1)[0] for c in tail.split("/"))
    return r0, r1, r2


def reason_for(path):
    """Why this path must not be read, or None."""
    for p in readings(path):
        reason = rule_for(p)
        if reason:
            return reason
    return None


def rule_for(p):
    base = p.rpartition("/")[2]
    if base in SSH_KEYS:
        return "SSH private key"
    if p.endswith(".pem"):
        return "PEM file (potential private key)"
    if p.endswith(".key"):
        return "Private key file"
    if p.endswith("/.aws/credentials"):
        return "AWS credentials file"
    if "/.azure/credentials" in p or "/.azure/accesstokens" in p:
        return "Azure credentials"
    if p.endswith("/.config/gcloud/application_default_credentials.json"):
        return "GCP application default credentials"
    if base in TOKEN_FILES:
        return TOKEN_FILES[base]
    if ENV_FILE.fullmatch(base) and not ENV_EXAMPLE.fullmatch(base):
        return "project settings file that can hold keys"
    if p.endswith("/.docker/config.json"):
        return "Docker auth config"
    return None


def file_verdict(path):
    """None to allow, or ("deny", reason)."""
    reason = reason_for(path)
    if reason:
        return "deny", f"{path} holds a credential: {reason}. Ask the owner if it is needed."
    return None


def command_verdict(command, powershell=False):
    # segments() drops redirections; `cat < file` prints the file like `cat file`.
    command = re.sub(r"(?<!<)<(?![<(&])", " ", command)
    for words in segments(command, powershell):
        if isinstance(words, list) and program(words[0]) in PRINTERS:
            for word in words[1:]:
                found = None if word.startswith("-") else file_verdict(word)
                if found:
                    return found
    return None
