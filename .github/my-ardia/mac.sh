#!/usr/bin/env bash
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
base="${MY_ARDIA_HOME:-/Users/Shared/MyArdia}"
src="$base/src" earlier="$base/earlier" failed="$base/failed"
unseen="$base/hidden.noindex"
tree="$unseen/tree" work="$unseen/work" app="$unseen/app" test="$unseen/test"
START_FREE=10 STOP_FREE=5
APP_MOST=3500 TEST_MOST=2500
export GH_REPO=IndexedInflation/ardia
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
export CARGO_TARGET_AARCH64_APPLE_DARWIN_RUSTFLAGS="--remap-path-prefix=$HOME=/build"
export CFLAGS_aarch64_apple_darwin="-ffile-prefix-map=$HOME=/build" CXXFLAGS_aarch64_apple_darwin="-ffile-prefix-map=$HOME=/build"
export CARGO_INCREMENTAL=0 ARDIA_ENGINE_CACHE="$base/engine" MY_ARDIA_FAILED="$failed"
export GITHUB_OUTPUT="$work/output"

say() { printf '%s %s\n' "$(date '+%F %T')" "$*"; }
free() { df -g "$base" | awk 'NR == 2 { print $4 }'; }
told() { sed -n "s/^$1=//p" "$GITHUB_OUTPUT" | tail -1; }

halt() {
  local child
  for child in $(pgrep -P "$1"); do halt "$child"; kill "$child" 2>/dev/null; done
}

family() { local child; for child in $(pgrep -P "$1"); do echo "$child"; family "$child"; done; }
idle() { ioreg -c IOHIDSystem -d 4 | awk '/HIDIdleTime/ { print int($NF / 1e9); exit }'; }

gently() {
  local flag process
  while :; do
    flag=-b
    [ "$(idle)" -ge 300 ] && flag=-B
    for process in $(ps -o pid=,comm= -p "$(family "$1" | paste -sd, -)" |
      awk '{ pid = $1; sub(/.*\//, ""); if ($NF ~ /^(cargo|rustc|cc|clang|ld|BinaryDelta|ditto)$/) print pid }'); do
      taskpolicy "$flag" -p "$process"
    done 2>/dev/null
    sleep 10
  done
}

lock="$base/lock"
/usr/bin/shlock -f "$lock" -p $$ || exit 0
watcher=""
finish() {
  [ -z "$watcher" ] || kill "$watcher" 2>/dev/null
  halt "$$"
  rm -rf "$work"
  rm -f "$lock"
}
trap finish EXIT
trap 'exit 1' TERM INT
gently $$ &

trim() {
  local size
  size="$(du -sm "$1" 2>/dev/null | cut -f1)"
  [ "${size:-0}" -le "$2" ] || rm -rf "$1"
}

squash() {
  rm -rf "$1.small"
  if ditto --noclone --hfsCompression "$1" "$1.small"; then rm -rf "$1" && mv "$1.small" "$1"; else rm -rf "$1.small"; fi
}

tidy_pieces() {
  rm -rf "$test/debug/build/ardia-ui" "$app/release/build/ardia-ui"
  squash "$app"
  squash "$test"
  trim "$app" "$APP_MOST"
  trim "$test" "$TEST_MOST"
}

lay_out() {
  local joined
  joined="$(git -C "$src" rev-parse HEAD)" || return 1
  if ! git -C "$tree" rev-parse -q --verify HEAD >/dev/null 2>&1; then
    rm -rf "$tree"
    git -C "$src" worktree prune
    git -C "$src" worktree add -q --detach "$tree" "$joined" || return 1
  fi
  cd "$tree" && git checkout -q --force --detach "$joined" && git clean -qfdx
}

