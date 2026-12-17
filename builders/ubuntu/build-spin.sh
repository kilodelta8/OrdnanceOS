#!/usr/bin/env bash
#==========================================
# @author: John S. Durham
# @date: 2026-12-17
# @file: build-spin.sh
# @description: Live-build orchestration script that builds OrdnanceOS Ubuntu 24.04 LTS (noble) x86_64 GRUB2 live ISO images for GNOME or MATE spins with full build.log capture and El Torito boot verification.
# @andMore: Uses /mnt NVMe scratch space when available on GitHub Actions runners, selects GRUB2/EFI bootloader flags with --binary-images iso (avoiding legacy syslinux/isolinux.bin and isohybrid failures), exports DEBIAN_FRONTEND=noninteractive and DEBCONF_NONINTERACTIVE_SEEN=true, tees lb build output to build.log, preserves chroot dpkg.log on failure, verifies ISO El Torito boot records via xorriso, and compresses SquashFS using zstd level 19. Licensed under GNU GPLv3.
#==========================================
set -euo pipefail

# @brief Parse and validate target spin argument and optional --config-only dry-run mode.
# @param $1 Spin identifier ("gnome" or "mate").
# @param $2 Optional "--config-only" to run lb config and print config/binary without building the full ISO.
# @return Exits 2 on invalid arguments, 1 if Debian/Ubuntu live-build (`lb`) is unavailable.
SPIN="${1:-}"
CONFIG_ONLY=0
if [[ "${2:-}" == "--config-only" ]]; then
  CONFIG_ONLY=1
elif [[ -n "${2:-}" ]]; then
  echo "Usage: $0 <gnome|mate> [--config-only]" >&2
  exit 2
fi
if [[ "$SPIN" != "gnome" && "$SPIN" != "mate" ]]; then
  echo "Usage: $0 <gnome|mate> [--config-only]" >&2
  exit 2
fi

if ! command -v lb >/dev/null 2>&1; then
  cat >&2 <<'EOF'
error: 'lb' (Debian/Ubuntu live-build) is not installed on this machine.
Install the ISO build dependencies first:
  sudo apt-get update && sudo apt-get install -y \
    live-build debootstrap mmdebstrap xorriso squashfs-tools zstd \
    dosfstools mtools grub2-common grub-pc-bin grub-efi-amd64-bin \
    apt-utils dpkg-dev gnupg curl
EOF
  exit 1
fi

# @brief Stage 1: Resolve workspace paths, prefer large /mnt NVMe disk on CI runners, and set zstd SquashFS options.
# @note GitHub-hosted ubuntu-24.04 runners expose ~70+ GB on /mnt; using it prevents ENOSPC during SquashFS packing.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BUILDER_DIR="${REPO_ROOT}/builders/ubuntu"
DIST_DIR="${REPO_ROOT}/dist"
VERSION="${ORDNANCE_VERSION:-0.1.0}"
UBUNTU_SUITE="${UBUNTU_SUITE:-noble}"
export DEBIAN_FRONTEND=noninteractive
export DEBCONF_NONINTERACTIVE_SEEN=true
export MKSQUASHFS_OPTIONS="${MKSQUASHFS_OPTIONS:--comp zstd -Xcompression-level 19}"
BUILD_LOG="${DIST_DIR}/ordnanceos-${SPIN}-amd64.build.log"
DPKG_LOG="${DIST_DIR}/ordnanceos-${SPIN}-amd64.dpkg.log"

if [[ -n "${ORDNANCE_WORK_DIR:-}" ]]; then
  WORK_DIR="${ORDNANCE_WORK_DIR}/${SPIN}"
elif [[ -d /mnt && -w /mnt ]] && [[ "$(df -BG --output=avail /mnt 2>/dev/null | tail -n1 | tr -dc '0-9')" -ge 25 ]]; then
  WORK_DIR="/mnt/ordnance-work/${SPIN}"
else
  WORK_DIR="${BUILDER_DIR}/work/${SPIN}"
fi

