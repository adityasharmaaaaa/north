#!/usr/bin/env bash
# Nightly logical backup with rotation. Restore instructions: docs/operations.md.
#
#   DATABASE_URL=postgresql://localhost:5432/command_center scripts/backup.sh
#   BACKUP_DIR=/srv/backups KEEP_DAYS=30 scripts/backup.sh
#
# Cron (02:30 every night):
#   30 2 * * * cd /path/to/command-center && DATABASE_URL=... scripts/backup.sh >> backups/backup.log 2>&1
set -euo pipefail

url="${DATABASE_URL:-postgresql://localhost:5432/command_center}"
url="${url/postgresql+asyncpg:/postgresql:}"   # accept the app's SQLAlchemy URL too
dir="${BACKUP_DIR:-$(dirname "$0")/../backups}"
keep="${KEEP_DAYS:-14}"
mkdir -p "$dir"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
file="$dir/command_center-$stamp.dump"
# Custom format: compressed, and pg_restore can restore selectively.
pg_dump --format=custom --no-owner --no-privileges --file="$file.partial" "$url"
mv "$file.partial" "$file"
pg_restore --list "$file" > /dev/null   # sanity check: the archive is readable
echo "$(date -u +%FT%TZ) wrote $file ($(du -h "$file" | cut -f1))"

# Uploaded documents live on disk (DATA_DIR, default backend/data), not in Postgres.
data="${DATA_DIR:-$(dirname "$0")/../backend/data}"
if [ -d "$data" ]; then
  tar -czf "$dir/command_center-files-$stamp.tar.gz.partial" -C "$data" .
  mv "$dir/command_center-files-$stamp.tar.gz.partial" "$dir/command_center-files-$stamp.tar.gz"
  echo "$(date -u +%FT%TZ) wrote $dir/command_center-files-$stamp.tar.gz"
fi

find "$dir" \( -name 'command_center-*.dump' -o -name 'command_center-files-*.tar.gz' \) -type f -mtime +"$keep" -print -delete
