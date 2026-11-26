"""仪器化的 NRBF 解析器：在只读对象图之外，记录成员值/字符串体的字节偏移。

``nrbf`` 0.1.x 只返回解析后的纯 Python 对象图，不保留记录偏移；本模块子类化其
``NRBFParser``，在读取每个成员值、每个 ``BinaryObjectString`` 时记下当前文件位置，
供定宽字节补丁定位 ``ItemSaveData.owned``（double，8 字节）等字段。

仅用于仓库内 ``data/snapshots/`` 下的副本；主档路径由调用方在写入前拦截。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import nrbf
from nrbf import NRBFParser


@dataclass
class LocatedItem:
    """字典里一个 ItemSaveData 条目的定位信息。"""

    key: str
    object_id: int
    owned_offset: int
    owned: float
    other_offsets: dict[str, int] = field(default_factory=dict)


class InstrumentedParser(NRBFParser):
    def __init__(self, data: bytes):
        super().__init__(data)
        self.member_offsets: dict[int, dict[str, int]] = {}
        self.class_of: dict[int, str] = {}
        self.string_body_offset: dict[int, tuple[int, int]] = {}
        self._cur_obj: int | None = None
        self._cur_names: list[str] = []

    # ---- 成员值偏移记录 ----

    def _read_member_values(self, binary_types, additional):
        names = self._cur_names
        offsets: dict[str, int] = {}
        values = []
        for idx, (bt, ai) in enumerate(zip(binary_types, additional)):
            offsets[names[idx]] = self._f.tell()
            values.append(self._read_value(bt, ai))
        self.member_offsets[self._cur_obj] = offsets
        return values

    def _read_class(self, system: bool) -> int:
        obj_id, name, member_names = self._read_class_info()
        binary_types, additional = self._read_member_type_info(len(member_names))
        if not system:
            self._i32()
        self._class_defs[obj_id] = (name, member_names, binary_types, additional)
        self._cur_obj, self._cur_names = obj_id, member_names
        self.class_of[obj_id] = name
        values = self._read_member_values(binary_types, additional)
        obj = dict(zip(member_names, values))
        obj["__class__"] = name
        self.objects[obj_id] = obj
        return obj_id

    def _read_system_class_with_members_and_types(self):
        return self._read_class(True)

    def _read_class_with_members_and_types(self):
        return self._read_class(False)

    def _read_class_with_id(self):
        obj_id = self._i32()
        metadata_id = self._i32()
        name, member_names, binary_types, additional = self._class_defs[metadata_id]
        self._cur_obj, self._cur_names = obj_id, member_names
        self.class_of[obj_id] = name
        values = self._read_member_values(binary_types, additional)
        obj = dict(zip(member_names, values))
        obj["__class__"] = name
        self.objects[obj_id] = obj
        return obj_id

    def _read_binary_object_string_body(self):
        obj_id = self._i32()
        length = shift = 0
        while True:
            b = self._f.read(1)[0]
            length |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        self.string_body_offset[obj_id] = (self._f.tell(), length)
        s = self._f.read(length).decode("utf-8")
        self.objects[obj_id] = s
        return s

    # ---- 高层定位 ----

    def _pairs(self) -> list[dict[str, Any]]:
        return [
            o for o in self.objects.values()
            if isinstance(o, dict)
            and str(o.get("__class__", "")).startswith("System.Collections.Generic.KeyValuePair")
        ]

    def locate_item(self, key: str) -> LocatedItem | None:
        """按字典键定位 ItemSaveData；返回 owned 偏移与当前值。"""
        for pair in self._pairs():
            if pair.get("key") != key:
                continue
            value = pair.get("value")
            ref = value["__ref__"] if isinstance(value, dict) and tuple(value) == ("__ref__",) else value
            if not isinstance(ref, int) or self.class_of.get(ref) != "ItemSaveData":
                continue
            off = self.member_offsets.get(ref, {})
            if "owned" not in off:
                continue
            obj = self.objects[ref]
            return LocatedItem(
                key=key,
                object_id=ref,
                owned_offset=off["owned"],
                owned=float(obj.get("owned", 0.0)),
                other_offsets={k: v for k, v in off.items() if k != "owned"},
            )
        return None


def parse(data: bytes) -> tuple[InstrumentedParser, Any]:
    p = InstrumentedParser(data)
    root = p.parse()
    return p, root
