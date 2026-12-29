# 设计说明

需求（做什么、谁能做什么）见 [requirements.md](requirements.md)，这里写怎么做的。

## 1. 架构与分层

### 1.1 目录

```
app/
  main.py            入口：挂路由、接口文档和静态页面
  config.py          配置，全部从环境变量读
  db.py              数据库连接池
  deps.py            路由共用的依赖：数据库连接、当前登录用户、管理员
  schemas.py         请求体的格式（输入契约）
  responses.py       响应体的格式（输出契约），以及 /docs 里列出的错误码
  errors.py          业务错误：401、403、404、409、422、429
  handlers.py        把错误统一转成 {"detail": ...}
  headers.py         缓存和安全相关的响应头
  security.py        密码哈希、登录 token
  workflow.py        状态机和权限规则（纯函数）
  accounts.py        管理部门和用户的规则（纯函数）
  validation.py      跨字段校验（纯函数）
  routers/           路由层：HTTP 相关的事
  services/          业务层：检查状态和权限、管理事务
  repositories/      数据层：所有 SQL
static/              页面、js、css；vendor/ 下是 Swagger UI
db/
  schema.sql         建表和约束
  seed.sql           演示数据
  examples.sql       页面要用的查询，以及数据库约束的验证
tests/               纯逻辑测试，不需要数据库
tests/api/           接口测试、数据库约束测试、并发测试，要连 PostgreSQL
deploy/              服务器部署：生产用 compose、nginx、重置演示数据的脚本
Dockerfile           后端镜像
docker-compose.yml   本地和持续集成用：数据库 + 后端
```

### 1.2 每层做什么

| 层 | 文件 | 做什么 | 不做什么 |
|---|---|---|---|
| 页面 | `static/` | 显示数据、即时校验输入、按后端给的 `actions` 显示按钮 | 不做权限判断：按钮藏起来不等于没权限，后端每次都会再查 |
| 路由 | `app/routers/` | 取路径参数和请求体、设 cookie、选成功时的状态码、声明响应结构 | 不写业务规则 |
| 业务 | `app/services/` | 按固定顺序检查：存在吗（404）→ 看得到吗（403）→ 状态允许吗（409）→ 有资格吗（403）→ 写库；决定事务从哪开始到哪结束 | 不拼 SQL，不碰 HTTP |
| 规则 | `workflow.py`、`validation.py`、`accounts.py` | 状态能不能变、变成什么、谁能做什么、输入合不合规，全是纯函数 | 不碰数据库和 HTTP，所以能脱离数据库单独测试 |
| 数据 | `app/repositories/` | 一个文件对应一张（或一组）表，只读写数据 | 不判断业务规则 |
| 数据库 | `db/schema.sql` | 外键、唯一约束、CHECK 约束，是最后一道防线 | — |

业务层抛 `errors.py` 里的异常（例如 `Conflict("单据已被修改，请刷新后再操作")`），由 `handlers.py` 统一转成状态码和 JSON，业务代码不用关心返回格式。

### 1.3 一个请求怎么走：经理点「通过」

```mermaid
sequenceDiagram
    participant P as 页面 detail.js
    participant R as routers/requests.py
    participant S as services/requests.py
    participant W as workflow.py
    participant D as repositories + PostgreSQL
    P->>R: POST /api/requests/1/approve {version: 2, comment}
    R->>R: deps.current_user：cookie 里的 token → 用户，找不到 401
    R->>S: decide(user, 1, version=2, "approve")
    S->>D: 读单据和部门经理
    S->>W: can_view？check_status？can_approve？
    W-->>S: 不满足就抛 403 / 409
    S->>D: 事务开始
    S->>D: UPDATE requests ... WHERE id=1 AND version=2
    S->>D: INSERT INTO approvals ...
    S->>D: 事务提交（任何一步失败都回滚）
    S-->>R: 操作后的详情
    R-->>P: 200 + RequestDetail（按 response_model 过滤字段）
```

