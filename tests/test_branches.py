"""When a branch or worktree may be deleted.

Real git repositories (a bare origin and a clone) stand in for GitHub's git
state. The pull request lookup is replaced, except in the end-to-end tests,
where an origin on disk makes `gh` fail.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.join(HERE, "..", "hooks")
sys.path.insert(0, HOOKS)
import branches as M


def sh(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.origin = os.path.join(self.tmp, "origin.git")
        self.repo = os.path.join(self.tmp, "repo")
        subprocess.run(
            ["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True
        )
        subprocess.run(
            ["git", "clone", "-q", self.origin, self.repo],
            check=True,
            capture_output=True,
        )
        sh(self.repo, "config", "user.email", "t@example.com")
        sh(self.repo, "config", "user.name", "t")
        sh(self.repo, "checkout", "-q", "-b", "main")
        self.commit("base")
        sh(self.repo, "push", "-q", "-u", "origin", "main")
        sh(self.repo, "remote", "set-head", "origin", "main")
        self.prs = []
        self.calls = 0
        self._real = M.pull_requests
        self._run = M.run
        M._deadline = None  # each hook call is a fresh process with its own time budget
        M._pr_cache.clear()

        def fake(repo, branch):
            self.calls += 1
            return [p for p in self.prs if p["head"] == branch], None

        M.pull_requests = fake

    def tearDown(self):
        M.pull_requests = self._real
        M.run = self._run
        shutil.rmtree(self.tmp, ignore_errors=True)

    def commit(self, name):
        with open(os.path.join(self.repo, name), "w") as f:
            f.write(name)
        sh(self.repo, "add", name)
        sh(self.repo, "commit", "-q", "-m", name)
        return sh(self.repo, "rev-parse", "HEAD")

    def feature(self, name="feat", push=True):
        sh(self.repo, "checkout", "-q", "-b", name, "main")
        tip = self.commit(name + ".txt")
        if push:
            sh(self.repo, "push", "-q", "-u", "origin", name)
        sh(self.repo, "checkout", "-q", "main")
        return tip

    def squash_merge(self, branch, tip, number=1):
        """GitHub's squash: a new commit on main, the branch tip not an ancestor."""
        sh(self.repo, "merge", "-q", "--squash", branch)
        sh(self.repo, "commit", "-q", "-m", f"squash {branch}")
        sh(self.repo, "push", "-q", "origin", "main")
        self.prs.append(
            {
                "head": branch,
                "number": number,
                "state": "MERGED",
                "headRefOid": tip,
                "url": f"https://github.com/o/r/pull/{number}",
            }
        )

    def decide(self, command, cwd=None):
        problems = []
        for item in M.find_deletions(command, cwd or self.repo):
            if item[0] == "refuse":
                problems.append(item[1])
                continue
            reason = M.check(*item)
            if reason:
                problems.append(reason)
        return problems


