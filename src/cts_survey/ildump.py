"""最小可读 IL 反汇编：定位方法体、解析操作码、把元数据 token 解析成可读名/字符串。

供调研成就判定/推送链路用；不做完整 C# 反编译。token 解析覆盖 MethodDef /
MemberRef / FieldDef / TypeDef / TypeRef / #US 用户字符串。
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

import dnfile

# 单字节操作码操作数类型：None / i4 / i8 / r4 / r8 / token / string / br2 / br1 / method
OP1: dict[int, tuple[str, str | None]] = {
    0x00: ("nop", None), 0x01: ("break", None),
    0x02: ("ldarg.0", None), 0x03: ("ldarg.1", None), 0x04: ("ldarg.2", None),
    0x05: ("ldarg.3", None), 0x06: ("ldloc.0", None), 0x07: ("ldloc.1", None),
    0x08: ("ldloc.2", None), 0x09: ("ldloc.3", None),
    0x0A: ("stloc.0", None), 0x0B: ("stloc.1", None), 0x0C: ("stloc.2", None),
    0x0D: ("stloc.3", None),
    0x0E: ("ldarg.s", "i1"), 0x0F: ("ldarga.s", "i1"),
    0x10: ("starg.s", "i1"), 0x11: ("ldloc.s", "i1"), 0x12: ("ldloca.s", "i1"),
    0x13: ("stloc.s", "i1"),
    0x14: ("ldnull", None), 0x15: ("ldc.i4.m1", None),
    0x16: ("ldc.i4.0", None), 0x17: ("ldc.i4.1", None), 0x18: ("ldc.i4.2", None),
    0x19: ("ldc.i4.3", None), 0x1A: ("ldc.i4.4", None), 0x1B: ("ldc.i4.5", None),
    0x1C: ("ldc.i4.6", None), 0x1D: ("ldc.i4.7", None), 0x1E: ("ldc.i4.8", None),
    0x1F: ("ldc.i4.s", "i1"), 0x20: ("ldc.i4", "i4"), 0x21: ("ldc.i8", "i8"),
    0x22: ("ldc.r4", "r4"), 0x23: ("ldc.r8", "r8"),
    0x25: ("dup", None), 0x26: ("pop", None),
    0x27: ("jmp", "token"), 0x28: ("call", "token"), 0x29: ("calli", "token"),
    0x2A: ("ret", None),
    0x2B: ("br.s", "br1"), 0x2C: ("brfalse.s", "br1"), 0x2D: ("brtrue.s", "br1"),
    0x2E: ("beq.s", "br1"), 0x2F: ("bge.s", "br1"), 0x30: ("bgt.s", "br1"),
    0x31: ("ble.s", "br1"), 0x32: ("blt.s", "br1"), 0x33: ("bne.un.s", "br1"),
    0x34: ("bge.un.s", "br1"), 0x35: ("bgt.un.s", "br1"), 0x36: ("ble.un.s", "br1"),
    0x37: ("blt.un.s", "br1"),
    0x38: ("br", "br2"), 0x39: ("brfalse", "br2"), 0x3A: ("brtrue", "br2"),
    0x3B: ("beq", "br2"), 0x3C: ("bge", "br2"), 0x3D: ("bgt", "br2"),
    0x3E: ("ble", "br2"), 0x3F: ("blt", "br2"), 0x40: ("bne.un", "br2"),
    0x41: ("bge.un", "br2"), 0x42: ("bgt.un", "br2"), 0x43: ("ble.un", "br2"),
    0x44: ("blt.un", "br2"),
    0x45: ("switch", "switch"),
    0x46: ("ldind.i1", None), 0x47: ("ldind.u1", None), 0x48: ("ldind.i2", None),
    0x49: ("ldind.u2", None), 0x4A: ("ldind.i4", None), 0x4B: ("ldind.u4", None),
    0x4C: ("ldind.i8", None), 0x4D: ("ldind.i", None), 0x4E: ("ldind.r4", None),
    0x4F: ("ldind.r8", None), 0x50: ("ldind.ref", None),
    0x51: ("stind.ref", None), 0x52: ("stind.i1", None), 0x53: ("stind.i2", None),
    0x54: ("stind.i4", None), 0x55: ("stind.i8", None), 0x56: ("stind.r4", None),
    0x57: ("stind.r8", None),
    0x58: ("add", None), 0x59: ("sub", None), 0x5A: ("mul", None),
    0x5B: ("div", None), 0x5C: ("div.un", None), 0x5D: ("rem", None),
    0x5E: ("rem.un", None), 0x5F: ("and", None), 0x60: ("or", None),
    0x61: ("xor", None), 0x62: ("shl", None), 0x63: ("shr", None),
    0x64: ("shr.un", None), 0x65: ("neg", None), 0x66: ("not", None),
    0x67: ("conv.i1", None), 0x68: ("conv.i2", None), 0x69: ("conv.i4", None),
    0x6A: ("conv.i8", None), 0x6B: ("conv.r4", None), 0x6C: ("conv.r8", None),
    0x6D: ("conv.u4", None),
    0x6F: ("callvirt", "token"),
    0x70: ("cpobj", "token"), 0x71: ("ldobj", "token"), 0x72: ("ldstr", "string"),
    0x73: ("newobj", "token"), 0x74: ("castclass", "token"), 0x75: ("isinst", "token"),
    0x76: ("conv.r.un", None),
    0x79: ("unbox", "token"), 0x7A: ("throw", None),
    0x7B: ("ldfld", "token"), 0x7C: ("ldflda", "token"), 0x7D: ("stfld", "token"),
    0x7E: ("ldsfld", "token"), 0x7F: ("ldsflda", "token"), 0x80: ("stsfld", "token"),
    0x81: ("stobj", "token"),
    0x8C: ("box", "token"), 0x8D: ("newarr", "token"), 0x8E: ("ldlen", None),
    0x8F: ("ldelema", "token"),
    0x9A: ("ldelem.ref", None), 0xA2: ("stelem.ref", None),
    0xA3: ("ldelem", "token"), 0xA4: ("stelem", "token"),
    0xA5: ("unbox.any", "token"),
    0xD0: ("ldtoken", "token"),
}


class Ildump:
    def __init__(self, dll: Path):
        self.pe = dnfile.dnPE(str(dll))
        self.md = self.pe.net.mdtables
        self.raw = dll.read_bytes()
        self._typedef_map: dict[int, str] = {}
        self._method_owner: dict[int, str] = {}
        for td in self.md.TypeDef.rows:
            tname = str(td.TypeName)
            for mref in td.MethodList:
                self._method_owner[mref.row_index] = tname

    def _rva_off(self, rva: int) -> int:
        for s in self.pe.sections:
            if s.VirtualAddress <= rva < s.VirtualAddress + max(s.Misc_VirtualSize, s.SizeOfRawData):
                return s.PointerToRawData + (rva - s.VirtualAddress)
        raise ValueError(f"RVA {rva:#x} not mapped")

    def _type_name(self, row: Any) -> str:
        if row is None:
            return "?"
        tn = getattr(row, "TypeName", None) or getattr(row, "Name", None)
        return str(tn) if tn is not None else type(row).__name__

    def _resolve_token(self, token: int) -> str:
        table = token >> 24
        rid = token & 0xFFFFFF
        try:
            if table == 0x70:
                return f'"{self.pe.net.user_strings.get(rid)}"'
            if table == 0x0A:  # MemberRef
                row = self.md.MemberRef.rows[rid - 1]
                cls = self._type_name(row.Class.row) if row.Class and row.Class.row else "?"
                return f"{cls}::{row.Name}"
            if table == 0x06:  # MethodDef
                row = self.md.MethodDef.rows[rid - 1]
                owner = self._method_owner.get(rid, "?")
                return f"{owner}::{row.Name}"
            if table == 0x04:  # Field
                row = self.md.Field.rows[rid - 1]
                return f"field {row.Name}"
            if table == 0x02:
                return f"TypeDef {self._type_name(self.md.TypeDef.rows[rid-1])}"
            if table == 0x01:
                return f"TypeRef {self._type_name(self.md.TypeRef.rows[rid-1])}"
        except Exception as exc:  # noqa: BLE001
            return f"<token {token:#x} err {exc}>"
        return f"<token {token:#x}>"

    def dump(self, type_name: str, method_name: str) -> list[str]:
        target = None
        for td in self.md.TypeDef.rows:
            if str(td.TypeName) != type_name:
                continue
            for mref in td.MethodList:
                if str(mref.row.Name) == method_name:
                    target = mref.row
                    break
        if target is None or not target.Rva:
            return [f"# method {type_name}::{method_name} not found"]

        off = self._rva_off(target.Rva)
        b0 = self.raw[off]
        if (b0 & 3) == 2:
            codesize = b0 >> 2
            hdr = 1
        else:
            _flags, _size = struct.unpack_from("<HH", self.raw, off)
            codesize = struct.unpack_from("<I", self.raw, off + 4)[0]
            hdr = 12
        il = self.raw[off + hdr:off + hdr + codesize]

        out: list[str] = []
        i = 0
        while i < len(il):
            pos = i
            op = il[i]; i += 1
            if op == 0xFE:
                op2 = il[i]; i += 1
                # 0xFE 系列常见操作数
                name = {0x01: "ceq", 0x02: "cgt", 0x04: "clt", 0x09: "ldarg",
                        0x0A: "ldloca", 0x0B: "starg", 0x0C: "ldloc", 0x0D: "stloc"}.get(op2, f"fe.{op2:02x}")
                operand: Any = ""
                if op2 in (0x01, 0x02, 0x04):
                    operand = ""
                elif op2 in (0x09, 0x0A, 0x0B, 0x0C, 0x0D):
                    operand = str(struct.unpack_from("<H", il, i)[0]); i += 2
                out.append(f"IL_{pos:04x}: {name} {operand}")
                continue

            name, opd = OP1.get(op, (f"op_{op:02x}", "?"))
            operand = ""
            if opd == "i1":
                operand = str(struct.unpack_from("<b", il, i)[0]); i += 1
            elif opd == "i4":
                operand = str(struct.unpack_from("<i", il, i)[0]); i += 4
            elif opd == "i8":
                operand = str(struct.unpack_from("<q", il, i)[0]); i += 8
            elif opd == "r4":
                operand = str(struct.unpack_from("<f", il, i)[0]); i += 4
            elif opd == "r8":
                operand = str(struct.unpack_from("<d", il, i)[0]); i += 8
            elif opd in ("token", "string"):
                tok = struct.unpack_from("<I", il, i)[0]; i += 4
                operand = self._resolve_token(tok)
            elif opd == "br1":
                rel = struct.unpack_from("<b", il, i)[0]; i += 1
                operand = f"IL_{i+rel:04x}"
            elif opd == "br2":
                rel = struct.unpack_from("<i", il, i)[0]; i += 4
                operand = f"IL_{i+rel:04x}"
            elif opd == "switch":
                n = struct.unpack_from("<I", il, i)[0]; i += 4
                i += 4 * n
                operand = f"({n} targets)"
            out.append(f"IL_{pos:04x}: {name} {operand}".rstrip())
        return out


def main() -> int:
    import argparse
    from cts_survey.config import load_config

    ap = argparse.ArgumentParser()
    ap.add_argument("type")
    ap.add_argument("method")
    args = ap.parse_args()
    cfg = load_config()
    dll = Path(cfg["install_dir"]) / "CellToSingularity_Data" / "Managed" / "Assembly-CSharp.dll"
    d = Ildump(dll)
    for line in d.dump(args.type, args.method):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