## 2. 数据模型

```mermaid
erDiagram
    departments ||--o{ users : "成员"
    users |o--o{ departments : "担任经理"
    users ||--o{ sessions : "登录"
    users ||--o{ requests : "申请"
    departments ||--o{ requests : "新建时所在部门"
    requests ||--o| leave_details : "请假明细"
    requests ||--o| expense_details : "报销明细"
    requests ||--o{ approvals : "审批记录"
    users ||--o{ approvals : "审批人"

    departments {
        int id PK
        varchar name UK
        int manager_id FK "部门经理，可以没有"
    }
    users {
        int id PK
        varchar username UK
        varchar display_name
        text password_hash "pbkdf2_sha256"
        varchar role "staff / finance / admin"
        int department_id FK "管理员可以为空"
        bool is_active "停用只做标记"
    }
    sessions {
        char token_hash PK "token 的 sha256"
        int user_id FK
        timestamptz expires_at
    }
    login_failures {
        varchar username PK "输入的用户名，不引用 users"
        int failed_count
        timestamptz locked_until
    }
    requests {
        int id PK
        varchar type "leave / expense"
        varchar title
        int applicant_id FK
        int department_id FK
        uuid client_key "和 applicant_id 一起唯一"
        varchar status
        smallint round "第几次提交"
        smallint total_steps "提交时确定"
        smallint current_step
        int version "每次修改加 1"
    }
    leave_details {
        int request_id PK, FK
        varchar kind
        date start_date
        date end_date
        numeric days
        text reason
    }
    expense_details {
        int request_id PK, FK
        varchar category
        numeric amount
        text reason
    }
    approvals {
        int id PK
        int request_id FK
        smallint round
        smallint step
        int approver_id FK
        varchar decision "approve / reject"
        text comment
    }
```

几个设计上的选择：

- **部门经理不是角色**，是部门表上的 `manager_id`。换经理只改一处；停在第 1 级的单子审批时按部门表现查经理，所以换完自动转给新经理。
- **请假和报销共用 `requests` 表**，各自特有的字段放在明细表里，一对一。状态、版本号、审批记录这些两种单据一样的东西只写一套。
- **审批记录带轮次 `round`**。被驳回后重新提交是新的一轮，之前几轮的记录保留，详情页能看到全部历史。
- **`login_failures` 不引用 `users`**：不存在的用户名也要计数，见 5.5 节。
- 约束尽量放进数据库：驳回必须写理由、请假天数是半天的倍数且不超过日期跨度、审批中必须有当前级且不超过总级数等，`db/schema.sql` 里都有 CHECK。`tests/api/test_constraints.py` 绕过后端直接写库，验证这些语句都会被拒绝。

## 3. 状态机

状态图和每个操作的前提见 [requirements.md](requirements.md) 第 3 节。代码里对应 `app/workflow.py`：

- `ALLOWED_FROM`：每个操作只能在哪些状态下做。`check_status` 不满足就抛 409。
- `transition`：返回这次操作要写回的字段，例如提交时 `round + 1`、`current_step = 1`、按类型定 `total_steps`。
- `step_approver`：第几级本来该谁审。部门没有经理、或者经理就是申请人时，第 1 级由管理员审。
- `can_view`、`can_approve`、`allowed_actions`：谁能看、谁能审、详情页显示哪些按钮。

待我审批的列表用 SQL 查（`repositories/requests.py` 的 `TODO_WHERE`），条件必须和 `can_approve` 一致，两处的注释互相指着，改一处要同时改另一处；`tests/test_workflow.py` 的 `test_step_approver_matches_can_approve` 和接口测试一起保证它们对得上。

## 4. 并发控制

可能同时发生的事：两个人同时审批同一张单；经理点通过的同时申请人点撤回；网络慢时连点保存；同一个页面开了两个标签页各改各的。

