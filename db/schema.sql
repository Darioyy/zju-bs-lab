-- 企业审批系统 数据库结构（PostgreSQL 16）
--
-- 用法：psql -U postgres -d approval -f db/schema.sql
-- 会先删掉同名的表再重建，表里原有的数据全部丢失，只在开发时用。

DROP TABLE IF EXISTS notifications, custom_files, custom_details, template_versions, templates,
                     expense_receipts, expense_items, purchase_quotes, purchase_items, purchase_details,
                     admin_audit, request_steps, approvals, attachments, travel_details,
                     expense_details, leave_details, requests, sessions,
                     login_failures, users, departments CASCADE;


-- 部门 -----------------------------------------------------------------

CREATE TABLE departments (
    id          serial PRIMARY KEY,
    name        varchar(50) NOT NULL UNIQUE,
    manager_id  integer,                        -- 部门经理，外键在 users 建好后再加
    created_at  timestamptz NOT NULL DEFAULT now()
);


-- 用户 -----------------------------------------------------------------

CREATE TABLE users (
    id             serial PRIMARY KEY,
    username       varchar(32) NOT NULL UNIQUE,
    display_name   varchar(50) NOT NULL,
    email          varchar(254) UNIQUE,
    pending        boolean NOT NULL DEFAULT false,
    extra_roles    text[] NOT NULL DEFAULT '{}',
    password_hash  text NOT NULL,               -- pbkdf2_sha256$迭代次数$盐$哈希
    role           varchar(10) NOT NULL DEFAULT 'staff',
    department_id  integer REFERENCES departments (id),
    is_active      boolean NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now(),

    CHECK (username ~ '^[a-z0-9_]{3,32}$'),
    CHECK (role IN ('staff', 'finance', 'admin', 'executive')),
    CHECK (extra_roles <@ ARRAY['finance','executive'] AND NOT role = ANY(extra_roles)),
    CHECK (email = lower(email)),
    CHECK (NOT pending OR (NOT is_active AND role = 'staff' AND extra_roles = '{}')),
    CHECK (role = 'admin' OR department_id IS NOT NULL)
);

-- departments 和 users 互相引用，只能后加
ALTER TABLE departments
    ADD FOREIGN KEY (manager_id) REFERENCES users (id) ON DELETE SET NULL;


