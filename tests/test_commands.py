"""Which shell commands are refused outright."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks"))
import destructive
import staging


class Commands(unittest.TestCase):
    def check(self, verdict, refused, allowed):
        for command in refused:
            with self.subTest(refused=command):
                self.assertIsNotNone(verdict(command))
        for command in allowed:
            with self.subTest(allowed=command):
                self.assertIsNone(verdict(command))

    def test_deleting_a_whole_root(self):
        self.check(
            destructive.verdict,
            refused=(
                "rm -rf /",
                "RM -RF /",
                "rm -fr /",
                "rm -r -f ~",
                "rm -r .",
                "rm -rf /*",
                "rm -rf / && echo hi",
                "rm -rf ~ ; ls",
                'echo "hi" && rm -rf /',
                "rm -rf /\necho hi",
                "echo a\r\nrm -rf /",
                "echo 'café ✓' && rm -rf /",
                "Remove-Item -Recurse -Force C:\\",
                "Remove-Item C:/ -Recurse",
                "Remove-Item $HOME -Recurse -Force",
                "ri -rec -fo ~",
            ),
            allowed=(
                "rm -rf /tmp/x",
                "rm -rf build/intermediates && ./gradlew assemble",
                "rm notes.txt",
                "docker run --rm -v x:/ image",
                "Remove-Item -Force C:\\temp\\x.txt",
                "Remove-Item -Recurse -Force C:\\temp\\x",
                'git commit -m "fix: rm stale cache"',
            ),
        )

    def test_the_shared_branch(self):
        self.check(
            destructive.verdict,
            refused=(
                'git commit -m "x" && git push --force origin main',
                "git push --force origin $BRANCH",
                "git push origin --delete main",
                "git push origin -d main",
                "git push origin :main",
                "git branch -D main",
                "git push --mirror origin",
            ),
            allowed=(
                "git push -q origin docs/x --force-with-lease && git log --oneline origin/main..HEAD",
                "git push origin fix/my-lane && git log --not origin/main",
                "git push --force-with-lease origin fix/my-lane",
                "git push origin HEAD:main",
                "git push --force origin fix/x\necho main",
            ),
        )

    def test_databases_and_disks(self):
        self.check(
            destructive.verdict,
            refused=(
                'psql -c "DROP TABLE users"',
                'psql -c "DELETE FROM users;" && echo done',
                "dd if=/dev/zero of=/dev/sda",
            ),
            allowed=('psql -c "DELETE FROM users WHERE id = 1;"',),
        )

    def test_an_empty_secret(self):
        self.check(
            destructive.verdict,
            refused=(
                "npx wrangler secret put API_KEY",
                "cd worker && npx wrangler secret put API_KEY --name w",
                "npx wrangler pages secret put K --project-name p",
                "false || wrangler versions secret put K",
            ),
            allowed=(
                'printf %s "$V" | npx wrangler secret put API_KEY',
                "npx wrangler secret put API_KEY < key.txt",
                "npx wrangler secret list",
            ),
        )

    def test_staging_everything(self):
        self.check(
            staging.verdict,
            refused=(
                "git add -A",
                "git add .",
                "git add --all",
                "git add . && git commit -m x",
                "git -C ../other add -Av",
                'git commit -m "a" ; git add .',
            ),
            allowed=(
                "git add src/a.py .github/workflows/test.yml",
                "git add -u src",
                'git commit -m "never git add -A"',
                "echo add .",
            ),
        )


if __name__ == "__main__":
    unittest.main()
