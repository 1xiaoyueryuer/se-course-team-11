# 一键启动/停止开发环境
#
# 用法（PowerShell 5.1）：
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\start-dev.ps1        # 启动
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\start-dev.ps1 stop   # 停止
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\start-dev.ps1 status # 查看状态
#
# 本脚本按顺序：
#   1. 确保 PostgreSQL 容器已启动（docker compose up -d db db-init）
#   2. 逐个拉起六个业务服务与网关（uv run uvicorn，后台作业）
#   3. 可选拉起前端（admin-web 5175 / student-web 5173）
#   4. 打印端口与健康检查提示
#
# 每个服务的日志写入 logs\<服务名>.log，便于排查。所有命令都从仓库根目录解析，
# 因此可以在任意目录调用本脚本。令牌等敏感值只来自各服务的 .env（本脚本不读取、不回显）。

$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Backend = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
$LogDir = Join-Path $Root 'logs'
$ComposeDir = Join-Path $Root 'deploy\compose'

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

# 服务定义：名称、项目子目录、uvicorn 目标、端口
$Services = @(
  @{ Name = 'identity';       Project = 'services/identity-service';       App = 'identity_service.main:app';       Port = 8001 },
  @{ Name = 'directory';      Project = 'services/directory-service';      App = 'directory_service.main:app';      Port = 8002 },
  @{ Name = 'consultation';   Project = 'services/consultation-service';   App = 'consultation_service.main:app';   Port = 8003 },
  @{ Name = 'notification';   Project = 'services/notification-service';   App = 'notification_service.main:app';   Port = 8004 },
  @{ Name = 'analytics';      Project = 'services/analytics-service';      App = 'analytics_service.main:app';      Port = 8005 },
  @{ Name = 'ai';             Project = 'services/ai-service';             App = 'ai_service.main:app';             Port = 8006 },
  @{ Name = 'gateway';        Project = 'gateway';                         App = 'gateway.main:app';                Port = 8080 }
)

function Start-Db {
  Write-Host '[1/3] 检查并启动 PostgreSQL 容器...' -ForegroundColor Cyan
  $docker = Get-Command docker -ErrorAction SilentlyContinue
  if (-not $docker) {
    Write-Warning '未找到 docker，请先安装并启动 Docker Desktop（PostgreSQL 依赖它）。'
    return $false
  }
  # 容器已在运行就跳过
  $running = docker compose -f (Join-Path $ComposeDir 'docker-compose.yml') ps -q db 2>$null
  if ($running) {
    Write-Host '  PostgreSQL 容器已在运行，跳过。' -ForegroundColor Green
  } else {
    docker compose -f (Join-Path $ComposeDir 'docker-compose.yml') up -d db db-init
    if ($LASTEXITCODE -ne 0) {
      Write-Warning 'docker compose up 返回非零退出码（可能是输出噪音），继续尝试连接。'
    }
  }
  return $true
}

function Start-BackendService($svc) {
  $log = Join-Path $LogDir ($svc.Name + '.log')
  $proj = Join-Path $Backend $svc.Project
  # 确保 .env 存在：没有就从 .env.example 抄一份（仅开发用，不含真实机密）
  $envFile = Join-Path $proj '.env'
  $envExample = Join-Path $proj '.env.example'
  if (-not (Test-Path $envFile) -and (Test-Path $envExample)) {
    Copy-Item $envExample $envFile
    Write-Host ("  {0}：已自动从 .env.example 创建 .env（请按需修改 API Key 等敏感值）" -f $svc.Name) -ForegroundColor Yellow
  }
  $args = @('run', '--project', $proj, 'uvicorn', $svc.App, '--host', '127.0.0.1', '--port', $svc.Port)
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = 'uv'
  $psi.Arguments = ($args -join ' ')
  $psi.WorkingDirectory = $proj
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $false
  $p = [System.Diagnostics.Process]::Start($psi)
  # 把 stdout/stderr 异步写入日志文件
  $evtOut = Register-ObjectEvent -InputObject $p -EventName OutputDataReceived -Action {
    param($sender, $e); if ($e.Data) { Add-Content -Path $Event.MessageData -Value $e.Data }
  } -MessageData $log
  $p.BeginOutputReadLine()
  $evtErr = Register-ObjectEvent -InputObject $p -EventName ErrorDataReceived -Action {
    param($sender, $e); if ($e.Data) { Add-Content -Path $Event.MessageData -Value $e.Data }
  } -MessageData $log
  $p.BeginErrorReadLine()
  # 记录 PID 供 stop 使用
  Set-Content -Path (Join-Path $LogDir ($svc.Name + '.pid')) -Value $p.Id
  Start-Sleep -Milliseconds 400
  Write-Host ("  已启动 {0}（端口 {1}，PID {2}，日志 logs\{0}.log）" -f $svc.Name, $svc.Port, $p.Id) -ForegroundColor Green
}

