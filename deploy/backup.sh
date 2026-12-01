#!/usr/bin/env bash
# Run with the active release's Compose environment, as documented in docs/deployment-checks.md.
set -Eeuo pipefail
umask 077
if [[ $# -ne 1 || -e $1 ]]; then
    echo 'Usage: bash deploy/backup.sh NEW_BACKUP_DIRECTORY' >&2
    exit 2
fi
mkdir -- "$1"
backup=$1
trap 'rm -f -- "$backup/database.sql.gz.partial" "$backup/retrieval_settings.json.partial"' EXIT

docker compose exec -T mysql sh -ec '
    export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"
    exec mysqldump -uroot --single-transaction --quick --no-tablespaces --set-gtid-purged=OFF "$MYSQL_DATABASE"
' | gzip > "$backup/database.sql.gz.partial"
gzip -t "$backup/database.sql.gz.partial"
mv -- "$backup/database.sql.gz.partial" "$backup/database.sql.gz"

docker compose exec -T backend sh -ec '
    if test -f /data/retrieval_settings.json; then
        cat /data/retrieval_settings.json
    fi
' > "$backup/retrieval_settings.json.partial"
if [[ -s $backup/retrieval_settings.json.partial ]]; then
    mv -- "$backup/retrieval_settings.json.partial" "$backup/retrieval_settings.json"
fi
printf '%s\n' 'Backup complete' > "$backup/complete"
