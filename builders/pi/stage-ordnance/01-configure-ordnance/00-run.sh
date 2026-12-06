#!/bin/bash -e

# Copy OrdnanceOS .deb packages and starter profiles into chroot
install -d "${ROOTFS_DIR}/tmp/ordnance-debs"
install -d "${ROOTFS_DIR}/etc/ordnance/profiles"

if ls "${STAGE_DIR}/files/debs/"*.deb >/dev/null 2>&1; then
    cp -v "${STAGE_DIR}/files/debs/"*.deb "${ROOTFS_DIR}/tmp/ordnance-debs/"
fi
cp -v "${STAGE_DIR}/files/profiles/"*.Ordnancefile "${ROOTFS_DIR}/etc/ordnance/profiles/"

on_chroot << 'EOF'
set -e
if ls /tmp/ordnance-debs/*.deb >/dev/null 2>&1; then
    apt-get update
    apt-get install -y --no-install-recommends /tmp/ordnance-debs/*.deb || apt-get install -fy
fi
rm -rf /tmp/ordnance-debs

# Provision offline Python venv for Meshtastic / Reticulum / MeshCore CLI
python3 -m venv /opt/ordnance/venv
/opt/ordnance/venv/bin/pip install --no-cache-dir meshtastic rns lxmf || true
for bin in meshtastic rnsd rnstatus rnpath; do
    if [ -x "/opt/ordnance/venv/bin/${bin}" ]; then
        ln -sf "/opt/ordnance/venv/bin/${bin}" "/usr/local/bin/${bin}"
    fi
done

# Add default operator user to radio/serial/audio groups
usermod -aG dialout,plugdev,audio,gpio "${FIRST_USER_NAME:-operator}" 2>/dev/null || true
EOF
