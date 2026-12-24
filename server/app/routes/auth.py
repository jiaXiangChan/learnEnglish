"""认证接口：对浏览器暴露 /api/auth/*，内部转发 auth-service 的 /v1/*。

前端不拿 token：登录成功后后端把 access / refresh 写进 httpOnly cookie。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from ..auth import auth_error, call_auth, clear_session, set_session
from ..config import get_settings

router = APIRouter()


class SendCodeIn(BaseModel):
    email: str
    purpose: str = "signup"


class RegisterIn(BaseModel):
    email: str
    code: str
    password: str


class LoginIn(BaseModel):
    email: str
    password: str


class ResetIn(BaseModel):
    email: str
    code: str
    password: str


@router.post("/auth/send-code")
async def send_code(body: SendCodeIn):
    s = get_settings()
    resp = await call_auth(
        "POST", "/auth/email/send-code",
        json={"app_id": s.app_id, "email": body.email, "purpose": body.purpose},
    )
    if resp.status_code != 202:
        raise auth_error(resp)
    return resp.json()


@router.post("/auth/register")
async def register(body: RegisterIn, response: Response):
    s = get_settings()
    resp = await call_auth(
        "POST", "/auth/email/verify",
        json={"app_id": s.app_id, "email": body.email, "code": body.code, "password": body.password},
    )
    if resp.status_code != 200:
        raise auth_error(resp)
    data = resp.json()
    set_session(response, data["access_token"], data["refresh_token"])
    return {"user": data.get("user"), "is_new_user": data.get("is_new_user")}


@router.post("/auth/login")
async def login(body: LoginIn, response: Response):
    s = get_settings()
    resp = await call_auth(
        "POST", "/auth/password/login",
        json={"app_id": s.app_id, "email": body.email, "password": body.password},
    )
    if resp.status_code != 200:
        raise auth_error(resp)
    data = resp.json()
    set_session(response, data["access_token"], data["refresh_token"])
    return {"user": data.get("user")}


@router.post("/auth/password/reset", status_code=204)
async def reset_password(body: ResetIn):
    """忘记密码：验证码 + 新密码。auth-service 会同时吊销该账号全部会话。"""
    s = get_settings()
    resp = await call_auth(
        "POST", "/auth/password/reset",
        json={"app_id": s.app_id, "email": body.email, "code": body.code, "new_password": body.password},
    )
    if resp.status_code != 204:
        raise auth_error(resp)
    return Response(status_code=204)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request):
    rt = request.cookies.get(get_settings().cookie_rt)
    if rt:
        try:
            await call_auth("POST", "/auth/logout", json={"refresh_token": rt})
        except HTTPException:
            # 认证服务临时不可用也要让本地登出成功
            pass
    response = Response(status_code=204)
    clear_session(response)
    return response


@router.get("/me")
async def me(request: Request):
    """当前登录态。未登录返回 200 {user: null}，前端只用它判断状态，不当作错误。

    auth-service 不可用时降级为只返回 user_id（本地验签已确认身份）。
    """
    uid = getattr(request.state, "user_id", None)
    if not uid:
        return {"user": None, "session": None}
    try:
        resp = await call_auth("GET", "/me", token=request.state.access_token)
    except HTTPException:
        resp = None
    if resp is not None and resp.status_code == 200:
        data = resp.json()
        return {"user": data.get("user"), "session": data.get("session")}
    return {"user": {"id": uid}, "session": None}
