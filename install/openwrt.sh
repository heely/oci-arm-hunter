#!/bin/sh
# Install oci-arm-hunter as a cron job on OpenWrt (every 5 minutes).
set -e

DIR="$(cd "$(dirname "$0")/.." && pwd)"
CRON=/etc/crontabs/root
LINE="*/5 * * * * /usr/bin/python3 $DIR/oci_hunter.py >> /tmp/oci-arm-hunter.log 2>&1"

if [ "$1" = "--uninstall" ]; then
    grep -v "oci_hunter.py" "$CRON" > /tmp/cron.new 2>/dev/null || true
    cat /tmp/cron.new > "$CRON"
    /etc/init.d/cron restart
    echo "已卸载 oci-arm-hunter"
    exit 0
fi

command -v python3 >/dev/null 2>&1 || {
    echo "需要 python3：opkg update && opkg install python3"; exit 1; }
[ -f "$DIR/oci_hunter.py" ] || { echo "找不到 oci_hunter.py"; exit 1; }

touch "$CRON"
grep -q "oci_hunter.py" "$CRON" || echo "$LINE" >> "$CRON"
/etc/init.d/cron restart
echo "已安装：每 5 分钟一次（cron）"
echo "日志：/tmp/oci-arm-hunter.log"
echo "停止：sh install/openwrt.sh --uninstall"
