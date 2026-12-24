"""认证接口：对浏览器暴露 /api/auth/*，内部转发 auth-service 的 /v1/*。

前端不拿 token：登录成功后后端把 access / refresh 写进 httpOnly cookie。
"""

from __future__ import annotations

import re
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from ..auth import auth_error, call_auth, clear_session, set_session
from ..config import get_settings

router = APIRouter()


def clean_code(raw: str) -> str:
    """规范化验证码：全角转半角、去掉空格/连字符等分隔符，只接受 6 位数字。

    邮件里验证码有字间距，用户照样子输入或复制可能带空格（如 "718 893"），
    原样提交会变成哈希不匹配，体验上和「无效」无法区分——这里统一收干净。
    非数字字符（列如把 0 输成 O）不做静默纠正，直接报清楚。
    """
    s = unicodedata.normalize("NFKC", raw or "")
    s = re.sub(r"[\s\-_]+", "", s)
    if not re.fullmatch(r"\d{6}", s):
        raise HTTPException(400, "请输入 6 位数字验证码")
    return s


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


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str


@router.post("/auth/send-code")
async def send_code(body: SendCodeIn):
    s = get_settings()
    resp = await call_auth(
        "POST", "/auth/email/send-code",
        json={"app_id": s.app_id, "email": body.email.strip(), "purpose": body.purpose},
    )
    if resp.status_code != 202:
        raise auth_error(resp)
    return resp.json()


@router.post("/auth/register")
async def register(body: RegisterIn, response: Response):
    s = get_settings()
    resp = await call_auth(
        "POST", "/auth/email/verify",
        json={"app_id": s.app_id, "email": body.email.strip(), "code": clean_code(body.code), "password": body.password},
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
        json={"app_id": s.app_id, "email": body.email.strip(), "code": clean_code(body.code), "new_password": body.password},
    )
    if resp.status_code != 204:
        raise auth_error(resp)
    return Response(status_code=204)


@router.post("/auth/password/change", status_code=204)
async def change_password(request: Request, body: ChangePasswordIn):
    """已登录用户改密码：转发 auth-service → 用新密码重新登录，给本机换新 cookie。

    auth-service 改完会吊销该账号全部会话；这里立刻用新密码重新登录，当前设备
    无感换一套新 token，其他设备下次刷新会 401 被登出。
    """
    if not getattr(request.state, "user_id", None):
        raise HTTPException(401, "未登录")
    s = get_settings()
    # 先取邮箱：改完密码会吊销会话（/me 只解码 JWT 不查会话，但放在前面更稳）
    me = await call_auth("GET", "/me", token=request.state.access_token)
    if me.status_code != 200:
        raise auth_error(me)
    email = (me.json().get("user") or {}).get("primary_email") or ""

    resp = await call_auth(
        "POST", "/auth/password/change",
        json={"old_password": body.old_password, "new_password": body.new_password},
        token=request.state.access_token,
    )
    if resp.status_code != 204:
        raise auth_error(resp)

    out = Response(status_code=204)
    login = await call_auth(
        "POST", "/auth/password/login",
        json={"app_id": s.app_id, "email": email, "password": body.new_password},
    )
    if login.status_code == 200:
        data = login.json()
        set_session(out, data["access_token"], data["refresh_token"])
    else:
        # 密码已经改成功，但自动重新登录失败：至少清掉本地旧会话，让用户用新密码登录
        clear_session(out)
    return out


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
