"""登录失败计数，按输入的用户名记，不管这个用户名存不存在。

只记存在的账号的话，别人连续输错几次，看锁不锁就能判断账号存不存在。
"""

from psycopg import Connection


def locked_seconds(conn: Connection, username: str) -> int:
    """还要锁多少秒，没锁返回 0。"""
    row = conn.execute(
        """
        SELECT ceil(extract(epoch FROM locked_until - now()))::int AS seconds
        FROM login_failures
        WHERE username = %s AND locked_until > now()
        """,
        (username,),
    ).fetchone()
    return row["seconds"] if row else 0


def record(conn: Connection, username: str, limit: int, minutes: int) -> bool:
    """记一次失败，返回这一次是不是让账号锁上了。

    调用前已经确认现在没锁：所以 locked_until 不是 NULL 时，一定是上一次的锁已经过期，
    从 1 重新数。连续失败到 limit 次就锁 minutes 分钟。
    ON CONFLICT 的 SET 里写的 f.列名 都是更新前的值。
    """
    row = conn.execute(
        """
        INSERT INTO login_failures AS f (username, failed_count, locked_until)
        VALUES (%(username)s, 1, NULL)
        ON CONFLICT (username) DO UPDATE
        SET failed_count = CASE WHEN f.locked_until IS NULL THEN f.failed_count + 1 ELSE 1 END,
            locked_until = CASE
                WHEN f.locked_until IS NULL AND f.failed_count + 1 >= %(limit)s
                THEN now() + make_interval(mins => %(minutes)s)
            END
        RETURNING locked_until IS NOT NULL AS locked
        """,
        {"username": username, "limit": limit, "minutes": minutes},
    ).fetchone()
    return row["locked"]


def clear(conn: Connection, username: str) -> None:
    """登录成功、管理员重置密码时清零。"""
    conn.execute("DELETE FROM login_failures WHERE username = %s", (username,))
