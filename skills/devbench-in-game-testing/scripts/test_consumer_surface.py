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


class LockToolSurfaceTests(unittest.TestCase):
    """The lock tool's callers are command lines in other projects: its commands, options and names are the contract."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        import tempfile
        cls.home = tempfile.TemporaryDirectory()
        cls.path = os.path.join(HERE, "idle_lock.py")
        old = os.environ.get("IDLE_LOCK_PRIVATE_HOME")
        os.environ["IDLE_LOCK_PRIVATE_HOME"] = cls.home.name
        try:
            spec = importlib.util.spec_from_file_location("idle_lock_surface_under_test", cls.path)
            cls.tool = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.tool)
        finally:
            if old is None:
                os.environ.pop("IDLE_LOCK_PRIVATE_HOME", None)
            else:
                os.environ["IDLE_LOCK_PRIVATE_HOME"] = old
        with open(os.path.join(HERE, "consumer_surface.json"), encoding="utf-8") as f:
            cls.surface = json.load(f)["lock_tool"]
        with open(cls.path, encoding="utf-8") as f:
            cls.source = f.read()

    @classmethod
    def tearDownClass(cls):
        cls.home.cleanup()

    def subparsers(self):
        ap = self.tool.parser()
        return next(a for a in ap._actions if getattr(a, "choices", None) and "hold" in a.choices).choices

    def test_every_listed_command_and_option_is_still_accepted(self):
        subs = self.subparsers()
        self.assertEqual(sorted(set(self.surface["commands"]) - set(subs)), [], "a listed command is gone")
        accepted = {o for s in subs.values() for a in s._actions for o in a.option_strings}
        self.assertEqual(sorted(set(self.surface["options"]) - accepted), [], "a listed option is gone")

    def test_the_classes_names_variables_and_exit_codes_are_unchanged(self):
        self.assertEqual(sorted(self.tool.CLASSES), sorted(self.surface["classes"]))
        for name in self.surface["environment"] + self.surface["file_names"]:
            self.assertIn(f'"{name}', self.source, f"the lock tool no longer names {name}")
        for step in self.surface["log_steps"]:               # other tools read these lines of idle_lock.log
            self.assertTrue(any(form in self.source for form in
                                (f'step="{step}"', f'else "{step}"')), f"the lock tool no longer logs a `{step}` line")
        self.assertEqual((self.tool.EXIT_MEM_CAP, self.tool.class_of_name("x/GAME-LOCK-a"),
                          self.tool.class_of_name("x/SMALL-LOCK-a"), self.tool.class_of_name("x/anything")),
                         (125, "game", "small", "heavy"))
        self.assertEqual(sorted(self.surface["exit_codes"]), ["0", "1", "124", "125", "130", "2", "3"])


if __name__ == "__main__":
    unittest.main()
