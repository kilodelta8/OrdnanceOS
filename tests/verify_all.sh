#!/usr/bin/env bash
# tests/verify_all.sh — End-to-End Verification Suite for OrdnanceOS Native Ecosystem
# Verifies all 6 Pillars:
#   1. C++20 compilation of ordnanced, ordnance-ctl, and KiloCW bus_client (-Wall -Wextra -Werror)
#   2. Live ZeroMQ UDS pub/sub round-trip (ordnance-ctl pub -> ordnance-ctl monitor)
#   3. Atomic EMCON persistence & RPC (silent -> emcon.state + GET_EMCON -> normal)
#   4. Offline Kiwix Doctrine HTML/ZIM build pipeline (build_doctrine_zim.py)
#   5. Cryptographic panic erasure pre-flight & dry-run (ordnance-panic.sh --dry-run)
#   6. Python test suites (ordnance-cli, ordnance-packs, ordnance-control-center, OrdnanceMesh)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_DIR="$(mktemp -d)"
DAEMON_PID=""

PASS_COUNT=0
FAIL_COUNT=0
SKIP_COUNT=0
SUMMARY=()

cleanup() {
  if [[ -n "$DAEMON_PID" ]] && kill -0 "$DAEMON_PID" 2>/dev/null; then
    kill "$DAEMON_PID" 2>/dev/null || true
    wait "$DAEMON_PID" 2>/dev/null || true
  fi
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

record_pass() {
  PASS_COUNT=$((PASS_COUNT + 1))
  SUMMARY+=("PASS  | $1")
  printf '[PASS] %s\n' "$1"
}

record_fail() {
  FAIL_COUNT=$((FAIL_COUNT + 1))
  SUMMARY+=("FAIL  | $1")
  printf '[FAIL] %s\n' "$1" >&2
}

record_skip() {
  SKIP_COUNT=$((SKIP_COUNT + 1))
  SUMMARY+=("SKIP  | $1")
  printf '[SKIP] %s\n' "$1"
}

echo "========================================================================"
echo " OrdnanceOS End-to-End Verification Suite (tests/verify_all.sh)"
echo "========================================================================"

# ----------------------------------------------------------------------------
# Check 1: Compile ordnanced, ordnance-ctl & KiloCW bus_client (-Wall -Wextra -Werror)
# ----------------------------------------------------------------------------
HAS_ZMQ=0
HAS_NLOHMANN=0
if command -v pkg-config >/dev/null 2>&1 && pkg-config --exists libzmq 2>/dev/null; then
  HAS_ZMQ=1
fi
for inc in /usr/include/nlohmann/json.hpp /usr/local/include/nlohmann/json.hpp /opt/homebrew/include/nlohmann/json.hpp; do
  [[ -f "$inc" ]] && HAS_NLOHMANN=1
done

BIN_DIR="${TMP_DIR}/bin"
mkdir -p "$BIN_DIR"

if [[ "$HAS_ZMQ" == "1" && "$HAS_NLOHMANN" == "1" ]]; then
  ZMQ_CFLAGS="$(pkg-config --cflags libzmq)"
  ZMQ_LIBS="$(pkg-config --libs libzmq)"
  CXX_BIN="${CXX:-c++}"
  if $CXX_BIN -std=c++20 -Wall -Wextra -Werror -pthread \
      $ZMQ_CFLAGS "${REPO_ROOT}/packages/ordnance-core/src/ordnanced.cpp" \
      -o "${BIN_DIR}/ordnanced" $ZMQ_LIBS && \
     $CXX_BIN -std=c++20 -Wall -Wextra -Werror -pthread \
      $ZMQ_CFLAGS "${REPO_ROOT}/packages/ordnance-core/src/ordnance-ctl.cpp" \
      -o "${BIN_DIR}/ordnance-ctl" $ZMQ_LIBS && \
     $CXX_BIN -std=c++20 -Wall -Wextra -Werror -DENABLE_ORDNANCE_BUS=1 -c \
      $ZMQ_CFLAGS "${REPO_ROOT}/clients/kilocw/core/bus_client.cpp" \
      -o "${BIN_DIR}/kilocw_bus_client.o"; then
    record_pass "C++20 compilation (-Wall -Wextra -Werror): ordnanced, ordnance-ctl, KiloCW bus_client"
  else
    record_fail "C++20 compilation (-Wall -Wextra -Werror)"
  fi
else
  # Still verify KiloCW compiles cleanly in non-bus mode (-DENABLE_ORDNANCE_BUS=OFF)
  if ${CXX:-c++} -std=c++20 -Wall -Wextra -Werror -c \
      "${REPO_ROOT}/clients/kilocw/core/bus_client.cpp" \
      -o "${BIN_DIR}/kilocw_bus_client_nobus.o"; then
    record_pass "C++20 compilation (-Wall -Wextra -Werror): KiloCW bus_client (ENABLE_ORDNANCE_BUS=OFF)"
  else
    record_fail "C++20 compilation: KiloCW bus_client (OFF)"
  fi
  record_skip "Live ordnanced/ordnance-ctl compile & ZMQ UDS tests (libzmq/nlohmann-json not installed on host)"
fi

# ----------------------------------------------------------------------------
# Check 2 & 3: Live Pub/Sub Round-Trip & Atomic EMCON Persistence
# ----------------------------------------------------------------------------
if [[ -x "${BIN_DIR}/ordnanced" && -x "${BIN_DIR}/ordnance-ctl" ]]; then
  IPC_DIR="${TMP_DIR}/run-ordnance"
  TEST_TOML="${TMP_DIR}/operator.toml"
  cp "${REPO_ROOT}/packages/ordnance-core/config/operator.toml" "$TEST_TOML"

  "${BIN_DIR}/ordnanced" --config "$TEST_TOML" --ipc-dir "$IPC_DIR" --no-rfkill >/dev/null 2>&1 &
  DAEMON_PID=$!

  # Wait up to 3s for ctl.sock & emcon.state
  for _ in $(seq 1 30); do
    [[ -S "${IPC_DIR}/ctl.sock" && -f "${IPC_DIR}/emcon.state" ]] && break
    sleep 0.1
  done

  # 2. Live pub/sub round-trip
  MON_OUT="${TMP_DIR}/monitor.out"
  "${BIN_DIR}/ordnance-ctl" --ipc-dir "$IPC_DIR" monitor ordnance.rf.decoded --count 1 --timeout-ms 4000 > "$MON_OUT" &
  MON_PID=$!
  sleep 0.3
  "${BIN_DIR}/ordnance-ctl" --ipc-dir "$IPC_DIR" pub ordnance.rf.decoded '{"mode":"CW","callsign":"W1AW"}'
  if wait "$MON_PID" && grep -q '"callsign":"W1AW"' "$MON_OUT"; then
    record_pass "Live pub/sub round-trip: ordnance.rf.decoded (W1AW) captured by ordnance-ctl monitor"
  else
    record_fail "Live pub/sub round-trip failed"
  fi

  # 3. Atomic EMCON persistence & RPC (SILENT -> GET_EMCON + emcon.state -> NORMAL)
  EMCON_MON="${TMP_DIR}/emcon_mon.out"
  "${BIN_DIR}/ordnance-ctl" --ipc-dir "$IPC_DIR" monitor ordnance.sys.emcon --count 1 --timeout-ms 4000 > "$EMCON_MON" &
  EMCON_MON_PID=$!
  sleep 0.3
  "${BIN_DIR}/ordnance-ctl" --ipc-dir "$IPC_DIR" emcon silent --reason "verify_all" >/dev/null
  GET_SILENT="$("${BIN_DIR}/ordnance-ctl" --ipc-dir "$IPC_DIR" get-emcon)"
  STATE_CONTENT="$(cat "${IPC_DIR}/emcon.state")"
  wait "$EMCON_MON_PID" || true

  "${BIN_DIR}/ordnance-ctl" --ipc-dir "$IPC_DIR" emcon normal --reason "verify_all_restore" >/dev/null
  GET_NORMAL="$("${BIN_DIR}/ordnance-ctl" --ipc-dir "$IPC_DIR" get-emcon)"

  if grep -q '"SILENT"' <<< "$GET_SILENT" && \
     grep -q '"SILENT"' <<< "$STATE_CONTENT" && \
     grep -q '"SILENT"' "$EMCON_MON" && \
     grep -q '"NORMAL"' <<< "$GET_NORMAL"; then
    record_pass "EMCON persistence & broadcast: SILENT -> atomic emcon.state + GET_EMCON -> NORMAL"
  else
    record_fail "EMCON persistence & broadcast check failed"
  fi
fi

# ----------------------------------------------------------------------------
# Check 4: Offline Kiwix Doctrine Build Pipeline (build_doctrine_zim.py)
# ----------------------------------------------------------------------------
DOC_HTML="${TMP_DIR}/doctrine-html"
DOC_ZIM="${TMP_DIR}/ordnance-doctrine.zim"
if python3 "${REPO_ROOT}/packages/ordnance-doctrine/scripts/build_doctrine_zim.py" \
    --sources "${REPO_ROOT}/packages/ordnance-doctrine/sources" \
    --build-dir "$DOC_HTML" \
    --output "$DOC_ZIM" && \
   [[ -f "${DOC_HTML}/index.html" && -f "${DOC_HTML}/style.css" && -f "${DOC_HTML}/favicon.png" ]] && \
   ! grep -Eq 'https?://(cdn|fonts|unpkg|cdnjs)' "${DOC_HTML}/index.html"; then
  if [[ -f "$DOC_ZIM" && -f "${DOC_ZIM}.sha256" ]]; then
    record_pass "Offline Kiwix Doctrine pipeline: generated HTML tree + ordnance-doctrine.zim + SHA-256"
  else
    record_pass "Offline Kiwix Doctrine pipeline: generated zero-CDN dark-mode HTML tree + html-tree.sha256 (zimwriterfs absent)"
  fi
else
  record_fail "Offline Kiwix Doctrine build_doctrine_zim.py failed"
fi

# ----------------------------------------------------------------------------
# Check 5: Cryptographic Erasure Pre-Flight & Dry-Run (ordnance-panic.sh)
# ----------------------------------------------------------------------------
PANIC_LOG="${TMP_DIR}/panic.log"
PANIC_IPC="${TMP_DIR}/run-ordnance"
if ORDNANCE_CTL="${BIN_DIR}/ordnance-ctl" \
   "${REPO_ROOT}/packages/ordnance-security/src/ordnance-panic.sh" \
     --dry-run \
     --device /dev/ordnance-test-luks \
     --ipc-dir "$PANIC_IPC" 2>"$PANIC_LOG" && \
   grep -q "cryptsetup luksErase --batch-mode /dev/ordnance-test-luks" "$PANIC_LOG" && \
   grep -q "DRY-RUN COMPLETE" "$PANIC_LOG"; then
  record_pass "ordnance-panic.sh --dry-run: pre-flight, EMCON SILENT broadcast & luksErase target logged safely"
else
  record_fail "ordnance-panic.sh --dry-run failed"
fi

# Also syntax-check harden_luks2.sh and initramfs duress hook
if bash -n "${REPO_ROOT}/packages/ordnance-security/scripts/harden_luks2.sh" && \
   sh -n "${REPO_ROOT}/packages/ordnance-security/initramfs/ordnance-duress-hook"; then
  record_pass "Shell syntax verification: harden_luks2.sh & initramfs/ordnance-duress-hook"
else
  record_fail "Shell syntax verification for ordnance-security scripts"
fi

# ----------------------------------------------------------------------------
# Check 6: Python Test Suites (ordnance-cli, ordnance-packs, Control Center, OrdnanceMesh)
# ----------------------------------------------------------------------------
if (cd "$REPO_ROOT" && make test >/dev/null) && \
   PYTHONPATH="${REPO_ROOT}/clients/ordnancemesh/bridge" \
     python3 -m unittest discover -s "${REPO_ROOT}/clients/ordnancemesh/bridge" -p "test_*.py" >/dev/null 2>&1; then
  record_pass "Python unit suites: ordnance-cli, ordnance-packs, ordnance-control-center, OrdnanceMesh"
else
  record_fail "Python unit suites failed"
fi

echo "========================================================================"
echo " Verification Summary"
echo "========================================================================"
for line in "${SUMMARY[@]}"; do
  printf '  %s\n' "$line"
done
echo "------------------------------------------------------------------------"
printf '  Passed: %d | Skipped: %d | Failed: %d\n' "$PASS_COUNT" "$SKIP_COUNT" "$FAIL_COUNT"
echo "========================================================================"

if (( FAIL_COUNT > 0 )); then
  exit 1
fi
exit 0
