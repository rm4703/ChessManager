"""Persistence and identity for Boardroom's Streamlit entry point."""
import hashlib
import hmac
import importlib.util
import io
import json
import re
import secrets
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from PIL import Image, ImageOps, UnidentifiedImageError

ENGINE = Path(__file__).resolve().parent / "lib" / "streamlit-engine.mjs"
COUNTRIES = json.loads(Path(__file__).with_name("countries.json").read_text(encoding="utf-8"))
PHOTO_LIMIT_MB = 8
GENDERS = ("Male", "Female")
ASSIGNABLE_ROLES = ("Player", "Organizer", "Judge", "Arbiter", "Administrator")
NODE = ([sys.executable, "-m", "nodejs_wheel"]
        if importlib.util.find_spec("nodejs_wheel") else ["node"])


def engine(operation, user=None, event=None, action=None):
    request = dict(operation=operation, user=user, event=event, action=action)
    result = subprocess.run(
        [*NODE, str(ENGINE)], input=json.dumps(request), capture_output=True,
        encoding="utf-8", check=True, timeout=30,
    )
    reply = json.loads(result.stdout)
    if "error" in reply:
        raise ValueError(reply["error"])
    return reply["value"]


def profile_thumbnail(data):
    if data is None:
        return None
    if len(data) > PHOTO_LIMIT_MB * 1024 * 1024:
        raise ValueError(f"Choose a photo of {PHOTO_LIMIT_MB} MB or smaller.")
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > 25_000_000:
                raise ValueError("Choose a photo under 25 megapixels.")
            image.draft("RGB", (512, 512))
            small = ImageOps.fit(ImageOps.exif_transpose(image), (128, 128),
                                 method=Image.Resampling.LANCZOS).convert("RGBA")
            clean = Image.new("RGB", small.size, "white")
            clean.paste(small, mask=small.getchannel("A"))
            output = io.BytesIO()
            clean.save(output, "JPEG", quality=85, optimize=True)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("Choose a readable JPG, PNG or WebP photo.") from error


def mobile_number(value):
    number = re.sub(r"[ ().-]", "", (value or "").strip())
    if number.startswith("00"):
        number = "+" + number[2:]
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", number):
        raise ValueError("Enter your mobile number with its country calling code, for example +86 138 0000 0000.")
    return number


