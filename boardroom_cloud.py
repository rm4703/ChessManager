"""Persistence and identity for Boardroom's Streamlit entry point."""
import hashlib
import hmac
import importlib.util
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

ENGINE = Path(__file__).resolve().parent / "lib" / "streamlit-engine.mjs"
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


class Store:
    """One private rehearsal connection or a fresh PostgreSQL connection per transaction."""

    def __init__(self, url=None):
        self.url = url
        self.memory = None if url else sqlite3.connect(":memory:", check_same_thread=False)
        with self.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS br_events (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, day TEXT NOT NULL,
                version INTEGER NOT NULL, data TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS br_users (
                login TEXT PRIMARY KEY, uid TEXT UNIQUE NOT NULL,
                staff TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, digest TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS br_attempts (
                login TEXT PRIMARY KEY, expires BIGINT NOT NULL, attempts INTEGER NOT NULL)""")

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

    def read(self, event_id):
        with self.connection() as db:
            row = self.sql(db, "SELECT data FROM br_events WHERE id=?", (event_id,)).fetchone()
        if row is None:
            raise ValueError("Tournament not found.")
        return json.loads(row[0])

    def create(self, user, action):
        event = engine("create", user, action=action)
        with self.connection() as db:
            self.sql(db, "INSERT INTO br_events VALUES(?,?,?,?,?)",
                     (event["id"], event["name"], event["date"], event["version"], json.dumps(event)))
        return event["id"]

    def change(self, event_id, version, user, action):
        with self.connection() as db:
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
            if action["type"] == "staff" and action["role"] != "Remove":
                staff = action["email"].strip().lower()
                if self.url and not self.sql(db, "SELECT uid FROM br_users WHERE staff=?", (staff,)).fetchone():
                    raise ValueError("Use the assignment ID shown in the staff member’s account.")
            updated = engine("change", user, current, action)
            count = self.sql(db, "UPDATE br_events SET version=?,data=? WHERE id=? AND version=?",
                             (updated["version"], json.dumps(updated), event_id, row[0])).rowcount
            if count != 1:
                raise ValueError("The event changed. Refresh and try again.")

    def account(self, login, password, register):
        login = login.strip().lower()
        if not re.fullmatch(r"[a-z0-9_.-]{3,32}", login) or not 12 <= len(password) <= 128:
            raise ValueError("Use a 3–32 character username and a 12–128 character password.")
        now = int(time.time())
        with self.connection() as db:
            row = self.sql(db, """INSERT INTO br_attempts(login,expires,attempts) VALUES(?,?,1)
                ON CONFLICT(login) DO UPDATE SET
                attempts=CASE WHEN br_attempts.expires<=? THEN 1 ELSE br_attempts.attempts+1 END,
                expires=CASE WHEN br_attempts.expires<=? THEN excluded.expires ELSE br_attempts.expires END
                RETURNING attempts""", (login, now + 600, now, now)).fetchone()
        if row[0] > 15:
            raise ValueError("Too many attempts. Try again in ten minutes.")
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
            else:
                if not record or not hmac.compare_digest(digest, record[3]):
                    raise ValueError("Username or password did not match.")
                uid, staff = record[:2]
            self.sql(db, "DELETE FROM br_attempts WHERE login=?", (login,))
        return {"userId": uid, "email": staff, "name": login}
