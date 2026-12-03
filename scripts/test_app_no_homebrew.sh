#!/usr/bin/env bash
# "No Homebrew" test for the built app: everything must come from inside Coda.app.
#
#   scripts/test_app_no_homebrew.sh [path/to/Coda.app]
#
# Runs the app's own executable with an almost empty environment
# (PATH=/usr/bin:/bin, no /opt/homebrew), then checks:
#   1. the startup tool check finds all four tools INSIDE the bundle
#   2. a local-file cut + save works in all three editions (bundled ffmpeg)
#   3. the window starts and stays up
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="${1:-$ROOT/build/pyi-dist/Coda.app}"
EXE="$APP/Contents/MacOS/Coda"
BIN="$APP/Contents/Resources/bin"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"; [ -n "${GUI_PID:-}" ] && kill "$GUI_PID" 2>/dev/null || true' EXIT

# minimal environment: no Homebrew, no venv, a scratch HOME so nothing touches yours
mkdir -p "$WORK/home"
run() { env -i HOME="$WORK/home" PATH=/usr/bin:/bin TMPDIR="$WORK/" LANG=en_US.UTF-8 "$@"; }

pass() { printf '  \033[32mPASS\033[0m %s\n' "$*"; }
fail() { printf '  \033[31mFAIL\033[0m %s\n' "$*"; exit 1; }

echo "App: $APP"
echo "Environment: PATH=/usr/bin:/bin  HOME=$WORK/home"
run /bin/sh -c 'command -v ffmpeg yt-dlp deno brew' && fail "Homebrew tools are visible" || pass "no Homebrew tools on PATH"

echo; echo "1. Startup tool check"
run "$EXE" --check-tools > "$WORK/tools.json" || { cat "$WORK/tools.json"; fail "tool check"; }
cat "$WORK/tools.json"
/usr/bin/python3 - "$WORK/tools.json" "$BIN" <<'EOF' || fail "a tool did not come from the bundle"
import json, sys, os
data, bundle = json.load(open(sys.argv[1])), os.path.realpath(sys.argv[2])
assert data["ok"] and data["frozen"], data
for name, t in data["tools"].items():
    assert t["source"] == "bundled", (name, t)
    assert os.path.dirname(os.path.realpath(t["path"])) == bundle, (name, t["path"])
EOF
pass "all four tools found inside Coda.app, versions reported"

echo; echo "2. Local-file cut + save (bundled ffmpeg)"
"$BIN/ffmpeg" -loglevel error -y \
  -f lavfi -i "sine=f=440:d=60,volume=0.05" -f lavfi -i "sine=f=440:d=30,volume=0.9" \
  -f lavfi -i "sine=f=440:d=60,volume=0.05" -filter_complex "[0][1][2]concat=n=3:v=0:a=1" \
  "$WORK/Test Song.mp3"
for mode in ringtone alarm text; do
  run "$EXE" "$WORK/Test Song.mp3" --mode "$mode" --auto --yes --out-dir "$WORK/out" > "$WORK/$mode.log" 2>&1 \
    || { cat "$WORK/$mode.log"; fail "$mode cut"; }
done
for f in "Test Song (ringtone).m4a:29" "Test Song (alarm).m4a:29" "Test Song (text tone).m4a:5"; do
  name="${f%:*}"; want="${f##*:}"
  [ -f "$WORK/out/$name" ] || fail "missing $name"
  got="$("$BIN/ffprobe" -v error -show_entries format=duration -of csv=p=0 "$WORK/out/$name")"
  /usr/bin/python3 -c "import sys; sys.exit(abs(float('$got') - $want) > 0.1)" || fail "$name is $got s"
  pass "$name  ($got s)"
done
grep -h "Loudest passage" "$WORK/ringtone.log" | sed 's/^/  /'

echo; echo "3. Window starts"
run "$EXE" > "$WORK/gui.log" 2>&1 &
GUI_PID=$!
sleep 8
if kill -0 "$GUI_PID" 2>/dev/null; then
  pass "window process running after 8 s"
  kill "$GUI_PID"; wait "$GUI_PID" 2>/dev/null || true; GUI_PID=
else
  cat "$WORK/gui.log"; fail "window process exited"
fi
[ -s "$WORK/gui.log" ] && { echo "  window output:"; sed 's/^/    /' "$WORK/gui.log"; }

echo; echo "4. Nothing written into the app bundle"
[ -z "$(find "$APP" -newer "$EXE" -type f ! -name '*.pyc' | head -1)" ] && pass "bundle unchanged" \
  || { find "$APP" -newer "$EXE" -type f | head; fail "files changed inside Coda.app"; }

echo; echo "All checks passed."
