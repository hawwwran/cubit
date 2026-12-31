import json
import os
import time
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cubit import agent, agents, archive, claude, codex, host, markup, mesh, projects, scene, settings, toolbox  # noqa: E402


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

    def test_models_for_the_photos(self):
        """Those that stand in them first, of each kind the newest."""
        p = projects.Store(self.dir).create("x")
        self.assertEqual(p.models(), [])
        for when, name in enumerate(("placed.3mf", "older.3mf", "newer.3MF", "plan.dxf", "part.stl")):
            (p.path / "results" / name).write_text("a")
            os.utime(p.path / "results" / name, (1000 + when, 1000 + when))
        (p.path / "work").mkdir(exist_ok=True)
        (p.path / "work/placed.3mf.placed.json").write_text("{}")
        self.assertEqual(p.models(), ["results/placed.3mf", "results/newer.3MF", "results/older.3mf"])

    def test_own_models(self):
        p = projects.Store(self.dir / "p").create("x")
        (p.path / "results/table.3mf").write_text("the agent's")
        (self.dir / "table.3mf").write_text("mine")
        (self.dir / "ship (1).STL").write_text("mine")
        self.assertEqual(p.add_model(self.dir / "table.3mf"), p.path / "models/table-2.3mf")
        self.assertEqual(p.add_model(self.dir / "ship (1).STL"), p.path / "models/ship _1_.STL")
        (p.path / "models/.123.3mf").write_text("half done")
        self.assertEqual(sorted(p.models()), ["models/table-2.3mf", "results/table.3mf"])
        self.assertEqual(list(p.results()), ["results/table.3mf"])
        (p.path / "models/ship _1_.STL.3mf").write_text("to show")
        (p.path / "work/ship _1_.STL.3mf.placed.json").write_text("{}")
        p.keep_stands("ship _1_.STL.3mf", {"": {}})
        p.keep_shown(["models/ship _1_.STL.3mf", "results/table.3mf"])
        ship = next(one for one in p.model_sets() if one.name == "ship _1_")
        self.assertEqual(ship, projects.ModelSet("ship _1_", "models/ship _1_.STL.3mf", ("models/ship _1_.STL.3mf", "models/ship _1_.STL"), True))
        p.remove_model(ship)
        self.assertEqual((p.models(), list((p.path / "work").iterdir()), p.stands("ship _1_.STL.3mf"), p.shown()), (["models/table-2.3mf", "results/table.3mf"], [], {}, ["results/table.3mf"]))
        self.assertFalse((p.path / "models/ship _1_.STL").exists())

    def test_a_model_in_all_its_formats(self):
        p = projects.Store(self.dir / "p").create("x")
        for name in ("shelf.3mf", "shelf.stl", "shelf.STEP", "shelf.png", "bracket.step", "Other.3mf", "part/shelf.3mf"):
            (p.path / "results" / name).parent.mkdir(exist_ok=True)
            (p.path / "results" / name).write_text(name)
        (self.dir / "shelf.3mf").write_text("mine")
        p.add_model(self.dir / "shelf.3mf")
        sets = p.model_sets()
        self.assertEqual(sorted(one.shown for one in sets if one.shown), sorted(p.models()))
        self.assertEqual([one.shown for one in sets if one.shown], p.models())  # those that can be shown first, as `models` has them
        by_files = {one.files: one for one in sets}
        shelf = by_files[("results/shelf.3mf", "results/shelf.STEP", "results/shelf.stl")]
        self.assertEqual((shelf.name, shelf.own), ("shelf", False))
        self.assertEqual((sets[-1].name, sets[-1].shown, sets[-1].files), ("bracket", "", ("results/bracket.step",)))
        self.assertEqual(len(sets), 5)  # the one in a folder and the user's are their own
        # what is looked at in 3D: the 3MF, else what one can be made of, the exact kind first
        self.assertEqual((shelf.viewed, sets[-1].viewed), ("results/shelf.3mf", "results/bracket.step"))
        self.assertEqual([projects.ModelSet("x", "", files, False).viewed for files in (("r/x.obj", "r/x.STP"), ("r/x.glb", "r/x.sc"), ("r/x.dxf",))], ["r/x.STP", "r/x.sc", ""])
        made, before = p.preview_folder("results/bracket.step"), p.models()
        made.mkdir(parents=True)
        (made / "1-2.3mf").write_text("to look at")
        self.assertEqual((made.parent.parent, p.models(), p.preview_folder("results/bracket.step")), (p.path, before, made))
        self.assertNotEqual(p.preview_folder("results/shelf.stl"), made)
        p.remove_model(shelf)  # also an agent's, with all its formats; its picture stays
        self.assertEqual(sorted(name for name in p.results() if "shelf" in name), ["results/part/shelf.3mf", "results/shelf.png"])
        p.remove_model(sets[-1])
        self.assertEqual((len(p.model_sets()), made.exists()), (3, False))

    def test_a_model_of_another_kind_to_look_at(self):
        from unittest import mock
        from cubit import importing
        p = projects.Store(self.dir / "p").create("x")
        step = p.path / "results/bracket.step"
        step.write_text("ISO-10303-21;")
        said = []
        importing.preview(p, p.path / "results/none.step", lambda *told: said.append(told))
        importing.preview(p, self.dir / "elsewhere.step", lambda *told: said.append(told))
        self.assertEqual([shown for shown, _trouble in said], [None, None])
        about = step.stat()
        kept = p.preview_folder("results/bracket.step") / f"{about.st_mtime_ns}-{about.st_size}.3mf"
        kept.parent.mkdir(parents=True)
        kept.write_text("made before")
        importing.preview(p, step, lambda *told: said.append(told))  # as long as the model is the same, it is not made again
        self.assertEqual(said[-1], (kept, ""))
        self.assertNotIn(".previews", {path.relative_to(p.path).parts[0] for path, _parts in archive._files(p.path)})  # nor does it leave with the project
        step.write_text("ISO-10303-21; another")  # asked for twice while it is being made: made once, and both are told
        asked = []
        with mock.patch.object(importing, "venv_python", return_value=self.dir), mock.patch.object(importing, "_to_3mf", lambda *call: asked.append(call)):
            for _asker in range(2):
                importing.preview(p, step, lambda *told: said.append(told))
        self.assertEqual(len(asked), 1)
        made, tell = asked[0][2:]
        made.write_text("made now")
        tell(made, "")
        self.assertEqual(said[-2:], [(made, ""), (made, "")])
        importing.preview(p, step, lambda *told: said.append(told))
        self.assertEqual((len(said), said[-1]), (6, (made, "")))

    def test_a_photo_is_deleted(self):
        p = projects.Store(self.dir / "p").create("x")
        for name in "abc":
            (p.path / f"photos/{name}.jpg").write_text(name)
        end = lambda *photos: {"seen": {f"photos/{photo}.jpg": [1., 2., 3.] for photo in photos}}  # noqa: E731
        p.keep_measurements([{"kind": "distance", "ends": [end("a", "b"), end("a")]}, {"kind": "distance", "ends": [end("b"), end("b", "c")]}, {"kind": "height", "ends": [end("c"), end("c")]}])
        self.assertEqual(projects.measured_in(p.measurements()[0]), ["photos/a.jpg", "photos/b.jpg", "photos/a.jpg"])
        self.assertEqual([projects.measured_in(broken) for broken in ({}, {"ends": 1}, {"ends": [1, {"seen": 2}]})], [[], [], []])
        p.keep_stands("box.3mf", {"": {"at": 1}, "photos/a.jpg": {"at": 2}, "photos/c.jpg": {"at": 3}})
        p.append({"role": "user", "text": "Measure it", "photos": ["photos/a.jpg", "photos/b.jpg"]})
        p.remove_photo("photos/c.jpg")  # the agent never had it
        self.assertEqual((p.photos(), p.gone(), [one["kind"] for one in p.measurements()]), (["photos/a.jpg", "photos/b.jpg"], [], ["distance"]))
        p.remove_photo("photos/a.jpg")
        self.assertEqual((p.photos(), p.gone(), p.measurements(), p.stands("box.3mf")), (["photos/b.jpg"], ["photos/a.jpg"], [], {"": {"at": 1}}))
        again = projects.Store(self.dir / "p").list()[0]
        self.assertEqual((again.take_gone(), again.take_gone(), projects.Store(self.dir / "p").list()[0].gone()), (["photos/a.jpg"], [], []))
        told = agent.prompt("And now?", [], (), gone=["photos/a.jpg"])
        self.assertIn("deleted these photos from the project", told)
        self.assertIn("- photos/a.jpg", told)
        self.assertIn("[deleted photo photos/a.jpg]", agent.prompt("next", [], [{"role": "user", "text": "And now?", "gone": ["photos/a.jpg"]}]))
        self.assertNotIn("deleted", agent.prompt("And now?", []))

    def test_what_the_photos_are_good_for_is_kept_for_these_photos(self):
        p = projects.Store(self.dir / "p").create("x")
        (p.path / "photos/a.jpg").write_text("a")
        p.append({"role": "user", "text": "", "photos": ["photos/a.jpg"]})
        self.assertEqual(p.photos_level(), "")
        p.keep_photos_level("bad")
        self.assertEqual(projects.Store(self.dir / "p").list()[0].photos_level(), "bad")
        (p.path / "photos/b.jpg").write_text("b")
        p.append({"role": "user", "text": "", "photos": ["photos/b.jpg"]})
        self.assertEqual(p.photos_level(), "")
        p.extra["set"] = {"photos": p.photos(), "level": "great"}
        self.assertEqual(p.photos_level(), "")

    def test_marked_places(self):
        pins = [projects.Pin("photos/a.jpg", .25, .5), projects.Pin("photos/b.jpg", 1, 0, "results/x.3mf")]
        message = {"role": "user", "text": "Is 2 right?", "photos": [], "pins": [pin._asdict() for pin in pins]}
        project = projects.Store(self.dir / "p").create("Room")
        project.append(message)
        self.assertEqual(projects.pins_of(project.messages()[0]), pins)
        self.assertEqual(projects.pins_of({"role": "user"}), [])
        told = agent.prompt("Is 2 right?", [], (), pins)
        self.assertIn("1. photos/a.jpg at x 0.2500, y 0.5000\n2. photos/b.jpg at x 1.0000, y 0.0000, with the model results/x.3mf", told)
        self.assertTrue(told.endswith("Is 2 right?"))
        self.assertIn("marked places", agent.prompt("", [], (), pins))
        self.assertIn("[mark 2. photos/b.jpg", agent.prompt("next", [], [message]))

    def test_measurements_go_with_a_message(self):
        sizes = [projects.Size(1, "distance", "620 ± 3 mm", ({"photos/a.jpg": (10., 20.), "photos/b.jpg": (30., 40.)}, {"photos/a.jpg": (50., 60.)}))]
        message = json.loads(json.dumps({"role": "user", "text": "Fit it there", "sizes": [size._asdict() for size in sizes]}))
        self.assertEqual(projects.sizes_of(message), sizes)
        line = "1. distance 620 ± 3 mm; its places: photos/a.jpg (10, 20), photos/b.jpg (30, 40) / photos/a.jpg (50, 60)"
        self.assertIn(line, agent.prompt("Fit it there", [], (), (), sizes))
        self.assertIn(line, agent.prompt("And now?", [], [message]))
        named = projects.Size(2, "height", "90 mm", ({"photos/a.jpg": (1., 2.)},), "Door")
        self.assertEqual(projects.sizes_of({"sizes": [json.loads(json.dumps(named._asdict()))]}), [named])
        self.assertIn('2. height 90 mm, named "Door"; its places: photos/a.jpg (1, 2)', agent.prompt("x", [], (), (), [named]))

    def test_the_grade_of_a_photo(self):
        from cubit.quality import Quality
        checks = {"faces": {"score": 3, "value": 1}, "size": {"score": 6, "value": 21}, "light": {"score": 10, "value": 180}, "new": {"score": 1, "value": 0}}
        bad = Quality.read({"score": 3, "use": False, "checks": checks})
        self.assertEqual((bad.level, [(row.level, bool(row.tip)) for row in bad.rows()]), ("bad", [("bad", True), ("fair", True), ("good", False)]))
        self.assertEqual([Quality.read({"score": n, "use": True, "checks": {}}).level for n in (4, 6, 7, 10)], ["fair", "fair", "good", "good"])
        none = Quality.read({"score": 1, "use": False, "checks": {"cube": {"score": 1, "value": 0}}})
        self.assertNotEqual(none.verdict, bad.verdict)
        for data in (None, {}, {"score": "x", "use": True, "checks": {}}):
            self.assertIsNone(Quality.read(data))

    def test_what_the_photos_are_good_for_together(self):
        from cubit.detect import Found
        from cubit.quality import Quality, advice

        def photo(score, eye=(0., -500., 300.), cube="K1"):
            checks = {"sharp": {"score": score, "value": 1}} if cube else {"cube": {"score": 1, "value": 0}}
            return Found([cube] if cube else [], Quality.read({"score": score, "use": score >= 4, "checks": checks}), {cube: eye} if cube else {})
        front, side, near = photo(9), photo(9, (500., 0., 300.)), photo(9, (30., -500., 300.))
        self.assertEqual([advice(found) for found in ([], [None], [Found(["K1"], None, {})])], [None] * 3)
        self.assertEqual(advice([photo(1, cube="")]).level, "bad")
        self.assertEqual((advice([photo(2)]).level, len(advice([photo(2)]).tips)), ("bad", 1))
        alone = advice([front, photo(2), photo(1, cube="")])
        self.assertEqual((alone.level, len(alone.tips)), ("fair", 3))
        self.assertTrue("red" in alone.tips[1] and "(1)" in alone.tips[2])
        self.assertEqual((advice([front, near]).level, advice([front, photo(9, cube="K2")]).level), ("fair", "fair"))
        self.assertNotEqual(advice([front, near]).title, advice([front, photo(9, cube="K2")]).title)
        good = advice([front, None, side, photo(5, (-500., 0., 300.))])
        self.assertEqual((good.level, "3" in good.title, "orange" in good.tips[-1]), ("good", True, True))

    def test_where_models_were_put(self):
        store = projects.Store(self.dir / "p")
        project = store.create("Room")
        self.assertEqual(project.stands("a.3mf"), {})
        project.keep_stands("a.3mf", {"photos/a.jpg": [1., 2., 3., 4.]})
        project.keep_stands("b.3mf", {})
        again = store.load(project.path)
        self.assertEqual((again.stands("a.3mf"), again.stands("b.3mf")), ({"photos/a.jpg": [1., 2., 3., 4.]}, {}))
        self.assertEqual((again.has_stand("photos/a.jpg"), again.has_stand("photos/b.jpg"), again.zero("photos/a.jpg")), (True, False, ""))
        again.keep_zero("photos/a.jpg", "K2")
        self.assertEqual(store.load(project.path).zero("photos/a.jpg"), "K2")
        again.extra["stands"] = again.extra["zeros"] = [1]
        self.assertEqual((again.stands("a.3mf"), again.has_stand("photos/a.jpg"), again.zero("photos/a.jpg")), ({}, False, ""))

    def test_photos_in_the_order_of_the_chat(self):
        project = projects.Store(self.dir).create("Order")
        for name in ("photos/a.jpg", "photos/b.jpg", "photos/c.jpg", "results/p.png", "results/m.3mf"):
            (project.path / name).write_bytes(b"x")
        project.append({"role": "user", "text": "", "photos": ["photos/c.jpg", "photos/gone.jpg"]})
        project.append({"role": "assistant", "blocks": [], "files": ["results/p.png", "results/m.3mf"]})
        project.append({"role": "user", "text": "", "photos": ["photos/a.jpg", "photos/c.jpg"]})
        self.assertEqual(project.photos(), ["photos/c.jpg", "photos/a.jpg", "photos/b.jpg"])
        self.assertEqual(project.pictures(), ["results/p.png"])

    def test_dropped_files(self):
        (self.dir / "a.JPG").touch()
        (self.dir / "b.txt").touch()
        photos, other = projects.photo_paths([self.dir, self.dir / "b.txt"])
        self.assertEqual([p.name for p in photos], ["a.JPG"])
        self.assertEqual([p.name for p in other], ["b.txt"])


