#!/usr/bin/env bash
set -euo pipefail

IMAGE="${GIMBAL_IMAGE:-localhost/rk3566-gimbal:humble}"
LAUNCH_FILE="${1:-track_color.launch.py}"
shift || true

DEV_ARGS=()
for dev in /dev/gimbal /dev/video0 /dev/dri; do
  if [ -e "$dev" ]; then
    DEV_ARGS+=(--device "$dev")
  fi
done

if [ ! -e /dev/gimbal ]; then
  echo "warn: /dev/gimbal not found on host (is gimbal_pwm.ko loaded?)" >&2
fi

exec podman run --rm -it \
  --name rk3566-gimbal \
  --network=host \
  "${DEV_ARGS[@]}" \
  "$IMAGE" \
  ros2 launch gimbal_bringup "$LAUNCH_FILE" "$@"
