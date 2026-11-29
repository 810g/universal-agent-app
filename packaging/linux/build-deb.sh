#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
app="$stage/usr/lib/universal-agent-app"
install -d "$stage/DEBIAN" "$app" "$stage/usr/bin"
cat > "$stage/DEBIAN/control" <<'CONTROL'
Package: universal-agent-app
Version: 0.3.1
Architecture: all
Maintainer: Universal Agent App contributors <ChenLing2345@users.noreply.github.com>
Depends: python3 (>= 3.9), python3-pyqt5, python3-pil, git
Recommends: python3-xlib, xterm, python3-speechd, speech-dispatcher
Section: utils
Priority: optional
Description: Desktop chat window for local Claude Code projects
 A Qt desktop client with a message queue, project files and a Git diff view.
CONTROL
install -m 644 "$root"/kimi-workbench/*.py "$root/kimi-workbench/style.qss" "$app/"
install -d "$app/assets"
install -m 644 "$root"/kimi-workbench/assets/* "$app/assets/"
install -m 644 "$root/docs/images/agent.png" "$app/agent.png"
cat > "$stage/usr/bin/universal-agent-app" <<'LAUNCH'
#!/bin/sh
exec /usr/bin/python3 -B /usr/lib/universal-agent-app/app.py "$@"
LAUNCH
chmod 755 "$stage/usr/bin/universal-agent-app"
install -Dm644 "$root/packaging/linux/universal-agent-app.desktop" "$stage/usr/share/applications/universal-agent-app.desktop"
install -Dm644 "$root/docs/images/agent.png" "$stage/usr/share/icons/hicolor/144x144/apps/universal-agent-app.png"
install -Dm644 "$root/LICENSE" "$stage/usr/share/doc/universal-agent-app/copyright"
dpkg-deb --root-owner-group --build "$stage" "$root/downloads/Universal-Agent-App-Ubuntu.deb"
