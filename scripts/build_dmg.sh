#!/usr/bin/env bash
# Build Coda.app and dist/Coda-<version>.dmg (unsigned, Apple Silicon, macOS 14+).
#
#   scripts/build_dmg.sh
#
# Needs: python.org Python 3.13 (universal2), Xcode command-line tools (codesign,
# vtool, lipo), create-dmg (brew install create-dmg). Nothing is compiled from source.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PY=/Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13
VERSION="$(tr -d '[:space:]' < VERSION)"
BUILD="$ROOT/build"
VENV="$BUILD/venv"
TOOLS="$BUILD/tools"
APP="$BUILD/pyi-dist/Coda.app"
DMG="$ROOT/dist/Coda-$VERSION.dmg"
MIN_MACOS=14.0

# shellcheck disable=SC1091
source scripts/tools.lock

# Build outside the project: if the project sits in an iCloud-managed folder (Desktop or
# Documents), macOS's file provider adds Finder-info attributes to new folders, and codesign
# refuses to sign them. ~/Library/Caches is never synced. build/ in the project links there.
BUILD_REAL="${CODA_BUILD_DIR:-$HOME/Library/Caches/Coda/build}"
mkdir -p "$BUILD_REAL"
if [ "$(readlink "$ROOT/build" 2>/dev/null)" != "$BUILD_REAL" ]; then
  rm -rf "$ROOT/build"; ln -s "$BUILD_REAL" "$ROOT/build"
fi
rm -rf "$ROOT/build.nosync"     # from an earlier layout

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die()  { printf '\n\033[31mBUILD FAILED: %s\033[0m\n' "$*" >&2; exit 1; }

# --------------------------------------------------------------------------------------
step "0/9  Checking the build machine"
[ "$(uname -m)" = arm64 ] || die "build on an Apple Silicon Mac"
[ -x "$PY" ] || die "python.org Python 3.13 not found at $PY
     Download: https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg"
"$PY" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 13))' || die "$PY is not Python 3.13"
lipo -archs "$PY" | grep -q arm64 || die "$PY has no arm64 slice"
for t in codesign vtool lipo hdiutil iconutil create-dmg curl shasum unzip; do
  command -v "$t" >/dev/null || die "missing build tool: $t"
done
echo "Python: $("$PY" --version) ($PY)"
echo "Coda version: $VERSION"

# --------------------------------------------------------------------------------------
step "1/9  Fresh build environment (binary wheels only)"
rm -rf "$VENV"
"$PY" -m venv "$VENV"
VPY="$VENV/bin/python"
"$VPY" -m pip install --quiet --require-hashes --only-binary=:all: -r requirements-build-bootstrap.txt
# proxy-tools (needed by pywebview) only exists as a pure-Python source package:
# it is the single exception, built with the pinned setuptools above, no compiler involved.
"$VPY" -m pip install --quiet --require-hashes --only-binary=:all: --no-binary=proxy-tools \
  --no-build-isolation -r requirements-build.txt
"$VPY" -m pip --version

# --------------------------------------------------------------------------------------
step "2/9  Downloading and verifying the bundled tools"
rm -rf "$TOOLS"; mkdir -p "$TOOLS/dl" "$TOOLS/bin" "$TOOLS/licences"

fetch() {  # fetch <url> <sha256> <output>
  local url="$1" want="$2" out="$3" got
  curl --fail --location --silent --show-error --proto '=https' --tlsv1.2 -o "$out" "$url"
  got="$(shasum -a 256 "$out" | cut -d' ' -f1)"
  if [ "$got" != "$want" ]; then
    die "checksum mismatch for $url
     expected $want
     got      $got"
  fi
  echo "verified  $(basename "$out")  $got"
}

