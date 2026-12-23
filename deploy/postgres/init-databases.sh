#!/bin/sh
# 初始化单库多 schema 与六个业务账号（幂等，可重复执行）。
#
# 数据隔离按需求规格 BR-01／QN-12 与架构方案 §4：同一个 PostgreSQL 数据库，
# 六个业务服务各有一个只属于自己的 schema 与登录角色；角色只被授予自己 schema 的权限，
# public schema 不授予业务角色任何权限，因此跨 schema 直查会在数据库层被拒绝。
#
# 口令：默认取 SE_SERVICE_PASSWORD（本地开发值），可用 SE_<域名大写>_PASSWORD 单独覆盖。
# 生产环境必须为每个账号设置不同的强口令。
set -eu

PGHOST="${PGHOST:-db}"
PGUSER="${PGUSER:-postgres}"
export PGPASSWORD="${PGPASSWORD:-postgres}"
DB_NAME="${DB_NAME:-se_course}"
SE_SERVICE_PASSWORD="${SE_SERVICE_PASSWORD:-se_course_dev_password}"

DOMAINS="identity directory consultation notification analytics ai"

psql_admin() {
    psql -h "${PGHOST}" -U "${PGUSER}" -d "${DB_NAME}" -v ON_ERROR_STOP=1 -tAc "$1"
}

psql_run() {
    psql -h "${PGHOST}" -U "${PGUSER}" -d "${DB_NAME}" -v ON_ERROR_STOP=1 -c "$1"
}

echo "初始化数据库 ${DB_NAME} 的 schema 与账号"
# public schema 不对任何业务角色开放
psql_run "REVOKE CREATE ON SCHEMA public FROM PUBLIC;"

for domain in ${DOMAINS}; do
    upper="$(echo "${domain}" | tr '[:lower:]' '[:upper:]')"
    role="se_${domain}"
    eval "override=\${SE_${upper}_PASSWORD:-}"
    password="${override:-${SE_SERVICE_PASSWORD}}"

    exists="$(psql_admin "SELECT 1 FROM pg_roles WHERE rolname = '${role}'")"
    if [ "${exists}" != "1" ]; then
        echo "创建角色 ${role}"
        psql_run "CREATE ROLE ${role} LOGIN;"
    else
        echo "角色 ${role} 已存在"
    fi

    # 口令与 schema 归角色所有；GRANT／REVOKE 幂等。
    psql_run "ALTER ROLE ${role} WITH PASSWORD '${password}';"
    psql_run "CREATE SCHEMA IF NOT EXISTS ${domain} AUTHORIZATION ${role};"
    psql_run "ALTER SCHEMA ${domain} OWNER TO ${role};"
    psql_run "REVOKE ALL ON SCHEMA ${domain} FROM PUBLIC;"
    psql_run "GRANT ALL ON SCHEMA ${domain} TO ${role};"
    psql_run "GRANT CONNECT ON DATABASE ${DB_NAME} TO ${role};"
    psql_run "ALTER ROLE ${role} IN DATABASE ${DB_NAME} SET search_path = ${domain};"
    psql_run "REVOKE ALL ON SCHEMA public FROM ${role};"
done

echo "完成：$(psql_admin "SELECT string_agg(schema_name, ', ' ORDER BY schema_name) FROM information_schema.schemata WHERE schema_name IN ('identity','directory','consultation','notification','analytics','ai')")"
