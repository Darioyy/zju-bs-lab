from collections import Counter
from decimal import Decimal

from psycopg import Connection

from ..schemas import DateRange
from .requests import TODO_WHERE, date_conditions


def summary(conn: Connection, user: dict, dates: DateRange) -> dict:
    params = {"uid": user["id"], "dept": user["department_id"], **dates.model_dump()}
    period = date_conditions(dates)
    personal = conn.execute(f"""
        SELECT r.status, count(*) AS n FROM requests r
        WHERE r.applicant_id = %(uid)s {period} GROUP BY r.status
        UNION ALL
        SELECT 'todo', count(*) FROM requests r {TODO_WHERE} {period}
    """, params).fetchall()
    counts = {row["status"]: row["n"] for row in personal}
    todo = counts.pop("todo")
    # 由现任经理关系限定部门。每单独立合计，避免多张票、多个报价导致重复计算。
    groups = conn.execute(f"""
        SELECT d.name, r.status, r.type, count(r.id) AS n,
               sum(CASE r.type
                   WHEN 'expense' THEN (SELECT sum(amount) FROM expense_items WHERE request_id = r.id)
                   WHEN 'purchase' THEN (SELECT sum(subtotal) FROM purchase_items WHERE request_id = r.id)
                   WHEN 'travel' THEN (SELECT budget FROM travel_details WHERE request_id = r.id)
               END) FILTER (WHERE r.status = 'approved') AS amount
        FROM departments d
        LEFT JOIN requests r ON r.department_id = d.id AND r.submitted_at IS NOT NULL
            AND r.status <> 'draft' {period}
        WHERE d.id = %(dept)s AND d.manager_id = %(uid)s
        GROUP BY d.name, r.status, r.type
    """, params).fetchall()
    department = None
    if groups:
        statuses, types = Counter(), Counter()
        amounts = dict.fromkeys(("expense", "purchase", "travel"), Decimal("0.00"))
        for row in groups:
            if row["n"]:
                statuses[row["status"]] += row["n"]
                types[row["type"]] += row["n"]
            if row["amount"] is not None:
                amounts[row["type"]] += row["amount"]
        department = {"name": groups[0]["name"], "statuses": statuses, "types": types,
                      "amounts": {k: f"{v:.2f}" for k, v in amounts.items()}}
    return {"mine": counts, "todo": todo, "department": department}