# @brief EXIT trap saving chroot dpkg.log diagnostics and cleaning up leftover virtual mounts if lb build aborts mid-way.
cleanup() {
  if [[ -f "${WORK_DIR}/chroot/var/log/dpkg.log" ]]; then
    cp -f "${WORK_DIR}/chroot/var/log/dpkg.log" "${DPKG_LOG}" 2>/dev/null || \
      sudo cp -f "${WORK_DIR}/chroot/var/log/dpkg.log" "${DPKG_LOG}" 2>/dev/null || true
    sudo chown "$(id -u):$(id -g)" "${DPKG_LOG}" 2>/dev/null || true
  fi
  if [[ -d "${WORK_DIR}/chroot" ]]; then
    for mp in dev/pts dev proc sys; do
      if mountpoint -q "${WORK_DIR}/chroot/${mp}" 2>/dev/null; then
        sudo umount -lf "${WORK_DIR}/chroot/${mp}" 2>/dev/null || true
      fi
    done
  fi
}
trap cleanup EXIT

mkdir -p "$WORK_DIR" "$DIST_DIR"
cd "$WORK_DIR"
echo "==> Workspace: ${WORK_DIR}"
df -h "${WORK_DIR}" "${DIST_DIR}" || true

# @brief Stage 2: Detect GRUB2/EFI bootloader syntax supported by installed live-build and emit Ubuntu 24.04 config.
# @note Avoids syslinux so lb_binary_syslinux never attempts to install obsolete syslinux-themes-ubuntu-oneiric
#       or gfxboot-theme-ubuntu on Ubuntu 24.04 (noble).
echo "==> Configuring live-build for OrdnanceOS-${VERSION}-${SPIN} (Ubuntu ${UBUNTU_SUITE} x86_64)"
sudo lb clean --purge || true
rm -rf config

LB_HELP="$(lb config --help 2>&1 || true)"
BOOTLOADER_ARGS=()
if [[ -n "${ORDNANCE_BOOTLOADER:-}" ]]; then
  if grep -q -- '--bootloaders' <<< "${LB_HELP}"; then
    BOOTLOADER_ARGS=(--bootloaders "${ORDNANCE_BOOTLOADER}")
  else
    BOOTLOADER_ARGS=(--bootloader "${ORDNANCE_BOOTLOADER}")
  fi
elif grep -q -- '--bootloaders' <<< "${LB_HELP}"; then
  BOOTLOADER_ARGS=(--bootloaders "grub-pc,grub-efi")
elif [[ -x /usr/lib/live/build/lb_binary_grub2 || -x /usr/share/live/build/scripts/build/binary_grub2 ]]; then
  BOOTLOADER_ARGS=(--bootloader grub2)
elif [[ -x /usr/lib/live/build/lb_binary_grub-efi || -x /usr/share/live/build/scripts/build/binary_grub-efi ]]; then
  BOOTLOADER_ARGS=(--bootloader grub-efi)
elif [[ -x /usr/lib/live/build/lb_binary_grub-pc || -x /usr/share/live/build/scripts/build/binary_grub-pc ]]; then
  BOOTLOADER_ARGS=(--bootloader grub-pc)
else
  BOOTLOADER_ARGS=(--bootloader grub2)
fi
echo "==> Selected bootloader option: ${BOOTLOADER_ARGS[*]}"

LB_COMMON_ARGS=(
  --mode ubuntu
  --distribution "${UBUNTU_SUITE}"
  --parent-distribution "${UBUNTU_SUITE}"
  --architectures amd64
  --archive-areas "main restricted universe multiverse"
  --parent-archive-areas "main restricted universe multiverse"
  --security true
  --backports false
  --debian-installer false
  --apt-recommends true
  --iso-application "OrdnanceOS ${SPIN^^}"
  --iso-publisher "OrdnanceOS Project (kilodelta8/OrdnanceOS)"
  --iso-volume "ORDNANCEOS_${SPIN^^}"
  --bootappend-live "boot=casper quiet splash"
)

