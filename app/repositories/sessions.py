from psycopg import Connection


def create(conn: Connection, token_hash: str, user_id: int, hours: int) -> None:
    conn.execute(
        """
        INSERT INTO sessions (token_hash, user_id, expires_at)
        VALUES (%s, %s, now() + make_interval(hours => %s))
        """,
        (token_hash, user_id, hours),
    )


def get_user(conn: Connection, token_hash: str) -> dict | None:
    """token 有效（没过期、账号没停用）就返回对应用户。"""
    return conn.execute(
        """
        SELECT u.id, u.username, u.display_name, u.role, u.email, u.extra_roles, u.department_id, d.name AS department_name
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        LEFT JOIN departments d ON d.id = u.department_id
        WHERE s.token_hash = %s AND s.expires_at > now() AND u.is_active
        """,
        (token_hash,),
    ).fetchone()


def delete(conn: Connection, token_hash: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))


def delete_expired(conn: Connection) -> None:
    """删掉所有人已经过期的会话。只删自己的话，不再登录的人留下的记录会一直留在表里。"""
    conn.execute("DELETE FROM sessions WHERE expires_at <= now()")


def delete_others(conn: Connection, user_id: int, keep_token_hash: str) -> None:
    """删掉这个用户除当前会话以外的会话（自己改密码时用）。"""
    conn.execute(
        "DELETE FROM sessions WHERE user_id = %s AND token_hash <> %s",
        (user_id, keep_token_hash),
    )


def delete_by_user(conn: Connection, user_id: int) -> None:
    """让这个用户所有已登录的地方都失效（停用、重置密码时用）。"""
    conn.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))
