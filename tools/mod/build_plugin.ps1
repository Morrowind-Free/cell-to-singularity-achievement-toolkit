# 编译 UnlockAll BepInEx 插件（仓库 .venv 不需要；用 Windows Framework csc 4.x）。
# 路径从 config/local.json（缺失则 local.example.json）读取，不写死机器目录。
$ErrorActionPreference = "Stop"

$modDir = $PSScriptRoot
$root   = Split-Path -Parent (Split-Path -Parent $modDir)

$cfgPath = Join-Path $root "config\local.json"
if (-not (Test-Path $cfgPath)) { $cfgPath = Join-Path $root "config\local.example.json" }
$config = Get-Content $cfgPath -Raw | ConvertFrom-Json

$game    = $config.install_dir
$managed = Join-Path $game "CellToSingularity_Data\Managed"
$core    = Join-Path $game "BepInEx\core"

$candidates = @(
    "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
    "C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"
)
$csc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $csc) { throw "未找到 .NET Framework csc.exe" }

$src = Join-Path $modDir "UnlockAll\UnlockAll.cs"
$bin = Join-Path $modDir "UnlockAll\bin"
New-Item -ItemType Directory -Force -Path $bin | Out-Null
$out = Join-Path $bin "UnlockAll.dll"

$refs = @(
    (Join-Path $core "BepInEx.dll"),
    (Join-Path $managed "UnityEngine.CoreModule.dll"),
    (Join-Path $managed "UnityEngine.dll"),
    (Join-Path $managed "Assembly-CSharp-firstpass.dll"),
    (Join-Path $managed "netstandard.dll")
)
$missing = $refs | Where-Object { -not (Test-Path $_) }
if ($missing) { throw "编译引用缺失（先装好游戏与 BepInEx）：`n" + ($missing -join "`n") }

$argList = @(
    "/target:library", "/nologo", "/langversion:5",
    "/out:$out"
)
foreach ($r in $refs) { $argList += "/r:$r" }
$argList += $src

& $csc @argList
if ($LASTEXITCODE -ne 0) { throw "csc failed $LASTEXITCODE" }
Write-Output "built $out"
Get-Item $out | Select-Object Name, Length