# @brief Emit --binary-images iso with GRUB2/EFI so live-build packages the ISO via xorriso without invoking legacy isohybrid.
# @note Ubuntu noble GRUB2 images do not carry an isolinux.bin El Torito signature; passing iso-hybrid causes
#       live-build's lb_binary_iso to run isohybrid and fail with "boot loader does not have an isolinux.bin hybrid signature".
lb config --binary-images iso "${BOOTLOADER_ARGS[@]}" "${LB_COMMON_ARGS[@]}"

# @brief Verify generated config/binary uses GRUB rather than syslinux before committing to a full chroot build.
if [[ -f config/binary ]]; then
  echo "==> Generated config/binary bootloader & image settings:"
  grep -E '^(LB_BINARY_IMAGES|LB_BOOTLOADER|LB_BOOTLOADERS|LB_ISO_|LB_SYSLINUX)=' config/binary || true
  if grep -Eq '^LB_BOOTLOADERS?="syslinux"$' config/binary; then
    echo "error: config/binary fell back to syslinux (would trigger obsolete syslinux-themes-ubuntu-oneiric); aborting." >&2
    exit 1
  fi
fi

if (( CONFIG_ONLY == 1 )); then
  echo "==> --config-only complete. Inspect ${WORK_DIR}/config/binary before running a full build."
  exit 0
fi

# @brief Stage 3: Layer shared common/ configuration first, then spin-specific overrides (spin-gnome or spin-mate).
# @note Hook lexicographical order runs 0100-ordnance-common before 0200-ordnance-{gnome,mate}.
cp -a "${BUILDER_DIR}/common/." config/
cp -a "${BUILDER_DIR}/spin-${SPIN}/." config/

