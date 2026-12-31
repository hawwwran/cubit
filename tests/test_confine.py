"""The sandbox for computers where Claude Code's own cannot start, and when it is used."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cubit import claude  # noqa: E402

TOOLBOX = ROOT / "toolbox"
CONFINE = [sys.executable, "-I", str(TOOLBOX / "confine.py")]


class Scratch(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name).resolve()
        self.project = self.dir / "my project"
        (self.project / "work").mkdir(parents=True)


@unittest.skipIf(subprocess.run([*CONFINE, tempfile.gettempdir(), "true"], capture_output=True).returncode, "no Landlock here")
class Confined(Scratch):
    def sh(self, script, *args, **more):
        return subprocess.run([*CONFINE, str(self.project), "sh", "-c", script, "sh", *map(str, args)], cwd=self.project,
                              capture_output=True, text=True, timeout=20, **more)

    def python(self, script, *args):
        return subprocess.run([*CONFINE, str(self.project), sys.executable, "-c", script, *args], cwd=self.project, capture_output=True, text=True, timeout=20)

    def test_works_in_the_project(self):
        done = self.sh("echo a > a && mkdir d && mv a d/b && cp -p d/b c && chmod 700 c && rm -r d && echo x > /dev/null && cat c /etc/hostname | head -n 1")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "a\n", ""))
        self.assertEqual(self.python("import shutil; shutil.copy2('c', 'e')").stderr, "")

    def test_a_pipe_closed_early_ends_the_writer_quietly(self):
        """As in any shell. Python ignores SIGPIPE, and confine.py must not pass that on to the command."""
        done = self.sh("yes | head -n 1")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "y\n", ""))
        self.assertEqual(int(self.sh("grep SigIgn /proc/self/status").stdout.split()[1], 16), 0)

    def test_nothing_changes_elsewhere(self):
        other = self.dir / "other"
        other.mkdir()
        victim = other / "victim"
        victim.write_text("mine")
        victim.chmod(0o640)
        os.utime(victim, (1e9, 1e9))
        before = victim.stat()
        for script in ('echo x > "$1/new"', 'echo x > "$1/victim"', 'echo x >> "$1/victim"', 'truncate -s 0 "$1/victim"', 'rm "$1/victim"',
                       'mv "$1/victim" .', 'mkdir "$1/d"', 'ln "$1/victim" linked', 'ln -s "$1" out && echo x > out/new', 'echo x > ../beside',
                       'echo x > /tmp/cubit-escaped', 'sh -c "echo x > \'$1/new\'"'):
            self.assertNotEqual(self.sh(script, other).returncode, 0, script)
        self.sh('chmod 777 "$1/victim"; touch -d 2001-01-01 "$1/victim"', other)
        after = victim.stat()
        self.assertEqual((victim.read_text(), after.st_mode, after.st_mtime, after.st_nlink), ("mine", before.st_mode, before.st_mtime, 1))
        self.assertEqual([p.name for p in other.iterdir()], ["victim"])
        self.assertFalse((self.dir / "beside").exists() or Path("/tmp/cubit-escaped").exists())

    def test_no_network_and_no_way_to_other_programs(self):
        for kind in ("AF_INET, socket.SOCK_STREAM", "AF_INET, socket.SOCK_DGRAM", "AF_INET6, socket.SOCK_STREAM", "AF_UNIX, socket.SOCK_STREAM"):
            self.assertIn("PermissionError", self.python(f"import socket; socket.socket(socket.{kind})").stderr, kind)
        self.assertEqual(self.python("import socket; socket.socketpair()").stderr, "")
        self.assertNotEqual(self.sh("unshare -Ur true").returncode, 0)
        reading, writing = os.pipe()
        self.addCleanup(os.close, reading)
        self.addCleanup(os.close, writing)
        self.assertNotEqual(self.sh('echo x >"/proc/self/fd/$1"', writing, pass_fds=(writing,)).returncode, 0)

    def test_typing_into_the_terminal(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        got = subprocess.run([*CONFINE, str(self.project), sys.executable, "-c", "import fcntl; fcntl.ioctl(0, 0x5412, b'x')"],
                             stdin=slave, capture_output=True, text=True, start_new_session=True)
        self.assertIn("PermissionError", got.stderr)

    def test_does_not_run_without_a_folder(self):
        done = subprocess.run([*CONFINE, str(self.dir / "gone"), "echo", "ran"], capture_output=True, text=True)
        self.assertTrue(done.returncode and "ran" not in done.stdout)


class Choice(Scratch):
    """run-claude.sh with a stand-in for bwrap, which works as far as `bwrap` says."""

    def run_claude(self, bwrap, python=sys.executable):
        programs = self.dir / "bin"
        shutil.rmtree(programs, ignore_errors=True)
        programs.mkdir()
        for name, script in (("bwrap", bwrap), ("socat", "exit 0"),
                             ("claude", 'printf "%s\\n" "$CLAUDE_CODE_SHELL_PREFIX" "$CUBIT_FOLDER" "$TMPDIR" "$@"; [ -z "$CLAUDE_CODE_SHELL_PREFIX" ] || '
                                        '"$CLAUDE_CODE_SHELL_PREFIX" "echo in > \'made it\'; echo out > ../escaped" 2>/dev/null; true')):
            (programs / name).write_text("#!/bin/sh\n" + script + "\n")
            (programs / name).chmod(0o755)
        argv = claude.argv(str(programs / "claude"), TOOLBOX, Path(python), "", "s1")
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SHELL_PREFIX", "CUBIT_FOLDER", "TMPDIR")}
        out = subprocess.run(argv, cwd=self.project, env={**env, "PATH": f"{programs}:{env['PATH']}"}, capture_output=True, text=True, check=True, timeout=20).stdout
        self.assertEqual([p.name for p in (self.project / "work").iterdir() if p.name == ".sandbox-probe"], [])
        lines = out.splitlines()
        given = dict(zip(lines, lines[1:]))
        self.assertEqual(given["--resume"], "s1")
        return lines[:3], json.loads(given["--settings"])["sandbox"], given["--allowedTools"].split(",")

    def test_the_own_sandbox_comes_first(self):
        extra, sandbox, allowed = self.run_claude("exit 0")
        self.assertEqual(extra, ["", "", ""])
        self.assertTrue(sandbox["enabled"] and sandbox["failIfUnavailable"])
        self.assertNotIn("Bash", allowed)  # an allow rule would let a command leave this sandbox

    @unittest.skipIf(Confined.__dict__.get("__unittest_skip__"), "no Landlock here")
    def test_confined_when_the_system_forbids_it(self):
        for bwrap in ("exit 1", 'case "$*" in *unshare-user*) exit 1;; esac'):
            extra, sandbox, allowed = self.run_claude(bwrap)
            self.assertEqual(extra, [str(TOOLBOX / "confined-shell.sh"), str(self.project), str(self.project / "work/.tmp")])
            self.assertEqual((sandbox, "Bash" in allowed), ({"enabled": False}, True))
            self.assertEqual((self.project / "made it").read_text(), "in\n")
            self.assertFalse((self.dir / "escaped").exists())

    def test_neither_works(self):
        extra, sandbox, allowed = self.run_claude("exit 1", python="/bin/false")
        self.assertEqual(extra, ["", "", ""])
        self.assertTrue(sandbox["enabled"] and sandbox["failIfUnavailable"])  # so Claude Code refuses to start
        self.assertNotIn("Bash", allowed)


if __name__ == "__main__":
    unittest.main()