| 手段 | 在哪里 | 挡住什么 |
|---|---|---|
| 版本号（乐观锁） | `requests.version`；`repositories/requests.py` 的 `update_fields` 写 `UPDATE ... WHERE id = %s AND version = %s` | 页面带上读到的版本号，单子在这之间被别人改过就一行都更新不到，返回 409，页面刷新成最新状态 |
| 防重复提交的 `client_key` | 前端打开新建页时生成一个 UUID；`UNIQUE (applicant_id, client_key)`，插入时 `ON CONFLICT DO NOTHING` | 连点、重试发出的新建请求带同一个值，只建一张单，重复的请求返回第一次建好的那张 |
| 唯一约束 | `approvals` 上 `UNIQUE (request_id, round, step)` | 就算应用层的检查被绕过，同一轮同一级也只能有一条审批记录 |
| 事务 | `services/requests.py` 的 `decide` 里 `with conn.transaction():` | 改单据状态和写审批记录要么都成功，要么都不做，不会出现「状态变了但没有记录」 |
| 页面上禁用按钮 | 各页面的 `setBusy` | 请求回来之前按钮点不动，大部分连点在这里就挡住了 |

为什么用乐观锁不用悲观锁（`SELECT ... FOR UPDATE`）：审批系统里同一张单被同时修改的情况很少，乐观锁平时不加锁、不排队；真冲突了让后到的人刷新重来，而且「你看到的已经不是最新的」本来就该告诉用户。悲观锁要在读的时候就锁住，持有时间跨越用户思考的那几十秒是不可能的，只能在一个请求内部用，挡不住「页面上看到的是旧版本」这种情况。

**检查用读出来的版本号，写库也用读出来的版本号**（`_save_fields`）：页面传来的版本号只用来判断用户看到的是不是最新的；之后的状态检查和权限检查都是对着读出来的那一份做的，写库时用它的版本号，读出来以后有人改过就更新不到，检查和写入之间的空隙也补上了。

测试：

- `tests/api/test_concurrency.py`：两个线程在 `threading.Barrier` 处对齐后同时发请求。两人同时审批，结果必须是一个 200、一个 409，数据库里只多一条审批记录；审批和撤回同时发生，只能有一个生效；同一个表单同时提交两次，只建一张单。
- `tests/api/test_requests_api.py`：`test_double_click_approve`（先后点两次）、`test_concurrent_edit`、`test_stale_version`、`test_duplicate_create_returns_same_request`。

## 5. 安全

### 5.1 密码

- 存 `pbkdf2_sha256$迭代次数$盐$哈希`，26 万次迭代，盐每次随机（`app/security.py`），只用标准库。同一个密码两次哈希结果不同。
- 比较用 `hmac.compare_digest`，耗时不随「前几个字节对不对」变化。
- 用户名不存在时也算一次哈希（`services/auth.py` 的 `DUMMY_HASH`），两种失败耗时差不多，没法靠响应快慢判断账号存不存在。

### 5.2 会话

- 登录成功生成 32 字节随机 token 放进 cookie，数据库里**只存 token 的 sha256**。数据库泄露了，拿到的哈希也不能当 cookie 用。
- cookie 属性：`HttpOnly`（页面脚本读不到，被注入脚本也偷不走）、`SameSite=Lax`（别的网站发起的 POST 不带这个 cookie，防 CSRF）、`Secure` 由 `COOKIE_SECURE` 控制（现在只有 http，所以关着）。
- 8 小时过期；每次登录顺手删掉所有人已过期的会话。
- 停用账号、管理员重置密码时删掉这个用户的所有会话，立即失效；用户自己改密码时删掉其他会话，保留当前这个。

### 5.3 权限在服务端判断

页面只按后端给的 `actions` 显示按钮，真正的判断在 `workflow.py`，每个修改接口都会重新检查。直接用 curl 调接口也绕不过去，见 `test_applicant_actions_only_by_applicant`、`test_cannot_approve_own_request`、`test_only_admin`。没权限看的单子返回 403，不返回内容。