class Store:
    """One private rehearsal connection or a fresh PostgreSQL connection per transaction."""

    def __init__(self, url=None, *, initialize=True):
        self.url = url
        self.memory = None if url else sqlite3.connect(":memory:", check_same_thread=False)
        if self.memory is not None:
            self.memory.execute("PRAGMA foreign_keys=ON")
        if initialize:
            self.ensure_schema()

    def ensure_schema(self):
        with self.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS br_events (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, day TEXT NOT NULL,
                version INTEGER NOT NULL, data TEXT NOT NULL)""")
            identity = ("staff_number BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE, login TEXT PRIMARY KEY"
                        if self.url else "staff_number INTEGER PRIMARY KEY AUTOINCREMENT, login TEXT NOT NULL UNIQUE")
            db.execute(f"""CREATE TABLE IF NOT EXISTS br_users (
                {identity}, uid TEXT UNIQUE NOT NULL,
                staff TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, digest TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS br_profiles (
                uid TEXT PRIMARY KEY REFERENCES br_users(uid) ON DELETE CASCADE, full_name TEXT NOT NULL,
                country TEXT NOT NULL, thumbnail BYTEA, mobile TEXT,
                gender TEXT CHECK (gender IN ('Male','Female')))""")
            db.execute("""CREATE TABLE IF NOT EXISTS br_walkin_contacts (
                event_id TEXT REFERENCES br_events(id) ON DELETE CASCADE,
                player_id INTEGER NOT NULL, mobile TEXT NOT NULL, PRIMARY KEY(event_id,player_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS br_attempts (
                login TEXT PRIMARY KEY, expires BIGINT NOT NULL, attempts INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS br_roles (
                uid TEXT PRIMARY KEY REFERENCES br_users(uid) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('Player','Organizer','Judge','Arbiter','Administrator','Superadmin')))""")

    @contextmanager
    def connection(self):
        if self.memory is not None:
            with self.memory:
                yield self.memory
        else:
            import psycopg
            try:
                with psycopg.connect(self.url, connect_timeout=8) as db:
                    yield db
            except psycopg.OperationalError as error:
                raise ValueError("Cannot reach the tournament database. Check DATABASE_URL and the database status.") from error

    def sql(self, db, query, args):
        return db.execute(query.replace("?", "%s") if self.url else query, args)

    def list_events(self):
        with self.connection() as db:
            return db.execute("SELECT id,name,day FROM br_events ORDER BY day DESC,name,id").fetchall()

    def _role(self, db, uid):
        row = self.sql(db, """SELECT COALESCE(r.role,'Player') FROM br_users u
            LEFT JOIN br_roles r ON r.uid=u.uid WHERE u.uid=?""", (uid,)).fetchone()
        if row:
            return row[0]
        return "Player" if self.memory is not None and uid.startswith("demo-") else None

    def site_role(self, user):
        with self.connection() as db:
            return self._role(db, user["userId"])

    @property
    def staff_number_column(self):
        return "staff_number" if self.url else "rowid"

    def staff_ids(self, addresses):
        addresses = tuple(set(addresses))
        if not addresses:
            return {}
        placeholders = ",".join("?" for _ in addresses)
        with self.connection() as db:
            rows = self.sql(db, f"SELECT staff,{self.staff_number_column} FROM br_users WHERE staff IN ({placeholders})",
                            addresses).fetchall()
        return {address: f"S{number:04d}" for address, number in rows}

    def require_superadmin(self, db, user):
        if not user or self._role(db, user["userId"]) != "Superadmin":
            raise ValueError("Superadmin access is required.")

    def directory(self, user):
        with self.connection() as db:
            self.require_superadmin(db, user)
            return db.execute(f"""SELECT u.uid,u.login,COALESCE(r.role,'Player'),p.full_name,p.country,p.gender,
                u.{self.staff_number_column} FROM br_users u
                LEFT JOIN br_profiles p ON p.uid=u.uid
                LEFT JOIN br_roles r ON r.uid=u.uid ORDER BY u.login""").fetchall()

    def delete_accounts(self, user, uids, confirmation):
        with self.connection() as db:
            self.require_superadmin(db, user)
            targets = tuple(set(uids))
            if not targets or user["userId"] in targets:
                raise ValueError("Select one or more accounts other than your own.")
            marks = ",".join("?" for _ in targets)
            query = f"SELECT uid,login FROM br_users WHERE uid IN ({marks}) ORDER BY uid"
            if self.url:
                query += " FOR UPDATE"
            rows = self.sql(db, query, targets).fetchall()
            if len(rows) != len(targets):
                raise ValueError("The account list has changed. Review your selection.")
            if confirmation.strip() != ", ".join(sorted(login for _, login in rows)):
                raise ValueError("Enter the listed usernames exactly to confirm.")
            deleted = self.sql(db, f"""DELETE FROM br_users WHERE uid IN ({marks}) AND NOT EXISTS
                (SELECT 1 FROM br_roles r WHERE r.uid=br_users.uid AND r.role='Superadmin')""", targets)
            if deleted.rowcount != len(targets):
                raise ValueError("Superadmin accounts are protected.")
            self.sql(db, f"DELETE FROM br_attempts WHERE login IN ({marks})", tuple(login for _, login in rows))

    def profile_photo(self, user):
        with self.connection() as db:
            row = self.sql(db, "SELECT thumbnail FROM br_profiles WHERE uid=?", (user["userId"],)).fetchone()
            return bytes(row[0]) if row and row[0] else None

    def own_mobile(self, user):
        with self.connection() as db:
            row = self.sql(db, "SELECT mobile FROM br_profiles WHERE uid=?", (user["userId"],)).fetchone()
            return row[0] or "" if row else ""

    def _save_mobile(self, db, uid, number):
        saved = self.sql(db, """INSERT INTO br_profiles(uid,full_name,country,mobile)
            SELECT uid,'','',? FROM br_users WHERE uid=?
            ON CONFLICT(uid) DO UPDATE SET mobile=excluded.mobile""", (mobile_number(number), uid))
        if saved.rowcount != 1:
            raise ValueError("Sign in again to save your mobile number.")

    def save_mobile(self, user, number):
        with self.connection() as db:
            self._save_mobile(db, user["userId"], number)

    def event_view(self, event_id, user):
        event = self.read(event_id)
        with self.connection() as db:
            account = self.sql(db, "SELECT staff FROM br_users WHERE uid=?", (user["userId"],)).fetchone() if user else None
            if account:
                user = {**user, "email": account[0], "siteRole": self._role(db, user["userId"])}
            elif user and not (self.memory is not None and user["userId"].startswith("demo-")):
                user = None
            view = engine("view", user, event)
            if not account or view["role"] not in ("Administrator", "Organizer", "Arbiter") or event["status"] == "Finished":
                return view
            pending = [p for p in event["players"] if not p["checked"] and not p["withdrawn"]]
            uids = [p["uid"] for p in pending if p.get("uid")]
            phones = {}
            if uids:
                marks = ",".join("?" for _ in uids)
                phones = dict(self.sql(db, f"SELECT uid,mobile FROM br_profiles WHERE uid IN ({marks})", uids).fetchall())
            walkins = dict(self.sql(db, "SELECT player_id,mobile FROM br_walkin_contacts WHERE event_id=?",
                                   (event_id,)).fetchall()) if any(not p.get("uid") for p in pending) else {}
            view["checkinContacts"] = [(p["id"], p["name"], phones.get(p["uid"]) if p.get("uid") else walkins.get(p["id"]))
                                       for p in pending]
            return view

    def save_profile_photo(self, user, data):
        if not user:
            raise ValueError("Sign in to update your profile picture.")
        thumbnail = profile_thumbnail(data)
        if thumbnail is None:
            raise ValueError("Choose a picture to upload.")
        with self.connection() as db:
            # Older accounts can have no profile. Leave unknown details blank.
            saved = self.sql(db, """INSERT INTO br_profiles(uid,full_name,country,thumbnail)
                SELECT uid,'','',? FROM br_users WHERE uid=?
                ON CONFLICT(uid) DO UPDATE SET thumbnail=excluded.thumbnail""",
                (thumbnail, user["userId"]))
            if saved.rowcount != 1:
                raise ValueError("Sign in again to update your profile picture.")

    def assign_role(self, user, uid, role):
        with self.connection() as db:
            self.require_superadmin(db, user)
            if role not in ASSIGNABLE_ROLES:
                raise ValueError("Choose a listed account role.")
            changed = self.sql(db, """INSERT INTO br_roles(uid,role)
                SELECT uid,? FROM br_users WHERE uid=?
                ON CONFLICT(uid) DO UPDATE SET role=excluded.role
                WHERE br_roles.role <> 'Superadmin'""", (role, uid))
            if changed.rowcount != 1:
                raise ValueError("Choose an existing account other than the superadmin.")

    def read(self, event_id):
        with self.connection() as db:
            row = self.sql(db, "SELECT data FROM br_events WHERE id=?", (event_id,)).fetchone()
        if row is None:
            raise ValueError("Tournament not found.")
        return json.loads(row[0])

    def create(self, user, action):
        with self.connection() as db:
            if self.url and (not user or self._role(db, user["userId"]) not in ("Superadmin", "Administrator")):
                raise ValueError("A site administrator can create a tournament.")
            event = engine("create", user, action=action)
            self.sql(db, "INSERT INTO br_events VALUES(?,?,?,?,?)",
                     (event["id"], event["name"], event["date"], event["version"], json.dumps(event)))
        return event["id"]

    def delete_event(self, event_id, version, user, confirmation):
        if not user:
            raise ValueError("Administrator access is required.")
        with self.connection() as db:
            query = "SELECT name,version,data FROM br_events WHERE id=?"
            if self.url:
                query += " FOR UPDATE"
            row = self.sql(db, query, (event_id,)).fetchone()
            if not row:
                raise ValueError("Tournament no longer exists.")
            role = self._role(db, user["userId"])
            if not role or (role not in ("Superadmin", "Administrator") and json.loads(row[2])["owner"] != user["userId"]):
                raise ValueError("Administrator access is required.")
            if confirmation != row[0]:
                raise ValueError("Type the exact tournament name to confirm deletion.")
            if version != row[1] or self.sql(db, "DELETE FROM br_events WHERE id=? AND version=?",
                                             (event_id, version)).rowcount != 1:
                raise ValueError("This tournament has changed. Reopen it and review it before deleting.")

    def change(self, event_id, version, user, action):
        with self.connection() as db:
            if user:
                user = {**user, "siteRole": self._role(db, user["userId"])}
                if not user["siteRole"]:
                    raise ValueError("This account is no longer active.")
            query = "SELECT version,data FROM br_events WHERE id=?"
            if self.url:
                query += " FOR UPDATE"
            row = self.sql(db, query, (event_id,)).fetchone()
            if row is None:
                raise ValueError("Tournament not found.")
            current = json.loads(row[1])
            self_entry = action["type"] == "register" and action.get("self") is True and user
            if self_entry and any(p.get("uid") == user["userId"] for p in current["players"]):
                return
            if not self_entry and row[0] != version:
                raise ValueError("Another result or entry was saved. Refresh the tournament and try again.")
            if action["type"] == "staff":
                staff = action["email"].strip().lower()
                short_id = re.fullmatch(r"s([0-9]{1,18})", staff)
                if short_id:
                    account = self.sql(db, f"SELECT staff FROM br_users WHERE {self.staff_number_column}=?",
                                       (int(short_id[1]),)).fetchone()
                    if not account:
                        raise ValueError("No account has that staff assignment ID.")
                    action = {**action, "email": account[0]}
                elif self.url and action["role"] != "Remove" and not self.sql(
                        db, "SELECT uid FROM br_users WHERE staff=?", (staff,)).fetchone():
                    raise ValueError("Use the assignment ID shown in the staff member’s account.")
            number = None
            if action["type"] == "register":
                action = dict(action)
                number = action.pop("mobile", None)
            updated = engine("change", user, current, action)
            if self_entry and not (self.memory is not None and user["userId"].startswith("demo-")):
                if number is not None:
                    self._save_mobile(db, user["userId"], number)
                elif not self.sql(db, "SELECT uid FROM br_profiles WHERE uid=? AND mobile IS NOT NULL",
                                  (user["userId"],)).fetchone():
                    raise ValueError("Enter a mobile number to register for this tournament.")
            elif action["type"] == "register" and number:
                self.sql(db, "INSERT INTO br_walkin_contacts(event_id,player_id,mobile) VALUES(?,?,?)",
                         (event_id, updated["players"][-1]["id"], mobile_number(number)))
            count = self.sql(db, "UPDATE br_events SET version=?,data=? WHERE id=? AND version=?",
                             (updated["version"], json.dumps(updated), event_id, row[0])).rowcount
            if count != 1:
                raise ValueError("The event changed. Refresh and try again.")

    def account(self, login, password, register, *, full_name="", country=None, photo=None, gender=None, mobile=None):
        login = login.strip().lower()
        if register and login == "superadmin":
            raise ValueError("That username is reserved.")
        if not re.fullmatch(r"[a-z0-9_.-]{3,32}", login) or not 12 <= len(password) <= 128:
            raise ValueError("Use a 3–32 character username and a 12–128 character password.")
        if register:
            full_name = full_name.strip()
            if not full_name or len(full_name.encode("utf-16-le")) > 140:
                raise ValueError("Enter your full name (up to 70 characters).")
            if country not in COUNTRIES:
                raise ValueError("Select your country.")
            if gender is not None and gender not in GENDERS:
                raise ValueError("Choose a listed gender or leave the field blank.")
            mobile = mobile_number(mobile)
        now = int(time.time())
        with self.connection() as db:
            row = self.sql(db, """INSERT INTO br_attempts(login,expires,attempts) VALUES(?,?,1)
                ON CONFLICT(login) DO UPDATE SET
                attempts=CASE WHEN br_attempts.expires<=? THEN 1 ELSE br_attempts.attempts+1 END,
                expires=CASE WHEN br_attempts.expires<=? THEN excluded.expires ELSE br_attempts.expires END
                RETURNING attempts""", (login, now + 600, now, now)).fetchone()
        if row[0] > 15:
            raise ValueError("Too many attempts. Try again in ten minutes.")
        if register:
            thumbnail = profile_thumbnail(photo)
        with self.connection() as db:
            record = self.sql(db, "SELECT uid,staff,salt,digest FROM br_users WHERE login=?", (login,)).fetchone()
            salt = secrets.token_hex(16) if register or not record else record[2]
            digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
            if register:
                uid, staff = str(uuid.uuid4()), f"staff-{secrets.token_hex(8)}@boardroom.local"
                created = self.sql(db, """INSERT INTO br_users(login,uid,staff,salt,digest)
                    VALUES(?,?,?,?,?) ON CONFLICT(login) DO NOTHING""", (login, uid, staff, salt, digest))
                if created.rowcount == 0:
                    raise ValueError("That username is already taken.")
                self.sql(db, "INSERT INTO br_profiles(uid,full_name,country,thumbnail,gender,mobile) VALUES(?,?,?,?,?,?)",
                         (uid, full_name, country, thumbnail, gender, mobile))
                has_photo = thumbnail is not None
            else:
                if not record or not hmac.compare_digest(digest, record[3]):
                    raise ValueError("Username or password did not match.")
                uid, staff = record[:2]
                profile = self.sql(db, """SELECT full_name,NULLIF(country,''),thumbnail IS NOT NULL,gender
                    FROM br_profiles WHERE uid=?""", (uid,)).fetchone()
                full_name, country, has_photo, gender = profile or ("", None, False, None)
            self.sql(db, "DELETE FROM br_attempts WHERE login=?", (login,))
        return {"userId": uid, "email": staff, "name": login, "fullName": full_name,
                "country": country, "hasPhoto": bool(has_photo), "gender": gender}
