"""按发布版本验证动态表单。顺序节点只由服务端解析。"""

import re
from datetime import date

from psycopg import Connection

from ..errors import Conflict, Forbidden, Invalid
from ..repositories import attachments, templates as repo
from ..schemas import CustomIn, TemplateEdit, TemplateIn, TemplateStatus


def _check_fields(data: TemplateIn):
    seen = {}
    for i, field in enumerate(data.fields):
        path = f"fields.{i}"
        if field.key in seen:
            raise Invalid({path + ".key": "字段标识重复"})
        if field.kind == "choice":
            if len(field.options) < 2 or len(set(field.options)) != len(field.options):
                raise Invalid({path + ".options": "请提供至少两个选项，且不能重复"})
        elif field.options:
            raise Invalid({path + ".options": "仅单选字段可设置选项"})
        if field.limit and field.kind not in ("text", "textarea"):
            raise Invalid({path + ".limit": "仅文本字段可设置字数上限"})
        if condition := field.required_if:
            source = seen.get(condition.key)
            if field.required or not source or condition.equals not in source.options:
                raise Invalid({path + ".required_if": "条件必填只能引用前面单选字段的有效选项，不能同时设为始终必填"})
        seen[field.key] = field


def _people(conn: Connection, template: TemplateIn, applicant: int | None = None):
    """发布和提交都重查人员。提交时锁定到节点全部写完。"""
    dept = conn.execute("SELECT manager_id FROM departments WHERE id=%s FOR SHARE",
                        (template.department_id,)).fetchone()
    if not dept:
        raise Invalid({"department_id": "部门不存在"})
    people = {}
    for i, node in enumerate(template.nodes):
        path = f"nodes.{i}"
        if (node.rule == "user") != (node.user_id is not None):
            raise Invalid({path: "指定用户须选择一人，部门负责人节点不能另选用户"})
        uid = node.user_id if node.rule == "user" else dept["manager_id"]
        person = conn.execute("""
            SELECT id, display_name, role FROM users WHERE id=%s AND is_active AND role <> 'admin'
            FOR SHARE
        """, (uid,)).fetchone()
        if not person or uid in people:
            msg = f"第 {i+1} 级请指定在职、非管理员且不重复的审批人"
            if applicant is not None:
                raise Conflict(msg + "，请联系管理员")
            raise Invalid({path: msg})
        if uid == applicant:
            raise Conflict(f"第 {i+1} 级审批人为申请人本人，请联系管理员调整模板")
        people[uid] = person
    return list(people.values())


def definition(row: dict) -> TemplateIn:
    return TemplateIn.model_validate({k: row[k] for k in TemplateIn.model_fields})


def publish(conn: Connection, data: TemplateIn | TemplateEdit, tid: int | None = None):
    if tid is not None:
        repo.current(conn, tid, data.version)
    _check_fields(data)
    _people(conn, data)
    return repo.publish(conn, tid, data)


def toggle(conn: Connection, tid: int, data: TemplateStatus):
    current = repo.current(conn, tid, data.version)
    if data.enabled:
        _people(conn, definition(current))
    conn.execute("UPDATE templates SET enabled=%s, version=version+1 WHERE id=%s", (data.enabled, tid))


def _available(conn: Connection, tid: int, department_id: int) -> dict:
    row = repo.current(conn, tid)
    if row["department_id"] != department_id:
        raise Forbidden("模板不适用于你的部门")
    if not row["enabled"]:
        raise Conflict("模板已停用，不能发起申请")
    return row


def _error(field, value, files: set[int]) -> str | None:
    if field.kind == "file":
        return None if value in files else "请选择本申请的附件"
    if not isinstance(value, str) or "\x00" in value:
        return "格式有误"
    if field.kind == "text" and ("\n" in value or "\r" in value):
        return "请填写单行文字"
    if field.limit and len(value) > field.limit:
        return f"不能超过 {field.limit} 个字"
    if field.kind == "number" and not re.fullmatch(r"[0-9]{1,10}(\.[0-9]{1,2})?", value):
        return "请填写非负金额，整数最多 10 位，最多两位小数"
    if field.kind == "choice" and value not in field.options:
        return "请从选项中选择"
    if field.kind == "date":
        try:
            if date.fromisoformat(value).isoformat() != value:
                return "请按年-月-日填写"
        except ValueError:
            return "请填写有效日期"
    return None


def _validate(conn: Connection, rid: int, template: TemplateIn, values: dict, submitting=False):
    if values.keys() - {f.key for f in template.fields}:
        raise Invalid({"custom": "含有模板以外的字段"})
    files = {f["id"] for f in attachments.list_metadata(conn, rid)}
    errors = {}
    for field in template.fields:
        condition = field.required_if
        required = field.required or (condition and values.get(condition.key) == condition.equals)
        value = values.get(field.key)
        if value in (None, ""):
            error = "必填" if submitting and required else None
        else:
            error = _error(field, value, files)
        if error:
            errors["custom.values." + field.key] = field.label + "：" + error
    if errors:
        raise Invalid(errors)


def save(conn: Connection, rid: int, data: CustomIn):
    dept = conn.execute("SELECT department_id FROM requests WHERE id=%s", (rid,)).fetchone()
    row = _available(conn, data.template_id, dept["department_id"])
    original = conn.execute("SELECT template_id, revision FROM custom_details WHERE request_id=%s",
                            (rid,)).fetchone()
    if original and (original["template_id"], original["revision"]) != (data.template_id, data.revision):
        raise Conflict("草稿不能更换模板或版本")
    if row["revision"] != data.revision:
        raise Conflict("模板已改版，请按最新版本新建申请")
    values = {k: v for k, v in data.values.items() if v != ""}
    _validate(conn, rid, definition(row), values)
    repo.save(conn, rid, data.template_id, data.revision, values)


def prepare(conn: Connection, req: dict):
    detail = repo.get(conn, req["id"])
    row = _available(conn, detail["template_id"], req["department_id"])
    if row["revision"] != detail["revision"]:
        raise Conflict("模板已改版，请按最新版本新建申请")
    template = definition(row)
    _validate(conn, req["id"], template, detail["values"], submitting=True)
    people = _people(conn, template, req["applicant_id"])
    return detail, people


def copy(conn: Connection, old: int, new: int, department_id: int, file_ids: dict):
    detail = repo.get(conn, old)
    tid = detail["template_id"]
    row = _available(conn, tid, department_id)
    # 改版后只带入标识、类型仍一致且符合新规则的值，新增必填项留给申请人补齐。
    types = {f["key"]: f["kind"] for f in detail["template"]["fields"]}
    values = {}
    files = set(file_ids.values())
    for field in definition(row).fields:
        key = field.key
        if key not in detail["values"] or types[key] != field.kind:
            continue
        value = detail["values"][key]
        if field.kind == "file":
            value = file_ids[value]
        if not _error(field, value, files):
            values[key] = value
    repo.save(conn, new, tid, row["revision"], values)
