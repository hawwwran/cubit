import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from cubit.anywhere import Anywhere, End, written
except (ImportError, ValueError) as error:
    raise unittest.SkipTest(f"needs GTK: {error}")

A, B, C = Path("a.jpg"), Path("b.jpg"), Path("c.jpg")


class FakeRoom:
    """Answers when told to, as the script does: later."""
    known = True

    def __init__(self):
        self.sizes, self.asked = {A: (1000., 800.), B: (1000., 800.), C: (1000., 800.)}, []

    def find(self, photo, spot, done):
        self.asked.append(("find", photo, done))

    def ends(self, ends, done):
        self.asked.append(("ends", ends, done))

    def answer(self, value):
        self.asked.pop(0)[2](value)


def seen(sure, **spots):
    return {"sure": sure, "seen": [{"photo": photo, "line": [[0, 0], [900, 700]], "spot": spots.get(photo.stem)} for photo in (B, C)]}


def spots(*ends, off=0., **more):
    return {"spots": [{A: (1., 1.), B: (2., 2.)} for _ in range(len(ends) or 1)], "off": [off], **more}


class Clicks(unittest.TestCase):
    def setUp(self):
        self.it = Anywhere(Path("unused"), lambda: None)
        self.room = self.it.room = FakeRoom()

    def test_two_sure_places_give_a_distance(self):
        for _ in range(2):
            self.it.click(A, (.5, .5), 3.)
            self.room.answer(seen(True, b=[500, 400]))
            self.assertEqual(set(self.room.asked[0][1][-1]), {A, B})
            self.room.answer(spots(1, 2, size=267.2, give=1.9) if self.it.done else spots())
        self.assertEqual([taken.text for taken in self.it.done], ["267 ± 2 mm"])
        self.assertIsNone(self.it.start)

    def test_a_doubtful_place_gives_no_number_until_the_user_says(self):
        self.it.click(A, (.5, .5), 3.)
        self.room.answer(seen(False, c=[500, 400]))
        self.assertIsNone(self.it.start)
        self.assertEqual(self.it.other(A), B)
        self.it.skip(B)
        self.assertEqual(self.it.other(A), C)
        self.it.agree(C)
        self.room.answer(spots(off=4.))
        self.assertIsNotNone(self.it.start)

    def test_a_place_off_the_line_is_refused(self):
        self.it.click(A, (.5, .5), 3.)
        self.room.answer(seen(False))
        self.it.same(B, (.1, .9), 3.)
        self.room.answer(spots(off=60.))
        self.assertTrue(self.it.missed)
        self.assertIsNotNone(self.it.pending)
        self.assertIsNone(self.it.start)

    def test_a_late_answer_does_not_touch_the_next_place(self):
        self.it.click(A, (.5, .5), 3.)
        self.it.click(A, (.2, .2), 3.)
        self.room.answer(seen(True, b=[500, 400]))
        self.assertFalse(self.it.pending.searched)
        self.assertIsNone(self.it.start)

    def test_putting_an_end_right_measures_again(self):
        self.test_two_sure_places_give_a_distance()
        self.it.same(B, (.4, .4), 2.)
        self.room.answer(spots(off=1.))
        self.room.answer(spots(1, 2, size=250., give=30.))
        self.assertEqual([taken.text for taken in self.it.done], ["250 ± 30 mm"])
        self.assertTrue(self.it.done[0].rough)

    def test_nowhere_else(self):
        self.it.click(A, (.5, .5), 3.)
        self.room.answer({"sure": False, "seen": []})
        self.assertTrue(self.it.nowhere)
        self.assertIsNone(self.it.pending)

    def test_steps_back(self):
        self.test_two_sure_places_give_a_distance()
        self.it.start = End(A, {A: (1., 1., 2.)})
        self.assertTrue(self.it.back())
        self.assertEqual(len(self.it.done), 1)
        self.assertTrue(self.it.back())
        self.assertFalse(self.it.back())

    def test_digits(self):
        self.assertEqual((written(100.04, .3), written(267.2, 5.4)), ("100 ± 0.3 mm", "267 ± 5 mm"))


if __name__ == "__main__":
    unittest.main()
