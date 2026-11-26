"""最小 IL 扫描器：提取方法体里的 ldstr 字面量与 call/newobj 调用目标。

不做完整反编译；只回答「这个方法引用了哪些字符串、调用了哪些方法」，
用于定位存档序列化、校验和、Steam 成就推送链路。
"""

from __future__ import annotations

import struct
from typing import Any

# 操作数类型
NONE = 0
STRING = 1
METHOD = 2
FIELD = 3
TYPE = 4
TOK = 5
I = 6
I8 = 7
R4 = 8
R8 = 9
BR = 10
SBR = 11
VAR = 12
SVAR = 13
SWITCH = 14

# 单字节 opcode → 操作数类型
OP = {
    0x00: NONE, 0x01: NONE, 0x02: NONE, 0x03: NONE, 0x04: NONE,
    0x05: NONE, 0x06: NONE, 0x07: NONE, 0x08: NONE, 0x09: NONE,
    0x0A: NONE, 0x0B: NONE, 0x0C: NONE, 0x0D: NONE, 0x0E: NONE,
    0x0F: NONE, 0x10: NONE, 0x11: NONE, 0x12: NONE, 0x13: NONE,
    0x14: NONE, 0x15: NONE, 0x16: NONE, 0x17: NONE, 0x18: NONE,
    0x19: NONE, 0x1A: NONE, 0x1B: NONE, 0x1C: NONE, 0x1D: NONE,
    0x1E: NONE, 0x1F: NONE, 0x20: I, 0x21: I8, 0x22: R4, 0x23: R8,
    0x25: NONE, 0x26: NONE, 0x27: NONE, 0x28: METHOD, 0x29: METHOD,
    0x2A: NONE, 0x2B: SBR, 0x2C: SBR, 0x2D: SBR, 0x2E: SBR, 0x2F: SBR,
    0x30: SBR, 0x31: SBR, 0x32: SBR, 0x33: SBR, 0x34: SBR, 0x35: SBR,
    0x36: NONE, 0x37: NONE, 0x38: BR, 0x39: BR, 0x3A: BR, 0x3B: BR,
    0x3C: BR, 0x3D: BR, 0x3E: BR, 0x3F: BR, 0x40: BR, 0x41: BR,
    0x42: BR, 0x43: BR, 0x44: BR, 0x45: BR, 0x46: NONE, 0x47: NONE,
    0x48: NONE, 0x49: NONE, 0x4A: NONE, 0x4B: NONE, 0x4C: NONE,
    0x4D: NONE, 0x4E: NONE, 0x4F: NONE, 0x50: NONE, 0x51: NONE,
    0x52: NONE, 0x53: NONE, 0x54: NONE, 0x55: NONE, 0x56: NONE,
    0x57: NONE, 0x58: NONE, 0x59: NONE, 0x5A: NONE, 0x5B: NONE,
    0x5C: NONE, 0x5D: NONE, 0x5E: NONE, 0x5F: NONE, 0x60: NONE,
    0x61: NONE, 0x62: NONE, 0x63: NONE, 0x64: NONE, 0x65: NONE,
    0x66: NONE, 0x67: NONE, 0x68: NONE, 0x69: NONE, 0x6A: NONE,
    0x6B: NONE, 0x6C: NONE, 0x6D: FIELD, 0x6E: METHOD, 0x6F: METHOD,
    0x70: TYPE, 0x71: TYPE, 0x72: STRING, 0x73: METHOD, 0x74: TOK,
    0x75: NONE, 0x76: NONE, 0x79: VAR, 0x7A: VAR, 0x7B: FIELD,
    0x7C: FIELD, 0x7D: FIELD, 0x7E: FIELD, 0x7F: FIELD,
    0x80: VAR, 0x81: VAR, 0x82: VAR, 0x83: VAR, 0x84: VAR,
    0x85: VAR, 0x86: VAR, 0x87: VAR, 0x88: VAR, 0x89: VAR,
    0x8A: NONE, 0x8B: NONE, 0x8C: NONE, 0x8D: NONE, 0x8E: NONE,
    0x8F: NONE, 0x90: NONE, 0x91: NONE, 0x92: NONE, 0x93: NONE,
    0x94: NONE, 0x95: NONE, 0x96: NONE, 0x97: NONE, 0x98: NONE,
    0x99: NONE, 0x9A: NONE, 0x9B: NONE, 0x9C: NONE, 0x9D: NONE,
    0x9E: NONE, 0x9F: NONE, 0xA0: NONE, 0xA1: NONE, 0xA2: NONE,
    0xA3: NONE, 0xA4: NONE, 0xA5: NONE, 0xA6: NONE, 0xA7: NONE,
    0xA8: NONE, 0xA9: NONE, 0xAA: NONE, 0xAB: NONE, 0xAC: NONE,
    0xAD: NONE, 0xAE: NONE, 0xAF: NONE, 0xB0: NONE, 0xB1: NONE,
    0xB2: NONE, 0xB3: NONE, 0xB4: NONE, 0xB5: NONE, 0xB6: NONE,
    0xB7: NONE, 0xB8: NONE, 0xB9: NONE, 0xBA: NONE, 0xBB: NONE,
    0xBC: NONE, 0xBD: NONE, 0xBE: NONE, 0xBF: NONE, 0xC0: NONE,
    0xC1: NONE, 0xC2: NONE, 0xC3: NONE, 0xC4: NONE, 0xC5: NONE,
    0xC6: NONE, 0xC7: NONE,
}

