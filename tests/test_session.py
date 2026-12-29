"""The conversation against a stand-in for Claude Code. Needs PyGObject, no display."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from gi.repository import GLib
except ImportError:
    raise unittest.SkipTest("no PyGObject")

FAKE = str(ROOT / "tests/fake-claude")


class Conversation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        os.environ["XDG_DATA_HOME"] = folder.name
        from cubit import projects, session, settings, toolbox
        toolbox.sync({})
        self.store = projects.Store()
        self.project = self.store.create("Test")
        self.session = session.Session(self.project, dict(settings.DEFAULTS), lambda: FAKE)

    def wait(self, until=None, seconds=20):
        until, end = until or (lambda: not self.session.running), time.time() + seconds
        while not until():
            self.assertLess(time.time(), end, "took too long")
            GLib.MainContext.default().iteration(False) or time.sleep(.005)

    def test_a_turn(self):
        self.session.send("-table", ["photos/a.jpg"])
        self.assertTrue(self.session.running)
        self.wait()
        answer = self.store.list()[0].messages()[1]  # as read back from disk
        self.assertEqual((answer["files"], answer["error"]), (["results/note.txt"], ""))
        self.assertEqual([b["t"] for b in answer["blocks"]], ["text"] + ["tool"] * 7 + ["text"])
        self.assertEqual(answer["blocks"][0]["text"], "Podívám se na fotky a najdu na nich kostku.")
        self.assertIn("| Výška | 743 mm |", answer["blocks"][-1]["text"])
        self.assertEqual(self.project.session, "fake-session")
        given = json.loads((self.project.path / "work/argv.json").read_text())
        self.assertIn("-table", given["prompt"])
        self.session.send("dál", [])
        self.wait()
        given = json.loads((self.project.path / "work/argv.json").read_text())
        self.assertEqual(given["argv"][given["argv"].index("--resume") + 1], "fake-session")
        self.assertEqual(len(self.project.messages()), 4)

    def test_a_lost_conversation_is_told_again(self):
        self.session.send("první věc", [])
        self.wait()
        self.project.session = "lost"
        self.session.send("druhá věc", [])
        self.wait()
        self.assertEqual(self.session.messages[-1]["error"], "")
        prompt = json.loads((self.project.path / "work/argv.json").read_text())["prompt"]
        self.assertIn("první věc", prompt)
        self.assertIn("druhá věc", prompt)

    def test_an_error_is_shown(self):
        self.session.send("FAIL", [])
        self.wait()
        self.assertIn("Not logged in", self.session.messages[-1]["error"])

    def test_missing_claude(self):
        self.session.claude = lambda: "/nowhere/claude"
        self.session.send("x", [])
        self.wait()
        self.assertTrue(self.session.messages[-1]["error"])

    def test_stop_keeps_what_was_done(self):
        self.session.send("HANG", [])
        self.wait(lambda: len(self.session.answer["blocks"]) >= 6)
        self.session.stop()
        self.wait(seconds=8)
        answer = self.project.messages()[-1]
        self.assertTrue(answer["stopped"])
        self.assertEqual(answer["error"], "")
        self.assertTrue(answer["blocks"])

    def test_deleted_meanwhile(self):
        import shutil
        self.session.send("HANG", [])
        self.wait(lambda: len(self.session.answer["blocks"]) >= 6)
        self.session.stop()
        shutil.rmtree(self.project.path)
        self.wait(seconds=8)
        self.assertFalse(self.project.path.exists())


if __name__ == "__main__":
    unittest.main()