CREATE TABLE admin_audit (
    id bigserial PRIMARY KEY,
    actor_id integer NOT NULL REFERENCES users(id),
    action text NOT NULL,
    target text NOT NULL,
    changes jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- 登录会话 -------------------------------------------------------------
-- cookie 里放随机 token，库里只存它的 sha256，库泄露了也拿不到能用的 token

CREATE TABLE sessions (
    token_hash  char(64) PRIMARY KEY,
    user_id     integer NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL
);

CREATE INDEX ON sessions (user_id);
CREATE INDEX ON sessions (expires_at);


-- 登录失败计数 ---------------------------------------------------------
-- 按输入的用户名记，不存在的用户名也记，所以不引用 users 表。
-- 连续输错 5 次锁 15 分钟，登录成功或管理员重置密码时删掉这一行

CREATE TABLE login_failures (
    username      varchar(32) PRIMARY KEY,
    failed_count  integer NOT NULL DEFAULT 0,
    locked_until  timestamptz                  -- 锁到什么时候，没锁为 NULL
);


-- 申请单 ---------------------------------------------------------------
-- 所有申请共用的部分放这里，各自特有的字段放明细表

CREATE TABLE requests (
    id             serial PRIMARY KEY,
    type           varchar(10) NOT NULL,
    title          varchar(100) NOT NULL,
    applicant_id   integer NOT NULL REFERENCES users (id),
    department_id  integer NOT NULL REFERENCES departments (id),  -- 新建时申请人所在部门，之后调部门不影响这张单
    source_request_id integer UNIQUE REFERENCES requests(id) ON DELETE RESTRICT,
    client_key     uuid NOT NULL,              -- 前端生成，防止重复提交建出两张单

    status         varchar(10) NOT NULL DEFAULT 'draft',
    round          smallint NOT NULL DEFAULT 0, -- 第几次提交，每次提交加 1
    total_steps    smallint,                    -- 按提交时实际解析的路径确定
    current_step   smallint,                    -- 审批中时等第几级
    version        integer NOT NULL DEFAULT 1,  -- 每次修改加 1，用来发现并发修改

    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    submitted_at   timestamptz,
    finished_at    timestamptz,                 -- 通过、驳回或撤回的时间

    UNIQUE (applicant_id, client_key),
    CHECK (type IN ('leave', 'expense', 'travel', 'purchase', 'custom')),
    CHECK (char_length(btrim(title)) >= 1),
    CHECK (status IN ('draft', 'pending', 'approved', 'rejected', 'withdrawn')),
    CHECK (total_steps BETWEEN 1 AND CASE WHEN type = 'custom' THEN 10 ELSE 3 END),
    -- 审批中必须知道在第几级；NULL 参与比较结果是 NULL，CHECK 会放过，所以要写 IS NOT NULL
    CHECK (status <> 'pending' OR
           (total_steps IS NOT NULL AND current_step IS NOT NULL
            AND current_step BETWEEN 1 AND total_steps)),
    CHECK (status = 'draft' OR round >= 1)
);

CREATE INDEX ON requests (applicant_id, updated_at DESC);  -- 我的申请按更新时间倒序
-- 待审批列表只查 pending 的单子，用部分索引
CREATE INDEX ON requests (current_step, department_id) WHERE status = 'pending';

-- 二进制内容跟随数据库卷，文件名只用于展示。详情查询仅读取元数据。
CREATE TABLE attachments (
    id serial PRIMARY KEY,
    request_id integer NOT NULL REFERENCES requests(id) ON DELETE CASCADE,
    filename varchar(180) NOT NULL CHECK (length(filename) > 0),
    media_type text NOT NULL CHECK (media_type IN ('image/png','image/jpeg','application/pdf')),
    uploader_id integer NOT NULL REFERENCES users(id),
    uploaded_at timestamptz NOT NULL DEFAULT now(),
    content bytea NOT NULL CHECK (octet_length(content) BETWEEN 1 AND 10485760),
    size integer GENERATED ALWAYS AS (octet_length(content)) STORED,
    UNIQUE (request_id, id)
);
-- 只索引文件摘要，避免每次打开报销详情都读取所有历史票据。
CREATE INDEX attachments_content_hash ON attachments (sha256(content));

-- version 防止管理界面覆盖并发修改，revision 只在发布新定义时递增。
CREATE TABLE templates (
    id serial PRIMARY KEY,
    version integer NOT NULL DEFAULT 1,
    revision integer NOT NULL DEFAULT 1,
    enabled boolean NOT NULL DEFAULT true
);

CREATE TABLE template_versions (
    template_id integer NOT NULL REFERENCES templates(id),
    revision integer NOT NULL,
    department_id integer NOT NULL REFERENCES departments(id),
    name varchar(60) NOT NULL,
    description varchar(500) NOT NULL,
    fields jsonb NOT NULL CHECK (jsonb_array_length(fields) BETWEEN 1 AND 40),
    nodes jsonb NOT NULL CHECK (jsonb_array_length(nodes) BETWEEN 2 AND 10),
    PRIMARY KEY (template_id, revision)
);
ALTER TABLE templates ADD FOREIGN KEY (id, revision)
    REFERENCES template_versions(template_id, revision) DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE custom_details (
    request_id integer PRIMARY KEY REFERENCES requests(id) ON DELETE CASCADE,
    template_id integer NOT NULL,
    revision integer NOT NULL,
    answers jsonb NOT NULL,
    FOREIGN KEY (template_id, revision) REFERENCES template_versions(template_id, revision)
);

CREATE TABLE custom_files (
    request_id integer NOT NULL REFERENCES custom_details(request_id) ON DELETE CASCADE,
    field_key text NOT NULL,
    attachment_id integer NOT NULL,
    PRIMARY KEY (request_id, field_key),
    FOREIGN KEY (request_id, attachment_id) REFERENCES attachments(request_id, id) ON DELETE CASCADE
);

CREATE TABLE purchase_details (
    request_id integer PRIMARY KEY REFERENCES requests(id) ON DELETE CASCADE,
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    arrival_date date NOT NULL,
    budget numeric(12,2) NOT NULL CHECK (budget > 0 AND budget <> 'NaN'),
    notes varchar(500) NOT NULL,
    choice_reason varchar(500) NOT NULL,
    single_reason varchar(500) NOT NULL
);

CREATE TABLE purchase_items (
    request_id integer NOT NULL REFERENCES purchase_details(request_id) ON DELETE CASCADE,
    position smallint NOT NULL CHECK (position > 0),
    name varchar(100) NOT NULL CHECK (length(btrim(name)) > 0),
    spec varchar(100) NOT NULL CHECK (length(btrim(spec)) > 0),
    quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 999999),
    unit varchar(20) NOT NULL CHECK (length(btrim(unit)) > 0),
    unit_price numeric(12,2) NOT NULL CHECK (unit_price > 0 AND unit_price <> 'NaN'),
    subtotal numeric(18,2) GENERATED ALWAYS AS (quantity * unit_price) STORED,
    PRIMARY KEY (request_id, position)
);

