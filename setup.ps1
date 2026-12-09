# oci-arm-hunter 安装向导（Windows）
# 用法：右键“使用 PowerShell 运行”，或在 PowerShell 里执行 .\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host "=============================================="
Write-Host " oci-arm-hunter 安装向导"
Write-Host "=============================================="

$Py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $Py) { $Py = (Get-Command python3 -ErrorAction SilentlyContinue).Source }
if (-not $Py) {
    Write-Host "❌ 没有找到 Python 3"
    Write-Host "   从 https://www.python.org/downloads/ 安装，安装时勾选 'Add python.exe to PATH'"
    exit 1
}
Write-Host "✅ Python $(& $Py -V)"

$Cfg = Join-Path $env:USERPROFILE ".oci\config"
if (-not (Test-Path $Cfg)) {
    Write-Host ""
    Write-Host "❌ 还没有 OCI 配置：$Cfg"
    Write-Host ""
    Write-Host "按下面 5 步生成（大约 5 分钟）："
    Write-Host "  1. 登录 https://cloud.oracle.com"
    Write-Host "  2. 右上角头像 -> 我的概要信息 -> API 密钥 -> 添加 API 密钥"
    Write-Host "  3. 选「生成 API 密钥对」，下载私钥 .pem"
    Write-Host "  4. 把页面上的配置文本保存为 $Cfg"
    Write-Host "  5. 把 key_file 改成私钥的真实路径"
    exit 1
}
Write-Host "✅ OCI 配置：$Cfg"

if (-not (Test-Path "notify.json")) {
    Write-Host ""
    Write-Host "── Telegram 通知（可选，直接回车跳过）──"
    $Token = Read-Host "Bot Token"
    if ($Token) {
        Write-Host "请现在给 bot 发一句话（最多等 90 秒）..."
        $Chat = $null
        for ($i = 0; $i -lt 45 -and -not $Chat; $i++) {
            try {
                $r = Invoke-RestMethod -Uri "https://api.telegram.org/bot$Token/getUpdates?limit=1" -TimeoutSec 10
                if ($r.result.Count -gt 0) { $Chat = $r.result[0].message.chat.id }
            } catch { }
            if (-not $Chat) { Start-Sleep -Seconds 2 }
        }
        if ($Chat) {
            @{ type = "telegram"; bot_token = $Token; chat_id = "$Chat" } |
                ConvertTo-Json -Compress | Set-Content -Encoding UTF8 notify.json
            Write-Host "✅ 已绑定 chat_id：$Chat"
        } else {
            Write-Host "⚠️  没收到消息，跳过通知配置"
        }
    }
}

Write-Host ""
Write-Host "── 自检 ──"
& $Py oci_hunter.py --check
& $Py oci_hunter.py --doctor

Write-Host ""
$YN = Read-Host "现在安装计划任务（每 5 分钟自动抢）？[Y/n]"
if ($YN -notmatch '^[nN]') {
    & powershell -ExecutionPolicy Bypass -File install\windows.ps1
}

Write-Host ""
Write-Host "完成！手动运行： python oci_hunter.py"
Write-Host "查看任务：    schtasks /Query /TN oci-arm-hunter"
Write-Host "卸载：        powershell -ExecutionPolicy Bypass -File install\windows.ps1 -Uninstall"
