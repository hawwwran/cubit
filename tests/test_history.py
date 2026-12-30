import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cubit.history import MOST, History  # noqa: E402


class Fake:
    def __init__(self):
        self.now, self.gone = (), set()

    def state(self):
        return self.now

    def restore(self, state):
        self.now = tuple(one for one in state if one not in self.gone)


class Undoing(unittest.TestCase):
    def setUp(self):
        self.a, self.b = Fake(), Fake()
        self.history = History([self.a, self.b])

    def do(self, fake, *state, where="photo"):
        fake.now = state
        self.history.note(where)

    def test_there_and_back(self):
        self.do(self.a, 1)
        self.do(self.b, 7, where="other")
        self.do(self.a, 1, 2)
        self.history.note("photo")  # nothing new
        self.assertEqual((self.history.undo().where, self.a.now), ("photo", (1,)))
        self.assertEqual((self.history.undo().where, self.b.now), ("other", ()))
        self.history.undo()
        self.assertEqual((self.a.now, self.history.can_undo, self.history.undo()), ((), False, None))
        for _i in range(3):
            self.history.redo()
        self.assertEqual((self.a.now, self.b.now, self.history.can_redo), ((1, 2), (7,), False))

    def test_a_new_step_ends_redo(self):
        self.do(self.a, 1)
        self.history.undo()
        self.do(self.a, 2)
        self.assertFalse(self.history.can_redo)

    def test_what_the_app_did_is_no_step(self):
        self.do(self.a, 1)
        self.a.now = (1.01,)
        self.history.accept(self.a)
        self.history.note("photo")
        self.history.undo()
        self.assertEqual((self.a.now, self.history.can_undo), ((), False))

    def test_steps_without_effect_are_left_out(self):
        self.do(self.a, 1)
        self.do(self.a, 1, "deleted")
        self.a.gone.add("deleted")
        self.a.now = (1,)
        self.history.accept(self.a)
        self.history.undo()
        self.assertEqual(self.a.now, ())

    def test_not_for_ever(self):
        for i in range(MOST + 5):
            self.do(self.a, i)
        self.assertEqual(sum(1 for _i in iter(self.history.undo, None)), MOST)


if __name__ == "__main__":
    unittest.main()
