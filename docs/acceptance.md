# 验收对照

课程课件对大作业的要求，逐条对应到实现位置、测试和演示视频里的时间点。测试名都可以在 `tests/` 下搜到，每次推送由 GitHub Actions 运行（[运行记录](https://github.com/Darioyy/zju-bs-lab/actions/workflows/test.yml)）。

## 正式要求第 1～3 页

| 功能 | 验证位置 |
|---|---|
| 注册确认、唯一性、角色与管理记录 | tests/api/test_registration.py、test_admin_api.py |
| 节点快照、非指定人拒绝、禁止自审 | test_steps_keep_manager_after_change、test_new_manager_only_gets_new_requests、test_admin_has_no_implicit_access |
| 驳回与撤回复制、原记录保留 | test_reject_then_resubmit、test_withdraw_copy_preserves_original |
| 同一审批人两窗口、审批与撤回并发 | tests/api/test_concurrency.py |
| 差旅行程、自然日、预算、审批及终态复制 | tests/api/test_travel.py |
| 附件实际格式、数量、大小、预览下载授权及并发增删 | tests/api/test_attachments.py |

以下保留课件验收资料，最终录屏时间点待重新核对。

## 课件第 4 页：项目与验收

| 要求 | 实现位置 | 测试 | 视频 |
|---|---|---|---|
| 完整的 Web 应用：界面 | `static/`：登录、我的申请、新建 / 编辑、待我审批、单据详情、管理、改密码 及注册页 | `test_pages_have_no_inline_style_or_script` | |
| 完整的 Web 应用：后端 | `app/`：routers → services → repositories 三层，规则在 `workflow.py` 等纯函数里（[design.md](design.md) 第 1 节） | `tests/api/` 全部 | |
| 完整的 Web 应用：数据存储 | PostgreSQL 16，`db/schema.sql` 建表和约束，`db/seed.sql` 演示数据 | `tests/api/test_constraints.py` | |
| 完整的 Web 应用：部署说明 | [deployment.md](deployment.md)；`docker-compose.yml`（本地）、`deploy/`（服务器） | 持续集成的 `compose`、`deploy` 任务 | |
| 覆盖真实业务流程 | 请假一级审批、差旅与报销两级审批、驳回后修改重提、撤回（`services/requests.py`，状态机在 `workflow.py`） | `test_leave_flow`、`test_expense_two_steps`、`test_reject_then_resubmit`、`test_withdraw`、`test_edit_and_delete_draft` | |
| 处理输入错误 | 页面先查（`static/js/form.js` 的 `validate`）；后端 `schemas.py` + `validation.py` 返回 422 和出错字段；数据库 CHECK 约束兜底 | `test_leave_validation`、`test_expense_validation`、`test_body_must_match_type`、`test_blank_title_and_unknown_field`、`test_rejected_by_database`、`test_change_password_too_short` | |
| 处理权限不足 | `deps.py` 的 `current_user`（401）、`admin_user`（403）；`workflow.py` 的 `can_view`、`can_approve`（403） | `test_not_logged_in`、`test_draft_only_visible_to_applicant`、`test_other_department_manager_cannot_view`、`test_finance_sees_expense_not_leave`、`test_applicant_actions_only_by_applicant`、`test_cannot_approve_own_request`、`test_only_admin` | |
| 处理重复操作 | 版本号乐观锁（`_save_fields`）返回 409；`client_key` 防重复新建；`approvals` 唯一约束；登录连续失败锁定返回 429；页面请求期间禁用按钮 | `test_two_approvers_at_once_only_one_succeeds`、`test_approve_and_withdraw_at_once`、`test_same_form_submitted_twice_at_once`、`test_double_click_approve`、`test_duplicate_create_returns_same_request`、`test_stale_version`、`test_lock_after_five_failures` | |
| 分四个阶段验收 | 标签 `v0.1`（需求与数据模型）、`v0.2`（首个完整功能）、`v0.3`（测试与部署）、`v1.0`（最终版），见 README「四个阶段」 | — | |
| 证据：代码版本 | Git 提交记录和标签 | — | |
| 证据：关键测试 | 约 150 项测试，GitHub Actions 每次推送运行，README 顶部的徽章显示最近一次结果 | — | |
| 证据：个人演示讲解 | 演示视频 | — | |

## 课件第 8 页：HTTP 接口

| 要求 | 实现位置 | 测试 | 视频 |
|---|---|---|---|
| 输入契约 | `app/schemas.py`：字段类型、长度、范围，`extra="forbid"` 拒绝不认识的字段 | `test_blank_title_and_unknown_field`、`test_expense_validation` | |
| 输出契约 | `app/responses.py`：每个路由都有 `response_model`，只返回声明的字段；`/docs` 能看到每个接口的响应结构和错误码 | `test_list_returns_only_declared_fields`、`test_detail_fields`、`test_me_has_no_password_hash`、`test_openapi_documents_responses` | |
| 状态语义 | `app/errors.py`、`app/handlers.py`：201 / 204 / 401 / 403 / 404 / 409 / 422 / 429 / 503 各有明确含义（[design.md](design.md) 6.1 节）；错误统一为 `{"detail": ...}` | `test_not_found`、`test_wrong_status`、`test_stale_version`、`test_lock_after_five_failures`、`test_health_reports_database_down` | |
| 身份在服务端判断 | 登录 token 放 HttpOnly cookie，库里只存 sha256；每个请求由 `deps.current_user` 查会话表 | `test_logout`、`test_reset_password`、`test_change_password` | |
| 权限在服务端判断 | `workflow.py`；页面只按后端给的 `actions` 显示按钮，后端每个修改接口都重新检查 | `test_applicant_actions_only_by_applicant`、`test_cannot_approve_own_request`、`test_former_approver_can_still_view` | |

## 课件第 26–27 页：缓存

| 要求 | 实现位置 | 测试 | 视频 |
|---|---|---|---|
| no-cache 与 no-store | `app/headers.py`：`/api` 返回 `no-store`，页面和静态文件返回 `no-cache` | `test_api_is_not_cached`、`test_static_file_revalidates_with_etag` | |
| ETag 与 304 | 静态文件带 `ETag`，带 `If-None-Match` 再请求返回 304（Starlette `StaticFiles`）；经过 nginx 压缩后同样有效 | `test_static_file_revalidates_with_etag` | |

## 课件第 28 页：运行证据

| 要求 | 实现位置 | 测试 | 视频 |
|---|---|---|---|
| 启动步骤 | [deployment.md](deployment.md) 1.1 节（本地）、2.1 节（服务器从零开始） | 持续集成的 `compose`、`deploy` 任务按文档步骤启动 | |
| 配置说明 | [deployment.md](deployment.md) 2.2 节环境变量表；`deploy/.env.example`；`app/config.py` | — | |
| 数据库初始化 | `db/schema.sql`、`db/seed.sql`，数据库容器第一次启动时自动执行；`deploy/reset-demo.sh` 恢复演示数据 | `deploy` 任务的「重置演示数据后仍然正常」 | |
| 健康检查结果 | `GET /api/health`（`app/routers/health.py`）：数据库正常 200，连不上 503；三个容器都配了健康检查；服务器上的结果记在 [deployment.md](deployment.md) 第 3 节 | `test_health_ok_without_login`、`test_health_reports_database_down` | |
| 先单体，再加反向代理或容器 | 一个 FastAPI 进程同时提供页面和接口（`app/main.py`）；`v0.3` 加 Docker Compose；部署时前面加 nginx（`deploy/nginx.conf`） | — | |

## 课件第 29 页：技术栈

| 要求 | 实现位置 | 测试 | 视频 |
|---|---|---|---|
| 后端主线 Spring Boot，能力可以迁移到其他技术栈 | FastAPI；概念对照表见 [design.md](design.md) 第 7 节 | — | |
| 控制复杂度，优先做通一条完整业务流程 | 当前支持请假、差旅和报销，扩展范围见（[requirements.md](requirements.md) 第 7 节） | `test_leave_flow`、`test_travel_flow`、`test_expense_two_steps` | |
