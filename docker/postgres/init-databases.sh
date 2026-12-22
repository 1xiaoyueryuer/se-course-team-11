#!/bin/sh
# Create the three per-service databases on first start. Safe to run repeatedly:
# an existing volume keeps pgdata, so init scripts inside the postgres image
# (docker-entrypoint-initdb.d) will not run again.
set -eu

for name in se_course_identity se_course_consultation se_course_knowledge; do
    exists="$(psql -h db -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '${name}'")"
    if [ "${exists}" != "1" ]; then
        echo "creating database ${name}"
        psql -h db -U postgres -c "CREATE DATABASE \"${name}\""
    else
        echo "database ${name} already exists"
    fi
done
