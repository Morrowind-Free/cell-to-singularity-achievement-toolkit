"""参考存档结构分析 CLI（兼容入口）。

实际职责拆分到：

- :mod:`cts_survey.save_model`：nrbf 读对象图 + dnbflib 字节往返验收，
  产出 ``roundtrip_report.json`` / ``save_graph.json``；
- :mod:`cts_survey.steam_schema`：解析官方成就清单并与存档键对照，
  产出 ``achievements.json``。

本模块只串联这两步，沿用 ``python -m cts_survey.inspect`` 的调用习惯。
"""

from __future__ import annotations

from cts_survey import save_model, steam_schema


def main() -> int:
    rc = save_model.main()
    if rc != 0:
        return rc
    steam_schema.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
