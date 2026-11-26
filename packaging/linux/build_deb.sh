#!/usr/bin/env bash
set -euo pipefail

# Build a .deb package from a PyInstaller --onedir build.
# Usage: build_deb.sh <server|desktop> <dist_dir> <out_dir> [version] [arch]

TARGET="${1:?Usage: $0 <server|desktop> <dist_dir> <out_dir> [version] [arch]}"
DIST_DIR="${2:?dist_dir required}"
OUT_DIR="${3:?out_dir required}"
VERSION="${4:-1.3.1}"
ARCH="${5:-$(dpkg --print-architecture 2>/dev/null || echo amd64)}"

mkdir -p "$OUT_DIR"
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

if [[ "$TARGET" == "desktop" ]]; then
  PKG_NAME="resonance"
  APP_DIR="/opt/resonance"
  BIN_NAME="Resonance"
  DESC="Resonance Standalone Desktop App (Soundboard, Discord Voice Bot, AI Agent, Videology)"
else
  PKG_NAME="resonance-server"
  APP_DIR="/opt/resonance-server"
  BIN_NAME="resonance-server"
  DESC="Resonance Headless CLI Server (Web Shell, Discord Voice Bot, AI Agent, Videology)"
fi

PKG_ROOT="$WORK_DIR/${PKG_NAME}_${VERSION}_${ARCH}"
mkdir -p "$PKG_ROOT/DEBIAN" "$PKG_ROOT$APP_DIR" "$PKG_ROOT/usr/bin"

cp -a "$DIST_DIR"/. "$PKG_ROOT$APP_DIR/"
chmod +x "$PKG_ROOT$APP_DIR/$BIN_NAME"

if [[ "$TARGET" == "desktop" ]]; then
  cat > "$PKG_ROOT/usr/bin/resonance" <<'EOF'
#!/usr/bin/env bash
exec /opt/resonance/Resonance "$@"
EOF
  chmod 0755 "$PKG_ROOT/usr/bin/resonance"

  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  ICON_PNG="${SCRIPT_DIR}/../icons/resonance.png"
  if [[ -f "$ICON_PNG" ]]; then
    mkdir -p "$PKG_ROOT/usr/share/icons/hicolor/512x512/apps"
    cp "$ICON_PNG" "$PKG_ROOT/usr/share/icons/hicolor/512x512/apps/resonance.png"
  else
    mkdir -p "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps"
    cat > "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps/resonance.svg" <<'EOF'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="#111316"/>
  <circle cx="32" cy="32" r="22" fill="none" stroke="#10B981" stroke-width="5"/>
  <circle cx="32" cy="32" r="9" fill="#10B981"/>
</svg>
EOF
  fi

  mkdir -p "$PKG_ROOT/usr/share/applications"
  cat > "$PKG_ROOT/usr/share/applications/resonance.desktop" <<'EOF'
[Desktop Entry]
Name=Resonance
Comment=Discord Soundboard, AI Voice Assistant & Media Clipper
Exec=/usr/bin/resonance
Icon=resonance
Terminal=false
Type=Application
Categories=AudioVideo;Audio;Network;
StartupWMClass=Resonance
EOF
  DEPENDS="libc6, libgtk-3-0, libwebkit2gtk-4.1-0 | libwebkit2gtk-4.0-37, libayatana-appindicator3-1 | libappindicator3-1"
else
  ln -s "$APP_DIR/resonance-server" "$PKG_ROOT/usr/bin/resonance-server"
  mkdir -p "$PKG_ROOT/lib/systemd/system"
  cat > "$PKG_ROOT/lib/systemd/system/resonance.service" <<'EOF'
[Unit]
Description=Resonance Unified Stack Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/var/lib/resonance
ExecStart=/usr/bin/resonance-server --data-dir /var/lib/resonance --no-color
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
  DEPENDS="libc6"
fi

cat > "$PKG_ROOT/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: sound
Priority: optional
Architecture: ${ARCH}
Maintainer: Resonance Contributors <noreply@example.com>
Depends: ${DEPENDS}
Description: ${DESC}
EOF

DEB_FILE="$OUT_DIR/${PKG_NAME}_${VERSION}_${ARCH}.deb"
dpkg-deb --build --root-owner-group "$PKG_ROOT" "$DEB_FILE"
echo "Built Debian package: $DEB_FILE"