OPERAND_SIZE = {
    STRING: 4, METHOD: 4, FIELD: 4, TYPE: 4, TOK: 4,
    I: 4, I8: 8, R4: 4, R8: 8, BR: 4, SBR: 1, VAR: 2, SVAR: 1,
}


class IlScanner:
    def __init__(self, meta: Any) -> None:
        self.m = meta

    def _il_bytes(self, rva: int) -> bytes:
        if not rva:
            return b""
        offset = self.m.pe.get_offset_from_rva(rva)
        b0 = self.m.data[offset]
        if b0 & 0x3 == 0x2:  # tiny
            code_size = b0 >> 2
            return self.m.data[offset + 1 : offset + 1 + code_size]
        # fat header
        flags = struct.unpack_from("<H", self.m.data, offset)[0]
        header_size = (flags >> 12) * 4
        code_size = struct.unpack_from("<I", self.m.data, offset + 4)[0]
        return self.m.data[offset + header_size : offset + header_size + code_size]

    def resolve_method(self, token: int) -> str:
        table = token >> 24
        rid = token & 0xFFFFFF
        if table == 0x06:  # MethodDef
            row = self.m._td_method(rid)
            if row:
                return str(row.Name)
            return f"MethodDef#{rid}"
        if table == 0x0A:  # MemberRef
            row = self.m._memberref(rid)
            if row:
                return f"{self.m._memberref_class(row)}::{row.Name}"
            return f"MemberRef#{rid}"
        return f"<token {token:08x}>"

    def scan(self, rva: int) -> dict[str, list[Any]]:
        il = self._il_bytes(rva)
        strings: list[str] = []
        calls: list[str] = []
        pos = 0
        while pos < len(il):
            op = il[pos]
            pos += 1
            if op == 0xFE:  # 两字节前缀，保守跳过一字节操作数
                pos += 1
                continue
            kind = OP.get(op, NONE)
            if kind == STRING:
                token = struct.unpack_from("<I", il, pos)[0]
                pos += 4
                us = self.m.pe.net.user_strings.get(token & 0xFFFFFF)
                strings.append(str(us.value) if us and us.value is not None else f"#US{token:08x}")
            elif kind in (METHOD,):
                token = struct.unpack_from("<I", il, pos)[0]
                pos += 4
                calls.append(self.resolve_method(token))
            elif kind in (FIELD, TYPE, TOK):
                pos += 4
            elif kind == I:
                pos += 4
            elif kind == I8 or kind == R8:
                pos += 8
            elif kind == R4:
                pos += 4
            elif kind == BR:
                pos += 4
            elif kind == SBR:
                pos += 1
            elif kind == VAR:
                pos += 2
            elif kind == SVAR:
                pos += 1
            elif kind == SWITCH:
                n = struct.unpack_from("<I", il, pos)[0]
                pos += 4 + 4 * n
        return {"strings": strings, "calls": calls}
