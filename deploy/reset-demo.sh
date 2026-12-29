#!/bin/sh
# 把数据库恢复成演示数据：重新执行 db/schema.sql（删表重建）和 db/seed.sql，不重建容器。
# 所有人都会被登出，新建的单据和账号全部清掉。
#
# 用法：sh deploy/reset-demo.sh（在哪个目录执行都行）
# 每天 04:00 自动执行，crontab -e 加一行（路径按实际的改）：
#   0 4 * * * sh /home/dario/zju-bs-lab/deploy/reset-demo.sh >> /home/dario/reset-demo.log 2>&1

set -eu
cd "$(dirname "$0")/.."

compose() {
    docker compose -f deploy/docker-compose.yml "$@"
}

# 两个文件在同一个 psql 会话里依次执行，任何一句出错就停下（ON_ERROR_STOP）
cat db/schema.sql db/seed.sql | compose exec -T db psql -v ON_ERROR_STOP=1 -q -U postgres -d approval >/dev/null

# 表是删了重建的，重启后端让连接池换上新连接，不用旧连接上缓存的查询
compose restart app >/dev/null
echo "$(date '+%F %T') 演示数据已重置"
