#!/bin/bash -e

# Copy OrdnanceOS .deb packages, starter profiles, ecosystem.env, and vendored sister repos
install -d "${ROOTFS_DIR}/tmp/ordnance-debs"
install -d "${ROOTFS_DIR}/etc/ordnance/profiles"
install -d "${ROOTFS_DIR}/opt/ordnance/src"

if ls "${STAGE_DIR}/files/debs/"*.deb >/dev/null 2>&1; then
    cp -v "${STAGE_DIR}/files/debs/"*.deb "${ROOTFS_DIR}/tmp/ordnance-debs/"
fi
cp -v "${STAGE_DIR}/files/profiles/"*.Ordnancefile "${ROOTFS_DIR}/etc/ordnance/profiles/"
cp -v "${STAGE_DIR}/files/ecosystem.env" "${ROOTFS_DIR}/etc/ordnance/ecosystem.env"
if [ -d "${STAGE_DIR}/files/src" ]; then
    cp -a "${STAGE_DIR}/files/src/." "${ROOTFS_DIR}/opt/ordnance/src/"
fi

on_chroot << 'EOF'
set -e
if [ -f /etc/ordnance/ecosystem.env ]; then
    . /etc/ordnance/ecosystem.env
fi

if ls /tmp/ordnance-debs/*.deb >/dev/null 2>&1; then
    apt-get update
    apt-get install -y --no-install-recommends /tmp/ordnance-debs/*.deb || apt-get install -fy
fi
rm -rf /tmp/ordnance-debs

# Provision offline Python venv for OrdnanceMesh, OrdnanceComms, Meshtastic & Reticulum
python3 -m venv --system-site-packages /opt/ordnance/venv
/opt/ordnance/venv/bin/pip install --no-cache-dir pyzmq meshtastic rns lxmf || true

if [ -d /opt/ordnance/src/OrdnanceMesh ]; then
    /opt/ordnance/venv/bin/pip install --no-cache-dir /opt/ordnance/src/OrdnanceMesh 2>/dev/null || true
elif [ -n "${ORDNANCEMESH_REPO:-}" ]; then
    /opt/ordnance/venv/bin/pip install --no-cache-dir "git+${ORDNANCEMESH_REPO}@${ORDNANCEMESH_REF:-main}" 2>/dev/null || true
fi

if [ -d /opt/ordnance/src/OrdnanceComms ]; then
    /opt/ordnance/venv/bin/pip install --no-cache-dir /opt/ordnance/src/OrdnanceComms 2>/dev/null || true
elif [ -n "${ORDNANCECOMMS_REPO:-}" ]; then
    /opt/ordnance/venv/bin/pip install --no-cache-dir "git+${ORDNANCECOMMS_REPO}@${ORDNANCECOMMS_REF:-main}" 2>/dev/null || true
fi

for bin in meshtastic rnsd rnstatus rnpath; do
    if [ -x "/opt/ordnance/venv/bin/${bin}" ]; then
        ln -sf "/opt/ordnance/venv/bin/${bin}" "/usr/local/bin/${bin}"
    fi
done

# Fetch or compile OrdnanceDoctrine ZIM into /var/lib/ordnance/zim/
mkdir -p /var/lib/ordnance/zim
if [ -n "${ORDNANCEDOCTRINE_ZIM_URL:-}" ] && command -v curl >/dev/null 2>&1; then
    curl -fsSL "${ORDNANCEDOCTRINE_ZIM_URL}" -o /var/lib/ordnance/zim/ordnance-doctrine.zim 2>/dev/null || true
fi
if [ ! -f /var/lib/ordnance/zim/ordnance-doctrine.zim ] && [ -x /usr/lib/ordnance-doctrine/build_doctrine_zim.py ]; then
    DOC_SRC="/usr/share/ordnance/doctrine/sources"
    [ -d /opt/ordnance/src/OrdnanceDoctrine/sources ] && DOC_SRC="/opt/ordnance/src/OrdnanceDoctrine/sources"
    python3 /usr/lib/ordnance-doctrine/build_doctrine_zim.py \
        --sources "${DOC_SRC}" \
        --build-dir /tmp/doctrine-html \
        --output /var/lib/ordnance/zim/ordnance-doctrine.zim || true
    rm -rf /tmp/doctrine-html
fi

# Add default operator user to ordnance/radio/serial/audio groups
usermod -aG ordnance,dialout,plugdev,audio,gpio "${FIRST_USER_NAME:-operator}" 2>/dev/null || true
systemctl enable ordnanced.service ordnance-kiwix.service 2>/dev/null || true
EOF