class Archive(Scratch):
    def project(self):
        project = projects.Store(self.dir / "p").create("Kuchyňský stůl")
        for name, content in (("photos/a.jpg", b"photo"), ("results/table.3mf", b"model"), ("work/notes/plan.txt", b"plan"), (".scene.json", b"{}"),
                              ("work/.claude/settings.json", b"{}"), ("work/CLAUDE.md", b"do this"), (".claude/settings.json", b"{}"), ("stray.txt", b"x")):
            (project.path / name).parent.mkdir(parents=True, exist_ok=True)
            (project.path / name).write_bytes(content)
        (project.path / "photos" / "link.jpg").symlink_to("/etc/hostname")
        project.session, project.extra = "s1", {"measurements": [{"kind": "distance", "ends": []}]}
        project.append({"role": "user", "text": "hi", "photos": ["photos/a.jpg"]})
        return project

    def test_odd_values_do_not_come_in_and_old_photos_go_out(self):
        project = self.project()
        os.utime(project.path / "photos" / "a.jpg", (0, 0))
        project.append({"role": "assistant", "blocks": [{"t": "text", "text": "ok"}, {"t": 1}, "x"], "ts": "soon", "seconds": [1], "error": 5})
        project.append({"role": "system", "text": "x"})
        for bare in ("user", "assistant"):
            with open(project.path / "chat.jsonl", "a") as chat:
                chat.write(json.dumps({"role": bare}) + "\n")
        project.append({"role": "user", "text": "pins", "pins": [{"photo": "photos/a.jpg"}, {"photo": "photos/a.jpg", "x": 1, "y": 2}],
                        "sizes": [{"number": "x", "kind": "distance", "text": "1", "places": []}]})
        end = {"on": None, "apart": False, "guessed": False, "sure": True}
        project.extra["measurements"] = [{"kind": "distance", "text": "1", "hidden": False, "ends": [{**end, "seen": {"photos/a.jpg": [1, 2, 3]}}]},
                                         {"kind": "distance", "text": "2", "hidden": False, "ends": [{**end, "seen": {"../../x.jpg": [1, 2, 3]}}]}, "x"]
        project.save()
        about = json.loads((project.path / "project.json").read_text())
        (project.path / "project.json").write_text(json.dumps({**about, "updated": "x", "created": 1e30, "agent": 7, "waiting": "yes"}))
        packed = self.dir / "odd.cubit.zip"
        archive.pack(project, packed)
        back = archive.unpack(packed, projects.Store(self.dir / "q"))
        self.assertEqual((back.updated, back.created, back.agent, back.waiting), (0., 0., "claude", False))
        self.assertEqual([(m["role"], m["ts"]) for m in back.messages()], [("user", 0.), ("assistant", 0.), ("user", 0.), ("assistant", 0.), ("user", 0.)])
        self.assertEqual((back.messages()[2], back.messages()[3]), ({"role": "user", "text": "", "photos": [], "ts": 0.}, {"role": "assistant", "blocks": [], "files": [], "error": "", "ts": 0.}))
        self.assertEqual((len(back.messages()[4]["pins"]), back.messages()[4]["sizes"]), (1, []))
        self.assertEqual([one["text"] for one in back.measurements()], ["1"])
        last = back.messages()[1]
        self.assertEqual((last["blocks"], last["seconds"], last["error"]), ([{"t": "text", "text": "ok"}], 0., ""))

    def test_a_project_comes_back_as_it_was(self):
        project = self.project()
        packed = self.dir / archive.file_name(project)
        archive.pack(project, packed)
        self.assertEqual(packed.name, "kuchynsky-stul.cubit.zip")
        with zipfile.ZipFile(packed) as inside:
            self.assertEqual(sorted(inside.namelist()), [".scene.json", "chat.jsonl", "photos/a.jpg", "project.json", "results/table.3mf", "work/notes/plan.txt"])
        store = projects.Store(self.dir / "elsewhere")
        again = archive.unpack(packed, store)
        self.assertEqual((again.name, again.session, again.measurements(), again.photos(), again.models()), ("Kuchyňský stůl", "", [{"kind": "distance", "ends": []}], ["photos/a.jpg"], ["results/table.3mf"]))
        self.assertEqual(((again.path / "work/notes/plan.txt").read_bytes(), again.messages()[0]["text"]), (b"plan", "hi"))
        self.assertNotEqual(again.id, project.id)
        self.assertEqual([p.id for p in store.list()], [again.id])
        self.assertEqual(sorted(p.name for p in store.root.iterdir()), [again.id])

    def test_only_what_a_project_is_made_of_is_taken_in(self):
        packed = self.dir / "evil.zip"
        chat = [{"role": "user", "text": "a", "photos": ["photos/a.jpg", "../../secret.jpg", "/etc/passwd"], "pins": [{"photo": "../x.jpg", "x": 1, "y": 1}, {"photo": "photos/a.jpg", "x": 1, "y": 1}],
                 "sizes": [{"number": 1, "kind": "distance", "text": "1 mm", "places": [{"/etc/passwd": [1, 2]}]}]}, {"role": "assistant", "files": "results/x.png"}]
        with zipfile.ZipFile(packed, "w") as inside:
            inside.writestr("project.json", json.dumps({"name": "Evil", "session": "theirs", "agent": "codex"}))
            inside.writestr("chat.jsonl", "".join(json.dumps(message) + "\n" for message in chat) + "not json\n")
            for name in ("../outside.txt", "/tmp/absolute.txt", "photos/../../up.txt", "photos/a.jpg", "work/.claude/settings.json", "work/AGENTS.md", "CLAUDE.md", ".mcp.json",
                         "other/file.txt", "photos\\..\\x.jpg", "models/part.step"):
                inside.writestr(name, "x")
            link = zipfile.ZipInfo("photos/link.jpg")
            link.external_attr = 0o120777 << 16
            inside.writestr(link, "/etc/hostname")
        store = projects.Store(self.dir / "p")
        project = archive.unpack(packed, store)
        files = sorted(str(path.relative_to(project.path)) for path in project.path.rglob("*") if path.is_file())
        self.assertEqual(files, ["chat.jsonl", "models/part.step", "photos/a.jpg", "project.json"])
        self.assertEqual(sorted(path.name for path in self.dir.iterdir()), ["evil.zip", "p"])
        self.assertEqual((project.session, project.agent), ("", "codex"))
        first, second = project.messages()
        self.assertEqual((first["photos"], first["pins"], first["sizes"], second["files"]), (["photos/a.jpg"], [{"photo": "photos/a.jpg", "x": 1, "y": 1}], [], []))

    def test_a_project_zipped_by_hand(self):
        packed = self.dir / "by hand.zip"
        with zipfile.ZipFile(packed, "w") as inside:
            inside.writestr("table-1a2b3c/project.json", json.dumps({"created": 5}))
            inside.writestr("table-1a2b3c/photos/a.jpg", "x")
        project = archive.unpack(packed, projects.Store(self.dir / "p"))
        self.assertEqual((project.name, project.created, project.photos()), ("by hand", 5, ["photos/a.jpg"]))

    def test_what_is_no_project(self):
        store = projects.Store(self.dir / "p")
        (self.dir / "text.zip").write_text("no zip at all")
        with zipfile.ZipFile(self.dir / "photos.zip", "w") as inside:
            inside.writestr("photos/a.jpg", "x")
        with zipfile.ZipFile(self.dir / "list.zip", "w") as inside:
            inside.writestr("project.json", "[1, 2]")
        with zipfile.ZipFile(self.dir / "broken.zip", "w") as inside:
            inside.writestr("project.json", "{")
        for name in ("text.zip", "photos.zip", "list.zip", "broken.zip", "missing.zip"):
            with self.assertRaises(archive.Unfit, msg=name):
                archive.unpack(self.dir / name, store)
        self.assertEqual(list(store.root.iterdir()) if store.root.is_dir() else [], [])


