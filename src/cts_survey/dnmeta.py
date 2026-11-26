"""Assembly-CSharp.dll 元数据提取。

用 dnfile 读 ECMA-335 元数据：类型字段/方法签名、字段类型名、#US 用户字符串。
不反编译 IL 指令体；只取结构化事实，落 `data/generated/assembly_types.json`。

运行解释器：仓库 `.venv`（已装 dnfile），非系统 Python。
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import dnfile
from dnfile.mdtable import TypeDefRow, TypeRefRow

from cts_survey.il import IlScanner

from cts_survey.config import ROOT

DLL_REL = Path("CellToSingularity_Data") / "Managed" / "Assembly-CSharp.dll"

# ELEMENT_TYPE 码
ET = {
    0x02: "Boolean", 0x03: "Char", 0x04: "SByte", 0x05: "Byte",
    0x06: "Int16", 0x07: "UInt16", 0x08: "Int32", 0x09: "UInt32",
    0x0A: "Int64", 0x0B: "UInt64", 0x0C: "Single", 0x0D: "Double",
    0x0E: "String", 0x11: "ValueType", 0x12: "Class", 0x15: "GenericInst",
    0x1C: "SzArray", 0x1B: "Object", 0x18: "IntPtr", 0x19: "UIntPtr",
}

WANT_TYPES = {
    "SaveFile", "SaveFileIO", "SaveFileUtil", "SaveToJson", "SaveFileMagic",
    "Serializer", "AchievementSystem", "Achievement", "AchievementManager",
    "AchievementFactory", "AchievementNorm", "AchievementIdMap",
    "PlatformAchievements", "Virtual_Steam_Ach", "Virtual_Steam_Ach_DB",
    "Virtual_Steam_Ach_Inst", "Virtual_Steam_Ach_Req",
}


def _compressed_int(data: bytes, pos: int) -> tuple[int, int]:
    b = data[pos]
    if b & 0x80 == 0:
        return b, pos + 1
    if b & 0xC0 == 0x80:
        return ((b & 0x3F) << 8) | data[pos + 1], pos + 2
    return ((b & 0x1F) << 16) | (data[pos + 1] << 8) | data[pos + 2], pos + 3


class Meta:
    def __init__(self, dll: Path) -> None:
        self.dll_path = dll
        self.data = dll.read_bytes()
        self.pe = dnfile.dnPE(str(dll))
        self.typedefs: list[TypeDefRow] = list(self.pe.net.mdtables.TypeDef.rows)
        self.typerefs: list[TypeRefRow] = list(self.pe.net.mdtables.TypeRef.rows)
        self.methoddefs = list(self.pe.net.mdtables.MethodDef.rows)
        self.memberrefs = list(self.pe.net.mdtables.MemberRef.rows)
        self._td = {i: row for i, row in enumerate(self.typedefs, start=1)}
        self._tr = {i: row for i, row in enumerate(self.typerefs, start=1)}
        self._md = {i: row for i, row in enumerate(self.methoddefs, start=1)}
        self._mr = {i: row for i, row in enumerate(self.memberrefs, start=1)}
        self._method_owner: dict[int, str] = {}
        for td in self.typedefs:
            owner = f"{td.TypeNamespace}.{td.TypeName}".strip(".")
            for mref in td.MethodList:
                self._method_owner[mref.row_index] = owner

    def _td_method(self, rid: int):
        return self._md.get(rid)

    def _memberref(self, rid: int):
        return self._mr.get(rid)

    @staticmethod
    def _row_name(row: Any) -> str:
        if row is None:
            return "?"
        ns = getattr(row, "TypeNamespace", None) or ""
        tn = getattr(row, "TypeName", None)
        if tn is None:
            tn = getattr(row, "Name", None) or "?"
        return f"{ns}.{tn}".strip(".")

    def _memberref_class(self, row: Any) -> str:
        crow = getattr(row.Class, "row", None)
        return self._row_name(crow)

    def _resolve_coded(self, coded: int) -> str:
        tag = coded & 0x3
        rid = coded >> 2
        if tag == 0 and rid in self._td:
            r = self._td[rid]
            return f"{r.TypeNamespace}.{r.TypeName}".strip(".")
        if tag == 1 and rid in self._tr:
            r = self._tr[rid]
            return f"{r.TypeNamespace}.{r.TypeName}".strip(".")
        return f"<coded tag={tag} rid={rid}>"

    def parse_type(self, blob: bytes, pos: int = 0) -> tuple[str, int]:
        code = blob[pos]
        pos += 1
        name = ET.get(code, f"ET_{code:02x}")
        if code in (0x11, 0x12):  # ValueType / Class（TypeDefOrRef 编码索引）
            coded, pos = _compressed_int(blob, pos)
            return self._resolve_coded(coded), pos
        if code == 0x15:  # GenericInst
            inner, pos = self.parse_type(blob, pos)
            argc, pos = _compressed_int(blob, pos)
            args = []
            for _ in range(argc):
                arg, pos = self.parse_type(blob, pos)
                args.append(arg)
            return f"{inner}<{', '.join(args)}>", pos
        if code == 0x1C:  # SzArray
            inner, pos = self.parse_type(blob, pos)
            return f"{inner}[]", pos
        if code in (0x0F, 0x10):  # Ptr / ByRef
            inner, pos = self.parse_type(blob, pos)
            return f"{inner}&" if code == 0x10 else f"{inner}*", pos
        return name, pos

    def field_type(self, sig: bytes) -> str:
        # FieldSig: 0x06 | type
        try:
            return self.parse_type(sig, 1)[0]
        except Exception:  # noqa: BLE001
            return f"<sig {sig.hex()}>"

    def dump_type(self, td: TypeDefRow, il: "IlScanner | None" = None) -> dict[str, Any]:
        fields = []
        for fref in td.FieldList:
            row = fref.row
            fields.append({
                "name": str(row.Name),
                "type": self.field_type(row.Signature.value_bytes()),
                "flags": str(row.Flags),
            })
        methods = []
        for mref in td.MethodList:
            row = mref.row
            entry: dict[str, Any] = {"name": str(row.Name), "rva": row.Rva}
            if il is not None and row.Rva:
                scan = il.scan(row.Rva)
                if scan["strings"]:
                    entry["strings"] = scan["strings"]
                if scan["calls"]:
                    entry["calls"] = sorted(set(scan["calls"]))
            methods.append(entry)
        return {
            "namespace": str(td.TypeNamespace),
            "name": str(td.TypeName),
            "fields": fields,
            "methods": methods,
        }

    def user_strings(self, keywords: list[str]) -> list[str]:
        """遍历 #US 堆，按关键字筛用户字符串（IL ldstr 引用的字面量）。"""
        heap = self.pe.net.user_strings
        out: list[str] = []
        seen: set[str] = set()
        if heap is None:
            return out
        base = heap.file_offset
        size = heap.sizeof()
        raw = self.data[base : base + size]
        pos = 1  # 0 号保留字节
        while pos < len(raw):
            try:
                length, pos = _compressed_int(raw, pos)
            except Exception:  # noqa: BLE001
                break
            if length == 0:
                break
            blob = raw[pos : pos + length]
            pos += length
            if not blob:
                continue
            try:
                val = blob[:-1].decode("utf-16-le", errors="replace")
            except Exception:  # noqa: BLE001
                continue
            if val and any(k.lower() in val.lower() for k in keywords) and val not in seen:
                seen.add(val)
                out.append(val)
        return out


def main() -> int:
    config_path = ROOT / "config" / "local.json"
    import json as _json
    cfg = _json.loads(config_path.read_text(encoding="utf-8-sig"))
    dll = Path(cfg["install_dir"]) / DLL_REL
    meta = Meta(dll)
    il = IlScanner(meta)

    dumped: dict[str, Any] = {}
    for td in meta.typedefs:
        if str(td.TypeName) in WANT_TYPES:
            key = f"{td.TypeNamespace}.{td.TypeName}".strip(".")
            dumped[key] = meta.dump_type(td, il)

    strings = meta.user_strings(["achiev", "steam", "singularity", "reboot", "unlock"])

    report = {
        "assembly": dll.name,
        "assembly_sha256": __import__("hashlib").sha256(dll.read_bytes()).hexdigest(),
        "types": dumped,
        "user_strings": strings[:300],
    }
    out = ROOT / "data" / "generated" / "assembly_types.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: {"fields": len(v["fields"]), "methods": len(v["methods"])} for k, v in dumped.items()},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
