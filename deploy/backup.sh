#!/usr/bin/env bash
# Back up the SQLite database safely (works while the app is running).
#
# Docker deployment:
#   ./deploy/backup.sh docker ./backups
# systemd deployment:
#   ./deploy/backup.sh /var/lib/recruitment-skills-analysis/recruitment.db ./backups
#
# Schedule it nightly, e.g. in crontab:
#   15 2 * * * cd /opt/recruitment-skills-analysis && ./deploy/backup.sh docker ./backups
set -euo pipefail

SOURCE="${1:?Usage: backup.sh <docker|path-to-recruitment.db> [backup-directory]}"
BACKUP_DIR="${2:-./backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP_DIR"
DEST="$BACKUP_DIR/recruitment-$STAMP.db"

if [ "$SOURCE" = "docker" ]; then
  # Copy out of the named volume via a throwaway container, using SQLite's
  # online backup through Python so the copy is consistent.
  docker compose exec -T app python3 - <<'PY' > "$DEST"
import sqlite3, sys
src = sqlite3.connect("/data/recruitment.db")
dst = sqlite3.connect("/tmp/backup.db")
src.backup(dst)
dst.close(); src.close()
with open("/tmp/backup.db", "rb") as fh:
    sys.stdout.buffer.write(fh.read())
PY
else
  python3 - "$SOURCE" "$DEST" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1])
dst = sqlite3.connect(sys.argv[2])
src.backup(dst)
dst.close(); src.close()
PY
fi

# Keep the 14 most recent backups.
ls -1t "$BACKUP_DIR"/recruitment-*.db 2>/dev/null | tail -n +15 | xargs -r rm --
echo "Backup written to $DEST"
