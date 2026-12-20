import unittest
from retest import pages

class Retest(unittest.TestCase):
    def test_self(self):
        self.assertEqual(pages({"index.html":[]},["index.html"]), ["index.html"])

    def test_chain(self):
        self.assertEqual(pages({"index.html":["a.css"],"a.css":["b.css"]},["b.css"]), ["index.html"])
