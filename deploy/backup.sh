#!/usr/bin/env bash
# Dump the database to /var/lib/bookshelf/backups and keep the last RETENTION_DAYS days.
# Runs as the "bookshelf" user (peer authentication) from bookshelf-backup.timer.
set -euo pipefail

BACKUP_DIR="${BOOKSHELF_BACKUP_DIR:-/var/lib/bookshelf/backups}"
RETENTION_DAYS="${BOOKSHELF_BACKUP_RETENTION_DAYS:-14}"
DB="${BOOKSHELF_DB_NAME:-bookshelf}"

mkdir -p "$BACKUP_DIR"
file="$BACKUP_DIR/bookshelf-$(date +%Y%m%d-%H%M%S).dump"
pg_dump --format=custom --no-owner --file="$file.tmp" "$DB"
mv "$file.tmp" "$file"
find "$BACKUP_DIR" -name 'bookshelf-*.dump' -type f -mtime +"$RETENTION_DAYS" -delete
echo "backup written: $file"
