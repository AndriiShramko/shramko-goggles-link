#!/bin/bash
# Sign, notarize and package "Shramko Goggles Link.app" into a DMG that opens on any Mac with a plain
# double-click (no "unidentified developer" warning, also offline).
#
# Needs, once:
#   1. a "Developer ID Application" certificate in your keychain (Apple Developer account);
#   2. an app-specific password for your Apple ID (account.apple.com > Sign-In and Security).
# The script asks for the Apple ID / password / Team ID the first time and stores them in the
# keychain under the profile name below; nothing is written to disk.
#
# Run:  bash notarize_and_dmg.command ["/path/to/Shramko Goggles Link.app"]
# Out:  ShramkoGogglesLink-<version>.dmg next to the app.
#
# Optional environment: SIGN_ID="Developer ID Application: Name (TEAMID)"  NOTARY_PROFILE=sgl-notary
#
# AGPL-3.0-or-later.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PROFILE="${NOTARY_PROFILE:-sgl-notary}"
VERSION="${SGL_VERSION:-1.3.0}"
NAME="Shramko Goggles Link"

fail() { echo; echo "Stopped: $1"; exit 1; }
step() { echo; echo "== $1"; }

# --- the app --------------------------------------------------------------------------------------
APP="${1:-}"
if [ -z "$APP" ]; then
  for c in "$HERE/dist/$NAME.app" \
           "$HOME/Downloads/Shramko-Goggles-Link-macOS-1.3/packaging/macos/dist/$NAME.app" \
           "$HOME/Downloads/Shramko-Goggles-Link-macOS/packaging/macos/dist/$NAME.app"; do
    [ -d "$c" ] && { APP="$c"; break; }
  done
fi
[ -n "$APP" ] && [ -d "$APP" ] || fail "app not found. Build it first (build_offline_app.command) or pass its path."
APP="$(cd "$(dirname "$APP")" && pwd)/$(basename "$APP")"
OUT="$(dirname "$APP")"
DMG="$OUT/ShramkoGogglesLink-$VERSION.dmg"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
echo "App: $APP"

# --- tools ----------------------------------------------------------------------------------------
xcrun -f notarytool >/dev/null 2>&1 || fail "notarytool not found. Install Apple's tools: xcode-select --install"
xcrun -f stapler >/dev/null 2>&1 || fail "stapler not found. Install Apple's tools: xcode-select --install"

# --- signing identity -----------------------------------------------------------------------------
ID="${SIGN_ID:-}"
if [ -z "$ID" ]; then
  ID="$(security find-identity -v -p codesigning 2>/dev/null | grep 'Developer ID Application' | head -1 | sed -E 's/.*"(.*)".*/\1/' || true)"
fi
if [ -z "$ID" ]; then
  echo
  echo "No \"Developer ID Application\" certificate in your keychain yet. Create it once:"
  echo "  - with Xcode:   Xcode > Settings > Accounts > (your team) > Manage Certificates > + >"
  echo "                  Developer ID Application"
  echo "  - without it:   Keychain Access > Certificate Assistant > Request a Certificate From a"
  echo "                  Certificate Authority (save to disk), then developer.apple.com/account >"
  echo "                  Certificates > + > Developer ID Application, upload the request, download"
  echo "                  the .cer and double-click it."
  echo "  (Only the Account Holder of the team can create this certificate.)"
  fail "no Developer ID Application certificate"
fi
echo "Signing as: $ID"

# --- notary credentials ---------------------------------------------------------------------------
if ! xcrun notarytool history --keychain-profile "$PROFILE" >/dev/null 2>&1; then
  echo
  echo "First time: Apple's notary service needs your credentials (stored in your keychain as \"$PROFILE\")."
  echo "  Apple ID          the e-mail of your developer account"
  echo "  Password          an APP-SPECIFIC password, not your normal one: create it at"
  echo "                    account.apple.com > Sign-In and Security > App-Specific Passwords"
  echo "  Team ID           10 characters, at developer.apple.com/account > Membership details"
  echo
  xcrun notarytool store-credentials "$PROFILE" || fail "credentials were not stored"
