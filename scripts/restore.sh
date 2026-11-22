#!/usr/bin/env bash
# Restore a backup into an EMPTY database (refuses otherwise). See docs/operations.md.
#
#   scripts/restore.sh backups/command_center-20261120T023000Z.dump postgresql://localhost:5432/command_center_restore
set -euo pipefail

file="${1:?usage: restore.sh <dump-file> <database-url>}"
url="${2:?usage: restore.sh <dump-file> <database-url>}"
url="${url/postgresql+asyncpg:/postgresql:}"

tables="$(psql "$url" -Atc "select count(*) from information_schema.tables where table_schema = 'public'")"
if [ "$tables" != "0" ]; then
  echo "refusing to restore: target database is not empty ($tables tables)" >&2
  exit 1
fi
pg_restore --no-owner --no-privileges --exit-on-error --dbname="$url" "$file"
echo "restored $file; alembic revision: $(psql "$url" -Atc 'select version_num from alembic_version')"