### 5.4 注入

- SQL：全部用参数绑定（`%s`），不拼用户输入。唯一动态拼列名的 `update_fields` 用白名单 `UPDATABLE` 加 `sql.Identifier`。
- XSS：`static/js/common.js` 的 `el()` 把用户填的内容一律当文本节点插入，不用 `innerHTML`。`test_html_in_title_is_stored_as_text` 验证标题里的 `<script>` 原样存、原样返回。
- 第二道防线是 CSP（`app/headers.py`）：`default-src 'self'`，脚本、样式只能来自本站，内联脚本和内联样式不执行，就算注入了 `<script>` 浏览器也不跑。所以页面里没有内联 `style` 和 `onclick`，`test_pages_have_no_inline_style_or_script` 检查每个页面。
- 其他响应头：`frame-ancestors 'none'` 和 `X-Frame-Options: DENY` 防点击劫持；`X-Content-Type-Options: nosniff`；`Referrer-Policy: same-origin`。

### 5.5 登录锁定

同一个用户名连续输错 5 次锁 15 分钟（`services/auth.py`、`repositories/login_failures.py`）：

- 锁定期间**不验证密码**，输对了也返回 429，否则锁定挡不住一直猜。
- 不存在的用户名也照样计数、照样锁。只锁存在的账号的话，别人输错 5 次看锁不锁，就知道账号存不存在。
- 计数用一条 `INSERT ... ON CONFLICT DO UPDATE` 完成，加一和判断要不要锁在同一条语句里，并发的失败请求不会漏数。
- 429 带 `Retry-After` 响应头（剩余秒数），提示里写剩几分钟（向上取整）。
- 登录成功、管理员重置密码时清零。

### 5.6 开放跳转

登录页的 `?next=` 只跳回本站页面（`static/js/login.js` 的 `nextPage`）：按浏览器的规则把它解析成完整地址，再比较 origin。只看是不是以 `/` 开头不够，`/\evil.com` 和 `//evil.com` 都会被浏览器当成外站。

## 6. HTTP 语义

### 6.1 状态码

| 状态码 | 什么时候 |
|---|---|
| 200 | 查询成功；提交、审批等操作成功，返回操作后的详情，页面直接用它刷新 |
| 201 | 新建成功，返回 `{"id": ...}` |
| 204 | 成功且没有内容要返回：退出、删除草稿、改密码、管理操作 |
| 401 | 没登录或登录过期，页面跳到登录页，登录后回到原来的页面 |
| 403 | 登录了但没权限，例如看别的部门的单子、审批自己的申请 |
| 404 | 单据或用户不存在 |
| 409 | 状态不允许这个操作（已通过的单子再驳回），或单子已经被别人改过 |
| 422 | 输入不合法，`detail` 是字段错误的列表，页面把原因显示在对应输入框下面 |
| 429 | 密码连续输错太多次，带 `Retry-After` |
| 503 | 健康检查发现数据库连不上 |

错误统一返回 `{"detail": ...}`：一般错误是一句话；422 是 `[{"loc": ["body", "leave", "end_date"], "msg": "结束日期不能早于开始日期"}]`。FastAPI 自带的参数校验错误也转成了同样的格式和中文提示（`handlers.py`），前端只处理一种。

### 6.2 输入输出契约

- 输入：`app/schemas.py` 的 Pydantic 模型，字段类型、长度、范围不合格直接 422；`extra="forbid"`，多传了不认识的字段也报错。
- 输出：每个路由都写了 `response_model`（`app/responses.py`），FastAPI 按它过滤返回值，没声明的字段（`client_key`、`password_hash`）不会发出去；金额和天数是 JSON 数字，不是字符串。可能的错误码用 `error_docs(...)` 列在 `/docs` 里。`tests/api/test_http.py` 检查返回的字段集合和接口文档。

### 6.3 缓存

