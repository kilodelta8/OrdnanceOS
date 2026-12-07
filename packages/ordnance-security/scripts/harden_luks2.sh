#!/usr/bin/env bash
# harden_luks2.sh — Configure field-grade LUKS2 (argon2id + AES-XTS-Plain64 512-bit)
# and back up the encrypted LUKS2 header to an external operator recovery medium.
# License: GPLv3
set -euo pipefail

DEVICE=""
BACKUP_DIR=""
MODE="harden-existing"  # harden-existing | format-new
DRY_RUN=1

usage() {
  cat <<'EOF'
Usage: harden_luks2.sh --device <BLOCK_DEV> --backup-dir <EXTERNAL_MOUNT> [options]

Options:
  --device <DEV>        Target block device (e.g., /dev/nvme0n1p3)
  --backup-dir <DIR>    External recovery medium directory for LUKS2 header backup
  --format-new          Initialize a brand-new LUKS2 volume (DESTRUCTIVE on target)
  --harden-existing     Upgrade PBKDF to argon2id on existing LUKS2 volume (default)
  --dry-run             Print planned cryptsetup commands without mutating disk (default)
  --apply               Execute cryptsetup operations live
EOF
}

log() {
  printf '[harden-luks2] %s\n' "$*" >&2
}

run_cmd() {
  if [[ "$DRY_RUN" == "1" ]]; then
    log "DRY-RUN: $*"
    return 0
  fi
  "$@"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --device) DEVICE="${2:-}"; shift 2 ;;
    --backup-dir) BACKUP_DIR="${2:-}"; shift 2 ;;
    --format-new) MODE="format-new"; shift ;;
    --harden-existing) MODE="harden-existing"; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --apply) DRY_RUN=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) log "Unknown option: $1"; usage >&2; exit 2 ;;
  esac
done

if [[ -z "$DEVICE" || -z "$BACKUP_DIR" ]]; then
  log "error: --device and --backup-dir are required."
  usage >&2
  exit 2
fi

if [[ "$DRY_RUN" == "0" ]]; then
  command -v cryptsetup >/dev/null 2>&1 || { log "error: cryptsetup not installed"; exit 1; }
  [[ -b "$DEVICE" ]] || { log "error: $DEVICE is not a block device"; exit 1; }
  [[ -d "$BACKUP_DIR" ]] || { log "error: backup directory $BACKUP_DIR does not exist"; exit 1; }
fi

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEV_TAG="$(basename "$DEVICE")"
HEADER_BACKUP="${BACKUP_DIR}/ordnance-luks2-${DEV_TAG}-${STAMP}.header.img"

if [[ "$MODE" == "format-new" ]]; then
  log "Formatting ${DEVICE} as LUKS2 (cipher=aes-xts-plain64, key-size=512, hash=sha512, pbkdf=argon2id)..."
  run_cmd cryptsetup luksFormat \
    --type luks2 \
    --cipher aes-xts-plain64 \
    --key-size 512 \
    --hash sha512 \
    --pbkdf argon2id \
    --pbkdf-memory 524288 \
    --pbkdf-parallel 4 \
    --iter-time 3000 \
    --use-urandom \
    --verify-passphrase \
    "$DEVICE"
else
  log "Hardening existing LUKS2 volume ${DEVICE} to argon2id..."
  run_cmd cryptsetup convert --type luks2 "$DEVICE"
  run_cmd cryptsetup luksConvertKey \
    --pbkdf argon2id \
    --pbkdf-memory 524288 \
    --pbkdf-parallel 4 \
    --iter-time 3000 \
    "$DEVICE"
fi

log "Backing up encrypted LUKS2 header to external recovery medium: ${HEADER_BACKUP}"
run_cmd cryptsetup luksHeaderBackup "$DEVICE" --header-backup-file "$HEADER_BACKUP"
run_cmd chmod 0600 "$HEADER_BACKUP"

if [[ "$DRY_RUN" == "1" ]]; then
  log "DRY-RUN: sha256sum ${HEADER_BACKUP} > ${HEADER_BACKUP}.sha256"
else
  sha256sum "$HEADER_BACKUP" > "${HEADER_BACKUP}.sha256"
  chmod 0600 "${HEADER_BACKUP}.sha256"
  log "Verified LUKS2 header backup saved to ${HEADER_BACKUP} (+ .sha256)."
fi
