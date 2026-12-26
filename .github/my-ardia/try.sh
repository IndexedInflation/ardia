#!/usr/bin/env bash
set -euo pipefail
app="$1" build="$2"
cli="$app/Contents/MacOS/ardia"
data="$(mktemp -d /tmp/ardia-try.XXXX)"
export ARDIA_DATA_DIR="$data" ARDIA_BACKGROUND=1
call() { "$cli" call "$@"; }
finish() { call quit >/dev/null 2>&1 || true; sleep 2; rm -rf "$data"; }
trap finish EXIT
codesign --verify --deep --strict "$app"
[ "$(plutil -extract CFBundleVersion raw "$app/Contents/Info.plist")" = "$build" ]
[ -d "$app/Contents/Resources/Extensions/ublock" ]
open -g -n --env ARDIA_BACKGROUND=1 --env "ARDIA_DATA_DIR=$data" "$app"
for _ in $(seq 90); do call status --json >/dev/null 2>&1 && break; sleep 1; done
call status --json
sleep 15
call features.status --json > "$data/features.json"
python3 - "$data/features.json" <<'PY'
import json, sys
def find(node):
    if isinstance(node, dict):
        if "buildConfigured" in node:
            return node
        node = list(node.values())
    if isinstance(node, list):
        return next((hit for item in node if (hit := find(item))), None)
updates = find(json.load(open(sys.argv[1])))
print(updates)
if not updates or not updates["buildConfigured"] or not updates["backendAvailable"]:
    sys.exit("this build couldn't fetch the next update, so it isn't published")
PY
echo "it starts and can update itself"
