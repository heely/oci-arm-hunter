#!/usr/bin/env bash
# Install oci-arm-hunter as a systemd service + timer (every 5 minutes).
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SVC=/etc/systemd/system/oci-arm-hunter.service
TMR=/etc/systemd/system/oci-arm-hunter.timer

if [[ "${1:-}" == "--uninstall" ]]; then
  systemctl disable --now oci-arm-hunter.timer 2>/dev/null || true
  rm -f "$SVC" "$TMR"
  systemctl daemon-reload
  echo "已卸载 oci-arm-hunter"
  exit 0
fi

[[ $EUID -eq 0 ]] || { echo "请用 sudo 运行：sudo bash install/linux.sh"; exit 1; }
PY="$(command -v python3 || true)"
[[ -n "$PY" ]] || { echo "需要 python3"; exit 1; }
RUN_USER="${SUDO_USER:-root}"

cat > "$SVC" <<SERVICE
[Unit]
Description=Oracle ARM capacity hunter
After=network-online.target

[Service]
Type=oneshot
User=$RUN_USER
WorkingDirectory=$DIR
ExecStart=$PY $DIR/oci_hunter.py
TimeoutStartSec=300
SERVICE

cat > "$TMR" <<TIMER
[Unit]
Description=Run Oracle ARM hunter every 5 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
AccuracySec=10s
Persistent=true

[Install]
WantedBy=timers.target
TIMER

systemctl daemon-reload
systemctl enable --now oci-arm-hunter.timer
echo "已安装：oci-arm-hunter.timer（每 5 分钟一次）"
echo "查看日志：journalctl -u oci-arm-hunter -n 30"
echo "停止：sudo bash install/linux.sh --uninstall"
