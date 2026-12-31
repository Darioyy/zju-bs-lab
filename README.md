# 企业审批系统

B/S 体系软件设计课程大作业。员工在线提交采购、差旅、报销、请假和自定义申请，部门经理、财务和企业负责人按流程审批，申请人随时查看进度。原生 HTML/CSS/JS + FastAPI + PostgreSQL，Docker Compose 部署。

[![测试](https://github.com/Darioyy/zju-bs-lab/actions/workflows/test.yml/badge.svg)](https://github.com/Darioyy/zju-bs-lab/actions/workflows/test.yml)

本版使用新的表结构。请在独立的新数据库卷运行，旧卷不会自动升级，保留原数据，勿直接在旧库执行建表脚本。

演示账号的密码都是 `Demo2026`：

| 账号 | 身份 | 适合演示 |
|---|---|---|
| chenjie | 研发部员工 | 提交采购、请假、差旅、报销 |
| zhangwei | 研发部经理 | 审批第 1 级 |
| wangfang | 财务 | 审批采购、差旅和报销的第 2 级 |
| lina / liuyang | 市场部经理 / 员工 | 另一个部门，看不到研发部的单子 |
| admin | 管理员 | 确认注册、管理部门和用户、查看管理记录，不能直接代审 |
| sunming | 企业负责人 | 采购终审，处理部门经理本人提交的申请 |

## 运行截图（隔离演示库）

| 单据详情：审批流程和记录 | 待我审批：待处理 / 已处理 |
|---|---|
| ![单据详情](docs/images/detail.png) | ![待我审批](docs/images/todo.png) |

390 像素模拟视口：![手机上的单据详情](docs/images/mobile.png)

## 功能

- 注册时申请加入部门，管理员确认后可登录。密码至少 8 个字符。
- 登录、退出；自己改密码；同一账号连续输错 5 次密码锁 15 分钟
- 请假（一级审批：部门经理）、差旅和报销（两级审批：部门经理、财务）
- 采购明细自动合计，按供应商关联报价依据或截图。普通员工的采购依次交部门经理、财务和企业负责人，详见[采购规则](docs/requirements.md#采购)。
- 申请可附 JPEG、PNG、PDF，支持授权预览与下载。每单最多 10 个、合计 30 MiB，单个不超过 10 MiB。
- 草稿可以修改、删除；提交后可以撤回；驳回和撤回后可复制为关联草稿再提交，审批从第 1 级重新开始，历史记录保留
- 我的申请、待处理和已处理支持按类型、状态、提交日期、标题、申请人或编号查找，分页后可从详情返回原页。
- 通知中心保留新待办、通过、驳回和撤回提醒，可查看未读、标为已读或打开单据。页面可见时自动检查新通知，分别显示待办数和未读数。
- 统计页显示个人申请和待办。现任部门经理另可查看本部门的类型和状态分布，以及分列的已批采购、差旅和报销金额。
- 详情先显示申请信息，纵向时间线展示实际审批人、处理时间和意见。
- 报销支持多笔费用、票据上传、无票说明、关联原单和跨单相同票据提醒。
- 管理员管理流程模板、部门和用户：指定经理、兼任角色、停用、重置密码，授权与配置变更留痕
- 提交时保存顺序节点、实际审批人及规则。只有申请人和分配的审批人能看正文
- 手机上能用；页面能用键盘操作，提示信息读屏软件能读到

完整的业务规则见 [docs/requirements.md](docs/requirements.md)。

## 三类异常情况怎么处理

| 情况 | 例子 | 页面 | 后端 | 数据库兜底 | 测试 |
|---|---|---|---|---|---|
| 输入错误 | 结束日期早于开始日期；单笔报销超过 10 万；驳回不写理由 | 提交前先检查，错误显示在输入框下面（`static/js/form.js` 等） | 字段格式由 `app/schemas.py` 检查，跨字段规则在 `app/validation.py`，返回 422 和出错字段 | CHECK 约束（`db/schema.sql`） | `test_leave_validation`、`test_expense_validation`、`test_blank_title_and_unknown_field`、`test_rejected_by_database` |
| 权限不足 | 没登录；看别的部门的单子；审批自己的申请；普通员工调管理接口 | 只显示后端给的可做操作（详情接口的 `actions`） | 没登录 401（`app/deps.py`）；能不能看、能不能审由 `app/workflow.py` 的 `can_view`、`can_approve` 判断，返回 403 | 无 | `test_not_logged_in`、`test_other_department_manager_cannot_view`、`test_cannot_approve_own_request`、`test_only_admin` |
| 重复操作 | 连点保存；同一审批人两个窗口处理同一张单；连续输错密码 | 请求发出后按钮禁用，回来再恢复；新建时带随机 `client_key` | 修改都带版本号，版本对不上返回 409（`app/services/requests.py` 的 `_save_fields`）；同一 `client_key` 只建一张单；输错 5 次返回 429 | 唯一约束：同一人的 `client_key`、同一张单同一轮同一级的审批记录 | `test_two_approvers_at_once_only_one_succeeds`、`test_same_form_submitted_twice_at_once`、`test_double_click_approve`、`test_lock_after_five_failures` |

作业要求对应的代码和测试见 [docs/acceptance.md](docs/acceptance.md)。

## 快速启动

安装 Docker 和 Compose。仅在隔离的开发机运行，先确认 5432 和 8000 端口空闲、下列项目名尚未使用。只开放本机网页的方式见 [部署说明](docs/deployment.md)。

```bash
docker compose -p approval_v1_new up --build
```

浏览器打开 <http://localhost:8000>，接口文档在 <http://localhost:8000/docs>。不用 Docker 的开发方式、跑测试、部署到服务器，见 [docs/deployment.md](docs/deployment.md)。

## 架构

```mermaid
flowchart LR
    B["浏览器<br/>static/ 原生 HTML/CSS/JS"] -->|"fetch /api，cookie 带登录状态"| N["nginx<br/>反向代理、gzip"]
    N --> R
    subgraph A["FastAPI（app/）"]
        R["routers<br/>取参数、选状态码"] --> S["services<br/>状态、权限、事务"]
        S --> W["workflow / validation / accounts<br/>纯函数规则"]
        S --> P["repositories<br/>全部 SQL"]
    end
    P --> D[("PostgreSQL 16")]
```

服务器上 nginx、后端、数据库各是一个容器，只有 nginx 对外开端口；根目录开发配置没有 nginx，浏览器直接访问后端的 8000 端口。各层的职责、数据模型、并发控制和安全措施见 [docs/design.md](docs/design.md)。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/requirements.md](docs/requirements.md) | 需求：角色、状态机、谁能做什么、校验规则、出错时的表现 |
| [docs/design.md](docs/design.md) | 设计：分层、ER 图、并发控制、安全、HTTP 语义、技术选型 |
| [docs/acceptance.md](docs/acceptance.md) | 验收对照：功能范围、实现入口和测试，成片索引单独随交件提供 |
| [docs/deployment.md](docs/deployment.md) | 运行与部署：隔离启动、测试、环境变量和健康检查 |
| `/docs` | 接口文档（Swagger UI）：每个接口的参数、响应结构和错误码 |

## 四个阶段

- [x] 需求与数据模型：标签 `v0.1` → `501a6dd`
- [x] 首个完整功能（登录、提交、审批通过或驳回）：标签 `v0.2` → `1222103`
- [x] 测试与部署（接口测试、数据库约束测试、Docker Compose）：标签 `v0.3` → `2cc6d1e`
- [x] 期末源码冻结：本地标签 `v1.0`。录屏与报告按该标签的提交号另行归档。

`v0.3` 之后加了持续集成、接口响应结构与缓存头、真并发测试、已处理列表、改密码、登录锁定、界面与可访问性改进和服务器部署，见 [提交记录](https://github.com/Darioyy/zju-bs-lab/commits/main)。
