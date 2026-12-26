#!/usr/bin/env bash
set -euo pipefail
app="$1" build="$2"
codesign --verify --deep --strict "$app"
[ "$(plutil -extract CFBundleVersion raw "$app/Contents/Info.plist")" = "$build" ]
[ -s "$app/Contents/Resources/ArdiaChanges.json" ]
ARDIA_ARCH=arm64 scripts/release/launch-check.sh "$app"
echo "it passes Ardia's own release check and can update itself"
