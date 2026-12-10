#!/bin/bash
# Builds the ffmpeg that goes into the app: one file that only needs macOS itself.
#
#   scripts/build_ffmpeg.sh             build (fetches the sources) unless it is already built
#   scripts/build_ffmpeg.sh --offline   only succeed if it is already built
#   scripts/build_ffmpeg.sh --path      print the folder the result is (or will be) in and stop
#
# Sources, both pinned: ffmpeg from ffmpeg.org (SHA-256) and x264 from VideoLAN (git commit).
# The result is GPL-2.0-or-later (ffmpeg with --enable-gpl, x264); the app is AGPL-3.0-or-later.
# Homebrew's ffmpeg cannot be copied instead: it loads dozens of Homebrew libraries.
#
# Needs: Xcode or the Command Line Tools (clang, make, git). On Intel Macs also nasm.
#
# Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FFMPEG_VERSION="9.0.2"
FFMPEG_SHA256="8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e"
FFMPEG_FILE="ffmpeg-$FFMPEG_VERSION.tar.xz"
FFMPEG_URL="https://ffmpeg.org/releases/$FFMPEG_FILE"
X264_URL="https://code.videolan.org/videolan/x264.git"
X264_COMMIT="b35605ace3ddf7c1a5d67a2eb553f034aef41d55"      # branch stable, r3222
MIN_MACOS="14.0"

ARCH="$(uname -m)"
RESULT="$ROOT/build/ffmpeg/$FFMPEG_VERSION-$ARCH"      # ffmpeg and the licence texts
DOWNLOAD="$ROOT/build/download"
LOG="$ROOT/build/ffmpeg-build.log"                    # what configure and make printed

say() { printf '\n== %s\n' "$1"; }
die() { printf 'ERROR: %s\n' "$1" >&2; exit 1; }

OFFLINE=0
case "${1:-}" in
  --path) printf '%s\n' "$RESULT"; exit 0 ;;
  --offline) OFFLINE=1 ;;
  "") ;;
  *) die "unknown option: $1" ;;
esac

if [ -x "$RESULT/ffmpeg" ]; then
  echo "ffmpeg $FFMPEG_VERSION is already built: $RESULT/ffmpeg"
  exit 0
fi
[ "$OFFLINE" = 0 ] || die "ffmpeg is not built yet and --offline was given"
[ "$ARCH" != "x86_64" ] || command -v nasm >/dev/null || die "an Intel Mac needs nasm to build (brew install nasm)"

# The build happens in a temporary folder: the makefiles of x264 and ffmpeg fail in a path with spaces.
WORK="$(mktemp -d "${TMPDIR:-/tmp}/goggles-link-ffmpeg.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
case "$WORK" in *" "*) die "the temporary folder has a space in its path: $WORK" ;; esac
PREFIX="$WORK/prefix"
export MACOSX_DEPLOYMENT_TARGET="$MIN_MACOS"
JOBS="$(sysctl -n hw.ncpu)"
mkdir -p "$DOWNLOAD"

say "x264 ($X264_COMMIT)"
git init --quiet "$WORK/x264"
git -C "$WORK/x264" fetch --quiet --depth 1 "$X264_URL" "$X264_COMMIT"
git -C "$WORK/x264" -c advice.detachedHead=false checkout --quiet FETCH_HEAD
[ "$(git -C "$WORK/x264" rev-parse HEAD)" = "$X264_COMMIT" ] || die "the x264 source is not the pinned commit"
(cd "$WORK/x264" \
  && ./configure --prefix="$PREFIX" --enable-static --enable-pic --disable-cli --disable-opencl \
  && make -j"$JOBS" && make install) >"$LOG" 2>&1 || die "x264 did not build; see $LOG"
[ -f "$PREFIX/lib/libx264.a" ] || die "x264 was not built"

say "ffmpeg $FFMPEG_VERSION"
if [ ! -f "$DOWNLOAD/$FFMPEG_FILE" ]; then
  curl --fail --location --silent --show-error --output "$DOWNLOAD/$FFMPEG_FILE" "$FFMPEG_URL" \
    || die "could not download $FFMPEG_URL"
fi
echo "$FFMPEG_SHA256  $DOWNLOAD/$FFMPEG_FILE" | shasum -a 256 -c - >/dev/null \
  || die "$FFMPEG_FILE does not match the pinned SHA-256; not unpacking it"
tar -xJf "$DOWNLOAD/$FFMPEG_FILE" -C "$WORK"
SOURCE="$WORK/ffmpeg-$FFMPEG_VERSION"

# ffmpeg asks pkg-config where x264 is. This stand-in knows exactly one answer, the x264 built above:
# the build then needs no pkg-config on the Mac and cannot pick up an x264 from Homebrew.
cat > "$WORK/pkg-config" <<SHIM
#!/bin/sh
[ "\${1:-}" != "--version" ] || { echo "0.29.2"; exit 0; }      # configure's "is it there" question
package=""
for word in "\$@"; do case "\$word" in -*) ;; *) package="\$word" ;; esac; done
[ "\$package" = "x264" ] || exit 1
for word in "\$@"; do
  case "\$word" in
    --cflags) printf '%s\n' "-I$PREFIX/include" ;;
    --libs) printf '%s\n' "-L$PREFIX/lib -lx264 -lpthread -lm" ;;
    --modversion) sed -n 's/^Version: //p' "$PREFIX/lib/pkgconfig/x264.pc" ;;
  esac
done
SHIM
chmod +x "$WORK/pkg-config"

# --disable-autodetect: nothing from Homebrew gets linked in; what the sender needs is named.
(cd "$SOURCE" \
  && ./configure --pkg-config="$WORK/pkg-config" \
       --prefix="$PREFIX" --enable-gpl --enable-libx264 \
       --disable-autodetect --enable-videotoolbox --enable-avfoundation \
       --disable-shared --enable-static --disable-doc --disable-debug \
       --disable-ffplay --disable-ffprobe --disable-network \
       --extra-cflags="-I$PREFIX/include" --extra-ldflags="-L$PREFIX/lib" \
  && make -j"$JOBS" && make install) >>"$LOG" 2>&1 \
  || { cp "$SOURCE/ffbuild/config.log" "$LOG.configure" 2>/dev/null || true; die "ffmpeg did not build; see $LOG"; }
BUILT="$PREFIX/bin/ffmpeg"
[ -x "$BUILT" ] || die "ffmpeg was not built"

say "Check: only macOS libraries, and the parts the sender uses"
if otool -L "$BUILT" | tail -n +2 | grep -v -E '^[[:space:]]*(/usr/lib/|/System/Library/)'; then
  die "ffmpeg links a library that is not part of macOS (listed above)"
fi
for part in "encoders:libx264" "encoders:h264_videotoolbox" "devices:avfoundation" "devices:lavfi" \
            "filters:testsrc2" "filters:scale" "filters:pad" "filters:crop" "bsfs:h264_metadata"; do
  "$BUILT" -hide_banner "-${part%%:*}" 2>/dev/null | grep -q -w "${part##*:}" \
    || die "the built ffmpeg has no ${part##*:} (${part%%:*})"
done

rm -rf "$RESULT"
mkdir -p "$RESULT"
cp "$SOURCE/COPYING.GPLv2" "$RESULT/ffmpeg-COPYING.GPLv2.txt"
cp "$WORK/x264/COPYING" "$RESULT/x264-COPYING.txt"
cp "$BUILT" "$RESULT/ffmpeg"          # last: its presence means "built"

printf '\nBuilt: %s\n' "$RESULT/ffmpeg"
