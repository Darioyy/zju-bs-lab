# 运行与部署

仅用独立空卷验收。没有旧库自动迁移。建表脚本开头会删除同名表，重置脚本也会清数据，不能对已有业务库运行。旧部署记录可在 Git 历史中查看。

## 1. 本地运行

### 1.1 用 Docker

在含 Dockerfile 的目录用 Docker Compose v2 以上版本运行。推荐采用含 nginx 的配置，只绑定本机回环端口。以下为 PowerShell，先检查项目名与卷名均未占用，若有输出则换一个新项目名。首次构建可能需要联网获取镜像和 Python 依赖。

```powershell
docker ps -a --filter label=com.docker.compose.project=approval_v1_demo -q
docker volume ls --filter label=com.docker.compose.project=approval_v1_demo -q
$env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
$env:HTTP_PORT = '127.0.0.1:18753'
docker compose -p approval_v1_demo -f deploy/docker-compose.yml up -d --build --wait
docker compose -p approval_v1_demo -f deploy/docker-compose.yml ps
Invoke-RestMethod http://127.0.0.1:18753/api/health
```

空卷按顺序执行 db/schema.sql 和 db/seed.sql。应见 db、app、nginx 均 healthy，健康检查返回 status 为 ok。打开 <http://127.0.0.1:18753/>，用 README 中的演示用户登录。接口说明见 [/docs](http://127.0.0.1:18753/docs)。如需复用卷，安全保留本次随机密码，不要重新生成。相同终端运行以下命令停止并保留卷，再将 stop 换成 start 可恢复。

```powershell
docker compose -p approval_v1_demo -f deploy/docker-compose.yml stop
```

根目录的 docker-compose.yml 为本地开发配置，映射 5432 和 8000，密码固定，只适合隔离开发机。需要重现实验初始状态时另起全新项目和卷，勿删除或覆盖旧卷。

### 1.2 测试

使用 Python 3.12 独立环境。以下命令另起临时 PostgreSQL，端口和容器名必须未占用，启动失败立即停止操作。测试会反复清空专用库。确认 pg_isready 显示 accepting connections 才执行 pytest。

```powershell
python -m pip install -r requirements-dev.txt
docker run --rm -d --name approval_v1_check -p 127.0.0.1:18463:5432 --tmpfs /var/lib/postgresql/data -e POSTGRES_PASSWORD=localcheck postgres:16
docker exec approval_v1_check pg_isready -h 127.0.0.1 -U postgres
$env:TEST_DATABASE_URL = 'postgresql://postgres:localcheck@127.0.0.1:18463/approval_v1_test'
$env:REQUIRE_TEST_DB = '1'
python -m pytest -q
docker stop approval_v1_check
```

浏览器回归另用一套 1.1 的空卷和已安装 Edge 的环境。需安装 Playwright、Pillow。脚本固定使用 127.0.0.1:18753，会新增模拟单据与账号，运行前确认该端口只指向本地测试服务，不能用远程转发端口。

```powershell
python tests/browser.py layout pickers rail history custom flow --screens
```

`pickers` 用模拟关联单验证实际点击、展开位置、选中行像素、键盘和表单联动。393 × 852 档使用 Chromium 设备模拟协议设置 50% 缩放，另测 320 × 568、横屏及桌面。需支持 `base-select` 的 Edge，实测版本为 153。旧浏览器仍使用系统选择器。加 `--screens` 后可在 `.pytest_cache/browser` 复查展开画面。录制前还应在设备工具栏选择相同型号和比例，核对菜单、日期、确认框与底部按钮。

`rail` 在开启动画时检查切页期间的侧栏、待办角标及移动端菜单。仅在验证隔离测试卷的持久性时，记下三笔费用的单号，重建同一测试项目的容器并保留卷后运行 `python tests/browser.py persist 单号`。

## 2. 配置

deploy/docker-compose.yml 用 nginx 反向代理，后端与数据库只在 Compose 网络内通信。部署到其他环境前先规划备份、恢复与迁移，替换演示账号，配置 HTTPS 并启用安全 Cookie。不要使用公开的演示密码存放真实数据。



服务器上写在 `deploy/.env` 里，由 `deploy/docker-compose.yml` 读取后传给各个容器。本地运行时都有默认值，不用设。

| 变量 | 谁用 | 默认值 | 说明 |
|---|---|---|---|
| `POSTGRES_PASSWORD` | db、app | 无，服务器上必填 | 数据库密码。用 `openssl rand -hex 16` 生成 |
| `COOKIE_SECURE` | app | `0` | 设成 `1` 时登录 cookie 只走 https。本地 HTTP 演示使用 `0`，否则登录不上 |
| `SESSION_HOURS` | app | `8` | 登录多久后过期 |
| `HTTP_PORT` | nginx | `80` | 对外的端口 |
| `PIP_INDEX_URL` | 构建 app 镜像 | `https://pypi.org/simple` | 装 Python 依赖用的源。可按构建环境配置 |
| `DATABASE_URL` | app | `postgresql://postgres:postgres@localhost:5432/approval` | 数据库地址。生产配置里由 `POSTGRES_PASSWORD` 拼出来，不用单独设 |
| `TEST_DATABASE_URL` | 测试 | `postgresql://postgres:postgres@localhost:5432/approval_test` | 测试库地址，库名必须以 `_test` 结尾 |
| `REQUIRE_TEST_DB` | 测试 | 不设 | 设成 `1` 时连不上测试库算失败，持续集成里这样设 |
