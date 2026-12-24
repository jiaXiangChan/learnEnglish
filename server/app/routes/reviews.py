"""艾宾浩斯复习接口：查待复习、完成当前轮并滚动生成下一轮。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..auth import current_user
from ..common import REVIEW_INTERVALS_DAYS, check_lesson, get_conn

router = APIRouter()


@router.get("/reviews")
async def list_reviews(user_id: str = Depends(current_user), conn=Depends(get_conn)):
    """待复习列表（按到期时间升序；due=true 表示已到期或已逾期）。"""
    rows = await conn.fetch(
        """
        SELECT lesson_id, round, due_at, (due_at <= now()) AS due
        FROM review_schedules
        WHERE user_id = $1 AND done_at IS NULL
        ORDER BY due_at, lesson_id
        """,
        user_id,
    )
    return {"reviews": [dict(r) for r in rows]}


@router.post("/reviews/{lesson_id}/complete")
async def complete_review(lesson_id: str, user_id: str = Depends(current_user), conn=Depends(get_conn)):
    """完成当前待复习轮次；未到第 6 轮时按实际完成时间生成下一轮（逾期自动顺延）。"""
    lesson_id = check_lesson(lesson_id)

    async with conn.transaction():
        row = await conn.fetchrow(
            """
            UPDATE review_schedules SET done_at = now()
            WHERE user_id = $1 AND lesson_id = $2 AND round = (
                SELECT round FROM review_schedules
                WHERE user_id = $1 AND lesson_id = $2 AND done_at IS NULL
                ORDER BY round
                LIMIT 1
            )
            RETURNING round
            """,
            user_id, lesson_id,
        )
        if row is None:
            raise HTTPException(404, "没有待完成的复习")

        completed_round = row["round"]
        next_round = None
        next_due_at = None
        if completed_round < len(REVIEW_INTERVALS_DAYS):
            next_round = completed_round + 1
            next_due_at = await conn.fetchval(
                """
                INSERT INTO review_schedules (user_id, lesson_id, round, due_at)
                VALUES ($1, $2, $3, now() + make_interval(days => $4))
                ON CONFLICT (user_id, lesson_id, round) DO NOTHING
                RETURNING due_at
                """,
                user_id, lesson_id, next_round, REVIEW_INTERVALS_DAYS[next_round - 1],
            )
            if next_due_at is None:
                next_due_at = await conn.fetchval(
                    "SELECT due_at FROM review_schedules WHERE user_id = $1 AND lesson_id = $2 AND round = $3",
                    user_id, lesson_id, next_round,
                )

    return {
        "lesson_id": lesson_id,
        "completed_round": completed_round,
        "next_round": next_round,
        "next_due_at": next_due_at,
    }
