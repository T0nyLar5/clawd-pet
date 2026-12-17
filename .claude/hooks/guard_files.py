"""PreToolUse：擋住不該手改的檔案（pixel_font.py 是烤出來的；Clawd 資料夾每次打包都整個重建）"""
import json, sys

try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
p = (d.get('tool_input') or {}).get('file_path', '').replace(chr(92), '/').lower()
if p.endswith('/pixel_font.py'):
    print('pixel_font.py 是自動產生的字表，不要手改。要加字請改 tools/bake_font.py 的 EXTRA，'
          '再重跑 python -X utf8 tools/bake_font.py <字型.ttf>', file=sys.stderr)
    sys.exit(2)
if '/clawd_pet/clawd/' in p:
    print('Clawd 資料夾是打包結果，每次打包都會整個重建，不要手改。'
          '要改就改原始程式或 .pyw 版的 settings.json，再重新打包。', file=sys.stderr)
    sys.exit(2)
