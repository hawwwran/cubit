import json
import os
import time
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cubit import agent, agents, claude, codex, host, markup, projects, settings, toolbox  # noqa: E402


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
        argv = claude.argv("/bin/claude", Path("/t"), Path("/v/python"), "opus", "s1")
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

    def test_codex_keeps_the_same_promise(self):
        argv = codex.argv("/bin/codex", Path("/t"), Path("/v/python"), "gpt", "s1")
        given = dict(a.split("=", 1) for flag, a in zip(argv, argv[1:]) if flag == "-c")
        self.assertEqual((given["sandbox_mode"], given["approval_policy"], given["web_search"]), ('"workspace-write"', '"never"', '"disabled"'))
        self.assertEqual((given["sandbox_workspace_write.network_access"], given["sandbox_workspace_write.writable_roots"]), ("false", "[]"))
        self.assertEqual((given["sandbox_workspace_write.exclude_slash_tmp"], given["sandbox_workspace_write.exclude_tmpdir_env_var"]), ("true", "true"))
        self.assertEqual((given["skills.include_instructions"], given["project_doc_max_bytes"], given["agents.enabled"]), ("false", "0", "false"))
        for name in ("apps", "plugins", "hooks", "browser_use", "computer_use"):
            self.assertEqual(given[f"features.{name}"], "false")
        for flag in ("--ignore-user-config", "--ignore-rules"):
            self.assertIn(flag, argv)
        self.assertFalse([a for a in argv if a.startswith("--dangerously") or a in ("--add-dir", "--trust", "--approve-for-me")])
        self.assertEqual(json.loads(given["developer_instructions"]), agent.instructions(Path("/t"), Path("/v/python"), "view_image"))
        self.assertEqual(argv[-5:], ["--model", "gpt", "resume", "s1", "-"])

    def test_codex_stream(self):
        parser = codex.Parser("/p")
        feed = lambda **event: parser.feed(json.dumps(event))  # noqa: E731
        self.assertEqual(feed(type="thread.started", thread_id="s"), [("session", "s")])
        command = {"type": "command_execution", "command": "/bin/bash -lc 'py cube.py detect /p/photos/a.jpg'"}
        self.assertEqual(feed(type="item.started", item=command), [("tool", "Looking for cubes in the photos", "Bash py cube.py detect photos/a.jpg")])
        self.assertEqual(feed(type="item.completed", item=command), [])
        self.assertEqual(feed(type="item.completed", item={"type": "agent_message", "text": "hi"}), [("text_start",), ("text", "hi"), ("activity", "Thinking")])
        self.assertEqual(feed(type="error", message="Reconnecting... 1/5"), [])
        self.assertEqual(feed(type="turn.failed", error={"message": "no"}), [("error", "no")])
        self.assertEqual(parser.feed("not json") + parser.feed("[1]") + parser.feed('{"type": "turn.failed"}'), [("error", "Codex reported an error")])

    def test_which_agent(self):
        found = lambda name: toolbox.Status(agent=name, path=f"/bin/{name}")  # noqa: E731
        defaults = settings.load(Path("/nowhere"))
        self.assertEqual(agents.program(defaults, None), ("claude", "claude"))
        self.assertEqual(agents.program(defaults, found("codex")), ("codex", "/bin/codex"))
        self.assertEqual(agents.program({**defaults, "agent": "codex"}, found("claude")), ("codex", "codex"))
        self.assertEqual(agents.program({**defaults, "agent": "codex", "codex_path": "/x"}, found("codex")), ("codex", "/x"))

    def test_question(self):
        ask = lambda text, **more: projects.split_question({"blocks": [{"t": "text", "text": "a?"}, {"t": "text", "text": text}, {"t": "tool", "text": "b"}], **more})  # noqa: E731
        self.assertEqual(ask("Done.\n\nHow thick is **the wall?**"), ("Done.", "How thick is **the wall?**"))
        self.assertEqual(ask("How thick?"), ("", "How thick?"))
        self.assertEqual(ask("How thick? I take 300."), ("How thick? I take 300.", ""))
        self.assertEqual(ask("Hi.\n\nWhich colour?\n\n- red\n- blue"), ("Hi.", "Which colour?\n\n- red\n- blue"))
        self.assertEqual(ask("Hi.\n\nPick one:\n1. red\n2. or blue?"), ("Hi.", "Pick one:\n1. red\n2. or blue?"))
        self.assertEqual(ask("What I made:\n- a plan")[1], "")
        self.assertEqual(ask("How thick?", stopped=True)[1], "")
        self.assertEqual(projects.split_question({"blocks": []}), ("", ""))
        offer = projects.split_answers
        self.assertEqual(offer("Which colour?\n\n- **red**, as now\n- blue"), ("Which colour?", ["red, as now", "blue"]))
        self.assertEqual(offer("How thick?"), ("How thick?", []))
        for text in ("Tell me:\n1. How high?\n2. Which colour?", "Which?\n- red\n  - dark\n- blue", "Which?\n- only"):
            self.assertEqual(offer(text), (text, []))

    def test_stream(self):
        parser = claude.Parser("/p")
        feed = lambda **event: parser.feed(json.dumps(event))  # noqa: E731
        self.assertEqual(feed(type="system", subtype="init", session_id="s"), [("session", "s")])
        feed(type="stream_event", event={"type": "message_start", "message": {"id": "m"}})
        self.assertEqual(feed(type="stream_event", event={"type": "content_block_start", "content_block": {"type": "text"}}), [("text_start",)])
        self.assertEqual(feed(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": "hi"}}), [("text", "hi")])
        self.assertEqual(feed(type="assistant", message={"id": "m", "content": [{"type": "text", "text": "hi"}]}), [])  # already streamed
        self.assertEqual(feed(type="assistant", message={"id": "n", "content": [{"type": "text", "text": "yo"}]}), [("text_start",), ("text", "yo")])
        self.assertEqual(feed(type="assistant", message={"id": "o", "content": [{"type": "tool_use", "name": "Bash", "input": {"command": "py cube.py detect /p/photos/a.jpg"}}]}),
                         [("tool", "Looking for cubes in the photos", "Bash py cube.py detect photos/a.jpg")])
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
        (source / "measuring-cube/scripts").mkdir(parents=True)
        (source / "a.txt").write_text("1")
        sizes = target / "measuring-cube/scripts/sizes.json"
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
        for line in ("::agent claude", "::ok agent /home/a b/claude", "::ok login", "::fail sandbox blocked", "noise", ""):
            status.feed(line)
        self.assertEqual((status.agent, status.path, status.details["sandbox"], status.ready), ("claude", "/home/a b/claude", "blocked", False))
        status.feed("::ok sandbox")
        self.assertTrue(status.ready)

    def skill(self, action, config, agent="claude"):
        script = self.dir / "toolbox/skill.sh"
        output = subprocess.run(["sh", str(script), action, agent], env={"PATH": os.environ["PATH"], "HOME": str(self.dir / "home"), **config},
                                capture_output=True, text=True, check=True).stdout
        status = toolbox.SkillStatus()
        for line in output.splitlines():
            status.feed(line)
        return status.state, status.account

    def test_skill_in_claude_code(self):
        toolbox.sync({}, ROOT / "toolbox", self.dir / "toolbox")
        for config, base in (({}, self.dir / "home/.claude"), ({"CLAUDE_CONFIG_DIR": str(self.dir / "my profile")}, self.dir / "my profile")):
            installed = base / "skills/measuring-cube"
            other = base / "skills/other/SKILL.md"
            other.parent.mkdir(parents=True)
            other.write_text("mine")
            self.assertEqual(self.skill("check", config), ("missing", False))
            self.assertEqual(self.skill("install", config), ("current", False))
            self.assertEqual(self.skill("check", config), ("current", False))
            (installed / "scripts/sizes.json").write_text("{}")  # the user's own, kept by an update
            (installed / "SKILL.md").write_text("old")
            (installed / "gone.md").write_text("from an old version")
            self.assertEqual(self.skill("check", config), ("outdated", False))
            self.assertEqual(self.skill("install", config), ("current", False))
            self.assertEqual((installed / "scripts/sizes.json").read_text(), "{}")
            self.assertFalse((installed / "gone.md").exists())
            self.assertEqual(other.read_text(), "mine")
            self.assertEqual(sorted(p.name for p in installed.parent.iterdir()), ["measuring-cube", "other"])

            account = base / "skills/synced/an account/measuring-cube"
            shutil.copytree(ROOT / "toolbox/measuring-cube", account)
            text = (account / "SKILL.md").read_text()
            (account / "SKILL.md").write_text(text.replace("name: measuring-cube", 'name: "measuring-cube"', 1))
            self.assertEqual(self.skill("check", config), ("current", False))
            (account / "SKILL.md").write_text("old")
            self.assertEqual(self.skill("check", config), ("current", True))

        toolbox.sync({"K1": {"edge": 99.9, "marker": 74.9}}, ROOT / "toolbox", self.dir / "toolbox")
        self.assertEqual(self.skill("check", {}), ("outdated", True))
        self.assertEqual(self.skill("install", {}), ("current", True))
        self.assertIn("99.9", (self.dir / "home/.claude/skills/measuring-cube/scripts/sizes.json").read_text())

    def test_skill_in_codex(self):
        toolbox.sync({}, ROOT / "toolbox", self.dir / "toolbox")
        for config, base in (({}, "home/.codex"), ({"CODEX_HOME": str(self.dir / "other")}, "other")):
            self.assertEqual(self.skill("check", config, "codex"), ("missing", False))
            self.assertEqual(self.skill("install", config, "codex"), ("current", False))
            self.assertTrue((self.dir / base / "skills/measuring-cube/SKILL.md").exists())
        self.assertEqual(self.skill("check", {}), ("missing", False))  # Claude Code's stays as it was

    def test_setup_takes_claude_first(self):
        def look(agent, claude_path, codex_path):
            out = subprocess.run(["sh", str(ROOT / "toolbox/setup.sh"), "check", str(self.dir / "data"), agent, claude_path, codex_path],
                                 env={"PATH": os.environ["PATH"], "HOME": str(self.dir)}, capture_output=True, text=True, check=True).stdout
            status = toolbox.Status()
            for line in out.splitlines():
                status.feed(line)
            return status.agent, status.path, status.checks["agent"] and status.checks["login"]
        fakes = [str(ROOT / "tests/fake-claude"), str(ROOT / "tests/fake-codex")]
        self.assertEqual(look("", *fakes), ("claude", fakes[0], True))
        self.assertEqual(look("", "/nowhere", fakes[1]), ("codex", fakes[1], True))
        self.assertEqual(look("codex", *fakes), ("codex", fakes[1], True))
        self.assertEqual(look("claude", "/nowhere", fakes[1]), ("claude", "", False))
        self.assertEqual(look("", "/nowhere", "/nowhere"), ("claude", "", False))

    def test_any_installed_solidcraft_is_used(self):
        home, bin_ = self.dir / "home", self.dir / "home/.local/bin"
        bin_.mkdir(parents=True)
        cli = bin_ / "solidcraft-cli"

        def used():
            return subprocess.run(["sh", str(ROOT / "toolbox/with-solidcraft.sh"), "sh", "-c", 'echo "$SOLIDCRAFT_CLI"'], text=True,
                                  env={"PATH": "/usr/bin:/bin", "HOME": str(home)}, capture_output=True, check=True, timeout=10).stdout.strip()

        def install(script):
            cli.write_text("#!/bin/sh\n" + script)
            cli.chmod(0o755)

        self.assertEqual(used(), "")
        install("exit 127")  # a wrapper whose AppImage is gone
        self.assertEqual(used(), "")
        install('[ "$1" = --version ] && echo solidcraft-cli 0.1.0')  # a plain program
        self.assertEqual(used(), str(cli))
        mounted = self.dir / "mounted/usr/bin/solidcraft-cli"
        mounted.parent.mkdir(parents=True)
        mounted.write_text("")
        mounted.chmod(0o755)
        install(f'[ "$1" = --version ] && exit; echo {self.dir}/mounted; echo $$ > {self.dir}/pid; exec sleep 60')  # an AppImage
        self.assertEqual(used(), str(mounted))
        pid = int((self.dir / "pid").read_text())
        for _try in range(40):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(.1)
        else:
            self.fail("the mount outlived the command")

    def test_every_package_is_pinned(self):
        lines = (ROOT / "toolbox/requirements.txt").read_text().splitlines()
        self.assertEqual([l for l in lines if l and not re.fullmatch(r"#.*|[a-z0-9-]+==[0-9.]+", l)], [])

    def test_shipped_toolbox_is_complete(self):
        for name in ("setup.sh", "skill.sh", "run-agent.sh", "with-solidcraft.sh", "render.py", "warm-up.py", "requirements.txt", "measuring-cube/SKILL.md",
                     "measuring-cube/references/geometry.md", "measuring-cube/scripts/cube.py"):
            self.assertTrue((ROOT / "toolbox" / name).is_file(), name)
        self.assertFalse((ROOT / "toolbox/measuring-cube/scripts/sizes.json").exists())


class Settings(Scratch):
    def test_round_trip_and_damage(self):
        path = self.dir / "a/settings.json"
        self.assertEqual(settings.load(path)["claude_model"], "")
        settings.save({**settings.load(path), "claude_model": "opus", "cubes": {"K1": {}}}, path)
        self.assertEqual(settings.load(path)["claude_model"], "opus")
        path.write_text('{"model": "sonnet"}')  # as 0.1.0 wrote it
        self.assertEqual(settings.load(path)["claude_model"], "sonnet")
        path.write_text('{"cubes": 3}')
        self.assertEqual(settings.load(path)["cubes"], {})
        path.write_text("{")
        self.assertEqual(settings.load(path)["claude_model"], "")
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
