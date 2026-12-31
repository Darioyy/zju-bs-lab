from uuid import UUID

from psycopg import Connection, sql

from ..schemas import DateRange, ListQuery
from . import attachments, expenses, purchases

# 单据加上申请人姓名、部门名和部门经理，权限判断要用 manager_id
COLUMNS = """
    r.*, u.display_name AS applicant_name,
    d.name AS department_name,
    CASE WHEN r.status = 'draft' THEN d.manager_id ELSE
        (SELECT s.approver_id FROM request_steps s
         WHERE s.request_id = r.id AND s.step = 1 AND s.approver = 'manager') END AS manager_id
"""
FROM = """
    FROM requests r
    JOIN users u ON u.id = r.applicant_id
    JOIN departments d ON d.id = r.department_id
"""
SELECT_REQUEST = "SELECT" + COLUMNS + FROM

# update_fields 只允许改这些列，防止调用方传进别的列名拼进 SQL
UPDATABLE = {"title", "status", "round", "total_steps", "current_step",
             "submitted_at", "finished_at"}


def get(conn: Connection, request_id: int) -> dict | None:
    row = conn.execute(SELECT_REQUEST + "WHERE r.id = %s", (request_id,)).fetchone()
    if row:
        row["steps"] = conn.execute("""
            SELECT step, approver, approver_name, approver_id, rule FROM request_steps
            WHERE request_id = %s ORDER BY step
        """, (request_id,)).fetchall()
    return row


def resolve_person(conn: Connection, kind: str, applicant: int, manager: int | None) -> dict | None:
    """角色有多人时选编号最小的在职非本人账号，并锁定到提交事务结束。"""
    if kind == "manager":
        return conn.execute("""
            SELECT id, display_name, role FROM users WHERE id = %s AND is_active AND id <> %s
            FOR SHARE
        """, (manager, applicant)).fetchone()
    return conn.execute("""
        SELECT id, display_name, role FROM users WHERE is_active AND id <> %s
        AND (role = %s OR %s = ANY(extra_roles)) ORDER BY id LIMIT 1 FOR SHARE
    """, (applicant, kind, kind)).fetchone()


