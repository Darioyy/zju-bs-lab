# 运行与部署

三种跑法：本地用 Docker 一条命令起来；开发时数据库用 Docker、后端在本机跑；服务器上用 `deploy/` 下的生产配置，前面加 nginx。

## 1. 本地运行

### 1.1 用 Docker

要装 Docker 和 Docker Compose。在仓库根目录：

```bash
docker compose up --build
```

第一次启动时，数据库容器自动执行 `db/schema.sql` 建表、`db/seed.sql` 导入演示数据。两个容器都健康以后，浏览器打开 <http://localhost:8000>，接口文档在 <http://localhost:8000/docs>。

- `Ctrl+C` 停止。
- `docker compose down -v`：停止并删掉数据库数据，下次启动重新导入演示数据。**`db/schema.sql` 改过以后必须这样做一次**，否则数据库还是旧的表结构。
- `docker compose ps`：看两个容器是不是 `healthy`。

### 1.2 开发时

数据库用 Docker，后端在本机跑，改了代码自动重启：

```bash
docker compose up -d db
python3 -m venv .venv                      # Ubuntu 报缺少 venv 模块时先 sudo apt install python3-venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload
```

浏览器打开 <http://127.0.0.1:8000>。数据库地址默认是 `postgresql://postgres:postgres@localhost:5432/approval`，和 `docker-compose.yml` 一致；用自己装的 PostgreSQL 时设环境变量 `DATABASE_URL`，再执行 `db/schema.sql`、`db/seed.sql` 建表和导入演示数据。

### 1.3 测试

```bash
.venv/bin/pytest
```

- `tests/` 下是状态机、校验、密码等纯逻辑测试，不需要数据库。
- `tests/api/` 下是接口测试、数据库约束测试和并发测试。它们连单独的测试库 `approval_test`（没有会自动建，每个测试前清空并重新导入演示数据，不碰 `approval` 库），先 `docker compose up -d db` 就能跑；连不上数据库时自动跳过。
- 每次推送到 GitHub，Actions 自动跑全部测试（`.github/workflows/test.yml`），再按 1.1 的方式构建启动一次，确认健康检查和登录正常。那里设了 `REQUIRE_TEST_DB=1`，连不上数据库算失败，不会跳过。

## 2. 部署到服务器

线上环境：腾讯云轻量应用服务器（上海），Ubuntu 24.04，已装 Docker 和 Docker Compose，Docker Hub 走腾讯云的内网镜像。没有备案的域名，用 IP 加 http 访问。

```
浏览器 ──80──▶ nginx ──8000──▶ app（FastAPI）──5432──▶ db（PostgreSQL 16）
               只有这一个容器对外开端口；app 和 db 只在 Docker 内部网络里能访问
```

用到的文件都在 `deploy/`：

| 文件 | 作用 |
|---|---|
| `docker-compose.yml` | 三个服务：db、app、nginx。都有健康检查，都设了 `restart: unless-stopped` |
| `nginx.conf` | 反向代理到 app，开 gzip，传 `X-Forwarded-For` |
| `.env.example` | 环境变量的模板，复制成 `deploy/.env` 再填。真的 `.env` 只在服务器上 |
| `reset-demo.sh` | 把数据恢复成演示数据，每天凌晨由 cron 执行 |

### 2.1 从零开始的步骤

下面的命令在服务器上执行，一条一行。

**第 1 步：开放 80 端口。** 在腾讯云控制台：轻量应用服务器 → 实例 → 防火墙 → 添加规则，应用类型选 HTTP（TCP 80），来源全部 IPv4，策略允许。数据库的 5432 不要加。

**第 2 步：把代码放到服务器上。** 先试直接从 GitHub 拿：

```bash
cd ~
git clone https://github.com/Darioyy/zju-bs-lab.git
cd ~/zju-bs-lab
```

服务器访问 GitHub 很慢或不通时，在能访问 GitHub 的电脑上打包，再传上去。例如在一台有仓库的 Linux 或 WSL 里：

```bash
git archive --format=tar.gz -o bs.tar.gz HEAD
scp bs.tar.gz <服务器>:~/
```

然后在服务器上解开：

```bash
mkdir -p ~/zju-bs-lab
tar -xzf ~/bs.tar.gz -C ~/zju-bs-lab
cd ~/zju-bs-lab
```

**第 3 步：建 `deploy/.env`。**

```bash
cp deploy/.env.example deploy/.env
openssl rand -hex 16
nano deploy/.env
```

把 `openssl` 输出的 32 位十六进制串填到 `POSTGRES_PASSWORD=` 后面，保存退出（`Ctrl+O` 回车，`Ctrl+X`）。其他几项保持模板里的值。然后收紧权限，只有自己能读：

```bash
chmod 600 deploy/.env
```

**第 4 步：构建并启动。**

```bash
docker compose -f deploy/docker-compose.yml up -d --build
```

第一次要拉三个镜像、装 Python 依赖，几分钟。`-d` 是放到后台运行。

**第 5 步：确认三个服务都健康。**

```bash
docker compose -f deploy/docker-compose.yml ps
curl -i http://127.0.0.1/api/health
```

`ps` 里三个服务的 STATUS 都是 `Up ... (healthy)`；`curl` 返回 `HTTP/1.1 200 OK` 和 `{"status":"ok"}`。刚启动时可能是 `(health: starting)`，等十几秒再看。

再在自己电脑的浏览器里打开 `http://<服务器公网 IP>/`，用演示账号登录。

**第 6 步：每天凌晨 4 点重置演示数据。**

