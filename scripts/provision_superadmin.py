"""Provision the initial superadmin in a new PostgreSQL deployment."""
import getpass
import hashlib
import os
import secrets
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from boardroom_cloud import Store


def main():
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Set DATABASE_URL to the target PostgreSQL database.")
    store = Store(url)
    password = getpass.getpass("New superadmin password: ")
    if not 12 <= len(password) <= 128 or password != getpass.getpass("Confirm password: "):
        sys.exit("Use matching passwords of 12–128 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()
    uid = str(uuid.uuid4())
    staff = f"staff-{secrets.token_hex(8)}@boardroom.local"
    with store.connection() as db:
        created = db.execute("""INSERT INTO br_users(login,uid,staff,salt,digest)
            VALUES('superadmin',%s,%s,%s,%s) ON CONFLICT(login) DO NOTHING""",
            (uid, staff, salt.hex(), digest))
        if not created.rowcount:
            sys.exit("Username superadmin is already in use. No account was changed.")
        db.execute("INSERT INTO br_roles(uid,role) VALUES(%s,'Superadmin')", (uid,))
    print("Superadmin created. Sign in as superadmin and open User management.")


if __name__ == "__main__":
    main()
