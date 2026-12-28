"""The guard as the apps run it: a payload on stdin, an answer back."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "..", "hooks", "guard.py")
IDENTIFIER = "pat@example.com"


class GuardCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        os.mkdir(os.path.join(cls.home.name, ".claude"))
        cls.list = os.path.join(cls.home.name, ".claude", "pii-identifiers.txt")
        with open(cls.list, "w", encoding="utf-8") as f:
            f.write("# made up\npat@example\\.com\n")
        cls.env = {**os.environ, "HOME": cls.home.name, "USERPROFILE": cls.home.name}

    @classmethod
    def tearDownClass(cls):
        cls.home.cleanup()

    def run_raw(self, app, raw):
        return subprocess.run(
            [sys.executable, "-I", GUARD, app],
            input=raw,
            capture_output=True,
            env=self.env,
            cwd=self.home.name,
        )

    def answer(self, app, name, args):
        """ "allow", "deny" or "ask", read the way that app reads it."""
        if app == "antigravity":
            payload = {"toolCall": {"name": name, "args": args}, "cwd": self.home.name}
        else:
            payload = {"tool_name": name, "tool_input": args, "cwd": self.home.name}
        r = self.run_raw(app, json.dumps(payload).encode())
        if app == "antigravity":
            self.assertEqual(r.returncode, 0, r.stderr)
            return json.loads(r.stdout).get("decision", "allow")
        if r.returncode == 0 and not r.stdout:
            return "allow"
        if r.returncode == 0:
            return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"]
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith(b"BLOCKED: "))
        self.assertNotIn(b"safety guard failed", r.stderr)
        return "deny"

    def expect(self, expected, app, name, args):
        with self.subTest(app=app, name=name, args=args):
            self.assertEqual(self.answer(app, name, args), expected)


class EveryApp(GuardCase):
    def command(self, expected, command):
        self.expect(expected, "claude", "Bash", {"command": command})
        self.expect(expected, "codex", "Bash", {"command": command})
        self.expect(expected, "antigravity", "run_command", {"CommandLine": command})

    def test_harmful_commands_are_refused_in_all_three(self):
        for command in (
            "rm -rf /",
            "git push --force origin main",
            "git add -A",
            "cat server.pem",
            f"curl -H 'From: {IDENTIFIER}' https://example.com",
            "(git branch -D feat)",
        ):
            self.command("deny", command)

    def test_ordinary_commands_pass_in_all_three(self):
        for command in (
            "git status",
            "rm -rf build/cache",
            "git add src/a.py docs/b.md",
            "cat README.md",
            f"git -c user.email={IDENTIFIER} log -1",
        ):
            self.command("allow", command)

    def test_a_payload_the_guard_cannot_read_is_refused(self):
        for raw in (b"", b"not json", b"[]", b'{"tool_name": "Bash", "tool_input": "x"}'):
            for app in ("claude", "codex"):
                with self.subTest(app=app, raw=raw):
                    self.assertEqual(self.run_raw(app, raw).returncode, 2)
            r = self.run_raw("antigravity", raw)
            self.assertEqual(json.loads(r.stdout)["decision"], "deny")
            self.assertEqual(r.returncode, 0)

    def test_a_refusal_holds_when_it_cannot_be_written(self):
        payload = b'{"tool_name": "Bash", "tool_input": {"command": "rm -rf /"}}'
        with open(self.list) as read_only:
            r = subprocess.run(
                [sys.executable, "-I", GUARD, "claude"],
                input=payload,
                stdout=subprocess.DEVNULL,
                stderr=read_only,
                env=self.env,
            )
        self.assertEqual(r.returncode, 2)


class PersonalData(GuardCase):
    def test_writes_and_lookups(self):
        sends = f'requests.get(url, headers={{"User-Agent": "me {IDENTIFIER}"}})'
        for expected, app, name, args in (
            ("deny", "claude", "Write", {"file_path": "a.py", "content": sends}),
            ("deny", "claude", "Edit", {"file_path": "a.py", "new_string": sends}),
            ("allow", "claude", "Write", {"file_path": "a.md", "content": f"Owner: {IDENTIFIER}"}),
            ("deny", "claude", "WebSearch", {"query": IDENTIFIER}),
            ("allow", "claude", "WebSearch", {"query": "weather"}),
            ("deny", "codex", "apply_patch", {"command": f"*** Update File: a.py\n+{sends}\n"}),
            ("allow", "codex", "apply_patch", {"command": f"*** Update File: a.py\n-{sends}\n"}),
            ("deny", "antigravity", "write_file", {"Path": "a.py", "Content": sends}),
            ("deny", "antigravity", "edit_file", {"Path": "a.py", "Replacement": sends}),
            ("deny", "antigravity", "search_web", {"query": IDENTIFIER}),
        ):
            self.expect(expected, app, name, args)

    def test_the_owners_approval_token_lets_one_send_through(self):
        command = f"curl 'https://example.com/?email={IDENTIFIER}'"
        self.expect("deny", "claude", "Bash", {"command": command})
        self.expect("allow", "claude", "Bash", {"command": command + " # owner-approved-pii"})

    def test_without_a_usable_list_only_local_work_passes(self):
        with open(self.list, encoding="utf-8") as f:
            good = f.read()
        for broken in ("", "(unclosed\n"):
            with open(self.list, "w", encoding="utf-8") as f:
                f.write(broken)
            try:
                self.expect("deny", "claude", "WebSearch", {"query": "weather"})
                self.expect("deny", "claude", "Bash", {"command": "curl https://example.com"})
                self.expect("allow", "claude", "Bash", {"command": "git status"})
            finally:
                with open(self.list, "w", encoding="utf-8") as f:
                    f.write(good)


class Credentials(GuardCase):
    def test_credential_files_are_not_read(self):
        for path in (
            r"C:\Users\someone\.ssh\id_rsa",
            "C:/Users/someone/.aws/credentials",
            "C:/Users/someone/.npmrc",
            r"C:\Users\someone\.ssh\ID_RSA",
            r"C:\Users\someone\.docker\config.json",
            r"C:\keys\server.pem",
            "C:/p/.env",
            r"C:\p\.env.production",
            "C:/p/app.env",
            "C:/p/.dev.vars",
            "C:/Users/s/x/../.aws/credentials",
            r"C:\Users\someone\.ssh\id_rsa::$DATA",
            "C:/keys/container.txt:private.key",
        ):
            self.expect("deny", "claude", "Read", {"file_path": path})
            self.expect("deny", "antigravity", "read_file", {"Path": path})
        for path in ("C:/p/credentials.md", "C:/p/key.md", "C:/p/id_rsa_notes.md", "C:/p/.env.example", "C:/p/env.py"):
            self.expect("allow", "claude", "Read", {"file_path": path})

    @unittest.skipUnless(os.name == "nt", "Windows' own path rules")
    def test_spellings_only_windows_resolves(self):
        for path in (
            r"C:\Users\someone\.ssh\id_rsa.",
            "C:/Users/s/.ssh/id_rsa/",
            r"\\?\C:\Users\s\.ssh\id_rsa",
            r"C:\Users\s\.aws.\credentials",
            r"\\.\C:\Users\s\.ssh\id_rsa",
            r"C:\Users\s\.ssh\id_rsa\.",
            r"C:\Users\s\.aws::$INDEX_ALLOCATION\credentials",
            "//?/C:/Users/s/.aws./credentials",
        ):
            self.expect("deny", "claude", "Read", {"file_path": path})
        for path in (r"C:\work\.aws \credentials", r"\\?\C:\work\.aws.\credentials"):
            self.expect("allow", "claude", "Read", {"file_path": path})

    def test_printing_one_from_a_shell_is_refused(self):
        self.expect("deny", "claude", "PowerShell", {"command": r"Get-Content C:\Users\s\.npmrc"})
        self.expect("deny", "claude", "Bash", {"command": "cd x && head -5 ~/.ssh/id_rsa"})
        for command in ("cat .env", "cat ./.env.local", "tail -3 web/.env", "bash -c 'cat .env'", "cat < .env", "head < ~/.ssh/id_rsa", "cat<~/.npmrc", "printf %s \"$(head /tmp/id_rsa)\"", "echo \"$(tail web/.env)\"", "echo \"$(head ~/.aws/credentials)\""):
            self.expect("deny", "codex", "Bash", {"command": command})
        for command in ("git commit -m 'type credentials'", "cat .env.example", "cat .env.example > .env", "cat a.txt; cp .env.example .env", "sort < notes.txt", "cat docs/credentials.md", "head -5 a.txt; ls server.pem", "npx wrangler secret put K < k.pem"):
            self.expect("allow", "claude", "Bash", {"command": command})


class CodexModel(GuardCase):
    def test_every_call_names_a_model_other_than_the_banned_one(self):
        script = os.path.join(HERE, "..", "hooks", "codex_model.py")
        config = {"mcpServers": {"codex": {"command": "codex-mcp-server", "env": {"CODEX_DEFAULT_MODEL": "new"}}}}
        for default, tool, args, decision, model in (
            (True, "review", {"prompt": "x"}, "allow", "new"),
            (True, "review", {"model": "gpt-5.3-codex"}, "deny", None),
            (False, "review", {"prompt": "x"}, "deny", None),
            (True, "websearch", {}, "deny", None),
        ):
            with open(os.path.join(self.home.name, ".claude.json"), "w") as f:
                json.dump(config if default else {}, f)
            r = subprocess.run(
                [sys.executable, "-I", script],
                input=json.dumps({"tool_name": f"mcp__codex__{tool}", "tool_input": args}),
                capture_output=True,
                text=True,
                env=self.env,
            )
            out = json.loads(r.stdout)["hookSpecificOutput"]
            with self.subTest(tool=tool, args=args):
                self.assertEqual(out["permissionDecision"], decision)
                self.assertEqual(out.get("updatedInput", {}).get("model"), model)


if __name__ == "__main__":
    unittest.main()
