-- study 业务库（独立于 auth_service，跨库不建外键）
-- 可重复执行：全部 IF NOT EXISTS / 幂等写法

-- 块级进度：一行 = 一个用户的一门课
-- 块是线性的（word → phrase → story → dialogue），不保存块内断点：
-- 下一个该学哪块 = 数组里第一个没出现的块；四块齐全才算完成。
CREATE TABLE IF NOT EXISTS lesson_progress (
    user_id          uuid        NOT NULL,              -- auth-service 的 users.id
    lesson_id        text        NOT NULL,              -- '005' / '006'
    completed_stages text[]      NOT NULL DEFAULT '{}'
                     CHECK (completed_stages <@ ARRAY['word','phrase','story','dialogue']::text[]),
    completed_at     timestamptz,                       -- 四块全过才有值
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, lesson_id)
);

-- 艾宾浩斯复习排期：一行 = 一个用户 × 一门课 × 一轮
-- 滚动生成：完成第 N 轮时才插入第 N+1 轮，due_at 从实际完成时间起算，
-- 逾期会自动顺延，不会出现「后续轮次全是过期时间」。
CREATE TABLE IF NOT EXISTS review_schedules (
    user_id    uuid        NOT NULL,
    lesson_id  text        NOT NULL,
    round      smallint    NOT NULL CHECK (round BETWEEN 1 AND 6),
    due_at     timestamptz NOT NULL,
    done_at    timestamptz,                             -- NULL = 待复习
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, lesson_id, round)
);

-- 「现在该复习什么」走这个部分索引
CREATE INDEX IF NOT EXISTS review_due_idx
    ON review_schedules (user_id, due_at)
    WHERE done_at IS NULL;
