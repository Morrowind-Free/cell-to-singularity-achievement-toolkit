"""Steam 成就官方清单 ↔ 存档键 对照。

数据源：Steam 社区成就页 ``https://steamcommunity.com/stats/977400/achievements/``
SSR 内嵌的 react-query 缓存（含 ``api_name`` / ``name`` / ``description`` /
``hidden`` / ``internal_key`` / 图标哈希）。优先解析本地缓存的
``references/steam_achievements_raw.html``；缺失时从公开页面下载（该 HTML 为抓取
缓存，已 gitignore，不进仓库）。

输出 ``data/generated/achievements.json``：

- ``official``：Steam 实际暴露的 43 项，逐项挂接在参考存档中的命中位置与
  解锁状态；
- ``internal_only``：存档/程序集里出现、但不在官方 43 项内的内部条目
  （章节徽章、活动、支线等），改档时**不要**把它们当 Steam 成就推。
"""

from __future__ import annotations

import html
import json
import re
import urllib.request
from pathlib import Path
from typing import Any

from cts_survey.config import ROOT

ACHIEVEMENTS_URL = "https://steamcommunity.com/stats/977400/achievements/"
HTML_PATH = ROOT / "references" / "steam_achievements_raw.html"
SAVE_GRAPH = ROOT / "data" / "generated" / "save_graph.json"
OUT_PATH = ROOT / "data" / "generated" / "achievements.json"


def _load_html() -> str:
    """读本地缓存 HTML；缺失时从公开成就页下载并缓存到 references/。"""
    if HTML_PATH.is_file():
        return HTML_PATH.read_text(encoding="utf-8")
    req = urllib.request.Request(ACHIEVEMENTS_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    HTML_PATH.parent.mkdir(parents=True, exist_ok=True)
    HTML_PATH.write_text(text, encoding="utf-8")
    return text

API_RE = re.compile(
    r'\{"internal_key":(?P<key>\d+),"api_name":"(?P<api>[^"]+)",'
    r'"name":"(?P<name>[^"]*)","description":"(?P<desc>[^"]*)",'
    r'"hidden":(?P<hidden>true|false)'
)


def _decode_embedded_json(o: Any) -> Any:
    """SSR 缓存把数据二次编码成字符串；递归把可解析的字符串还原成对象。"""
    if isinstance(o, str):
        s = o.strip()
        if s.startswith(("{", "[")) and ("api_name" in s or "achievements" in s):
            try:
                return _decode_embedded_json(json.loads(s))
            except Exception:  # noqa: BLE001
                return o
        return o
    if isinstance(o, dict):
        return {k: _decode_embedded_json(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_decode_embedded_json(v) for v in o]
    return o


def parse_community_html(text: str) -> list[dict[str, Any]]:
    """从社区成就页 HTML 提取官方成就行。

    优先走 SSR JSON 递归解码；失败再退回正则直接扫（转义引号兼容）。
    """
    rows: list[dict[str, Any]] = []
    m = re.search(r'id="valve-ssr-data"[^>]*>(.*?)</script>', text, re.S)
    if m:
        data = _decode_embedded_json(json.loads(html.unescape(m.group(1))))

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                if "api_name" in node:
                    rows.append(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(data)

    if not rows:  # 兜底：正则容忍反斜杠转义引号
        for match in API_RE.finditer(text.replace('\\"', '"')):
            rows.append({
                "internal_key": int(match.group("key")),
                "api_name": match.group("api"),
                "name": match.group("name"),
                "description": match.group("desc"),
                "hidden": match.group("hidden") == "true",
            })

    # 去重，保留出现顺序
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for row in rows:
        api = row["api_name"]
        if api in seen:
            continue
        seen.add(api)
        unique.append({
            "internal_key": row.get("internal_key"),
            "api_name": api,
            "display_name": row.get("name"),
            "description": row.get("description"),
            "hidden": bool(row.get("hidden", False)),
            "icon_achieved": row.get("icon_achieved"),
            "icon_unachieved": row.get("icon_unachieved"),
        })
    return unique


def _unlocked(state: dict[str, Any]) -> bool:
    return any(isinstance(v, dict) and v.get("unlocked") for v in state.values())


def _save_lookup(save_graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """把各档成就状态拍平成 api_name -> {save_name -> {unlocked, collections}}。"""
    lookup: dict[str, dict[str, Any]] = {}
    for save_name, summary in save_graph.get("saves", {}).items():
        for key, state in summary.get("achievements", {}).items():
            lookup.setdefault(key, {})[save_name] = {
                "unlocked": _unlocked(state),
                "state": state,
            }
    return lookup


def main() -> int:
    text = _load_html()
    official = parse_community_html(text)

    save_graph = json.loads(SAVE_GRAPH.read_text(encoding="utf-8")) if SAVE_GRAPH.is_file() else {}
    lookup = _save_lookup(save_graph)

    official_names = {row["api_name"] for row in official}
    for row in official:
        state = lookup.get(row["api_name"])
        collections = sorted({
            c for save in (state or {}).values() for c in save["state"]
        })
        row["save"] = {
            "present_in_save": state is not None,
            "collections": collections,
            "in_saves": state or {},
        }

    internal_only = {
        key: state for key, state in sorted(lookup.items())
        if key not in official_names
    }

    report = {
        "steam_appid": 977400,
        "source": "https://steamcommunity.com/stats/977400/achievements/",
        "evidence_file": "references/steam_achievements_raw.html",
        "official_count": len(official),
        "official": official,
        "internal_only_count": len(internal_only),
        "internal_only": internal_only,
        "notes": (
            "official 为 Steam 实际暴露成就；internal_only 是存档内出现的内部条目"
            "（徽章/活动/支线），不推 Steam。存档命中状态来自 data/generated/"
            "save_graph.json 的参考样本；主档不经过本模块解析。"
        ),
    }
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    missing = [r["api_name"] for r in official if not r["save"]["present_in_save"]]
    print(json.dumps({
        "official_count": len(official),
        "missing_in_reference_saves": missing,
        "internal_only": len(internal_only),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
