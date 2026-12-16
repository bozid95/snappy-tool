#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PKG_NAME="snipping-tool"
VERSION="$(python3 -c "import sys; sys.path.insert(0, '${ROOT_DIR}/src'); import snipping_tool; print(snipping_tool.__version__)")"
ARCH="all"
STAGE_DIR="${ROOT_DIR}/build/${PKG_NAME}_${VERSION}_${ARCH}"
DIST_DIR="${ROOT_DIR}/dist"
OUT_DEB="${DIST_DIR}/${PKG_NAME}_${VERSION}_${ARCH}.deb"

rm -rf "${STAGE_DIR}"
mkdir -p "${STAGE_DIR}/DEBIAN"
mkdir -p "${STAGE_DIR}/usr/bin"
mkdir -p "${STAGE_DIR}/usr/lib/${PKG_NAME}/snipping_tool"
mkdir -p "${STAGE_DIR}/usr/share/applications"
mkdir -p "${STAGE_DIR}/usr/share/icons/hicolor/scalable/apps"
mkdir -p "${DIST_DIR}"

# Copy Python package from src/
cp "${ROOT_DIR}"/src/snipping_tool/*.py "${STAGE_DIR}/usr/lib/${PKG_NAME}/snipping_tool/"

# Create /usr/bin/snipping-tool launcher
cat <<'EOF' > "${STAGE_DIR}/usr/bin/snipping-tool"
#!/usr/bin/env python3
import sys
sys.path.insert(0, "/usr/lib/snipping-tool")
from snipping_tool.app import main
sys.exit(main())
EOF
chmod 0755 "${STAGE_DIR}/usr/bin/snipping-tool"

# Copy desktop entry & icon from data/
cp "${ROOT_DIR}/data/applications/snipping-tool.desktop" "${STAGE_DIR}/usr/share/applications/snipping-tool.desktop"
cp "${ROOT_DIR}/data/icons/snipping-tool.svg" "${STAGE_DIR}/usr/share/icons/hicolor/scalable/apps/snipping-tool.svg"
chmod 0644 "${STAGE_DIR}/usr/share/applications/snipping-tool.desktop"
chmod 0644 "${STAGE_DIR}/usr/share/icons/hicolor/scalable/apps/snipping-tool.svg"

# Calculate installed size in KB
INSTALLED_SIZE="$(du -sk "${STAGE_DIR}/usr" | cut -f1)"

# DEBIAN/control
cat <<EOF > "${STAGE_DIR}/DEBIAN/control"
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Widodo <https://widodo.my.id>
Conflicts: mint-snip
Replaces: mint-snip
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-xapp-1.0, ffmpeg, x11-utils, pulseaudio-utils, libnotify-bin
Description: Snappy Tool — Screenshot & Smooth Screen Recorder for Linux Mint
 Snappy Tool is a lightweight screenshot and screen recording app for Linux Mint.
 Supports region, window, and full-screen screenshots (PNG/JPEG/WebP) as well as
 smooth up to 60 FPS screen recording (MP4/MKV/WebM/GIF) with customizable output
 settings and global Cinnamon keyboard shortcuts.
EOF

# DEBIAN/postinst
cat <<'EOF' > "${STAGE_DIR}/DEBIAN/postinst"
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "${STAGE_DIR}/DEBIAN/postinst"
chmod 0644 "${STAGE_DIR}/DEBIAN/control"
chmod 0644 "${STAGE_DIR}/usr/lib/${PKG_NAME}/snipping_tool/"*.py
find "${STAGE_DIR}" -type d -exec chmod 0755 {} +

# Build .deb package
dpkg-deb --build --root-owner-group "${STAGE_DIR}" "${OUT_DEB}"

echo ""
echo "Built .deb package successfully:"
ls -lh "${OUT_DEB}"