fetch "$FFMPEG_URL"  "$FFMPEG_SHA256"  "$TOOLS/dl/ffmpeg.zip"
fetch "$FFPROBE_URL" "$FFPROBE_SHA256" "$TOOLS/dl/ffprobe.zip"
fetch "$DENO_URL"    "$DENO_SHA256"    "$TOOLS/dl/deno.zip"
fetch "$YTDLP_URL"   "$YTDLP_SHA256"   "$TOOLS/bin/yt-dlp"
fetch "$GPL3_URL"    "$GPL3_SHA256"    "$TOOLS/licences/gpl-3.0.txt"
curl -fsSL --proto '=https' -o "$TOOLS/licences/deno-LICENSE.md" "$DENO_LICENCE_URL"
curl -fsSL --proto '=https' -o "$TOOLS/licences/yt-dlp-LICENSE"  "$YTDLP_LICENCE_URL"

unzip -oq "$TOOLS/dl/ffmpeg.zip"  -d "$TOOLS/bin"
unzip -oq "$TOOLS/dl/ffprobe.zip" -d "$TOOLS/bin"
unzip -oq "$TOOLS/dl/deno.zip"    -d "$TOOLS/bin"
chmod 755 "$TOOLS/bin/"*

for t in ffmpeg ffprobe deno yt-dlp; do
  lipo -archs "$TOOLS/bin/$t" | grep -q arm64 || die "$t has no arm64 code"
done
team() { codesign -dv "$1" 2>&1 | sed -n 's/^TeamIdentifier=//p'; }
[ "$(team "$TOOLS/bin/ffmpeg")"  = "$FFMPEG_TEAM_ID" ] || die "ffmpeg is not signed by the expected developer"
[ "$(team "$TOOLS/bin/ffprobe")" = "$FFMPEG_TEAM_ID" ] || die "ffprobe is not signed by the expected developer"
[ "$(team "$TOOLS/bin/deno")"    = "$DENO_TEAM_ID" ]   || die "deno is not signed by the expected developer"
for t in ffmpeg ffprobe deno; do
  printf 'team ID   %-8s %s  (%s)\n' "$t" "$(team "$TOOLS/bin/$t")" \
    "$(codesign -dv --verbose=2 "$TOOLS/bin/$t" 2>&1 | sed -n 's/^Authority=Developer ID Application: //p')"
done
"$TOOLS/bin/ffmpeg" -hide_banner -version | head -1
"$TOOLS/bin/deno" --version | head -1
echo "yt-dlp $("$TOOLS/bin/yt-dlp" --version)"

# --------------------------------------------------------------------------------------
step "3/9  Credits and licences"
"$VPY" scripts/gen_credits.py scripts/tools.lock "$TOOLS/bin" "$TOOLS/licences" "$BUILD/credits"

# --------------------------------------------------------------------------------------
step "4/9  App icon and .dmg background"
rm -rf "$BUILD/art"
"$VPY" scripts/make_art.py "$BUILD/art"
iconutil -c icns "$BUILD/art/Coda.iconset" -o "$BUILD/art/Coda.icns"

# --------------------------------------------------------------------------------------
step "5/9  Building Coda.app with PyInstaller"
rm -rf "$BUILD/pyi-dist" "$BUILD/pyi-work"
MACOSX_DEPLOYMENT_TARGET=$MIN_MACOS "$VPY" -m PyInstaller --noconfirm --clean --log-level WARN \
  --distpath "$BUILD/pyi-dist" --workpath "$BUILD/pyi-work" packaging/Coda.spec
[ -d "$APP" ] || die "PyInstaller did not produce $APP"

# --------------------------------------------------------------------------------------
step "6/9  Adding the tools to Coda.app/Contents/Resources/bin"
mkdir -p "$APP/Contents/Resources/bin"
cp -p "$TOOLS/bin/ffmpeg" "$TOOLS/bin/ffprobe" "$TOOLS/bin/deno" "$TOOLS/bin/yt-dlp" \
  "$APP/Contents/Resources/bin/"
ls -la "$APP/Contents/Resources/bin"

# --------------------------------------------------------------------------------------
step "7/9  Signing, inside-out (ad-hoc: still 'unsigned' as far as Gatekeeper is concerned)"
is_macho() { file -b "$1" | grep -q 'Mach-O'; }

# Extended attributes (Finder info, iCloud/provenance tags) make codesign refuse to sign.
xattr -cr "$APP"