# @brief Adapt hook locations for Ubuntu live-build 3.x (config/hooks/*.chroot) vs Debian live-build 4+ (config/hooks/live/*.hook.chroot).
# @warning Ubuntu 24.04 ships live-build 3.0~a57, which ignores config/hooks/live/ subdirectories unless hooks live in config/hooks/*.chroot.
LB_VER="$(lb --version 2>/dev/null | head -n1 || true)"
echo "==> Detected live-build version: ${LB_VER:-unknown}"
if [[ "${LB_VER}" == 3.* ]] && [[ -d config/hooks/live ]]; then
  for hook in config/hooks/live/*.hook.chroot; do
    [[ -f "${hook}" ]] || continue
    base="$(basename "${hook}" .hook.chroot)"
    cp -a "${hook}" "config/hooks/${base}.chroot"
    chmod +x "config/hooks/${base}.chroot"
  done
  rm -rf config/hooks/live
fi

# @brief Stage 4: Stage locally built amd64/all .deb packages into /opt/ordnance/local-apt and index with dpkg-scanpackages.
# @note Staging inside includes.chroot avoids live-build 3.x unsigned file:/root/packages APT errors in Ubuntu 24.04;
#       0100-ordnance-common.hook.chroot installs all 7 packages via apt-get and removes /opt/ordnance/local-apt before SquashFS.
LOCAL_APT_DIR="config/includes.chroot/opt/ordnance/local-apt"
mkdir -p "${LOCAL_APT_DIR}"
STAGED_DEBS=0
for pattern in "${DIST_DIR}/debs/*_amd64.deb" "${DIST_DIR}/debs/*_all.deb"; do
  for deb in ${pattern}; do
    [[ -f "${deb}" ]] || continue
    cp -v "${deb}" "${LOCAL_APT_DIR}/"
    STAGED_DEBS=$((STAGED_DEBS + 1))
  done
done
if (( STAGED_DEBS == 0 )); then
  echo "error: no *_amd64.deb or *_all.deb packages found in ${DIST_DIR}/debs/ (run 'make deb-packages' first)" >&2
  exit 1
fi
if command -v dpkg-scanpackages >/dev/null 2>&1; then
  (cd "${LOCAL_APT_DIR}" && dpkg-scanpackages . /dev/null | gzip -9c > Packages.gz)
  echo "==> Indexed ${STAGED_DEBS} local OrdnanceOS .deb packages in ${LOCAL_APT_DIR}/Packages.gz"
else
  echo "==> Staged ${STAGED_DEBS} local OrdnanceOS .deb packages in ${LOCAL_APT_DIR}"
fi

# @brief Stage 5: Inject starter Ordnancefile profiles, ecosystem.env manifest, and vendored sister repos into live rootfs.
# @note Strips .git metadata from staged vendor/ repos to minimize SquashFS footprint.
mkdir -p config/includes.chroot/etc/ordnance/profiles config/includes.chroot/opt/ordnance/src
cp -v "${REPO_ROOT}/profiles/"*.Ordnancefile config/includes.chroot/etc/ordnance/profiles/
cp -v "${REPO_ROOT}/ecosystem.env" config/includes.chroot/etc/ordnance/ecosystem.env

for repo in OrdnanceMesh OrdnanceComms OrdnanceDoctrine KiloCW aegis-hf; do
  if [[ -d "${REPO_ROOT}/vendor/${repo}" ]]; then
    echo "==> Staging vendored sister repo: ${repo}"
    cp -a "${REPO_ROOT}/vendor/${repo}" "config/includes.chroot/opt/ordnance/src/${repo}"
    rm -rf "config/includes.chroot/opt/ordnance/src/${repo}/.git"
  fi
done

# @brief Stage 6: Execute live-build (`lb build`) with build.log tee, verify output ISO and El Torito boot records, and write SHA-256 manifest.
# @warning Requires root privileges (sudo) for chroot mounts, debootstrap, and SquashFS image creation.
echo "==> Building OrdnanceOS-${VERSION}-${SPIN} ISO (SquashFS: ${MKSQUASHFS_OPTIONS})..."
echo "==> Build log: ${BUILD_LOG}"
: > "${BUILD_LOG}"
sudo \
  DEBIAN_FRONTEND=noninteractive \
  DEBCONF_NONINTERACTIVE_SEEN=true \
  MKSQUASHFS_OPTIONS="${MKSQUASHFS_OPTIONS}" \
  lb build 2>&1 | tee "${BUILD_LOG}"

echo "==> Post-build disk usage:"
df -h "${WORK_DIR}" "${DIST_DIR}" || true

ISO_SRC=""
for candidate in binary.iso live-image-amd64.hybrid.iso binary.hybrid.iso ubuntu-*-amd64.iso *.iso; do
  if [[ -f "${candidate}" ]]; then
    ISO_SRC="${candidate}"
    break
  fi
done
if [[ -z "${ISO_SRC}" ]]; then
  echo "error: live-build completed without producing an .iso file in ${WORK_DIR}" >&2
  ls -la "${WORK_DIR}" >&2
  exit 1
fi

ISO_OUT="${DIST_DIR}/ordnanceos-${SPIN}-amd64.iso"
mv -v "${ISO_SRC}" "${ISO_OUT}"

# @brief Verify output ISO is non-empty and exposes valid El Torito boot records via xorriso.
if [[ ! -s "${ISO_OUT}" ]]; then
  echo "error: produced ISO is empty: ${ISO_OUT}" >&2
  exit 1
fi
if command -v xorriso >/dev/null 2>&1; then
  echo "==> Verifying El Torito boot records on ${ISO_OUT}..."
  EL_TORITO="$(xorriso -indev "${ISO_OUT}" -report_el_torito plain 2>&1)"
  printf '%s\n' "${EL_TORITO}"
  if ! grep -Eiq 'El Torito boot img|Boot record' <<< "${EL_TORITO}"; then
    echo "error: ${ISO_OUT} is missing valid El Torito boot records" >&2
    exit 1
  fi
fi

(cd "${DIST_DIR}" && sha256sum "$(basename "${ISO_OUT}")" > "$(basename "${ISO_OUT}").sha256")
ISO_MB=$(( $(stat -c%s "${ISO_OUT}" 2>/dev/null || stat -f%z "${ISO_OUT}") / 1024 / 1024 ))
echo "==> Build complete: ${ISO_OUT} (${ISO_MB} MiB)"
