#!/usr/bin/env bash
set -euo pipefail
app="$1" version="$2" build="$3" public_key="$4" identity="$5" entitlements="$6"
sparkle_version=2.9.6
sparkle_sha=52bf9e88cdd972fc0c81501377a880e90d47031bd8ca5462488f843e2609e192
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
curl -fsSL --retry 5 --retry-all-errors -o "$work/sparkle.tar.xz" \
  "https://github.com/sparkle-project/Sparkle/releases/download/$sparkle_version/Sparkle-$sparkle_version.tar.xz"
echo "$sparkle_sha  $work/sparkle.tar.xz" | shasum -a 256 -c -
mkdir "$work/sparkle"
tar -xJf "$work/sparkle.tar.xz" -C "$work/sparkle"
rm -rf "$app/Contents/Frameworks/Sparkle.framework"
ditto "$work/sparkle/Sparkle.framework" "$app/Contents/Frameworks/Sparkle.framework"
cp "$work/sparkle/bin/sign_update" "${SIGN_UPDATE_OUT:-$work/sign_update}"
cp "$work/sparkle/bin/BinaryDelta" "$(dirname "${SIGN_UPDATE_OUT:-$work/sign_update}")/BinaryDelta"

plist="$app/Contents/Info.plist"
put() { plutil -replace "$1" "-$2" "$3" "$plist"; }
put CFBundleShortVersionString string "$version"
put CFBundleVersion string "$build"
put SUFeedURL string "https://github.com/IndexedInflation/ardia/releases/latest/download/appcast.xml"
put SUPublicEDKey string "$public_key"
put SUEnableAutomaticChecks bool YES
put SUAutomaticallyUpdate bool YES
put SUScheduledCheckInterval integer 3600
put ACUpdateChannel string nightly

codesign --force --deep --timestamp=none --sign "$identity" "$app"
codesign --force --timestamp=none --sign "$identity" --entitlements "$entitlements" "$app"
codesign --verify --deep --strict "$app"
