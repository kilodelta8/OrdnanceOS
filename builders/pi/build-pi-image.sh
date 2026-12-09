#!/usr/bin/env bash
#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: build-pi-image.sh
# @description: Host orchestration script that clones RPi-Distro/pi-gen (arm64 branch), injects the custom stage-ordnance build stage and local artifacts, executes Dockerized cross-compilation, and exports ordnanceos-pi5-arm64.img.xz with SHA-256 checksum.
# @andMore: Suppresses intermediate EXPORT_IMAGE markers in stage2/stage4/stage5 so only stage-ordnance exports the final xz level-9 image. Requires Docker and binfmt_misc ARM64 emulation on x86_64 hosts. Licensed under GNU GPLv3.
#==========================================
set -euo pipefail

# @brief Stage 1: Resolve repository, pi-gen work tree, and dist output paths.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PI_DIR="${REPO_ROOT}/builders/pi"
WORK_DIR="${PI_DIR}/work/pi-gen"
DIST_DIR="${REPO_ROOT}/dist"
VERSION="${ORDNANCE_VERSION:-0.1.0}"

mkdir -p "${PI_DIR}/work" "${DIST_DIR}"

# @brief Stage 2: Clone upstream RPi-Distro/pi-gen (arm64) if not already cached in work/pi-gen.
if [[ ! -d "${WORK_DIR}" ]]; then
  echo "==> Cloning RPi-Distro/pi-gen (arm64 branch)..."
  git clone --depth 1 --branch arm64 https://github.com/RPi-Distro/pi-gen.git "${WORK_DIR}"
fi

# @brief Stage 3: Copy pi-gen config and inject clean stage-ordnance directory.
cp -v "${PI_DIR}/config" "${WORK_DIR}/config"
rm -rf "${WORK_DIR}/stage-ordnance"
cp -a "${PI_DIR}/stage-ordnance" "${WORK_DIR}/stage-ordnance"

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

for repo in OrdnanceMesh OrdnanceComms OrdnanceDoctrine KiloCW; do
  if [[ -d "${REPO_ROOT}/vendor/${repo}" ]]; then
    cp -a "${REPO_ROOT}/vendor/${repo}" "${WORK_DIR}/stage-ordnance/files/src/${repo}"
    rm -rf "${WORK_DIR}/stage-ordnance/files/src/${repo}/.git"
  fi
done

# @brief Stage 5: Strip intermediate image export triggers so pi-gen exports solely after stage-ordnance completes.
# @warning Required to avoid wasting disk/CPU exporting stock Raspberry Pi OS images before OrdnanceOS customization.
for st in stage2 stage4 stage5; do
  rm -f "${WORK_DIR}/${st}/EXPORT_IMAGE" "${WORK_DIR}/${st}/EXPORT_NOOBS"
done

# @brief Stage 6: Run Dockerized pi-gen build and relocate final .img.xz + SHA-256 checksum into dist/.
cd "${WORK_DIR}"
echo "==> Running pi-gen build via ./build-docker.sh (xz level-9 compression)..."
./build-docker.sh

for img in deploy/*.img.xz; do
  [[ -f "$img" ]] || continue
  OUT="${DIST_DIR}/ordnanceos-pi5-arm64.img.xz"
  cp -v "$img" "$OUT"
  (cd "${DIST_DIR}" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")
  echo "==> Built: ${OUT}"
done
