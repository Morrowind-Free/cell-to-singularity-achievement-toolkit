"""只读调研：游戏安装、存档元数据、程序集内成就标记扫描。

输出只写回本仓库 data/ 下。存档目录与安装目录绝不写入；存档只记录
大小/时间戳/SHA-256，不保存正文。
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from cts_survey.binary_formatter import peek_header
from cts_survey.config import ROOT, load_config

ACH_ID_RE = re.compile(r"ACH_[A-Z0-9_]+")
ACH_SOURCE_RE = re.compile(r"\\Assets\\Game\\Scripts\\Achievement[^\x00]*?\.cs")
MANIFEST_KEY_RE = re.compile(r'"(\w+)"\s+"([^"]*)"')

STEAM_TYPE_WATCHLIST = [
    "SteamManager",
    "SteamScript",
    "SteamPurchaser",
    "AppsflyerSteamModule",
    "SpawnSteam",
    "Virtual_Steam_Ach",
    "Virtual_Steam_Ach_DB",
    "Virtual_Steam_Ach_Inst",
    "Virtual_Steam_Ach_Req",
    "AchievementManager",
    "Discord.AchievementManager",
    "ACH_STEAM_ENGINE",
]

SAVE_SUFFIXES = (".gd", ".restore", ".vdf")


def main() -> int:
    config = load_config()
    install = Path(config["install_dir"])
    save = Path(config["save_dir"])
    managed = Path(config["managed_dir"])
    samples = Path(config["sample_save_dir"])
    if not install.is_dir():
        raise SystemExit(f"install dir missing: {install}")
    if not save.is_dir():
        raise SystemExit(f"save dir missing: {save}")

    generated = ROOT / "data" / "generated"
    survey = ROOT / "data" / "survey"
    generated.mkdir(parents=True, exist_ok=True)
    survey.mkdir(parents=True, exist_ok=True)

    install_info = collect_install(install, save, managed, samples, config)
    save_manifest = collect_save_manifest(save, protected=bool(config.get("protected_save", True)))
    tokens = scan_assembly(managed / "Assembly-CSharp.dll")
    sample_info = collect_sample_saves(samples)

    write_json(survey / "install.json", install_info)
    write_json(survey / "save_manifest.json", save_manifest)
    write_json(generated / "achievement_tokens.json", tokens)
    write_json(survey / "sample_saves.json", sample_info)
    write_json(
        survey / "extract_report.json",
        {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "host": config.get("host"),
            "counts": {
                "save_files": len(save_manifest["files"]),
                "ach_ids": len(tokens["ach_ids"]),
                "achievement_source_files": len(tokens["achievement_source_files"]),
                "sample_saves": len(sample_info["saves"]),
            },
            "notes": tokens["notes"],
        },
    )
    print(
        json.dumps(
            json.loads((survey / "extract_report.json").read_text(encoding="utf-8"))["counts"],
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


# ---------- 收集器 ----------


def collect_install(
    install: Path, save: Path, managed: Path, samples: Path, config: dict[str, Any]
) -> dict[str, Any]:
    exe = install / "CellToSingularity.exe"
    assembly = managed / "Assembly-CSharp.dll"
    steam_api = install / "CellToSingularity_Data" / "Plugins" / "x86_64" / "steam_api64.dll"
    manifest = install.parent.parent / f"appmanifest_{config['steam_appid']}.acf"

    manifest_data: dict[str, str] = {}
    if manifest.is_file():
        for key, value in MANIFEST_KEY_RE.findall(manifest.read_text(encoding="utf-8", errors="replace")):
            manifest_data[key] = value

    unity_version = None
    log_path = save / "Player.log"
    if log_path.is_file():
        for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("Initialize engine version:"):
                unity_version = line.split(":", 1)[1].strip()
                break

    return {
        "host": config.get("host"),
        "steam_appid": config["steam_appid"],
        "install_dir": str(install),
        "save_dir": str(save),
        "exe": file_info(exe) if exe.is_file() else None,
        "assembly": file_info(assembly) if assembly.is_file() else None,
        "steam_api64": file_info(steam_api) if steam_api.is_file() else None,
        "unity_version": unity_version,
        "appmanifest": {
            "path": str(manifest) if manifest.is_file() else None,
            "name": manifest_data.get("name"),
            "buildid": manifest_data.get("buildid"),
            "lastupdated": manifest_data.get("lastupdated"),
            "size_on_disk": manifest_data.get("SizeOnDisk"),
        },
        "sample_save_dir": str(samples),
    }


def collect_save_manifest(save: Path, protected: bool) -> dict[str, Any]:
    files: dict[str, Any] = {}
    for path in sorted(save.iterdir()):
        if not path.is_file():
            continue
        if path.suffix in SAVE_SUFFIXES or path.name.endswith(".restore"):
            files[path.name] = file_info(path)
    manifest: dict[str, Any] = {
        "save_dir": str(save),
        "protected": protected,
        "files": files,
    }
    if protected:
        manifest["redaction"] = "仅记录大小/时间戳/SHA-256；存档正文未复制进仓库。"
    return manifest


def scan_assembly(assembly: Path) -> dict[str, Any]:
    if not assembly.is_file():
        raise SystemExit(f"assembly missing: {assembly}")
    raw = assembly.read_bytes()
    text = raw.decode("latin-1", errors="replace")

    ach_ids = sorted(set(ACH_ID_RE.findall(text)))
    sources = sorted(
        {match.replace("\\", "/") for match in ACH_SOURCE_RE.findall(text)}
    )
    found_types = [name for name in STEAM_TYPE_WATCHLIST if name in text]

    return {
        "assembly": assembly.name,
        "assembly_sha256": sha256_file(assembly),
        "ach_ids": ach_ids,
        "achievement_source_files": sources,
        "steam_integration_types": found_types,
        "notes": (
            "ACH_* 是程序集内出现的全部大写标记，含各章节内部等级/支线；"
            "Steam 实际暴露的成就清单需以 Steam schema（GetSchemaForGame）或"
            "游戏内成就页为准，在 docs/03-成就机制调研.md 核对后回填。"
        ),
    }


def collect_sample_saves(samples: Path) -> dict[str, Any]:
    saves = []
    for path in sorted(samples.rglob("*.gd")):
        info = file_info(path)
        info["relative"] = str(path.relative_to(samples)).replace("\\", "/")
        try:
            header = peek_header(path)
            info["binary_formatter_header"] = header.__dict__
        except Exception as exc:  # noqa: BLE001 - 记录解析异常即可
            info["binary_formatter_header"] = {"error": str(exc)}
        saves.append(info)
    return {"sample_save_dir": str(samples), "saves": saves}


# ---------- 基础工具 ----------


def file_info(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path),
        "size": stat.st_size,
        "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        "sha256": sha256_file(path),
    }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    assert_repo_output(path)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def assert_repo_output(path: Path) -> None:
    resolved = path.resolve()
    root = ROOT.resolve()
    if resolved != root and root not in resolved.parents:
        raise SystemExit(f"refusing to write outside the repo: {resolved}")
    config = load_config()
    save = Path(config["save_dir"]).resolve()
    if resolved == save or save in resolved.parents:
        raise SystemExit(f"refusing to write into the save directory: {resolved}")
