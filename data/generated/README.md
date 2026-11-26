# data/generated（派生数据）

从安装目录/程序集/公开成就页扫描提取，不手工抄写；重跑
`tools/refresh_survey.ps1` 可再生成。这些是程序集/公开页面的提取结果，不含个人
存档正文。

| 文件 | 内容 | 生成模块 |
|---|---|---|
| `achievement_tokens.json` | 程序集内 `ACH_*` 标记、成就源文件路径、Steam 集成类型标记（原始证据） | `survey.py` |
| `assembly_types.json` | dnfile 提取的类型/字段/方法/IL 字符串与调用引用 | `dnmeta.py` |
| `roundtrip_report.json` | 参考存档「解析 → dnbflib 重建」逐字节一致验收结果 | `save_model.py` |
| `save_graph.json` | 参考存档对象图摘要：集合规模、成就/统计键与各档解锁标记 | `save_model.py` |
| `achievements.json` | 官方 43 项（API 名/显示名/描述/隐藏/图标/存档命中）+ `internal_only` 内部条目；`asset` 段回填 req 键 | `steam_schema.py` → `ach_db_asset.py` |
| `achievement_method_map.json` | 全程序集方法扫描：API 名 ↔ 内部键/判定方法/调用目标 | `ach_map.py` |
| `ach_db_asset.json` | `sharedassets1.assets` 内 `Virtual_Steam_Ach_DB`：api 名 ↔ origin/req 键/blob 粗解 | `ach_db_asset.py` |

> `internal_only` 是存档/程序集里出现、但不在官方 43 项内的内部条目，不要当 Steam
> 成就推送。
