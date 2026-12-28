"""Invite-only profiles. Store only one-way verifiers and opaque session markers."""

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from http.cookies import CookieError, SimpleCookie

COOKIE = "__Host-ct"
LIFETIME = 8 * 3600


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def derive(password, salt):
    return hashlib.scrypt(
        password.encode(),
        salt=bytes.fromhex(salt),
        n=2**15,
        r=8,
        p=3,
        maxmem=64 * 1024**2,
        dklen=32,
    ).hex()


def cookie(token):
    return (
        f"{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Lax; "
        f"Max-Age={LIFETIME if token else 0}"
    )


class PrivateStore:
    """Immutable object creation prevents two requests claiming the same invite."""

    def read(self, path):
        from vercel.blob import sync as blob

        try:
            return json.loads(blob.get_blob(path, access="private").body)
        except blob.BlobNotFoundError:
            return None

    def create(self, path, value):
        from vercel.blob import sync as blob

        blob.put_blob(
            path,
            json.dumps(value).encode(),
            access="private",
            allow_overwrite=False,
            add_random_suffix=False,
            content_type="application/json",
        )

    def exists(self, path):
        from vercel.blob import sync as blob

        try:
            blob.head_blob(path)
            return True
        except blob.BlobNotFoundError:
            return False

    def delete(self, path):
        from vercel.blob import sync as blob

        blob.delete_blob(path)


class Accounts:
    def __init__(self, manifest, storage):
        self.invites = json.loads(manifest)
        if not self.invites or not all(
            re.fullmatch(r"[a-z0-9-]{1,40}", name)
            and re.fullmatch("[a-f0-9]{64}", value)
            for name, value in self.invites.items()
        ):
            raise ValueError("Invalid invitation setup")
        self.storage = storage
        self.lock = threading.Lock()
        self.attempts = {}

    def path(self, user):
        return "profiles/" + self.invites[user] + ".json"

    def marker(self, token):
        user = token.split(".")[0]
        return "sessions/" + digest(self.invites[user] + ":" + token) + ".json"

    def authenticate(self, body, redeem):
        fields = {"username", "password"} | ({"name", "code"} if redeem else set())
        if (
            type(body) is not dict
            or body.keys() != fields
            or not all(type(s) is str for s in body.values())
        ):
            return None
        user = body["username"].lower().strip()
        password = body["password"]
        if (
            user not in self.invites
            or not 15 <= len(password) <= 128
            or not password.strip()
        ):
            return None
        now = int(time.time())
        # Process-local throttle supplements high-entropy invites and slow password hashes.
        with self.lock:
            recent = [t for t in self.attempts.get(user, []) if t > now - 60]
            if len(recent) >= 8:
                return None
            self.attempts[user] = recent + [now]
        path = self.path(user)
        if redeem:
            name = body["name"].strip()
            if not 1 <= len(name) <= 48 or not name.isprintable():
                return None
            if not hmac.compare_digest(
                self.invites[user], digest(body["code"].strip())
            ):
                return None
            if self.storage.exists(path):
                return None
            salt = secrets.token_hex(16)
            profile = {"name": name, "salt": salt, "verifier": derive(password, salt)}
            self.storage.create(path, profile)
        else:
            profile = self.storage.read(path)
            if not profile or not hmac.compare_digest(
                derive(password, profile["salt"]), profile["verifier"]
            ):
                return None
        token = f"{user}.{now}.{secrets.token_urlsafe(32)}"
        self.storage.create(self.marker(token), {"expires": now + LIFETIME})
        return token

    def session(self, header):
        try:
            jar = SimpleCookie(header)
        except CookieError:
            return None
        if COOKIE not in jar:
            return None
        token = jar[COOKIE].value
        if not re.fullmatch(r"[a-z0-9-]{1,40}\.[0-9]{10}\.[a-zA-Z0-9_-]{43}", token):
            return None
        user, created, _ = token.split(".")
        if user not in self.invites or not 0 <= time.time() - int(created) < LIFETIME:
            return None
        return token if self.storage.exists(self.marker(token)) else None

    def profile(self, token):
        user = token.split(".")[0]
        return {"username": user, "name": self.storage.read(self.path(user))["name"]}

    def logout(self, token):
        if token:
            self.storage.delete(self.marker(token))