function Stop-All {
  Write-Host '停止所有后端服务...' -ForegroundColor Cyan
  foreach ($svc in $Services) {
    $pidFile = Join-Path $LogDir ($svc.Name + '.pid')
    if (Test-Path $pidFile) {
      $procId = Get-Content $pidFile
      try { Stop-Process -Id $procId -Force -ErrorAction Stop; Write-Host "  已停止 $($svc.Name)" -ForegroundColor Green }
      catch { Write-Host "  $($svc.Name) 已不在运行" -ForegroundColor DarkGray }
      Remove-Item $pidFile -Force
    }
  }
  Write-Host '后端服务已全部停止（PostgreSQL 容器保留运行，如需停止用：docker compose down）' -ForegroundColor Yellow
}

function Show-Status {
  Write-Host '当前服务状态：' -ForegroundColor Cyan
  foreach ($svc in $Services) {
    $pidFile = Join-Path $LogDir ($svc.Name + '.pid')
    $alive = $false
    if (Test-Path $pidFile) {
      $procId = Get-Content $pidFile
      $alive = Get-Process -Id $procId -ErrorAction SilentlyContinue
    }
    $state = if ($alive) { '运行中' } else { '未运行' }
    Write-Host ("  {0,-14} 端口 {1,-5} {2}" -f $svc.Name, $svc.Port, $state)
  }
}

switch ($args[0]) {
  'stop' { Stop-All; exit 0 }
  'status' { Show-Status; exit 0 }
  'restart' { Stop-All; Start-Sleep 2; }
}

Write-Host '====== 校园事务咨询平台 一键启动 ======' -ForegroundColor Cyan
if (-not (Start-Db)) { exit 1 }

Write-Host '[2/3] 启动后端服务（网关 + 六服务）...' -ForegroundColor Cyan
foreach ($svc in $Services) {
  Start-BackendService $svc
}

Start-Sleep -Seconds 2
Write-Host '[3/3] 前端启动（可选，按需在单独终端运行）' -ForegroundColor Cyan
Write-Host '  学生端：  cd frontend\student-web ; pnpm run dev   -> http://localhost:5173'
Write-Host '  管理端：  cd frontend\admin-web  ; pnpm run dev   -> http://localhost:5175'

Write-Host ''
Write-Host '====== 启动完成 ======' -ForegroundColor Green
Write-Host '  网关：      http://localhost:8080'
Write-Host '  健康检查：  Invoke-WebRequest http://localhost:8080/healthz'
Write-Host '  各服务健康：logs\<服务名>.log 或逐个访问端口 /healthz'
Write-Host '  停止：      powershell -File tools\start-dev.ps1 stop'
Write-Host ''
Write-Host '提示：各服务需要自己的 .env（至少 JWT_SECRET、INTERNAL_TOKEN、对应 DATABASE_URL）。'
Write-Host '      ai-service 额外需要 AI_LLM_API_KEY 才能调用真实模型（见 backend\services\ai-service\.env.example）。'
