"""Exercise Boardroom's Streamlit storage adapter with the shared tournament engine."""
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from boardroom_cloud import Store, engine


class TournamentFlow(unittest.TestCase):
    def test_superadmin_account_deletion(self):
        store = Store()
        self.addCleanup(store.memory.close)
        password = "private test password"
        def register(login):
            return store.account(login, password, True, full_name=login, country="LK", mobile="+12025550111")
        root, protected, owner, player = [register(name) for name in ("root", "protected", "owner", "player")]
        store.memory.executemany("INSERT INTO br_roles VALUES(?, 'Superadmin')", [(u["userId"],) for u in (root,protected)])
        store.assign_role(root, owner["userId"], "Administrator")
        eid = store.create(owner, dict(name="Open", venue="Club", date="2026-12-01", time="5+0", format="Round robin"))
        store.change(eid, 1, player, {"type":"register","self":True,"name":"Player"})
        event = store.read(eid)
        targets = [owner["userId"], player["userId"]]
        for actor, selection, confirmation in [(owner,targets,"owner, player"), (None,targets,"owner, player"),
                                               (root,targets,"wrong"), (root,[root["userId"]],"root"),
                                               (root,[player["userId"],protected["userId"]],"player, protected")]:
            with self.assertRaises(ValueError):
                store.delete_accounts(actor, selection, confirmation)
        self.assertEqual(store.account("player", password, False), player)
        original_code = store.staff_ids([player["email"]])[player["email"]]
        store.delete_accounts(root, targets, "owner, player")
        self.assertEqual(event, store.read(eid))
        self.assertEqual(len(store.directory(root)), 2)
        self.assertIsNone(store.site_role(owner))
        self.assertEqual(store.event_view(eid, owner)["role"], "Spectator")
        with self.assertRaises(ValueError):
            store.account("player", password, False)
        with self.assertRaises(ValueError):
            store.change(eid, event["version"], owner, {"type":"attendance","player":1})
        with self.assertRaises(ValueError):
            store.delete_event(eid, event["version"], owner, "Open")
        self.assertEqual(store.memory.execute("SELECT COUNT(*) FROM br_profiles WHERE uid IN (?,?)", targets).fetchone()[0], 0)
        replacement = register("player")
        self.assertNotEqual(original_code, store.staff_ids([replacement["email"]])[replacement["email"]])

    def test_checkin_calls(self):
        store = Store()
        self.addCleanup(store.memory.close)
        def signup(login, number):
            return store.account(login, "private test password", True, full_name=login, country="LK", mobile=number)
        for invalid in ("", "call me", "+00", "+1 202 555 0111 ext 9"):
            with self.assertRaises(ValueError):
                signup("player", invalid)
        owner = signup("owner", "+1 202 555 0100")
        player = signup("player", "001 (202) 555-0111")
        desk = signup("desk", "+12025550112")
        eid = store.create(owner, dict(name="Open", venue="Club", date="2026-12-01", time="5+0", format="Round robin"))
        def change(actor, **action):
            store.change(eid, store.read(eid)["version"], actor, action)
        change(owner, type="staff", email=desk["email"], role="Organizer")
        change(player, type="register", name="Player", **{"self":True})
        change(desk, type="register", name="Walk-in", mobile="+1 202 555 0113")
        contacts = [(1,"Player","+12025550111"), (2,"Walk-in","+12025550113")]
        for official in (owner, desk):
            self.assertEqual(store.event_view(eid, official)["checkinContacts"], contacts)
        for viewer in (None, player, {**player,"email":desk["email"],"siteRole":"Administrator"}):
            self.assertNotIn("checkinContacts", store.event_view(eid, viewer))
        self.assertNotIn("+1202555", str(store.read(eid)))
        store.save_mobile(player, "+1 202 555 0114")
        self.assertEqual(store.event_view(eid, desk)["checkinContacts"][0][2], "+12025550114")
        change(player, type="attendance", player=1)
        self.assertEqual(store.event_view(eid, desk)["checkinContacts"], contacts[1:])
        store.delete_event(eid, store.read(eid)["version"], owner, "Open")
        self.assertEqual(store.memory.execute("SELECT COUNT(*) FROM br_walkin_contacts").fetchone()[0], 0)

    def test_upload_and_replace_profile_photo(self):
        store = Store()
        self.addCleanup(store.memory.close)
        password = "private test password"
        user = store.account("asha", password, True, mobile="+12025550111", full_name="Asha Silva", country="LK", gender="Female")
        other = store.account("mateo", password, True, mobile="+12025550111", full_name="Mateo", country="IT")
        for color in ("red", "blue"):
            upload = io.BytesIO()
            Image.new("RGB", (400, 240), color).save(upload, "PNG")
            store.save_profile_photo(user, upload.getvalue())
            with Image.open(io.BytesIO(store.profile_photo(user))) as thumb:
                self.assertEqual((thumb.format, thumb.size), ("JPEG", (128, 128)))
                r, _, b = thumb.getpixel((64, 64))
                self.assertEqual(r > b, color == "red")
        current = store.profile_photo(user)
        for invalid in (None, b"invalid"):
            with self.assertRaises(ValueError):
                store.save_profile_photo(user, invalid)
            self.assertEqual(current, store.profile_photo(user))
        self.assertEqual(store.account("asha", password, False), {**user, "hasPhoto": True})
        self.assertIsNone(store.profile_photo(other))
        store.memory.execute("DELETE FROM br_profiles WHERE uid=?", (other["userId"],))
        store.save_profile_photo(other, upload.getvalue())
        legacy = store.account("mateo", password, False)
        self.assertEqual((legacy["hasPhoto"], legacy["country"], legacy["fullName"]), (True, None, ""))
        for missing in (None, {"userId": "unknown"}):
            with self.assertRaises(ValueError):
                store.save_profile_photo(missing, upload.getvalue())

    def test_delete_tournament(self):
        store = Store()
        self.addCleanup(store.memory.close)
        owner, player, admin = [store.account(n, "private test password", True, mobile="+12025550111", full_name=n, country="LK")
                                for n in ("owner", "player", "admin")]
        store.memory.execute("INSERT INTO br_roles VALUES(?, 'Administrator')", (admin["userId"],))
        details = dict(name="Club Open", venue="Club", date="2026-12-01", time="10+5", format="Round robin")
        eid, other = [store.create(owner, details) for _ in range(2)]
        for actor, version, confirmation in [(None, 1, "Club Open"), ({**player, "siteRole":"Administrator"}, 1, "Club Open"),
                                            (owner, 1, ""), (admin, 0, "Club Open")]:
            with self.assertRaises(ValueError):
                store.delete_event(eid, version, actor, confirmation)
        store.delete_event(eid, 1, admin, "Club Open")
        self.assertEqual([row[0] for row in store.list_events()], [other])
        with self.assertRaises(ValueError):
            store.read(eid)
        store.delete_event(other, 1, owner, "Club Open")
        self.assertEqual(store.account("player", "private test password", False), player)

    def test_registration_profile(self):
        store = Store()
        self.addCleanup(store.memory.close)
        password = "private test password"
        def signup(name, country, photo=None, gender=None):
            return store.account("arya", password, True, mobile="+12025550111", full_name=name, country=country, photo=photo, gender=gender)
        with self.assertRaises(ValueError):
            signup("Arya Silva", "LK", gender="invalid")
        for name, country, photo in [(" ", "LK", None), ("Arya Silva", "", None),
                                     ("Arya Silva", "XX", None), ("Arya Silva", "LK", b"invalid")]:
            with self.assertRaises(ValueError):
                signup(name, country, photo)
        with io.BytesIO() as upload:
            Image.new("RGBA", (400, 240), (255, 0, 0, 128)).save(upload, "PNG")
            user = signup("  Arya Silva  ", "LK", upload.getvalue(), gender="Female")
        self.assertEqual(user["gender"], "Female")
        self.assertEqual(user, store.account("arya", password, False))
        self.assertEqual((user["fullName"], user["country"]), ("Arya Silva", "LK"))
        with Image.open(io.BytesIO(store.profile_photo(user))) as saved:
            self.assertEqual((saved.format, saved.size), ("JPEG", (128, 128)))
        with self.assertRaises(ValueError):
            signup("Someone Else", "US")
        self.assertEqual(user, store.account("arya", password, False))
        no_photo = store.account("marie", password, True, mobile="+12025550111", full_name="Marie Roy", country="CA")
        self.assertIsNone(store.profile_photo(no_photo))
        self.assertIsNone(store.account("marie", password, False)["gender"])
        # Pre-existing logins and provisioned staff can have no profile row.
        store.memory.execute("DELETE FROM br_profiles WHERE uid=?", (no_photo["userId"],))
        legacy = store.account("marie", password, False)
        self.assertEqual((legacy["name"], legacy["fullName"], legacy["hasPhoto"]), ("marie", "", False))

    def test_site_roles(self):
        store = Store()
        self.addCleanup(store.memory.close)
        password = "private test password"
        with self.assertRaises(ValueError):
            store.account("SuperAdmin", password, True)
        root, owner, player = [store.account(name, password, True, mobile="+12025550111", full_name=name, country="LK")
                               for name in ("root_test","owner","player")]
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
        ids = store.staff_ids([root["email"], player["email"]])
        self.assertRegex(ids[player["email"]], r"^S[0-9]{4}$")
        self.assertNotEqual(ids[root["email"]], ids[player["email"]])
        with self.assertRaises(ValueError):
            store.change(eid, 2, root, dict(type="staff",email="S9999",role="Remove"))
        store.change(eid, 2, root, dict(type="staff",email=ids[player["email"]].lower(),role="Organizer"))
        self.assertEqual(store.read(eid)["staff"], [{"email":player["email"],"role":"Organizer"}])
        self.assertEqual(engine("view", player, store.read(eid))["role"], "Organizer")
        store.change(eid, 3, root, dict(type="staff",email=ids[player["email"]],role="Remove"))
        self.assertEqual(store.read(eid)["staff"], [])

    def test_shared_event(self):
        store = Store()
        self.addCleanup(store.memory.close)
        password = "private test password"
        admin, arbiter, *players = [
            store.account(name, password, True, mobile="+12025550111", full_name=name, country="LK")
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
    def test_live_rerun_gets_current_store(self):
        from unittest.mock import Mock, patch
        from streamlit.testing.v1 import AppTest

        old_store = Mock(spec=["list_events", "ensure_schema"])
        old_store.list_events.return_value = []
        current_store = Mock(spec=Store)
        current_store.list_events.return_value = []
        with patch("streamlit.secrets", {"DATABASE_URL": "test-photo-hot-reload"}):
            app = AppTest.from_file(str(ROOT / "streamlit_app.py"))
            with patch("boardroom_cloud.Store", return_value=old_store):
                app.run(timeout=30)
            self.assertFalse(list(app.exception))
            with patch("boardroom_cloud.Store", return_value=current_store):
                app.run(timeout=30)
            self.assertFalse(list(app.exception))
        old_store.ensure_schema.assert_called_once()
        current_store.ensure_schema.assert_not_called()
        current_store.list_events.assert_called_once()

    def test_open_rehearsal(self):
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        with patch.dict("os.environ", {"DATABASE_URL": ""}), patch("streamlit.secrets", {}):
            app = AppTest.from_file(str(ROOT / "streamlit_app.py")).run(timeout=30)
            self.assertFalse(list(app.exception))
            self.assertTrue(any(s.value == "Tournaments" for s in app.subheader))
            next(b for b in app.button if b.label.startswith("Friday Club Cup")).click()
            app.run(timeout=30)
            self.assertFalse(list(app.exception))
            self.assertTrue(any(t.label == "Pairings" for t in app.tabs))
            confirmation = next(t for t in app.text_input if t.label.startswith("Type the exact tournament name"))
            confirmation.set_value("Friday Club Cup")
            next(b for b in app.button if b.label == "Permanently delete tournament").click()
            app.run(timeout=30)
            self.assertFalse(list(app.exception))
            self.assertTrue(any("Deleted tournament: Friday Club Cup" in s.value for s in app.success))
            self.assertFalse(any(b.label.startswith("Friday Club Cup") for b in app.button))


if __name__ == "__main__":
    unittest.main(verbosity=2)
