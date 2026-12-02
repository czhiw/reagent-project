"""启动器：嵌入式 Python（带 ._pth，处于隔离模式）不会把脚本目录加入 sys.path，
这里手动加入并切到工作目录，然后按 __main__ 运行 web.py。"""

import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
os.chdir(HERE)

runpy.run_path(os.path.join(HERE, "web.py"), run_name="__main__")
