#!/usr/bin/env bash
# Restore into a uniquely named scratch database, never the application database.
set -Eeuo pipefail
if [[ $# -ne 1 || ! -s $1/complete ]]; then
    echo 'Usage: bash deploy/verify-backup.sh BACKUP_DIRECTORY' >&2
    exit 2
fi
backup=$1/database.sql.gz
gzip -t "$backup"
scratch="ainew_verify_$(python3 -c 'import secrets; print(secrets.token_hex(8))')"
mysql() {
    docker compose exec -T mysql sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -uroot "$@"' mysql "$@"
}
mysql -e "CREATE DATABASE \`$scratch\` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin"
trap 'mysql -e "DROP DATABASE \`$scratch\`"' EXIT
gzip -dc "$backup" | mysql "$scratch"
mysql "$scratch" -e 'SELECT version_num FROM alembic_version;
    SELECT COUNT(*) AS orders_restored FROM orders;
    SELECT COUNT(*) AS documents_restored FROM knowledge_docs;
    SELECT COUNT(*) AS entitlements_restored FROM order_editions;'
