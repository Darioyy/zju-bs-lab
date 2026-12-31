# 期末验收对照

编号 01～08 对应任务书第 1～4 页各功能项。实现入口相对项目根目录，省略 app/ 前缀。测试简称对应 tests/api/test_简称.py，浏览器指 tests/browser.py。字母为建议演示段落，视频时间以包外层索引为准。

| 项 | 要求 | 核对要点 | 实现入口 | 验证入口 | 段 |
|---|---|---|---|---|---|
| 01 | 登录、退出、个人信息、管理入口 | 员工查看本人信息并退出，普通账号访问管理接口被拒 | routers/auth.py | requests_api、admin_api | A |
| 01 | 申请、待处理、已处理、通知 | 菜单切换，已办保留本人决定，未读数与待办数独立 | static/js/navigation.js | requests_api、inbox | G |
| 01 | 草稿、当前节点、进度、删除确认 | 保存后回填，提交后显示实际审批人，取消删除保留草稿 | static/js/detail.js | requests_api、浏览器 | D |
| 01 | 筛选、分页和返回 | 三张列表按类型、状态、日期、关键词组合查询，保留页码 | repositories/requests.py | reporting、浏览器 | G |
| 01 | 加载、空结果、校验、成功与失败 | 查无匹配项，非法提交定位字段，冲突后核对最新状态 | static/js/form.js | 浏览器、requests_api | F |
| 01 | 编号、归属、时间和持久性 | 服务端确定编号、申请人、部门和时间，重建容器后复查 | db/schema.sql | constraints、浏览器 | H |
| 02 | 三部门与兼任角色 | 研发、市场、财务三部门，确认注册、调整授权可查管理记录 | services/admin.py | registration、admin_api | A |
| 02 | 注册与密码 | 用户名、邮箱唯一，至少八位，密码哈希，待确认账号不可登录 | services/auth.py | registration、account_api | A |
| 02 | 员工、经理、财务、企业负责人 | 限申请人及本单实际节点人员，不能自审或越级 | workflow.py | requests_api、registration | B |
| 02 | 管理员和跨部门权限 | 管理身份本身无权查看或代审，附件另做服务端校验 | routers/attachments.py | registration、attachments | F |
| 02 | 篡改与越权 | 冒填角色、申请人或合计等未声明字段被拒，服务端解析审批人 | schemas.py | registration、expense、requests_api | F |
| 03 | 采购表头和明细 | 填写用途、到货日、预算、备注，按数量与预计单价逐行合计 | services/purchase.py | purchase | B |
| 03 | 两家比价与选择 | 比较供应商、日期、报价与依据，非最低价补理由，金额不得超预算 | static/js/purchase.js | purchase | B |
| 03 | 网购与单一来源 | 网购需要链接和本单截图，仅一家须说明，审批人检查例外 | services/purchase.py | purchase | B |
| 04 | 差旅行程 | 地点、时间、目的、同行、交通、预算、附件，反向日期或负预算被拒 | validation.py | travel、attachments | C |
| 04 | 天数、进度与关联 | 北京时间含首尾自然日，两级通过后可从报销查看摘要 | db/schema.sql | travel、expense | C |
| 05 | 独立及关联报销 | 独立填写说明，关联仅限本人已批采购或差旅，保留备注 | services/expense.py | expense | D |
| 05 | 多行与五类费用 | 交通、住宿、餐饮、办公、其他，增删改后核对日期、用途和正金额 | static/js/expense.js | expense、浏览器 | D |
| 05 | 合计与明细有效性 | 页面按分合计，服务端按精确小数重算，空明细无法提交 | repositories/expenses.py | expense、constraints | D |
| 05 | 每行多票、号码与元数据 | 核对文件名、上传人及时间，同单文件内容与非空票号去重 | services/expense.py | expense | D |
| 05 | 无票例外 | 勾选并填写原因，财务在对应费用下看到突出提示 | static/js/detail.js | expense、浏览器 | D |
| 05 | 附件限额和权限 | JPEG、PNG、PDF，单个 10 MiB，每单 10 个且总计 30 MiB，预览下载同权 | services/attachments.py | attachments | D |
| 06 | 模板发布与启停 | 限定部门，编辑生成新版，停用阻止新单，已提交实例仍按原版审批 | services/templates.py | templates | E |
| 06 | 六类字段及条件 | 单行、多行、金额、日期、单选、附件，标识唯一，条件只能引用前序单选值 | static/js/templates.js | templates | E |
| 06 | 节点顺序与人员 | 2～10 级可排序，指定用户或部门负责人，拒绝重复、缺员或自审 | services/templates.py | templates、浏览器 | E |
| 07 | 状态与复制 | 仅草稿可删，逐级通过，驳回必填，撤回终止待办，复制另建并可追溯 | services/requests.py | requests_api、registration | F |
| 07 | 实例冻结 | 提交固定规则、人员和节点，换经理仅影响后续提交 | services/requests.py | requests_api、templates | E |
| 07 | 重复操作和竞争 | 同键新建只落一单，双审批或审批与撤回竞争仅一方改变状态 | repositories/requests.py | concurrency | F |
| 07 | 审批与管理留痕 | 申请号、轮次、节点、人员、决定、意见和时间可查，授权变更另记 | db/schema.sql | registration、constraints | F |
| 07 | 个人与部门统计 | 现任经理按提交日看本部门分布，三种已批金额分别计算，排除草稿驳回 | repositories/statistics.py | reporting | G |
| 07 | 持久通知 | 新待办、通过、驳回、撤回，事务内写入，重试去重，收件人隔离和标读跳转 | repositories/notifications.py | inbox、concurrency | G |
| 08 | 移动网页 | 模拟窄屏注册、四类填单、选文件、审批和查询，真机拍照未验 | static/css/workspace.css | 浏览器 | D |
| 08 | 前台自动提醒 | 可见页面约五秒轮询，跨会话提醒并跳到详情，未实现后台推送 | static/js/updates.js | alerts、浏览器 | C |
| 08 | 跨单重复票据 | 仅已绑定且内容相同，对照审批中与已通过的单，允许取消或继续 | repositories/expenses.py | alerts、浏览器 | F |
| 08 | 数据库与初始化 | 按顺序建表并装入演示数据，外键、级联和历史保护见设计第 2 节 | db/seed.sql | constraints | H |
| 交付 | 容器、源码与历史 | 核对 Compose 健康状态、冻结提交、源码、日志、标签与 Git bundle | deploy/docker-compose.yml | health、离线恢复 | H |
| 交付 | 文档与演示 | 报告含封面、首页、设计、操作、测试与小结，成片按实际画面另行索引 | README.md | 人工核对 | H |

审批决定按业务轮次 round 追溯，version 用于乐观锁，模板发布版另用 revision。提交和撤回依据申请、冻结节点和通知查阅，不提供每次编辑的历史快照。手机端提供响应式网页，未提供独立 App、小程序或后台推送。未实现会签、委托、催办和 OCR。

## 补充检查

- HTTP 契约、错误码、ETag 与缓存头见 tests/api/test_http.py，本地 Swagger UI 见 test_docs.py。
- 登录失败锁定、改密和会话失效见 test_account_api.py，数据库拒绝非法直接写入见 test_constraints.py。
- 部署步骤与隔离库要求见 [运行与部署](deployment.md)。持续集成配置位于 .github/workflows/test.yml，deploy 只在任务内启动容器。