fi

# --- entitlements: what a Python + PyObjC app needs under the hardened runtime --------------------
ENT="$WORK/entitlements.plist"
cat > "$ENT" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>com.apple.security.cs.allow-jit</key><true/>
  <key>com.apple.security.cs.allow-unsigned-executable-memory</key><true/>
  <key>com.apple.security.cs.disable-library-validation</key><true/>
</dict>
</plist>
PLIST

# --- 1. sign everything inside, deepest first, then the app ---------------------------------------
step "1/6  Signing (hardened runtime, secure timestamp)"
xattr -cr "$APP" 2>/dev/null || true
LIST="$WORK/machos.txt"
: > "$LIST"
find "$APP" -type f -print0 | while IFS= read -r -d '' f; do
  if file -b "$f" 2>/dev/null | grep -q 'Mach-O'; then
    printf '%s\t%s\n' "$(printf '%s' "$f" | tr -cd '/' | wc -c | tr -d ' ')" "$f" >> "$LIST"
  fi
done
COUNT="$(wc -l < "$LIST" | tr -d ' ')"
echo "  $COUNT binaries"
sort -rn "$LIST" | cut -f2- | while IFS= read -r f; do
  codesign --force --timestamp --options runtime --entitlements "$ENT" --sign "$ID" "$f" >/dev/null 2>"$WORK/cs.err" \
    || { cat "$WORK/cs.err"; fail "could not sign $f"; }
done
find "$APP" -type d -name '*.framework' -print0 | while IFS= read -r -d '' fw; do
  codesign --force --timestamp --options runtime --sign "$ID" "$fw" >/dev/null 2>&1 || true
done
codesign --force --timestamp --options runtime --entitlements "$ENT" --sign "$ID" "$APP" \
  || fail "could not sign the app"
codesign --verify --deep --strict "$APP" || fail "the signature does not verify"
echo "  signed and verified"

notarize() {   # notarize <file>; prints Apple's log when it is rejected
  local file="$1" log="$WORK/notary.txt"
  xcrun notarytool submit "$file" --keychain-profile "$PROFILE" --wait 2>&1 | tee "$log"
  if ! grep -q 'status: Accepted' "$log"; then
    local id
    id="$(grep -m1 ' id:' "$log" | awk '{print $2}')"
    if [ -n "$id" ]; then
      echo; echo "Apple's reasons:"
      xcrun notarytool log "$id" --keychain-profile "$PROFILE" || true
    fi
    fail "Apple did not accept $(basename "$file") - send the lines above"
  fi
}

# --- 2. notarize + staple the app (so it also opens offline once copied out of the DMG) -----------
step "2/6  Notarizing the app (usually 1-5 minutes)"
ditto -c -k --keepParent "$APP" "$WORK/app.zip"
notarize "$WORK/app.zip"
step "3/6  Stapling the app"
xcrun stapler staple "$APP" || fail "could not staple the app"

# --- 3. the DMG -----------------------------------------------------------------------------------
step "4/6  Building the DMG"
STAGE="$WORK/dmg"
mkdir -p "$STAGE"
ditto "$APP" "$STAGE/$NAME.app"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -volname "$NAME" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null || fail "hdiutil failed"
codesign --force --timestamp --sign "$ID" "$DMG" || fail "could not sign the DMG"

step "5/6  Notarizing the DMG"
notarize "$DMG"
xcrun stapler staple "$DMG" || fail "could not staple the DMG"

# --- 4. check it the way a stranger's Mac will ----------------------------------------------------
step "6/6  Gatekeeper check"
spctl --assess --type execute --verbose=2 "$APP" 2>&1 || true
spctl --assess --type open --context context:primary-signature --verbose=2 "$DMG" 2>&1 || true

echo
echo "Done. Ready to distribute:"
echo "  $DMG"
shasum -a 256 "$DMG" 2>/dev/null | awk '{print "  SHA-256 " $1}'
echo
echo "Anyone can now download it, open it, drag the app to Applications and run it with a normal"
echo "double-click. (\"accepted, source=Notarized Developer ID\" above is what you want to see.)"
