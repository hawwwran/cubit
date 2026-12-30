import hashlib
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cubit import mesh, placing, scene  # noqa: E402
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

    def test_measuring_on_the_photo(self):
        c = camera()
        foot, top, other = (120., -340., 0.), (120., -340., 250.), (-200., 90., 0.)
        for a, b in zip(c.ground(c.spot(foot)), foot):
            self.assertAlmostEqual(a, b, 6)
        self.assertAlmostEqual(c.height(foot, c.spot(top)), 250, 6)
        beside = c.spot(top)[0] + 40, c.spot(top)[1]  # not quite above it
        self.assertAlmostEqual(c.height(foot, beside), 250, -1)
        level = camera(eye=(0., -1000., 200.), target=(0., 0., 200.))
        self.assertIsNone(level.ground((2000., 1499.)))  # the horizon
        self.assertIsNone(level.ground((2000., 100.)))
        self.assertIsNotNone(level.ground((2000., 2500.)))
        self.assertIsNone(camera(eye=(0., -500., -300.), target=(0., 0., 0.)).ground((2000., 1500.)))  # from below
        others = tuple(c._replace(focus=c.focus * f) for f in (.98, 1., 1.02))
        size = lambda k, read: math.dist(k.ground(read(c.spot(foot))), k.ground(read(c.spot(other))))  # noqa: E731
        exact, rough = (placing.Shot(c, others * 15).give_or_take(size, reading) for reading in (0., 20.))
        self.assertTrue(0 < exact < rough)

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
        for a, b in zip(placing.Stand(100., 0., 90., 40.).footprint((0., 0., 0.), (20., 60., 5.), -7.)[0], (130., -10., -7.)):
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
        place = placing.Stand(100., 200., 90., 7.).place(low, high)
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
