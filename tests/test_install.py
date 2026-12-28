"""Installing into a made-up home folder, and noticing when a copy drifts."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import agentrules

HARMFUL = "rm -rf /"


class HomeCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name
        self.put(".claude/pii-identifiers.txt", "pat@example\\.com\n")
        self.put(".agents/machine-notes.md", "# notes\n")

    def path(self, name):
        return os.path.join(self.home, *name.split("/"))

    def put(self, name, text):
        os.makedirs(os.path.dirname(self.path(name)), exist_ok=True)
        with open(self.path(name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def get(self, name):
        with open(self.path(name), encoding="utf-8") as f:
            return f.read()

    def run_it(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = agentrules.main(["--home", self.home, *args])
        return code, out.getvalue()

    def installed(self):
        code, out = self.run_it("install", "--apply")
        self.assertEqual(code, 0, out)


class Install(HomeCase):
    def test_a_dry_run_changes_nothing(self):
        before = sorted(os.walk(self.home))
        code, out = self.run_it("install")
        self.assertEqual(code, 0)
        self.assertIn(".codex/AGENTS.md", out)
        self.assertEqual(sorted(os.walk(self.home)), before)

    def test_after_installing_everything_matches(self):
        self.installed()
        self.assertEqual(self.run_it("check"), (0, "Everything matches.\n"))
        code, out = self.run_it("install", "--apply")
        self.assertIn("already matches", out)
        for name in (".agents", ".codex", ".gemini"):
            self.assertIn("# Shared rules for every agent", self.get(f"{name}/AGENTS.md"))

    def test_other_settings_and_hooks_are_kept(self):
        mine = {"type": "command", "command": "mine.sh"}
        settings = {"model": "x", "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [mine]}]}}
        self.put(".claude/settings.json", json.dumps(settings))
        self.put(".gemini/config/hooks.json", json.dumps({"mine": {"Stop": []}}))
        self.installed()
        self.installed()  # a second run must not add the entries twice
        now = json.loads(self.get(".claude/settings.json"))
        self.assertEqual(now["model"], "x")
        groups = now["hooks"]["PreToolUse"]
        self.assertEqual(groups[0], {"matcher": "Bash", "hooks": [mine]})
        self.assertEqual(len(groups), 3)
        self.assertIn("mine", json.loads(self.get(".gemini/config/hooks.json")))
        code, out = self.run_it("check")
        self.assertEqual(code, 0)
        self.assertIn("mine.sh", out)

    def test_a_replaced_file_is_backed_up(self):
        self.put(".claude/CLAUDE.md", "the old rules")
        self.installed()
        (stamp,) = os.listdir(self.path(".agents/backups"))
        self.assertEqual(self.get(f".agents/backups/{stamp}/.claude/CLAUDE.md"), "the old rules")

    def test_drift_is_reported(self):
        self.installed()
        self.put(".codex/AGENTS.md", "edited")
        os.remove(self.path(".claude/skills/handoff/SKILL.md"))
        self.put(".codex/hooks.json", "{}")
        self.put(".codex/AGENTS.override.md", "x")
        self.put(".agents/machine-notes.md", "x" * (agentrules.MAX_BYTES + 1))
        code, out = self.run_it("check")
        self.assertEqual(code, 1)
        for line in (
            ".codex/AGENTS.md: edited here",
            ".claude/skills/handoff/SKILL.md: missing",
            ".codex/hooks.json: hook entries differ",
            "hides the shared rules from Codex",
            "over the 16,000 limit",
        ):
            self.assertIn(line, out)

    def test_a_file_the_repo_dropped_is_removed_and_backed_up(self):
        self.installed()
        self.put(".claude/skills/gone/SKILL.md", "old skill")
        record = json.loads(self.get(".agents/agent-rules.json"))
        record["files"][".claude/skills/gone/SKILL.md"] = "x"
        self.put(".agents/agent-rules.json", json.dumps(record))
        self.installed()
        self.assertFalse(os.path.exists(self.path(".claude/skills/gone/SKILL.md")))
        (stamp,) = os.listdir(self.path(".agents/backups"))
        self.assertTrue(os.path.exists(self.path(f".agents/backups/{stamp}/.claude/skills/gone/SKILL.md")))

    def test_settings_that_cannot_be_read_stop_the_install(self):
        self.put(".claude/settings.json", "{broken")
        code, out = self.run_it("install", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("not valid JSON", out)
        self.assertFalse(os.path.exists(self.path(".codex")))

    def test_a_folder_that_leads_elsewhere_stops_the_install(self):
        other = self.path("other-checkout")
        os.mkdir(other)
        link = self.path(".claude/skills")
        if os.name == "nt":  # a junction, which needs no special rights
            subprocess.run(["cmd", "/c", "mklink", "/J", link, other], check=True, capture_output=True)
        else:
            os.symlink(other, link)
        code, out = self.run_it("install", "--apply")
        self.assertEqual(code, 1)
        self.assertIn(".claude/skills ->", out)
        self.assertEqual(os.listdir(other), [])

    def test_a_large_file_in_another_repo_is_reported(self):
        self.installed()
        self.put("project/AGENTS.md", "x" * (agentrules.MAX_BYTES + 1))
        code, out = self.run_it("check", self.path("project"))
        self.assertEqual(code, 1)
        self.assertIn("project", out)

    def test_a_new_repo_gets_a_starter_file_once(self):
        os.mkdir(self.path("shop"))
        self.assertEqual(self.run_it("new-repo", self.path("shop"))[0], 0)
        self.assertIn("# shop", self.get("shop/AGENTS.md"))
        self.put("shop/AGENTS.md", "filled in")
        self.assertEqual(self.run_it("new-repo", self.path("shop"))[0], 1)
        self.assertEqual(self.get("shop/AGENTS.md"), "filled in")


class InstalledHooks(HomeCase):
    """Runs the hook entries just as they stand in the settings files."""

    def handler(self, path):
        data = json.loads(self.get(path))
        events = data.get("hooks") or data["agent-rules"]
        return events["PreToolUse"][0]["hooks"][0]

    def fire(self, app, python=None):
        name, args = "Bash", {"command": HARMFUL}
        payload = {"tool_name": name, "tool_input": args, "cwd": self.home}
        if app == "claude":
            h = self.handler(".claude/settings.json")
            command, shell = [h["command"], *h["args"]], False
        elif app == "codex":
            h = self.handler(".codex/hooks.json")
            command = h.get("commandWindows", h["command"]) if os.name == "nt" else h["command"]
            shell = True
        else:
            command, shell = self.handler(".gemini/config/hooks.json")["command"], True
            call = {"name": "run_command", "args": {"CommandLine": HARMFUL}}
            payload = {"toolCall": call, "cwd": self.home}
        if python:
            command = python + command[command.index(" ") :]
        env = {**os.environ, "HOME": self.home, "USERPROFILE": self.home}
        return subprocess.run(
            command, shell=shell, input=json.dumps(payload).encode(), capture_output=True, env=env
        )

    def test_the_guard_refuses_in_every_app(self):
        self.installed()
        for app in ("claude", "codex"):
            r = self.fire(app)
            self.assertEqual((app, r.returncode), (app, 2), r.stderr)
            self.assertIn(b"Matched: rm -rf /", r.stderr)
        r = self.fire("antigravity")
        self.assertEqual(json.loads(r.stdout)["decision"], "deny")
        self.assertIn("Matched", json.loads(r.stdout)["reason"])

    def test_a_guard_that_cannot_run_still_refuses(self):
        self.installed()
        os.remove(self.path(".agents/hooks/destructive.py"))
        self.assertEqual(self.fire("claude").returncode, 2)
        self.assertEqual(self.fire("codex").returncode, 2)
        self.assertEqual(json.loads(self.fire("antigravity").stdout)["decision"], "deny")
        os.remove(self.path(".agents/hooks/guard.py"))
        self.assertNotEqual(self.fire("claude").returncode, 0)  # onFailure: block does the rest
        self.assertEqual(self.fire("codex").returncode, 2)
        r = self.fire("antigravity")
        self.assertEqual((r.returncode, json.loads(r.stdout)["decision"]), (0, "deny"))

    def test_a_missing_python_still_refuses(self):
        self.installed()
        r = self.fire("antigravity", python="no-such-python")
        self.assertEqual((r.returncode, json.loads(r.stdout)["decision"]), (0, "deny"))
        if os.name != "nt":  # Codex names no Windows shell, so nothing can be promised there
            self.assertEqual(self.fire("codex", python="no-such-python").returncode, 2)


class Contents(unittest.TestCase):
    def test_agents_load_as_each_app_expects(self):
        for path in agentrules.files_under("agents"):
            files = agentrules.agent_files(os.path.join(ROOT, path))
            for target, text in files.items():
                with self.subTest(target=target):
                    self.assertIn("return NEEDS CONTEXT", text)
                    if target.endswith(".toml"):
                        self.assertEqual(
                            set(tomllib.loads(text)), {"name", "description", "developer_instructions"}
                        )

    def test_each_skill_is_named_after_its_folder(self):
        for path in agentrules.files_under("skills"):
            if path.endswith("/SKILL.md"):
                with open(os.path.join(ROOT, path), encoding="utf-8") as f:
                    head = f.read(400)
                self.assertRegex(
                    head, rf'\A---\nname: {path.split("/")[1]}\ndescription: "[^"\n]+"\n---\n'
                )


if __name__ == "__main__":
    unittest.main()
