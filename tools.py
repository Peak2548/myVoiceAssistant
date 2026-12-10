"""Tool implementations for the voice assistant (Windows)."""
import os
import re
import shutil
import subprocess
import webbrowser
from pathlib import Path
from typing import Callable, Dict, Optional
from urllib.parse import quote_plus, urlparse

import config

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEFAULT_URL = "https://google.com"
VOLUME_STEP = 10  # percent


def _env_path(var: str, *parts: str) -> Optional[Path]:
    base = os.environ.get(var)
    return Path(base, *parts) if base else None


# ---------------------------------------------------------------- browser

def _find_chrome() -> Optional[str]:
    candidates = [
        _env_path("PROGRAMFILES", "Google", "Chrome", "Application", "chrome.exe"),
        _env_path("PROGRAMFILES(X86)", "Google", "Chrome", "Application", "chrome.exe"),
        _env_path("LOCALAPPDATA", "Google", "Chrome", "Application", "chrome.exe"),
    ]
    for path in candidates:
        if path and path.exists():
            return str(path)
    return shutil.which("chrome")


def _normalize_url(url: Optional[str]) -> str:
    url = (url or "").strip() or DEFAULT_URL
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        url = "https://" + url
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError("Only http/https URLs are allowed")
    return url


def open_chrome(url: str = DEFAULT_URL) -> str:
    """Open Chrome to a URL (falls back to the default browser)."""
    try:
        url = _normalize_url(url)
    except ValueError as e:
        return f"Refused to open URL: {e}"

    chrome = _find_chrome()
    if chrome:
        try:
            subprocess.Popen([chrome, url])
            return f"Opened Chrome to {url}"
        except OSError:
            pass
    try:
        webbrowser.open(url)
        return f"Opened {url} in default browser"
    except Exception as e:
        return f"Failed to open browser: {e}"


def search_google(query: str) -> str:
    """Search Google for a query."""
    return open_chrome(f"https://www.google.com/search?q={quote_plus(query)}")


def search_youtube(query: str) -> str:
    """Search YouTube for a query."""
    return open_chrome(f"https://www.youtube.com/results?search_query={quote_plus(query)}")


# ---------------------------------------------------------------- apps
# Only apps listed here can be opened. The model's text is never passed to a
# shell, so a bad/injected request can't run arbitrary commands.

def _launch_discord() -> None:
    exe = _env_path("LOCALAPPDATA", "Discord", "Update.exe")
    if not exe or not exe.exists():
        raise FileNotFoundError("Discord is not installed in the default location")
    subprocess.Popen([str(exe), "--processStart", "Discord.exe"])


def _launch_vscode() -> None:
    exe = _env_path("LOCALAPPDATA", "Programs", "Microsoft VS Code", "Code.exe")
    if exe and exe.exists():
        subprocess.Popen([str(exe)])
        return
    found = shutil.which("code")
    if not found:
        raise FileNotFoundError("VS Code not found")
    subprocess.Popen([found], creationflags=CREATE_NO_WINDOW)


def _exe(name: str) -> Callable[[], None]:
    return lambda: subprocess.Popen([name])


def _uri(uri: str) -> Callable[[], None]:
    return lambda: os.startfile(uri)  # type: ignore[attr-defined]


APP_LAUNCHERS: Dict[str, Callable[[], None]] = {
    "discord": _launch_discord,
    "spotify": _uri("spotify:"),
    "steam": _uri("steam://open/main"),
    "calculator": _exe("calc.exe"),
    "notepad": _exe("notepad.exe"),
    "paint": _exe("mspaint.exe"),
    "explorer": _exe("explorer.exe"),
    "vscode": _launch_vscode,
}

APP_ALIASES = {
    "calc": "calculator", "เครื่องคิดเลข": "calculator",
    "vs code": "vscode", "visual studio code": "vscode", "code": "vscode",
    "file explorer": "explorer", "files": "explorer",
    "สตีม": "steam", "ดิสคอร์ด": "discord", "สปอติฟาย": "spotify",
}


def open_app(app_name: str) -> str:
    """Open a known Windows application by name."""
    key = (app_name or "").strip().lower()
    key = APP_ALIASES.get(key, key)

    if key in ("chrome", "google chrome", "browser"):
        return open_chrome()

    for item in config.settings.get("custom_apps", []):
        if str(item.get("name", "")).strip().lower() == key and item.get("target"):
            try:
                os.startfile(item["target"])  # type: ignore[attr-defined]
                return f"Opened {key}"
            except Exception as e:
                return f"Failed to open {key}: {e}"

    launcher = APP_LAUNCHERS.get(key)
    if launcher is None:
        known = ", ".join(sorted(APP_LAUNCHERS))
        return f"I don't know the app '{app_name}'. Known apps: {known}, chrome."
    try:
        launcher()
        return f"Opened {key}"
    except Exception as e:
        return f"Failed to open {key}: {e}"


# ---------------------------------------------------------------- volume

def _clamp(v: int) -> int:
    return max(0, min(100, v))


