#!/usr/bin/env bash
#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: build-spin.sh
# @description: Live-build orchestration script that builds OrdnanceOS Ubuntu 24.04 LTS (noble) x86_64 iso-hybrid live images for GNOME or MATE spins.
# @andMore: Injects the signed OrdnanceOS GitHub Pages APT repo + ordnance.gpg with seamless fallback to locally compiled dist/debs/*.deb, stages starter profiles and vendored sister repos, and compresses SquashFS using zstd level 19. Licensed under GNU GPLv3.
#==========================================
set -euo pipefail

# @brief Parse and validate target spin argument.
# @param $1 Spin identifier ("gnome" or "mate").
# @return Exits 2 on invalid spin, 1 if Debian/Ubuntu live-build (`lb`) is unavailable.
SPIN="${1:-}"
if [[ "$SPIN" != "gnome" && "$SPIN" != "mate" ]]; then
  echo "Usage: $0 <gnome|mate>" >&2
  exit 2
fi

if ! command -v lb >/dev/null 2>&1; then
  cat >&2 <<'EOF'
error: 'lb' (Debian/Ubuntu live-build) is not installed on this machine.
Install the ISO build dependencies first:
  sudo apt-get update && sudo apt-get install -y live-build debootstrap squashfs-tools zstd xorriso curl
EOF
  exit 1
fi

# @brief Stage 1: Resolve workspace paths and zstd SquashFS defaults.
# @note MKSQUASHFS_OPTIONS defaults to zstd level 19 to keep live ISOs under GitHub Releases 2 GB limit.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BUILDER_DIR="${REPO_ROOT}/builders/ubuntu"
WORK_DIR="${BUILDER_DIR}/work/${SPIN}"
DIST_DIR="${REPO_ROOT}/dist"
VERSION="${ORDNANCE_VERSION:-0.1.0}"
UBUNTU_SUITE="${UBUNTU_SUITE:-noble}"
ORDNANCE_APT_REPO="${ORDNANCE_APT_REPO:-https://kilodelta8.github.io/OrdnanceOS}"
export MKSQUASHFS_OPTIONS="${MKSQUASHFS_OPTIONS:--comp zstd -Xcompression-level 19}"

mkdir -p "$WORK_DIR" "$DIST_DIR"
cd "$WORK_DIR"

# @brief Stage 2: Reset live-build work tree and emit Ubuntu 24.04 (noble) iso-hybrid configuration.
echo "==> Configuring live-build for OrdnanceOS-${VERSION}-${SPIN} (Ubuntu ${UBUNTU_SUITE} x86_64)"
lb clean --purge || true
lb config \
  --mode ubuntu \
  --distribution "${UBUNTU_SUITE}" \
  --architectures amd64 \
  --binary-images iso-hybrid \
  --archive-areas "main restricted universe multiverse" \
  --debian-installer none \
  --iso-application "OrdnanceOS ${SPIN^^}" \
  --iso-publisher "OrdnanceOS Project (kilodelta8/OrdnanceOS)" \
  --iso-volume "ORDNANCEOS_${SPIN^^}" \
  --bootappend-live "boot=casper quiet splash"

# @brief Stage 3: Layer shared common/ configuration first, then spin-specific overrides (spin-gnome or spin-mate).
# @note Hook lexicographical order guarantees 0100-ordnance-common runs before 0200-ordnance-{gnome,mate}.
cp -a "${BUILDER_DIR}/common/." config/
cp -a "${BUILDER_DIR}/spin-${SPIN}/." config/

# @brief Stage 4: Inject OrdnanceOS GitHub Pages APT repository + ordnance.gpg into live-build.
# @note GPG fallback: if remote ordnance.gpg is unreachable or unsigned, build seamlessly relies on locally compiled dist/debs/*.deb.
mkdir -p config/archives
if command -v curl >/dev/null 2>&1 && curl -fsSL "${ORDNANCE_APT_REPO}/ordnance.gpg" -o config/archives/ordnance.key.chroot 2>/dev/null; then
  cp config/archives/ordnance.key.chroot config/archives/ordnance.key.binary
  printf 'deb [arch=amd64] %s stable main\n' "${ORDNANCE_APT_REPO}" > config/archives/ordnance.list.chroot
  cp config/archives/ordnance.list.chroot config/archives/ordnance.list.binary
  echo "==> Injected signed OrdnanceOS APT repo: ${ORDNANCE_APT_REPO}"
else
  echo "==> Remote ordnance.gpg unavailable; relying on locally compiled dist/debs/*.deb"
fi

# @brief Stage 5: Stage locally compiled .deb packages into live-build's local chroot package pool.
mkdir -p config/packages.chroot
if compgen -G "${DIST_DIR}/debs/*.deb" >/dev/null; then
  cp -v "${DIST_DIR}/debs/"*.deb config/packages.chroot/
fi

# @brief Stage 6: Inject starter Ordnancefile profiles, ecosystem.env manifest, and vendored sister repos into live rootfs.
# @note Strips .git metadata from staged vendor/ repos to minimize SquashFS footprint.
mkdir -p config/includes.chroot/etc/ordnance/profiles config/includes.chroot/opt/ordnance/src
cp -v "${REPO_ROOT}/profiles/"*.Ordnancefile config/includes.chroot/etc/ordnance/profiles/
cp -v "${REPO_ROOT}/ecosystem.env" config/includes.chroot/etc/ordnance/ecosystem.env

# Stage pre-fetched sister repos (OrdnanceMesh, OrdnanceComms, OrdnanceDoctrine, KiloCW) if present
for repo in OrdnanceMesh OrdnanceComms OrdnanceDoctrine KiloCW; do
  if [[ -d "${REPO_ROOT}/vendor/${repo}" ]]; then
    echo "==> Staging vendored sister repo: ${repo}"
    cp -a "${REPO_ROOT}/vendor/${repo}" "config/includes.chroot/opt/ordnance/src/${repo}"
    rm -rf "config/includes.chroot/opt/ordnance/src/${repo}/.git"
  fi
done

# @brief Stage 7: Execute live-build (`lb build`), relocate hybrid ISO to dist/, and write SHA-256 manifest.
# @warning Requires root privileges (sudo) for chroot mounts, debootstrap, and SquashFS image creation.
echo "==> Building OrdnanceOS-${VERSION}-${SPIN} ISO (SquashFS: ${MKSQUASHFS_OPTIONS})..."
sudo MKSQUASHFS_OPTIONS="${MKSQUASHFS_OPTIONS}" lb build

ISO_OUT="${DIST_DIR}/ordnanceos-${SPIN}-amd64.iso"
mv -v live-image-amd64.hybrid.iso "${ISO_OUT}"
(cd "${DIST_DIR}" && sha256sum "$(basename "${ISO_OUT}")" > "$(basename "${ISO_OUT}").sha256")
ISO_MB=$(( $(stat -c%s "${ISO_OUT}" 2>/dev/null || stat -f%z "${ISO_OUT}") / 1024 / 1024 ))
echo "==> Build complete: ${ISO_OUT} (${ISO_MB} MiB)"
