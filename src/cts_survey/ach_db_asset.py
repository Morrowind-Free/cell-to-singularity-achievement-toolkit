"""从打包的 Unity 资源里提取 Virtual_Steam_Ach_DB 的成就定义映射（只读）。

背景：
- ``Virtual_Steam_Ach`` 序列化字段为 ``steamKey / googlePlayId / origin /
  unlockCondition / reqs``；req 为 ``Virtual_Steam_Ach_Req{key, type, amt}``。
- 该 ScriptableObject 被打包进 ``CellToSingularity_Data/sharedassets1.assets``
  （本游戏为 Mono + Unity 序列化，不是 NRBF；这里只做字符串段的启发式归组，
  不重建 Unity 对象图）。
- 尚未在参考存档实例化的官方成就，其底层判定键（req key）只能从这份资源定义里
  取；存档自身只在相关进度推进后才为成就 own 标记建条目。

输出 ``data/generated/ach_db_asset.json``：
``api_name -> {origin, reqs: [{key, type, amt}], blob, located_in_asset}``。

注意：req 的 type/amt 来自 base64 blob 的 protobuf 风格 varint 粗解，键名来自
紧随 blob 的明文字符串；归组按「下一个官方 api 名」切分，属证据级提取，字段语义
以程序集 ``Virtual_Steam_Ach_Req`` 定义为准。
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

from cts_survey.config import ROOT, load_config

GEN_DIR = ROOT / "data" / "generated"

ASSET_REL = Path("CellToSingularity_Data") / "sharedassets1.assets"
ANCHOR = b"Virtual_Steam_Ach_DB"
TOKEN_RE = re.compile(rb"[ -~]{3,}")
BLOB_RE = re.compile(r"^[A-Za-z0-9+/]{12,}={0,2}$")


def _read_uvarint(buf: bytes, pos: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
    return value, pos


def _decode_blob(blob: str) -> dict[str, Any]:
    """粗解 req blob：返回 field2 的 varint 列表（type / amt 重复出现）。"""
    try:
        raw = base64.b64decode(blob + "=" * (-len(blob) % 4))
    except Exception:  # noqa: BLE001
        return {"raw": None, "fields": []}
    fields: list[int] = []
    pos = 0
    while pos < len(raw):
        tag = raw[pos]
        pos += 1
        field_no, wire = tag >> 3, tag & 0x07
        if wire == 0:
            val, pos = _read_uvarint(raw, pos)
            if field_no == 2:
                fields.append(val)
        elif wire == 2:
            ln, pos = _read_uvarint(raw, pos)
            pos += ln
        else:
            break
    return {"raw": raw.hex(), "fields": fields}


def _tokens(asset: bytes, anchor: int) -> list[tuple[int, str]]:
    out = []
    for m in TOKEN_RE.finditer(asset, anchor):
        out.append((m.start(), m.group().decode("utf-8", "replace")))
    return out


def main() -> int:
    cfg = load_config()
    asset = Path(cfg["install_dir"]) / ASSET_REL
    achievements_path = GEN_DIR / "achievements.json"
    ach = json.loads(achievements_path.read_text(encoding="utf-8"))
    official = {e["api_name"]: e for e in ach["official"]}

    raw = asset.read_bytes()
    anchor = raw.find(ANCHOR)
    if anchor < 0:
        raise SystemExit("Virtual_Steam_Ach_DB anchor not found in sharedassets1.assets")

    tokens = _tokens(raw, anchor)
    api_set = set(official)

    entries: dict[str, Any] = {}
    current: str | None = None
    pending_blob: str | None = None
    reqs: list[str] = []

    def flush() -> None:
        nonlocal current, pending_blob, reqs
        if current is not None:
            decoded = _decode_blob(pending_blob) if pending_blob else {"raw": None, "fields": []}
            # 启发式归组在 DB 块末尾可能吞掉后续无关对象的字符串；超过阈值即判定溢出，
            # 只保留开头若干条并打截断标记，避免把噪声键当成 req。
            OVERFLOW = 16
            truncated = len(reqs) > OVERFLOW
            kept = reqs[:OVERFLOW] if truncated else reqs
            entries[current] = {
                "origin": kept[0] if kept else None,
                "req_keys": kept,
                "reqs_truncated": truncated,
                "blob": pending_blob,
                "decoded_fields": decoded["fields"],
                "located_in_asset": True,
            }
        current, pending_blob, reqs = None, None, []

    for _, tok in tokens:
        if tok == ANCHOR.decode():
            continue
        if tok in api_set:
            flush()
            current = tok
            continue
        if current is None:
            continue
        if BLOB_RE.match(tok) and pending_blob is None:
            pending_blob = tok
            continue
        # 其余明文字符串归为 req 键（过滤掉类型名等噪声）
        if tok.startswith(("item_", "stat_", "ac_", "tech_", "ach_", "achievement_", "ab_")):
            reqs.append(tok)

    flush()

    # 回填 official 条目：asset 中是否定义、req 判定键
    missing_asset: list[str] = []
    for api_name, entry in official.items():
        if api_name in entries:
            entry.setdefault("asset", entries[api_name])
        else:
            entry["asset"] = {"located_in_asset": False}
            missing_asset.append(api_name)

    ach["official"] = list(official.values())
    ach["notes"] = (
        ach.get("notes", "")
        + "\nasset 映射来自 sharedassets1.assets 的 Virtual_Steam_Ach_DB 字符串段启发式归组；"
        "present_in_save=false 的成就其底层判定键见 asset.req_keys。"
    )

    GEN_DIR.mkdir(parents=True, exist_ok=True)
    (GEN_DIR / "achievements.json").write_text(
        json.dumps(ach, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (GEN_DIR / "ach_db_asset.json").write_text(
        json.dumps({
            "asset_file": str(ASSET_REL),
            "anchor_offset": anchor,
            "entries": entries,
            "missing_in_asset": missing_asset,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(json.dumps({
        "entries_in_asset": len(entries),
        "official": len(official),
        "missing_in_asset": missing_asset,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
