#!/usr/bin/env sh
# Put this version over an existing IZZAT TERMINAL folder, keep everything the user saved, and start it.
# Lives at the top of the izzat-update folder: sh izzat-update/update.sh [path to izzat-terminal]
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
DEST=${1:-$HERE/../izzat-terminal}
[ -f "$DEST/start.sh" ] && [ -d "$DEST/backend/izzat" ] || { echo "Could not find the izzat-terminal folder next to izzat-update. Nothing was changed."; exit 1; }
DEST=$(cd "$DEST" && pwd)
if command -v curl >/dev/null && curl -s -m 2 "http://127.0.0.1:${IZZAT_PORT:-8400}/api/health" >/dev/null 2>&1; then
  echo "The terminal is still running. Press Control+C in its window first, then run this again. Nothing was changed."; exit 1
fi
[ ! -e "$HERE/new/data" ] && [ ! -e "$HERE/new/.env" ] || { echo "This update package is damaged. Nothing was changed."; exit 1; }
rm -rf "$DEST/frontend/dist"
cp -R "$HERE/new/." "$DEST/"
chmod +x "$DEST/start.sh"
echo "Updated. Your notes, portfolios, keys and settings were kept."
exec "$DEST/start.sh"
