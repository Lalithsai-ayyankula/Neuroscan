import hashlib
import os
import secrets
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from cryptography.fernet import Fernet


def connect():
    return psycopg.connect(host="db", user="postgres", dbname="neuroscan",
                           password=os.environ["POSTGRES_PASSWORD"], row_factory=dict_row,
                           connect_timeout=5)


def encrypt(data):
    return Fernet(os.environ["STORAGE_KEY"] + "=").encrypt(data)


def decrypt(data):
    return Fernet(os.environ["STORAGE_KEY"] + "=").decrypt(bytes(data))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def password(value, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.scrypt(value.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()


def migrate():
    with connect() as c:
        c.execute("select pg_advisory_xact_lock(7200981)")
        c.execute("create table if not exists migrations(name text primary key)")
        for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            if c.execute("insert into migrations values(%s) on conflict do nothing returning name", (path.name,)).fetchone():
                c.execute(path.read_text())
        if not c.execute("select 1 from organizations").fetchone():
            org = c.execute("insert into organizations(name) values('Research') returning id").fetchone()
            user = c.execute("insert into users(login,password) values('admin',%s) returning id",
                             (password(os.environ["ADMIN_PASSWORD"]),)).fetchone()
            c.execute("insert into memberships values(%s,%s,'admin')", (org["id"], user["id"]))


def save_file(c, org, name, data):
    return c.execute("insert into files(org,name,digest,content) values(%s,%s,%s,%s) returning id",
                     (org, name, digest(data), encrypt(data))).fetchone()["id"]


def audit(c, user, action, target):
    c.execute("insert into audit_events(org,actor,action,target) values(%s,%s,%s,%s)",
              (user["org"], user["user_id"], action, target))
