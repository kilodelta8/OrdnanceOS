#!/usr/bin/env bash
#==========================================
# @author: John S. Durham
# @date: 2026-12-17
# @file: build-pi-image.sh
# @description: Host orchestration script that clones RPi-Distro/pi-gen (bookworm-arm64 branch), injects stage-ordnance and architecture-matched local artifacts, runs Dockerized ARM64 cross-compilation, and exports ordnanceos-pi5-arm64.img.xz with SHA-256 checksum.
# @andMore: Targets the bookworm-arm64 branch to match RELEASE="bookworm" in builders/pi/config (upstream arm64 tracks Debian trixie). Uses /mnt NVMe scratch space when available, cleans up stale Docker containers and loop mounts via EXIT trap, filters out *_amd64.deb, and fails loudly if deploy/*.img.xz is missing. Licensed under GNU GPLv3.
#==========================================
set -euo pipefail

# @brief Stage 1: Resolve repository, pi-gen work tree (preferring /mnt on CI runners), and dist output paths.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PI_DIR="${REPO_ROOT}/builders/pi"
DIST_DIR="${REPO_ROOT}/dist"
VERSION="${ORDNANCE_VERSION:-0.1.0}"
PIGEN_BRANCH="${PIGEN_BRANCH:-bookworm-arm64}"
CONTAINER_NAME="${CONTAINER_NAME:-pigen_work}"

if [[ -n "${ORDNANCE_PI_WORK_DIR:-}" ]]; then
  WORK_DIR="${ORDNANCE_PI_WORK_DIR}/pi-gen"
elif [[ -d /mnt && -w /mnt ]] && [[ "$(df -BG --output=avail /mnt 2>/dev/null | tail -n1 | tr -dc '0-9')" -ge 25 ]]; then
  WORK_DIR="/mnt/ordnance-pi-work/pi-gen"
else
  WORK_DIR="${PI_DIR}/work/pi-gen"
fi

# @brief EXIT trap cleaning up ephemeral pi-gen Docker containers and settling udev/loop state on exit.
cleanup() {
  docker rm -f "${CONTAINER_NAME}" "${CONTAINER_NAME}_cont" 2>/dev/null || \
    sudo docker rm -f "${CONTAINER_NAME}" "${CONTAINER_NAME}_cont" 2>/dev/null || true
  if command -v udevadm >/dev/null 2>&1; then
    sudo udevadm settle 2>/dev/null || true
  fi
}
trap cleanup EXIT

mkdir -p "$(dirname "${WORK_DIR}")" "${DIST_DIR}"
echo "==> Pi 5 workspace: ${WORK_DIR} (branch: ${PIGEN_BRANCH})"
df -h "$(dirname "${WORK_DIR}")" "${DIST_DIR}" || true

# @brief Verify host ARM64 binfmt_misc handler is active before spawning Dockerized pi-gen on x86_64.
if [[ "$(uname -m)" != "aarch64" && "$(uname -m)" != "arm64" ]]; then
  if command -v update-binfmts >/dev/null 2>&1; then
    sudo update-binfmts --enable qemu-aarch64 2>/dev/null || true
  fi
  if [[ ! -f /proc/sys/fs/binfmt_misc/qemu-aarch64 && ! -f /proc/sys/fs/binfmt_misc/qemu-aarch64-rpi ]]; then
    echo "==> Registering qemu-aarch64 binfmt_misc handler via multiarch/qemu-user-static..."
    sudo docker run --rm --privileged multiarch/qemu-user-static --reset -p yes
  fi
fi

# @brief Stage 2: Clone upstream RPi-Distro/pi-gen (bookworm-arm64) matching RELEASE="bookworm" in builders/pi/config.
# @warning Cloning the default `arm64` branch causes a Debian trixie vs bookworm package list mismatch.
if [[ ! -d "${WORK_DIR}" ]]; then
  echo "==> Cloning RPi-Distro/pi-gen (${PIGEN_BRANCH} branch)..."
  git clone --depth 1 --branch "${PIGEN_BRANCH}" https://github.com/RPi-Distro/pi-gen.git "${WORK_DIR}"
fi

# @brief Stage 3: Copy pi-gen config and inject clean stage-ordnance directory.
cp -v "${PI_DIR}/config" "${WORK_DIR}/config"
rm -rf "${WORK_DIR}/stage-ordnance"
cp -a "${PI_DIR}/stage-ordnance" "${WORK_DIR}/stage-ordnance"
chmod +x "${WORK_DIR}/stage-ordnance/prerun.sh" \
  "${WORK_DIR}/stage-ordnance/01-configure-ordnance/00-run.sh" \
  "${WORK_DIR}/stage-ordnance/02-headless-services/00-run.sh"

# @brief Stage 4: Stage architecture-compatible (.deb: *_all.deb, *_arm64.deb), starter profiles, ecosystem.env, and vendored sister repos into stage-ordnance/files/.
# @note Filters out *_amd64.deb so ARM64 chroot apt-get never fails on architecture mismatch.
#       When no prebuilt ordnance-core_*_arm64.deb is present, stages packages/ordnance-core and assets/branding
#       so 01-configure-ordnance compiles ordnance-core natively inside the ARM64 chroot.
mkdir -p \
  "${WORK_DIR}/stage-ordnance/files/debs" \
  "${WORK_DIR}/stage-ordnance/files/profiles" \
  "${WORK_DIR}/stage-ordnance/files/src"
