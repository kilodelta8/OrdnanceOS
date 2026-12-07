#!/usr/bin/env bash
# Build OrdnanceOS Pi (ARM64) image using upstream RPi-Distro/pi-gen (arm64 branch).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PI_DIR="${REPO_ROOT}/builders/pi"
WORK_DIR="${PI_DIR}/work/pi-gen"
DIST_DIR="${REPO_ROOT}/dist"
VERSION="${ORDNANCE_VERSION:-0.1.0}"

mkdir -p "${PI_DIR}/work" "${DIST_DIR}"

if [[ ! -d "${WORK_DIR}" ]]; then
  echo "==> Cloning RPi-Distro/pi-gen (arm64 branch)..."
  git clone --depth 1 --branch arm64 https://github.com/RPi-Distro/pi-gen.git "${WORK_DIR}"
fi

cp -v "${PI_DIR}/config" "${WORK_DIR}/config"
rm -rf "${WORK_DIR}/stage-ordnance"
cp -a "${PI_DIR}/stage-ordnance" "${WORK_DIR}/stage-ordnance"

# Stage locally compiled .deb packages, starter profiles, ecosystem.env, and vendored sister repos
mkdir -p \
  "${WORK_DIR}/stage-ordnance/files/debs" \
  "${WORK_DIR}/stage-ordnance/files/profiles" \
  "${WORK_DIR}/stage-ordnance/files/src"
if compgen -G "${DIST_DIR}/debs/*.deb" >/dev/null; then
  cp -v "${DIST_DIR}/debs/"*.deb "${WORK_DIR}/stage-ordnance/files/debs/"
fi
cp -v "${REPO_ROOT}/profiles/"*.Ordnancefile "${WORK_DIR}/stage-ordnance/files/profiles/"
cp -v "${REPO_ROOT}/ecosystem.env" "${WORK_DIR}/stage-ordnance/files/ecosystem.env"

for repo in OrdnanceMesh OrdnanceComms OrdnanceDoctrine KiloCW; do
  if [[ -d "${REPO_ROOT}/vendor/${repo}" ]]; then
    cp -a "${REPO_ROOT}/vendor/${repo}" "${WORK_DIR}/stage-ordnance/files/src/${repo}"
    rm -rf "${WORK_DIR}/stage-ordnance/files/src/${repo}/.git"
  fi
done

# Skip intermediate image exports in stage2, stage4, and stage5 so only stage-ordnance exports
for st in stage2 stage4 stage5; do
  rm -f "${WORK_DIR}/${st}/EXPORT_IMAGE" "${WORK_DIR}/${st}/EXPORT_NOOBS"
done

cd "${WORK_DIR}"
echo "==> Running pi-gen build via ./build-docker.sh (xz level-9 compression)..."
./build-docker.sh

for img in deploy/*.img.xz; do
  [[ -f "$img" ]] || continue
  OUT="${DIST_DIR}/OrdnanceOS-${VERSION}-pi-arm64.img.xz"
  cp -v "$img" "$OUT"
  (cd "${DIST_DIR}" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")
  echo "==> Built: ${OUT}"
done
