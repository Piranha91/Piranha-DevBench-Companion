"""Known answers: actor_census lists every actor in the loaded grid and says when the list cannot be trusted (C2190-C2192);
no game, no network. Run: python -m unittest -v test_actor_census

    C2190  a full grid: the request is the whole loaded grid (radius 0), each actor carries formId, name, position and its
           actor block, refs without a formId are dropped, and the census is complete with own and player named
    C2191  a truncated answer, an answer without count/truncated, one that does not list the player, and an error answer
           are each incomplete with a reason naming the cause
    C2192  an actor far from the player is still listed (radius 0 is the grid, not a circle around the player), and the
           limit reaches the request
"""
import math
import unittest
from unittest.mock import patch

import dbharness as db

FAR = "0x000A2222"


def actor(fid, x, y, z, name="npc"):
    return {"formId": fid, "formType": "ACHR", "name": name, "position": [x, y, z],
            "actor": {"alive": True, "loaded3D": True}}


def grid():
    return [actor(db.PLAYER, 0.0, 0.0, 0.0, "Prisoner"), actor("0xFF000801", 10.0, 0.0, 0.0, "Prisoner"),
            actor("0x000A1111", 299.0, 0.0, 200.0, "Solitude Guard"), {"formType": "ACHR", "name": "no id"}]


class CensusTests(unittest.TestCase):
    def setUp(self):
        self.posted = []
        self.answer = None

    def fake_post(self, tool, args, timeout=600):
        self.posted.append((tool, dict(args)))
        return self.answer

    def census(self, answer, **kw):
        self.answer = answer
        with patch.object(db, "post", self.fake_post):
            return db.actor_census(**kw)

    def test_c2190_full_grid_is_complete(self):
        refs = grid()
        c = self.census({"count": 3, "returned": 3, "truncated": False, "refs": refs},
                        own=["0xFF000801", "0xFF000801", None])
        self.assertEqual(self.posted, [("inspect", {"kind": "refs", "formType": "ACHR", "radius": 0, "limit": 500})],
                         "C2190: the census did not ask for the whole loaded grid")
        self.assertIs(c["complete"], True, f"C2190: census not complete: {c.get('why')}")
        self.assertNotIn("why", c, "C2190: a complete census carries a why")
        got = {a["formId"]: a for a in c["actors"]}
        self.assertEqual(sorted(got), sorted([db.PLAYER, "0xFF000801", "0x000A1111"]), "C2190: actors listed wrong")
        g = got["0x000A1111"]
        self.assertEqual((g["name"], g["position"], g["actor"]), ("Solitude Guard", [299.0, 0.0, 200.0],
                                                                 {"alive": True, "loaded3D": True}),
                         "C2190: an actor's fields were not kept")
        self.assertEqual(c["own"], ["0xFF000801"], "C2190: own stand-ins not sorted and de-duplicated")
        self.assertEqual(c["player"], db.PLAYER, "C2190: player not named")
        self.assertEqual((c["count"], c["returned"], c["truncated"]), (3, 3, False), "C2190: counts not carried")
        self.assertIsInstance(c["t"], float, "C2190: no time stamp")

    def test_c2191_untrustworthy_answers_are_incomplete(self):
        refs = grid()
        cases = [
            ("truncated", {"count": 9, "returned": 3, "truncated": True, "refs": refs}, "truncated: 3 of 9"),
            ("no count field", {"refs": refs}, "no count/truncated"),
            ("player not listed", {"count": 2, "returned": 2, "truncated": False, "refs": refs[1:]}, "player is not listed"),
            ("error answer", {"error": "inspect failed", "_httpError": 500}, "no refs in the answer"),
        ]
        for label, answer, why in cases:
            c = self.census(answer)
            self.assertIs(c["complete"], False, f"C2191 {label}: census marked complete={c['complete']}")
            self.assertIn(why, c.get("why") or "", f"C2191 {label}: reason {c.get('why')!r} does not name {why!r}")

    def test_c2192_far_actor_listed_and_limit_passed(self):
        refs = grid() + [actor(FAR, 6000.0, 0.0, 0.0, "far woman")]
        c = self.census({"count": 4, "returned": 4, "truncated": False, "refs": refs}, limit=77)
        args = self.posted[-1][1]
        self.assertEqual(args.get("radius"), 0, f"C2192: radius {args.get('radius')!r} is a circle around the player")
        self.assertEqual(args.get("limit"), 77, f"C2192: limit {args.get('limit')!r} did not reach the request")
        far = [a for a in c["actors"] if a["formId"] == FAR]
        self.assertTrue(far and math.dist(far[0]["position"], [6000.0, 0.0, 0.0]) < 0.01,
                        "C2192: an actor 6,000 u from the player was not listed")


if __name__ == "__main__":
    unittest.main()