class Parsing(unittest.TestCase):
    def test_the_incident_command_finds_both_deletions_in_the_cd_target(self):
        cmd = (
            "cd /c/WORK/R && gh pr merge 102 --squash 2>&1 | tail -1; git fetch -q && git pull -q; "
            "git worktree remove ../worktrees/x && git branch -D fix/x && git push -q origin --delete fix/x 2>&1 | tail -1"
        )
        found = list(M.find_deletions(cmd, "C:/elsewhere"))
        kinds = [(k, r, b) for k, *rest in found for r, b in [(rest[1], rest[2])]]
        self.assertEqual(
            kinds, [("local", None, "fix/x"), ("remote", "origin", "fix/x")]
        )
        self.assertEqual(
            {os.path.normcase(f[1]) for f in found},
            {os.path.normcase(os.path.normpath("C:/WORK/R" if os.name == "nt" else "/c/WORK/R"))},
        )

    def test_words_inside_quotes_and_heredocs_are_not_commands(self):
        cmd = (
            'git commit -q -m "then git push origin --delete feat; git branch -D feat"\n'
            "git commit -F - <<'EOF'\ngit push origin --delete feat\nEOF\ngit log -1"
        )
        self.assertEqual(list(M.find_deletions(cmd, "C:/r")), [])

    def test_an_unquoted_heredoc_runs_what_it_quotes(self):
        for body, kinds in (
            ("$(git branch -D feat)", ["refuse"]),
            ("docs: explain `git branch -D feat`", ["refuse"]),
            ("docs: explain \\`git branch -D feat\\`", []),
            ("$(date) then git branch -D feat", []),
        ):
            with self.subTest(body=body):
                cmd = f"git commit -F - <<EOF\n{body}\nEOF\ngit log -1"
                self.assertEqual([f[0] for f in M.find_deletions(cmd, "C:/r")], kinds)

    def test_a_double_quoted_here_string_runs_its_substitutions(self):
        for quote, body, kinds in (
            ('"', "$(git branch -D feat)", ["refuse"]),
            ('"', "docs: explain `git branch -D feat`", []),
            ("'", "$(git branch -D feat)", []),
        ):
            with self.subTest(quote=quote, body=body):
                cmd = f"gh pr create --body @{quote}\n{body}\n{quote}@"
                self.assertEqual([f[0] for f in M.find_deletions(cmd, "C:/r", True)], kinds)

    def test_spellings_of_a_deletion(self):
        cases = {
            "git push origin :feat": ("remote", "origin", "feat"),
            "git push -d origin feat": ("remote", "origin", "feat"),
            "git push origin --delete refs/heads/feat": ("remote", "origin", "feat"),
            "git branch --delete --force feat": ("local", None, "feat"),
            "git -C /c/r branch -D feat": ("local", None, "feat"),
            "git update-ref -d refs/heads/feat": ("local", None, "feat"),
            "git update-ref --no-deref -m why -d refs/heads/feat": ("local", None, "feat"),
            "Set-Location C:/r; git branch -D feat": ("local", None, "feat"),
        }
        for cmd, (kind, remote, branch) in cases.items():
            with self.subTest(cmd=cmd):
                (item,) = list(M.find_deletions(cmd, "C:/r"))
                self.assertEqual((item[0], item[2], item[3]), (kind, remote, branch))

    @unittest.skipUnless(os.name == "nt", "a drive letter is a full path only on Windows")
    def test_powershell_keeps_backslashes_in_paths(self):
        (item,) = list(
            M.find_deletions(
                'Set-Location "C:\\WORK\\R"; git branch -D feat 2>&1', "C:/x", True
            )
        )
        self.assertEqual(
            os.path.normcase(item[1]), os.path.normcase(os.path.normpath("C:/WORK/R"))
        )
        self.assertEqual(item[3], "feat")

    def test_ordinary_git_commands_are_not_deletions(self):
        for cmd in (
            "git push -u origin feat",
            "git push origin HEAD:feat",
            "git branch -a",
            "git branch -dr origin/feat",
            "git worktree remove ../wt",
            "git push --dry-run origin feat",
            "git push origin --delete refs/tags/v1",
            "gh pr merge 5 --squash --delete-branch",
            # computed values in a command that deletes nothing are not refused
            'git push -u origin "$(git branch --show-current)"',
            "git push origin HEAD:$branch",
            "git --git-dir=.git branch --list",
            "git -C $dir status",
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(list(M.find_deletions(cmd, "C:/r")), [])

    def test_everyday_agent_commands_find_nothing(self):
        for cmd, ps in (
            (
                "git commit -q -m \"$(cat <<'EOF'\nfix: a (b) c; git branch -D x\nEOF\n)\" && git push -u origin feat",
                False,
            ),
            ('grep -n "git push origin --delete" README.md', False),
            ("echo 'then run: git branch -D feat'", False),
            (
                "gh pr create --draft --title t --body 'cleanup: git branch -D feat'",
                False,
            ),
            ("if (Test-Path x) { git status --short }; $x.Trim()", True),
            ("Get-ChildItem | ForEach-Object { $_.Name }", True),
            ("git log --format='%h {%s}' -3", False),
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(list(M.find_deletions(cmd, "C:/r", ps)), [])

    def test_line_continuations_join_one_command(self):
        for cmd, ps in (
            ("git push origin \\\n  --delete feat", False),
            ("git push origin `\n  --delete feat", True),
        ):
            with self.subTest(cmd=cmd):
                (item,) = list(M.find_deletions(cmd, "C:/r", ps))
                self.assertEqual(
                    (item[0], item[2], item[3]), ("remote", "origin", "feat")
                )

    def test_each_colon_refspec_is_its_own_deletion(self):
        found = list(M.find_deletions("git push origin :landed :unlanded", "C:/r"))
        self.assertEqual([f[3] for f in found], ["landed", "unlanded"])

    def test_deletions_run_by_other_commands_are_refused_not_followed(self):
        for cmd, ps in (
            ("(git branch -D feat)", False),
            ('echo "$(git branch -D feat)"', False),
            ("output=\"$(printf '1) cleanup\\n'; git branch -D feat)\"", False),
            ("bash -c 'git branch -D feat'", False),
            (
                '"C:/Program Files/Git/bin/bash.exe" -lc "git push origin --delete feat"',
                True,
            ),
            ('pwsh -NoProfile -Command "git branch -D feat"', False),
            ('cmd /c "git branch -D feat"', True),
            ("env GIT_TRACE=1 git branch -D feat", False),
            ("env -u GIT_DIR git branch -D feat", False),
            ("timeout -k 5s 30s git push origin --delete feat", False),
            ("printf '%s\\n' feat | xargs -I{} git branch -D {}", False),
            ("eval 'git branch -D feat'", False),
            ("{ git branch -D feat; }", False),
        ):
            with self.subTest(cmd=cmd):
                found = list(M.find_deletions(cmd, "C:/r", ps))
                self.assertTrue(found and all(f[0] == "refuse" for f in found), found)

    def test_a_subshell_directory_change_ends_with_it(self):
        (item,) = list(
            M.find_deletions("(cd /c/other && git status); git branch -D feat", "C:/r")
        )
        self.assertEqual(
            os.path.normcase(item[1]), os.path.normcase(os.path.normpath("C:/r"))
        )
        # a pushd inside a subshell does not reach the outer popd
        (item,) = list(
            M.find_deletions(
                "pushd /c/b; (pushd /c/c); popd; git branch -D feat", "C:/a"
            )
        )
        self.assertEqual(
            os.path.normcase(item[1]), os.path.normcase(os.path.normpath("C:/a"))
        )

    def test_a_directory_change_inside_eval_makes_the_directory_unknown(self):
        for cmd, ps in (
            ("eval 'cd /c/b'; git branch -D feat", False),
            ("iex 'Set-Location C:/b'; git branch -D feat", True),
        ):
            with self.subTest(cmd=cmd):
                (item,) = list(M.find_deletions(cmd, "C:/a", ps))
                self.assertFalse(isinstance(item[1], str), item)

    def test_unverifiable_forms_are_refused(self):
        for cmd, ps in (
            ("git push --prune origin 'refs/heads/*:refs/heads/*'", False),
            ("gh pr close 5 --delete-branch", False),
            ("gh -R o/r pr close 5 -d", False),
            ("gh api -X DELETE repos/o/r/git/refs/heads/feat", False),
            ("git branch -D $b", False),
            ("cd $dir && git branch -D feat", False),
            ("git branch --merged | grep -v main | xargs git branch -d", False),
            ("printf '%s\\n' feat | xargs -n1 git push origin --delete", False),
            ("git branch --merged | % { git branch -D $_.Trim() }", True),
            ("git branch -D (git branch --merged)", True),
            ("git branch -D {feat-a,feat-b}", False),
        ):
            with self.subTest(cmd=cmd):
                found = list(M.find_deletions(cmd, "C:/r", ps))
                self.assertTrue(
                    found
                    and (found[0][0] == "refuse" or not isinstance(found[0][1], str)),
                    found,
                )


class Decisions(Fixture):
    def test_open_pr_branch_cannot_be_deleted_from_the_remote(self):
        tip = self.feature()
        self.prs.append(
            {
                "head": "feat",
                "number": 102,
                "state": "OPEN",
                "headRefOid": tip,
                "url": "https://github.com/o/r/pull/102",
            }
        )
        problems = self.decide(
            "gh pr merge 102 --squash 2>&1 | tail -1; git push origin --delete feat"
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("open PR https://github.com/o/r/pull/102", problems[0])

    def test_unmerged_local_branch_cannot_be_deleted(self):
        self.feature(push=False)
        self.assertEqual(len(self.decide("git branch -D feat")), 1)

    def test_abandoning_unmerged_work_asks_the_owner(self):
        tip = self.feature()
        for command, where in (
            ("git branch -D feat", "(local)"),
            ("git push origin --delete feat", "on origin"),
            (f'git -C "{self.repo.replace(os.sep, "/")}" branch -D feat', "(local)"),
        ):
            with self.subTest(command=command):
                answer, reason = M.verdict(command, self.repo)
                self.assertEqual(answer, "ask")
                self.assertIn(f"'feat' {where}", reason)
                self.assertIn(tip[: M.SHA_LEN], reason)

    def test_the_owner_is_asked_about_one_branch_and_nothing_else(self):
        self.feature()
        self.feature("other")
        for command in (
            "git branch -D feat other",
            "git branch -D feat && git push origin --delete feat",
            "gh pr merge 1 --squash; git push origin --delete feat",
            "git push origin --delete feat | tail -1",
            "git branch -D missing",
            "git push origin :feat :refs/tags/release-1",
            "git push origin :feat main",
            "git push origin --delete feat refs/tags/release-1",
            "git push --tags origin --delete feat",
            "git branch -D feat\ngit tag -d release-1",
            "git branch -D feat > notes.txt",
        ):
            with self.subTest(command=command):
                self.assertEqual(M.verdict(command, self.repo)[0], "deny")

    def test_the_owner_is_not_asked_when_github_did_not_answer(self):
        self.feature()
        M.pull_requests = lambda repo, branch: (None, "gh: not logged in")
        self.assertEqual(M.verdict("git branch -D feat", self.repo)[0], "deny")

    def test_the_owner_is_not_asked_when_git_could_not_compare(self):
        self.feature()
        other = os.path.join(self.tmp, "other")
        sh(self.tmp, "clone", "-q", "--no-local", "--single-branch", self.origin, other)
        answer, reason = M.verdict("git push origin --delete feat", other)
        self.assertEqual(answer, "deny")
        self.assertIn("until its commits are fetched", reason)

        merged = {"head": "feat", "number": 1, "state": "MERGED", "headRefOid": "0" * 39 + "1"}
        self.prs.append(merged)
        self.assertEqual(M.verdict("git branch -D feat", self.repo)[0], "deny")
        merged["headRefOid"] = sh(self.repo, "rev-parse", "main")
        M._pr_cache.clear()
        self.assertEqual(M.verdict("git branch -D feat", self.repo)[0], "ask")

        sh(self.repo, "remote", "set-head", "origin", "--delete")
        sh(self.repo, "update-ref", "-d", "refs/remotes/origin/main")
        answer, reason = M.verdict("git branch -D feat", self.repo)
        self.assertEqual(answer, "deny")
        self.assertIn("no default branch found", reason)

    def test_squash_merged_branch_can_be_deleted_locally_and_remotely(self):
        tip = self.feature()
        self.squash_merge("feat", tip)
        self.assertEqual(
            self.decide("git branch -D feat && git push origin --delete feat"), []
        )

    def test_a_commit_made_after_the_merged_head_keeps_the_local_branch(self):
        tip = self.feature()
        self.squash_merge("feat", tip)
        sh(self.repo, "checkout", "-q", "feat")
        self.commit("late.txt")
        sh(self.repo, "checkout", "-q", "main")
        (problem,) = self.decide("git branch -D feat")
        self.assertIn("merged PR", problem)

    def test_a_local_branch_behind_the_merged_head_can_be_deleted(self):
        tip = self.feature()
        sh(self.repo, "checkout", "-q", "feat")
        later = self.commit("reviewer-fix.txt")
        sh(self.repo, "push", "-q", "origin", "feat")
        sh(self.repo, "reset", "-q", "--hard", tip)
        sh(self.repo, "checkout", "-q", "main")
        self.squash_merge("feat", later)
        self.assertEqual(self.decide("git branch -D feat"), [])

    def test_branch_already_on_main_needs_no_github(self):
        tip = self.feature()
        sh(self.repo, "merge", "-q", "--ff-only", "feat")
        sh(self.repo, "push", "-q", "origin", "main")
        self.assertEqual(
            self.decide("git branch -D feat; git push origin --delete feat"), []
        )
        self.assertEqual(self.calls, 0)
        self.assertTrue(tip)

    def test_a_missing_branch_is_refused_in_case_the_folder_is_wrong(self):
        problems = self.decide("git push origin --delete gone; git branch -D gone")
        self.assertEqual(len(problems), 2)
        for problem in problems:
            self.assertIn("git -C", problem)

    def test_github_unreachable_blocks(self):
        self.feature()
        M.pull_requests = lambda repo, branch: (None, "network down")
        (problem,) = self.decide("git push origin --delete feat")
        self.assertIn("network down", problem)

    def test_cd_into_another_repository_is_followed(self):
        self.feature()
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        # the unmerged branch is found in the repository the cd moved to
        self.assertEqual(
            len(self.decide(f'cd "{self.repo}" && git branch -D feat', cwd=other)), 1
        )
        # without the cd there is no repository to read, which is refused, not allowed
        (problem,) = self.decide("git branch -D feat", cwd=other)
        self.assertIn("not a git repository", problem)

    def test_a_lookup_that_cannot_run_refuses(self):
        self.feature()

        def no_git(cmd, cwd):
            raise M.Unknown(f"could not run {cmd[0]}: not found")

        M.run = no_git
        (problem,) = self.decide("git branch -D feat")
        self.assertIn("could not run git", problem)

    def test_running_out_of_time_refuses(self):
        self.feature()
        M._deadline = 0  # long past
        (problem,) = self.decide("git push origin --delete feat")
        self.assertIn("ran out of time", problem)


class ThroughTheGuard(Fixture):

    def run_guard(self, command):
        payload = json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.repo}
        )
        r = subprocess.run(
            [sys.executable, os.path.join(HOOKS, "guard.py"), "claude"],
            input=payload,
            capture_output=True,
            text=True,
        )
        return r.returncode, r.stderr

    def test_chained_merge_and_delete_is_blocked_when_github_cannot_confirm(self):
        self.feature()
        rc, err = self.run_guard(
            "gh pr merge 1 --squash | tail -1; git branch -D feat && git push origin --delete feat"
        )
        self.assertEqual(rc, 2, err)
        self.assertIn("Nothing is deleted before its work has landed", err)

    def test_landed_branch_deletion_passes(self):
        self.feature()
        sh(self.repo, "merge", "-q", "--ff-only", "feat")
        sh(self.repo, "push", "-q", "origin", "main")
        rc, err = self.run_guard("git branch -D feat && git push origin --delete feat")
        self.assertEqual((rc, err), (0, ""))

    def worktree(self):
        path = os.path.join(self.tmp, "wt").replace(os.sep, "/")
        sh(self.repo, "worktree", "add", "-q", "-b", "wt", path)
        return path

    def run_removal(self, command):
        """(exit code, the prompt's text or None, stderr)"""
        payload = json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.repo}
        )
        r = subprocess.run(
            [sys.executable, os.path.join(HOOKS, "guard.py"), "claude"],
            input=payload,
            capture_output=True,
            text=True,
        )
        if not r.stdout:
            return r.returncode, None, r.stderr
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "ask")
        return r.returncode, out["permissionDecisionReason"], r.stderr

    def test_forced_removal_of_a_changed_worktree_asks_the_owner(self):
        path = self.worktree()
        with open(os.path.join(path, "unsaved.txt"), "w") as f:
            f.write("x")
        for command in (
            f"git worktree remove --force {path}",
            f"git -C {self.repo.replace(os.sep, '/')} worktree remove {path} -f",
        ):
            with self.subTest(command=command):
                rc, prompt, err = self.run_removal(command)
                self.assertEqual((rc, err), (0, ""))
                self.assertIn(os.path.normpath(path), prompt)
                self.assertIn("1 changed or untracked files", prompt)
                self.assertIn("unsaved.txt", prompt)

    def test_apps_that_cannot_ask_as_claude_does(self):
        path = self.worktree()
        with open(os.path.join(path, "unsaved.txt"), "w") as f:
            f.write("x")
        command = f"git worktree remove --force {path}"
        for app, payload in (
            ("codex", {"tool_name": "Bash", "tool_input": {"command": command}}),
            (
                "antigravity",
                {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}},
            ),
        ):
            r = subprocess.run(
                [sys.executable, os.path.join(HOOKS, "guard.py"), app],
                input=json.dumps({**payload, "cwd": self.repo}),
                capture_output=True,
                text=True,
            )
            if app == "codex":  # it would run the command if told to ask
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("Ask them to run the command", r.stderr)
            else:
                self.assertEqual(json.loads(r.stdout)["decision"], "force_ask")

    def test_forced_removal_of_a_clean_worktree_is_refused_with_the_plain_form(self):
        rc, prompt, err = self.run_removal(
            f"git worktree remove --force {self.worktree()}"
        )
        self.assertEqual((rc, prompt), (2, None))
        self.assertIn("--force is not needed", err)

    def test_a_forced_removal_git_cannot_describe_in_time_is_refused(self):
        path = self.worktree()
        with open(os.path.join(path, "unsaved.txt"), "w") as f:
            f.write("x")
        M._deadline = 0  # long past
        verdict, reason = M.forced_removal(["--force", path], alone=True)
        self.assertEqual(verdict, "refuse")
        self.assertIn("ran out of time", reason)

    def test_forced_removals_the_prompt_could_not_describe_are_refused(self):
        path = self.worktree()
        with open(os.path.join(path, "unsaved.txt"), "w") as f:
            f.write("x")
        for command in (
            f"git worktree remove --force {path}; echo done",
            f"git worktree remove --force {path} && git branch -D wt",
            f"git worktree remove --force {path} 2>&1 | tail -1",
            f"cd {path} && git worktree remove --force {path}",
            f"(git worktree remove --force {path})",
            f"git worktree remove --force --force {path}",
            f"git worktree remove -ff {path}",
            f"git worktree remove --force {path} {path}",
            "git worktree remove --force ~",
            "git worktree remove --force ../wt",
            "git worktree remove --force $w",
            "git worktree remove --force",
            f"git worktree remove --force {path}-missing",
        ):
            with self.subTest(command=command):
                rc, prompt, err = self.run_removal(command)
                self.assertEqual((rc, prompt), (2, None))
                self.assertIn("BLOCKED", err)

    def test_unrelated_command_passes(self):
        self.assertEqual(
            self.run_guard("git status --short; git log --oneline -3"), (0, "")
        )


if __name__ == "__main__":
    unittest.main(verbosity=1)
