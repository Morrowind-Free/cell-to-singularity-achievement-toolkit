# 贡献指南

欢迎提交 issue 与 PR。本仓库是对一款单机游戏存档/成就机制的学习性逆向项目，所有改动
请遵守下面的边界。

## 本地开发

1. 复制配置模板：`Copy-Item config\local.example.json config\local.json`，填入本机
   游戏安装目录与存档目录（`local.json` 已被 gitignore，不会提交）。
2. 创建虚拟环境并安装依赖：

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. 只读调研流水线：`tools\refresh_survey.ps1`（不写游戏目录、不写存档目录）。

## 不要提交的内容

下列路径已在 `.gitignore` 中，属于本机私有产物或可重跑生成的缓存：

- `config/local.json`（本机路径）
- `data/snapshots/`（个人存档副本与哈希清单）
- `data/survey/*.json`（本机安装/存档扫描输出）
- `data/reference_saves/`（从游戏安装目录复制的样本存档）
- `references/*.html`（抓取的 Steam 页面缓存）
- `tools/mod/**/bin/`（编译出的插件 DLL）
- `.venv/`、`__pycache__/`、`*.log`、临时文件

## 派生数据

`data/generated/` 下的 JSON 由调研流水线从程序集与公开成就页提取，不要手工编辑。
修改解析逻辑后，重跑 `tools\refresh_survey.ps1` 再提交更新后的派生数据。

## 代码边界

- `src/cts_survey/` 只读安装与存档元数据；存档只记录大小/时间戳/SHA-256，不保存正文。
- `src/cts_editor/` 只做定宽补丁，且输出必须落在 `data/snapshots/` 副本；受保护主档
  文件名在写入前硬拦截。不要在补丁器里新增/删除 NRBF 记录。
- 插件源码由 `tools/mod/gen_plugin.py` 从 `achievements.json` 生成，请勿手改
  `UnlockAll.cs`；C# 需兼容 .NET Framework `csc`（C# 5，不用字符串插值等新语法）。

## 提交 issue 时请附上

- 游戏版本 / Unity 版本 / Steam buildid（见 `data/survey/install.json`，注意隐去个人
  账号信息）；
- 复现步骤、相关日志片段与期望行为。