CREATE TABLE purchase_quotes (
    request_id integer NOT NULL REFERENCES purchase_details(request_id) ON DELETE CASCADE,
    position smallint NOT NULL CHECK (position > 0),
    supplier varchar(100) NOT NULL CHECK (length(btrim(supplier)) > 0),
    quoted_on date NOT NULL,
    amount numeric(12,2) NOT NULL CHECK (amount > 0 AND amount <> 'NaN'),
    basis varchar(500) NOT NULL,
    online boolean NOT NULL,
    url varchar(2048) NOT NULL,
    selected boolean NOT NULL,
    attachment_id integer,
    PRIMARY KEY (request_id, position),
    -- 草稿移除文件后保留报价，提交前重新核对凭据。
    FOREIGN KEY (request_id, attachment_id) REFERENCES attachments(request_id, id)
        ON DELETE SET NULL (attachment_id)
);


CREATE TABLE leave_details (
    request_id  integer PRIMARY KEY REFERENCES requests (id) ON DELETE CASCADE,
    kind        varchar(10) NOT NULL,
    start_date  date NOT NULL,
    end_date    date NOT NULL,
    days        numeric(4, 1) NOT NULL,
    reason      text NOT NULL,

    CHECK (kind IN ('annual', 'sick', 'personal')),
    CHECK (end_date >= start_date),
    -- 以半天为单位，且不超过起止日期跨的天数（date 相减得到整数天）
    CHECK (days > 0 AND days * 2 = trunc(days * 2) AND days <= end_date - start_date + 1),
    CHECK (char_length(btrim(reason)) BETWEEN 1 AND 500)
);


-- 统一填写北京时间，首尾所在日期都计入自然日天数。
CREATE TABLE travel_details (
    request_id integer PRIMARY KEY REFERENCES requests(id) ON DELETE CASCADE,
    origin varchar(100) NOT NULL CHECK (length(btrim(origin)) > 0),
    destination varchar(100) NOT NULL CHECK (length(btrim(destination)) > 0),
    start_at timestamp NOT NULL,
    end_at timestamp NOT NULL CHECK (end_at >= start_at),
    days integer GENERATED ALWAYS AS (end_at::date - start_at::date + 1) STORED,
    purpose varchar(500) NOT NULL CHECK (length(btrim(purpose)) > 0),
    companions varchar(200) NOT NULL DEFAULT '',
    transport varchar(80) NOT NULL CHECK (length(btrim(transport)) > 0),
    budget numeric(12, 2) NOT NULL CHECK (budget >= 0 AND budget <> 'NaN')
);

