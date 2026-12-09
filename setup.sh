#!/bin/sh
# oci-arm-hunter 引导式安装（macOS / Linux / NAS / OpenWrt）
# 用法：sh setup.sh
set -e

DIR=$(cd "$(dirname "$0")" && pwd)
cd "$DIR"

say() { printf '%s\n' "$*"; }
warn() { printf '⚠️  %s\n' "$*"; }
ok() { printf '✅ %s\n' "$*"; }
ask() { printf '%s' "$1"; read -r ans || ans=""; }

say "=============================================="
say " oci-arm-hunter 安装向导"
say "=============================================="
say ""

# ---------------------------------------------------------------- 1. Python
if ! command -v python3 >/dev/null 2>&1; then
    say "❌ 没有找到 python3，先装它："
    case "$(uname -s)" in
        Darwin) say "   xcode-select --install" ;;
        Linux)
            if command -v opkg >/dev/null 2>&1; then
                say "   opkg update && opkg install python3"
            else
                say "   sudo apt install -y python3    # Debian/Ubuntu/NAS"
            fi ;;
        *) say "   从 https://www.python.org/downloads/ 安装" ;;
    esac
    exit 1
fi
ok "Python $(python3 -V 2>&1 | awk '{print $2}')"

# ------------------------------------------------------------ 2. OCI 配置
CFG="${OCI_CONFIG_FILE:-$HOME/.oci/config}"
if [ ! -f "$CFG" ]; then
    say ""
    say "❌ 还没有 OCI 配置文件：$CFG"
    say ""
    say "按下面 5 步生成（大约 5 分钟）："
    say "  1. 登录 https://cloud.oracle.com"
    say "  2. 右上角头像 → 我的概要信息 → API 密钥 → 添加 API 密钥"
    say "  3. 选「生成 API 密钥对」，把私钥 .pem 下载下来"
    say "  4. 把页面上的配置文本保存为 $CFG"
    say "  5. 把里面的 key_file 改成私钥的真实路径"
    say ""
    say "完成后重新运行：sh setup.sh"
    exit 1
fi
ok "OCI 配置：$CFG"

# --------------------------------------------------------------- 3. 通知
if [ -f notify.json ]; then
    ok "notify.json 已存在，跳过通知配置"
else
    say ""
    say "── Telegram 通知（可选，直接回车跳过）──"
    say "没有 bot 的话：Telegram 搜 @BotFather → /newbot → 拿到 token"
    printf 'Bot Token：'
    read -r TOKEN || TOKEN=""
    if [ -n "$TOKEN" ]; then
        say "请现在打开 Telegram，给你的 bot 发一句话（最多等 90 秒）..."
        CHAT=$(python3 - "$TOKEN" <<'PY'
import json, sys, time, urllib.request
token = sys.argv[1]
for _ in range(45):
    try:
        url = f"https://api.telegram.org/bot{token}/getUpdates?limit=1"
        data = json.load(urllib.request.urlopen(url, timeout=10))
        for item in data.get("result", []):
            chat = (item.get("message") or {}).get("chat") or {}
            if chat.get("id"):
                print(chat["id"])
                raise SystemExit
    except SystemExit:
        raise
    except Exception:
        pass
    time.sleep(2)
PY
        ) || CHAT=""
        if [ -n "$CHAT" ]; then
            printf '{"type":"telegram","bot_token":"%s","chat_id":"%s"}\n' \
                "$TOKEN" "$CHAT" > notify.json
            chmod 600 notify.json
            ok "已绑定 chat_id：$CHAT"
            python3 oci_hunter.py --test-notify || true
        else
            warn "没收到你的消息，先跳过；之后可手动创建 notify.json"
        fi
    fi
fi

# --------------------------------------------------------------- 4. 自检
say ""
say "── 自检 ──"
python3 oci_hunter.py --check || {
    say ""
    say "❌ 自检失败，请把上面的报错发给我（或 AI）排查"
    exit 1
}
say ""
python3 oci_hunter.py --doctor || true

# --------------------------------------------------------------- 5. 定时任务
say ""
printf '现在安装定时任务（每 5 分钟自动抢）？[Y/n] '
read -r YN || YN=""
case "$YN" in
    n|N)
        say "已跳过。手动运行： python3 oci_hunter.py"
        ;;
    *)
        case "$(uname -s)" in
            Darwin)
                sh install/macos.sh ;;
            Linux)
                if command -v opkg >/dev/null 2>&1; then
                    sh install/openwrt.sh
                else
                    sudo sh install/linux.sh
                fi ;;
            *)
                say "当前系统请手动运行 install/ 里对应的脚本" ;;
        esac ;;
esac

say ""
say "=============================================="
say " 完成！"
say ""
say " 手动跑一次： python3 oci_hunter.py"
say " 看日志：    macOS  ~/Library/Logs/oci-arm-hunter.log"
say "              Linux  journalctl -u oci-arm-hunter -n 20"
say "              OpenWrt /tmp/oci-arm-hunter.log"
say " 停止/卸载： bash install/macos.sh --uninstall"
say "              sudo bash install/linux.sh --uninstall"
say "              sh install/openwrt.sh --uninstall"
say "=============================================="
