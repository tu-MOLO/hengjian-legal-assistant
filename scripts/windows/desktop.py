"""衡鉴桌面启动器：后台启动本地服务，优先用系统 WebView2 打开原生窗口。

启动顺序：
1. 内置 WebView2 原生窗口（pywebview）——不出现浏览器界面、地址栏与插件；
2. 系统 Edge / Chrome 的 App 模式——WebView2 组件缺失时的兜底；
3. 都没有时给出明确提示。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import threading
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENV_PYW = ROOT / ".venv" / "Scripts" / "pythonw.exe"
DIST_INDEX = ROOT / "frontend" / "dist" / "index.html"
ICON = ROOT / "assets" / "衡鉴-透明.ico"
ICON_TASKBAR = ROOT / "assets" / "衡鉴.ico"
HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"
HEALTH = f"{URL}/api/health"
TITLE = "衡鉴 · 法律智能辅助系统"
CREATE_NO_WINDOW = 0x08000000


def alert(message: str) -> None:
    ctypes.windll.user32.MessageBoxW(0, message, TITLE, 0x10)


def set_app_id() -> None:
    """声明独立的应用标识，让任务栏按应用图标而非宿主解释器归组。"""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Hengjian.LegalAssistant"
        )
    except Exception:
        pass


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
    """按构建时间生成版本号，避免窗口缓存旧的 index.html。"""
    try:
        version = int(DIST_INDEX.stat().st_mtime)
    except OSError:
        version = 0
    return f"{URL}?v={version}"


def webview2_available() -> bool:
    """检测系统 WebView2 运行时。

    Windows 11 与较新的 Windows 10 随 Edge 一并安装，目录下按版本号分层，
    每层应包含 msedgewebview2.exe。
    """
    roots = [
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft" / "EdgeWebView" / "Application",
        Path(os.environ.get("ProgramFiles", "")) / "Microsoft" / "EdgeWebView" / "Application",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "EdgeWebView" / "Application",
    ]
    for root in roots:
        if not root.is_dir():
            continue
        for child in root.iterdir():
            if child.is_dir() and (child / "msedgewebview2.exe").is_file():
                return True
    return False


WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040

_icon_handles: list[int] = []


def _load_icon(path: Path) -> int:
    """从文件加载图标，句柄需在窗口存续期间保持有效，故集中保留。"""
    if not path.is_file():
        return 0
    user32 = ctypes.windll.user32
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    handle = user32.LoadImageW(
        None, str(path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
    )
    if handle:
        _icon_handles.append(handle)
    return int(handle or 0)


def _apply_window_icons(hwnd: int) -> None:
    """标题栏用小图标（透明底），任务栏用大图标（白底）。"""
    user32 = ctypes.windll.user32
    user32.SendMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ]
    user32.SendMessageW.restype = wintypes.LPARAM
    small = _load_icon(ICON)
    big = _load_icon(ICON_TASKBAR)
    if small:
        user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, small)
    if big:
        user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, big)


def _icon_worker() -> None:
    """窗口出现后补设两级图标；WinForms 显示后可能重设，故重复应用一次。"""
    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    deadline = time.time() + 20
    hwnd = 0
    while time.time() < deadline:
        hwnd = int(user32.FindWindowW(None, TITLE) or 0)
        if hwnd:
            break
        time.sleep(0.3)
    if not hwnd:
        return
    for delay in (0.6, 2.0):
        time.sleep(delay)
        _apply_window_icons(hwnd)


def run_webview() -> bool:
    """尝试用 WebView2 原生窗口打开应用；失败返回 False 交给浏览器兜底。"""
    try:
        import webview
    except Exception:
        return False

    try:
        webview.create_window(
            TITLE,
            app_url(),
            width=1440,
            height=900,
            min_size=(1024, 720),
            text_select=True,
        )
        # 显式指定 EdgeChromium 后端，避免在部分环境回退到旧版 IE 内核；
        # 先给窗口一个项目图标，避免启动瞬间显示 pythonw 自带图标。
        threading.Thread(target=_icon_worker, daemon=True).start()
        webview.start(gui="edgechromium", icon=str(ICON) if ICON.is_file() else None)
        return True
    except Exception:
        return False


def app_window_alive() -> bool:
    """识别浏览器 App 窗口：可见、Chromium 窗口类、标题为本站标题。"""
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


def run_browser(browser: Path) -> None:
    """用浏览器 App 模式打开，并跟随窗口生命周期管理后端。"""
    profile = str(Path(os.environ.get("LOCALAPPDATA", str(ROOT)) or ROOT) / "Hengjian" / "AppProfile")
    subprocess.Popen([
        str(browser),
        f"--user-data-dir={profile}",
        f"--app={app_url()}",
        "--window-size=1440,900",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-mode",
        "--disable-extensions",
        "--disable-plugins",
        "--disable-sync",
        "--disable-features=Translate,ExtensionsToolbarMenu,EdgeShoppingAssistant",
    ])

    # Edge 的启动进程可能把窗口交给常驻进程后自行退出，只按窗口是否出现等待。
    deadline = time.time() + 30
    while time.time() < deadline and not app_window_alive():
        time.sleep(0.5)

    # 窗口标题在浏览器重建、切换工作区时可能短暂变化，
    # 连续两次确认后才结束，避免误关仍在服务的后端。
    while True:
        time.sleep(2)
        if not app_window_alive():
            time.sleep(10)
            if not app_window_alive():
                break


def main() -> None:
    set_app_id()
    if not VENV_PYW.is_file():
        alert("安装不完整，缺少内置 Python 运行时，请重新安装。")
        return
    if not DIST_INDEX.is_file():
        alert("安装不完整，缺少前端界面文件，请重新安装。")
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
        alert("本地服务启动失败，请检查安装目录是否完整或联系维护者。")
        return

    try:
        if webview2_available() and run_webview():
            return

        browser = find_browser()
        if browser is None:
            alert(
                "未找到可用的显示组件。\n\n"
                "请安装 Microsoft Edge（Windows 10/11 通常自带），"
                "或安装 Microsoft Edge WebView2 运行时后重试。"
            )
            return

        run_browser(browser)
    finally:
        server.terminate()
        try:
            server.wait(timeout=8)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    main()
