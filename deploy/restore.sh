#!/usr/bin/env bash
# Restore a database backup:  sudo /opt/bookshelf/deploy/restore.sh /var/lib/bookshelf/backups/bookshelf-….dump
# The current database is dumped first (pre-restore-*.dump), so a restore can itself be undone.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi
dump="${1:-}"
if [[ -z "$dump" || ! -f "$dump" ]]; then
  echo "Usage: $0 <backup.dump>" >&2
  echo "Available backups:" >&2
  ls -1t /var/lib/bookshelf/backups/*.dump 2>/dev/null | head -20 >&2 || true
  exit 1
fi

backup_dir=/var/lib/bookshelf/backups
safety="$backup_dir/pre-restore-$(date +%Y%m%d-%H%M%S).dump"
echo "Saving the current database to $safety"
runuser -u bookshelf -- pg_dump --format=custom --no-owner --file="$safety" bookshelf

echo "Stopping services"
systemctl stop bookshelf-web bookshelf-worker

echo "Restoring $dump"
runuser -u bookshelf -- pg_restore --clean --if-exists --no-owner --dbname=bookshelf "$dump"

echo "Applying migrations (in case the backup is older than the code)"
cd /opt/bookshelf
runuser -u bookshelf -- /opt/bookshelf/.venv/bin/alembic -c /opt/bookshelf/alembic.ini upgrade head

systemctl start bookshelf-web bookshelf-worker
echo "Restore complete. Cover images and photos are files in /var/lib/bookshelf and are not part of the dump."
