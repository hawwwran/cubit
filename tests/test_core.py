import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cubit import agent, host, markup, projects, settings, toolbox  # noqa: E402


class Scratch(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.dir = Path(self._dir.name)
        self.addCleanup(self._dir.cleanup)


class Projects(Scratch):
    def test_create_list_rename(self):
        store = projects.Store(self.dir / "p")
        self.assertEqual(store.list(), [])
        a = store.create("Kuchyňský stůl")
        self.assertRegex(a.id, r"^kuchynsky-stul-[0-9a-f]{6}$")
        b = store.create("Kuchyňský stůl")
        self.assertNotEqual(a.id, b.id)
        a.append({"role": "user", "text": "ahoj", "photos": []})
        a.session = "s1"
        a.save()
        first = store.list()[0]
        self.assertEqual((first.name, first.session, first.messages()[0]["text"]), ("Kuchyňský stůl", "s1", "ahoj"))

    def test_broken_files_are_survived(self):
        store = projects.Store(self.dir)
        p = store.create("x")
        (self.dir / "junk").mkdir()
        (p.path / "chat.jsonl").write_text('{"role": "user", "text": "ok"}\n{"role": "assi')
        self.assertEqual(len(store.list()), 1)
        self.assertEqual(len(p.messages()), 1)

    def test_photos_are_copied_whole_and_never_overwritten(self):
        p = projects.Store(self.dir / "p").create("x")
        source = self.dir / "IMG 1.jpg"
        source.write_bytes(b"one")
        self.assertEqual(p.add_photo(source), "photos/IMG 1.jpg")
        source.write_bytes(b"two")
        second = p.add_photo(source)
        self.assertEqual(second, "photos/IMG 1-2.jpg")
        self.assertEqual((p.path / "photos/IMG 1.jpg").read_bytes(), b"one")
        p.remove("../../IMG 1.jpg")
        self.assertTrue(source.exists())
        p.remove(second)
        self.assertFalse((p.path / second).exists())

    def test_new_results(self):
        p = projects.Store(self.dir).create("x")
        (p.path / "results/old.stl").write_text("a")
        before = p.results()
        (p.path / "results/table.stl").write_text("a")
        (p.path / "results/table.png").write_text("a")
        (p.path / "results/.hidden").write_text("a")
        os.symlink("/etc/passwd", p.path / "results/link")
        self.assertEqual(projects.new_files(before, p.results()), ["results/table.png", "results/table.stl"])

    def test_dropped_files(self):
        (self.dir / "a.JPG").touch()
        (self.dir / "b.txt").touch()
        photos, other = projects.photo_paths([self.dir, self.dir / "b.txt"])
        self.assertEqual([p.name for p in photos], ["a.JPG"])
        self.assertEqual([p.name for p in other], ["b.txt"])


class Agent(unittest.TestCase):
    def test_command_line_keeps_the_promise(self):
        argv = agent.argv("/bin/claude", Path("/t"), Path("/v/python"), "opus", "s1")
        given = dict(zip(argv, argv[1:]))
        sandbox = json.loads(given["--settings"])["sandbox"]
        self.assertTrue(sandbox["enabled"] and sandbox["failIfUnavailable"] and sandbox["network"]["strictAllowlist"])
        self.assertFalse(sandbox["allowUnsandboxedCommands"])
        self.assertEqual(sandbox["network"]["allowedDomains"], [])
        self.assertEqual((given["--setting-sources"], given["--permission-mode"], given["--permission-prompts"]), ("", "acceptEdits", "none"))
        self.assertNotIn("Bash", given["--allowedTools"])  # an allow rule would let a command leave the sandbox
        self.assertNotIn("Web", given["--tools"])
        self.assertEqual((given["--model"], given["--resume"]), ("opus", "s1"))
        self.assertIn("--strict-mcp-config", argv)

    def test_stream(self):
        parser = agent.Parser("/p")
        feed = lambda **event: parser.feed(json.dumps(event))  # noqa: E731
        self.assertEqual(feed(type="system", subtype="init", session_id="s"), [("session", "s")])
        feed(type="stream_event", event={"type": "message_start", "message": {"id": "m"}})
        self.assertEqual(feed(type="stream_event", event={"type": "content_block_start", "content_block": {"type": "text"}}), [("text_start",)])
        self.assertEqual(feed(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": "hi"}}), [("text", "hi")])
        self.assertEqual(feed(type="assistant", message={"id": "m", "content": [{"type": "text", "text": "hi"}]}), [])  # already streamed
        self.assertEqual(feed(type="assistant", message={"id": "n", "content": [{"type": "text", "text": "yo"}]}), [("text_start",), ("text", "yo")])
        self.assertEqual(feed(type="assistant", message={"id": "o", "content": [{"type": "tool_use", "name": "Bash", "input": {"command": "py kostka.py detect /p/photos/a.jpg"}}]}),
                         [("tool", "Looking for cubes in the photos", "Bash py kostka.py detect photos/a.jpg")])
        self.assertEqual(feed(type="assistant", parent_tool_use_id="x", message={"id": "q", "content": [{"type": "text", "text": "sub"}]}), [])
        self.assertEqual(feed(type="result", is_error=True, result="Not logged in", duration_ms=2000), [("error", "Not logged in"), ("done", 2.0)])
        self.assertEqual(parser.feed("not json"), [])
        self.assertEqual(parser.feed("[1]"), [])

    def test_prompt(self):
        text = agent.prompt("-rf", ["photos/a.jpg"], [{"role": "user", "text": "dřív", "photos": ["photos/z.jpg"]}, {"role": "assistant", "blocks": [{"t": "tool", "text": "T"}, {"t": "text", "text": "odpověď"}]}])
        for piece in ("dřív", "odpověď", "photos/a.jpg", "photos/z.jpg", "-rf"):
            self.assertIn(piece, text)
        self.assertNotIn("You: T", text)
        self.assertTrue(agent.prompt("", ["photos/a.jpg"]).strip())

    def test_errors_the_user_can_fix(self):
        self.assertIn("not signed in", agent.explain("Not logged in · Please run /login"))
        self.assertIn("sandbox", agent.explain("Error: sandbox required but unavailable: bubblewrap"))
        self.assertEqual(agent.explain("something odd"), "")


class Host(unittest.TestCase):
    def test_both_ways(self):
        self.assertEqual(host.host_cmd(["ls"], {"A": "1"}, "/p"), ["env", "--chdir=/p", "A=1", "ls"])
        original, host.is_sandboxed = host.is_sandboxed, lambda: True
        try:
            self.assertEqual(host.host_cmd(["ls"], {"A": "1"}, "/p"), ["flatpak-spawn", "--host", "--watch-bus", "--directory=/p", "--env=A=1", "ls"])
        finally:
            host.is_sandboxed = original


class Markup(unittest.TestCase):
    def test_inline(self):
        self.assertEqual(markup.inline("**a** *b* `c<d` 2*3*4 a_b_c <x>"), "<b>a</b> <i>b</i> <tt>c&lt;d</tt> 2*3*4 a_b_c &lt;x&gt;")
        self.assertEqual(markup.inline("[w](https://e.org/?a&b) [f](file:///x)"), '<a href="https://e.org/?a&amp;b">w</a> f')

    def test_blocks(self):
        blocks = markup.parse("# Stůl\nText\n- a\n  - b\n\n| R | V |\n|---|--:|\n| x | 1 |\n| y |\n\n```py\n<z>\n```\nkonec")
        self.assertEqual([b[0] for b in blocks], ["text", "table", "code", "text"])
        self.assertEqual(blocks[1][1], [["R", "V"], ["x", "1"], ["y", ""]])
        self.assertEqual(blocks[2][1], "<z>")
        self.assertIn("• a", blocks[0][1])

    def test_any_beginning_of_a_text_parses(self):
        text = "# A\n**b** `c`\n\n| a | b |\n|---|---|\n| 1 | 2 |\n```\nx\n```\n1. k"
        for n in range(len(text) + 1):
            markup.parse(text[:n])


class Toolbox(Scratch):
    def test_sync_follows_the_app_and_the_cubes(self):
        source, target = self.dir / "s", self.dir / "t"
        (source / "merici-kostka/scripts").mkdir(parents=True)
        (source / "a.txt").write_text("1")
        sizes = target / "merici-kostka/scripts/rozmery.json"
        toolbox.sync({"K1": {"edge": 99.9, "marker": 74.9}}, source, target)
        self.assertEqual(json.loads(sizes.read_text())["K1"]["edge"], 99.9)
        (source / "a.txt").write_text("2")
        (source / "b.txt").write_text("")
        toolbox.sync({}, source, target)
        self.assertEqual((target / "a.txt").read_text(), "2")
        self.assertFalse(sizes.exists())
        (source / "b.txt").unlink()
        toolbox.sync({}, source, target)
        self.assertFalse((target / "b.txt").exists())

    def test_status(self):
        status = toolbox.Status()
        self.assertFalse(status.ready)
        self.assertEqual(status.feed("::step Doing"), "Doing")
        for line in ("::ok claude /home/a b/claude", "::ok login", "::fail sandbox blocked", "noise", ""):
            status.feed(line)
        self.assertEqual((status.claude, status.details["sandbox"], status.ready), ("/home/a b/claude", "blocked", False))
        status.feed("::ok sandbox")
        self.assertTrue(status.ready)

    def test_shipped_toolbox_is_complete(self):
        for name in ("setup.sh", "run-agent.sh", "render.py", "warm-up.py", "requirements.txt", "merici-kostka/SKILL.md",
                     "merici-kostka/references/geometrie.md", "merici-kostka/scripts/kostka.py"):
            self.assertTrue((ROOT / "toolbox" / name).is_file(), name)
        self.assertFalse((ROOT / "toolbox/merici-kostka/scripts/rozmery.json").exists())


class Settings(Scratch):
    def test_round_trip_and_damage(self):
        path = self.dir / "a/settings.json"
        self.assertEqual(settings.load(path)["model"], "")
        settings.save({**settings.load(path), "model": "opus", "cubes": {"K1": {}}}, path)
        self.assertEqual(settings.load(path)["model"], "opus")
        path.write_text('{"cubes": 3}')
        self.assertEqual(settings.load(path)["cubes"], {})
        path.write_text("{")
        self.assertEqual(settings.load(path)["model"], "")
        settings.load(path)["cubes"]["K9"] = 1
        self.assertEqual(settings.DEFAULTS["cubes"], {})


class Packaging(unittest.TestCase):
    def test_every_module_is_installed(self):
        listed = (ROOT / "cubit/meson.build").read_text()
        for path in (ROOT / "cubit").glob("*.py"):
            self.assertIn(f"'{path.name}'", listed)

    def test_versions_agree(self):
        import cubit
        self.assertIn(f"version: '{cubit.__version__}'", (ROOT / "meson.build").read_text())
        self.assertIn(f'<release version="{cubit.__version__}"', (ROOT / "data/com.hawwwran.cubit.metainfo.xml").read_text())


if __name__ == "__main__":
    unittest.main()
