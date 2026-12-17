#!/bin/sh
# Starts as root only long enough to make the /data volume writable, then runs the app as
# PUID:PGID (Unraid's nobody:users, 99:100, by default). Unraid creates appdata folders as
# root, so without this the first database migration fails with "permission denied".
set -e

PUID="${PUID:-99}"
PGID="${PGID:-100}"
DATA_DIR="${DATA_DIR:-/data}"

if [ "$(id -u)" = "0" ]; then
  mkdir -p "$DATA_DIR"
  if [ "$(stat -c %u:%g "$DATA_DIR")" != "$PUID:$PGID" ]; then
    echo "entrypoint: giving $DATA_DIR to $PUID:$PGID"
    chown -R "$PUID:$PGID" "$DATA_DIR"
  fi
  exec python -c 'import os, sys
os.setgroups([])
os.setgid(int(sys.argv[1]))
os.setuid(int(sys.argv[2]))
os.execvp(sys.argv[3], sys.argv[3:])' "$PGID" "$PUID" "$@"
fi

# Already started as a non-root user (e.g. docker run --user): just run.
exec "$@"
