"""Known answers: a capture's output folder reaches DevBench absolute (C1946-C1947); no game, no network.

DevBench resolves a relative outDir against the game's working directory, and Mod Organizer's VFS (RootBuilder) turns
that into the instance's overwrite/Root, so a driver's relative shot folder sent its stills there. Run:
python -m unittest -v test_shot_dir

    C1946  configure(shot_dir=RELATIVE) then shot(): the outDir posted is that folder made absolute from the driver's
           current directory
    C1947  shot(out_dir=RELATIVE): the same
"""
import os
import tempfile
import unittest
from unittest.mock import patch

import dbharness as db


class ShotDirTests(unittest.TestCase):
    def setUp(self):
        self.saved = dict(db._cfg)
        self.cwd = os.getcwd()
        self.tmp = tempfile.mkdtemp(prefix="shotdir-")
        os.chdir(self.tmp)
        self.posted = []

    def tearDown(self):
        os.chdir(self.cwd)
        db._cfg.clear()
        db._cfg.update(self.saved)

    def fake_post(self, path, body, timeout=None):
        self.posted.append((path, body))
        return {"ok": True}

    def test_c1946_configured_relative_shot_dir_is_posted_absolute(self):
        db.configure(port=8920, shot_dir=os.path.join("live-b", "W", "shots"))
        with patch.object(db, "post", self.fake_post):
            db.shot("C1946")
        out = self.posted[-1][1]["outDir"]
        self.assertTrue(os.path.isabs(out), f"C1946: outDir {out!r} reached DevBench relative")
        self.assertEqual(os.path.normcase(out), os.path.normcase(os.path.join(self.tmp, "live-b", "W", "shots")))

    def test_c1947_explicit_relative_out_dir_is_posted_absolute(self):
        db.configure(port=8920)
        with patch.object(db, "post", self.fake_post):
            db.shot("C1947", out_dir="stills")
        out = self.posted[-1][1]["outDir"]
        self.assertTrue(os.path.isabs(out), f"C1947: outDir {out!r} reached DevBench relative")
        self.assertEqual(os.path.normcase(out), os.path.normcase(os.path.join(self.tmp, "stills")))


if __name__ == "__main__":
    unittest.main()
