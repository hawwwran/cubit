import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk  # noqa: F401
except (ImportError, ValueError) as error:
    raise unittest.SkipTest(f"needs GTK: {error}")

from cubit.measuring import End, Measuring, Taken, written  # noqa: E402
from cubit.room import Rooms  # noqa: E402

A, B, C = Path("a.jpg"), Path("b.jpg"), Path("c.jpg")
FRAME = 0., 0., 1000., 800.


class FakeRoom:
    """Answers when told to, as the script does: later."""
    known, surface = True, ("K1", "+Z")

    def __init__(self):
        self.photos, self.asked = [A, B, C], []
        self.sizes = {photo: (1000., 800.) for photo in self.photos}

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
        self.assertEqual((kind, [set(sight) for sight, _on in ends]), ("height", [{A, B}, {A}]))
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
        self.assertEqual([len(sight) for sight, _on in ends], [1, 2])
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
        self.it._alone[A] = alone = FakeRoom()
        alone.photos = [A]
        self.it._again()
        self.assertEqual((self.texts(), alone.asked), (["?"], []))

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
            taken = Taken("distance", ends, self.room, 120., 2., known=True, hidden=True)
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

    def test_steps_back(self):
        self.distance()
        self.sure((.2, .2))
        self.assertTrue(self.it.back())
        self.assertEqual((len(self.it.done), self.it.ends), (1, []))
        self.assertTrue(self.it.back())
        self.assertFalse(self.it.back())

    def test_digits(self):
        self.assertEqual([written("distance", 100.04, .3), written("height", 267.2, 5.4), written("angle", 90.2, 1.4)], ["100 ± 0.3 mm", "267 ± 5 mm", "90 ± 1°"])


if __name__ == "__main__":
    unittest.main()
