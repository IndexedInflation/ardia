#!/usr/bin/env bash
set -euo pipefail
base="${MY_ARDIA_HOME:-/Users/Shared/MyArdia}"
label=local.my-ardia.builder
agent="$HOME/Library/LaunchAgents/$label.plist"
sccache=0.23.0
mkdir -p "$base/bin" "$HOME/Library/LaunchAgents"
chmod 700 "$base"
if [ ! -d "$base/src/.git" ]; then
  git clone -q --filter=blob:none --no-checkout --single-branch --branch my-ardia https://github.com/IndexedInflation/ardia.git "$base/src"
  git -C "$base/src" sparse-checkout set --no-cone '/*' '!/apps/site/' '!/apps/videos/' '!/apps/iphone/' '!/apps/android/'
fi
if [ ! -x "$base/bin/sccache" ]; then
  name="sccache-v$sccache-aarch64-apple-darwin"
  place="$(mktemp -d)"
  trap 'rm -rf "$place"' EXIT
  for file in "$name.tar.gz" "$name.tar.gz.sha256"; do
    curl -fsSL --retry 3 -o "$place/$file" "https://github.com/mozilla/sccache/releases/download/v$sccache/$file"
  done
  [ "$(shasum -a 256 "$place/$name.tar.gz" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$place/$name.tar.gz.sha256")" ]
  tar -xzf "$place/$name.tar.gz" -C "$place"
  cp "$place/$name/sccache" "$base/bin/sccache"
fi
cat > "$base/run.sh" <<'RUN'
#!/usr/bin/env bash
export PATH="$HOME/.cargo/bin:/opt/homebrew/bin:$HOME/.local/bin:$HOME/Library/pnpm/bin:/usr/bin:/bin:/usr/sbin:/sbin"
base="$(cd "$(dirname "$0")" && pwd)"
export MY_ARDIA_HOME="$base"
[ "$(stat -f %z "$base/log.txt" 2>/dev/null || echo 0)" -lt 5000000 ] || : > "$base/log.txt"
if [ -e "$base/lock" ] && kill -0 "$(cat "$base/lock")" 2>/dev/null; then exit 0; fi
git -C "$base/src" fetch -q origin +my-ardia:refs/remotes/origin/my-ardia || exit 0
rm -rf "$base/tools" && mkdir "$base/tools"
cd "$base/src" || exit 0
for file in $(git ls-tree -r --name-only origin/my-ardia .github/my-ardia crates/ardia-app/resources/Ardia.entitlements); do
  mkdir -p "$base/tools/$(dirname "$file")" && git show "origin/my-ardia:$file" > "$base/tools/$file" || exit 0
done
chmod +x "$base"/tools/.github/my-ardia/*.sh
exec "$base/tools/.github/my-ardia/mac.sh"
RUN
chmod +x "$base/run.sh"
cat > "$agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$label</string>
<key>ProgramArguments</key><array><string>$base/run.sh</string></array>
<key>StartInterval</key><integer>900</integer>
<key>RunAtLoad</key><true/>
<key>Nice</key><integer>10</integer>
<key>ProcessType</key><string>Standard</string>
<key>LowPriorityIO</key><true/>
<key>StandardOutPath</key><string>$base/log.txt</string>
<key>StandardErrorPath</key><string>$base/log.txt</string>
</dict></plist>
PLIST
plutil -lint -s "$agent"
launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$agent"
