"""Exercise Boardroom's Streamlit storage adapter with the shared tournament engine."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from boardroom_cloud import Store, engine


class TournamentFlow(unittest.TestCase):
    def test_site_roles(self):
        store = Store()
        self.addCleanup(store.memory.close)
        password = "private test password"
        with self.assertRaises(ValueError):
            store.account("SuperAdmin", password, True)
        root, owner, player = [store.account(name, password, True) for name in ("root_test","owner","player")]
        store.memory.execute("INSERT INTO br_roles VALUES(?, 'Superadmin')", (root["userId"],))
        eid = store.create(owner, dict(name="Open", venue="Club", date="2026-12-01",
                                       time="10+5", format="Round robin"))
        self.assertEqual(len(store.directory(root)), 3)
        with self.assertRaises(ValueError):
            store.directory(owner)
        with self.assertRaises(ValueError):
            store.assign_role({**player, "siteRole":"Superadmin"}, player["userId"], "Administrator")
        with self.assertRaises(ValueError):
            store.assign_role(root, root["userId"], "Player")
        with self.assertRaises(ValueError):
            store.assign_role(root, player["userId"], "Superadmin")
        for role in ("Organizer","Judge","Arbiter","Administrator","Player"):
            store.assign_role(root, player["userId"], role)
            self.assertEqual(engine("view", {**player,"siteRole":store.site_role(player)},
                                    store.read(eid))["role"], role)
        with self.assertRaises(ValueError):
            store.change(eid, 1, {**player,"siteRole":"Administrator"},
                         dict(type="staff",email=player["email"],role="Arbiter"))
        store.change(eid, 1, root, dict(type="staff",email=player["email"],role="Arbiter"))

    def test_shared_event(self):
        store = Store()
        self.addCleanup(store.memory.close)
        password = "private test password"
        admin, arbiter, *players = [
            store.account(name, password, True)
            for name in ("admin", "arbiter", "player_a", "player_b", "player_c", "player_d")
        ]
        self.assertEqual(admin, store.account("ADMIN", password, False))
        with self.assertRaises(ValueError):
            store.account("admin", "a different password", False)
        eid = store.create(admin, dict(name="Club cup", venue="Hall", date="2026-12-01",
                                       time="10+5", format="Round robin"))
        def change(user, kind, **fields):
            store.change(eid, store.read(eid)["version"], user, dict(type=kind, **fields))
        change(admin, "staff", email=arbiter["email"], role="Arbiter")
        old_version = store.read(eid)["version"]
        for player in players:
            registration = {"type": "register", "self": True, "name": player["name"], "checkIn": True}
            store.change(eid, old_version, player, registration)
            store.change(eid, old_version, player, registration)
        self.assertEqual(len(store.read(eid)["players"]), 4)
        with self.assertRaises(ValueError):
            store.change(eid, old_version, admin, {"type": "start"})
        with self.assertRaises(ValueError):
            change(players[0], "start")
        change(arbiter, "start")
        for n in range(1, 4):
            current = store.read(eid)["rounds"][-1]
            self.assertEqual((current["n"], current["state"]), (n, "Published"))
            for board, game in enumerate(current["games"]):
                change(players[game["w"] - 1], "report", round=n, board=board, result="1–0")
                change(arbiter, "result", round=n, board=board, result="1–0")
        public = engine("view", None, store.read(eid))
        self.assertEqual(public["status"], "Finished")
        self.assertEqual(sum(p["points"] for p in public["standings"]), 6)
        self.assertEqual(public["audit"], [])


@unittest.skipUnless(importlib.util.find_spec("streamlit"), "Streamlit dependency is unavailable")
class RehearsalScreen(unittest.TestCase):
    def test_open_rehearsal(self):
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        with patch.dict("os.environ", {"DATABASE_URL": ""}):
            app = AppTest.from_file(str(ROOT / "streamlit_app.py")).run(timeout=30)
            self.assertFalse(list(app.exception))
            self.assertTrue(any(s.value == "Tournaments" for s in app.subheader))
            next(b for b in app.button if b.label.startswith("Friday Club Cup")).click()
            app.run(timeout=30)
            self.assertFalse(list(app.exception))
            self.assertTrue(any(t.label == "Pairings" for t in app.tabs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
