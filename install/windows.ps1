# Install oci-arm-hunter as a Windows scheduled task (every 5 minutes).
param([switch]$Uninstall)

$ErrorActionPreference = "Stop"
$Dir  = Split-Path -Parent $PSScriptRoot
$Task = "oci-arm-hunter"

if ($Uninstall) {
    schtasks /Delete /TN $Task /F 2>$null
    Write-Host "已卸载 $Task"
    exit 0
}

$Py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $Py) { $Py = (Get-Command python3 -ErrorAction SilentlyContinue).Source }
if (-not $Py) { throw "需要 Python 3，请从 https://www.python.org/downloads/ 安装（勾选 Add to PATH）" }

$Action  = New-ScheduledTaskAction -Execute $Py `
            -Argument "`"$Dir\oci_hunter.py`"" -WorkingDirectory $Dir
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) `
            -RepetitionInterval (New-TimeSpan -Minutes 5) `
            -RepetitionDuration (New-TimeSpan -Days 3650)
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $Task -Action $Action -Trigger $Trigger `
    -Settings $Settings -Description "Oracle ARM capacity hunter" -Force | Out-Null

Write-Host "已安装计划任务：$Task（每 5 分钟一次）"
Write-Host "停止：powershell -ExecutionPolicy Bypass -File install\windows.ps1 -Uninstall"
