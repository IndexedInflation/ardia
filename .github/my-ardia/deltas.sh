#!/usr/bin/env bash
set -uo pipefail
app="$1" out="$2" tools="$3" earlier="$4" size="$5"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
for zip in "$earlier"/*.zip; do
  build="$(basename "$zip" .zip)"
  [[ "$build" =~ ^[0-9]+$ ]] || continue
  ln "$zip" "$work/$build.zip" 2>/dev/null || cp -c "$zip" "$work/$build.zip" || continue
  SPARKLE_BIN="$tools" "$PWD/scripts/release/sparkle-delta.sh" "$work" "$app" "$size" "$build" &
done
wait
for result in "$work"/*.result; do
  [ -f "$result" ] || continue
  read -r state name bytes < "$result"
  if [ "$state" = built ] && [ "$bytes" -lt $((size / 2)) ]; then
    mv "$work/$name" "$out/$(basename "$result" .result).delta"
  else
    echo "no small update from $(basename "$result" .result): $(cat "$result")"
  fi
done
exit 0
