# cts_editor（定宽存档补丁器）

在备份快照副本上定位并修改官方成就标记，改后强制往返校验；**主档路径被硬编码拦截，
本模块不会写入受保护的三个 `.gd`**。

## 工具链与已证实的限制

- 读取/对象图：`nrbf`（`cts_survey.save_model`）。
- 往返重建：`dnbflib` `DNBFDocument.open(...).to_bytes()`（5 个参考存档逐字节一致）。
- **dnbflib 高层 `.set()` 够不到字典内联条目**：`metaVars` 条目多为内联在
  `KeyValuePair` 记录里的 `ItemSaveData`，`editable:false`，高层 mutation 不可达。
  因此改写不走高层 mutation，改用**仪器化解析器记录字节偏移 + 定宽字节补丁**。

## 模块

| 文件 | 作用 |
|---|---|
| `offsets.py` | 子类化 `nrbf.NRBFParser`，记录每个成员值、`BinaryObjectString` 体的字节偏移；按字典键定位 `ItemSaveData.owned` 偏移 |
| `patcher.py` | 读 `achievements.json` 官方 43 项 → 生成补丁计划 → 在快照副本上做定宽 double 补丁 → nrbf 重解析 + dnbflib 重建双校验 |

## 补丁路线（定宽，不改记录尺寸）

- `metaVars[<api>].owned`：double，8 字节，`0.0 → 1.0`，记录长度不变。
- `customVars[<api>]`：字符串 `"0" → "1"`，同长；补丁器只处理 `owned`，不自动改写
  `customVars`（主判定以 `metaVars.owned` 为准，customVars 是次要编码）。
- **不新增/删除字典条目**：未实例化的成就（`present_in_save=false`）无法用定宽补丁写入；
  其底层判定键见 `data/generated/ach_db_asset.json`，需满足 req 或走运行期解锁。

## 用法（仓库 `.venv`）

```powershell
$env:PYTHONPATH = "src"

# 只出计划：分类 set_owned / set_flag_string / not_instantiated，不写盘
.\.venv\Scripts\python.exe -m cts_editor.patcher data\reference_saves\NewPlayer.gd --plan-only

# 在快照副本上打补丁并往返校验（--dst 必须在 data\snapshots\ 下）
.\.venv\Scripts\python.exe -m cts_editor.patcher `
  data\reference_saves\NewPlayer.gd --dst data\snapshots\NewPlayer_patched.gd
```

校验报告字段：`patched`（已置 owned 的 api 名）、`verify_owned_ok`（重解析后逐项 owned==1.0）、
`size_preserved`（重建流尺寸不变）、`all_owned_verified`。退出码 0 表示全部校验通过。

## 实测结果（参考档 `NewPlayer.gd`）

- 已实例化的 `metaVars` 条目可定宽置 `owned=1.0`；重解析全部回读为 `1.0`，补丁前后
  尺寸不变，dnbflib 可打开重建。
- 未实例化条目列入 `not_instantiated`，不在本层处理。

## 安全边界

- `--dst` 文件名命中 `savedGames.gd` / `savedGames2.gd` / `savedGamesDeepBackup.gd`
  直接报错退出；目标不在 `data/snapshots/` 下也拒绝写入。
- 本模块只读源存档；所有改动只落在输出副本。回拷主档前须先
  `tools/backup_save.ps1` 备份，并通过 `docs/04` 的往返/云存档校验。
