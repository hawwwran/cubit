"""Recognising, cutting and measuring, on a dumbbell with a hole through it."""
import math
import sys
import unittest
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cubit import mesh, picking, scene, shapes  # noqa: E402
from cubit.shapes import Flat, Line, Point, Round, Tube, add, between, cross, dot, size_of, unit  # noqa: E402

PROFILE = [(4, 0), (30, 0), (30, 30), (10, 30), (10, 110), (30, 110), (30, 140), (4, 140)]  # radius, height


def turned(profile, count=48, tilt=None):
    """The profile turned around Z, or around another axis; read back through a real file by the caller."""
    axis = unit(tilt) if tilt else (0., 0., 1.)
    right, up = shapes.across(axis)
    points = [add(add(tuple(h * a for a in axis), right, r * math.cos(math.tau * i / count)), up, r * math.sin(math.tau * i / count))
              for i in range(count) for r, h in profile]
    size, faces = len(profile), []
    for i in range(count):
        for j in range(size):
            a, b = i * size + j, i * size + (j + 1) % size
            c, d = (a + size) % len(points), (b + size) % len(points)
            faces += [(a, c, b), (b, c, d)]
    return points, faces


def model(points, faces, *more):
    import tempfile
    import zipfile
    objects = "".join(f'<object id="{i}"><mesh><vertices>{"".join("<vertex x=%r y=%r z=%r/>".replace("%r", chr(34) + "%.7f" + chr(34)) % p for p in ps)}</vertices>'
                      f'<triangles>{"".join(chr(60) + "triangle v1=" + chr(34) + "%d" % a + chr(34) + " v2=" + chr(34) + "%d" % b + chr(34) + " v3=" + chr(34) + "%d" % c + chr(34) + "/>" for a, b, c in fs)}</triangles></mesh></object>'
                      for i, (ps, fs) in enumerate([(points, faces), *more], 1))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.3mf"
        with zipfile.ZipFile(path, "w") as package:
            package.writestr("_rels/.rels", '<Relationships><Relationship Target="/m.model" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
            package.writestr("m.model", f'<model unit="millimeter"><resources>{objects}</resources><build>'
                                        f'{"".join(chr(60) + "item objectid=" + chr(34) + str(i + 1) + chr(34) + "/>" for i in range(1 + len(more)))}</build></model>')
        return mesh.load(path)


def polygon(radius, count=48):
    return count / 2 * radius ** 2 * math.sin(math.tau / count)


class Dumbbell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = model(*turned(PROFILE))
        cls.shapes = shapes.Shapes(cls.model)

    def face(self, *place):
        """The face of the triangle whose middle is nearest."""
        corners, vertices = self.model.corners, self.model.vertices
        middle = lambda t: tuple(sum(c) / 3 for c in zip(*(vertices[v] for v in corners[t * 3:t * 3 + 3])))  # noqa: E731
        return self.shapes.surface(min(range(len(self.model.facets)), key=lambda t: math.dist(middle(t), place)), place)[0]

    def test_its_faces(self):
        tubes = sorted((round(f.radius, 3), f.whole) for f in self.shapes.faces if isinstance(f, Tube))
        self.assertEqual(tubes, [(4, True), (10, True), (30, True), (30, True)])
        self.assertEqual(sum(isinstance(f, Flat) for f in self.shapes.faces), 4)
        self.assertNotIn(-1, self.shapes.face_of)

    def test_cut_across_the_handle(self):
        cut = shapes.Cut(self.shapes, (0., 0., 1.), 70.)
        self.assertEqual(len(cut.regions), 1)
        region = cut.regions[0]
        self.assertEqual(sorted((type(e), round(e.radius, 3), e.whole) for e in region.edges), [(Round, 4, True), (Round, 10, True)])
        self.assertAlmostEqual(cut.area, polygon(10) - polygon(4), 2)
        self.assertIs(cut.region((7., 0., 70.)), region)
        self.assertIsNone(cut.region((1., 0., 70.)))  # in the hole
        self.assertEqual(between(*region.edges).kind, "distance")
        self.assertAlmostEqual(between(*region.edges).value, 6, 3)  # the wall

    def test_cut_lengthwise(self):
        for beside in (0., 2.5):
            cut = shapes.Cut(self.shapes, unit((1., .3, 0.)), beside)
            self.assertEqual(len(cut.regions), 2)
            sides = [e for r in cut.regions for e in r.edges if isinstance(e, Line) and abs(size_of(e).value - 80) < 1e-3]
            self.assertEqual(len(sides), 2)
            self.assertAlmostEqual(between(*sides).value, 2 * math.sqrt(100 - beside ** 2), 3)  # as if it were truly round

    def test_cut_in_a_face_and_outside(self):
        for depth, count in ((30., 1), (110., 1), (0., 0), (140., 1), (141., 0)):
            cut = shapes.Cut(self.shapes, (0., 0., 1.), depth)
            self.assertEqual(len(cut.regions), count, depth)
        self.assertEqual(max(e.radius for e in shapes.Cut(self.shapes, (0., 0., 1.), 30.).regions[0].edges), max(f.radius for f in self.shapes.faces if isinstance(f, Tube)))

    def test_any_direction(self):
        for tilt in ((1, 2, 3), (.02, 0, 1), (0, -.001, 1), (1, 0, 0)):
            found = shapes.Shapes(model(*turned(PROFILE, 36, tilt)))
            self.assertEqual(sorted(round(f.radius, 2) for f in found.faces if isinstance(f, Tube)), [4, 10, 30, 30], tilt)
            region = shapes.Cut(found, unit(tilt), 70.).regions[0]
            self.assertEqual(sorted(round(e.radius, 2) for e in region.edges), [4, 10], tilt)

    def test_distances(self):
        low, high = self.face(20, 5, 0), self.face(20, 5, 140)
        self.assertAlmostEqual(between(low, high).value, 140, 3)
        handle, disc = self.face(10, 0, 70), self.face(30, 0, 15)
        self.assertAlmostEqual(between(handle, disc).value, 20, 3)
        for shape in (handle, low, Point((50., 0., 7.)), Line((0., 0., 0.), (0., 0., 9.))):
            for other in (disc, high, Point((50., 9., 7.)), Line((5., 0., 0.), (5., 9., 0.))):
                one, two = between(shape, other), between(other, shape)
                self.assertAlmostEqual(one.value, two.value, 6)
                self.assertEqual(one.kind, two.kind)
        self.assertAlmostEqual(between(handle, Point((50., 0., 7.))).value, 50, 3)
        self.assertEqual(between(handle, low).kind, "angle")
        self.assertAlmostEqual(between(handle, low).value, 90, 3)

    def test_bodies_within_each_other(self):
        core = turned([(1e-9, 40), (3, 40), (3, 60), (1e-9, 60)])
        cut = shapes.Cut(shapes.Shapes(model(*turned(PROFILE), core)), (0., 0., 1.), 50.)
        self.assertEqual(len(cut.regions), 2)

    def test_an_open_surface_is_not_filled(self):
        points, faces = turned(PROFILE)
        cut = shapes.Cut(shapes.Shapes(model(points, faces[:-9])), (0., 0., 1.), 70.)
        self.assertEqual(cut.regions, [])

    def test_across_is_square(self):
        for a in ((0, 0, 1), (.01, 0, 1), (0, .04, -1), (.045, 0, 1), (1, 1, 1), (0, 1, 0)):
            right, up = shapes.across(unit(a))
            for one, two, value in ((right, up, 0), (right, unit(a), 0), (up, unit(a), 0), (right, right, 1), (up, up, 1)):
                self.assertAlmostEqual(dot(one, two), value, 12)


def box(x, y, z):
    corners = [(x + 10 * a, y + 10 * b, z + 10 * c) for c in (0, 1) for b in (0, 1) for a in (0, 1)]
    return corners, [(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4), (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5)]


class OddModels(unittest.TestCase):
    def middle(self, points, faces):
        found = shapes.Shapes(model(points, faces))
        return shapes.Cut(found, (0., 0., 1.), 5.)

    def test_squares_that_touch_at_corners(self):
        """As in the pattern of a cube."""
        points, faces = [], []
        for x, y in ((10, 0), (0, 10), (20, 10), (10, 20)):
            corners, sides = box(x, y, 0)
            faces += [tuple(len(points) + i for i in side) for side in sides]
            points += corners
        cut = self.middle(points, faces)
        # One outline around all of them with a hole, or four: either way the same places are filled.
        self.assertAlmostEqual(cut.area, 400, 2)
        self.assertTrue(all(cut.region(p) for p in ((15., 5., 5.), (5., 15., 5.), (25., 15., 5.), (15., 25., 5.))))
        self.assertIsNone(cut.region((15., 15., 5.)))

    def test_blocks_that_touch_anyhow(self):
        import random
        chance = random.Random(1)
        sides = [((1, 0, 0), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))), ((-1, 0, 0), ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0))),
                 ((0, 1, 0), ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0))), ((0, -1, 0), ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
                 ((0, 0, 1), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))), ((0, 0, -1), ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)))]
        for careless in (False, True):  # with some triangles the wrong way round
            for _ in range(60):
                blocks = {(x, y, z) for x in range(5) for y in range(5) for z in range(2) if chance.random() < .5}
                numbers, faces = {}, []
                for block in blocks:
                    for way, corners in sides:
                        if tuple(map(sum, zip(block, way))) not in blocks:
                            a, b, c, d = (numbers.setdefault(tuple(map(sum, zip(block, corner))), len(numbers)) for corner in corners)
                            faces += [(a, b, c), (a, c, d)]
                if careless:
                    faces[::7] = [(c, b, a) for a, b, c in faces[::7]]
                cut = self.middle([tuple(10 * c for c in p) for p in numbers], faces)
                if careless:
                    self.assertTrue(cut.regions)
                    continue
                self.assertAlmostEqual(cut.area, 100 * sum(z == 0 for _x, _y, z in blocks), 1)
                for x in range(5):
                    for y in range(5):
                        self.assertEqual(cut.region((10 * x + 5, 10 * y + 5, 5)) is not None, (x, y, 0) in blocks)

    def test_a_triangle_without_area(self):
        points, faces = box(0, 0, 0)
        faces.remove((0, 1, 5))
        # In the middle of an edge the plane crosses.
        faces = [f for f in faces if f != (0, 5, 4)] + [(0, 1, 5), (0, 5, 8), (8, 5, 4), (0, 8, 4)]
        cut = self.middle(points + [(0, 0, 3)], faces)
        self.assertAlmostEqual(cut.area, 100, 2)
        self.assertEqual([round(size_of(e).value, 3) for e in cut.regions[0].edges], [10] * 4)

    def test_a_flat_face_of_many_triangles(self):
        count, points, faces = 30, [], []
        for i in range(count + 1):
            points += [(i, j, 0) for j in range(count + 1)]
        for i in range(count):
            for a in range(i * (count + 1), i * (count + 1) + count):
                faces += [(a, a + count + 1, a + 1), (a + 1, a + count + 1, a + count + 2)]
        faces += [(j, j + 1, len(points)) for j in range(count)]
        found = shapes.Shapes(model([*points, (-25, 0, -8)], faces))
        self.assertAlmostEqual(max(f.area for f in found.faces if isinstance(f, Flat)), count * count, 2)