# (a) every nested library/extension PyInstaller collected, deepest first
find "$APP/Contents" -type f ! -path "*/Resources/bin/*" ! -path "*/Contents/MacOS/Coda" -print0 |
  while IFS= read -r -d '' f; do
    if is_macho "$f"; then printf '%s\t%s\n' "$(tr -cd / <<<"$f" | wc -c)" "$f"; fi
  done | sort -rn | cut -f2- | while IFS= read -r f; do
    codesign --force --sign - --timestamp=none "$f"
  done
echo "signed nested libraries"

# (b) the four tools: yt-dlp is ad-hoc signed. ffmpeg, ffprobe and deno keep their
#     publishers' Developer ID signatures (stronger than ad-hoc); we only verify them.
codesign --force --sign - --timestamp=none "$APP/Contents/Resources/bin/yt-dlp"
for t in ffmpeg ffprobe deno; do
  codesign --verify --strict "$APP/Contents/Resources/bin/$t" || die "$t signature invalid"
done
echo "tools signed/verified"

# (c) the main executable, then the app bundle itself (no --deep)
codesign --force --sign - --timestamp=none "$APP/Contents/MacOS/Coda"
codesign --force --sign - --timestamp=none "$APP"

echo
echo "--- codesign --verify --strict --verbose=2 Coda.app"
codesign --verify --strict --verbose=2 "$APP" 2>&1
for t in ffmpeg ffprobe deno yt-dlp; do
  echo "--- codesign --verify --strict --verbose=2 Resources/bin/$t"
  codesign --verify --strict --verbose=2 "$APP/Contents/Resources/bin/$t" 2>&1
done

# --------------------------------------------------------------------------------------
step "8/9  Checking minimum macOS of every binary (must be <= $MIN_MACOS)"
too_new=0
while IFS= read -r -d '' f; do
  is_macho "$f" || continue
  minos="$(vtool -show-build "$f" 2>/dev/null | awk '/minos/ {print $2}' | sort -V | tail -1)"
  [ -n "$minos" ] || minos="$(otool -l "$f" | awk '/LC_VERSION_MIN_MACOSX/{f=1} f&&/version/{print $2; exit}')"
  if [ -n "$minos" ] && [ "$(printf '%s\n%s\n' "$minos" "$MIN_MACOS" | sort -V | tail -1)" != "$MIN_MACOS" ]; then
    echo "TOO NEW: minos $minos  ${f#"$APP"/}"; too_new=1
  fi
done < <(find "$APP" -type f -print0)
[ "$too_new" = 0 ] || die "some binaries need a newer macOS than $MIN_MACOS (listed above)"
echo "all binaries run on macOS $MIN_MACOS"
echo "highest minimums:"
find "$APP" -type f -print0 | while IFS= read -r -d '' f; do
  is_macho "$f" && printf '%s  %s\n' "$(vtool -show-build "$f" 2>/dev/null | awk '/minos/{print $2}' | sort -V | tail -1)" "${f#"$APP"/}"
done | sort -V -r | head -5 || true    # display only; head closing the pipe is fine

# --------------------------------------------------------------------------------------
step "9/9  Creating dist/Coda-$VERSION.dmg"
mkdir -p dist "$BUILD/dmg-src"
rm -rf "$BUILD/dmg-src/"* "$DMG"
cp -R "$APP" "$BUILD/dmg-src/"
create-dmg \
  --volname "Coda $VERSION" \
  --volicon "$BUILD/art/Coda.icns" \
  --background "$BUILD/art/dmg-background.png" \
  --window-pos 200 120 --window-size 660 400 \
  --icon-size 112 --text-size 13 \
  --icon "Coda.app" 165 190 --hide-extension "Coda.app" \
  --app-drop-link 495 190 \
  --no-internet-enable \
  "$DMG" "$BUILD/dmg-src/" >/dev/null
hdiutil verify "$DMG" >/dev/null && echo "dmg verified"

SHA="$(shasum -a 256 "$DMG" | cut -d' ' -f1)"
echo "$SHA  $(basename "$DMG")" > "$DMG.sha256"
echo
echo "Built:  $DMG"
echo "Size:   $(du -h "$DMG" | cut -f1)   ($(stat -f %z "$DMG") bytes)"
echo "SHA-256: $SHA"
