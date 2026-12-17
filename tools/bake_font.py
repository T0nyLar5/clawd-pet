# -*- coding: utf-8 -*-
"""把小屋和像素右鍵選單用到的字，從像素字型烤成點陣字表 pixel_font.py。

用法（開發時才需要，要裝 Pillow）：
    python -X utf8 tools\\bake_font.py <字型檔.ttf>

- 字型：俐方體11號（OFL 1.1，https://github.com/ACh-K/Cubic-11），12px 時一格剛好是一個像素
  （unitsPerEm 1200、每格 100 units），用不反鋸齒的 1-bit 畫出來就是原本的點陣。
- 字型原檔不放進專案；專案裡只留烤好的 pixel_font.py、licenses\\OFL.txt 和出處說明。
- 要烤哪些字：lang\\*.json 每個語言的介面文字（i18n.shown_strings：介面文字 + _meta.name；不含 _readme 這類底線鍵、不含用系統字型畫的提示泡泡）
  + 可列印 ASCII（英文要能畫）+ EXTRA（介面上的符號）。程式裡不再寫介面文字，所以不掃 .py 檔
  （以前會掃 clawd_house.py、pixel_ui.py 的字串常數，現在那裡只剩 --selftest 的錯誤訊息，烤進去只是浪費）。
  改了語言檔、加了新語言就重跑一次；漏烤的字 --selftest 和 tools\\lang_check.py 會抓出來。
"""
import os, sys

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, ROOT)
import i18n                                  # noqa: E402  （i18n 不依賴 tkinter，烤字時直接讀語言檔）

EXTRA = '…✓▶◀↑↓←→・．'      # 介面文字以外、可能會畫到的符號（介面文字本身改放 lang\\*.json，會自動收集）
SIZE = 12


def wanted_chars():
    chars = set(chr(c) for c in range(0x20, 0x7f)) | set(EXTRA)
    for code in i18n.available():                    # 每個語言檔的介面文字
        chars |= {c for s in i18n.shown_strings(code) for c in s if c.isprintable()}
    return sorted(chars)


def bake(font_path, out_path):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(font_path, SIZE)
    ascent, descent = font.getmetrics()
    glyphs, missing = {}, []
    for ch in wanted_chars():
        if not ch.isspace() and not font.getmask(ch).getbbox():   # 字型裡沒有這個字（畫出來是空的；空白本來就是空的）
            missing.append(ch); continue
        adv = round(font.getlength(ch))
        x0, y0, x1, y1 = font.getbbox(ch)
        w, h = max(0, x1 - x0), max(0, y1 - y0)
        rows = []
        if w and h:
            im = Image.new('1', (w, h), 0)
            ImageDraw.Draw(im).text((-x0, -y0), ch, font=font, fill=1)
            px = im.load()
            for y in range(h):
                v = 0
                for x in range(w):
                    if px[x, y]: v |= 1 << (w - 1 - x)
                rows.append(v)
        glyphs[ch] = (adv, x0, y0, w, tuple(rows))
    with open(out_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# -*- coding: utf-8 -*-\n')
        f.write('# 自動產生，不要手改：python -X utf8 tools\\bake_font.py <字型檔>\n')
        f.write('# 字形取自「俐方體11號」（SIL Open Font License 1.1，https://github.com/ACh-K/Cubic-11），\n')
        f.write('# 依 OFL 以相同授權散布，授權全文見 licenses/OFL.txt，出處見 licenses/pixel_font_出處.txt。\n')
        f.write('# 每個字：(前進寬度, 左偏移, 從行頂往下的偏移, 寬, (每列的位元，最高位＝最左邊))\n')
        f.write(f'SIZE, ASCENT, DESCENT = {SIZE}, {ascent}, {descent}\n')
        f.write(f'LINE = {ascent + descent}\n')
        f.write('GLYPHS = {\n')
        for ch, g in glyphs.items():
            f.write(f'    {ch!r}: {g!r},\n')
        f.write('}\n')
    print(f'baked {len(glyphs)} glyphs -> {out_path}')
    if missing: print('字型裡沒有（這些字會畫成空心框，請換個說法或換字型）：', ''.join(missing))


if __name__ == '__main__':
    if len(sys.argv) < 2: print(__doc__); sys.exit(1)
    bake(sys.argv[1], os.path.join(ROOT, 'pixel_font.py'))
