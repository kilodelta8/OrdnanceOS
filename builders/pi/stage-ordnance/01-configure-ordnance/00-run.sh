#!/bin/bash -e
#==========================================
# @author: John S. Durham
# @date: 2026-12-17
# @file: 00-run.sh
# @description: pi-gen stage-ordnance step 01 script that installs locally staged OrdnanceOS .deb packages, provisions the offline Python mesh/comms venv, fetches or compiles OrdnanceDoctrine ZIM, and configures operator hardware groups and core services.
# @andMore: Runs AFTER 00-install-packages (apt packages) and BEFORE 02-headless-services (baseline profile & wallpaper persistence). Executes host-side file staging followed by an ARM64 `on_chroot` block. Licensed under GNU GPLv3.
#==========================================

# @brief Host phase: copy locally compiled .deb packages, starter Ordnancefiles, ecosystem.env, and vendored sister repos into target ROOTFS_DIR.
install -d "${ROOTFS_DIR}/tmp/ordnance-debs"
install -d "${ROOTFS_DIR}/etc/ordnance/profiles"
install -d "${ROOTFS_DIR}/opt/ordnance/src"

if ls "${STAGE_DIR}/files/debs/"*.deb >/dev/null 2>&1; then
    cp -v "${STAGE_DIR}/files/debs/"*.deb "${ROOTFS_DIR}/tmp/ordnance-debs/"
fi
if [ -d "${STAGE_DIR}/files/ordnance-core-build/packages/ordnance-core" ]; then
    install -d "${ROOTFS_DIR}/tmp/ordnance-core-build"
    cp -a "${STAGE_DIR}/files/ordnance-core-build/." "${ROOTFS_DIR}/tmp/ordnance-core-build/"
fi
cp -v "${STAGE_DIR}/files/profiles/"*.Ordnancefile "${ROOTFS_DIR}/etc/ordnance/profiles/"
cp -v "${STAGE_DIR}/files/ecosystem.env" "${ROOTFS_DIR}/etc/ordnance/ecosystem.env"
if [ -d "${STAGE_DIR}/files/src" ]; then
    cp -a "${STAGE_DIR}/files/src/." "${ROOTFS_DIR}/opt/ordnance/src/"
fi

# @brief Chroot phase: build ordnance-core for ARM64 if needed, install OrdnanceOS .deb packages, build /opt/ordnance/venv, provision Field Doctrine ZIM, and enable services.
# @note Falls back cleanly to offline build_doctrine_zim.py compilation when network release download is unavailable.
on_chroot << 'EOF'
set -e
export DEBIAN_FRONTEND=noninteractive
export DEBCONF_NONINTERACTIVE_SEEN=true
if [ -f /etc/ordnance/ecosystem.env ]; then
    . /etc/ordnance/ecosystem.env
fi

# @brief Compile native arm64 ordnance-core .deb inside ARM64 chroot when not prebuilt on host.
if [ -d /tmp/ordnance-core-build/packages/ordnance-core ] && ! ls /tmp/ordnance-debs/ordnance-core_*_arm64.deb >/dev/null 2>&1; then
    apt-get update
    apt-get install -y --no-install-recommends \
        build-essential cmake pkg-config debhelper dpkg-dev fakeroot libzmq3-dev nlohmann-json3-dev
    (cd /tmp/ordnance-core-build/packages/ordnance-core && dpkg-buildpackage -us -uc -b)
    mv /tmp/ordnance-core-build/packages/ordnance-core_*_arm64.deb /tmp/ordnance-debs/
    rm -rf /tmp/ordnance-core-build
fi

# @brief Install locally staged OrdnanceOS .deb packages and resolve missing dependencies via apt-get -fy.
if ls /tmp/ordnance-debs/*.deb >/dev/null 2>&1; then
    apt-get update
    apt-get install -y --no-install-recommends /tmp/ordnance-debs/*.deb || {
        dpkg -i /tmp/ordnance-debs/*.deb || true
        apt-get install -fy --no-install-recommends
    }
fi
rm -rf /tmp/ordnance-debs /tmp/ordnance-core-build

# @brief Provision offline Python venv (/opt/ordnance/venv) for OrdnanceMesh, OrdnanceComms, Meshtastic, and Reticulum.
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

if [ -d /opt/ordnance/src/aegis-hf ] && [ -f /opt/ordnance/src/aegis-hf/pyproject.toml ]; then
    /opt/ordnance/venv/bin/pip install --no-cache-dir /opt/ordnance/src/aegis-hf 2>/dev/null || true
fi

for bin in meshtastic rnsd rnstatus rnpath; do
    if [ -x "/opt/ordnance/venv/bin/${bin}" ]; then
        ln -sf "/opt/ordnance/venv/bin/${bin}" "/usr/local/bin/${bin}"
    fi
done

# @brief Fetch prebuilt OrdnanceDoctrine ZIM release or compile offline fallback from staged Markdown sources.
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

# @brief Grant FIRST_USER_NAME membership in ordnance, serial, USB, audio, and Raspberry Pi GPIO groups and enable core daemons.
usermod -aG ordnance,dialout,plugdev,audio,gpio "${FIRST_USER_NAME:-operator}" 2>/dev/null || true
systemctl enable ordnanced.service ordnance-kiwix.service 2>/dev/null || true
dpkg --configure -a || true
apt-get clean
rm -rf /var/lib/apt/lists/*
EOF
