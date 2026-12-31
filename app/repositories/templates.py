"""模板定义只追加，实例通过复合外键固定定义。"""

from psycopg import Connection
from psycopg.types.json import Jsonb

from ..errors import Conflict, NotFound
from ..schemas import TemplateIn

CURRENT = """
    SELECT t.id, t.version, t.revision, t.enabled, v.department_id, v.name, v.description,
           v.fields, v.nodes FROM templates t JOIN template_versions v
           ON (t.id, t.revision) = (v.template_id, v.revision)
"""


def list_current(conn: Connection, department_id: int | None = None):
    if department_id is None:
        return conn.execute(CURRENT + " ORDER BY t.id").fetchall()
    return conn.execute(CURRENT + " WHERE t.enabled AND v.department_id=%s ORDER BY t.id",
                        (department_id,)).fetchall()


def current(conn: Connection, tid: int, version: int | None = None):
    # 与发布、启停互斥。先锁主行再查版本，避免等锁时发生换版却读到旧定义。
    head = conn.execute("SELECT version FROM templates WHERE id=%s FOR SHARE", (tid,)).fetchone()
    if not head:
        raise NotFound("模板不存在")
    if version is not None and version != head["version"]:
        raise Conflict("模板已变化，请刷新后操作")
    return conn.execute(CURRENT + " WHERE t.id=%s", (tid,)).fetchone()


def publish(conn: Connection, tid: int | None, definition: TemplateIn) -> int:
    if tid is None:
        row = conn.execute("INSERT INTO templates DEFAULT VALUES RETURNING id, revision").fetchone()
    else:
        row = conn.execute("""
            UPDATE templates SET revision=revision+1, version=version+1 WHERE id=%s RETURNING id, revision
        """, (tid,)).fetchone()
    data = definition.model_dump()
    conn.execute("""
        INSERT INTO template_versions(template_id, revision, department_id, name, description, fields, nodes)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
    """, (row["id"], row["revision"], definition.department_id, definition.name, definition.description,
          Jsonb(data["fields"]), Jsonb(data["nodes"])))
    return row["id"]


def get(conn: Connection, rid: int) -> dict:
    row = conn.execute("""
        SELECT c.template_id, c.revision, c.answers AS values,
               to_jsonb(v) - 'template_id' - 'revision' AS template
        FROM custom_details c JOIN template_versions v USING (template_id, revision)
        WHERE c.request_id=%s
    """, (rid,)).fetchone()
    files = conn.execute("SELECT field_key, attachment_id FROM custom_files WHERE request_id=%s", (rid,))
    row["values"].update({f["field_key"]: f["attachment_id"] for f in files})
    return row


def save(conn: Connection, rid: int, tid: int, revision: int, values: dict):
    answers = {k: v for k, v in values.items() if isinstance(v, str)}
    conn.execute("""
        INSERT INTO custom_details(request_id, template_id, revision, answers) VALUES (%s,%s,%s,%s)
        ON CONFLICT (request_id) DO UPDATE SET answers=EXCLUDED.answers
    """, (rid, tid, revision, Jsonb(answers)))
    conn.execute("DELETE FROM custom_files WHERE request_id=%s", (rid,))
    for key, value in values.items():
        if isinstance(value, int):
            conn.execute("INSERT INTO custom_files(request_id,field_key,attachment_id) VALUES (%s,%s,%s)",
                         (rid, key, value))
