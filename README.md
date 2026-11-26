# Cell to Singularity — 存档/成就机制分析与全成就工具链

针对《**Cell to Singularity - Evolution Never Ends**》（Steam AppID **977400**，Unity 6 /
Mono）的逆向调研与工具集：解析其 .NET BinaryFormatter 存档格式、定位成就判定与 Steam
推送链路，并提供两条把成就推到 Steam 的可复现路线。目标构建版本实测 **43 / 43** 成就
全部解锁。

> ⚠️ **免责声明**：本仓库仅用于学习 .NET 序列化格式、Unity Mono 逆向与 Steamworks 集成
> 机制。所有脚本只操作你**自己本机**的安装与存档；请勿用于多人游戏、排行榜竞争或
> 绕过付费内容。改动游戏/成就可能违反游戏最终用户许可协议，风险与后果由使用者自行
> 承担。仓库不包含任何游戏资源、Steam 客户端文件或第三方运行时二进制。

## 两条路线

1. **离线存档补丁**（`src/cts_editor/`）：存档是明文 NRBF 对象图，定位
   `metaVars[<api>].owned` 偏移，在快照副本上做定宽 double 补丁并做 nrbf 回读 +
   dnbflib 重建双校验。只能覆盖**已在存档实例化**的条目，不新增/删除 NRBF 记录。
2. **运行期 BepInEx 插件**（`tools/mod/`）：对离线层无法新增的未实例化成就，在游戏
   进程内经 Steamworks.NET 直接 `SetAchievement` + `StoreStats` 推送。这是最终闭环
   采用的路线。

机制细节见 `docs/`：

| 文档 | 内容 |
|---|---|
| `docs/01-目标游戏与环境.md` | 目标游戏版本、程序集、Steam 集成类型、参考存档布局 |
| `docs/02-存档格式与边界.md` | NRBF 对象图结构、字段、校验和结论、写入边界、Steam 云存档 |
| `docs/03-成就机制调研.md` | 成就落盘位置、运行时推送链路、类型事实、分类预判 |
| `docs/04-改档方案与复现流程.md` | 从配置到离线补丁、往返校验、运行期插件的完整复现流程 |

## 仓库结构

```
config/local.example.json   # 路径模板；复制为 local.json 后填本机路径（gitignore）
src/cts_survey/             # 只读调研：安装/存档元数据扫描、NRBF 对象图与往返、
                            # 程序集元数据/IL 扫描、成就 ↔ req 键提取
src/cts_editor/             # 定宽存档补丁器：偏移定位 + 快照副本双校验
tools/
  refresh_survey.ps1        # 一键重跑只读扫描/解析/对照，结果写回 data/
  backup_save.ps1           # 备份当前存档到 data/snapshots/（游戏须先退出）
  restore_save.ps1          # 从快照恢复（默认 dry-run，-Apply 才覆盖）
  mod/                      # BepInEx 全成就解锁插件：源码生成 + 编译脚本 + 说明
data/generated/             # 从程序集/公开成就页提取的派生数据（可重跑生成）
data/reference_saves/       # 本地参考存档样本（gitignore，从安装目录复制）
data/survey/                # 本机安装/存档扫描输出（gitignore，可重跑生成）
references/                 # 公开成就清单中文对照与来源链接
```

## 环境与依赖

- Windows（游戏为 Windows x64 Mono 构建；PowerShell 脚本面向 Windows）。
- Python 3（只读元数据扫描用标准库；NRBF/元数据解析用仓库 `.venv`）。
- 运行期插件编译：Windows 自带 .NET Framework `csc.exe`（v4.0.30319）。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 快速开始

1. 复制配置模板并填本机路径：

   ```powershell
   Copy-Item config\local.example.json config\local.json
   ```

2. 重跑只读调研（不写游戏目录、不写存档目录）：

   ```powershell
   tools\refresh_survey.ps1
   ```

3. 离线补丁（计划预览 / 快照副本双校验）。参考存档样本不随仓库提交，先按
   `docs/01` 把安装目录 `StreamingAssets/Convention|Press/` 下的 `.gd` 复制到
   `data/reference_saves/`：

   ```powershell
   $env:PYTHONPATH = "src"
   .\.venv\Scripts\python.exe -m cts_editor.patcher data\reference_saves\NewPlayer.gd --plan-only
   .\.venv\Scripts\python.exe -m cts_editor.patcher data\reference_saves\NewPlayer.gd --dst data\snapshots\out.gd
   ```

4. 运行期插件（详见 `tools/mod/README.md`）：

   ```powershell
   .\.venv\Scripts\python.exe tools\mod\gen_plugin.py   # 由 achievements.json 生成源码
   tools\mod\build_plugin.ps1                            # 编译 UnlockAll.dll
   # 把 tools\mod\UnlockAll\bin\UnlockAll.dll 放进 <游戏根>\BepInEx\plugins\ 后启动游戏
   ```

## 派生数据

`data/generated/` 下的 JSON 由 `refresh_survey.ps1` 流水线从游戏程序集与公开成就页
提取，不手工抄写：43 项官方成就对照、程序集类型/方法、req 键、存档对象图摘要、
往返验收报告等。字段含义见各子目录 `README.md`。

## 贡献

参见 [CONTRIBUTING.md](CONTRIBUTING.md)：本地开发设置、不可提交的本机产物边界、派生
数据重跑方式与代码约束。

## 许可

本仓库自有代码采用 [MIT License](LICENSE)。仓库不附带 BepInEx、Steamworks.NET、
Unity 或游戏本体的任何代码/资源；这些第三方组件各自遵循其原始许可。
