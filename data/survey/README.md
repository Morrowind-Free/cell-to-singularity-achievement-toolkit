# data/survey（本机扫描输出，gitignore）

由 `tools/refresh_survey.ps1` 在本地生成，可随时重跑覆盖；这些 JSON 含安装路径与
存档清单哈希，**不进仓库**。

| 文件 | 内容 |
|---|---|
| `install.json` | 游戏/引擎/程序集/Steam 库路径、版本、buildid、哈希 |
| `save_manifest.json` | 存档目录文件清单：大小、时间戳、SHA-256（**无正文**） |
| `sample_saves.json` | 安装自带参考存档的元数据与 BinaryFormatter 头解析结果 |
| `extract_report.json` | 本次扫描计数与备注 |

存档只记录大小/时间戳/SHA-256，不保存存档正文。