| 响应 | `Cache-Control` | 为什么 |
|---|---|---|
| `/api/*` | `no-store` | 数据因人而异、随时在变，浏览器和中间的代理都不许存 |
| 页面、js、css | `no-cache` + `ETag` | 可以存，但每次用之前要带 `If-None-Match` 问一次服务器；文件没变返回 304、不重发内容 |

`no-cache` 不是「不缓存」，是「用之前必须先验证」；`no-store` 才是完全不存。ETag 和 304 由 Starlette 的 `StaticFiles` 处理，`test_static_file_revalidates_with_etag` 验证第二次请求返回 304 且没有内容。经过 nginx 时，gzip 压缩会把强 ETag 改成弱 ETag（`W/"..."`），Starlette 比较时会去掉 `W/`，304 照样生效。

## 7. 接口一览

都在 `/api` 下，登录状态放在 HttpOnly cookie 里。参数和响应结构以 `/docs` 为准。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/login` | 登录 |
| POST | `/logout` | 退出 |
| GET | `/me` | 当前用户 |
| POST | `/me/password` | 改自己的密码 |
| GET | `/health` | 健康检查，不用登录：数据库正常返回 200，否则 503 |
| GET | `/requests?status=` | 我的申请，按更新时间倒序 |
| GET | `/requests/todo` | 待我审批 |
| GET | `/requests/todo/count` | 待我审批的数量，导航栏用 |
| GET | `/requests/done` | 我审批过的，每张一行，带我最后一次的结论 |
| POST | `/requests` | 新建草稿，带 `client_key` 防重复 |
| GET | `/requests/{id}` | 详情，含每一级由谁审、审批记录和当前用户能做的操作 |
| PUT | `/requests/{id}` | 修改草稿 |
| DELETE | `/requests/{id}?version=` | 删除草稿 |
| POST | `/requests/{id}/submit` | 提交 |
| POST | `/requests/{id}/withdraw` | 撤回 |
| POST | `/requests/{id}/reopen` | 被驳回后改回草稿 |
| POST | `/requests/{id}/approve` | 通过当前一级 |
| POST | `/requests/{id}/reject` | 驳回，必须写理由 |

管理接口在 `/api/admin` 下，只有管理员能用：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/departments` | 部门列表，含经理和在职人数 |
| POST | `/departments` | 新建部门 |
| PUT | `/departments/{id}` | 改名、指定经理 |
| GET | `/users` | 用户列表 |
| POST | `/users` | 新建用户 |
| PUT | `/users/{id}` | 改姓名、角色、部门 |
| POST | `/users/{id}/deactivate` | 停用 |
| POST | `/users/{id}/activate` | 启用 |
| POST | `/users/{id}/password` | 重置密码 |

修改类的操作都要带上页面看到的 `version`，单子已经被别人改过时返回 409。

## 8. 技术选型

课件第 29 页：后端主线是 Java / Spring Boot，再用 ASP.NET Core 对照；HTTP、数据库、权限、测试和部署能力可以迁移到其他技术栈；控制复杂度，优先做通一条完整业务流程。

这个项目用 FastAPI，理由：

- 代码量小，一条完整的业务流程（新建 → 提交 → 逐级审批 → 驳回重提）能尽早做通，时间花在状态机、权限、并发和测试上，而不是框架配置上。
- 课件要求的几样东西它都直接支持：请求体校验（Pydantic）、响应结构声明并自动生成接口文档（`response_model` → OpenAPI → `/docs`）、依赖注入（`Depends`）、测试客户端（`TestClient`）。
- 不用 ORM，SQL 都写在 repositories 里：版本号更新、`ON CONFLICT`、部分索引、CHECK 约束这些数据库层面的做法看得见，不被 ORM 藏起来。

概念上和 Spring Boot、ASP.NET Core 一一对应，换框架时设计不用变：

