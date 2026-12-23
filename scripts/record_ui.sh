#!/bin/sh
# Record the demo frames: installs the zip into a throw-away profile and opens Blender behind other windows.
set -e
cd "$(dirname "$0")/.."
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
out="$1"; mkdir -p "$out"
profile=$(mktemp -d); trap 'rm -r "$profile"' EXIT
export BLENDER_USER_RESOURCES="$profile"
"$BLENDER" -c extension build --source-dir primitive_recipe --output-dir dist >/dev/null
"$BLENDER" -c extension install-file -r user_default -e dist/primitive_recipe-1.0.0.zip
nice -n 5 "$BLENDER" --no-window-focus --window-geometry 0 0 1920 1080 -P scripts/record_ui.py -- "$out" >"$out/log.txt" 2>&1
test -f "$out/done"
echo "--- command line, for the last scene of the video ---"
"$BLENDER" -c primitive_recipe check examples/exports/AST_0001_bracket_v01.glb | grep -E "PASS|FAIL|^AST" >"$out/cli_check.txt"
"$BLENDER" -c primitive_recipe replay examples/exports/AST_0001_bracket_v01_log.json | grep replayed >"$out/cli_replay.txt"
cat "$out"/cli_*.txt
