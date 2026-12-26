#!/usr/bin/env bash
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
base="${MY_ARDIA_HOME:-/Users/Shared/MyArdia}"
src="$base/src" earlier="$base/earlier" work="$base/work" failed="$base/failed"
START_FREE=12 STOP_FREE=5
AWAY=600 LONGEST_WAIT=7200
export GH_REPO=IndexedInflation/ardia
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
export RUSTC_WRAPPER="$base/bin/sccache" SCCACHE_DIR="$base/kept" SCCACHE_CACHE_SIZE="${KEPT_SIZE:-1500M}" SCCACHE_IDLE_TIMEOUT=0
export CARGO_TARGET_AARCH64_APPLE_DARWIN_RUSTFLAGS="--remap-path-prefix=$HOME=/build"
export CFLAGS_aarch64_apple_darwin="-ffile-prefix-map=$HOME=/build" CXXFLAGS_aarch64_apple_darwin="-ffile-prefix-map=$HOME=/build"
export CARGO_BUILD_JOBS="${JOBS:-1}" CARGO_INCREMENTAL=0 ARDIA_ENGINE_CACHE="$base/engine" MY_ARDIA_FAILED="$failed"
export GITHUB_OUTPUT="$work/output"

quietly() { taskpolicy -b "$@"; }
say() { printf '%s %s\n' "$(date '+%F %T')" "$*"; }
free() { df -g "$base" | awk 'NR == 2 { print $4 }'; }
idle() { ioreg -c IOHIDSystem -r -d 1 | awk '/"HIDIdleTime"/ { print int($NF / 1000000000); exit }'; }
in_use() {
  local what="$1" seen since away
  if [ -e "$base/now" ]; then rm -f "$base/now"; return 1; fi
  read -r seen since 2>/dev/null < "$base/waiting"
  if [ "${seen:-}" != "$what" ]; then
    since="$(date +%s)"
    echo "$what $since" > "$base/waiting"
  fi
  away="$(idle)"
  [ "${away:-$AWAY}" -lt "$AWAY" ] && [ $(($(date +%s) - since)) -lt "$LONGEST_WAIT" ]
}
told() { sed -n "s/^$1=//p" "$GITHUB_OUTPUT" | tail -1; }

lock="$base/lock"
/usr/bin/shlock -f "$lock" -p $$ || exit 0
watcher=""
finish() {
  [ -z "$watcher" ] || kill "$watcher" 2>/dev/null
  "$RUSTC_WRAPPER" --stop-server >/dev/null 2>&1
  rm -rf "$work"
  rm -f "$lock"
}
trap finish EXIT
trap 'exit 1' TERM INT

tidy_engine() {
  ls -dt "$ARDIA_ENGINE_CACHE"/*/ 2>/dev/null | tail -n +2 | while read -r old; do rm -rf "$old"; done
}

fresh() {
  rm -rf "$work"
  mkdir -p "$work" "$failed" "$SCCACHE_DIR" "$ARDIA_ENGINE_CACHE"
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
  python3 "$here/plan.py" && rm -f source.json
}

check() {
  local test
  for test in "$here"/test_*.py; do python3 "$test" || return 1; done
  node --no-warnings --test crates/ardia-engine/tests/page_script.test.mjs packages/ardiacore/tests/ubo-*.test.mjs || return 1
  export CARGO_TARGET_DIR="$work/test" CARGO_PROFILE_DEV_DEBUG=0
  quietly cargo test -p ardia-ui --lib --no-run && cargo test -p ardia-ui --lib -- update_ whats_new
  local passed=$?
  unset CARGO_TARGET_DIR CARGO_PROFILE_DEV_DEBUG
  [ "$passed" = 0 ] || return 1
  rm -rf "$work/test"
}

build() {
  scripts/ci/metal-toolchain.sh || return 1
  CI=true CARGO_TARGET_DIR="$work/app" quietly scripts/build-gpui-macos.sh --release --arch arm64 --out "$work/built" || return 1
  rm -rf "$work/app"
  if grep -rqF -e "$HOME" -e "$(id -un)" "$work/built/Ardia.app"; then
    say "stopped: this Mac's user name is inside the app, so it isn't published"
    grep -rlF -e "$HOME" -e "$(id -un)" "$work/built/Ardia.app"
    exit 1
  fi
  ditto -c -k --keepParent "$work/built/Ardia.app" "$work/Ardia.zip" && rm -rf "$work/built"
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

deliver() {
  keep_earlier
  gh release download --pattern changes.json --output "$work/earlier.json" 2>/dev/null
  python3 "$here/notes.py" "$work/earlier.json" "$work/changes.json" || return 1
  CERTIFICATE="$(secret p12)" CERTIFICATE_PASSWORD="$(secret password)" UPDATE_KEY="$(secret ed)" \
    EARLIER="$earlier" quietly "$here/sign.sh" "$work/Ardia.zip" "$work/signed" "$work/changes.json" || return 1
  rm -f "$work/Ardia.zip"
  ditto -x -k "$work/signed/Ardia.zip" "$work/try" || return 1
  "$here/try.sh" "$work/try/Ardia.app" "$BUILD" || return 2
  rm -rf "$work/try"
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
  if [ -z "$watcher" ] && in_use "$(told mine)-$(told upstream)"; then exit 0; fi
  if [ "$(free)" -lt "$START_FREE" ]; then say "waiting: a build needs $START_FREE GB free"; exit 0; fi
  if [ -z "$watcher" ]; then
    ( while sleep 5; do [ "$(free)" -ge "$STOP_FREE" ] || { touch "$work/low"; pkill -P $$; pkill -f "$work/"; }; done ) &
    watcher=$!
  fi
  export MINE="$(told mine)" UPSTREAM="$(told upstream)"
  started=$SECONDS
  say "building $UPSTREAM with $MINE"
  python3 "$here/plan.py" join "$MINE" "$UPSTREAM" "$(told skipped)" "$(told rule)" || { remember "joining"; continue; }
  export LEFT="$(told left)" VERSION="$(. ./version.env && echo "$ARDIA_VERSION")" BUILD="$(date -u +%Y%m%d%H%M)"
  check || { remember "the check"; continue; }
  say "checked after $((SECONDS - started)) s"
  build || { remember "the build"; continue; }
  say "built after $((SECONDS - started)) s"
  "$RUSTC_WRAPPER" --show-stats | grep -E 'Cache (hits|misses) +[0-9]|Cache size'
  deliver
  case $? in
    0) say "published $VERSION ($BUILD) after $((SECONDS - started)) s"; rm -f "$failed"/*; tidy_engine; exit 0 ;;
    2) remember "starting it" ;;
    *) say "couldn't deliver it, trying again later"; exit 0 ;;
  esac
done
