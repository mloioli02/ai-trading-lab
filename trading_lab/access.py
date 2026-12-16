"""Local password verifier. Only the derived hash and salt are stored on disk."""
import base64
import binascii
import getpass
import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import deque
from pathlib import Path


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password, salt, 600_000)


def create(path, password):
    if not 16 <= len(password) <= 128 or not password.isascii() or not password.isprintable():
        raise ValueError("Use 16–128 printable ASCII characters")
    salt = secrets.token_bytes(16)
    data = salt.hex() + ":" + derive(password.encode(), salt).hex()
    tmp = path.with_suffix(".new-" + secrets.token_hex(4))
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        out.write(data + "\n")
    os.replace(tmp, path)


class Access:
    def __init__(self, path):
        self.salt, self.expected = map(bytes.fromhex, path.read_text().strip().split(":"))
        if len(self.salt) != 16 or len(self.expected) != 32:
            raise ValueError("Invalid dashboard password verifier")
        self.key = secrets.token_bytes(32)
        self.cached = None
        self.failures = deque()
        self.lock = threading.Lock()

    def check(self, header):
        if not header or not header.startswith("Basic ") or len(header) > 512:
            return 401
        try:
            user, password = base64.b64decode(header[6:], validate=True).split(b":", 1)
        except (ValueError, binascii.Error):
            return 401
        if user != b"lab":
            return 401
        tag = hmac.digest(self.key, password, "sha256")
        with self.lock:
            if self.cached and hmac.compare_digest(self.cached, tag):
                return 200
            now = time.monotonic()
            while self.failures and self.failures[0] < now - 60:
                self.failures.popleft()
            if len(self.failures) >= 8:
                return 429
            if hmac.compare_digest(derive(password, self.salt), self.expected):
                self.cached = tag
                self.failures.clear()
                return 200
            self.failures.append(now)
            return 401


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Set the private lab dashboard password.")
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    password = getpass.getpass("Choose a unique dashboard password (16–128 ASCII characters): ")
    if password != getpass.getpass("Repeat password: "):
        parser.error("Passwords differ")
    try:
        create(args.path, password)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
