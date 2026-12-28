"""What a Claude cloud session is given, when its machine is built and at each start."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, ROOT)
import agentrules

FOLDERS = ("agents", "global", "hooks", "skills")


@unittest.skipIf(os.name == "nt", "cloud sessions run on Linux")
class CloudSession(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = os.path.join(folder.name, "home")
        self.claude = os.path.join(self.home, ".claude")
        os.makedirs(self.home)
        self.repo = os.path.join(folder.name, "repo")  # stands in for GitHub
        os.makedirs(self.repo)
        for name in ("agentrules.py", "cloud-files.txt", "cloud-rules.sh"):
            shutil.copy(os.path.join(ROOT, name), self.repo)
        for name in FOLDERS:
            shutil.copytree(os.path.join(ROOT, name), os.path.join(self.repo, name))

    def run_script(self, command):
        env = dict(os.environ, HOME=self.home, AGENT_RULES_URL=f"file://{self.repo}")
        env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env["PATH"]
        r = subprocess.run(command, env=env, capture_output=True, text=True, shell=isinstance(command, str))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def build(self):
        self.run_script(["bash", os.path.join(ROOT, "cloud-setup.sh")])
        return self.installed("CLAUDE.md")

    def start_session(self):
        """What the installed hook tells Claude."""
        (group,) = json.loads(self.installed("settings.json"))["hooks"]["SessionStart"]
        (hook,) = group["hooks"]
        return self.run_script(hook["command"])

    def installed(self, *path):
        with open(os.path.join(self.claude, *path), encoding="utf-8") as f:
            return f.read()

    def change(self, *path):
        with open(os.path.join(self.repo, *path), "a", encoding="utf-8") as f:
            f.write("\nA new line.\n")

    def test_a_session_gets_the_rules_skills_and_agents(self):
        rules = self.build()
        for source in ("AGENTS.md", "cloud-notes.md"):
            with open(os.path.join(ROOT, "global", source), encoding="utf-8") as f:
                self.assertIn(f.read().strip(), rules)
        self.assertNotIn("\n@", "\n" + rules, "an import would name a file that isn't there")
        self.assertEqual(sorted(os.listdir(self.claude)), ["CLAUDE.md", "agents", "settings.json", "skills"])
        self.assertEqual(
            sorted(os.listdir(os.path.join(self.claude, "agents"))),
            ["builder.md", "investigator.md", "reviewer.md"],
        )
        skills = os.listdir(os.path.join(self.claude, "skills"))
        self.assertIn("deliver-pr", skills)
        self.assertNotIn("decisions-api", skills, "it needs a program on the PC")

    def test_a_later_session_gets_what_changed_since(self):
        self.build()
        self.assertEqual(self.start_session(), "", "nothing changed, so there is nothing to say")

        self.change("skills", "handoff", "SKILL.md")
        said = json.loads(self.start_session())["hookSpecificOutput"]
        self.assertTrue(said["reloadSkills"])
        self.assertNotIn("additionalContext", said)
        self.assertIn("A new line.", self.installed("skills", "handoff", "SKILL.md"))

        self.change("global", "AGENTS.md")
        said = json.loads(self.start_session())["hookSpecificOutput"]
        self.assertIn(self.installed("CLAUDE.md"), said["additionalContext"])
        self.assertIn("A new line.", said["additionalContext"])

    def test_a_failed_refresh_keeps_the_saved_copy_and_says_so(self):
        rules = self.build()
        self.change("global", "AGENTS.md")
        os.remove(os.path.join(self.repo, "skills", "handoff", "SKILL.md"))
        self.assertIn("could not be refreshed", self.start_session())
        self.assertEqual(self.installed("CLAUDE.md"), rules)

    def test_settings_already_there_are_kept(self):
        os.makedirs(self.claude)
        other = {"hooks": [{"type": "command", "command": "echo theirs"}]}
        with open(os.path.join(self.claude, "settings.json"), "w") as f:
            json.dump({"model": "x", "hooks": {"SessionStart": [other]}}, f)
        self.build()
        self.build()
        settings = json.loads(self.installed("settings.json"))
        self.assertEqual(settings["model"], "x")
        self.assertEqual(settings["hooks"]["SessionStart"][0], other)
        self.assertEqual(len(settings["hooks"]["SessionStart"]), 2)

    def test_a_failed_build_is_said_out_loud(self):
        os.remove(os.path.join(self.repo, "skills", "handoff", "SKILL.md"))
        self.assertIn("failed to load", self.build())
        self.assertEqual(os.listdir(self.claude), ["CLAUDE.md"])
        shutil.rmtree(self.repo)
        self.assertIn("failed to load", self.build())


class CloudFiles(unittest.TestCase):
    def test_the_list_names_every_file_a_session_needs(self):
        expected = ["agentrules.py", "cloud-rules.sh"]
        for folder in FOLDERS:
            expected += agentrules.files_under(folder)
        with open(os.path.join(ROOT, "cloud-files.txt"), encoding="utf-8") as f:
            self.assertEqual(sorted(f.read().splitlines()), sorted(expected))

    def test_changed_rules_fit_in_what_a_hook_may_say(self):
        # Claude replaces hook output over 10,000 characters with a preview
        # (https://code.claude.com/docs/en/hooks).
        rules = agentrules.wanted_in_cloud()[".claude/CLAUDE.md"].decode("utf-8")
        self.assertLess(len(agentrules.REFRESHED + rules), 10_000)


if __name__ == "__main__":
    unittest.main()
