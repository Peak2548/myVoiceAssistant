"""Global push-to-talk hotkey (hold to talk) using pynput."""
import re
from typing import Callable, Optional

_MODS = {"ctrl": "<ctrl>", "alt": "<alt>", "shift": "<shift>", "meta": "<cmd>", "win": "<cmd>"}
_KEYS = {
    "space": "<space>", "return": "<enter>", "enter": "<enter>", "esc": "<esc>",
    "escape": "<esc>", "tab": "<tab>", "backspace": "<backspace>", "del": "<delete>",
    "ins": "<insert>", "pgup": "<page_up>", "pgdown": "<page_down>", "home": "<home>",
    "end": "<end>", "up": "<up>", "down": "<down>", "left": "<left>", "right": "<right>",
}


def qt_to_pynput(text: str) -> str:
    """'Ctrl+Alt+Space' -> '<ctrl>+<alt>+<space>'."""
    out = []
    for part in [p.strip().lower() for p in text.split(",")[0].split("+") if p.strip()]:
        if part in _MODS:
            out.append(_MODS[part])
        elif part in _KEYS:
            out.append(_KEYS[part])
        elif re.fullmatch(r"f\d{1,2}", part):
            out.append(f"<{part}>")
        elif len(part) == 1:
            out.append(part)
        else:
            out.append(f"<{part.replace(' ', '_')}>")
    return "+".join(out)


class HotkeyManager:
    """Calls on_down when the full combo is pressed and on_up when it is released."""

    def __init__(self, on_down: Callable[[], None], on_up: Callable[[], None]):
        self.on_down, self.on_up = on_down, on_up
        self._listener = None

    def configure(self, combo: Optional[str]) -> Optional[str]:
        """(Re)start with a new combo (Qt format). Returns an error string or None."""
        self.stop()
        if not combo:
            return None
        try:
            from pynput import keyboard
            keys = set(keyboard.HotKey.parse(qt_to_pynput(combo)))
        except Exception as e:
            return f"Hotkey unavailable: {e}"

        down = set()

        def press(key):
            ck = self._listener.canonical(key)
            if ck in keys:
                was_full = down == keys
                down.add(ck)
                if down == keys and not was_full:
                    self.on_down()

        def release(key):
            ck = self._listener.canonical(key)
            if ck in down:
                was_full = down == keys
                down.discard(ck)
                if was_full:
                    self.on_up()

        try:
            self._listener = keyboard.Listener(on_press=press, on_release=release)
            self._listener.daemon = True
            self._listener.start()
        except Exception as e:
            self._listener = None
            return f"Hotkey unavailable: {e}"
        return None

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
