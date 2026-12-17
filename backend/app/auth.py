"""Single-owner auth: one password (scrypt hash in .env) and a signed, expiring session cookie.

No third-party dependency: hashlib.scrypt + hmac. Set the password with
    uv run python -m app.auth set-password
"""
import base64
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
from pathlib import Path

from fastapi import HTTPException, Request

from app.config import ROOT, settings

COOKIE = "session"
SESSION_SECONDS = 7 * 24 * 3600
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
MIN_PASSWORD_LEN = 10
_N, _R, _P, _MAXMEM = 2**15, 8, 1, 64 * 1024 * 1024


# ---------- password hashing ----------
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=_MAXMEM, dklen=32)
    return f"scrypt:{_N}:{_R}:{_P}:{salt.hex()}:{h.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, want = stored.split(":")
        if scheme != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                             maxmem=_MAXMEM, dklen=len(bytes.fromhex(want)))
        return hmac.compare_digest(got, bytes.fromhex(want))
    except (ValueError, TypeError):
        return False


# ---------- session tokens ----------
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_session(secret: str, now: float | None = None) -> str:
    body = _b64(json.dumps({"iat": int(now or time.time())}).encode())
    sig = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_session(token: str | None, secret: str, now: float | None = None) -> bool:
    if not token or not secret or token.count(".") != 1:
        return False
    body, sig = token.split(".")
    want = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, want):
        return False
    try:
        iat = json.loads(_unb64(body))["iat"]
    except (ValueError, KeyError, TypeError):
        return False
    age = (now or time.time()) - iat
    return 0 <= age < SESSION_SECONDS


# ---------- request checks ----------
def configured() -> bool:
    return bool(settings.owner_password_hash and settings.session_secret)


def check_csrf(request: Request) -> None:
    """A cross-site form or fetch cannot add a custom header without a CORS preflight, which we only allow for our own web origin."""
    if request.method not in SAFE_METHODS and "x-requested-with" not in request.headers:
        raise HTTPException(403, "missing X-Requested-With header")


def require_owner(request: Request) -> None:
    """Dependency on every route except /health and /auth/*."""
    if not configured():
        raise HTTPException(401, "auth is not set up: run `uv run python -m app.auth set-password`")
    if not verify_session(request.cookies.get(COOKIE), settings.session_secret):
        raise HTTPException(401, "login required")
    check_csrf(request)


# ---------- .env editing + CLI ----------
def write_env(path: Path, updates: dict[str, str]) -> None:
    """Replace or append KEY=value lines, keep everything else, file readable by the owner only."""
    lines = path.read_text().splitlines() if path.exists() else []
    done = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in updates and not line.lstrip().startswith("#"):
            lines[i] = f"{key}={updates[key]}"
            done.add(key)
    lines += [f"{k}={v}" for k, v in updates.items() if k not in done]
    path.write_text("\n".join(lines) + "\n")
    path.chmod(0o600)


def set_password_cli() -> int:
    pw = getpass.getpass(f"New owner password (min {MIN_PASSWORD_LEN} characters): ")
    if len(pw) < MIN_PASSWORD_LEN:
        print(f"Too short: use at least {MIN_PASSWORD_LEN} characters.")
        return 1
    if getpass.getpass("Repeat it: ") != pw:
        print("The two entries differ. Nothing changed.")
        return 1
    updates = {"OWNER_PASSWORD_HASH": hash_password(pw)}
    if not settings.session_secret:
        updates["SESSION_SECRET"] = secrets.token_urlsafe(48)
    write_env(ROOT / ".env", updates)
    print("Owner password saved to .env (hashed). Restart the API for it to take effect.")
    return 0


if __name__ == "__main__":
    sys.exit(set_password_cli() if sys.argv[1:] == ["set-password"] else print("usage: python -m app.auth set-password") or 2)
