"""全程序集方法扫描：官方成就 API 名 ↔ 内部条目键 / 判定方法 定位。

`dnmeta.py` 只摘 WANT_TYPES 白名单类型；本模块遍历全部 TypeDef，用 IL 扫描器
找每个方法体里的 ldstr 字面量，把引用了官方成就 API 名的方法连同其内部条目键、
调用目标落库，用于核对样本中未实例化成就的存档键与判定来源。

只读程序集；结果写 `data/generated/achievement_method_map.json`。
运行：仓库 `.venv`（依赖 dnfile）。
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

from cts_survey.config import ROOT, load_config
from cts_survey.dnmeta import Meta
from cts_survey.il import IlScanner

DLL_REL = Path("CellToSingularity_Data") / "Managed" / "Assembly-CSharp.dll"
OUT = ROOT / "data" / "generated" / "achievement_method_map.json"
ACH_JSON = ROOT / "data" / "generated" / "achievements.json"

# 内部条目键前缀（用来从方法字符串里挑出 FindItem/判定读的存档键）
INTERNAL_PREFIXES = ("item_", "i_", "d_", "tech_", "ach_", "ac_", "sty_",
                     "stat_", "bundle_", "store_", "glitch_", "evt_")


def _official_api_names() -> set[str]:
    if ACH_JSON.is_file():
        data = json.loads(ACH_JSON.read_text(encoding="utf-8"))
        return {row["api_name"] for row in data["official"]}
    return set()


def _internal_keys(strings: list[str]) -> list[str]:
    keys = []
    for s in strings:
        if isinstance(s, str) and s.startswith(INTERNAL_PREFIXES) and s not in keys:
            keys.append(s)
    return keys


def main() -> int:
    cfg = load_config()
    dll = Path(cfg["install_dir"]) / DLL_REL
    meta = Meta(dll)
    il = IlScanner(meta)
    official = _official_api_names()

    api_to_methods: dict[str, list[dict[str, Any]]] = {}
    scanned = 0

    for td in meta.typedefs:
        owner = f"{td.TypeNamespace}.{td.TypeName}".strip(".")
        for mref in td.MethodList:
            row = mref.row
            if not row.Rva:
                continue
            scanned += 1
            try:
                scan = il.scan(row.Rva)
            except (struct.error, IndexError, ValueError):
                continue
            strings = scan.get("strings", [])
            calls = scan.get("calls", [])
            hit = [s for s in strings if s in official]
            if not hit:
                continue
            entry = {
                "type": owner,
                "method": str(row.Name),
                "api_names": hit,
                "internal_keys": _internal_keys(strings),
                "strings": [s for s in strings if isinstance(s, str)],
                "calls": sorted(set(calls)),
            }
            for api in hit:
                api_to_methods.setdefault(api, []).append(entry)

    report = {
        "assembly": dll.name,
        "methods_scanned": scanned,
        "official_api_count": len(official),
        "mapped_api": sorted(api_to_methods),
        "unmapped_api": sorted(official - set(api_to_methods)),
        "api_to_methods": api_to_methods,
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 回填 achievements.json：internal_ach = 该成就对应的内部子类（Ach_*/Ab_*/Trophy）。
    # 方法体里还会引用 AchievementSystem/ItemDefs 等框架类型，归入 related_types，
    # 不作为成就自身类。internal_keys 噪声过大（整方法体前缀命中），不在此回填；
    # 精确 req 键以 ach_db_asset.json 为准。
    if ACH_JSON.is_file():
        ach = json.loads(ACH_JSON.read_text(encoding="utf-8"))
        import re
        ach_re = re.compile(r"^(Ach_|Ab_)")
        for entry in ach["official"]:
            api = entry["api_name"]
            methods = api_to_methods.get(api, [])
            classes = sorted({
                m["type"].split(".")[-1] for m in methods if m.get("type")
            })
            own = [
                c for c in classes
                if ach_re.match(c) or c.endswith("Trophy")
            ]
            entry["internal_ach"] = own or None
            entry["related_types"] = [c for c in classes if c not in own] or None
        ACH_JSON.write_text(
            json.dumps(ach, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    print(json.dumps({
        "methods_scanned": scanned,
        "mapped": len(api_to_methods),
        "unmapped": report["unmapped_api"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
