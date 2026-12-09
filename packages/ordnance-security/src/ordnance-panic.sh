#!/usr/bin/env bash
#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: ordnance-panic.sh
# @description: Field cryptographic erasure script executing EMCON SILENT broadcast, cache/swap flush, LUKS2 keyslot destruction (`cryptsetup luksErase`), and immediate kernel sysrq poweroff.
# @andMore: Package ordnance-security (repo kilodelta8/OrdnanceOS); installed to /usr/sbin/ordnance-panic; broadcasts EMCON SILENT over /run/ordnance/ctl.sock via ordnance-ctl; strictly defaults to --dry-run unless --confirm-erase is explicitly passed; GPLv3.
#==========================================
# @brief Field cryptographic erasure (LUKS2 header keyslot wipe) with mandatory safety guard.
# @note Execution sequence under `--confirm-erase`:
#       - Step 1: Broadcast EMCON SILENT (`ordnance.sys.emcon`) via `ordnance-ctl` (`ctl.sock`)
#                 and enforce `rfkill block all`.
#       - Step 2: Flush dirty filesystem buffers (`sync`), drop page/inode/dentry caches
#                 (`/proc/sys/vm/drop_caches`), and disable swap (`swapoff -a`).
#       - Step 3: Destroy all LUKS2 volume keyslots instantaneously via
#                 `cryptsetup luksErase --batch-mode <TARGET_DEVICE>`.
#       - Step 4: Trigger immediate kernel sysrq poweroff (`/proc/sysrq-trigger` -> `o`)
#                 with `poweroff -f` fallback.
# @warning SAFETY: Defaults to `--dry-run` unless `--confirm-erase` is explicitly supplied,
#          so development workstations and CI runners can NEVER be wiped accidentally.
# License: GPLv3
set -euo pipefail

# Default configuration: non-destructive dry-run enabled until `--confirm-erase` is passed.
DRY_RUN=1
CONFIRM_ERASE=0
TARGET_DEVICE=""
IPC_DIR="/run/ordnance"
CONFIG_FILE="/etc/ordnance/panic.conf"
ORDNANCE_CTL="${ORDNANCE_CTL:-ordnance-ctl}"

# @brief Print CLI usage help detailing `--dry-run` vs `--confirm-erase` behavior.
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

# @brief Write a prefixed status or diagnostic line to stderr.
# @param $* Message text.
log() {
  printf '[ordnance-panic] %s\n' "$*" >&2
}

# Parse command-line arguments.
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

# Load optional /etc/ordnance/panic.conf if TARGET_DEVICE was not supplied on the CLI.
if [[ -z "$TARGET_DEVICE" && -f "$CONFIG_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$CONFIG_FILE"
  TARGET_DEVICE="${TARGET_LUKS_DEVICE:-}"
fi

# Auto-detect first crypto_LUKS device via blkid if still unset.
if [[ -z "$TARGET_DEVICE" ]] && command -v blkid >/dev/null 2>&1; then
  TARGET_DEVICE="$(blkid -t TYPE=crypto_LUKS -o device 2>/dev/null | head -n 1 || true)"
fi

# In --dry-run, simulate a target placeholder if no LUKS device exists on a dev workstation;
# in live mode, abort immediately rather than guessing a block device.
if [[ -z "$TARGET_DEVICE" ]]; then
  if [[ "$DRY_RUN" == "1" ]]; then
    TARGET_DEVICE="/dev/disk/by-label/ORDNANCE_LUKS_DRYRUN"
    log "Pre-flight: no LUKS block device detected on host; using simulated target ${TARGET_DEVICE}"
  else
    log "FATAL: No TARGET_LUKS_DEVICE specified or detected. Aborting live erasure."
    exit 1
  fi
fi

# Pre-flight validation: verify cryptsetup availability and target block device integrity.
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

# Step 1: Broadcast EMCON SILENT over OrdnanceBus (`ctl.sock`) + hardware rfkill fallback.
if command -v "$ORDNANCE_CTL" >/dev/null 2>&1 && [[ -S "${IPC_DIR}/ctl.sock" ]]; then
  log "Step 1: Broadcasting EMCON SILENT via ${ORDNANCE_CTL} (${IPC_DIR}/ctl.sock)"
  "$ORDNANCE_CTL" --ipc-dir "$IPC_DIR" emcon silent --reason "PANIC_ERASE" >/dev/null || \
    log "warning: ordnance-ctl emcon silent failed"
elif [[ "$DRY_RUN" == "1" ]]; then
  log "Step 1 [DRY-RUN]: Would broadcast ordnance.sys.emcon (SILENT) via ${ORDNANCE_CTL} --ipc-dir ${IPC_DIR} emcon silent --reason PANIC_ERASE"
elif command -v ordnance-emcon >/dev/null 2>&1; then
  ordnance-emcon enable --level silent || true
fi

# Safe dry-run exit: log all four planned erasure phases without touching disk or power state.
if [[ "$DRY_RUN" == "1" ]]; then
  log "Step 1 [DRY-RUN]: rfkill block all"
  log "Step 2 [DRY-RUN]: sync && echo 3 > /proc/sys/vm/drop_caches && swapoff -a"
  log "Step 3 [DRY-RUN]: cryptsetup luksErase --batch-mode ${TARGET_DEVICE}"
  log "Step 4 [DRY-RUN]: echo 1 > /proc/sys/kernel/sysrq && echo o > /proc/sysrq-trigger"
  log "DRY-RUN COMPLETE: zero block devices modified."
  exit 0
fi

# Extra safety guard: refuse live erasure unless CONFIRM_ERASE == 1 was explicitly set.
if [[ "$CONFIRM_ERASE" != "1" ]]; then
  log "Refusing live erase without --confirm-erase."
  exit 2
fi

# Live Step 1: Kill all wireless transmitters immediately.
log "Step 1: Enforcing rfkill block all"
command -v rfkill >/dev/null 2>&1 && rfkill block all || true

# Live Step 2: Flush page caches and disable swap to minimize key/plaintext residency in RAM.
log "Step 2: Flushing filesystem caches and disabling swap"
sync || true
if [[ -w /proc/sys/vm/drop_caches ]]; then
  echo 3 > /proc/sys/vm/drop_caches || true
fi
swapoff -a 2>/dev/null || true

# Live Step 3: Irreversibly wipe all LUKS2 keyslots from the target volume header.
log "Step 3: Executing instantaneous LUKS2 header keyslot wipe on ${TARGET_DEVICE}"
cryptsetup luksErase --batch-mode "$TARGET_DEVICE"

# Live Step 4: Force immediate kernel poweroff via sysrq trigger (avoiding userspace hang).
log "Step 4: Triggering immediate kernel sysrq poweroff"
if [[ -w /proc/sys/kernel/sysrq ]]; then
  echo 1 > /proc/sys/kernel/sysrq || true
fi
if [[ -w /proc/sysrq-trigger ]]; then
  echo o > /proc/sysrq-trigger
fi
poweroff -f
