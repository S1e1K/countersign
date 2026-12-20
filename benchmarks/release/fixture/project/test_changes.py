import unittest
from changes import delta

class Changes(unittest.TestCase):
    def test_edit(self):
        self.assertEqual(delta({"x":"1"}, {"x":"2"})["edited"], ["x"])

    def test_move(self):
        self.assertEqual(delta({"x":"1"}, {"z":"1"})["moved"], [("x","z")])
