"""公共常量与依赖。"""

from __future__ import annotations

import re

from fastapi import HTTPException

from .db import pool

# 四关顺序（与 templates/lesson.html 的 data-stage 一致）
STAGES = ("word", "phrase", "story", "dialogue")

# 艾宾浩斯 6 轮间隔（天）：第 1 轮在完成当天 +1 天，第 6 轮 +30 天
# 改这里不用改表；round 是 1..6，下标 = round - 1
REVIEW_INTERVALS_DAYS = (1, 2, 4, 7, 15, 30)

_LESSON_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def check_lesson(lesson_id: str) -> str:
    if not _LESSON_RE.match(lesson_id):
        raise HTTPException(400, "课程编号不合法")
    return lesson_id


async def get_conn():
    async with pool().acquire() as conn:
        yield conn
