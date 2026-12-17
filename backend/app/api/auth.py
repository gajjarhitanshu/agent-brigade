from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.auth import (
    COOKIE,
    SESSION_SECONDS,
    check_csrf,
    configured,
    make_session,
    require_owner,
    verify_password,
)
from app.config import settings

router = APIRouter(prefix="/auth")
MAX_FAILS, LOCKOUT_SECONDS = 5, 60


class LoginIn(BaseModel):
    password: str


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response):
    check_csrf(request)
    if not configured():
        raise HTTPException(503, "auth is not set up: run `uv run python -m app.auth set-password`, then restart the API")
    redis = request.app.state.deps.bus.redis
    key = f"auth:fail:{request.client.host if request.client else 'unknown'}"
    if int(await redis.get(key) or 0) >= MAX_FAILS:
        wait = max(1, await redis.ttl(key))
        raise HTTPException(429, f"too many failed attempts; try again in {wait} s", headers={"Retry-After": str(wait)})
    if not verify_password(body.password, settings.owner_password_hash):
        if await redis.incr(key) == 1:
            await redis.expire(key, LOCKOUT_SECONDS)
        raise HTTPException(401, "wrong password")
    await redis.delete(key)
    response.set_cookie(COOKIE, make_session(settings.session_secret), max_age=SESSION_SECONDS, httponly=True,
                        samesite="lax", secure=settings.cookie_secure, path="/")
    return {"authenticated": True}


@router.post("/logout")
async def logout(request: Request, response: Response):
    check_csrf(request)
    response.delete_cookie(COOKIE, path="/")
    return {"authenticated": False}


@router.get("/me", dependencies=[Depends(require_owner)])
async def me():
    return {"authenticated": True}
