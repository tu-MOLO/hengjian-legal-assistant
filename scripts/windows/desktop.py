"""衡鉴桌面启动器：后台启动本地服务，并以浏览器 App 模式打开独立窗口。"""
from __future__ import annotations

import ctypes
import os
import subprocess
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENV_PYW = ROOT / ".venv" / "Scripts" / "pythonw.exe"
DIST_INDEX = ROOT / "frontend" / "dist" / "index.html"
HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"
HEALTH = f"{URL}/api/health"
CREATE_NO_WINDOW = 0x08000000


def alert(message: str) -> None:
    ctypes.windll.user32.MessageBoxW(0, message, "衡鉴 · 法律智能辅助系统", 0x10)


def kill_stale_server() -> None:
    try:
        result = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"],
            capture_output=True, timeout=10,
            creationflags=CREATE_NO_WINDOW,
        )
        out = result.stdout.decode("gbk", errors="ignore")
    except Exception:
        return

    needle = f"{HOST}:{PORT}"
    pids = set()
    for line in out.splitlines():
        parts = line.split()
        state = parts[3].upper() if len(parts) >= 4 else ""
        if len(parts) >= 5 and parts[1].endswith(needle) and state in ("LISTENING", "侦听"):
            if parts[4].isdigit() and int(parts[4]) != os.getpid():
                pids.add(parts[4])
    for pid in pids:
        subprocess.run(
            ["taskkill", "/PID", pid, "/F"],
            capture_output=True, timeout=10,
            creationflags=CREATE_NO_WINDOW,
        )


def wait_health(timeout: float = 45.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(HEALTH, timeout=1) as response:
                if response.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def app_url() -> str:
    """按构建时间生成版本号，避免 App 窗口缓存旧的 index.html。"""
    try:
        version = int(DIST_INDEX.stat().st_mtime)
    except OSError:
        version = 0
    return f"{URL}?v={version}"


def app_window_alive() -> bool:
    """识别 App 窗口：可见、Chromium 窗口类、标题为本站标题。
    Edge 可能把窗口交给另一个进程承载，故不按 PID 判断；按标题避免误认其他浏览器窗口。"""
    user32 = ctypes.windll.user32
    found = []

    def collect(hwnd: int, _: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        if cls.value == "Chrome_WidgetWin_1" and "衡鉴" in title.value:
            found.append(hwnd)
            return False
        return True

    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(collect)
    user32.EnumWindows(callback, 0)
    return bool(found)


def find_browser() -> Path | None:
    pf = os.environ.get("ProgramFiles", "")
    pf86 = os.environ.get("ProgramFiles(x86)", "")
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    return next((path for path in candidates if path.is_file()), None)


def main() -> None:
    if not VENV_PYW.is_file():
        alert("未找到 Python 虚拟环境，请先运行 scripts\\windows\\准备环境.bat 完成初始化。")
        return
    if not DIST_INDEX.is_file():
        alert("未找到前端构建产物，请先运行 scripts\\windows\\准备环境.bat 完成构建。")
        return

    browser = find_browser()
    if browser is None:
        alert("未找到 Edge 或 Chrome 浏览器，请先安装其一。")
        return

    kill_stale_server()

    server = subprocess.Popen(
        [str(VENV_PYW), "-m", "uvicorn", "app.main:app", "--host", HOST, "--port", str(PORT)],
        cwd=str(ROOT / "backend"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
    )

    if not wait_health():
        server.terminate()
        alert("本地服务启动失败，请查看 scripts\\windows\\准备环境.bat 的运行输出。")
        return

    profile = str(Path(os.environ.get("LOCALAPPDATA", str(ROOT)) or ROOT) / "LegalAssistant" / "AppProfile")
    window = subprocess.Popen([
        str(browser),
        f"--user-data-dir={profile}",
        f"--app={app_url()}",
        "--window-size=1440,900",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-mode",
    ])

    try:
        # Edge 的启动进程可能把窗口交给常驻进程后自行退出，
        # 不能用 window.poll() 判断是否启动完成，只按窗口是否出现等待。
        deadline = time.time() + 30
        while time.time() < deadline and not app_window_alive():
            time.sleep(0.5)

        while app_window_alive():
            time.sleep(1)
    finally:
        server.terminate()
        try:
            server.wait(timeout=8)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    main()
