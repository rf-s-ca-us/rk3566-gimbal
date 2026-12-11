#!/usr/bin/env bash
set -euo pipefail

AUTOSTART=0
if [ "${1:-}" = "--autostart" ]; then
  AUTOSTART=1
  shift
fi

IMAGE="${GIMBAL_IMAGE:-localhost/rk3566-gimbal:humble}"
LAUNCH_FILE="${1:-track_color.launch.py}"
shift || true

detect_uvc_device() {
  local v dev
  for v in /sys/class/video4linux/video*; do
    [ -e "$v" ] || continue
    if [ -f "$v/device/uevent" ] \
      && grep -qx "DRIVER=uvcvideo" "$v/device/uevent" \
      && [ -f "$v/index" ] \
      && [ "$(cat "$v/index")" = "0" ]; then
      dev="/dev/$(basename "$v")"
      if [ -e "$dev" ]; then
        printf '%s\n' "$dev"
        return 0
      fi
    fi
  done
  return 1
}

detect_touch_device() {
  local e name dev
  for e in /sys/class/input/event*; do
    [ -e "$e" ] || continue
    name=""
    if [ -f "$e/device/name" ]; then
      name=$(tr '[:upper:]' '[:lower:]' < "$e/device/name")
    elif [ -f "$e/name" ]; then
      name=$(tr '[:upper:]' '[:lower:]' < "$e/name")
    fi
    case "$name" in
      *goodix*|*gt911*|*gt9xx*|*touchscreen*)
        dev="/dev/input/$(basename "$e")"
        if [ -e "$dev" ]; then
          printf '%s\n' "$dev"
          return 0
        fi
        ;;
    esac
  done
  return 1
}

VIDEO_DEVICE="${VIDEO_DEVICE:-$(detect_uvc_device || echo /dev/video0)}"
TOUCH_DEVICE="${TOUCH_DEVICE:-$(detect_touch_device || true)}"

DEV_ARGS=()
for dev in /dev/gimbal /dev/dri /dev/fb0; do
  if [ -e "$dev" ]; then
    DEV_ARGS+=(--device "$dev")
  fi
done

if [ -n "$TOUCH_DEVICE" ] && [ -e "$TOUCH_DEVICE" ]; then
  DEV_ARGS+=(--device "$TOUCH_DEVICE" -e "TOUCH_DEVICE=$TOUCH_DEVICE")
fi

if [ -d /var/lib/containers/persistent/rk3566-gimbal ]; then
  mkdir -p /var/lib/containers/persistent/rk3566-gimbal/snapshots
  DEV_ARGS+=(-v /var/lib/containers/persistent/rk3566-gimbal/snapshots:/tmp/gimbal_snapshots)
fi

if [ -e "$VIDEO_DEVICE" ]; then
  # RK3566 built-in CIF/RKISP nodes occupy /dev/video0..17; map the detected UVC
  # capture node to /dev/video0 inside the container so launch defaults match.
  DEV_ARGS+=(--device "${VIDEO_DEVICE}:/dev/video0")
else
  echo "warn: UVC camera device ${VIDEO_DEVICE} not found on host" >&2
fi

if [ ! -e /dev/gimbal ]; then
  echo "warn: /dev/gimbal not found on host (is gimbal_pwm.ko loaded?)" >&2
fi

if [ "$AUTOSTART" -eq 1 ]; then
  podman rm -f rk3566-gimbal >/dev/null 2>&1 || true
  exec podman run -d --restart=always \
    --name rk3566-gimbal \
    --network=host \
    "${DEV_ARGS[@]}" \
    "$IMAGE" \
    ros2 launch gimbal_bringup "$LAUNCH_FILE" "$@"
fi

exec podman run --rm -it \
  --name rk3566-gimbal \
  --network=host \
  "${DEV_ARGS[@]}" \
  "$IMAGE" \
  ros2 launch gimbal_bringup "$LAUNCH_FILE" "$@"
