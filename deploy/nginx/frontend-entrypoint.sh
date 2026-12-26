#!/bin/sh
set -eu

case "${APP_NAME:-}" in
  auth-web|student-web|unit-web|admin-web) ;;
  *)
    echo "APP_NAME 必须是 auth-web、student-web、unit-web 或 admin-web 之一" >&2
    exit 1
    ;;
esac

sed "s|__APP_NAME__|${APP_NAME}|g" /etc/nginx/frontend.conf.template > /etc/nginx/conf.d/default.conf
exec nginx -g 'daemon off;'
