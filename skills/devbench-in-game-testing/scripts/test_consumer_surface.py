"""Known answers: every harness name an outside consumer is known to call still exists; no game.
Run: python -m unittest -v test_consumer_surface

consumer_surface.json, beside this file, is the list. A name is removed from the harness only together with its
entry there and a note to the consumer; this test is what makes forgetting that loud.
"""
import json
import os
import unittest

import dbharness as db

HERE = os.path.dirname(os.path.abspath(__file__))


class ConsumerSurfaceTests(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(HERE, "consumer_surface.json"), encoding="utf-8") as f:
            self.surface = json.load(f)

    def test_every_listed_name_exists(self):
        for consumer, entry in self.surface["consumers"].items():
            self.assertTrue(entry["names"], f"{consumer} lists no names")
            missing = [n for n in entry["names"] if not hasattr(db, n)]
            self.assertEqual(missing, [], f"{consumer} calls names the harness no longer has")

    def test_listed_environment_settings_are_still_read(self):
        with open(db.__file__, encoding="utf-8") as f:
            source = f.read()
        for name in self.surface["environment"]:
            self.assertIn(f'"{name}"', source, f"the harness no longer reads {name}")


if __name__ == "__main__":
    unittest.main()
