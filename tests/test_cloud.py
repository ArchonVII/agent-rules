"""What a Claude cloud session is given."""

import os
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


@unittest.skipIf(os.name == "nt", "cloud sessions run on Linux")
class CloudSetup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.claude = os.path.join(folder.name, "home", ".claude")
        os.makedirs(os.path.dirname(self.claude))

    def run_setup(self, archive):
        env = dict(os.environ, HOME=os.path.dirname(self.claude), AGENT_RULES_URL=f"file://{archive}")
        env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env["PATH"]
        r = subprocess.run(["bash", os.path.join(ROOT, "cloud-setup.sh")], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(self.claude, "CLAUDE.md"), encoding="utf-8") as f:
            return f.read()

    def test_a_session_gets_the_rules_skills_and_agents(self):
        archive = os.path.join(self.folder, "repo.tar.gz")
        with tarfile.open(archive, "w:gz") as tar:
            for name in ("agentrules.py", "global", "skills", "agents", "hooks"):
                tar.add(os.path.join(ROOT, name), f"agent-rules-main/{name}")
        rules = self.run_setup(archive)
        for source in ("AGENTS.md", "cloud-notes.md"):
            with open(os.path.join(ROOT, "global", source), encoding="utf-8") as f:
                self.assertIn(f.read().strip(), rules)
        self.assertNotIn("\n@", "\n" + rules, "an import would name a file that isn't there")
        self.assertLess(len(rules.encode("utf-8")), 16_000)

        self.assertEqual(sorted(os.listdir(self.claude)), ["CLAUDE.md", "agents", "skills"])
        self.assertEqual(
            sorted(os.listdir(os.path.join(self.claude, "agents"))),
            ["builder.md", "investigator.md", "reviewer.md"],
        )
        skills = os.listdir(os.path.join(self.claude, "skills"))
        self.assertIn("deliver-pr", skills)
        self.assertNotIn("decisions-api", skills, "it needs a program on the PC")

    def test_a_failed_download_is_said_out_loud(self):
        self.assertIn("failed to load", self.run_setup(os.path.join(self.folder, "nothing.tar.gz")))


if __name__ == "__main__":
    unittest.main()
