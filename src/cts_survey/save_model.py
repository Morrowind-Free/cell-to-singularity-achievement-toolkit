"""参考存档的对象图解读与字节级往返验收。

本模块只处理仓库内 ``data/reference_saves/`` 下由安装目录
``StreamingAssets/Convention|Press/`` 复制来的样本；主档**不经过本模块**，只读
哈希/大小/时间戳（见 ``survey.py`` 的 ``collect_save_manifest``）。

依赖（仓库 ``.venv``，非系统 Python）：

- ``nrbf`` 0.1.x：纯标准库 NRBF 读取器，把流还原成纯 Python 对象图；
  ``__class__`` 键保留 .NET 类型名。只读，不能回写。
- ``dnbflib`` 1.1.x：读取 / 索引 / 重建 NRBF 流；``DNBFDocument.to_bytes()``
  用于「解析 → 原样重写」字节级往返验收。

解析与往返以这两个第三方库为准；自写代码只做封装、摘要与补丁定位，不实现 NRBF
编码器、不新增/删除记录。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from cts_survey.config import ROOT

REF_DIR = ROOT / "data" / "reference_saves"
GEN_DIR = ROOT / "data" / "generated"

# SaveFile 顶层集合（与 Assembly-CSharp 中 SaveFile 字段对应）
DICT_COLLECTIONS = [
    "metaVars", "customVars", "mainItems", "dinoItems", "beyondItems",
    "eventItems", "stateVars", "timers",
]
LIST_COLLECTIONS = ["mainRanks", "dinoRanks", "beyondRanks", "eventRanks"]

ACH_KEY_PREFIXES = ("achievement_", "ach_")
STAT_KEY_PREFIXES = ("stat_",)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------- 读取（nrbf 对象图） ----------


def load_graph(path: Path) -> Any:
    """用 nrbf 把存档流还原成纯 Python 对象图。"""
    import nrbf  # 延迟导入：survey 主流程在系统 Python 上跑，不强制装第三方包

    return nrbf.loads(path.read_bytes())


def _is_achievement_key(key: str) -> bool:
    return key.startswith(ACH_KEY_PREFIXES)


def _is_stat_key(key: str) -> bool:
    return key.startswith(STAT_KEY_PREFIXES)


def _item_save_state(entry: Any) -> dict[str, Any]:
    """ItemSaveData 解锁状态；兼容缺失字段。"""
    if not isinstance(entry, dict):
        return {"raw_type": type(entry).__name__}
    owned = entry.get("owned")
    return {
        "owned": owned,
        "ownedExponent": entry.get("ownedExponent"),
        "progress": entry.get("progress"),
        "unlocked": isinstance(owned, (int, float)) and owned > 0,
    }


def summarize_graph(graph: Any) -> dict[str, Any]:
    """提取顶层集合规模与成就/统计键清单（不下钻到全部条目值）。"""
    if not isinstance(graph, dict):
        return {"root_class": type(graph).__name__}

    summary: dict[str, Any] = {
        "root_class": graph.get("__class__"),
        "collections": {},
        "achievements": {},
        "stats": {},
    }

    for name in DICT_COLLECTIONS:
        coll = graph.get(name)
        if not isinstance(coll, dict):
            continue
        summary["collections"][name] = len(coll)
        for key, entry in coll.items():
            if _is_achievement_key(key):
                bucket = summary["achievements"].setdefault(key, {})
                if name == "customVars":
                    bucket[name] = {"unlocked": str(entry) == "1", "raw": entry}
                elif name == "stateVars":
                    bucket[name] = {"unlocked": bool(entry), "raw": entry}
                else:
                    bucket[name] = _item_save_state(entry)
            elif _is_stat_key(key):
                summary["stats"][key] = (
                    str(entry) if not isinstance(entry, dict) else _item_save_state(entry)
                )

    for name in LIST_COLLECTIONS:
        coll = graph.get(name)
        if isinstance(coll, list):
            summary["collections"][name] = len(coll)

    return summary


# ---------- 字节往返（dnbflib） ----------


def roundtrip(path: Path) -> dict[str, Any]:
    """用 dnbflib 解析后原样重建，逐字节比对。"""
    from dnbflib import DNBFDocument

    raw = path.read_bytes()
    doc = DNBFDocument.open(path)
    try:
        rebuilt = doc.to_bytes()
    finally:
        doc.close()
    return {
        "file": path.name,
        "size": len(raw),
        "sha256": sha256(raw),
        "rebuilt_size": len(rebuilt),
        "rebuilt_sha256": sha256(rebuilt),
        "roundtrip_identical": rebuilt == raw,
    }


# ---------- 主流程 ----------


def analyze_all() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    files = sorted(REF_DIR.glob("*.gd"))
    if not files:
        raise SystemExit(f"no reference saves in {REF_DIR}")

    roundtrips: list[dict[str, Any]] = []
    graphs: dict[str, Any] = {}
    summaries: dict[str, Any] = {}

    for path in files:
        rt = roundtrip(path)
        roundtrips.append(rt)
        try:
            graph = load_graph(path)
            summaries[path.name] = summarize_graph(graph)
            graphs[path.name] = graph
        except Exception as exc:  # noqa: BLE001 - 记录解析异常
            summaries[path.name] = {"error": f"{type(exc).__name__}: {exc}"}

    roundtrip_report = {
        "roundtrip_engine": "dnbflib DNBFDocument.to_bytes() 解析后原样重建",
        "graph_engine": "nrbf.loads 还原纯 Python 对象图",
        "all_identical": all(item["roundtrip_identical"] for item in roundtrips),
        "files": roundtrips,
    }

    save_graph = {
        "note": "仅含安装自带的参考存档；主档正文不进仓库。",
        "collections_schema": {
            "dict": DICT_COLLECTIONS,
            "list": LIST_COLLECTIONS,
        },
        "saves": summaries,
    }

    achievements = merge_achievements(summaries)
    return roundtrip_report, save_graph, achievements


def merge_achievements(summaries: dict[str, Any]) -> dict[str, Any]:
    """跨参考档合并成就键：标记出现在哪些集合、各档是否解锁。"""
    by_key: dict[str, Any] = {}
    for save_name, summary in summaries.items():
        for key, state in summary.get("achievements", {}).items():
            entry = by_key.setdefault(key, {
                "steam_api_name": key,
                "display_name": None,
                "internal_ach": None,
                "collections": sorted(state.keys()),
                "in_saves": {},
            })
            entry["collections"] = sorted(set(entry["collections"]) | set(state.keys()))
            unlocked = any(
                isinstance(v, dict) and v.get("unlocked") for v in state.values()
            )
            entry["in_saves"][save_name] = {"unlocked": unlocked}

    ordered = dict(sorted(by_key.items()))
    unlocked_late = [
        k for k, v in ordered.items()
        if any(s.get("unlocked") for s in v["in_saves"].values())
    ]
    return {
        "steam_appid": 977400,
        "steam_expected_count": 43,
        "note": (
            "steam_api_name 来自存档键名；display_name 对照见 achievements.json。"
            "存档里的 ach_/achievement_ 键含各章节内部条目，数量多于 Steam 实际 "
            "43 项，以 Steam schema 去重。"
        ),
        "by_key": ordered,
        "keys_seen": len(ordered),
        "any_unlocked_in_reference": unlocked_late,
    }


def main() -> int:
    GEN_DIR.mkdir(parents=True, exist_ok=True)
    roundtrip_report, save_graph, achievements = analyze_all()

    (GEN_DIR / "roundtrip_report.json").write_text(
        json.dumps(roundtrip_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (GEN_DIR / "save_graph.json").write_text(
        json.dumps(save_graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # achievements.json 由 steam_schema.py 用官方清单回填；这里仅留合并统计备注。

    print(json.dumps({
        "all_identical": roundtrip_report["all_identical"],
        "files": [
            {"file": f["file"], "size": f["size"], "identical": f["roundtrip_identical"]}
            for f in roundtrip_report["files"]
        ],
        "achievement_keys": achievements["keys_seen"],
        "any_unlocked_in_reference": len(achievements["any_unlocked_in_reference"]),
    }, ensure_ascii=False, indent=2))
    return 0 if roundtrip_report["all_identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
