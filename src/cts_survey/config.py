"""路径与本地配置加载。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def load_config() -> dict[str, Any]:
    """优先读 config/local.json（不进仓库），缺失时回退 local.example.json。"""
    local = ROOT / "config" / "local.json"
    example = ROOT / "config" / "local.example.json"
    path = local if local.is_file() else example
    return json.loads(path.read_text(encoding="utf-8-sig"))
