"""学习进度接口：块级进度，四块齐全时生成第 1 轮复习排期。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..auth import current_user
from ..common import REVIEW_INTERVALS_DAYS, STAGES, check_lesson, get_conn

router = APIRouter()


class StageIn(BaseModel):
    stage: str


@router.get("/progress")
async def list_progress(user_id: str = Depends(current_user), conn=Depends(get_conn)):
    """索引页用：所有课的块级进度 + 当前待复习轮次。"""
    rows = await conn.fetch(
        """
        SELECT p.lesson_id,
               p.completed_stages,
               p.completed_at,
               p.updated_at,
               r.round AS due_round,
               r.due_at,
               (r.due_at IS NOT NULL AND r.due_at <= now()) AS due
        FROM lesson_progress p
        LEFT JOIN LATERAL (
            SELECT round, due_at
            FROM review_schedules
            WHERE user_id = p.user_id AND lesson_id = p.lesson_id AND done_at IS NULL
            ORDER BY round
            LIMIT 1
        ) r ON true
        WHERE p.user_id = $1
        ORDER BY p.lesson_id
        """,
        user_id,
    )
    return {"lessons": [dict(r) for r in rows]}


@router.get("/overview")
async def overview(user_id: str = Depends(current_user), conn=Depends(get_conn)):
    """学习中心「记忆曲线」聚合数据：每课完成时间 + 全部复习轮次 + 汇总数字。

    只读；复习轮次包含已完成（done_at 非空）与待复习（done_at 为空）的全部记录。
    """
    now = await conn.fetchval("SELECT now()")
    progress_rows = await conn.fetch(
        """
        SELECT lesson_id, completed_stages, completed_at
        FROM lesson_progress
        WHERE user_id = $1
        ORDER BY completed_at DESC NULLS LAST, lesson_id
        """,
        user_id,
    )
    review_rows = await conn.fetch(
        """
        SELECT lesson_id, round, due_at, done_at
        FROM review_schedules
        WHERE user_id = $1
        ORDER BY lesson_id, round
        """,
        user_id,
    )

    reviews_by_lesson: dict[str, list[dict]] = {}
    for r in review_rows:
        reviews_by_lesson.setdefault(r["lesson_id"], []).append({
            "round": r["round"],
            "due_at": r["due_at"],
            "done_at": r["done_at"],
        })

    lessons = []
    completed = in_progress = 0
    for p in progress_rows:
        stages = list(p["completed_stages"])
        if len(stages) >= len(STAGES):
            completed += 1
        elif stages:
            in_progress += 1
        lessons.append({
            "lesson_id": p["lesson_id"],
            "completed_stages": stages,
            "completed_at": p["completed_at"],
            "reviews": reviews_by_lesson.get(p["lesson_id"], []),
        })

    due = sum(
        1 for rs in reviews_by_lesson.values() for r in rs
        if r["done_at"] is None and r["due_at"] <= now
    )
    rounds_done = sum(
        1 for rs in reviews_by_lesson.values() for r in rs if r["done_at"] is not None
    )

    return {
        "now": now,
        "summary": {
            "completed": completed,
            "in_progress": in_progress,
            "due": due,
            "rounds_done": rounds_done,
        },
        "lessons": lessons,
    }


@router.get("/progress/{lesson_id}")
async def get_progress(lesson_id: str, user_id: str = Depends(current_user), conn=Depends(get_conn)):
    """单课进度 + 全部复习轮次（课程页用）。"""
    lesson_id = check_lesson(lesson_id)
    row = await conn.fetchrow(
        "SELECT completed_stages, completed_at, updated_at FROM lesson_progress WHERE user_id = $1 AND lesson_id = $2",
        user_id, lesson_id,
    )
    reviews = await conn.fetch(
        "SELECT round, due_at, done_at FROM review_schedules WHERE user_id = $1 AND lesson_id = $2 ORDER BY round",
        user_id, lesson_id,
    )
    return {
        "lesson_id": lesson_id,
        "completed_stages": list(row["completed_stages"]) if row else [],
        "completed_at": row["completed_at"] if row else None,
        "reviews": [dict(r) for r in reviews],
    }


@router.put("/progress/{lesson_id}")
async def put_progress(
    lesson_id: str,
    body: StageIn,
    user_id: str = Depends(current_user),
    conn=Depends(get_conn),
):
    """完成一块。幂等：重复提交同一块不会重复追加。

    四块齐全的那一次提交，在同一事务里写 completed_at 并生成第 1 轮复习。
    """
    lesson_id = check_lesson(lesson_id)
    if body.stage not in STAGES:
        raise HTTPException(400, "未知的学习块")

    async with conn.transaction():
        row = await conn.fetchrow(
            """
            INSERT INTO lesson_progress (user_id, lesson_id, completed_stages)
            VALUES ($1, $2, ARRAY[$3]::text[])
            ON CONFLICT (user_id, lesson_id) DO UPDATE
               SET completed_stages = CASE
                     WHEN $3 = ANY(lesson_progress.completed_stages) THEN lesson_progress.completed_stages
                     ELSE array_append(lesson_progress.completed_stages, $3)
                   END,
                   updated_at = now()
            RETURNING completed_stages, completed_at
            """,
            user_id, lesson_id, body.stage,
        )
        completed_at = row["completed_at"]
        if len(row["completed_stages"]) == len(STAGES) and completed_at is None:
            completed_at = await conn.fetchval(
                """
                UPDATE lesson_progress SET completed_at = now()
                WHERE user_id = $1 AND lesson_id = $2 AND completed_at IS NULL
                RETURNING completed_at
                """,
                user_id, lesson_id,
            )
            await conn.execute(
                """
                INSERT INTO review_schedules (user_id, lesson_id, round, due_at)
                VALUES ($1, $2, 1, $3::timestamptz + make_interval(days => $4))
                ON CONFLICT (user_id, lesson_id, round) DO NOTHING
                """,
                user_id, lesson_id, completed_at, REVIEW_INTERVALS_DAYS[0],
            )

    return {
        "lesson_id": lesson_id,
        "completed_stages": list(row["completed_stages"]),
        "completed_at": completed_at,
    }
