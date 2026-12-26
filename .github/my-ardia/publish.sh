#!/usr/bin/env bash
set -euo pipefail
signed="$1"
tag="my-ardia-$BUILD"
gh release create "$tag" --draft --target "$MINE" --title "My Ardia $VERSION" \
  --notes "Personal build of [Ardia](https://github.com/ardia-browser/ardia) at $UPSTREAM merged with $MINE. Not an official release. Left out: $LEFT" \
  "$signed"/*
gh release edit "$tag" --draft=false --latest
gh release list --limit 100 --json tagName,createdAt --jq '[.[]|select(.tagName|startswith("my-ardia-"))]|sort_by(.createdAt)|reverse|.[3:][].tagName' |
  while read -r old; do gh release delete "$old" --yes --cleanup-tag; done
