#!/usr/bin/env bash
# ordnance-panic.sh — Field cryptographic erasure (LUKS2 header keyslot wipe)
#
# SAFETY: Defaults to --dry-run unless --confirm-erase is explicitly supplied,
#         so development workstations can NEVER be wiped accidentally.
# License: GPLv3
set -euo pipefail

DRY_RUN=1
CONFIRM_ERASE=0
TARGET_DEVICE=""
IPC_DIR="/run/ordnance"
CONFIG_FILE="/etc/ordnance/panic.conf"
ORDNANCE_CTL="${ORDNANCE_CTL:-ordnance-ctl}"

usage() {
  cat <<'EOF'
Usage: ordnance-panic [--device <LUKS_DEV>] [--ipc-dir <DIR>] [--dry-run | --confirm-erase]

Options:
  --device <DEV>    Target LUKS2 block device (or set TARGET_LUKS_DEVICE in /etc/ordnance/panic.conf)
  --ipc-dir <DIR>   OrdnanceBus IPC directory (default: /run/ordnance)
  --dry-run         Safe verification mode (default); executes pre-flight checks and EMCON
                    broadcast without touching any block device or powering off.
  --confirm-erase   LIVE DESTRUCTIVE MODE: broadcasts EMCON SILENT, blocks RF, flushes
                    caches/swap, executes `cryptsetup luksErase --batch-mode`, and triggers
                    immediate kernel sysrq poweroff.
EOF
}

log() {
  printf '[ordnance-panic] %s\n' "$*" >&2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --device) TARGET_DEVICE="${2:-}"; shift 2 ;;
    --ipc-dir) IPC_DIR="${2:-/run/ordnance}"; shift 2 ;;
    --dry-run) DRY_RUN=1; CONFIRM_ERASE=0; shift ;;
    --confirm-erase) DRY_RUN=0; CONFIRM_ERASE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) log "Unknown argument: $1"; usage >&2; exit 2 ;;
  esac
done

# Load optional /etc/ordnance/panic.conf if TARGET_DEVICE was not supplied
if [[ -z "$TARGET_DEVICE" && -f "$CONFIG_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$CONFIG_FILE"
  TARGET_DEVICE="${TARGET_LUKS_DEVICE:-}"
fi

# Auto-detect first crypto_LUKS device via blkid if still unset
if [[ -z "$TARGET_DEVICE" ]] && command -v blkid >/dev/null 2>&1; then
  TARGET_DEVICE="$(blkid -t TYPE=crypto_LUKS -o device 2>/dev/null | head -n 1 || true)"
fi

if [[ -z "$TARGET_DEVICE" ]]; then
  if [[ "$DRY_RUN" == "1" ]]; then
    TARGET_DEVICE="/dev/disk/by-label/ORDNANCE_LUKS_DRYRUN"
    log "Pre-flight: no LUKS block device detected on host; using simulated target ${TARGET_DEVICE}"
  else
    log "FATAL: No TARGET_LUKS_DEVICE specified or detected. Aborting live erasure."
    exit 1
  fi
fi

# Pre-flight validation
log "Pre-flight: mode=$([[ "$DRY_RUN" == "1" ]] && echo 'DRY-RUN' || echo 'LIVE-ERASE') target=${TARGET_DEVICE} ipc_dir=${IPC_DIR}"
if command -v cryptsetup >/dev/null 2>&1; then
  log "Pre-flight: cryptsetup binary found at $(command -v cryptsetup)"
else
  if [[ "$DRY_RUN" == "1" ]]; then
    log "Pre-flight: cryptsetup not installed on this dev host (OK in --dry-run)"
  else
    log "FATAL: cryptsetup not installed; cannot perform luksErase."
    exit 1
  fi
fi

if [[ "$DRY_RUN" == "0" && ! -b "$TARGET_DEVICE" ]]; then
  log "FATAL: target ${TARGET_DEVICE} is not a valid block device."
  exit 1
fi

# Step 1: Broadcast EMCON SILENT over OrdnanceBus + hardware rfkill
if command -v "$ORDNANCE_CTL" >/dev/null 2>&1 && [[ -S "${IPC_DIR}/ctl.sock" ]]; then
  log "Step 1: Broadcasting EMCON SILENT via ${ORDNANCE_CTL} (${IPC_DIR}/ctl.sock)"
  "$ORDNANCE_CTL" --ipc-dir "$IPC_DIR" emcon silent --reason "PANIC_ERASE" >/dev/null || \
    log "warning: ordnance-ctl emcon silent failed"
elif [[ "$DRY_RUN" == "1" ]]; then
  log "Step 1 [DRY-RUN]: Would broadcast ordnance.sys.emcon (SILENT) via ${ORDNANCE_CTL} --ipc-dir ${IPC_DIR} emcon silent --reason PANIC_ERASE"
elif command -v ordnance-emcon >/dev/null 2>&1; then
  ordnance-emcon enable --level silent || true
fi

if [[ "$DRY_RUN" == "1" ]]; then
  log "Step 1 [DRY-RUN]: rfkill block all"
  log "Step 2 [DRY-RUN]: sync && echo 3 > /proc/sys/vm/drop_caches && swapoff -a"
  log "Step 3 [DRY-RUN]: cryptsetup luksErase --batch-mode ${TARGET_DEVICE}"
  log "Step 4 [DRY-RUN]: echo 1 > /proc/sys/kernel/sysrq && echo o > /proc/sysrq-trigger"
  log "DRY-RUN COMPLETE: zero block devices modified."
  exit 0
fi

# Extra safety guard: require CONFIRM_ERASE == 1
if [[ "$CONFIRM_ERASE" != "1" ]]; then
  log "Refusing live erase without --confirm-erase."
  exit 2
fi

log "Step 1: Enforcing rfkill block all"
command -v rfkill >/dev/null 2>&1 && rfkill block all || true

log "Step 2: Flushing filesystem caches and disabling swap"
sync || true
if [[ -w /proc/sys/vm/drop_caches ]]; then
  echo 3 > /proc/sys/vm/drop_caches || true
fi
swapoff -a 2>/dev/null || true

log "Step 3: Executing instantaneous LUKS2 header keyslot wipe on ${TARGET_DEVICE}"
cryptsetup luksErase --batch-mode "$TARGET_DEVICE"

log "Step 4: Triggering immediate kernel sysrq poweroff"
if [[ -w /proc/sys/kernel/sysrq ]]; then
  echo 1 > /proc/sys/kernel/sysrq || true
fi
if [[ -w /proc/sysrq-trigger ]]; then
  echo o > /proc/sysrq-trigger
fi
poweroff -f
