"""Exercise Boardroom's Streamlit storage adapter with the shared tournament engine."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from boardroom_cloud import Store, engine


class TournamentFlow(unittest.TestCase):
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
            self.assertEqual(app.title[0].value, "Tournament desk")
            next(b for b in app.button if b.label.startswith("Friday Club Cup")).click()
            app.run(timeout=30)
            self.assertFalse(list(app.exception))
            self.assertEqual(app.title[0].value, "Friday Club Cup")


if __name__ == "__main__":
    unittest.main(verbosity=2)
