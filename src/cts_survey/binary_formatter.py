"""NRBF (BinaryFormatter) 存档流头读取。

《Cell to Singularity》的 `savedGames*.gd` 是 Unity/Mono 下用
`System.Runtime.Serialization.Formatters.Binary.BinaryFormatter` 序列化的 .NET
对象图：开头无压缩、无加密，类名/字段名以长度前缀字符串明文出现。

本模块只读流头做样本校验；完整对象图解析与字节往返由第三方 `nrbf` / `dnbflib`
完成（见 `save_model.py`）。参考规范：.NET [MS-NRBF]。

只依赖标准库。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Header:
    root_id: int
    header_id: int
    major_version: int
    minor_version: int


def peek_header(path: Path) -> Header:
    """读取 BinaryFormatter 流头（SerializedStreamHeader）。"""
    data = path.read_bytes()
    if not data or data[0] != 0:
        raise ValueError(f"not a BinaryFormatter stream: first byte={data[:1]!r}")
    root_id, header_id, major, minor = struct.unpack_from("<iiii", data, 1)
    return Header(root_id, header_id, major, minor)
