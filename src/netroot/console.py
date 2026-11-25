"""Windows 控制台 UTF-8 支持。

Windows 默认代码页是 GBK(936)，Python 3 输出中文会乱码或抛 UnicodeEncodeError。
这个模块把控制台代码页切到 65001 并把 stdout/stderr 设为 UTF-8。
"""

from __future__ import annotations

import os
import sys


def enable_utf8_console() -> None:
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:  # noqa: BLE001 - 非交互环境（如重定向到文件）忽略即可
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
