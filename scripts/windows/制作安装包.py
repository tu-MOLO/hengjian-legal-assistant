"""制作 Windows 免环境安装包：组装便携运行时 → 编译 setup.exe。

用法：python scripts/windows/制作安装包.py [--skip-build]

前置条件：已安装 Inno Setup 6+（自动识别常见安装位置），或设置 INNO_SETUP 指向 ISCC.exe。
产物：dist-installer/HengJian-v1.1.0-Setup.exe（不入库）。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / ".build-tools"
STAGE = BUILD / "app"
OUT = ROOT / "dist-installer"
PY_HOME = Path(os.environ.get("HENGJIAN_PYTHON_HOME", r"D:\python"))
ISS = Path(__file__).resolve().with_name("衡鉴安装.iss")

VERSION = "v1.1.0"


def size_mb(path: Path) -> float:
    if path.is_file():
        return path.stat().st_size / 1024 / 1024
    total = 0
    for dirpath, _, files in os.walk(path):
        for name in files:
            try:
                total += (Path(dirpath) / name).stat().st_size
            except OSError:
                pass
    return total / 1024 / 1024


def prepare_runtime() -> None:
    """把本机 Python 3.13 改造为随包分发的便携运行时。"""
    runtime = STAGE / "runtime"
    if runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir(parents=True)

    for name in ("python.exe", "pythonw.exe", "python313.dll", "python3.dll"):
        src = PY_HOME / name
        if not src.is_file():
            raise SystemExit(f"缺少基础 Python 文件：{src}")
        shutil.copy2(src, runtime / name)

    for name in ("DLLs", "libs"):
        src = PY_HOME / name
        if src.is_dir():
            shutil.copytree(src, runtime / name, dirs_exist_ok=True)

    src_lib = PY_HOME / "Lib"
    dst_lib = runtime / "Lib"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
    dst_lib.mkdir()
    for item in src_lib.iterdir():
        if item.name in {"site-packages", "__pycache__"}:
            continue
        if item.is_dir():
            shutil.copytree(item, dst_lib / item.name, dirs_exist_ok=True, ignore=ignore)
        else:
            shutil.copy2(item, dst_lib / item.name)

    site_src = ROOT / ".venv" / "Lib" / "site-packages"
    if not site_src.is_dir():
        raise SystemExit(f"缺少依赖目录：{site_src}")
    # 语义模型依赖体积很大（torch/transformers 等），且应用内会在首次使用时
    # 自动安装，不随安装包分发，避免安装包膨胀到数百 MB。
    site_ignore = shutil.ignore_patterns(
        "__pycache__", "*.pyc", "*.pyo",
        "sentence_transformers", "sentence_transformers-*.dist-info",
        "torch", "torch-*.dist-info", "torchgen",
        "transformers", "transformers-*.dist-info",
        "huggingface_hub", "huggingface_hub-*.dist-info",
    )
    shutil.copytree(site_src, dst_lib / "site-packages", dirs_exist_ok=True, ignore=site_ignore)


def prepare_app() -> None:
    """复制应用文件并剔除本地密钥、个人记录与开发缓存。"""
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)
    prepare_runtime()

    def copy(rel: str) -> None:
        src = ROOT / rel
        dst = STAGE / rel
        ignore = shutil.ignore_patterns(
            "__pycache__", "*.pyc", ".pytest_cache", "node_modules", ".env",
            # 运行期生成物不入库也不随包分发：索引、日志、已下载模型与本地数据库。
            "chroma", "logs", "embedding_models", "*.db", "*.db-wal", "*.db-shm",
        )
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True, ignore=ignore)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    for rel in (
        "backend/app", "backend/prompts", "backend/law_data", "backend/data",
        "frontend/dist", "examples", "assets", "README.md", "LICENSE",
        "backend/.env.example",
    ):
        copy(rel)

    # 默认配置为模拟模型，不含任何密钥；用户可在界面中改为自己的模型。
    shutil.copy2(STAGE / "backend" / ".env.example", STAGE / "backend" / ".env")
    # 不携带本机模型配置与密钥，首次启动自动生成。
    config_dir = STAGE / "backend" / "config"
    if config_dir.exists():
        shutil.rmtree(config_dir)
    config_dir.mkdir()
    # 不携带审查记录与咨询记录。
    db = STAGE / "backend" / "data" / "legal_assistant.db"
    if db.exists():
        db.unlink()

    # 安装版启动器：指向内置运行时，不依赖 .venv。
    launcher_src = ROOT / "scripts" / "windows" / "desktop.py"
    launcher_dst = STAGE / "scripts" / "windows" / "desktop.py"
    launcher_dst.parent.mkdir(parents=True, exist_ok=True)
    text = launcher_src.read_text(encoding="utf-8")
    text = text.replace(
        'VENV_PYW = ROOT / ".venv" / "Scripts" / "pythonw.exe"',
        'VENV_PYW = ROOT / "runtime" / "pythonw.exe"',
    )
    text = text.replace("请先运行 scripts\\windows\\准备环境.bat 完成初始化。", "请重新安装以恢复内置运行时。")
    text = text.replace("请先运行 scripts\\windows\\准备环境.bat 完成构建。", "请重新安装以恢复界面文件。")
    text = text.replace("请查看 scripts\\windows\\准备环境.bat 的运行输出。", "请检查安装目录是否完整。")
    launcher_dst.write_text(text, encoding="utf-8")


def verify() -> None:
    python = STAGE / "runtime" / "python.exe"
    result = subprocess.run(
        [
            str(python),
            "-c",
            "import fastapi, uvicorn, chromadb, webview, pymupdf, rapidocr; print('ok')",
        ],
        cwd=str(STAGE / "backend"), capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise SystemExit(f"运行时自检失败：{result.stderr}")
    print(f"运行时自检通过，打包目录 {size_mb(STAGE):.0f} MB")


def find_iscc() -> Path | None:
    candidates: list[Path] = []
    configured = os.environ.get("INNO_SETUP")
    if configured:
        candidates.append(Path(configured))
    for name in ("ISCC.exe", "iscc.exe"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    if sys.platform == "win32":
        import winreg

        roots = (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER)
        subkeys = (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        )
        for root in roots:
            for subkey in subkeys:
                try:
                    with winreg.OpenKey(root, subkey) as base:
                        index = 0
                        while True:
                            try:
                                child_name = winreg.EnumKey(base, index)
                            except OSError:
                                break
                            index += 1
                            try:
                                with winreg.OpenKey(base, child_name) as child:
                                    display, _ = winreg.QueryValueEx(child, "DisplayName")
                                    if "Inno Setup" not in display:
                                        continue
                                    location, _ = winreg.QueryValueEx(child, "InstallLocation")
                            except OSError:
                                continue
                            candidates.append(Path(location) / "ISCC.exe")
                except OSError:
                    continue
    return next((path for path in candidates if path.is_file()), None)


def compile_installer() -> None:
    iscc = find_iscc()
    if iscc is None:
        raise SystemExit("未找到 ISCC.exe，请安装 Inno Setup 或设置 INNO_SETUP 环境变量。")
    OUT.mkdir(exist_ok=True)
    result = subprocess.run(
        [str(iscc), f"/O{OUT}", str(ISS)],
        cwd=str(ISS.parent), text=True,
    )
    if result.returncode != 0:
        raise SystemExit(f"安装包编译失败，退出码 {result.returncode}")


def main() -> None:
    args = set(sys.argv[1:])
    if "--skip-build" not in args:
        prepare_app()
    verify()
    compile_installer()
    exe = OUT / f"HengJian-{VERSION}-Setup.exe"
    if exe.exists():
        print(f"安装包完成：{exe}（{size_mb(exe):.0f} MB）")


if __name__ == "__main__":
    main()
