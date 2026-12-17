import stat
from types import SimpleNamespace as NS

import fakeredis
import httpx
import pytest
from fastapi.routing import APIRoute

from app import auth
from app.config import settings
from app.main import app as real_app

SECRET = "s" * 40
PASSWORD = "correct horse battery"


# ---------- primitives ----------
def test_password_hash_roundtrip_and_salting():
    a, b = auth.hash_password(PASSWORD), auth.hash_password(PASSWORD)
    assert a != b and a.startswith("scrypt:") and PASSWORD not in a
    assert auth.verify_password(PASSWORD, a) and not auth.verify_password("wrong", a)


@pytest.mark.parametrize("stored", ["", "garbage", "scrypt:1:2", "md5:1:1:1:aa:bb", "scrypt:x:8:1:zz:zz"])
def test_malformed_stored_hash_never_verifies_or_raises(stored):
    assert auth.verify_password(PASSWORD, stored) is False


def test_session_token_signature_tamper_and_expiry():
    t = auth.make_session(SECRET, now=1_000)
    assert auth.verify_session(t, SECRET, now=1_500)
    assert not auth.verify_session(t, "other-secret", now=1_500)               # wrong key
    assert not auth.verify_session(t + "x", SECRET, now=1_500)                 # tampered signature
    _body, sig = t.split(".")
    forged = auth._b64(b'{"iat": 5000}') + "." + sig
    assert not auth.verify_session(forged, SECRET, now=5_100)                  # payload changed, signature kept
    assert not auth.verify_session(t, SECRET, now=1_000 + auth.SESSION_SECONDS + 1)   # expired
    assert not auth.verify_session(t, SECRET, now=500)                         # from the future
    assert not auth.verify_session(None, SECRET) and not auth.verify_session("a.b.c", SECRET)
    assert not auth.verify_session(t, "")


def test_write_env_replaces_appends_and_locks_down(tmp_path):
    p = tmp_path / ".env"
    p.write_text("A=1\n# OWNER_PASSWORD_HASH=old comment\nOWNER_PASSWORD_HASH=old\nB=2\n")
    auth.write_env(p, {"OWNER_PASSWORD_HASH": "new", "SESSION_SECRET": "sec"})
    assert p.read_text().splitlines() == ["A=1", "# OWNER_PASSWORD_HASH=old comment", "OWNER_PASSWORD_HASH=new", "B=2", "SESSION_SECRET=sec"]
    assert stat.S_IMODE(p.stat().st_mode) == 0o600


# ---------- the real app: every route must be protected ----------
PUBLIC = {"/health", "/auth/login", "/auth/logout"}
FAKE_UUID = "00000000-0000-0000-0000-000000000000"


def discover_routes():
    """(method, path) for every route of the real app, including those mounted with include_router()."""
    found = []

    def walk(routes):
        for r in routes:
            if isinstance(r, APIRoute):
                found.extend((m, r.path.replace("{run_id}", FAKE_UUID).replace("{ext}", "md")) for m in r.methods)
            elif hasattr(r, "original_router"):
                walk(r.original_router.routes)
    walk(real_app.routes)
    return sorted(set(found))


def test_route_discovery_actually_finds_the_routes_we_know_exist():
    """Guards the next test against passing vacuously (it once did, when FastAPI wrapped included routers)."""
    known = {("GET", "/health"), ("GET", f"/runs/{FAKE_UUID}/events"), ("POST", f"/runs/{FAKE_UUID}/approve"),
             ("POST", "/runs"), ("GET", "/packs"), ("POST", "/documents"), ("GET", "/documents"), ("GET", "/auth/me"),
             ("GET", f"/runs/{FAKE_UUID}/export.md"),
             ("POST", "/auth/login"), ("GET", f"/runs/{FAKE_UUID}")}
    assert known <= set(discover_routes())


async def test_every_route_except_health_and_login_refuses_an_unauthenticated_caller(client):
    async with client() as c:
        checked = 0
        for method, path in discover_routes():
            if path in PUBLIC:
                continue
            r = await c.request(method, path)
            assert r.status_code == 401, f"{method} {path} answered {r.status_code} without a login"
            checked += 1
        assert checked >= 8


