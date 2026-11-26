# 从 data/snapshots/<时间戳>/ 恢复存档。默认只列出快照，不会覆盖。
# 真正覆盖存档需要显式 -Apply；游戏必须先关闭。
#
# 示例：
#   tools\restore_save.ps1                         # 列出全部快照
#   tools\restore_save.ps1 -Snapshot <目录名>      #  dry-run 对比哈希
#   tools\restore_save.ps1 -Snapshot <目录名> -Apply
param(
    [string]$Snapshot = "",
    [switch]$Apply
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$cfgPath = Join-Path $root "config\local.json"
if (-not (Test-Path $cfgPath)) { $cfgPath = Join-Path $root "config\local.example.json" }
$config = Get-Content $cfgPath -Raw | ConvertFrom-Json
$saveDir = $config.save_dir
$snapshotRoot = Join-Path $root "data\snapshots"

if (-not (Test-Path $snapshotRoot)) {
    throw "没有快照目录: $snapshotRoot"
}

if (-not $Snapshot) {
    Get-ChildItem $snapshotRoot -Directory | Sort-Object Name -Descending |
        Select-Object Name, LastWriteTime | Format-Table -AutoSize
    Write-Output "用 -Snapshot <目录名> 指定要恢复的快照。"
    return
}

$snapshot = Join-Path $snapshotRoot $Snapshot
if (-not (Test-Path $snapshot)) {
    throw "快照不存在: $snapshot"
}
$manifestPath = Join-Path $snapshot "manifest.json"
if (-not (Test-Path $manifestPath)) {
    throw "快照缺少 manifest.json: $snapshot"
}
$manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json

$running = Get-Process -Name "CellToSingularity" -ErrorAction SilentlyContinue
if ($running) {
    throw "游戏正在运行，请先正常退出再恢复。"
}

foreach ($prop in $manifest.files.PSObject.Properties) {
    $name = $prop.Name
    $src = Join-Path $snapshot $name
    $dst = Join-Path $saveDir $name
    $srcHash = (Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash.ToLower()
    if (Test-Path $dst) {
        $dstHash = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash.ToLower()
        $status = if ($srcHash -eq $dstHash) { "一致" } else { "不同" }
    } else {
        $status = "目标缺失"
    }
    Write-Output ("{0}  [{1}]" -f $name, $status)
}

if (-not $Apply) {
    Write-Output "`nDry-run 完成。确认无误后追加 -Apply 执行覆盖恢复。"
    return
}

foreach ($prop in $manifest.files.PSObject.Properties) {
    $name = $prop.Name
    Copy-Item -LiteralPath (Join-Path $snapshot $name) -Destination (Join-Path $saveDir $name) -Force
}
Write-Output "`n已从快照恢复: $snapshot"