def store_step(conn: Connection, rid: int, step: int, kind: str, person: dict, rule: str) -> None:
    conn.execute("""
        INSERT INTO request_steps(request_id, step, approver, approver_id, approver_name, approver_role, rule)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (rid, step, kind, person["id"], person["display_name"], person["role"], rule))


def copy_application(conn: Connection, req: dict, department_id: int) -> tuple[int, dict | None]:
    """同一原单只派生一个副本。重复请求返回同一编号，不覆盖已编辑的内容。"""
    row = conn.execute("""
        INSERT INTO requests(type, title, applicant_id, department_id, client_key, source_request_id, round)
        VALUES (%s, %s, %s, %s, gen_random_uuid(), %s, %s)
        ON CONFLICT (source_request_id) DO NOTHING RETURNING id
    """, (req["type"], req["title"], req["applicant_id"], department_id, req["id"], req["round"])).fetchone()
    if not row:
        return conn.execute("SELECT id FROM requests WHERE source_request_id = %s",
                            (req["id"],)).fetchone()["id"], None
    file_ids = attachments.copy_files(conn, req["id"], row["id"])
    if req["type"] == "purchase":
        purchases.copy(conn, req["id"], row["id"], file_ids)
    elif req["type"] == "leave":
        conn.execute("""
            INSERT INTO leave_details(request_id, kind, start_date, end_date, days, reason)
            SELECT %s, kind, start_date, end_date, days, reason FROM leave_details WHERE request_id = %s
        """, (row["id"], req["id"]))
    elif req["type"] == "travel":
        conn.execute("""
            INSERT INTO travel_details(request_id, origin, destination, start_at, end_at,
                                       purpose, companions, transport, budget)
            SELECT %s, origin, destination, start_at, end_at, purpose, companions, transport, budget
            FROM travel_details WHERE request_id = %s
        """, (row["id"], req["id"]))
    elif req["type"] == "expense":
        expenses.copy(conn, req["id"], row["id"], file_ids)
    return row["id"], file_ids


# 列表和数量共用同一个实际审批人条件。
TODO_WHERE = """
    WHERE r.status = 'pending' AND r.applicant_id <> %(uid)s
      AND EXISTS (SELECT 1 FROM request_steps s WHERE s.request_id = r.id
                  AND s.step = r.current_step AND s.approver_id = %(uid)s)
"""


def date_conditions(dates: DateRange) -> str:
    """起止两天均包含。草稿按创建时间，其余按提交时间，时区独立于连接设置。"""
    stamp = "COALESCE(r.submitted_at, r.created_at)"
    conditions = ""
    if dates.start:
        conditions += f" AND {stamp} >= (%(start)s::timestamp AT TIME ZONE 'Asia/Shanghai')"
    if dates.end:
        conditions += f" AND {stamp} < ((%(end)s::date + 1)::timestamp AT TIME ZONE 'Asia/Shanghai')"
    return conditions


def list_page(conn: Connection, uid: int, scope: str, query: ListQuery) -> tuple[list[dict], int]:
    """三种列表共用筛选条件和稳定排序。列表范围由路由指定。"""
    columns = COLUMNS
    if scope == "mine":
        source = FROM + " WHERE r.applicant_id = %(uid)s"
        order = "updated_at DESC, id DESC"
    elif scope == "todo":
        source = FROM + TODO_WHERE
        order = "submitted_at, id"
    elif scope == "done":
        columns += ", a.decision AS my_decision, a.created_at AS my_decided_at"
        source = FROM + """
            JOIN LATERAL (
                SELECT decision, created_at FROM approvals
                WHERE request_id = r.id AND approver_id = %(uid)s
                ORDER BY created_at DESC, id DESC LIMIT 1
            ) a ON true WHERE true
        """
        order = "my_decided_at DESC, id DESC"
    else:
        raise ValueError("未知列表")
    source += date_conditions(query)
    if query.status:
        source += " AND r.status = %(status)s"
    if query.type:
        source += " AND r.type = %(type)s"
    if query.q:
        source += """
            AND (strpos(lower(r.title), lower(%(q)s)) > 0
                OR strpos(lower(u.display_name), lower(%(q)s)) > 0
                OR r.id::text = %(number)s)
        """
    params = dict(query.model_dump(), uid=uid, offset=query.offset, number=query.q.removeprefix("#"))
    # 总数和当前页在同一次查询中计算，越界页也能返回正确总数。
    rows = conn.execute(f"""
        WITH filtered AS (SELECT {columns} {source}),
        page AS (SELECT * FROM filtered ORDER BY {order} LIMIT %(size)s OFFSET %(offset)s)
        SELECT * FROM (SELECT count(*) AS total FROM filtered) totals
        LEFT JOIN page ON true ORDER BY {order}
    """, params).fetchall()
    return [row for row in rows if row["id"] is not None], rows[0]["total"]


def count_todo(conn: Connection, user: dict) -> int:
    """待 user 审批的单子有几张，导航栏用。只数数，不取单据内容。"""
    row = conn.execute(
        """
        SELECT count(*) AS n
        FROM requests r
        JOIN departments d ON d.id = r.department_id
        """ + TODO_WHERE,
        {"uid": user["id"]},
    ).fetchone()
    return row["n"]


def insert(conn: Connection, applicant_id: int, department_id: int,
           type_: str, title: str, client_key: UUID) -> int | None:
    """新建草稿，返回 id。同一个人的 client_key 已经用过时什么也不做，返回 None。"""
    row = conn.execute(
        """
        INSERT INTO requests (type, title, applicant_id, department_id, client_key)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (applicant_id, client_key) DO NOTHING
        RETURNING id
        """,
        (type_, title, applicant_id, department_id, client_key),
    ).fetchone()
    return row["id"] if row else None


def find_by_client_key(conn: Connection, applicant_id: int, client_key: UUID) -> int:
    row = conn.execute(
        "SELECT id FROM requests WHERE applicant_id = %s AND client_key = %s",
        (applicant_id, client_key),
    ).fetchone()
    return row["id"]


def update_fields(conn: Connection, request_id: int, version: int, changes: dict) -> dict | None:
    """按版本号更新单据，version 自动加 1。

    版本号对不上（单子已经被别人改过）时一行都不会更新，返回 None。
    """
    if not set(changes) <= UPDATABLE:
        raise ValueError(f"不能更新这些列：{set(changes) - UPDATABLE}")
    assignments = [sql.SQL("version = version + 1, updated_at = now()")]
    assignments.extend(sql.SQL("{} = %s").format(sql.Identifier(column)) for column in changes)
    query = sql.SQL("""
        UPDATE requests
        SET {}
        WHERE id = %s AND version = %s
        RETURNING id, version
    """).format(sql.SQL(", ").join(assignments))
    return conn.execute(query, [*changes.values(), request_id, version]).fetchone()


def delete_draft(conn: Connection, request_id: int, version: int) -> bool:
    row = conn.execute(
        """
        DELETE FROM requests
        WHERE id = %s AND version = %s AND status = 'draft'
        RETURNING id
        """,
        (request_id, version),
    ).fetchone()
    return row is not None


# 明细表 ----------------------------------------------------------------
# 新建和修改都用 INSERT ... ON CONFLICT DO UPDATE，有就改、没有就插

def save_leave(conn: Connection, request_id: int, leave) -> None:
    conn.execute(
        """
        INSERT INTO leave_details (request_id, kind, start_date, end_date, days, reason)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (request_id) DO UPDATE
        SET kind = EXCLUDED.kind, start_date = EXCLUDED.start_date,
            end_date = EXCLUDED.end_date, days = EXCLUDED.days, reason = EXCLUDED.reason
        """,
        (request_id, leave.kind, leave.start_date, leave.end_date, leave.days, leave.reason),
    )


def save_travel(conn: Connection, request_id: int, travel) -> None:
    conn.execute("""
        INSERT INTO travel_details(request_id, origin, destination, start_at, end_at,
                                   purpose, companions, transport, budget)
        VALUES (%(request_id)s, %(origin)s, %(destination)s, %(start_at)s, %(end_at)s,
                %(purpose)s, %(companions)s, %(transport)s, %(budget)s)
        ON CONFLICT (request_id) DO UPDATE SET
            origin = EXCLUDED.origin, destination = EXCLUDED.destination,
            start_at = EXCLUDED.start_at, end_at = EXCLUDED.end_at,
            purpose = EXCLUDED.purpose, companions = EXCLUDED.companions,
            transport = EXCLUDED.transport, budget = EXCLUDED.budget
    """, {"request_id": request_id, **travel.model_dump()})


def get_travel(conn: Connection, request_id: int) -> dict | None:
    return conn.execute("""
        SELECT origin, destination, start_at, end_at, days, purpose, companions, transport, budget
        FROM travel_details WHERE request_id = %s
    """, (request_id,)).fetchone()


def get_leave(conn: Connection, request_id: int) -> dict | None:
    return conn.execute(
        "SELECT kind, start_date, end_date, days, reason FROM leave_details WHERE request_id = %s",
        (request_id,),
    ).fetchone()
