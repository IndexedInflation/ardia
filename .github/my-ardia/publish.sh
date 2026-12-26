#!/usr/bin/env bash
set -euo pipefail
signed="$1"
tag="my-ardia-$BUILD"
first=("$signed"/*) whole=""
if compgen -G "$signed/*.delta" >/dev/null; then
  whole="$signed/Ardia.zip" first=()
  for file in "$signed"/*; do [ "$file" = "$whole" ] || first+=("$file"); done
fi
gh release create "$tag" --draft --target "$MINE" --title "My Ardia $VERSION" \
  --notes "Personal build of [Ardia](https://github.com/ardia-browser/ardia) at $UPSTREAM merged with $MINE. Not an official release. Left out: $LEFT" \
  "${first[@]}"
gh release edit "$tag" --draft=false --latest
echo "$(date '+%F %T') out: Ardia can download $VERSION ($BUILD) now"
if [ -n "$whole" ]; then
  for try in 1 2 3 4 5; do
    gh release upload "$tag" "$whole" --clobber && break
    [ "$try" = 5 ] && echo "the whole app didn't upload; the small update still works"
    sleep $((try * 10))
  done
fi
gh release list --limit 100 --json tagName,createdAt --jq '[.[]|select(.tagName|startswith("my-ardia-"))]|sort_by(.createdAt)|reverse|.[3:][].tagName' |
  while read -r old; do gh release delete "$old" --yes --cleanup-tag; done
