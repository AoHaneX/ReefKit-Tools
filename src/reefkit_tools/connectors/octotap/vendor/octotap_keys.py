# Vendored snapshot of OctoTap 1.0.0 (MIT) src/octotap/keys.py -- do not edit; run scripts/sync-octotap.ps1.
"""Key names, virtual-key codes and hotkey combinations (pure data, no Windows call).

Key names are *virtual keys*: ``a`` is the key that produces "a" on the active layout (so it also works on
AZERTY), ``1`` is the digit-row key (which produces ``&`` without Shift on AZERTY; use ``num1`` for the keypad).
Any other single character is typed as Unicode text by the backend, whatever the layout.
"""

from __future__ import annotations

import string
from dataclasses import dataclass

# canonical name -> (virtual-key code, needs the "extended key" flag)
KEYS: dict[str, tuple[int, bool]] = {}
for _c in string.ascii_lowercase:
    KEYS[_c] = (ord(_c.upper()), False)
for _d in string.digits:
    KEYS[_d] = (ord(_d), False)
for _i in range(1, 25):
    KEYS[f"f{_i}"] = (0x6F + _i, False)
for _i in range(10):
    KEYS[f"num{_i}"] = (0x60 + _i, False)
KEYS.update(
    {
        "enter": (0x0D, False), "tab": (0x09, False), "space": (0x20, False), "backspace": (0x08, False),
        "escape": (0x1B, False), "delete": (0x2E, True), "insert": (0x2D, True), "home": (0x24, True),
        "end": (0x23, True), "pageup": (0x21, True), "pagedown": (0x22, True), "left": (0x25, True),
        "up": (0x26, True), "right": (0x27, True), "down": (0x28, True), "capslock": (0x14, False),
        "numlock": (0x90, True), "scrolllock": (0x91, False), "printscreen": (0x2C, True), "pause": (0x13, False),
        "apps": (0x5D, True), "num+": (0x6B, False), "num-": (0x6D, False), "num*": (0x6A, False),
        "num/": (0x6F, True), "num.": (0x6E, False), "numenter": (0x0D, True),
        "ctrl": (0x11, False), "shift": (0x10, False), "alt": (0x12, False), "win": (0x5B, True),
        "lctrl": (0xA2, False), "rctrl": (0xA3, True), "lshift": (0xA0, False), "rshift": (0xA1, False),
        "lalt": (0xA4, False), "ralt": (0xA5, True), "rwin": (0x5C, True),
    }
)  # fmt: skip
ALIASES = {
    "control": "ctrl", "return": "enter", "esc": "escape", "del": "delete", "ins": "insert", "pgup": "pageup",
    "pgdn": "pagedown", "windows": "win", "cmd": "win", "super": "win", "menu": "apps", " ": "space",
    "arrowleft": "left", "arrowright": "right", "arrowup": "up", "arrowdown": "down", "prtsc": "printscreen",
    "break": "pause",
}  # fmt: skip
MODIFIER_NAMES = ("ctrl", "shift", "alt", "win")
# Left/right/generic modifier virtual keys -> generic modifier, as reported by the keyboard hook.
MODIFIER_OF_VK = {
    0x10: "shift", 0xA0: "shift", 0xA1: "shift", 0x11: "ctrl", 0xA2: "ctrl", 0xA3: "ctrl",
    0x12: "alt", 0xA4: "alt", 0xA5: "alt", 0x5B: "win", 0x5C: "win",
}  # fmt: skip
_MODIFIER_KEYS = set(MODIFIER_NAMES) | {"lctrl", "rctrl", "lshift", "rshift", "lalt", "ralt", "rwin"}
_NAME_OF_VK: dict[int, str] = {}
for _name, (_vk, _ext) in KEYS.items():
    _NAME_OF_VK.setdefault(_vk, _name)


@dataclass(frozen=True)
class KeySpec:
    """A resolved key: a virtual key, or a character typed as Unicode when ``vk`` is None."""

    name: str
    vk: int | None = None
    extended: bool = False
    char: str | None = None


def canonical(name: str) -> str:
    """Return the canonical name of a key (lower case, aliases resolved); "" when empty."""
    if name == " ":
        return "space"
    text = name.strip()
    if len(text) == 1:
        return text.lower() if text.isalpha() else text
    text = text.lower()
    return ALIASES.get(text, text)


def is_valid_key(name: str) -> bool:
    key = canonical(name)
    return key in KEYS or (len(key) == 1 and key.isprintable())


def resolve_key(name: str) -> KeySpec:
    key = canonical(name)
    if key in KEYS:
        vk, extended = KEYS[key]
        return KeySpec(key, vk, extended)
    if len(key) == 1 and key.isprintable():
        return KeySpec(key, None, False, key)
    raise ValueError(f"Unknown key: {name!r}")


def is_modifier(name: str) -> bool:
    return canonical(name) in _MODIFIER_KEYS


def key_name_of_vk(vk: int) -> str | None:
    """Canonical name of a virtual key as reported by the keyboard hook (None when unknown)."""
    return MODIFIER_OF_VK.get(vk) or _NAME_OF_VK.get(vk)


_DISPLAY = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "win": "Win"}


class ComboError(ValueError):
    """A hotkey text that cannot be used."""


@dataclass(frozen=True)
class Combo:
    """A hotkey: some modifiers plus one main key. ``text`` is the canonical, display form."""

    mods: frozenset[str]
    key: str

    @property
    def text(self) -> str:
        parts = [_DISPLAY[m] for m in MODIFIER_NAMES if m in self.mods]
        parts.append(self.key.upper() if len(self.key) == 1 or self.key[1:].isdigit() else self.key.capitalize())
        return "+".join(parts)

    @property
    def vk(self) -> int:
        return KEYS[self.key][0]


def parse_combo(text: str) -> Combo:
    """Parse ``Ctrl+Alt+F6``-like text. Raises ComboError when it is not a usable hotkey.

    A hotkey that is swallowed system-wide must not break normal typing: without Ctrl, Alt or Win it has to be a
    function key (F1-F24) or Pause/ScrollLock.
    """
    if not text or not text.strip():
        raise ComboError("empty hotkey")
    pieces = [piece for piece in text.replace(" ", "").split("+") if piece]
    if not pieces:
        raise ComboError("empty hotkey")
    *mod_names, main = pieces
    mods: set[str] = set()
    for item in mod_names:
        name = canonical(item)
        if name not in MODIFIER_NAMES:
            raise ComboError(f"{item!r} is not a modifier")
        mods.add(name)
    key = canonical(main)
    if key in _MODIFIER_KEYS or key not in KEYS:
        raise ComboError(f"{main!r} cannot be the main key of a hotkey")
    plain_ok = key.startswith("f") and key[1:].isdigit() or key in ("pause", "scrolllock")
    if not (mods & {"ctrl", "alt", "win"}) and not plain_ok:
        raise ComboError("a hotkey needs Ctrl, Alt or Win unless it is a function key")
    return Combo(frozenset(mods), key)


# Combinations that Windows keeps for itself or that would make the machine hard to use.
RESERVED = {
    "Ctrl+Alt+Delete", "Alt+F4", "Alt+Tab", "Ctrl+Shift+Escape", "Win+L", "Win+D", "Win+Tab", "Ctrl+Escape",
    "Alt+Escape", "Win+R", "Win+E", "Ctrl+Alt+Escape", "Alt+Space",
}  # fmt: skip