| 概念 | 本项目（FastAPI） | Spring Boot | ASP.NET Core |
|---|---|---|---|
| 路由与控制器 | `APIRouter` + `@router.post("/{id}/approve")` | `@RestController` + `@PostMapping("/{id}/approve")` | `[ApiController]` + `[HttpPost("{id}/approve")]`，或 Minimal API 的 `app.MapPost` |
| 依赖注入 | `Depends(get_conn)`、`Annotated[dict, Depends(current_user)]` | 构造器注入，`@Service`、`@Repository` | `builder.Services.AddScoped<T>()` + 构造函数注入 |
| 请求绑定与校验 | Pydantic 模型，`Field(min_length=1, max_length=100)` | `@RequestBody @Valid` + Bean Validation（`@NotBlank`、`@Size`） | 模型绑定 + DataAnnotations（`[Required]`、`[StringLength]`） |
| 响应结构与接口文档 | `response_model` → 自动生成 OpenAPI | DTO + springdoc-openapi | DTO + Swashbuckle / `Microsoft.AspNetCore.OpenApi` |
| 统一错误处理 | `@app.exception_handler(AppError)` | `@RestControllerAdvice` + `@ExceptionHandler` | 异常处理中间件 / `IExceptionFilter`，`ProblemDetails` |
| 身份验证 | 依赖 `current_user`：读 cookie → 查会话表 | Spring Security 的 `SecurityFilterChain`，自定义 `OncePerRequestFilter` | `AddAuthentication().AddCookie()` + `[Authorize]` |
| 权限判断 | `workflow.can_view`、`can_approve`（纯函数） | `@PreAuthorize` 或 Service 里判断 | `[Authorize(Policy = ...)]` / `IAuthorizationHandler` |
| 事务 | `with conn.transaction():` | `@Transactional` | `BeginTransactionAsync()` / `TransactionScope` |
| 数据访问 | psycopg 3 手写 SQL，按表分 repository | Spring Data JPA / `JdbcTemplate` | EF Core / Dapper |
| 乐观锁 | `UPDATE ... WHERE version = %s` | JPA `@Version` | EF Core `[ConcurrencyCheck]` / `IsRowVersion()` |
| 中间件与响应头 | `@app.middleware("http")` | `Filter` / `HandlerInterceptor` | `app.Use(...)` 中间件 |
| 配置 | 环境变量（`app/config.py`） | `application.yml` + `@Value` | `appsettings.json` + `IConfiguration` |
| 测试 | pytest + `TestClient`，连真实 PostgreSQL | JUnit 5 + `@SpringBootTest` + MockMvc | xUnit + `WebApplicationFactory` |

## 9. 测试

共约 150 项（含参数化展开），每次推送由 GitHub Actions 运行：

| 文件 | 测什么 | 要数据库 |
|---|---|---|
| `tests/test_workflow.py` | 状态机、每一级由谁审、谁能看、详情页按钮 | 否 |
| `tests/test_validation.py`、`test_accounts.py`、`test_security.py` | 跨字段校验、管理规则、密码哈希 | 否 |
| `tests/api/test_requests_api.py` | 申请单的完整流程，以及 401、403、404、409、422 各类错误 | 是 |
| `tests/api/test_account_api.py` | 改密码、登录锁定 | 是 |
| `tests/api/test_admin_api.py` | 管理部门和用户 | 是 |
| `tests/api/test_concurrency.py` | 两个线程同时发请求 | 是 |
| `tests/api/test_constraints.py` | 绕过后端直接写库，约束会拒绝 | 是 |
| `tests/api/test_http.py`、`test_docs.py`、`test_health.py` | 响应结构、缓存头、安全头、接口文档、健康检查 | 是 |

持续集成（`.github/workflows/test.yml`）有三个任务：`pytest` 跑上面全部测试（连不上数据库算失败）；`compose` 按本地方式构建启动并登录；`deploy` 按服务器上的方式（带 nginx）启动，检查端口没有对外开放、重置脚本能用。
