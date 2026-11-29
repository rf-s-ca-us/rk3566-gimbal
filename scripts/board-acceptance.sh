#!/usr/bin/env bash
# On-board acceptance check for LubanCat1-BTB (Yocto 6.1.57 + Podman 5.0.3).
# Run directly on the board: ./scripts/board-acceptance.sh
set -euo pipefail

fail=0
pass() { printf '[PASS] %s\n' "$*"; }
err()  { printf '[FAIL] %s\n' "$*" >&2; fail=1; }

echo "=== 5.1 Yocto baseline & Hermes coexistence ==="
if [ -e /dev/dri/renderD128 ] || [ -e /dev/dri/renderD129 ]; then
  pass "DRM/RKNPU render node present"
else
  err "Missing /dev/dri/renderD* node"
fi

if dmesg | grep -qiE "BUG:|Oops:|Kernel panic"; then
  err "Kernel Oops/BUG/panic found in dmesg"
else
  pass "dmesg clean of Oops/BUG/panic"
fi

if XDG_RUNTIME_DIR=/run/user/0 systemctl --user is-active --quiet hermes-gateway 2>/dev/null \
   || systemctl is-active --quiet hermes-gateway 2>/dev/null; then
  pass "hermes-gateway service active"
else
  echo "[WARN] hermes-gateway not detected active (verify manually if expected on this slot)"
fi

echo "=== 5.2 Stage 1 /dev/gimbal driver & limit guard ==="
if [ -c /dev/gimbal ]; then
  pass "/dev/gimbal char device present"
  if command -v gimbal-ctl >/dev/null 2>&1; then
    gimbal-ctl set 45000 20000 && pass "legal angle (45deg, 20deg) accepted" || err "legal angle failed"
    if gimbal-ctl set 120000 -80000 >/dev/null 2>&1; then
      err "out-of-range angle (120deg, -80deg) was NOT rejected!"
    else
      pass "out-of-range angle rejected by kernel"
    fi
    gimbal-ctl center && pass "center command succeeded" || err "center command failed"
  else
    err "gimbal-ctl not in PATH"
  fi
else
  err "/dev/gimbal missing (load gimbal_pwm.ko and verify DTS PWM binding)"
fi

exit "$fail"
