#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
zip="$1" out="$2" changes="$3"
work="$(mktemp -d)"
keychain="$work/sign.keychain-db"
trap 'security delete-keychain "$keychain" 2>/dev/null || true; rm -rf "$work"' EXIT
umask 077
password="$(uuidgen)"
printf %s "$CERTIFICATE" | base64 -D > "$work/certificate.p12"
printf %s "$UPDATE_KEY" > "$work/update.key"
security create-keychain -p "$password" "$keychain"
security set-keychain-settings "$keychain"
security unlock-keychain -p "$password" "$keychain"
security import "$work/certificate.p12" -k "$keychain" -P "$CERTIFICATE_PASSWORD" -T /usr/bin/codesign
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain" >/dev/null
kept="$(security list-keychains -d user | tr -d '"')"
security list-keychains -d user -s "$keychain" $kept
identity="$(security find-identity "$keychain" | awk '/^ *1\)/ { print $2; exit }')"
[ -n "$identity" ]
umask 022
ditto -x -k "$zip" "$work/app"
app="$work/app/Ardia.app"
[ -s "$changes" ] || echo '{"tag":null,"builds":[]}' > "$changes"
cp "$changes" "$app/Contents/Resources/ArdiaChanges.json"
chmod 644 "$app/Contents/Resources/ArdiaChanges.json"
SIGN_UPDATE_OUT="$work/sign_update" "$here/finish.sh" "$app" "$VERSION" "$BUILD" "$(cat "$here/update-key.pub")" \
  "$identity" "$here/../../crates/ardia-app/resources/Ardia.entitlements"
security list-keychains -d user -s $kept
mkdir -p "$out"
ditto -c -k --keepParent "$app" "$out/Ardia.zip"
signed="$("$work/sign_update" --ed-key-file "$work/update.key" "$out/Ardia.zip")"
signature="$(sed -E 's/.*edSignature="([^"]+)".*/\1/' <<<"$signed")"
"$work/sign_update" --verify --ed-key-file "$work/update.key" "$out/Ardia.zip" "$signature"
if [ -d "${EARLIER:-}" ]; then
  env -u CERTIFICATE -u CERTIFICATE_PASSWORD -u UPDATE_KEY \
    "$here/deltas.sh" "$app" "$out" "$work" "$EARLIER" "$(stat -f %z "$out/Ardia.zip")"
fi
: > "$work/deltas"
for delta in "$out"/*.delta; do
  [ -f "$delta" ] || continue
  printf '%s %s\n' "$(basename "$delta" .delta)" "$("$work/sign_update" --ed-key-file "$work/update.key" "$delta")" >> "$work/deltas"
done
python3 "$here/appcast.py" "$VERSION" "$BUILD" \
  "https://github.com/IndexedInflation/ardia/releases/download/my-ardia-$BUILD/Ardia.zip" "$changes" "$work/deltas" <<<"$signed" > "$out/appcast.xml"
printf '{"mine":"%s","upstream":"%s","version":"%s","build":"%s","at":%s}\n' "$MINE" "$UPSTREAM" "$VERSION" "$BUILD" "$(date +%s)" > "$out/source.json"
cp "$changes" "$out/changes.json"
