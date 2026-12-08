# SalesCopilot 演示一键起（本地，副本库隔离）
# 用法：在 PowerShell 里运行：
#   powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1
# 效果：后端(8000, 副本库) + 前端(3000) 各开一个窗口；关掉窗口即停。

$ErrorActionPreference = "Stop"

$serverDir = (Resolve-Path (Join-Path $PSScriptRoot "..\server")).Path
$webDir    = (Resolve-Path (Join-Path $PSScriptRoot "..\web")).Path

# 0) 首次自举（zip 解压后第一次跑会自动补齐，之后秒起）：
#    venv -> Python 依赖 -> 演示数据(crm.db) -> 前端构建(.next)
$py = Join-Path $serverDir ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "首次运行：创建 Python 虚拟环境并安装后端依赖（约 1-2 分钟）…"
    Push-Location $serverDir
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Host "创建 venv 失败：请先安装 Python 3.11+ 并加入 PATH 后重跑"; Pop-Location; Read-Host; exit 1 }
    & $py -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Write-Host "后端依赖安装失败"; Pop-Location; Read-Host; exit 1 }
    Pop-Location
}
if (-not (Test-Path (Join-Path $serverDir "data\crm.db"))) {
    Write-Host "首次运行：生成演示数据（30 客户 + 跟进/任务，无需 LLM Key）…"
    Push-Location $serverDir
    & $py scripts\seed_data.py
    if ($LASTEXITCODE -ne 0) { Write-Host "演示数据生成失败"; Pop-Location; Read-Host; exit 1 }
    Pop-Location
}
if (-not (Test-Path (Join-Path $webDir ".next"))) {
    Write-Host "首次运行：安装前端依赖并构建（npm install + run build，约 2-4 分钟）…"
    Push-Location $webDir
    npm.cmd install
    if ($LASTEXITCODE -ne 0) { Write-Host "npm install 失败（请先安装 Node.js 18+）"; Pop-Location; Read-Host; exit 1 }
    npm.cmd run build
    if ($LASTEXITCODE -ne 0) { Write-Host "前端构建失败"; Pop-Location; Read-Host; exit 1 }
    Pop-Location
}

if (-not (Test-Path (Join-Path $serverDir ".env"))) {
    # 没有 Key 也能演示：走离线桩模型（规则生成，不联网、不花钱）
    $env:LLM_MOCK = "1"
    Write-Host "未找到 server\.env —— 已切换离线桩模型（LLM_MOCK=1）：主链路可演示，抽取结果为规则生成" -ForegroundColor Yellow
    Write-Host "想要真实模型效果：复制 .env.example 为 .env 并填 LLM_API_KEY，然后重跑本脚本" -ForegroundColor Yellow
} else {
    $env:LLM_MOCK = "0"
}

# 1) 每次演示先用全新副本库（保护演示数据 crm.db —— 风险规则：不动原始库）
$copy = Join-Path $serverDir "data\crm_demo_run.db"
if (Test-Path $copy) { Remove-Item $copy }
Copy-Item (Join-Path $serverDir "data\crm.db") $copy
Write-Host "演示副本库: $copy"

# 1.5) 数据保鲜：跟进记录太旧时，面板会"全员停滞"，演示看着很假。
#      副本是消耗品，直接原地重播种；演示库 crm.db 一个字都不改。
$ageExpr = "import sqlite3,sys,datetime;c=sqlite3.connect(sys.argv[1]);r=c.execute('select max(created_at) from followups').fetchone()[0];print(999 if not r else (datetime.datetime.now()-datetime.datetime.strptime(r,'%Y-%m-%d %H:%M:%S')).days)"
$age = [int](& $py -c $ageExpr $copy)
if ($age -ge 14) {
    Write-Host "演示数据已 $age 天未更新，重建副本库（演示库 crm.db 不动）…"
    Remove-Item $copy
    $env:DATABASE_PATH = $copy
    Push-Location $serverDir
    & $py scripts\seed_data.py
    if ($LASTEXITCODE -ne 0) { Write-Host "重建演示数据失败"; Pop-Location; Read-Host; exit 1 }
    Pop-Location
}

# 2) 后端：FastAPI + 自托管 CopilotKit runtime
$env:DATABASE_PATH = $copy
$env:PYTHONIOENCODING = "utf-8"
Start-Process -WindowStyle Normal -FilePath $py -ArgumentList "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000" -WorkingDirectory $serverDir

# 3) 前端：Next.js 生产模式（.next 缺失时第 0) 步已自动构建）
Start-Process -WindowStyle Normal -FilePath "npm.cmd" -ArgumentList "run", "start", "--", "-p", "3000" -WorkingDirectory $webDir

Start-Sleep -Seconds 6
Write-Host ""
Write-Host "★ SalesCopilot 演示入口"
Write-Host "  首页（主链路演示）: http://127.0.0.1:3000/"
Write-Host "  CopilotKit 附录   : http://127.0.0.1:3000/copilot"
Write-Host "  自托管 runtime    : http://127.0.0.1:8000/graphql"
Write-Host "  停止：关掉弹出的两个窗口即可"
Read-Host "按回车关闭本窗口"