tidy_engine() {
  ls -dt "$ARDIA_ENGINE_CACHE"/*/ 2>/dev/null | tail -n +2 | while read -r old; do rm -rf "$old"; done
}

fresh() {
  rm -rf "$work"
  mkdir -p "$work" "$failed" "$ARDIA_ENGINE_CACHE"
  : > "$GITHUB_OUTPUT"
}

prepare() {
  cd "$src" || return 1
  git cherry-pick --abort 2>/dev/null; git merge --abort 2>/dev/null
  git reset -q --hard && git clean -qfdx && git checkout -q --detach origin/my-ardia || return 1
  rm -f source.json
  if gh api "repos/$GH_REPO/releases/latest" -q .tag_name >/dev/null 2>"$work/none"; then
    gh release download --pattern source.json || return 1
  else
    grep -q 'HTTP 404' "$work/none" || return 1
  fi
  python3 "$here/plan.py" --sync && rm -f source.json
}

scripts_pass() {
  local file
  for file in "$here"/test_*.py; do python3 "$file" || return 1; done
  node --no-warnings --test crates/ardia-engine/tests/page_script.test.mjs packages/ardiacore/tests/ubo-*.test.mjs
}

interface_passes() {
  local plain="$CARGO_TARGET_AARCH64_APPLE_DARWIN_RUSTFLAGS"
  export CARGO_TARGET_DIR="$test" CARGO_PROFILE_DEV_DEBUG=0
  RUSTC_BOOTSTRAP=1 CARGO_TARGET_AARCH64_APPLE_DARWIN_RUSTFLAGS="$plain -Zunstable-options --jobs-frontend=8" \
    cargo test -p ardia-ui --features ardia-state/reorder-only --lib -- update_ whats_new reorder_only_moves pausing_over_another strip_drag:: strip_motion:: ||
    cargo test -p ardia-ui --features ardia-state/reorder-only --lib -- update_ whats_new reorder_only_moves pausing_over_another strip_drag:: strip_motion::
}

build() {
  scripts/ci/metal-toolchain.sh || return 1
  CI=true CARGO_TARGET_DIR="$app" scripts/build-gpui-macos.sh --release --arch arm64 --out "$work/built" || return 1
  if grep -rqF -e "$HOME" -e "$(id -un)" "$work/built/Ardia.app"; then
    say "stopped: this Mac's user name is inside the app, so it isn't published"
    grep -rlF -e "$HOME" -e "$(id -un)" "$work/built/Ardia.app"
    return 1
  fi
}

passes() {
  local scripts interface bad=""
  scripts_pass > "$work/scripts.txt" 2>&1 & scripts=$!
  interface_passes > "$work/interface.txt" 2>&1 & interface=$!
  wait "$scripts" || { bad=1; cat "$work/scripts.txt"; }
  wait "$interface" || { bad=1; cat "$work/interface.txt"; }
  [ -z "$bad" ] && say "checked after $((SECONDS - started)) s"
}

keep_earlier() {
  local latest
  mkdir -p "$earlier"
  rm -f "$earlier"/*.part
  latest="$(gh release view --json tagName -q .tagName 2>/dev/null)" || return 0
  latest="${latest#my-ardia-}"
  [ -s "$earlier/$latest.zip" ] && return 0
  gh release download "my-ardia-$latest" --pattern Ardia.zip --output "$earlier/$latest.part" 2>/dev/null &&
    mv "$earlier/$latest.part" "$earlier/$latest.zip"
}

secret() { security find-generic-password -s "My Ardia signing $1" -w; }

sign() {
  CERTIFICATE="$(secret p12)" CERTIFICATE_PASSWORD="$(secret password)" UPDATE_KEY="$(secret ed)" \
    TRY=1 EARLIER="$earlier" "$here/sign.sh" "$work/built/Ardia.app" "$work/signed" "$work/changes.json"
}

deliver() {
  local checks signing
  keep_earlier
  gh release download --pattern changes.json --output "$work/earlier.json" 2>/dev/null
  python3 "$here/notes.py" "$work/earlier.json" "$work/changes.json" || return 1
  passes & checks=$!
  sign & signing=$!
  wait "$checks" || { wait "$signing"; return 3; }
  wait "$signing"
  case $? in 0) ;; 22) return 2 ;; *) return 1 ;; esac
  say "signed and tried after $((SECONDS - started)) s"
  "$here/publish.sh" "$work/signed" || return 1
  mv "$work/signed/Ardia.zip" "$earlier/$BUILD.zip"
  ls -t "$earlier"/*.zip | tail -n +3 | while read -r old; do rm -f "$old"; done
}

remember() {
  if [ -e "$work/low" ]; then say "stopped: the disk was nearly full"; exit 0; fi
  if ! git ls-remote -q origin my-ardia >/dev/null 2>&1; then say "stopped: no internet"; exit 0; fi
  touch "$failed/$MINE-$UPSTREAM-$(date +%s)"
  say "$1 didn't pass, so nothing was published; trying the next way"
}

while :; do
  fresh
  prepare || { say "couldn't check for updates, trying again later"; exit 0; }
  [ "$(told build)" = true ] || exit 0
  if [ "$(free)" -lt "$START_FREE" ]; then say "waiting: a build needs $START_FREE GB free"; exit 0; fi
  if [ -z "$watcher" ]; then
    ( while sleep 5; do [ "$(free)" -ge "$STOP_FREE" ] || { touch "$work/low"; pkill -f "$unseen/"; }; done ) &
    watcher=$!
  fi
  export MINE="$(told mine)" UPSTREAM="$(told upstream)"
  started=$SECONDS
  say "building $UPSTREAM with $MINE"
  python3 "$here/plan.py" join "$MINE" "$UPSTREAM" "$(told skipped)" "$(told rule)" || { remember "joining"; continue; }
  export TREE="$(told tree)" RULE="$(told rule)"
  export LEFT="$(told left)" VERSION="$(. ./version.env && echo "$ARDIA_VERSION")" BUILD="$(date -u +%Y%m%d%H%M)"
  lay_out || { say "couldn't lay out the code, trying again later"; exit 0; }
  build || { remember "the build"; continue; }
  say "built after $((SECONDS - started)) s"
  deliver
  case $? in
    0) say "published $VERSION ($BUILD) after $((SECONDS - started)) s"; rm -f "$failed"/*; tidy_engine; tidy_pieces; exit 0 ;;
    2) remember "starting it" ;;
    3) remember "the check" ;;
    *) say "couldn't deliver it, trying again later"; exit 0 ;;
  esac
done
