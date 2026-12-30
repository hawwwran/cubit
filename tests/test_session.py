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
        os.environ["SOLIDCRAFT_CLI"] = "none"  # the computer's own stays out of the tests
        from cubit import projects, session, settings, toolbox
        toolbox.sync({})
        self.store = projects.Store()
        self.project = self.store.create("Test")
        self.agent = ("claude", FAKE)
        self.session = session.Session(self.project, dict(settings.DEFAULTS), lambda: self.agent)

    def wait(self, until=None, seconds=20):
        until, end = until or (lambda: not self.session.running), time.time() + seconds
        while not until():
            self.assertLess(time.time(), end, "took too long")
            GLib.MainContext.default().iteration(False) or time.sleep(.005)

    def test_the_app_reads_what_the_script_writes(self):
        from cubit import detect
        self.assertEqual(detect.parse('[{"photo": "a.jpg", "cubes": {"K2": {}, "K1": {}}}]'), (["K1", "K2"], None, {}))
        seen = detect.parse('[{"photo": "a.jpg", "cubes": {"K1": {"eye": [100, -200, 300]}, "K2": {"eye": [1]}}}]')
        self.assertEqual(seen.eyes, {"K1": (100., -200., 300.)})
        self.assertIsNone(detect.parse('[{"photo": "a.jpg"}]'))
        self.assertIn("cubes={c: dict(faces=", (ROOT / "toolbox/measuring-cube/scripts/cube.py").read_text())

    def test_a_failed_turn_can_be_tried_again(self):
        self.session.send("FAIL", ["photos/a.jpg"])
        self.wait()
        self.assertTrue(self.session.messages[-1]["error"])
        self.session.again()
        self.assertTrue(self.session.running)
        self.wait()
        self.assertEqual([m["role"] for m in self.project.messages()], ["user", "assistant", "assistant"])

    def test_the_app_ended_in_the_middle(self):
        from cubit import session, settings
        self.project.append({"role": "user", "text": "table", "photos": ["photos/a.jpg"], "ts": 1})
        again = session.Session(self.project, dict(settings.DEFAULTS), lambda: self.agent)
        self.assertEqual(again.messages[-1]["error"], session.INTERRUPTED)
        again.again()
        self.wait(lambda: not again.running)
        self.assertEqual((again.messages[-1]["error"], again.messages[-1]["files"]), ("", ["results/note.txt"]))
        given = json.loads((self.project.path / "work/argv.json").read_text())
        self.assertIn("photos/a.jpg", given["prompt"])

    def test_marks_go_with_the_message(self):
        from cubit.projects import Pin
        told = []
        self.session._run = told.append
        self.session.send("here", [], [Pin("photos/a.jpg", .5, .5)])
        self.assertIn("1. photos/a.jpg at x 0.5000", told[0])
        self.assertEqual(self.project.messages()[0]["pins"][0]["photo"], "photos/a.jpg")

    def test_a_turn(self):
        self.session.send("-table", ["photos/a.jpg"])
        self.assertTrue(self.session.running)
        self.wait()
        answer = self.store.list()[0].messages()[1]  # as read back from disk
        self.assertEqual((answer["files"], answer["error"]), (["results/note.txt"], ""))
        self.assertEqual([b["t"] for b in answer["blocks"]], ["text"] + ["tool"] * 7 + ["text"])
        self.assertEqual(answer["blocks"][0]["text"], "Podívám se na fotky a najdu na nich kostku.")
        self.assertIn("| Výška | 739 mm |", answer["blocks"][-1]["text"])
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

    def test_codex_takes_over_and_goes_on(self):
        self.session.send("první věc", [])
        self.wait()
        self.agent = ("codex", str(ROOT / "tests/fake-codex"))
        self.session.send("druhá věc", [])
        self.wait()
        answer = self.project.messages()[-1]
        self.assertEqual((answer["error"], answer["files"]), ("", ["results/plan.txt"]))
        self.assertEqual([b["t"] for b in answer["blocks"]], ["text", "tool", "tool", "text"])
        given = json.loads((self.project.path / "work/argv.json").read_text())
        self.assertIn("první věc", given["prompt"])  # Codex was not there for it
        self.assertNotIn("resume", given["argv"])
        self.assertTrue(given["tmpdir"].startswith(str(self.project.path)))
        again = self.store.list()[0]  # as read back from disk
        self.assertEqual((again.agent, again.session, again.waiting), ("codex", "fake-thread", True))
        self.session.send("třetí věc", [])
        self.assertFalse(self.project.waiting)
        self.wait()
        given = json.loads((self.project.path / "work/argv.json").read_text())
        self.assertEqual(given["argv"][-3:], ["resume", "fake-thread", "-"])
        self.assertNotIn("první věc", given["prompt"])
        self.project.session = "lost"
        self.session.send("čtvrtá věc", [])
        self.wait()
        self.assertEqual(self.session.messages[-1]["error"], "")
        self.assertIn("první věc", json.loads((self.project.path / "work/argv.json").read_text())["prompt"])
        self.session.send("FAIL", [])
        self.wait()
        self.assertIn("401 Unauthorized", self.session.messages[-1]["error"])

    def test_an_error_is_shown(self):
        self.session.send("FAIL", [])
        self.wait()
        self.assertIn("Not logged in", self.session.messages[-1]["error"])

    def test_missing_claude(self):
        self.agent = ("claude", "/nowhere/claude")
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