class Pointing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shapes = shapes.Shapes(model(*turned(PROFILE)))
        cls.look = scene.Camera(cls.shapes.model.low, cls.shapes.model.high).look(900, 700)

    def test_there_and_back(self):
        for place in ((3., 4., 5.), (0., 0., 70.), (-20., 10., 130.)):
            x, y = self.look.project(place)
            for normal in ((0., 0., 1.), unit((1., -1., .2))):
                self.assertLess(math.dist(self.look.onto(x, y, normal, place), place), 1e-6)

    def test_a_line_that_passes_the_camera(self):
        look = self.look
        far, behind = add(look.eye, look.toward, -100), add(add(look.eye, look.toward, 50), look.right, 9)
        self.assertEqual(look.line([behind, behind]), [])
        self.assertEqual([len(part) for part in look.line([far, behind, behind, far, far])], [2, 3])
        for part in look.line([far, behind, far]):
            self.assertTrue(all(abs(c) < 1e5 for place in part for c in place))

    def test_the_camera_and_the_picture_agree(self):
        camera = scene.Camera(self.shapes.model.low, self.shapes.model.high)
        camera.turn(.7, -.3)
        camera.closer(1.7)
        view, projection = camera.matrices(900, 700)
        p = (5., -12., 100., 1.)
        seen = [sum(view[c * 4 + r] * p[c] for c in range(4)) for r in range(4)]
        shown = [sum(projection[c * 4 + r] * seen[c] for c in range(4)) for r in range(4)]
        x, y = camera.look(900, 700).project(p[:3])
        self.assertAlmostEqual((shown[0] / shown[3] + 1) * 450, x, 2)
        self.assertAlmostEqual((1 - shown[1] / shown[3]) * 350, y, 2)

    def under(self, place, cut=None, faces_only=False, off=(0, 0)):
        cut = cut or shapes.Cut(self.shapes, (0., 0., 1.), 70.)
        x, y = self.look.project(place)
        region = cut.regions.index(cut.region(place))
        return picking.under(self.shapes, cut, self.look, scene.Hit(None, region, x + off[0], y + off[1]), faces_only)

    def test_edges_attract(self):
        rim = self.under((9.7, 0., 70.))
        self.assertAlmostEqual(rim.radius, 10, 3)
        self.assertIsInstance(self.under((9.7, 0., 70.), faces_only=True), Flat)

    def test_corners_of_a_cut(self):
        cut = shapes.Cut(self.shapes, unit((1., -1., 0.)), 0.)
        side = unit((1., 1., 0.))
        corner = self.under((side[0] * 29.6, side[1] * 29.6, 139.6), cut)
        self.assertIsInstance(corner, Point)
        self.assertLess(math.dist(corner.at, (side[0] * 30, side[1] * 30, 140)), .02)

    def test_a_cut_shortens_edges(self):
        cut = shapes.Cut(self.shapes, (0., 0., 1.), 70.)
        self.assertAlmostEqual(size_of(picking._remaining(Line((0., 0., 60.), (0., 0., 90.)), cut)).value, 10, 2)
        self.assertIsNone(picking._remaining(Line((0., 0., 80.), (0., 0., 90.)), cut))


if __name__ == "__main__":
    unittest.main()
