"""配置加载。

优先级：真实环境变量 > .env > 代码默认值。
与 auth-service 保持同一套写法（不引 pydantic-settings）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    auth_base_url: str
    app_id: str
    cookie_secure: bool
    cookie_path: str

    # cookie 名带 study_ 前缀，避免与其他子域服务重名
    cookie_at = "study_at"
    cookie_rt = "study_rt"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    secret = os.environ.get("JWT_SECRET", "").strip()
    if not secret:
        raise RuntimeError("JWT_SECRET 未配置（生产从 /srv/auth-service/.env 复制）")
    return Settings(
        database_url=os.environ.get(
            "DATABASE_URL",
            "postgresql://wayne@/study?host=/var/run/postgresql",
        ),
        jwt_secret=secret,
        auth_base_url=os.environ.get("AUTH_BASE_URL", "http://127.0.0.1:8001").rstrip("/"),
        app_id=os.environ.get("APP_ID", "course"),
        cookie_secure=_bool("COOKIE_SECURE", True),
        cookie_path=os.environ.get("COOKIE_PATH", "/learn"),
    )