if compgen -G "${DIST_DIR}/debs/*_all.deb" >/dev/null; then
  cp -v "${DIST_DIR}/debs/"*_all.deb "${WORK_DIR}/stage-ordnance/files/debs/"
fi
if compgen -G "${DIST_DIR}/debs/*_arm64.deb" >/dev/null; then
  cp -v "${DIST_DIR}/debs/"*_arm64.deb "${WORK_DIR}/stage-ordnance/files/debs/"
fi
if ! compgen -G "${WORK_DIR}/stage-ordnance/files/debs/ordnance-core_*_arm64.deb" >/dev/null; then
  echo "==> No prebuilt ordnance-core_*_arm64.deb found; staging source tree for native ARM64 chroot build..."
  mkdir -p "${WORK_DIR}/stage-ordnance/files/ordnance-core-build/packages" "${WORK_DIR}/stage-ordnance/files/ordnance-core-build/assets"
  cp -a "${REPO_ROOT}/packages/ordnance-core" "${WORK_DIR}/stage-ordnance/files/ordnance-core-build/packages/ordnance-core"
  cp -a "${REPO_ROOT}/assets/branding" "${WORK_DIR}/stage-ordnance/files/ordnance-core-build/assets/branding"
fi
cp -v "${REPO_ROOT}/profiles/"*.Ordnancefile "${WORK_DIR}/stage-ordnance/files/profiles/"
cp -v "${REPO_ROOT}/ecosystem.env" "${WORK_DIR}/stage-ordnance/files/ecosystem.env"

for repo in OrdnanceMesh OrdnanceComms OrdnanceDoctrine KiloCW aegis-hf; do
  if [[ -d "${REPO_ROOT}/vendor/${repo}" ]]; then
    cp -a "${REPO_ROOT}/vendor/${repo}" "${WORK_DIR}/stage-ordnance/files/src/${repo}"
    rm -rf "${WORK_DIR}/stage-ordnance/files/src/${repo}/.git"
  fi
done

# @brief Stage 5: Strip intermediate image export triggers so pi-gen exports solely after stage-ordnance completes.
# @warning Avoids wasting runner disk and CPU exporting stock Raspberry Pi OS images before OrdnanceOS customization.
for st in stage2 stage4 stage5; do
  rm -f "${WORK_DIR}/${st}/EXPORT_IMAGE" "${WORK_DIR}/${st}/EXPORT_NOOBS"
done

# @brief Stage 6: Remove any stale container, patch Dockerfile QEMU on x86_64 fallback, run Dockerized pi-gen build, and relocate final .img.xz + SHA-256 into dist/.
cd "${WORK_DIR}"
docker rm -f "${CONTAINER_NAME}" "${CONTAINER_NAME}_cont" 2>/dev/null || \
  sudo docker rm -f "${CONTAINER_NAME}" "${CONTAINER_NAME}_cont" 2>/dev/null || true

# @brief Belt-and-suspenders x86_64 fallback: upgrade qemu-user-static from bookworm-backports to avoid py3compile SIGSEGV (-11) on python3-ufolib2.
# @note Skipped completely on native aarch64/arm64 hosts (such as ubuntu-24.04-arm) where no QEMU emulation is used.
if [[ "$(uname -m)" != "aarch64" && "$(uname -m)" != "arm64" ]] && [[ -f Dockerfile ]] && ! grep -q "bookworm-backports" Dockerfile; then
  echo "==> Non-ARM64 host detected ($(uname -m)); pinning qemu-user-static/bookworm-backports in pi-gen Dockerfile..."
  sed -i 's|apt-get -y update|echo "deb http://deb.debian.org/debian bookworm-backports main" > /etc/apt/sources.list.d/backports.list \&\& apt-get -y update|' Dockerfile
  sed -i 's|qemu-user-static|qemu-user-static/bookworm-backports|' Dockerfile
fi

echo "==> Running pi-gen build via ./build-docker.sh (arch=$(uname -m), branch=${PIGEN_BRANCH}, xz level-9 compression)..."
BUILD_LOG="${DIST_DIR}/ordnanceos-pi5-arm64.build.log"
: > "${BUILD_LOG}"
CONTAINER_NAME="${CONTAINER_NAME}" PRESERVE_CONTAINER=0 CONTINUE=0 sudo -E ./build-docker.sh 2>&1 | tee "${BUILD_LOG}"
echo "==> Post-build disk usage:"
df -h "$(dirname "${WORK_DIR}")" "${DIST_DIR}" || true

IMG_SRC=""
for img in deploy/*.img.xz; do
  if [[ -f "$img" ]]; then
    IMG_SRC="$img"
    break
  fi
done
if [[ -z "${IMG_SRC}" ]]; then
  echo "error: pi-gen completed without producing deploy/*.img.xz in ${WORK_DIR}" >&2
  ls -la deploy/ 2>&1 || true
  exit 1
fi

OUT="${DIST_DIR}/ordnanceos-pi5-arm64.img.xz"
cp -v "${IMG_SRC}" "${OUT}"
(cd "${DIST_DIR}" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")
IMG_MB=$(( $(stat -c%s "${OUT}" 2>/dev/null || stat -f%z "${OUT}") / 1024 / 1024 ))
echo "==> Build complete: ${OUT} (${IMG_MB} MiB)"
