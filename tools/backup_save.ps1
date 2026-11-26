# 把当前存档目录原样备份到 data/snapshots/<时间戳>/。
# 只读存档目录；备份内容是本地存档，不进仓库（见 .gitignore）。
# 游戏必须先关闭：本脚本不负责结束进程。
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

$cfgPath = Join-Path $root "config\local.json"
if (-not (Test-Path $cfgPath)) { $cfgPath = Join-Path $root "config\local.example.json" }
$config = Get-Content $cfgPath -Raw | ConvertFrom-Json
$saveDir = $config.save_dir

$running = Get-Process -Name "CellToSingularity" -ErrorAction SilentlyContinue
if ($running) {
    throw "游戏正在运行，请先正常退出《Cell to Singularity》再备份。"
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$snapshot = Join-Path $root (Join-Path "data\snapshots" $stamp)
New-Item -ItemType Directory -Force -Path $snapshot | Out-Null

$patterns = @("*.gd", "*.gd.restore", "*.vdf")
$files = Get-ChildItem -LiteralPath $saveDir -File | Where-Object {
    $name = $_.Name
    $patterns | Where-Object { $name -like $_ }
}

$manifest = [ordered]@{
    created_at = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
    source_dir = $saveDir
    files      = [ordered]@{}
}

foreach ($file in $files) {
    $dest = Join-Path $snapshot $file.Name
    Copy-Item -LiteralPath $file.FullName -Destination $dest
    $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLower()
    $manifest.files[$file.Name] = [ordered]@{
        size   = $file.Length
        mtime  = $file.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
        sha256 = $hash
    }
}

$manifest | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $snapshot "manifest.json") -Encoding utf8
Write-Output "备份完成: $snapshot"
Write-Output ("文件数: " + $files.Count)