CREATE TABLE expense_details (
    request_id integer PRIMARY KEY REFERENCES requests(id) ON DELETE CASCADE,
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    notes varchar(500) NOT NULL DEFAULT '',
    linked_request_id integer REFERENCES requests(id) CHECK (linked_request_id <> request_id)
);

CREATE TABLE expense_items (
    request_id integer NOT NULL REFERENCES expense_details(request_id) ON DELETE CASCADE,
    position smallint NOT NULL CHECK (position BETWEEN 1 AND 100),
    category text NOT NULL CHECK (category IN ('transport', 'lodging', 'meal', 'office', 'other')),
    incurred_on date NOT NULL,
    purpose varchar(500) NOT NULL CHECK (length(btrim(purpose)) > 0),
    amount numeric(12,2) NOT NULL CHECK (amount > 0 AND amount <= 100000),
    no_receipt boolean NOT NULL,
    exception_reason varchar(500) NOT NULL,
    PRIMARY KEY (request_id, position)
);

-- 删除草稿中的附件时解除绑定，保留费用行。提交时重新核验凭据。
CREATE TABLE expense_receipts (
    request_id integer NOT NULL,
    position smallint NOT NULL,
    attachment_id integer NOT NULL,
    number varchar(80) NOT NULL,
    PRIMARY KEY (request_id, attachment_id),
    FOREIGN KEY (request_id, position) REFERENCES expense_items ON DELETE CASCADE,
    FOREIGN KEY (request_id, attachment_id) REFERENCES attachments(request_id, id) ON DELETE CASCADE
);

-- 提交时冻结路径。由 current_step 和节点推导待办。
CREATE TABLE request_steps (
    request_id integer NOT NULL REFERENCES requests(id) ON DELETE RESTRICT,
    step smallint NOT NULL CHECK (step > 0),
    approver text NOT NULL,
    approver_id integer NOT NULL REFERENCES users(id),
    approver_name text NOT NULL,
    approver_role text NOT NULL,
    rule text NOT NULL,
    PRIMARY KEY (request_id, step),
    UNIQUE (request_id, step, approver_id)
);
CREATE INDEX ON request_steps (approver_id, request_id);

-- 审批记录 -------------------------------------------------------------
-- 每一级的通过或驳回记一条。同一张单同一轮同一级只能有一条，
-- 两个人同时点通过时，就算应用层没拦住，第二条也插不进来。

CREATE TABLE approvals (
    id           serial PRIMARY KEY,
    request_id   integer NOT NULL REFERENCES requests (id) ON DELETE RESTRICT,
    round        smallint NOT NULL,
    step         smallint NOT NULL,
    approver_id  integer NOT NULL REFERENCES users (id),
    decision     varchar(10) NOT NULL,
    comment      text NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now(),

    UNIQUE (request_id, round, step),
    FOREIGN KEY (request_id, step, approver_id) REFERENCES request_steps (request_id, step, approver_id),
    CHECK (decision IN ('approve', 'reject')),
    CHECK (decision <> 'reject' OR char_length(btrim(comment)) >= 1),  -- 驳回必须写理由
    CHECK (char_length(comment) <= 500)
);

-- 每次流转按申请版本、事件和收件人去重，历史通知不随待办结束删除。
CREATE TABLE notifications (
    id serial PRIMARY KEY,
    recipient_id integer NOT NULL REFERENCES users(id),
    request_id integer NOT NULL REFERENCES requests(id) ON DELETE RESTRICT,
    version integer NOT NULL CHECK (version > 0),
    kind text NOT NULL CHECK (kind IN ('todo', 'approved', 'rejected', 'withdrawn')),
    step smallint NOT NULL CHECK (step > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    read_at timestamptz,
    UNIQUE (request_id, version, kind, recipient_id),
    FOREIGN KEY (request_id, step) REFERENCES request_steps(request_id, step)
);
CREATE INDEX ON notifications (recipient_id, id DESC);
CREATE INDEX ON notifications (recipient_id, id DESC) WHERE read_at IS NULL;
