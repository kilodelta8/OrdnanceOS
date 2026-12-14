#!/usr/bin/env bash
#==========================================
# @author: John S. Durham
# @date: 2026-12-14
# @file: sync-ecosystem.sh
# @description: Clones or shallow-updates the five pinned OrdnanceOS upstream sister repositories (OrdnanceMesh, OrdnanceComms, OrdnanceDoctrine, KiloCW, aegis-hf) into the .gitignored vendor/ directory.
# @andMore: Reads repository URLs and refs from ecosystem.env. Supports --offline cache verification for air-gapped build hosts, --only selective sync, and --dry-run planning. Licensed under GNU GPLv3.
#==========================================
set -euo pipefail

# @brief Resolve repository paths and default CLI option flags.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFEST="${REPO_ROOT}/ecosystem.env"
VENDOR_DIR="${REPO_ROOT}/vendor"
DRY_RUN=0
OFFLINE=0
ONLY=""

# @brief Print CLI usage help and supported option flags.
usage() {
  cat <<'EOF'
Usage: scripts/sync-ecosystem.sh [options]

Options:
  --only <name>   Sync only one repo (OrdnanceMesh|OrdnanceComms|OrdnanceDoctrine|KiloCW|aegis-hf)
  --vendor <dir>  Destination vendor directory (default: ./vendor)
  --offline       Verify cached checkouts in vendor/ without network access
  --dry-run       Show planned git clone/fetch operations without running them
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --only) ONLY="${2:-}"; shift 2 ;;
    --vendor) VENDOR_DIR="${2:-}"; shift 2 ;;
    --offline) OFFLINE=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

# @brief Load pinned sister repository URLs and Git refs from ecosystem.env.
# shellcheck disable=SC1090
source "$MANIFEST"

# @brief Synchronize or offline-verify a single upstream sister repository into VENDOR_DIR.
# @param $1 Logical repository name (OrdnanceMesh|OrdnanceComms|OrdnanceDoctrine|KiloCW|aegis-hf).
# @param $2 Upstream Git remote URL.
# @param $3 Pinned branch, tag, or commit ref.
# @return 0 on success/skip; 1 if missing in --offline mode or git fetch/clone fails.
sync_repo() {
  local name="$1"
  local url="$2"
  local ref="$3"

  if [[ -n "$ONLY" && "$ONLY" != "$name" ]]; then
    return 0
  fi

  local dest="${VENDOR_DIR}/${name}"
  if [[ "$OFFLINE" == "1" ]]; then
    if [[ -d "${dest}/.git" ]]; then
      echo "[sync-ecosystem] [OK] Cached offline checkout present: ${dest}"
      return 0
    else
      echo "[sync-ecosystem] [MISSING] ${dest} not cached (run without --offline while online)" >&2
      return 1
    fi
  fi

  if [[ "$DRY_RUN" == "1" ]]; then
    echo "[sync-ecosystem] DRY-RUN: sync ${name} (${url} @ ${ref}) -> ${dest}"
    return 0
  fi

  mkdir -p "$VENDOR_DIR"
  if [[ -d "${dest}/.git" ]]; then
    echo "[sync-ecosystem] Updating ${name} (${ref}) in ${dest}..."
    git -C "$dest" fetch --depth 1 origin "$ref"
    git -C "$dest" checkout -B "$ref" FETCH_HEAD
  else
    echo "[sync-ecosystem] Cloning ${name} (${url} @ ${ref}) -> ${dest}..."
    git clone --depth 1 --branch "$ref" "$url" "$dest"
  fi
}

sync_repo "OrdnanceMesh" "$ORDNANCEMESH_REPO" "$ORDNANCEMESH_REF"
sync_repo "OrdnanceComms" "$ORDNANCECOMMS_REPO" "$ORDNANCECOMMS_REF"
sync_repo "OrdnanceDoctrine" "$ORDNANCEDOCTRINE_REPO" "$ORDNANCEDOCTRINE_REF"
sync_repo "KiloCW" "$KILOCW_REPO" "$KILOCW_REF"
sync_repo "aegis-hf" "$AEGISHF_REPO" "$AEGISHF_REF"

echo "[sync-ecosystem] Done."
