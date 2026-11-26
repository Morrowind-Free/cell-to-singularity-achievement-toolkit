$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

$cfgPath = Join-Path $root "config\local.json"
if (-not (Test-Path $cfgPath)) { $cfgPath = Join-Path $root "config\local.example.json" }
$config = Get-Content $cfgPath -Raw | ConvertFrom-Json
$systemPython = $config.python
if (-not (Test-Path -LiteralPath $systemPython)) {
    throw "Python not found: $systemPython"
}

$env:PYTHONPATH = Join-Path $root "src"

# 1. 只读元数据扫描（系统 Python，标准库）：安装信息、存档哈希、程序集标记。
& $systemPython -m cts_survey
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2. 以下模块依赖仓库 .venv 里的第三方包（见 requirements.txt）。
$venvPython = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    throw "仓库 .venv 缺失：请先创建并安装依赖`n  $venvPython -m pip install -r requirements.txt"
}

# 2a. 程序集元数据：类型/字段/方法/IL 引用 -> data/generated/assembly_types.json
& $venvPython -m cts_survey.dnmeta
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2b. 参考存档对象图 + 字节往返验收 -> roundtrip_report.json / save_graph.json
& $venvPython -m cts_survey.save_model
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2c. 官方成就清单 ↔ 存档键对照 -> achievements.json
& $venvPython -m cts_survey.steam_schema
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2d. 全程序集方法扫描：API 名 ↔ 内部键/判定方法 -> achievement_method_map.json
& $venvPython -m cts_survey.ach_map
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2e. 打包资源里的成就定义：api 名 ↔ 底层 req 键 -> ach_db_asset.json（回填 achievements.json）
& $venvPython -m cts_survey.ach_db_asset
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
