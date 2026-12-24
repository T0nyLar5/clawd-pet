"""PreToolUse：擋住不該手改的檔案（pixel_font.py 是烤出來的；Clawd 資料夾每次打包都整個重建）"""
import json, os, sys

try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
p = (d.get('tool_input') or {}).get('file_path', '')
if not p: sys.exit(0)


def norm(path):
    return os.path.abspath(path).replace(chr(92), '/').lower()


# 專案位置從這支腳本的位置（.claude/hooks/）往上推，不看資料夾名稱（別人 clone 下來可能叫 clawd-pet）
root = norm(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
p = norm(os.path.join(d.get('cwd') or '', p))
if p.endswith('/pixel_font.py'):
    print('pixel_font.py 是自動產生的字表，不要手改。要加字就把文字加進 src/lang/（符號加進 tools/bake_font.py 的 EXTRA），'
          '再重跑 python -X utf8 tools/bake_font.py <字型.ttf>', file=sys.stderr)
    sys.exit(2)
if p.startswith(root + '/clawd/'):
    print('Clawd 資料夾是打包結果，每次打包都會整個重建，不要手改。'
          '要改就改 src/ 裡的原始程式再重新打包；設定請在 Clawd 小屋裡改。', file=sys.stderr)
    sys.exit(2)
