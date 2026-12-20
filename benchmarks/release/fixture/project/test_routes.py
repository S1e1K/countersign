import unittest
from routes import target

class Routes(unittest.TestCase):
    def test_mount(self):
        self.assertEqual(target("x.html", "/docs/p/?v=1", "/docs/"), "p/index.html")

    def test_assets(self):
        self.assertEqual(target("p/a.html", "../css/a%20b.css"), "css/a b.css")