class Agent(unittest.TestCase):
    def test_command_line_keeps_the_promise(self):
        argv = claude.argv("/bin/claude", Path("/t"), Path("/v/python"), "opus", "s1")
        given = dict(zip(argv, argv[1:]))
        sandbox = json.loads(argv[3])["sandbox"]
        self.assertTrue(sandbox["enabled"] and sandbox["failIfUnavailable"] and sandbox["network"]["strictAllowlist"])
        self.assertFalse(sandbox["allowUnsandboxedCommands"])
        self.assertEqual(sandbox["network"]["allowedDomains"], [])
        self.assertEqual((given["--setting-sources"], given["--permission-mode"], given["--permission-prompts"]), ("", "acceptEdits", "none"))
        self.assertFalse({"--allowedTools", "--settings", "--dangerously-skip-permissions"} & set(argv))  # run-claude.sh adds the first two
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


class Models(Scratch):
    CORNERS = [(x, y, z) for z in (0, 1) for y in (0, 1) for x in (0, 1)]
    SIDES = ["0 2 3", "0 3 1", "4 5 7", "4 7 6", "0 1 5", "0 5 4", "2 6 7", "2 7 3", "0 4 6", "0 6 2", "1 3 7", "1 7 5"]

    def box(self, number, more="", side=""):
        points = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in self.CORNERS)
        faces = "".join('<triangle v1="{}" v2="{}" v3="{}"{}/>'.format(*s.split(), side if i == 0 else "") for i, s in enumerate(self.SIDES))
        return f'<object id="{number}" {more}><mesh><vertices>{points}</vertices><triangles>{faces}</triangles></mesh></object>'

    def write(self, resources, build, unit="millimeter", **others):
        path = self.dir / "a.3mf"
        types = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
        with zipfile.ZipFile(path, "w") as package:
            package.writestr("_rels/.rels", f'<Relationships><Relationship Target="/3D/m.model" Type="{types}"/>'
                                            '<Relationship Target="/t.png" Type="http://x/metadata/thumbnail"/></Relationships>')
            package.writestr("3D/m.model", f'<model unit="{unit}" xmlns:m="m" xmlns:p="p"><resources>{resources}</resources><build>{build}</build></model>')
            for name, content in others.items():
                package.writestr(name.replace("__", "/") + (".png" if name == "t" else ".model"), content)
        return path

    def test_sizes_places_and_edges(self):
        model = mesh.load(self.write(self.box(1), '<item objectid="1"/><item objectid="1" transform="2 0 0 0 1 0 0 0 1 3 0 0"/>', "inch"))
        self.assertEqual([round(s, 3) for s in model.size], [127, 25.4, 25.4])
        self.assertEqual((len(model.points), len(model.normals), len(model.colors)), (2 * 12 * 9,) * 3)
        self.assertEqual(len(model.edges), 2 * 12 * 6)  # not the diagonals of the sides
        self.assertEqual(set(zip(*[iter(model.colors)] * 3)), {mesh.DEFAULT_COLOR})

    def test_a_curve_has_no_edges_inside(self):
        import math
        ring = [(math.cos(a * math.pi / 18), math.sin(a * math.pi / 18), z) for a in range(36) for z in (0, 1)]
        points = "".join('<vertex x="{}" y="{}" z="{}"/>'.format(*p) for p in ring)
        faces = "".join(f'<triangle v1="{a}" v2="{(a + 2) % 72}" v3="{a + 1}"/><triangle v1="{a + 1}" v2="{(a + 2) % 72}" v3="{(a + 3) % 72}"/>' for a in range(0, 72, 2))
        model = mesh.load(self.write(f'<object id="1"><mesh><vertices>{points}</vertices><triangles>{faces}</triangles></mesh></object>', '<item objectid="1"/>'))
        self.assertEqual(len(model.edges) // 6, 72)  # the two rims

    def test_colors(self):
        look = '<basematerials id="5"><base name="a" displaycolor="#102030"/><base name="b" displaycolor="#FF0000FF"/></basematerials>' \
               '<m:colorgroup id="6"><m:color color="#00FF00"/><m:color color="#0000FF"/></m:colorgroup>'
        colors = lambda more, side: list(zip(*[iter(mesh.load(self.write(look + self.box(1, more, side), '<item objectid="1"/>')).colors)] * 3))  # noqa: E731
        found = colors('pid="5" pindex="0"', ' pid="5" p1="1"')
        self.assertEqual((found[0], found[3]), ((255, 0, 0), (16, 32, 48)))
        self.assertEqual(colors('pid="5"', ' pid="6" p1="0" p2="1" p3="0"')[:4], [(0, 255, 0), (0, 0, 255), (0, 255, 0), (16, 32, 48)])
        self.assertEqual(colors("", ' pid="99" p1="0"')[0], mesh.DEFAULT_COLOR)

    def test_components_in_another_part(self):
        other = f"<model><resources>{self.box(7)}</resources></model>"
        whole = '<object id="1"><components><component p:path="/3D/o.model" objectid="7" transform="1 0 0 0 1 0 0 0 1 0 0 5"/></components></object>'
        model = mesh.load(self.write(whole, '<item objectid="1" transform="0 1 0 -1 0 0 0 0 2 10 0 0"/>', **{"3D__o": other}))
        self.assertEqual((model.low, model.high), ([9, 0, 10], [10, 1, 12]))

    def test_damaged_files(self):
        self.assertEqual(mesh.thumbnail(self.write("", "", t=b"picture")), b"picture")
        self.assertIsNone(mesh.thumbnail(self.write("", "")))
        loop = '<object id="1"><components><component objectid="1"/></components></object>'
        bad = '<object id="1"><mesh><vertices/><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh></object>'
        for resources, build in (("", ""), ("", '<item objectid="1"/>'), (loop, '<item objectid="1"/>'), (bad, '<item objectid="1"/>'), ("<vertex/>", "")):
            with self.assertRaises(mesh.Unreadable):
                mesh.load(self.write(resources, build))
        path = self.dir / "b.3mf"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as package:
            package.writestr("_rels/.rels", "<Relationships>" + "x" * 500 + "</Relationships>")
        packed = bytearray(path.read_bytes())
        packed[41:44] = b"\xff\xff\xff"  # inside the compressed data
        path.write_bytes(packed)
        self.assertIsNone(mesh.thumbnail(path))
        with self.assertRaises(mesh.Unreadable):
            mesh.load(path)
        path.write_text("no")
        self.assertIsNone(mesh.thumbnail(path))
        with self.assertRaises(mesh.Unreadable):
            mesh.load(path)

    def test_the_whole_model_is_in_view(self):
        camera = scene.Camera([0, 0, 0], [100, 20, 5])
        for width, height in ((800, 600), (300, 900)):
            for _step in range(12):
                camera.turn(.7, .4)
                view, projection = camera.matrices(width, height)
                times = lambda m, v: [sum(m[c * 4 + r] * v[c] for c in range(4)) for r in range(4)]  # noqa: E731
                for x in (0, 100):
                    for y in (0, 20):
                        for z in (0, 5):
                            out = times(projection, times(view, (x, y, z, 1)))
                            self.assertLess(max(map(abs, out[:3])), out[3])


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
        for name in ("setup.sh", "skill.sh", "run-agent.sh", "run-claude.sh", "sandbox.sh", "confine.py", "confined-shell.sh", "with-solidcraft.sh", "render.py", "warm-up.py", "requirements.txt", "measuring-cube/SKILL.md",
                     "measuring-cube/references/geometry.md", "measuring-cube/scripts/cube.py", "measuring-cube/scripts/scene.py"):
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
