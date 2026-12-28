"""A session's leftover processes end with it, and kept ones don't."""

import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import agentrules

# Stands in for the agent: once told to, it starts a server that it never stops.
SESSION = """
import subprocess, sys, time
sys.stdin.readline()
flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
print(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], creationflags=flags).pid, flush=True)
time.sleep(300)
"""


def alive(pid):
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    return str(pid) in out


def end(pid):
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


@unittest.skipUnless(os.name == "nt", "Windows only")
class SessionJob(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.exe = os.path.join(folder.name, "bin", "session-job.exe")
        source = os.path.join(ROOT, "hooks", "session-job", "session-job.cs")
        agentrules.build_session_job(os.path.abspath(source), self.exe)

    def leftover_survives(self, attach):
        session = subprocess.Popen(
            [sys.executable, "-c", SESSION], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        self.addCleanup(session.stdout.close)
        if attach:
            subprocess.run([self.exe, "attach", "--pid", str(session.pid)], check=True)
        session.stdin.write("go\n")
        session.stdin.close()
        leftover = int(session.stdout.readline())
        self.addCleanup(end, leftover)
        self.assertTrue(alive(leftover))
        session.kill()
        session.wait()
        time.sleep(2)
        return alive(leftover)

    def test_a_detached_server_ends_with_the_session(self):
        self.assertTrue(self.leftover_survives(attach=False), "it must outlive an ordinary session")
        self.assertFalse(self.leftover_survives(attach=True))

    def test_open_passes_an_ampersand_on(self):
        done = os.path.join(os.path.dirname(self.exe), "done.txt")
        write = "import sys; open(sys.argv[1], 'w').write(sys.argv[2])"
        subprocess.run([self.exe, "open", sys.executable, "-c", write, done, "?a=1&b=2"], check=True)
        text = ""
        for _ in range(40):
            if os.path.exists(done) and (text := open(done).read()):
                break
            time.sleep(0.5)
        self.assertEqual(text, "?a=1&b=2")


if __name__ == "__main__":
    unittest.main()
