"""Налаштування консолі: UTF-8 на Windows і кольори (за можливості)."""
import os
import sys

_COLORS = {"grey": "90", "red": "31", "green": "32", "yellow": "33", "cyan": "36", "bold": "1"}
_use_color = False


def setup_console():
    """Кирилиця та символи ✓/✗ без UnicodeEncodeError у будь-якій консолі."""
    global _use_color
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if os.name == "nt":
        os.system("")  # вмикає ANSI-послідовності в консолі Windows 10+
    _use_color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def color(text, name):
    if not _use_color or name not in _COLORS:
        return text
    return f"\033[{_COLORS[name]}m{text}\033[0m"
