"""存档补丁器：在快照副本上对已实例化的官方成就做定宽字节补丁。

路线与边界（见 ``docs/04-改档方案与复现流程.md``）：

- 只做**定宽**修改：``ItemSaveData.owned`` 是 double（8 字节），0.0 → 1.0 不改变
  记录尺寸；``customVars`` 的 ``"0"`` → ``"1"`` 同长。不新增/删除字典条目，因此
  不触碰 NRBF 记录长度、数组计数与对象表。
- 未在存档里实例化的成就（``present_in_save=false``）无法用定宽补丁写入；其底层
  判定键来自 ``ach_db_asset.json``，需在运行期满足 req 或由游戏自身解锁补推。
- 写入目标**只能**是 ``data/snapshots/`` 下的副本；检测到主档文件名直接拒绝。
- 每次写入后强制往返校验：nrbf 重新解析目标 owned==1.0，dnbflib 可打开且尺寸不变。

主档（``savedGames.gd`` / ``savedGames2.gd`` / ``savedGamesDeepBackup.gd``）在任何
情况下都不被本模块写入。
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cts_survey.config import ROOT
from cts_editor import offsets

GEN_DIR = ROOT / "data" / "generated"
SNAP_DIR = ROOT / "data" / "snapshots"

PROTECTED_NAMES = {
    "savedGames.gd",
    "savedGames2.gd",
    "savedGamesDeepBackup.gd",
}

OWNED_UNLOCKED = 1.0


@dataclass
class AchievementPlan:
    api_name: str
    display_name: str
    action: str  # set_owned | set_flag_string | not_instantiated
    owned_offset: int | None = None
    current_owned: float | None = None
    current_flag: str | None = None
    req_keys: list[str] = field(default_factory=list)
    note: str = ""


def _load_official() -> list[dict[str, Any]]:
    data = json.loads((GEN_DIR / "achievements.json").read_text(encoding="utf-8"))
    return data["official"]


def build_plan(save_path: Path) -> list[AchievementPlan]:
    """解析存档，为每个官方成就生成补丁计划（不写盘）。"""
    raw = save_path.read_bytes()
    parser, root = offsets.parse(raw)

    meta = root.get("metaVars", {}) if isinstance(root, dict) else {}
    custom = root.get("customVars", {}) if isinstance(root, dict) else {}

    plan: list[AchievementPlan] = []
    for entry in _load_official():
        api = entry["api_name"]
        asset = entry.get("asset", {}) or {}
        req_keys = asset.get("req_keys", []) or []

        if api in meta:
            located = parser.locate_item(api)
            if located is not None:
                plan.append(AchievementPlan(
                    api_name=api,
                    display_name=entry.get("display_name"),
                    action="set_owned",
                    owned_offset=located.owned_offset,
                    current_owned=located.owned,
                    req_keys=req_keys,
                    note="metaVars.ItemSaveData.owned 定宽 double 补丁",
                ))
                continue
            plan.append(AchievementPlan(
                api_name=api, display_name=entry.get("display_name"),
                action="not_instantiated", req_keys=req_keys,
                note="metaVars 有条目但定位失败，需人工核对",
            ))
        elif api in custom:
            plan.append(AchievementPlan(
                api_name=api, display_name=entry.get("display_name"),
                action="set_flag_string", current_flag=str(custom[api]),
                req_keys=req_keys,
                note="customVars 字符串标记（次要编码，主判定以 metaVars owned 为准）",
            ))
        else:
            plan.append(AchievementPlan(
                api_name=api, display_name=entry.get("display_name"),
                action="not_instantiated", req_keys=req_keys,
                note="存档未实例化；需满足 req 或运行期解锁",
            ))
    return plan


def _assert_not_protected(dst: Path) -> None:
    if dst.name in PROTECTED_NAMES:
        raise SystemExit(f"拒绝写入受保护主档：{dst.name}")
    try:
        dst.resolve().relative_to(SNAP_DIR.resolve())
    except ValueError as exc:
        raise SystemExit(f"补丁只能写到 {SNAP_DIR} 下：{dst}") from exc


def apply_plan(plan: list[AchievementPlan], src: Path, dst: Path) -> dict[str, Any]:
    """在副本上执行定宽补丁并往返校验。返回校验报告。"""
    dst = dst if dst.is_absolute() else ROOT / dst
    src = src if src.is_absolute() else ROOT / src
    _assert_not_protected(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    data = bytearray(src.read_bytes())

    patched: list[str] = []
    skipped: list[str] = []
    for item in plan:
        if item.action == "set_owned" and item.owned_offset is not None:
            struct.pack_into("<d", data, item.owned_offset, OWNED_UNLOCKED)
            patched.append(item.api_name)
        else:
            skipped.append(item.api_name)

    dst.write_bytes(bytes(data))

    # 往返校验 1：nrbf 重新解析，目标 owned 应为 1.0
    _, root2 = offsets.parse(dst.read_bytes())
    verify: dict[str, Any] = {}
    for item in plan:
        if item.action != "set_owned":
            continue
        entry = root2.get("metaVars", {}).get(item.api_name)
        verify[item.api_name] = (
            isinstance(entry, dict) and float(entry.get("owned", 0.0)) == OWNED_UNLOCKED
        )

    # 往返校验 2：dnbflib 可打开重建，尺寸不变
    import dnbflib
    doc = dnbflib.DNBFDocument.open(dst)
    try:
        rebuilt = doc.to_bytes()
    finally:
        doc.close()

    report = {
        "source": src.name,
        "destination": str(dst.relative_to(ROOT)),
        "patched": patched,
        "skipped": skipped,
        "verify_owned_ok": verify,
        "all_owned_verified": all(verify.values()) if verify else True,
        "size_original": src.stat().st_size,
        "size_patched": dst.stat().st_size,
        "size_preserved": len(rebuilt) == dst.stat().st_size,
        "dnbflib_rebuild_ok": True,
    }
    return report


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Cell to Singularity 存档定宽补丁器（仅快照副本）")
    parser.add_argument("source", type=Path, help="源存档（参考档或快照副本，不被修改）")
    parser.add_argument("--dst", type=Path, help="输出副本（必须在 data/snapshots/ 下）")
    parser.add_argument("--plan-only", action="store_true", help="只输出补丁计划，不写盘")
    args = parser.parse_args()

    plan = build_plan(args.source)
    summary = {
        "total": len(plan),
        "set_owned": [p.api_name for p in plan if p.action == "set_owned"],
        "set_flag_string": [p.api_name for p in plan if p.action == "set_flag_string"],
        "not_instantiated": [p.api_name for p in plan if p.action == "not_instantiated"],
        "plan": [p.__dict__ for p in plan],
    }

    if args.plan_only:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if args.dst is None:
        raise SystemExit("写盘模式需要 --dst；或用 --plan-only 只出计划")
    report = apply_plan(plan, args.source, args.dst)
    report["plan_summary"] = {
        "set_owned": len(summary["set_owned"]),
        "set_flag_string": len(summary["set_flag_string"]),
        "not_instantiated": len(summary["not_instantiated"]),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["all_owned_verified"] and report["size_preserved"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
