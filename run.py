"""本地运行入口：避免安装源码包，直接加 sys.path。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from netroot.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
