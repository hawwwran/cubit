import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk  # noqa: F401
except (ImportError, ValueError) as error:
    raise unittest.SkipTest(f"needs GTK: {error}")

from cubit.measuring import End, Held, Measuring, Taken, free_name, named, sizes_of, written  # noqa: E402
from cubit.room import Rooms  # noqa: E402

A, B, C = Path("a.jpg"), Path("b.jpg"), Path("c.jpg")
FRAME = 0., 0., 1000., 800.


class FakeRoom:
    """Answers when told to, as the script does: later."""
    known, surface = True, ("K1", "+Z")

    def __init__(self, photos=(A, B, C), moved=()):
        self.photos, self.moved, self.asked = [*photos, *moved], list(moved), []
        self.sizes = {photo: (1000., 800.) for photo in photos}

    def find(self, photo, spot, on, done):
        self.asked.append(("find", on, done))

    def measure(self, kind, ends, done):
        self.asked.append((kind, ends, done))

    def answer(self, value):
        self.asked.pop(0)[2](value)


def seen(sure, apart=False, **spots):
    return {"sure": sure, "apart": apart, "seen": [{"photo": photo, "line": [[0, 0], [900, 700]], "spot": spots.get(photo.stem)} for photo in (B, C)]}


def places(count, off=0., **more):
    return {"spots": [{A: (100. * n, 500.), B: (2., 2.)} for n in range(count)], "guide": {A: [(0., 0.), (5., 5.)]}, "off": [off] * count, **more}