def _volume_pycaw(level: Optional[int], direction: Optional[str]) -> Optional[int]:
    """Set volume through Windows Core Audio. Returns the new level, or None on failure."""
    try:
        from pycaw.pycaw import AudioUtilities
    except ImportError:
        return None
    try:
        device = AudioUtilities.GetSpeakers()
        vol = getattr(device, "EndpointVolume", None)  # newer pycaw
        if vol is None:                                 # older pycaw
            from ctypes import POINTER, cast
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import IAudioEndpointVolume
            iface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            vol = cast(iface, POINTER(IAudioEndpointVolume))

        if level is None:
            current = round(vol.GetMasterVolumeLevelScalar() * 100)
            level = _clamp(current + (VOLUME_STEP if direction == "up" else -VOLUME_STEP))
        vol.SetMute(0, None)
        vol.SetMasterVolumeLevelScalar(level / 100.0, None)
        return level
    except Exception:
        return None


def _press_volume_keys(key_code: int, times: int) -> None:
    """Send volume keys (174 = down, 175 = up). Each press is ~2%."""
    if times <= 0:
        return
    script = (
        "$w = New-Object -ComObject WScript.Shell; "
        f"1..{times} | ForEach-Object {{ $w.SendKeys([char]{key_code}) }}"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        check=True, creationflags=CREATE_NO_WINDOW, timeout=30,
    )


def adjust_volume(level: Optional[int] = None, direction: Optional[str] = None) -> str:
    """Set volume to level (0-100) or step it up/down."""
    if level is not None:
        try:
            level = _clamp(int(round(float(level))))
        except (TypeError, ValueError):
            return "Invalid volume level"
    direction = (direction or "").strip().lower() or None
    if level is None and direction not in ("up", "down"):
        return "Please specify a level (0-100) or direction ('up'/'down')"

    # 1) pycaw (accurate)
    result = _volume_pycaw(level, direction)
    if result is not None:
        return f"Volume set to {result}%"

    # 2) nircmd (accurate)
    nircmd = shutil.which("nircmd")
    try:
        if nircmd:
            if level is not None:
                subprocess.run([nircmd, "setsysvolume", str(int(level * 655.35))],
                               check=True, creationflags=CREATE_NO_WINDOW)
                return f"Set volume to {level}%"
            delta = int(VOLUME_STEP * 655.35) * (1 if direction == "up" else -1)
            subprocess.run([nircmd, "changesysvolume", str(delta)],
                           check=True, creationflags=CREATE_NO_WINDOW)
            return "Increased volume" if direction == "up" else "Decreased volume"

        # 3) media keys (approximate)
        if level is not None:
            _press_volume_keys(174, 50)               # all the way down
            _press_volume_keys(175, round(level / 2))  # then up
            return f"Set volume to approximately {level}%"
        _press_volume_keys(175 if direction == "up" else 174, VOLUME_STEP // 2)
        return "Increased volume" if direction == "up" else "Decreased volume"
    except Exception as e:
        return f"Volume control failed: {e}. Try: pip install pycaw"


# ---------------------------------------------------------------- registry

TOOLS = [
    {
        "name": "open_chrome",
        "description": "Open Chrome browser to a URL or the default page",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL to open (default: google.com)"}
            },
        },
    },
    {
        "name": "search_google",
        "description": "Search Google for a query",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Search query"}},
            "required": ["query"],
        },
    },
    {
        "name": "search_youtube",
        "description": "Search YouTube for a video, song or channel",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Search query"}},
            "required": ["query"],
        },
    },
    {
        "name": "open_app",
        "description": "Open a Windows app: discord, spotify, steam, calculator, notepad, paint, explorer, vscode, chrome",
        "parameters": {
            "type": "object",
            "properties": {"app_name": {"type": "string", "description": "Name of the app to open"}},
            "required": ["app_name"],
        },
    },
    {
        "name": "adjust_volume",
        "description": "Set system volume to an exact level (0-100) or raise/lower it by a step",
        "parameters": {
            "type": "object",
            "properties": {
                "level": {"type": "integer", "description": "Exact volume level 0-100"},
                "direction": {"type": "string", "enum": ["up", "down"], "description": "Step direction"},
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "open_chrome": open_chrome,
    "search_google": search_google,
    "search_youtube": search_youtube,
    "open_app": open_app,
    "adjust_volume": adjust_volume,
}


def get_tools() -> list:
    """TOOLS with the user's custom app names added to open_app's description."""
    import copy
    tools = copy.deepcopy(TOOLS)
    custom = [str(a.get("name", "")).strip() for a in config.settings.get("custom_apps", [])]
    custom = [c for c in custom if c]
    if custom:
        for t in tools:
            if t["name"] == "open_app":
                t["description"] += ". Also: " + ", ".join(custom)
    return tools


def execute_tool(name: str, args: dict) -> str:
    """Execute a tool by name with given arguments."""
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return f"Unknown tool: {name}"
    try:
        return func(**(args or {}))
    except Exception as e:
        return f"Tool execution error: {e}"
