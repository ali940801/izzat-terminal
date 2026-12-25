#!/usr/bin/env sh
# Build izzat-update.zip from the committed files plus the built interface. Usage: sh scripts/make_update.sh OUT_DIR
set -e
cd "$(dirname "$0")/.."
OUT=$(cd "$1" && pwd); T=$(mktemp -d)
(cd frontend && npm run build >/dev/null)
mkdir -p "$T/izzat-update/new"
git archive HEAD | tar -x -C "$T/izzat-update/new"
rm -rf "$T/izzat-update/new/data"      # never ship a data folder: the user has their own
cp -R frontend/dist "$T/izzat-update/new/frontend/dist"
cp scripts/update.sh "$T/izzat-update/update.sh"
rm -f "$OUT/izzat-update.zip"
(cd "$T" && zip -qr "$OUT/izzat-update.zip" izzat-update)
rm -rf "$T"; ls -l "$OUT/izzat-update.zip"
