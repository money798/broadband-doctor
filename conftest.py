import sys
from pathlib import Path

# 让 pytest 能找到 src/netroot，无需安装成包
sys.path.insert(0, str(Path(__file__).parent / "src"))
