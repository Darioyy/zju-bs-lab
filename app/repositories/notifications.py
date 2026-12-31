"""只在更新申请、冻结节点或写审批日志的事务中产生通知。"""

from psycopg import Connection

from ..schemas import InboxQuery


def record(conn: Connection, rid: int, previous_step: int | None) -> None:
    # 写完后仍在审批中，提醒新节点。终态通知申请人，撤回还通知已到达的节点。
    conn.execute("""
        WITH changed AS (
            SELECT id, applicant_id, version, status, current_step
            FROM requests WHERE id = %(rid)s
        ), recipients AS (
            SELECT s.approver_id AS uid, 'todo' AS kind, s.step
            FROM changed r JOIN request_steps s ON s.request_id = r.id AND s.step = r.current_step
            WHERE r.status = 'pending'
            UNION ALL
            SELECT applicant_id, status, %(previous)s FROM changed WHERE status <> 'pending'
            UNION ALL
            SELECT DISTINCT s.approver_id, r.status, %(previous)s
            FROM changed r JOIN request_steps s ON s.request_id = r.id
            WHERE r.status = 'withdrawn' AND s.step <= %(previous)s
        )
        INSERT INTO notifications(recipient_id, request_id, version, kind, step)
        SELECT n.uid, r.id, r.version, n.kind, n.step FROM recipients n CROSS JOIN changed r
        ON CONFLICT (request_id, version, kind, recipient_id) DO NOTHING
    """, {"rid": rid, "previous": previous_step})


def unread_count(conn: Connection, uid: int) -> int:
    return conn.execute("""
        SELECT count(*) AS n FROM notifications WHERE recipient_id = %s AND read_at IS NULL
    """, (uid,)).fetchone()["n"]


def inbox(conn: Connection, uid: int, query: InboxQuery) -> dict:
    # 合计、未读数与当前页使用同一快照。空页也返回合计。
    rows = conn.execute("""
        WITH mine AS (
            SELECT * FROM notifications WHERE recipient_id = %(uid)s
        ), totals AS (
            SELECT count(*) FILTER (WHERE NOT %(unread)s OR read_at IS NULL) AS total,
                   count(*) FILTER (WHERE read_at IS NULL) AS unread FROM mine
        ), page AS (
            SELECT n.*, r.title, (n.kind = 'todo' AND r.status = 'pending'
                   AND n.step = r.current_step AND n.version = r.version) AS active
            FROM mine n JOIN requests r ON r.id = n.request_id
            WHERE NOT %(unread)s OR n.read_at IS NULL
            ORDER BY n.created_at DESC, n.id DESC LIMIT %(size)s OFFSET %(offset)s
        )
        SELECT * FROM totals LEFT JOIN page ON true ORDER BY created_at DESC, id DESC
    """, {"uid": uid, "unread": query.unread, "size": query.size, "offset": query.offset}).fetchall()
    return {"items": [n for n in rows if n["id"] is not None],
            "total": rows[0]["total"], "unread": rows[0]["unread"]}


def mark_read(conn: Connection, uid: int, notice_id: int) -> bool:
    return conn.execute("""
        UPDATE notifications SET read_at = COALESCE(read_at, now())
        WHERE id = %s AND recipient_id = %s RETURNING id
    """, (notice_id, uid)).fetchone() is not None