def test_api_docs_and_schema_are_not_published():
    paths = {getattr(r, "path", "") for r in real_app.routes}
    assert not ({"/docs", "/redoc", "/openapi.json"} & paths)


# ---------- behaviour through HTTP ----------
@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "owner_password_hash", auth.hash_password(PASSWORD))
    monkeypatch.setattr(settings, "session_secret", SECRET)
    redis = fakeredis.FakeAsyncRedis()
    real_app.state.deps = NS(bus=NS(redis=redis), sessions=None, packs={}, kb=None)
    real_app.state.bus = real_app.state.deps.bus

    def make():
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=real_app), base_url="http://t",
                                 headers={"X-Requested-With": "test"})
    return make


async def login(c, pw=PASSWORD):
    return await c.post("/auth/login", json={"password": pw})


async def test_unauthenticated_requests_are_refused(client):
    async with client() as c:
        for method, path in [("GET", "/packs"), ("GET", "/documents"), ("POST", "/runs"), ("GET", "/runs/" + "0" * 8 + "-0000-0000-0000-" + "0" * 12),
                             ("GET", "/runs/00000000-0000-0000-0000-000000000000/events"),      # the live SSE stream
                             ("POST", "/runs/00000000-0000-0000-0000-000000000000/approve"), ("GET", "/auth/me")]:
            r = await c.request(method, path)
            assert r.status_code == 401, (method, path, r.status_code)
        assert (await c.get("/health")).status_code == 200


async def test_login_sets_a_locked_down_cookie_and_unlocks_the_api(client):
    async with client() as c:
        r = await login(c)
        assert r.status_code == 200
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie and "max-age=" in cookie
        assert PASSWORD not in cookie
        assert (await c.get("/auth/me")).status_code == 200
        assert (await c.get("/packs")).status_code != 401


async def test_wrong_password_is_refused_and_gives_no_cookie(client):
    async with client() as c:
        r = await login(c, "nope")
        assert r.status_code == 401 and "set-cookie" not in r.headers
        assert (await c.get("/auth/me")).status_code == 401


async def test_forged_or_foreign_cookie_is_refused(client):
    async with client() as c:
        c.cookies.set("session", auth.make_session("someone-elses-secret-key-of-length-40-xxxx"))
        assert (await c.get("/auth/me")).status_code == 401
        c.cookies.set("session", "nonsense")
        assert (await c.get("/auth/me")).status_code == 401


async def test_logout_ends_the_session(client):
    async with client() as c:
        await login(c)
        r = await c.post("/auth/logout")
        assert r.status_code == 200
        c.cookies.clear()                       # the browser drops the cookie the server expired
        assert (await c.get("/auth/me")).status_code == 401


async def test_lockout_after_five_failures_even_for_the_right_password(client):
    async with client() as c:
        for _ in range(5):
            assert (await login(c, "bad")).status_code == 401
        r = await login(c, PASSWORD)
        assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


async def test_success_resets_the_failure_counter(client):
    async with client() as c:
        for _ in range(4):
            await login(c, "bad")
        assert (await login(c)).status_code == 200
        for _ in range(4):
            assert (await login(c, "bad")).status_code == 401        # counter restarted, not 429 yet


async def test_state_changing_requests_need_the_csrf_header(client):
    async with client() as c:
        await login(c)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=real_app), base_url="http://t") as bare:   # no custom header
        bare.cookies.set("session", auth.make_session(SECRET))
        assert (await bare.post("/auth/logout")).status_code == 403
        assert (await bare.post("/runs", json={"pack_id": "x", "question": "abc"})).status_code == 403
        assert (await bare.get("/auth/me")).status_code == 200          # reads don't need it


async def test_not_configured_means_locked_not_open(client, monkeypatch):
    monkeypatch.setattr(settings, "owner_password_hash", "")
    async with client() as c:
        assert (await login(c)).status_code == 503
        assert (await c.get("/packs")).status_code == 401
