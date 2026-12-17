"""PostToolUse：改完 Python 檔立刻檢查語法，錯了就讓 Claude 馬上知道"""
import json, py_compile, sys
try: d = json.load(sys.stdin)
except Exception: sys.exit(0)
p = (d.get('tool_input') or {}).get('file_path', '')
if not p.lower().endswith(('.py', '.pyw')): sys.exit(0)
try:
    py_compile.compile(p, doraise=True, cfile=None)
except py_compile.PyCompileError as e:
    print(f'語法錯誤：{e.msg}', file=sys.stderr); sys.exit(2)
except Exception:
    pass
