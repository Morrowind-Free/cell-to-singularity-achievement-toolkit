# tools/mod — 运行期全成就解锁（BepInEx 插件）

存档定宽补丁只能覆盖**已在存档实例化**的成就；未实例化条目（Reality 类、部分
收集/研究/星座成就）离线 NRBF 层无法新增记录。最终采用运行期 BepInEx 插件，在
游戏进程内直接调 Steamworks 接口把 43 个成就推到 Steam。

## 实测结果

- 游戏：Unity `v6000.0.74.7767536`，Mono，CLR `4.0.30319.42000`，x64。
- 加载器：BepInEx `5.4.23.6` win_x64（Doorstop），链式加载 1 个插件。
- 插件日志（`BepInEx/LogOutput.log`）：

  ```
  Steam ready=True after 1s; instance=True
  Round 0: SetAchievement ok=43/43, StoreStats=True
  Round 1: SetAchievement ok=43/43, StoreStats=True
  Round 2: SetAchievement ok=43/43, StoreStats=True
  ```

- Steam 公开成就页：**Achievements: 43 / 43**，43 条解锁时间标记。

## 工作原理

`UnlockAllPlugin`（BepInPlugin `cts.unlockall`）：

1. `Awake()` 起协程，反射轮询 `SteamManager.Instance` 与 `Initialized`（最多 90s），
   等 Steam 统计接口就绪。
2. 等待 3s 后，连续 3 轮：对 `achievements.json` 的 43 个官方 `api_name` 调
   `Steamworks.SteamUserStats.SetAchievement(key)`，再 `StoreStats()`。
3. 多轮重试覆盖首轮 stats 尚未就绪被丢弃的情况；`SetAchievement` 对已解锁项幂等。

- `SteamUserStats.SetAchievement(string)`、`StoreStats()` 均为 firstpass.dll 内
  Steamworks.NET 静态封装；签名由元数据解析确认（无 `out bool` 重载）。
- 不写本地存档、不改货币/收集/时长，不触碰 lifetime 反作弊判定字段。

## 文件

| 文件 | 作用 |
|---|---|
| `gen_plugin.py` | 读 `data/generated/achievements.json`，生成 `UnlockAll/UnlockAll.cs`（43 键数组） |
| `UnlockAll/UnlockAll.cs` | 插件源码（C# 5，Framework csc 可编译） |
| `build_plugin.ps1` | 用 Windows Framework `csc.exe` 编译到 `UnlockAll/bin/UnlockAll.dll` |
| `UnlockAll/bin/UnlockAll.dll` | 编译产物，部署到游戏目录 `BepInEx/plugins/` |

## 复现步骤

1. 下载 BepInEx `5.4.23.6` win_x64：
   `https://github.com/BepInEx/BepInEx/releases/download/v5.4.23.6/BepInEx_win_x64_5.4.23.6.zip`，
   解压到游戏根目录（`winhttp.dll`、`doorstop_config.ini`、`BepInEx/`）。
2. （可选）改键重生成源码：`.venv\Scripts\python.exe tools\mod\gen_plugin.py`。
3. 编译：`tools\mod\build_plugin.ps1`。
4. 把 `UnlockAll\bin\UnlockAll.dll` 复制到 `<游戏根>\BepInEx\plugins\`。
5. Steam 启动游戏；看 `BepInEx/LogOutput.log` 的 `ok=43/43`。

编译引用：`BepInEx/core/BepInEx.dll`、`Managed/UnityEngine.CoreModule.dll`、
`Managed/UnityEngine.dll`、`Managed/Assembly-CSharp-firstpass.dll`、
`Managed/netstandard.dll`。

## 卸载

删除游戏根目录下的 `BepInEx/`、`winhttp.dll`、`doorstop_config.ini`、
`.doorstop_version`、`changelog.txt` 即回到未注入状态；插件 DLL 在
`BepInEx/plugins/` 内，随目录一并移除。

## 持久化注意

- 解锁状态以 **Steam 云端**为准，`StoreStats()` 已 flush；账号侧持久保存。
- 本地存档 `metaVars` 只保留离线补丁推过的条目 `owned` 标记，其余为平台侧解锁、
  未回写存档。插件每次启动幂等重推；若卸载加载器后游戏按存档做 resync，理论上这
  部分可能被重新评估——需要长期保留全成就状态时保留本插件。
- 本作为挂机类单机，无 VAC；未改动 Steam 客户端与云配置。
