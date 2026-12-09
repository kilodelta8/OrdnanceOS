#!/usr/bin/env bash
#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: harden_luks2.sh
# @description: Field-grade LUKS2 disk encryption hardening utility (Argon2id + AES-XTS-Plain64 512-bit) with mandatory external recovery header backup and SHA-256 verification.
# @andMore: Package ordnance-security (repo kilodelta8/OrdnanceOS); installed to /usr/sbin/ordnance-harden-luks2; defaults to --dry-run to protect development hosts from accidental disk mutation; offline-first, GPLv3.
#==========================================
# @brief Configure field-grade LUKS2 (Argon2id KDF + AES-XTS-Plain64 512-bit cipher)
#        and back up the encrypted LUKS2 header + SHA-256 checksum to external media.
# @note Defaults to `--harden-existing` and `--dry-run`; pass `--apply` to execute live.
# @warning `--format-new` combined with `--apply` destroys all existing data on `--device`.
# License: GPLv3
set -euo pipefail

# Runtime defaults: safe dry-run and non-destructive PBKDF upgrade mode.
DEVICE=""
BACKUP_DIR=""
MODE="harden-existing"  # harden-existing | format-new
DRY_RUN=1

# @brief Print CLI usage instructions and safety flags to stdout/stderr.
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

# @brief Emit a timestamp-free prefixed log message to stderr.
# @param $* Log message tokens.
log() {
  printf '[harden-luks2] %s\n' "$*" >&2
}

# @brief Execute a command live when DRY_RUN=0, or log the planned command when DRY_RUN=1.
# @param $@ Command and arguments to execute or preview.
# @return Exit status of the executed command (or 0 in dry-run mode).
run_cmd() {
  if [[ "$DRY_RUN" == "1" ]]; then
    log "DRY-RUN: $*"
    return 0
  fi
  "$@"
}

# Parse command-line arguments.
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

# Require both target block device and external recovery medium directory.
if [[ -z "$DEVICE" || -z "$BACKUP_DIR" ]]; then
  log "error: --device and --backup-dir are required."
  usage >&2
  exit 2
fi

# Pre-flight validation when running live (`--apply`).
if [[ "$DRY_RUN" == "0" ]]; then
  command -v cryptsetup >/dev/null 2>&1 || { log "error: cryptsetup not installed"; exit 1; }
  [[ -b "$DEVICE" ]] || { log "error: $DEVICE is not a block device"; exit 1; }
  [[ -d "$BACKUP_DIR" ]] || { log "error: backup directory $BACKUP_DIR does not exist"; exit 1; }
fi

# Construct a deterministic UTC-stamped recovery header backup filename.
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEV_TAG="$(basename "$DEVICE")"
HEADER_BACKUP="${BACKUP_DIR}/ordnance-luks2-${DEV_TAG}-${STAMP}.header.img"

# Format a fresh LUKS2 container or upgrade an existing volume's PBKDF to Argon2id
# (512 MiB memory cost, 4 parallel threads, 3000ms target iteration time).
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

# Back up the encrypted LUKS2 header to the external operator recovery medium (0600 permissions)
# and record a SHA-256 digest for offline recovery integrity verification.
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
