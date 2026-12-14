#!/usr/bin/env bash
#==========================================
# @author: John S. Durham
# @date: 2026-12-14
# @file: test_llvm_guardrail.sh
# @description: Integration test suite verifying that llvm/llvm-* installation is blocked by default and runs only when both OrdnanceOS identity and explicit persisted user AI opt-in are true.
# @andMore: Part of tests/ (OrdnanceOS). Uses isolated temporary rootfs directories and --dry-run so host packages are never mutated, and audits repo builders/workflows for unconditional llvm installs. Licensed under GNU GPLv3.
#==========================================
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GUARD="${REPO_ROOT}/packages/ordnance-core/bin/ordnance-install-llvm"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

PASS=0

# @brief Assert exit code 0 and expected substring in command output.
# @param $1 Test label.
# @param $2 Expected grep pattern.
# @param $3 Captured output string.
assert_contains() {
  local label="$1"
  local pattern="$2"
  local output="$3"
  if grep -q "${pattern}" <<< "${output}"; then
    printf '[PASS] %s\n' "${label}"
    PASS=$((PASS + 1))
  else
    printf '[FAIL] %s (expected pattern: %s)\nOutput:\n%s\n' "${label}" "${pattern}" "${output}" >&2
    exit 1
  fi
}

# @brief Prepare a synthetic OrdnanceOS rootfs with default opt-out config.
ORD_ROOT="${TMP_DIR}/ordnance-root"
mkdir -p "${ORD_ROOT}/etc/ordnance"
cp "${REPO_ROOT}/packages/ordnance-core/config/ordnance.conf" "${ORD_ROOT}/etc/ordnance/ordnance.conf"
cp "${REPO_ROOT}/packages/ordnance-core/config/ai-features.conf" "${ORD_ROOT}/etc/ordnance/ai-features.conf"

# @brief Prepare a synthetic non-OrdnanceOS (stock Ubuntu) rootfs that even has ai-features.conf set true.
UBU_ROOT="${TMP_DIR}/ubuntu-root"
mkdir -p "${UBU_ROOT}/etc/ordnance"
cat > "${UBU_ROOT}/etc/os-release" <<'EOF'
ID=ubuntu
NAME="Ubuntu"
PRETTY_NAME="Ubuntu 24.04 LTS"
EOF
cat > "${UBU_ROOT}/etc/ordnance/ai-features.conf" <<'EOF'
ORDNANCE_AI_OPT_IN="true"
EOF

# 1. Default state on OrdnanceOS (opt-out): must skip llvm and exit 0.
OUT="$("${GUARD}" --root "${ORD_ROOT}" --dry-run install llvm)"
assert_contains "OrdnanceOS default opt-out skips llvm with exit 0" "Skipping llvm installation: user has not explicitly opted in" "${OUT}"

# 2. Ambient env spoof on OrdnanceOS without disk opt-in: must ignore env and skip llvm.
OUT="$(ORDNANCE_AI_OPT_IN=true ENABLE_AI=1 "${GUARD}" --root "${ORD_ROOT}" --dry-run install llvm-18)"
assert_contains "Ambient env vars cannot bypass AI opt-in gate" "Skipping llvm installation: user has not explicitly opted in" "${OUT}"

# 3. Non-OrdnanceOS host even with AI opt-in true: must skip llvm and exit 0.
OUT="$("${GUARD}" --root "${UBU_ROOT}" --dry-run install llvm)"
assert_contains "Non-OrdnanceOS host skips llvm even when AI opt-in is true" "Skipping llvm installation: target OS is not OrdnanceOS" "${OUT}"

# 4. Non-OrdnanceOS opt-in attempt is refused cleanly with exit 0.
OUT="$("${GUARD}" --root "${UBU_ROOT}" opt-in)"
assert_contains "Non-OrdnanceOS host rejects AI opt-in cleanly" "not confirmed to be OrdnanceOS" "${OUT}"

# 5. Explicit opt-in on confirmed OrdnanceOS allows llvm installation (verified via --dry-run).
"${GUARD}" --root "${ORD_ROOT}" opt-in >/dev/null
OUT="$("${GUARD}" --root "${ORD_ROOT}" status)"
assert_contains "Status reports ordnance_os=true ai_opt_in=true llvm_allowed=true after explicit opt-in" "ordnance_os=true ai_opt_in=true llvm_allowed=true" "${OUT}"

OUT="$("${GUARD}" --root "${ORD_ROOT}" --dry-run install llvm llvm-18)"
assert_contains "Confirmed OrdnanceOS + explicit AI opt-in permits llvm dry-run install" "DRY-RUN: OrdnanceOS + explicit AI opt-in confirmed; would run: apt-get install -y --no-install-recommends llvm llvm-18" "${OUT}"

# 6. Explicit opt-out re-blocks llvm cleanly.
"${GUARD}" --root "${ORD_ROOT}" opt-out >/dev/null
OUT="$("${GUARD}" --root "${ORD_ROOT}" --dry-run install llvm)"
assert_contains "Explicit opt-out re-blocks llvm with exit 0" "Skipping llvm installation: user has not explicitly opted in" "${OUT}"

# 7. Repository audit: no builder, workflow, hook, or package list installs llvm unconditionally.
if grep -rnE '(^|[[:space:]])llvm(-[0-9a-zA-Z.+~-]+)?([[:space:]]|$)' \
    "${REPO_ROOT}/builders" "${REPO_ROOT}/.github/workflows" "${REPO_ROOT}/scripts" 2>/dev/null; then
  echo "[FAIL] Found unconditional llvm reference in builders/, .github/workflows/, or scripts/" >&2
  exit 1
fi
printf '[PASS] Static repo audit: zero unconditional llvm installs in builders/, .github/workflows/, or scripts/\n'
PASS=$((PASS + 1))

echo "------------------------------------------------------------------------"
echo "LLVM Guardrail Test Suite: ${PASS} passed, 0 failed"
