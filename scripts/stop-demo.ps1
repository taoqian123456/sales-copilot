# SalesCopilot 停服脚本
# 用途：可靠地停止演示服务 —— 直接按端口（8000/3000）杀掉监听进程，
#       解决"关掉窗口但 node/python 残留、端口仍被占用"的问题。
# 用法：powershell -ExecutionPolicy Bypass -File scripts\stop-demo.ps1

$ErrorActionPreference = "SilentlyContinue"
$killed = @()

foreach ($port in @(8000, 3000)) {
    $conns = Get-NetTCPConnection -State Listen -LocalPort $port
    foreach ($c in $conns) {
        $proc = Get-Process -Id $c.OwningProcess
        if ($proc) {
            Stop-Process -Id $c.OwningProcess -Force
            $killed += ("PID " + $c.OwningProcess + " (" + $proc.ProcessName + ") 端口 " + $port)
        }
    }
}

if ($killed.Count -eq 0) {
    Write-Host "端口 8000/3000 没有服务在跑，无需停止。"
} else {
    $killed | ForEach-Object { Write-Host ("已停止: " + $_) }
    Write-Host "演示服务已全部停止。"
}