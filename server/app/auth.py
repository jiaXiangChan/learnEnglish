"""认证层：本地验签 access JWT + 转发 auth-service + httpOnly cookie。

浏览器不直接接触 auth-service，也不接触 token 原文：
- 后端把 access / refresh 写进 httpOnly cookie（path=/learn，仅本站路径携带）
- 每个请求先本地验签 access；过期时用 refresh 静默换新（refresh 轮换后回写）
- 只有 refresh 明确返回 401 才清 cookie；认证服务临时不可用时保留登录态
"""

from __future__ import annotations

import httpx
import jwt
from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware

from .config import get_settings

ALGORITHM = "HS256"
ACCESS_TYPE = "access"


class TokenInvalid(Exception):
    """token 缺失、过期、签名不符或类型不对。"""


def decode_access(token: str) -> dict:
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise TokenInvalid("token 已过期") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenInvalid("token 无效") from exc
    if payload.get("typ") != ACCESS_TYPE or not payload.get("sub"):
        raise TokenInvalid("token 类型不符")
    return payload


async def call_auth(method: str, path: str, *, json: dict | None = None, token: str | None = None) -> httpx.Response:
    """服务端转发到 auth-service 的 /v1/*。"""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    url = get_settings().auth_base_url + "/v1" + path
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            return await client.request(method, url, json=json, headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(502, "认证服务暂不可用") from exc


def auth_error(resp: httpx.Response) -> HTTPException:
    """把 auth-service 的错误原样透传给前端（文案是它统一设计过的）。"""
    try:
        detail = resp.json().get("detail") or "认证失败"
    except Exception:
        detail = "认证失败"
    status = resp.status_code if resp.status_code < 500 else 502
    return HTTPException(status, detail)


def set_session(response, access: str, refresh: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.cookie_at, access, max_age=900, httponly=True,
        secure=s.cookie_secure, samesite="lax", path=s.cookie_path,
    )
    response.set_cookie(
        s.cookie_rt, refresh, max_age=30 * 86400, httponly=True,
        secure=s.cookie_secure, samesite="lax", path=s.cookie_path,
    )


def clear_session(response) -> None:
    s = get_settings()
    response.delete_cookie(s.cookie_at, path=s.cookie_path)
    response.delete_cookie(s.cookie_rt, path=s.cookie_path)


async def _refresh(refresh_token: str) -> tuple[dict | None, str]:
    """返回 (新 token 对 | None, 结果标记)。标记：ok / invalid / unavailable。"""
    url = get_settings().auth_base_url + "/v1/auth/refresh"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json={"refresh_token": refresh_token})
    except httpx.HTTPError:
        return None, "unavailable"
    if resp.status_code == 200:
        return resp.json(), "ok"
    if resp.status_code == 401:
        return None, "invalid"
    return None, "unavailable"


class AuthMiddleware(BaseHTTPMiddleware):
    """解析 cookie → 验签 / 静默续期 → 把 user_id 挂到 request.state。"""

    async def dispatch(self, request: Request, call_next):
        s = get_settings()
        state = request.state
        state.user_id = None
        state.access_token = None
        pending: tuple[str, str] | str | None = None  # ("set", ...) | "clear"

        access = request.cookies.get(s.cookie_at)
        if access:
            try:
                state.user_id = decode_access(access)["sub"]
                state.access_token = access
            except TokenInvalid:
                pass

        if state.user_id is None and request.cookies.get(s.cookie_rt):
            data, result = await _refresh(request.cookies[s.cookie_rt])
            if result == "ok" and data:
                try:
                    state.user_id = decode_access(data["access_token"])["sub"]
                    state.access_token = data["access_token"]
                    pending = (data["access_token"], data["refresh_token"])
                except (TokenInvalid, KeyError):
                    pending = "clear"
            elif result == "invalid":
                pending = "clear"

        response = await call_next(request)
        if pending == "clear":
            clear_session(response)
        elif isinstance(pending, tuple) and "set-cookie" not in response.headers:
            # 路由自己写过 cookie（如改密码后重新登录）时不覆盖
            set_session(response, *pending)
        return response


async def current_user(request: Request) -> str:
    """路由依赖：必须已登录，返回 auth-service 的 user_id。"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(401, "未登录")
    return uid
