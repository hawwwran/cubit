import hashlib
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cubit import mesh, moving, placing, scene, turning  # noqa: E402
from cubit.shapes import add, cross, dot, unit  # noqa: E402

LEVEL = (1., 0., 0.), (0., 1., 0.), (0., 0., 1.)


def camera(eye=(900., -1200., 1100.), target=(20., 30., 0.), bend=0.):
    ahead = unit(add(target, eye, -1))
    right = unit(cross(ahead, (0., 0., 1.)))
    turn = right, cross(ahead, right), ahead
    return placing.Camera((4000., 3000.), 2700., bend, turn, tuple(-dot(row, eye) for row in turn))


def cube(x=0., y=0., z=0., doubtful=False, spread=0.):
    return placing.Cube((x, y, z), 30., 100., doubtful, (z - spread, z + spread))


def seen(camera, point):
    """In pixels of the photo from its corner, the way cube.py has it."""
    x, y, z = add(tuple(dot(row, point) for row in camera.turn), camera.shift)
    x, y = x / z, y / z
    bent = 1 + camera.bend * (x * x + y * y)
    return camera.size[0] / 2 + camera.focus * bent * x, camera.size[1] / 2 + camera.focus * bent * y


class Placing(unittest.TestCase):
    def test_the_scene_agrees_with_the_photo(self):
        frame, (width, height) = (-300., 40., 1600., 1200.), (900, 700)
        view = placing.View(camera(), frame, (-100, -100, 0), (100, 100, 200))
        look, (sight, projection) = view.look(), view.matrices(width, height)
        for point in ((0., 0., 0.), (100., -100., 200.), (-70., 20., 90.)):
            x, y = (o + p * .4 for o, p in zip(frame, seen(view.camera, point)))
            for a, b in zip(look.project(point), (x, y)):
                self.assertAlmostEqual(a, b, 6)
            p = (*point, 1.)
            at = [sum(sight[c * 4 + r] * p[c] for c in range(4)) for r in range(4)]
            out = [sum(projection[c * 4 + r] * at[c] for c in range(4)) for r in range(4)]
            self.assertAlmostEqual((out[0] / out[3] + 1) * width / 2, x, 6)
            self.assertAlmostEqual((1 - out[1] / out[3]) * height / 2, y, 6)
            self.assertLess(abs(out[2] / out[3]), 1)

    def test_lines_go_through_the_lens_like_the_model(self):
        for bend in (.03, -.05):
            c = camera(eye=(500., -700., 600.), target=(20., 330., 0.), bend=bend)._replace(middle=(12., -7.))
            look = placing.View(c, (0., 0., 4000., 3000.), (-100, -100, 0), (100, 100, 200)).look()
            a, b = (-600., -100., 0.), (600., -40., 30.)
            line = look.line((a, b))
            self.assertEqual(len(line), 1)
            for share in (0., .2, .5, .8, 1.):
                place = add(a, add(b, a, -1), share)
                x, y = seen(c, place)
                x, y = x + 12, y - 7
                self.assertLess(math.dist(look.project(place), (x, y)), 1e-6)
                self.assertLess(math.dist([p + .5 for p in c.spot(place)], (x, y)), 1e-6)
                self.assertLess(min(turning.from_line((x, y), p, q) for p, q in zip(line[0], line[0][1:])), .5)
                self.assertLess(math.dist(look.onto(x, y, (0., 0., 1.), place), place), 1e-6)
                self.assertLess(math.dist(c.ground(c.spot(place), place[2]), place), 1e-6)

    def test_places_on_the_ground(self):
        c = camera()
        foot = 120., -340., 0.
        for a, b in zip(c.ground(c.spot(foot)), foot):
            self.assertAlmostEqual(a, b, 6)
        level = camera(eye=(0., -1000., 200.), target=(0., 0., 200.))
        self.assertIsNone(level.ground((2000., 1499.)))  # the horizon
        self.assertIsNone(level.ground((2000., 100.)))
        self.assertIsNotNone(level.ground((2000., 2500.)))
        self.assertIsNone(camera(eye=(0., -500., -300.), target=(0., 0., 0.)).ground((2000., 1500.)))  # from below

    def test_what_the_script_says_about_a_photo(self):
        c = camera()
        data = {"size": c.size, "f": c.focus, "k1": 0, "R": c.turn, "t": c.shift}
        shot = placing.Shot.read(json.dumps([{"photo": "a", "camera": data, "shaken": [data] * 3, "doubtful": True, "cubes": {}}]))
        self.assertEqual((shot.camera.size, len(shot.others), shot.doubtful), ((4000., 3000.), 3, True))
        self.assertIsNone(placing.Shot.read('[{"photo": "a", "camera": null}]').camera)
        for text in ("", "[]", "{}", '[{"camera": 5}]'):
            self.assertIsNone(placing.Shot.read(text), text)

    def test_height_zero(self):
        c = camera()
        shot = placing.Shot(c, (c, c), False, {"K1": cube(), "K2": cube(300., 50., -200., spread=5.), "K3": cube(-200., 0., -205.), "K4": cube(0., 400., -400., doubtful=True)})
        self.assertEqual(shot.lowest(), "K2")  # as low as K3 and clearer; K4 may be anywhere
        self.assertEqual(shot._replace(cubes={"K4": shot.cubes["K4"]}).lowest(), "K4")
        table = shot.on("K2")
        for a, b in zip(table.camera.ground(c.spot((300., 50., -200.))), (300., 50., 0.)):
            self.assertAlmostEqual(a, b, 6)
        self.assertEqual([round(o.eye[2] - c.eye[2]) for o in table.others], [205, 195])
        self.assertEqual((table.doubtful, shot.on("K4").doubtful, shot.on("K1").camera), (False, True, c))

    def test_the_grid_is_under_it_all(self):
        for half in (10., 400., 30000.):
            shape = [(-half, -half, 5.), (half, half, 5.)]
            lines = placing.grid(-3., shape, cube(700., 0.).corners(0.))
            self.assertLess(len(lines), 26)
            self.assertEqual({p[2] for line in lines for p in line}, {-3.})
            for i, far in ((0, max(half, 700.)), (1, half)):
                self.assertGreater(max(p[i] for line in lines for p in line), far)
                self.assertLess(min(p[i] for line in lines for p in line), -half)
        for a, b in zip(max(placing.Stand(100., 0., 90., 40.).footprint(placing.Body.box((0., 0., 0.), (20., 60., 5.)), -7.)), (130., 10., -7.)):
            self.assertAlmostEqual(a, b)

    def test_a_model_that_stands_elsewhere(self):
        a = math.radians(35)
        place = placing.Place(((math.cos(a), -math.sin(a), 0.), (math.sin(a), math.cos(a), 0.), (0., 0., 1.)), (50., -20., 10.))
        original = camera(bend=-.05)
        moved = original.of(place)
        for point in ((0., 0., 0.), (30., 40., 50.)):
            for x, y in zip(seen(moved, point), seen(original, place.out(point))):
                self.assertAlmostEqual(x, y, 6)
        for x, y in zip(place.out(moved.eye), (900., -1200., 1100.)):
            self.assertAlmostEqual(x, y, 6)

    def test_a_model_put_by_hand(self):
        low, high = (10., 20., -5.), (30., 60., 45.)
        place = placing.Stand(100., 200., 90., 7.).place(placing.Body.box(low, high))
        for a, b in zip(place.out((20., 40., -5.)), (100., 200., 7.)):  # the middle of its base
            self.assertAlmostEqual(a, b)
        for a, b in zip(place.out((30., 40., -5.)), (100., 210., 7.)):
            self.assertAlmostEqual(a, b)
        c = camera()
        for a, b in zip(c.ground(c.spot((5., 6., 70.)), 70.), (5., 6., 70.)):
            self.assertAlmostEqual(a, b, 6)
        view = placing.View(c.of(place), (0., 0., 400., 300.), low, high)
        x, y = (p / 10 for p in c.spot((100., 200., 20.)))
        self.assertTrue(view.covers(x, y))
        self.assertFalse(view.covers(x + 60, y))
        for bad in (None, [], [1, 2, 3], ["a", 1, 2, 3], {"x": 1}, [1, 2, 3, float("inf")]):
            self.assertIsNone(placing.Stand.read(bad), bad)

    def test_a_tilted_model_still_touches_the_floor(self):
        body = placing.Body.box((0., 0., 0.), (20., 60., 100.))
        for tilt, tall in ((turning.tilted(placing.UPRIGHT, 0, 90.), 60.), (turning.tilted(placing.UPRIGHT, 1, 90.), 20.), (turning.tilted(placing.UPRIGHT, 0, 45.), 160 / math.sqrt(2))):
            place = placing.Stand(5., 6., 30., 7., tilt).place(body)
            heights = [place.out(foot)[2] for foot in body.feet]
            self.assertAlmostEqual(min(heights), 7.)
            self.assertAlmostEqual(max(heights), 7. + tall)
            for a, b in zip(place.out(body.middle), (5., 6.)):
                self.assertAlmostEqual(a, b)

    def test_the_same_place_in_another_photo(self):
        c = camera()
        here = placing.Shot(c, cubes={"K1": placing.Cube((10., 20., 0.), 30., 100., False, (), "-Z")})
        # the same room with its axes turned by 70 degrees and moved
        there = placing.Shot(c, cubes={"K2": cube()}, unseen={"K1": placing.Cube((500., -40., 12.), 100., 100., False, (), "-Z")})
        stand = placing.Stand(110., 20., 45., 8., turning.tilted(placing.UPRIGHT, 1, 15.))
        anchor = placing.Anchor.read(json.loads(json.dumps(placing.Anchor.at(stand, "K1", here.cubes["K1"]).write())))
        for a, b in zip(anchor.within(here, 0.)[:4], stand[:4]):
            self.assertAlmostEqual(a, b, 3)
        a = math.radians(70)
        for x, y in zip(anchor.within(there, 5.)[:4], (500. + 100 * math.cos(a), -40. + 100 * math.sin(a), 115., 15.)):
            self.assertAlmostEqual(x, y, 3)
        turned_over = there._replace(unseen={"K1": there.unseen["K1"]._replace(down="+X")})
        self.assertIsNone(anchor.within(turned_over, 0.))
        self.assertIsNone(anchor.within(there._replace(unseen={}), 0.))
        for bad in (None, [1, 2, 3, 4], {}, {"cube": "K1", "down": "-Z", "at": [1], "tilt": []}):
            self.assertIsNone(placing.Anchor.read(bad), bad)

    def test_a_better_camera_keeps_the_look(self):
        old, new = camera(), camera(eye=(880., -1230., 1080.))._replace(middle=(30., -20.))
        stand = placing.Stand(200., -100., 25., 40.)
        same = placing.seen_the_same(stand, old, 0., new, 3.)
        for a, b in zip(old.spot((200., -100., 40.)), new.spot((same.x, same.y, 43.))):
            self.assertAlmostEqual(a, b, 6)
        self.assertAlmostEqual(same.turn, 25., delta=3)

    def test_rings(self):
        self.assertEqual([turning.snapped(a) for a in (86., 93., 41., 48., 28., 34., 7., 5.)], [90., 90., 45., 45., 30., 34., 7., 0.])
        c = camera()
        view = placing.View(c, (0., 0., 800., 600.), (-50., -50., 0.), (50., 50., 100.))
        look, center = view.look(), (0., 0., 50.)
        for number, way in ((0, (0., 1., 0.)), (1, (0., 0., 1.)), (2, (1., 0., 0.))):
            stand = placing.Stand()
            rings = turning.rings(center, 120., stand)
            # held in front, where nothing else is, and pulled along the ring by a little over a right angle
            at = next(i for i in range(turning.COUNT) if turning.in_front(look, center, rings[number][i])
                      and turning.ring_at(look, center, rings, *look.project(rings[number][i]), 2.) == number)
            twist = turning.Twist(look, center, rings[number], number, stand, 10., *look.project(rings[number][at]))
            for i in range(21 if number == 2 else 19):
                out = twist.pull(*look.project(rings[number][(at + i) % turning.COUNT]))
            if number == 2:
                self.assertEqual((out.turn, twist.shown), (100., 90.))  # square to the cube, which is turned by 10
            else:
                self.assertEqual(twist.shown, 90.)
                turned = tuple(dot(row, way) for row in out.tilt)
                self.assertAlmostEqual(abs(turned[(number + 2) % 3 if number == 0 else 0]), 1.)
        far = turning.ring_at(look, center, rings, 5., 5.)
        self.assertIsNone(far)

    def test_arrows(self):
        view = placing.View(camera(), (0., 0., 800., 600.), (-50., -50., 0.), (50., 50., 100.))
        look, center, stand = view.look(), (0., 0., 50.), placing.Stand(5., 6., 5., 7.)
        arrows = moving.Arrows.of(stand, center, 150.)
        self.assertEqual(set(arrows.shown(look)), {*moving.ARROWS, *moving.SQUARES, moving.MIDDLE})
        for handle in (*moving.ARROWS, *moving.SQUARES, moving.MIDDLE):
            held = arrows.tip(handle) if len(handle) == 1 else arrows.at(*(.53 if way in handle else 0. for way in range(3)))
            x, y = look.project(held)
            self.assertEqual(arrows.under(look, x, y), handle)
            slide = moving.Slide(look, arrows, handle, stand, x + 2, y - 1)  # seldom caught exactly
            by = [40. if way in handle else 0. for way in range(3)]
            there = held
            for way, along in zip(arrows.ways, by):
                there = add(there, way, along)
            to = look.project(there)
            out = slide.pull(to[0] + 2, to[1] - 1)
            moved = (out.x - 5., out.y - 6., out.lift - 7.)
            self.assertEqual((out.turn, out.tilt), (stand.turn, stand.tilt))
            for axis, along in enumerate(by):
                self.assertAlmostEqual(dot(moved, arrows.ways[axis]), along, delta=1.5 if handle else 1e-6)
        self.assertIsNone(arrows.under(look, 5., 5.))
        # across the view: as far from the viewer as before
        out = moving.Slide(look, arrows, moving.MIDDLE, stand, 400., 300.).pull(430., 280.)
        self.assertAlmostEqual(dot((out.x - 5., out.y - 6., out.lift - 7.), look.toward), 0.)
        self.assertGreater(math.dist(out[:2], stand[:2]), 5)
        # above the horizon the surface has no place to go to
        flat = moving.Slide(look, arrows, (0, 1), stand, *look.project(center))
        self.assertEqual(flat.pull(400., -20000.), stand)

    def test_an_arrow_at_the_viewer_cannot_be_pulled(self):
        eye = (1000., 0., 50.)
        look = placing.View(camera(eye, (0., 0., 50.)), (0., 0., 800., 600.), (-50., -50., 0.), (50., 50., 100.)).look()
        shown = moving.Arrows.of(placing.Stand(), (0., 0., 50.), 100.).shown(look)
        self.assertEqual(shown, [(1, 2), (1,), (2,), moving.MIDDLE])

    def test_what_all_the_photos_say_together(self):
        c = camera()
        data = {"size": c.size, "f": c.focus, "k1": 0, "R": c.turn, "t": c.shift, "middle": [4., -3.]}
        cubes = {name: {"base": [x, 0., 0.], "turn": 0., "edge": 100., "down": "-Z"} for name, x in (("K1", 0.), ("K2", 300.))}
        shots = placing.shots_of([["0", "1"], ["2"]], {i: data for i in "012"}, cubes, {"0": ["K1", "K2"], "1": ["K2"], "2": ["K1"]})
        self.assertEqual(sorted(shots), ["0", "1"])
        self.assertEqual((list(shots["1"].cubes), list(shots["1"].unseen), shots["0"].camera.middle), (["K2"], ["K1"], (4., -3.)))

    def test_a_model_first_stands_in_the_photo(self):
        for c in (camera(), camera(target=(500., 300., 0.)), camera(target=(-500., -300., 0.))):
            for half in (50., 1500., 20000.):
                stand = placing.beside(cube(), c, (-half, -half, 0.), (half, half, 10.))
                self.assertTrue(all(0 < p < size for p, size in zip(c.spot((stand.x, stand.y, 0.)), c.size)))
        self.assertGreater(math.hypot(stand.x, stand.y), 50)

    def test_placement_belongs_to_one_version_of_the_model(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            model = project / "box.3mf"
            model.write_bytes(b"one")
            self.assertIsNone(placing.placement(project, model))
            c = camera()
            good = {"model": hashlib.sha256(b"one").hexdigest(), "R": LEVEL, "t": [1, 2, 3],
                    "photos": {"photos/a.jpg": {"size": c.size, "f": c.focus, "k1": 0, "R": c.turn, "t": c.shift}}}
            file = placing.placement_file(project, model)
            file.parent.mkdir()
            file.write_text(json.dumps(good))
            found = placing.placement(project, model)
            self.assertEqual((found.place.shift, found.cameras["photos/a.jpg"].size), ((1., 2., 3.), (4000., 3000.)))
            for bad in ({"R": [[1, 0, 0]]}, {"R": None}, {"t": ["a", 1, 2]}, {"t": [1, 2, float("nan")]}, {"photos": []}, {"photos": {}},
                        {"photos": {"a": {**good["photos"]["photos/a.jpg"], "f": 0}}}, {"photos": {"a": 5}}):
                file.write_text(json.dumps({**good, **bad}))
                self.assertIsNone(placing.placement(project, model), bad)
            for text in ("[]", "no", "{}"):
                file.write_text(text)
                self.assertIsNone(placing.placement(project, model), text)
            file.write_text(json.dumps(good))
            model.write_bytes(b"two")
            self.assertIsNone(placing.placement(project, model))

    def test_contour_of_a_smooth_body(self):
        """A cube seen from its corner: six of its edges are the outline."""
        points = [(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
        quads = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
        corners = [i for a, b, c, d in quads for i in (a, b, c, a, c, d)]
        model = mesh.Model()
        model.vertices, model.corners = [tuple(map(float, p)) for p in points], corners
        sides = {(corners[i], corners[i + 1 if i % 3 < 2 else i - 2]): i // 3 for i in range(len(corners))}
        model.beside = [sides[b, a] for a, b in sides]
        for i in range(0, len(corners), 3):
            a, b, c = (model.vertices[n] for n in corners[i:i + 3])
            model.facets.append(unit(cross(add(b, a, -1), add(c, a, -1))))
        self.assertEqual(len(scene.contour(model, (5., 6., 7.))) // 6, 6)
        self.assertEqual(len(scene.contour(model, (.5, .5, 9.))) // 6, 4)


if __name__ == "__main__":
    unittest.main()