class Clicks(unittest.TestCase):
    def setUp(self):
        self.it = Measuring(Rooms(Path("unused")), lambda: None)
        self.room = self.it.room = FakeRoom()

    def texts(self):
        return [taken.text for taken in self.it.done]

    def sure(self, at, **more):
        """An end that the app finds itself, and what the room says of all the ends then."""
        self.it.click(A, at, 3.)
        self.room.answer(seen(True, b=[500, 400]))
        self.room.answer(places(len(self.room.asked[0][1]), **more))

    def distance(self, at=.5):
        self.sure((at, .5))
        self.sure((at + .3, .5), value=267.2, give=1.9)

    def test_two_sure_places_give_a_distance(self):
        self.distance()
        self.assertEqual((self.texts(), self.it.ends), (["267 ± 2 mm"], []))

    def test_undo(self):
        self.distance()
        one = self.it.state()
        self.it.click(A, (.5, .5), 3.)
        self.assertTrue(self.it.unfinished)
        self.assertEqual(self.it.state(), one)  # a click is not a measurement yet
        self.it.back()
        self.assertFalse(self.it.unfinished)
        self.it.remove(self.it.done[0])
        self.assertEqual(self.it.state(), ())
        self.it.restore(one)
        self.room.answer(places(2, value=267.2, give=1.9))
        self.assertEqual((self.texts(), self.it.state() == one), (["267 ± 2 mm"], True))

    def test_undo_of_a_place_put_right(self):
        self.it.click(A, (.5, .5), 3.)
        self.room.answer(seen(False, b=[500, 400]))
        self.room.answer(places(1))
        self.sure((.8, .5), value=120., give=2.)
        before = self.it.state()
        self.it.same(B, (.3, .3), 3.)
        self.room.answer(places(2))
        self.room.asked.clear()
        self.assertNotEqual(self.it.state(), before)
        self.it.restore(before)
        self.assertEqual(self.it.state(), before)
        self.assertTrue(self.it.done[0].ends[0].guessed)

    def test_a_guess_does_not_hold_the_user_up(self):
        self.it.click(A, (.5, .5), 3.)
        self.room.answer(seen(False, c=[500, 400]))
        self.room.answer(places(1))
        self.assertEqual((len(self.it.ends), self.it.other(A)), (1, C))
        self.sure((.8, .5), value=120., give=2.)
        self.assertEqual(self.texts(), ["≈ 120 ± 2 mm"])

    def test_a_guess_can_be_put_right_while_the_next_place_is_looked_for(self):
        self.it.click(A, (.5, .5), 3.)
        self.room.answer(seen(False, b=[500, 400]))
        self.room.answer(places(1))
        self.it.click(A, (.8, .5), 3.)
        first = self.it.ends[0]
        self.it.click_beside(B, (.4, .4), 3.)
        self.room.answer(seen(True, b=[700, 400]))  # the next place is found first
        self.room.answer(places(1, off=1.))
        self.assertEqual((len(first.seen), first.assumed, self.it.done[0].ends[0]), (2, False, first))
        self.assertAlmostEqual(first.seen[B][0], 399.5)

    def test_places_clicked_while_the_app_searches_wait_for_their_turn(self):
        self.it.measure("angle")
        for at in (.1, .4, .7):
            self.it.click(A, (at, .5), 3.)
        self.assertEqual((len(self.room.asked), self.it.to_come), (1, 0))
        self.it.back()
        self.assertEqual(self.it.to_come, 1)
        self.room.answer(seen(True, b=[500, 400]))
        self.assertEqual([len(self.it.ends), len(self.it.waiting), self.it.pending.first], [1, 0, A])

    def test_a_place_that_is_not_found_asks_the_user(self):
        self.it.click(A, (.5, .5), 3.)
        self.room.answer(seen(False))
        self.it.click(A, (.8, .5), 3.)
        self.assertEqual((self.it.ends, len(self.it.waiting), self.it.other(A)), ([], 1, B))
        self.it.skip(B)
        self.assertEqual(self.it.other(A), C)
        self.it.click_beside(C, (.4, .4), 3.)
        self.room.answer(places(1, off=4.))
        self.assertEqual((len(self.it.ends), self.it.waiting, bool(self.it.pending)), (1, [], True))

    def test_a_place_off_the_line_is_refused(self):
        self.it.click(A, (.5, .5), 3.)
        self.room.answer(seen(False))
        self.it.click_beside(B, (.1, .9), 3.)
        self.room.answer(places(1, off=60.))
        self.assertTrue(self.it.missed and self.it.pending)
        self.assertEqual(self.it.ends, [])

    def test_a_late_answer_does_not_touch_the_next_place(self):
        self.it.click(A, (.5, .5), 3.)
        self.it.back()
        self.it.click(A, (.2, .2), 3.)
        self.room.answer(seen(True, b=[500, 400]))
        self.assertFalse(self.it.pending.searched or self.it.ends)

    def test_putting_an_end_right_measures_again(self):
        self.distance()
        self.it.click_beside(B, (.4, .4), 2.)
        self.room.answer(places(1, off=1.))
        self.room.answer(places(2, value=250., give=30.))
        self.assertEqual(self.texts(), ["250 ± 30 mm"])
        self.assertTrue(self.it.done[0].rough)

    def test_nowhere_else(self):
        self.it.click(A, (.5, .5), 3.)
        self.room.answer({"sure": False, "apart": False, "seen": []})
        self.assertTrue(self.it.nowhere and not self.it.pending)

    def test_a_height_needs_its_foot_only_in_two_photos(self):
        self.it.measure("height")
        self.sure((.5, .8))
        self.it.click(A, (.1, .625), 3.)  # where places() has the top
        kind, ends, _done = self.room.asked[0]
        self.assertEqual((kind, [set(sight) for sight, _on, _far in ends]), ("height", [{A, B}, {A}]))
        self.room.answer(places(2))
        self.room.answer(places(2, value=350., give=5.))
        self.assertEqual(self.texts(), ["350 ± 5 mm"])

    def test_a_top_beside_the_foot_gives_no_number(self):
        self.it.measure("height")
        self.sure((.5, .8))
        self.it.click(A, (.9, .1), 3.)
        self.room.answer(places(2))
        self.room.answer(places(2, value=350., give=5.))
        self.assertEqual((self.texts(), self.it.done[0].wrong), (["?"], "beside"))

    def test_an_angle_takes_three_places(self):
        self.it.measure("angle")
        for at in (.1, .5):
            self.sure((at, .5))
            self.assertEqual(self.it.done, [])
        self.sure((.9, .5), value=89.6, give=.7)
        self.assertEqual(self.texts(), ["89.6 ± 0.7°"])

    def flat(self, at, count, **more):
        self.it.click(A, at, 3.)
        self.assertEqual(self.room.asked[0][1][-1][1], ("K1", "+Z"))
        self.room.answer(places(count))
        self.room.answer(places(count, **more))

    def test_on_a_surface_one_photo_is_enough(self):
        self.it.where(True)
        self.flat((.2, .5), 1)
        self.room.answer(seen(False))
        self.flat((.6, .5), 2, value=120., give=2.)
        self.assertEqual(self.texts(), ["≈ 120 ± 2 mm"])
        self.room.answer(seen(True, apart=True))  # the other photos have looked for it meanwhile
        self.room.answer(places(2, value=120., give=2.))
        self.assertEqual((self.texts(), self.it.done[0].wrong), (["?"], "apart"))

    def test_the_end_to_put_right_is_the_one_elsewhere(self):
        self.it.where(True)
        self.flat((.2, .5), 1)
        self.room.answer(seen(True, apart=True))
        self.flat((.6, .5), 2, value=120., give=2.)
        self.assertIs(self.it.last, self.it.done[0].ends[0])
        self.assertFalse(self.it.can_agree(B))

    def on_surface(self):
        """Two ends of which no other photo is sure."""
        self.it.where(True)
        for at, count in ((.2, 1), (.6, 2)):
            self.flat((at, .5), count, value=120., give=2.)
            self.room.answer(seen(False))

    def test_the_user_confirms_both_ends(self):
        self.on_surface()
        for text in ("≈ 120 ± 2 mm", "120 ± 2 mm"):
            self.assertTrue(self.it.can_agree(B))
            self.it.agree(B)
            self.assertEqual(self.texts(), [text])
        self.assertFalse(self.it.can_agree(B))

    def test_a_place_off_the_surface_is_put_right_in_the_other_photo(self):
        self.on_surface()
        self.it.click_beside(B, (.4, .4), 2.)
        self.room.answer(places(1, off=1.))
        ends = self.room.asked[0][1]
        self.assertEqual([len(sight) for sight, _on, _far in ends], [1, 2])
        self.room.answer(places(2, value=80., give=2.))
        self.assertEqual(self.texts(), ["≈ 80 ± 2 mm"])
        self.assertIs(self.it.last, self.it.done[0].ends[0])  # the other one is still to be confirmed

    def test_a_double_click_starts_nothing_more(self):
        self.it.where(True)
        for at, count in ((.2, 1), (.6, 2)):
            self.flat((at, .5), count, value=120., give=2.)
            self.room.asked.clear()
        self.it.click(A, (.6, .5), 3.)
        self.assertEqual(self.room.asked, [])

    def test_photos_that_no_longer_go_together(self):
        self.distance()
        self.room.sizes.pop(A)
        self.it._apart[A,] = alone = FakeRoom([A])
        self.it._again()
        self.assertEqual((self.texts(), alone.asked), (["?"], []))

    def test_photos_between_which_the_cubes_were_moved_have_rooms_of_their_own(self):
        D, E = Path("d.jpg"), Path("e.jpg")
        self.room = self.it.room = FakeRoom([A], [B, C, D, E])
        second, third = FakeRoom([B, C], [D]), FakeRoom([D])
        second.photos.append(E)  # there is no cube in it
        with mock.patch.object(self.it._rooms, "apart", side_effect=[second, third, FakeRoom([E])]) as apart:
            self.assertEqual([self.it.of(photo) for photo in (A, B, C, D)], [self.room, second, second, third])
            self.it.of(E)
        self.assertEqual([call.args[0] for call in apart.call_args_list], [[B, C, D, E], [D], [E]])
        self.assertEqual((self.it.pairs(B), self.it.pairs(A), self.it.others(B)), (True, False, [C]))

    def test_a_measurement_follows_its_photo_to_the_room_it_belongs_to(self):
        self.distance()
        self.room = self.it.room = FakeRoom([C], [A, B])
        second, third = FakeRoom([B], [A]), FakeRoom([A, B])
        second.known = None  # it is being worked out
        with mock.patch.object(self.it._rooms, "apart", side_effect=[second, third]) as apart:
            self.it._again()
            self.assertEqual((len(second.asked), len(third.asked)), (1, 0))
            told = apart.call_args.args[1]
            told()  # a step of the work: nothing is asked again
            self.assertEqual(len(second.asked), 1)
            second.known = True
            told()
            second.answer(None)
        self.assertEqual((len(second.asked), len(third.asked)), (0, 1))
        third.answer(places(2, value=267.2, give=1.9))
        self.assertEqual(self.texts(), ["267 ± 2 mm"])

    def test_what_is_not_on_the_surface_at_all(self):
        self.it.where(True)
        self.it.click(A, (.2, .5), 3.)
        self.room.answer(None)
        self.assertTrue(self.it.outside)
        self.assertEqual((self.it.ends, self.it.done), ([], []))

    def test_no_number_that_says_nothing(self):
        for value, give in ((4198., 1408.), (10., 9.), (300., None)):
            self.sure((.2, .5))
            self.sure((.8, .5), value=value, give=give)
        self.assertEqual(self.texts(), ["?"] * 3)

    def test_the_other_photo(self):
        self.assertEqual(self.it.other(A), B)
        self.it.turn(A, 1)
        self.assertEqual(self.it.other(A), C)
        self.it.turn(A, 1)
        self.assertEqual(self.it.other(A), B)
        self.assertEqual(self.it.other(B), A)

    def test_the_list(self):
        for at in (.1, .2, .3):
            self.distance(at)
        first, second, third = self.it.done
        self.it.choose(second)
        marks = self.it.marks(A, FRAME, second)
        self.assertEqual([(mark.owner, mark.quiet, bool(mark.text)) for mark in marks], [(first, True, False), (third, True, False), (second, False, True)])
        self.it.remove(second)
        self.assertEqual((self.it.done, self.it.chosen), ([first, third], None))
        self.it.back()
        self.assertEqual(self.it.done, [first])
        self.it.choose(first)
        self.assertTrue(self.it.cancel())  # only no longer highlighted
        self.assertEqual((self.it.done, self.it.cancel()), ([first], False))

    def test_names(self):
        for at in (.1, .2, .3):
            self.distance(at)
        first, second, third = self.it.done
        self.assertEqual([taken.name for taken in self.it.done], ["Line 1", "Line 2", "Line 3"])
        self.it.rename(second, "  The door, across  ")
        self.it.rename(third, "   ")  # no name is no change
        self.it.rename(first, "x" * 200)
        self.assertEqual([taken.name for taken in self.it.done], ["x" * 60, "The door, across", "Line 3"])
        self.distance(.4)
        self.assertEqual(self.it.done[-1].name, "Line 1")  # the first that no other has
        self.assertEqual(free_name("angle", ["Angle 1", "Angle 3"]), "Angle 2")
        self.assertEqual([size.name for size in self.it.sizes(A.parent)], [taken.name for taken in self.it.done])

    def test_measurements_from_before_there_were_names(self):
        end = {"seen": {"photos/a.jpg": [10.04, 20., 3.]}, "on": None, "sure": True, "apart": False, "guessed": False}
        kept = [{"kind": "distance", "text": "120 mm", "hidden": False, "ends": [end, end]}, {"kind": "height", "name": "Line 1", "text": "?", "hidden": False, "ends": [end, end]},
                {"kind": "distance", "name": 7, "text": "80 mm", "hidden": True, "ends": [end, end]}, {"kind": ["x"], "text": "1"}, {"kind": "distance", "text": "5 mm", "hidden": False, "ends": 3}]
        self.assertEqual([one["name"] for one in named(kept)], ["Line 2", "Line 1", "Line 3", "", "Line 4"])
        self.assertEqual(kept[0].get("name"), None)  # they are not changed
        sizes = sizes_of(kept)  # as the tool tells them: not the hidden one, not one without a number, not what cannot be read
        self.assertEqual([(size.number, size.name, size.text, size.places) for size in sizes], [(1, "Line 2", "120 mm", ({"photos/a.jpg": (10.0, 20.0)},) * 2)])
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / "photos").mkdir()
            (folder / "photos/a.jpg").touch()
            read = self.it.read(kept, folder)
            self.assertEqual([taken and taken.name for taken in read], ["Line 2", "Line 1", "Line 3", None, None])
            self.assertEqual(self.it.done, read[:3])

    def test_hidden_ones(self):
        self.distance(.1)
        self.distance(.2)
        first, second = self.it.done
        self.it.hide(first, True)
        self.assertEqual([mark.owner for mark in self.it.marks(A, FRAME, None)], [second])
        self.assertEqual([mark.owner for mark in self.it.marks(A, FRAME, first)], [second, first])  # its row is pointed at
        self.assertEqual([size.number for size in self.it.sizes(Path("."))], [2])
        self.it.choose(first)
        self.assertFalse(first.hidden)

    def test_kept_with_the_project(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            photos = [folder / f"{n}.jpg" for n in "ab"]
            for photo in photos:
                photo.touch()
            ends = [End(photos[0], {photos[1]: (5., 6., 2.), photos[0]: (1., 2., 3.)}, guessed=True), End(photos[1], {photos[1]: (7., 8., 3.)}, ("K1", "+Z"))]
            taken = Taken("distance", ends, self.room, 120., 2., known=True, hidden=True, name="Wall")
            self.it.done = [taken]
            kept = json.loads(json.dumps(self.it.write(folder)))
            self.it.read(kept, folder)
            again, = self.it.done
            self.assertEqual((again.text, again.known, again.hidden, again.assumed), ("≈ 120 ± 2 mm", False, True, True))
            self.assertEqual([(end.first, end.seen, end.on, end.guessed) for end in again.ends], [(end.first, end.seen, end.on, end.guessed) for end in ends])
            self.assertEqual(self.it.write(folder), kept)
            again.take(None)  # it cannot be worked out this time
            self.assertEqual((again.text, self.it.write(folder)), ("?", kept))
            photos[1].unlink()
            self.it.read([*kept, {}, {"kind": "height", "ends": [1, 2]}], folder)
            self.assertEqual(self.it.done, [])

    def test_an_end_on_a_model_is_known_as_it_is(self):
        held = Held("box.3mf", (10., 20., 30.))
        self.it.click(A, (.2, .5), 3., held, 800.)
        self.assertEqual((len(self.it.ends), self.it.pending, self.it.ends[0].assumed), (1, None, False))
        self.room.answer(places(1))
        self.it.click(A, (.6, .5), 3.)
        self.room.answer(seen(True, b=[500, 400]))
        _kind, ends, _done = self.room.asked[0]
        self.assertEqual([(set(sight), far) for sight, _on, far in ends], [({A}, 800.), ({A, B}, 0.)])
        self.room.answer(places(2, value=42., give=1.))
        self.assertEqual(self.texts(), ["42 ± 1 mm"])

    def test_it_goes_with_the_model(self):
        held = Held("box.3mf", (10., 20., 30.))
        self.it.click(A, (.2, .5), 3., held, 800.)
        self.room.answer(places(1))
        self.sure((.6, .5), value=42., give=1.)
        self.it.follow(lambda _held, _photo: None)  # the model is not there now
        self.it.follow(lambda _held, _photo: ((.2, .5), 800.))  # nor has it moved
        self.assertEqual(self.room.asked, [])
        state = self.it.state()
        self.it.follow(lambda _held, _photo: ((.3, .5), 700.))
        self.it.follow(lambda _held, _photo: ((.4, .5), 600.))  # before the first answer has come
        self.assertEqual(len(self.room.asked), 1)
        self.room.answer(places(2, value=30., give=1.))
        self.assertEqual((self.texts(), len(self.room.asked)), (["30 ± 1 mm"], 1))  # once more, for where it is now
        self.assertEqual(self.room.asked[0][1][0], ({A: (399.5, 399.5, 3.)}, None, 600.))
        self.room.answer(places(2, value=20., give=1.))
        self.assertEqual((self.texts(), self.room.asked), (["20 ± 1 mm"], []))
        self.assertEqual(self.it.state(), state)  # the way back is the model's

    def test_a_model_is_not_the_top_of_a_height(self):
        self.it.measure("height")
        self.sure((.5, .5))
        self.it.click(A, (.5, .2), 3., Held("box.3mf", (0., 0., 0.)), 500.)
        self.room.answer(places(2, value=100., give=1.))
        self.assertIsNone(self.it.ends[-1].held if self.it.ends else self.it.done[-1].ends[-1].held)

    def test_an_end_on_a_model_is_kept(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            photo = folder / "a.jpg"
            photo.touch()
            ends = [End(photo, {photo: (1., 2., 3.)}, None, Held("box.3mf", (10., 20.5, 30.)), 812.34, searched=True, sure=True), End(photo, {photo: (7., 8., 3.)}, ("K1", "+Z"), sure=True)]
            self.it.done = [Taken("distance", ends, self.room, 42., 1., known=True, name="Box to cube")]
            kept = json.loads(json.dumps(self.it.write(folder)))
            self.it.read(kept, folder)
            again = self.it.done[0].ends
            self.assertEqual([(end.held, end.far) for end in again], [(Held("box.3mf", (10., 20.5, 30.)), 812.34), (None, 0.)])
            self.assertEqual(self.it.write(folder), kept)
            kept[0]["ends"][0]["model"] = ["box.3mf", 1]
            self.it.read(kept, folder)
            self.assertEqual(self.it.done, [])

    def test_an_area_takes_as_many_corners_as_are_clicked(self):
        self.it.where(True)
        self.it.measure("area")
        for n, at in enumerate(((.1, .5), (.2, .5), (.3, .5), (.4, .5)), 1):
            self.flat(at, n)
            self.room.answer(seen(True))
            self.assertEqual((len(self.it.ends), self.it.done, self.it.to_come), (n, [], max(3 - n, 1)))
        self.it.click(A, (.7, .7), 3.)  # a fifth one, which is taken back
        self.room.answer(places(5))
        self.room.answer(places(5))
        self.room.answer(seen(True))
        self.assertTrue(self.it.back())
        self.it.click(A, (.001, .626), 3.)  # the first corner again, where the room says it is
        self.assertEqual((len(self.it.done), self.it.ends, len(self.it.done[0].ends)), (1, [], 4))
        self.room.answer(places(4, value=250000., give=5000., around=2000.))
        self.assertEqual(self.texts(), ["0.25 ± 0.005 m², 2000 mm around"])
        self.assertFalse(self.it.finish())

    def test_enter_closes_an_area_of_three_corners(self):
        self.it.where(True)
        self.it.measure("area")
        for n, at in enumerate(((.1, .5), (.2, .5)), 1):
            self.flat(at, n)
            self.room.answer(seen(True))
            self.assertFalse(self.it.finish())
        self.flat((.3, .6), 3)
        self.room.answer(seen(True))
        self.assertTrue(self.it.finish())
        self.room.answer(places(3, value=5210., give=80., around=400.))
        self.assertEqual(self.texts(), ["52.1 ± 0.8 cm², 400 mm around"])

    def test_an_area_is_kept(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            photo = folder / "a.jpg"
            photo.touch()
            ends = [End(photo, {photo: (float(n), 2., 3.)}, ("K1", "+Z"), sure=True) for n in range(5)]
            self.it.done = [Taken("area", ends, self.room, 250000., 5000., 2000., known=True)]
            kept = json.loads(json.dumps(self.it.write(folder)))
            self.it.read(kept, folder)
            self.assertEqual((len(self.it.done[0].ends), self.it.done[0].text), (5, "0.25 ± 0.005 m², 2000 mm around"))
            kept[0]["ends"] = kept[0]["ends"][:2]
            self.it.read(kept, folder)
            self.assertEqual(self.it.done, [])

    def test_steps_back(self):
        self.distance()
        self.sure((.2, .2))
        self.assertTrue(self.it.back())
        self.assertEqual((len(self.it.done), self.it.ends), (1, []))
        self.assertTrue(self.it.back())
        self.assertFalse(self.it.back())

    def test_digits(self):
        self.assertEqual([written("distance", 100.04, .3), written("height", 267.2, 5.4), written("angle", 90.2, 1.4)], ["100 ± 0.3 mm", "267 ± 5 mm", "90 ± 1°"])
        self.assertEqual([written("area", 1234567., 20000.), written("area", 1234567., 1200.), written("area", 99000., 50.), written("area", 400., 30.)],
                         ["1.23 ± 0.02 m²", "1.235 ± 0.001 m²", "990 ± 0.5 cm²", "4 ± 0.3 cm²"])


if __name__ == "__main__":
    unittest.main()
