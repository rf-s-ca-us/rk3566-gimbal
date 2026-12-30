#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p /etc/containers/systemd /etc/udev/rules.d
cp "${SCRIPT_DIR}/gimbal.container" /etc/containers/systemd/gimbal.container
chmod 0644 /etc/containers/systemd/gimbal.container
cp "${SCRIPT_DIR}/70-gimbal-camera.rules" /etc/udev/rules.d/70-gimbal-camera.rules
chmod 0644 /etc/udev/rules.d/70-gimbal-camera.rules

udevadm control --reload
udevadm trigger --subsystem-match=video4linux
systemctl daemon-reload
