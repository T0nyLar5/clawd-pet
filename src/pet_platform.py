# -*- coding: utf-8 -*-
"""選平台層：Windows 用 platform_win.py，Mac 用 platform_mac.py（兩邊的函式名稱一樣，見 docs/16）"""
import sys

if sys.platform == 'win32':
    from platform_win import *          # noqa: F401,F403
    from platform_win import _subtract  # noqa: F401
elif sys.platform == 'darwin':
    from platform_mac import *          # noqa: F401,F403
    from platform_mac import _subtract  # noqa: F401
else:
    raise SystemExit('Clawd 目前只支援 Windows 和 macOS')
