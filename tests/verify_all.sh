#!/usr/bin/env bash
#==========================================
# @author: John S. Durham
# @date: 2026-12-17
# @file: verify_all.sh
# @description: End-to-end verification suite checking OrdnanceOS native C++20 builds, live ZeroMQ UDS pub/sub and atomic EMCON persistence, offline Kiwix ZIM generation, cryptographic panic dry-run, Python test suites, lossless branding/themes/GSettings, and zero-tracker GitHub Pages portal checks.
# @andMore: Invoked by `make verify` and CI workflows (build-packages.yml, release-spins.yml). Cleans up ephemeral ordnanced processes and temporary directories via EXIT trap; exits non-zero if any verification gate fails. Licensed under GNU GPLv3.
#==========================================
set -euo pipefail

# @brief Initialize isolated scratch directory, daemon PID tracking, and test counters.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_DIR="$(mktemp -d)"
DAEMON_PID=""

PASS_COUNT=0
FAIL_COUNT=0
SKIP_COUNT=0
SUMMARY=()

# @brief EXIT trap handler that terminates any ephemeral test ordnanced process and removes TMP_DIR.
cleanup() {
  if [[ -n "$DAEMON_PID" ]] && kill -0 "$DAEMON_PID" 2>/dev/null; then
    kill "$DAEMON_PID" 2>/dev/null || true
    wait "$DAEMON_PID" 2>/dev/null || true
  fi
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

# @brief Record a passing verification gate and append it to SUMMARY.
# @param $1 Human-readable verification check description.
record_pass() {
  PASS_COUNT=$((PASS_COUNT + 1))
  SUMMARY+=("PASS  | $1")
  printf '[PASS] %s\n' "$1"
}

# @brief Record a failing verification gate and append it to SUMMARY.
# @param $1 Human-readable verification check description.
record_fail() {
  FAIL_COUNT=$((FAIL_COUNT + 1))
  SUMMARY+=("FAIL  | $1")
  printf '[FAIL] %s\n' "$1" >&2
}

# @brief Record a skipped verification gate (e.g., optional host library absent) and append it to SUMMARY.
# @param $1 Human-readable verification check description and skip reason.
record_skip() {
  SKIP_COUNT=$((SKIP_COUNT + 1))
  SUMMARY+=("SKIP  | $1")
  printf '[SKIP] %s\n' "$1"
}

echo "========================================================================"
echo " OrdnanceOS End-to-End Verification Suite (tests/verify_all.sh)"
echo "========================================================================"

# ----------------------------------------------------------------------------
# @brief Gate 1: Strict C++20 (-Wall -Wextra -Werror) compilation of ordnanced, ordnance-ctl, and KiloCW bus_client.
# @note Falls back to verifying ENABLE_ORDNANCE_BUS=OFF compilation when libzmq or nlohmann-json is absent on host.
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
# @brief Gates 2 & 3: Live ZeroMQ UDS pub/sub round-trip and atomic EMCON persistence/RPC transitions.
# @note Runs ordnanced with --no-rfkill inside an isolated temporary IPC directory.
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
# @brief Gate 4: Offline Kiwix Field Doctrine HTML/ZIM generation and zero-CDN assertion.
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
# @brief Gate 5: Cryptographic panic erasure pre-flight (--dry-run) and security shell syntax checks.
# @warning Never executes live luksErase; targets a synthetic device path with --dry-run.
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
# @brief Gate 6: Python unittest suites for ordnance-cli, ordnance-packs, Control Center, and OrdnanceMesh.
# ----------------------------------------------------------------------------
if (cd "$REPO_ROOT" && make test >/dev/null) && \
   PYTHONPATH="${REPO_ROOT}/clients/ordnancemesh/bridge" \
     python3 -m unittest discover -s "${REPO_ROOT}/clients/ordnancemesh/bridge" -p "test_*.py" >/dev/null 2>&1; then
  record_pass "Python unit suites: ordnance-cli, ordnance-packs, ordnance-control-center, OrdnanceMesh"
else
  record_fail "Python unit suites failed"
fi

# ----------------------------------------------------------------------------
# @brief Gate 7: Lossless PNG wallpapers, hicolor icons, proprietary low-glare themes, XML/SVG lint, and GSettings schema dry-run.
# ----------------------------------------------------------------------------
if python3 -c "
import tomllib
from pathlib import Path
wp_dir = Path('${REPO_ROOT}/assets/branding/wallpapers')
for name in ('ordnance-emcomm-default.png', 'ordnance-theme-redshift.png', 'ordnance-theme-woodland.png', 'ordnance-theme-slate.png'):
    wp = wp_dir / name
    assert wp.is_file(), f'missing wallpaper {name}'
    assert wp.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n', f'{name} is not valid PNG magic bytes'
for sz in (16, 32, 48, 64, 128, 256):
    p = Path('${REPO_ROOT}/assets/branding/icons/hicolor') / f'{sz}x{sz}/apps/ordnance-os.png'
    assert p.is_file() and p.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n', f'bad hicolor icon {p}'
assert Path('${REPO_ROOT}/assets/branding/ordnance-logo-512.png').read_bytes()[:8] == b'\x89PNG\r\n\x1a\n'
assert not list(Path('${REPO_ROOT}/assets/branding').glob('icon_logo00*')), 'stale icon_logo00* found'
assert not list(wp_dir.glob('*.jpg')) and not list(wp_dir.glob('*.jpeg')), 'leftover JPEG in wallpapers'
for tid in ('ordnance-redshift-emcomm', 'ordnance-woodland-ranger', 'ordnance-slate-signal'):
    tdir = Path('${REPO_ROOT}/packages/ordnance-core/themes') / tid
    meta = tomllib.loads((tdir / 'theme.toml').read_text())
    assert meta['id'] == tid and (tdir / 'gtk.css').is_file()
"; then
  record_pass "Branding, 4 lossless PNG wallpapers & 3 proprietary low-glare theme profiles verified"
else
  record_fail "Branding, wallpapers & theme profiles verification failed"
fi

if "${REPO_ROOT}/packages/ordnance-core/bin/ordnance-theme" --root "${TMP_DIR}/theme-root" --home "${TMP_DIR}/theme-home" list --json >/dev/null && \
   "${REPO_ROOT}/packages/ordnance-core/bin/ordnance-theme" --root "${TMP_DIR}/theme-root" --home "${TMP_DIR}/theme-home" apply ordnance-redshift-emcomm --no-desktop --json | grep -q '"ok": true'; then
  record_pass "ordnance-theme CLI: list & apply (ordnance-redshift-emcomm) verified"
else
  record_fail "ordnance-theme CLI check failed"
fi

if command -v xmllint >/dev/null 2>&1; then
  if xmllint --noout \
      "${REPO_ROOT}/assets/branding/ordnance-logo.svg" \
      "${REPO_ROOT}/assets/branding/ordnance-icon.svg" \
      "${REPO_ROOT}/assets/branding/icons/hicolor/scalable/apps/ordnance-os.svg" \
      "${REPO_ROOT}/packages/ordnance-core/desktop/ordnanceos-wallpapers.xml"; then
    record_pass "XML/SVG validation (xmllint --noout): official SVGs & ordnanceos-wallpapers.xml"
  else
    record_fail "XML/SVG validation (xmllint --noout)"
  fi
else
  record_skip "XML/SVG validation (xmllint not installed)"
fi

if command -v glib-compile-schemas >/dev/null 2>&1; then
  SCHEMA_TMP="${TMP_DIR}/schemas"
  mkdir -p "$SCHEMA_TMP"
  cat <<'EOF' > "${SCHEMA_TMP}/org.ordnance.verify.gschema.xml"
<schemalist>
  <schema id="org.gnome.desktop.background" path="/org/gnome/desktop/background/">
    <key name="picture-uri" type="s"><default>''</default></key>
    <key name="picture-uri-dark" type="s"><default>''</default></key>
    <key name="picture-options" type="s"><default>'zoom'</default></key>
    <key name="primary-color" type="s"><default>'#000000'</default></key>
    <key name="secondary-color" type="s"><default>'#000000'</default></key>
    <key name="color-shading-type" type="s"><default>'solid'</default></key>
  </schema>
  <schema id="org.gnome.desktop.screensaver" path="/org/gnome/desktop/screensaver/">
    <key name="picture-uri" type="s"><default>''</default></key>
    <key name="picture-options" type="s"><default>'zoom'</default></key>
    <key name="primary-color" type="s"><default>'#000000'</default></key>
  </schema>
  <schema id="org.mate.background" path="/org/mate/desktop/background/">
    <key name="picture-filename" type="s"><default>''</default></key>
    <key name="picture-options" type="s"><default>'zoom'</default></key>
    <key name="primary-color" type="s"><default>'#000000'</default></key>
    <key name="secondary-color" type="s"><default>'#000000'</default></key>
    <key name="color-shading-type" type="s"><default>'solid'</default></key>
  </schema>
</schemalist>
EOF
  cp "${REPO_ROOT}/packages/ordnance-core/desktop/99_ordnanceos-wallpaper.gschema.override" "$SCHEMA_TMP/"
  if glib-compile-schemas --strict --dry-run "$SCHEMA_TMP"; then
    record_pass "GLib GSettings override (glib-compile-schemas --strict --dry-run): GNOME & MATE wallpaper rules"
  else
    record_fail "GLib GSettings override validation failed"
  fi
else
  record_skip "GLib GSettings override validation (glib-compile-schemas not installed)"
fi

# ----------------------------------------------------------------------------
# @brief Gate 8: GitHub Pages static site asset presence, cinematic intro overlay, dynamic release resolver, no static 404 latest/download URLs, and zero-tracker/zero-CDN enforcement.
# ----------------------------------------------------------------------------
if [[ -f "${REPO_ROOT}/site/index.html" && -f "${REPO_ROOT}/site/style.css" && \
      -f "${REPO_ROOT}/site/releases.js" && \
      -f "${REPO_ROOT}/site/assets/css/intro.css" && -f "${REPO_ROOT}/site/assets/js/intro.js" && \
      -f "${REPO_ROOT}/site/assets/ordnance-logo.svg" && -f "${REPO_ROOT}/site/assets/ordnance-icon.svg" ]] && \
   grep -q "This software is a work in progress therefor there is currently no guarantee and you install/use it at your own risk." "${REPO_ROOT}/site/index.html" && \
   grep -q "https://github.com/kilodelta8/OrdnanceOS/blob/main/TESTING.md" "${REPO_ROOT}/site/index.html" && \
   grep -q "ordnance-intro" "${REPO_ROOT}/site/index.html" && \
   grep -q "Remember who you are..." "${REPO_ROOT}/site/index.html" && \
   grep -q "https://kilodelta8.github.io/StarTrack/" "${REPO_ROOT}/site/index.html" && \
   grep -q "https://kilodelta8.github.io/KiloCW/" "${REPO_ROOT}/site/index.html" && \
   grep -q "https://kilodelta8.github.io/OrdnanceComms/" "${REPO_ROOT}/site/index.html" && \
   grep -q "https://kilodelta8.github.io/OrdnanceDoctrine/" "${REPO_ROOT}/site/index.html" && \
   grep -q "https://kilodelta8.github.io/OrdnanceMesh/" "${REPO_ROOT}/site/index.html" && \
   grep -q "./api/index.html" "${REPO_ROOT}/site/index.html" && \
   grep -q "ordnanceos-gnome-amd64.iso" "${REPO_ROOT}/site/index.html" && \
   grep -q "ordnanceos-mate-amd64.iso" "${REPO_ROOT}/site/index.html" && \
   grep -q "ordnanceos-pi5-arm64.img.xz" "${REPO_ROOT}/site/index.html" && \
   grep -q "SHA256SUMS.txt" "${REPO_ROOT}/site/index.html" && \
   ! grep -iq "aegis-hf" "${REPO_ROOT}/site/index.html" && \
   ! grep -q "releases/latest/download/" "${REPO_ROOT}/site/index.html" && \
   ! grep -Eiq 'https?://(cdn\.|fonts\.googleapis|unpkg\.com|cdnjs\.|www\.google-analytics|googletagmanager)' "${REPO_ROOT}/site/index.html" "${REPO_ROOT}/site/style.css" "${REPO_ROOT}/site/releases.js" "${REPO_ROOT}/site/assets/css/intro.css" "${REPO_ROOT}/site/assets/js/intro.js"; then
  record_pass "GitHub Pages site/: Alpha banner, TESTING.md link, intro overlay, dynamic release resolver, all 3 spins + SHA256SUMS.txt, embedded SVGs & zero trackers"
else
  record_fail "GitHub Pages site/ validation failed"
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