```bash
(crontab -l 2>/dev/null; echo "0 4 * * * sh $HOME/zju-bs-lab/deploy/reset-demo.sh >> $HOME/reset-demo.log 2>&1") | crontab -
crontab -l
```

第一条把一行任务追加到当前用户的 crontab（不会覆盖已有的任务），第二条列出来确认。服务器时区是北京时间。

### 2.2 环境变量

服务器上写在 `deploy/.env` 里，由 `deploy/docker-compose.yml` 读取后传给各个容器。本地运行时都有默认值，不用设。

| 变量 | 谁用 | 默认值 | 说明 |
|---|---|---|---|
| `POSTGRES_PASSWORD` | db、app | 无，服务器上必填 | 数据库密码。用 `openssl rand -hex 16` 生成 |
| `COOKIE_SECURE` | app | `0` | 设成 `1` 时登录 cookie 只走 https。现在只有 http，必须是 `0`，否则登录不上 |
| `SESSION_HOURS` | app | `8` | 登录多久后过期 |
| `HTTP_PORT` | nginx | `80` | 对外的端口 |
| `PIP_INDEX_URL` | 构建 app 镜像 | `https://pypi.org/simple` | 装 Python 依赖用的源。服务器上用 `https://mirrors.cloud.tencent.com/pypi/simple` |
| `DATABASE_URL` | app | `postgresql://postgres:postgres@localhost:5432/approval` | 数据库地址。生产配置里由 `POSTGRES_PASSWORD` 拼出来，不用单独设 |
| `TEST_DATABASE_URL` | 测试 | `postgresql://postgres:postgres@localhost:5432/approval_test` | 测试库地址，库名必须以 `_test` 结尾 |
| `REQUIRE_TEST_DB` | 测试 | 不设 | 设成 `1` 时连不上测试库算失败，持续集成里这样设 |

### 2.3 重置演示数据

```bash
sh ~/zju-bs-lab/deploy/reset-demo.sh
```

重新执行 `db/schema.sql`（删表重建）和 `db/seed.sql`，然后重启 app 容器，容器本身不重建。所有人都会被登出，新建的单据和账号都会清掉。录演示视频前也可以手动执行一次。

### 2.4 看日志

```bash
cd ~/zju-bs-lab
docker compose -f deploy/docker-compose.yml logs --tail 100 app
docker compose -f deploy/docker-compose.yml logs -f nginx
cat ~/reset-demo.log
```

`-f` 是持续输出，`Ctrl+C` 退出。nginx 的日志里每行一个请求，带来源 IP 和状态码；app 的日志里记的来源 IP 也是用户的真实 IP（nginx 传了 `X-Forwarded-For`）。

### 2.5 更新版本

```bash
cd ~/zju-bs-lab
git pull
docker compose -f deploy/docker-compose.yml up -d --build
```

用打包上传的方式时，把新包解到同一个目录覆盖（`deploy/.env` 不在包里，不会被覆盖），再执行最后一条。

**`db/schema.sql` 改过时**，旧库还是旧的表结构，更新后再执行一次 2.3 的重置。

### 2.6 停止和删除

```bash
docker compose -f deploy/docker-compose.yml down       # 停止，数据保留
docker compose -f deploy/docker-compose.yml down -v    # 停止并删掉数据库数据
```

## 3. 健康检查结果

课件要求的运行证据：启动步骤、配置说明、数据库初始化和健康检查结果。启动步骤见第 2.1 节，配置见第 2.2 节，数据库初始化由 `db/schema.sql` 和 `db/seed.sql` 完成（第一次启动时自动执行，之后用 2.3 重置）。

在服务器上的检查结果（2026-12-29 部署后记录）：

```text
$ docker compose -f deploy/docker-compose.yml ps
NAME               IMAGE               COMMAND                  SERVICE   CREATED          STATUS                    PORTS
approval-app-1     approval-app        "uvicorn app.main:ap…"   app       46 seconds ago   Up 40 seconds (healthy)   8000/tcp
approval-db-1      postgres:16         "docker-entrypoint.s…"   db        46 seconds ago   Up 46 seconds (healthy)   5432/tcp
approval-nginx-1   nginx:1.27-alpine   "/docker-entrypoint.…"   nginx     46 seconds ago   Up 34 seconds (healthy)   0.0.0.0:80->80/tcp, [::]:80->80/tcp

$ curl -i http://127.0.0.1/api/health
HTTP/1.1 200 OK
Server: nginx/1.27.5
Date: Tue, 29 Dec 2026 08:53:39 GMT
Content-Type: application/json
Content-Length: 15
Connection: keep-alive
cache-control: no-store
x-content-type-options: nosniff
referrer-policy: same-origin
content-security-policy: default-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'
x-frame-options: DENY

{"status":"ok"}
```

三个服务都是 `healthy`；只有 nginx 映射了宿主机端口（80），app 的 8000 和 db 的 5432 只在 Docker 内部网络里。

手动执行一次重置脚本：

```text
$ sh ~/zju-bs-lab/deploy/reset-demo.sh
2026-12-29 16:55:25 演示数据已重置
```

从外网访问：

```text
$ curl -i http://122.51.47.239/api/health
HTTP/1.1 200 OK
Server: nginx/1.27.5
Date: Tue, 29 Dec 2026 09:06:01 GMT
Content-Type: application/json
Content-Length: 15
Connection: keep-alive
cache-control: no-store
x-content-type-options: nosniff
referrer-policy: same-origin
content-security-policy: default-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'
x-frame-options: DENY

{"status":"ok"}
```
