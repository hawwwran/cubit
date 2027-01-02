"""The script that knows where the photos were taken from. It needs the packages of the toolbox, so where the
system has none run it with theirs: VENV/bin/python -m unittest discover -s tests -p test_scene.py"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "toolbox" / "measuring-cube" / "scripts"))

try:
    import cv2
    import numpy as np
    import cube
    import scene
except ImportError as error:
    raise unittest.SkipTest(f"needs the toolbox's packages: {error}")

DOWN = {"-Z": ((1, 0, 0), 0.), "+Z": ((1, 0, 0), np.pi), "+X": ((0, 1, 0), np.pi / 2)}  # how a cube is turned to stand on that side


def photo(eye, fsrc="EXIF", **cubes):
    """What is known of a photo taken from `eye` towards +Y. A cube: where it is, the side it stands on, its size in pixels."""
    look, seen = np.array([[1., 0, 0], [0, 0, -1], [0, 1, 0]]), {}
    for name, (at, down, px) in cubes.items():
        about, angle = DOWN[down]
        turned = look @ cv2.Rodrigues(np.array(about) * angle)[0]
        seen[name] = dict(r=cv2.Rodrigues(turned)[0], t=look @ (np.array(at, float) - eye), down=down, px=px, faces=["+X", "+Y"])
    return dict(cubes=seen, fsrc=fsrc)


K1, K2, K3 = (0, 2000, 0), (1500, 2500, 0), (-900, 3000, 400)


class Arrangements(unittest.TestCase):
    def groups(self, *photos):
        return [{i: sorted(s["cubes"]) for i, s in group.items()} for group in scene.arrangements(dict(enumerate(photos)))]

    def test_the_helper_stands_cubes_on_their_sides(self):
        for down in DOWN:
            self.assertEqual(scene.stands_on(photo((0, 0, 300), K1=(K1, down, 90))["cubes"]["K1"]), down)

    def test_cubes_that_stay_are_one_group(self):
        self.assertEqual(self.groups(photo((0, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 60)), photo((900, 0, 500), K2=(K2, "-Z", 80)), photo((-500, 100, 0), K1=(K1, "-Z", 70))),
                         [{0: ["K1", "K2"], 1: ["K2"], 2: ["K1"]}])

    def test_cubes_put_on_another_side(self):
        self.assertEqual(self.groups(photo((0, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 60)), photo((900, 0, 500), K2=(K2, "-Z", 80)),
                                     photo((0, 0, 300), K1=(K2, "+X", 90), K2=(K1, "+Z", 99))),
                         [{0: ["K1", "K2"], 1: ["K2"]}, {2: ["K1", "K2"]}])

    def test_a_lone_cube_that_looks_turned_may_be_the_phone(self):
        self.assertEqual(self.groups(photo((0, 0, 300), K1=(K1, "-Z", 90)), photo((0, 0, 300), K1=(K1, "+X", 90)), photo((0, 0, 300), K1=(K1, "-Z", 80))), [{0: ["K1"], 1: ["K1"], 2: ["K1"]}])

    def test_cubes_moved_apart(self):
        self.assertEqual(self.groups(photo((0, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 60)), photo((0, 0, 300), K1=(K1, "-Z", 90), K2=((4000, 2500, 0), "-Z", 50))),
                         [{0: ["K1", "K2"]}, {1: ["K1", "K2"]}])

    def test_distances_from_a_guessed_focal_length_prove_nothing(self):
        self.assertEqual(self.groups(photo((0, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 60)), photo((0, 0, 300), "ROUGH GUESS", K1=(K1, "-Z", 90), K2=((4000, 2500, 0), "-Z", 50))),
                         [{0: ["K1", "K2"], 1: ["K1", "K2"]}])

    def test_a_false_cube_is_left_out(self):
        whole = photo((0, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 60), K3=(K3, "-Z", 60))
        for false in ((K3, "+X", 28), ((3000, 6000, 0), "-Z", 28)):
            self.assertEqual(self.groups(whole, photo((500, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 60), K3=false)), [{0: ["K1", "K2", "K3"], 1: ["K1", "K2"]}])

    def test_a_false_cube_in_the_clearest_photo(self):
        false = photo((500, 0, 300), K1=(K1, "-Z", 150), K2=(K2, "-Z", 90), K3=(K3, "+X", 28))
        self.assertEqual(self.groups(false, photo((0, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 60)), photo((0, 0, 300), K3=(K3, "-Z", 90)), photo((0, 0, 300), K2=(K2, "-Z", 90), K3=(K3, "-Z", 90))),
                         [{0: ["K1", "K2"], 1: ["K1", "K2"], 2: ["K3"], 3: ["K2", "K3"]}])

    def test_a_false_cube_does_not_take_the_others_with_it(self):
        K4 = (600, 3500, 200)
        for far in ((600, 4700, 200), (600, 9000, 200), (-4000, 3500, 200)):
            four = [photo((x, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 60), K3=(K3, "-Z", 60), K4=(at, "-Z", 50)) for x, at in ((0, far), (300, K4), (-300, K4))]
            self.assertEqual(self.groups(*four), [{0: ["K1", "K2", "K3"], 1: ["K1", "K2", "K3", "K4"], 2: ["K1", "K2", "K3", "K4"]}])

    def test_a_small_misread_cube_does_not_outvote_a_clear_one(self):
        good = [photo((x, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 60)) for x in (0, 300)]
        for false in ((K2, "+X", 14), ((3000, 9000, 0), "-Z", 14)):
            bad = photo((-300, 0, 300), K1=(K1, "-Z", 95), K2=false)
            self.assertEqual(self.groups(*good, bad), [{0: ["K1", "K2"], 1: ["K1", "K2"], 2: ["K1"]}])

    def test_specks_are_not_cubes(self):
        told = photo((0, 0, 300), K1=(K1, "-Z", 90), K2=(K2, "-Z", 6))
        with mock.patch.object(cube, "analyse", return_value=told):
            self.assertEqual(list(scene.examined("a.jpg")["cubes"]), ["K1"])


class Adjusting(unittest.TestCase):
    def test_a_match_at_the_depth_of_a_camera(self):
        """It tells nothing, and must not end the work or spoil the rest."""
        rng = np.random.default_rng(1)
        cam = scene.Cameras([np.eye(3)] * 2, [[0, 0, 0], [-400., 0, -1500.]], [2700.], [0.], [0, 0], [[2000., 1500.]] * 2, [[4000, 3000]] * 2)
        spots = np.array([[x, y, z] for x in (-50, 50) for y in (-50, 50) for z in (-50, 50)], float)
        middle, both = np.array([0., 0., 2000.]), np.array([0, 1])
        seen = [(0, "K1", spots, cam.pixel(np.zeros(8, int), spots + middle)[0], 1.)]
        tracks = [(both, cam.pixel(both, X[None].repeat(2, 0))[0], X) for X in rng.uniform((-800, -600, 2500), (800, 600, 4000), (60, 3))]
        tracks += [(both, np.array([[2000., 1500.], [900., 1500.]]), np.array([30. + n, 10., 1e-6 * (1 + n)])) for n in range(8)]
        found, X, _, others = scene.adjust(cam, tracks, seen, {"K1": (np.eye(3), middle)}, [.02])
        self.assertAlmostEqual(found.f[0], 2700., delta=5.)
        self.assertLess(np.abs(X[:60] - [t[2] for t in tracks[:60]]).max(), 5.)
        self.assertEqual(len(others), scene.SAMPLES)


class Keeping(unittest.TestCase):
    def test_a_few_sets_of_photos_are_kept(self):
        cam = scene.Cameras([np.eye(3)], [[0., 0, 0]], [2700.], [0.], [0], [[2000., 1500.]], [[4000, 3000]])
        known = dict(at=[0], moved=[], down={"K1": "-Z"}, shown={0: ["K1"]}, doubtful=[], together=[[0]], cam=cam, cubes={"K1": (np.eye(3), np.zeros(3))}, others=[], X=np.zeros((0, 3)))
        with tempfile.TemporaryDirectory() as folder:
            photos = [Path(folder) / f"{n}.jpg" for n in range(scene.SETS + 1)]
            for path in photos:
                path.write_text(path.name)
            keep = Path(folder) / ".scene.json"
            keep.write_text(json.dumps({"key": "from an older version"}))
            with mock.patch.object(scene, "solve", return_value=known) as solve:
                for path in (*photos[:2], *photos[:2]):
                    self.assertEqual(scene.opened([path], keep)["shown"], {0: ["K1"]})
                self.assertEqual(solve.call_count, 2)
                for path in photos[2:]:
                    scene.opened([path], keep)
                scene.opened([photos[-1]], keep)
                self.assertEqual((solve.call_count, len(json.loads(keep.read_text())["sets"])), (scene.SETS + 1, scene.SETS))


if __name__ == "__main__":
    unittest.main()
