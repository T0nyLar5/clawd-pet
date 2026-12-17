# -*- coding: utf-8 -*-
"""把 Clawd 小屋的每一頁畫成一張拼圖 PNG（不用開 Clawd），換語言、改排版後看一眼字有沒有擠到、被切掉。

用法：
    python -X utf8 tools\\house_shot.py [語言代碼] [-o 輸出.png] [--scale 2]
例如：
    python -X utf8 tools\\house_shot.py en
    python -X utf8 tools\\house_shot.py zh-CN -o C:\\temp\\house_zhCN.png

畫的格子（左到右、上到下）：互動頁、互動頁（跟著滑鼠時）、模式頁、習慣頁（沒指著）、
習慣頁（指著「靠近躲開」＋小紙條）、習慣頁（「站視窗」關掉，「靠近躲開」停用）、語言頁（指著下一個語言）、地球頁籤的小紙條、
系統頁（.pyw 版：不能設定、沒訊號）、系統頁（exe 版：開機啟動開著、捷徑已建、已連上、複製了第 1 行）、系統頁（建立中、指著 FPS、兩行都複製好了）、
齒輪頁籤的小紙條＋首次詢問對話框（勾了一個、指著「好」）、指著「移動時 FPS」的「？」、指著「Claude Code 連動」的「？」（說明框往上冒）、
互動頁（勿擾中、指著「叫我回來」）、互動頁（指著勿擾的「？」）、指著底下快捷鍵的「？」、系統頁（用電池中、恢復預設等第二下、指著省電的「？」）。
字表沒有的字會畫成空心框，終端機也會列出來（要重烤字表，見 tools\\bake_font.py）。
"""
import argparse, os, struct, sys, zlib

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, ROOT)
import tkinter as tk                     # noqa: E402
import i18n, pixel_ui as px, clawd_house as ch   # noqa: E402


class FakeApp:
    """小屋需要的 App 屬性和方法（不開桌寵、不存設定）"""
    def __init__(self, root):
        self.root, self.alive, self.f = root, True, 1.0
        self.mode, self.size, self.cfg = 'pet', 1, {'toggle_key': 'F9', 'fps': 60, 'idle_fps': 30}
        for s in ch.SWITCHES: setattr(self, s[0], True)
        self.sys = {}                    # 系統頁的假狀態（每張截圖換）
        self.battery = None; self.dnd = 0  # 用電池嗎、勿擾還剩幾分（0＝沒開、None＝睡到叫醒）
    def dnd_left(self): return self.dnd
    def launch_cmd(self): return ['Clawd.exe'] if self.sys.get('exe') else None
    def autostart_on(self): return self.sys.get('auto', False)
    def shortcut_state(self): return self.sys.get('sc', 'unsupported')
    def cc_link_state(self): return self.sys.get('cc', 'none')
    def __getattr__(self, name):         # toggle_* / set_mode / start_rainbow …：截圖不需要真的做事
        return lambda *a, **k: None
    def set_lang(self, code): i18n.set_lang(code)
    def key_name(self): return 'F9'


def write_png(path, w, h, rgb):
    raw = b''.join(b'\x00' + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) +
                 chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def blit(out, OW, ox, oy, sf, n):
    """邏輯畫布 sf 放大 n 倍，貼到輸出圖 out（寬 OW）的 (ox, oy)"""
    for y in range(sf.h):
        row = b''.join(bytes(sf.buf[(y * sf.w + x) * 3:(y * sf.w + x) * 3 + 3]) * n for x in range(sf.w))
        for j in range(n):
            i = ((oy + y * n + j) * OW + ox) * 3
            out[i:i + len(row)] = row


def previews(out, OW, ox, oy, house):
    """模式頁的大小預覽（小屋是另外疊在 Canvas 上的實體像素小圖，這裡照同樣位置畫回去）"""
    KEYC = '#ff00fe'
    for x, y, s, sel in house.pv_place:
        sm = px.Surface(ch.PV_W, ch.PV_H, KEYC)
        px.clawd(sm, 2, 1, eyes='happy' if sel else 'open', legs=2, blush=sel)
        key = px.rgb(KEYC)
        for yy in range(ch.PV_H):
            for xx in range(ch.PV_W):
                c = bytes(sm.buf[(yy * ch.PV_W + xx) * 3:(yy * ch.PV_W + xx) * 3 + 3])
                if c == key: continue
                for j in range(s):
                    i = ((oy + y + yy * s + j) * OW + ox + x + xx * s) * 3
                    out[i:i + 3 * s] = c * s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('lang', nargs='?', default=i18n.BASE)
    ap.add_argument('-o', '--out')
    ap.add_argument('--scale', type=int, default=2)
    a = ap.parse_args()
    if a.lang not in i18n.available(): sys.exit(f'找不到 lang\\{a.lang}.json（有：{", ".join(i18n.available())}）')
    i18n.set_lang(a.lang)
    root = tk.Tk(); root.withdraw()
    app = FakeApp(root)
    h = ch.House(app)
    n = h.N = a.scale
    others = [c for c in i18n.available() if c != a.lang]
    sw = lambda attr: next(('sw', s[0], s[1]) for s in ch.SWITCHES if s[0] == attr)
    shots = [
        dict(tab=0), dict(tab=0, mode='follow'), dict(tab=1), dict(tab=2),
        dict(tab=2, hover=sw('perch_flee'), tip=sw('perch_flee')),
        dict(tab=2, perch=False, hover=sw('perch_flee'), tip=sw('perch_flee')),
        dict(tab=ch.LANG_TAB, hover=('lang', others[0]) if others else None),
        dict(tab=2, hover=('tab', ch.LANG_TAB), tip=('tab', ch.LANG_TAB)),
        dict(tab=ch.SYS_TAB),
        dict(tab=ch.SYS_TAB, sys=dict(exe=True, auto=True, sc='exists', cc='live'), step=1),
        dict(tab=ch.SYS_TAB, sys=dict(exe=True, sc='busy', cc='old'), hover=('fps', 'idle_fps', 15), copied=True),
        dict(tab=2, hover=('tab', ch.SYS_TAB), tip=('tab', ch.SYS_TAB), setup=True),
        dict(tab=ch.SYS_TAB, sys=dict(exe=True, auto=True, sc='none', cc='live'), hover=('help', 'fps'), tip=('help', 'fps')),
        dict(tab=ch.SYS_TAB, sys=dict(exe=True, sc='exists', cc='none'), hover=('help', 'cc'), tip=('help', 'cc')),
        dict(tab=0, dnd=25, hover=('cmd', 'recall')), dict(tab=0, hover=('help', 'dnd'), tip=('help', 'dnd')),
        dict(tab=2, hover=('help', 'keys'), tip=('help', 'keys')),
        dict(tab=ch.SYS_TAB, sys=dict(exe=True, auto=True, sc='exists', cc='live'), battery=True, reset='confirm',
             hover=('help', 'battery'), tip=('help', 'battery')),
    ]
    cols, gap = 4, 6 * n
    rows = (len(shots) + cols - 1) // cols
    OW, OH = cols * (ch.W * n + gap) + gap, rows * (ch.H * n + gap) + gap
    out = bytearray(b'\x30\x30\x30' * (OW * OH))
    for k, s in enumerate(shots):
        app.mode, app.perch = s.get('mode', 'pet'), s.get('perch', True)
        h.tab, h.hover, h.tip, h.pressed = s['tab'], s.get('hover'), s.get('tip'), None
        app.sys = s.get('sys', {}); h.copy_step = s.get('step', 0); h.copied_until = 9e9 if s.get('copied') else 0
        app.dnd, app.battery = s.get('dnd', 0), s.get('battery')
        h.reset_until = 9e9 if s.get('reset') == 'confirm' else 0
        sf = h.compose()
        ox, oy = gap + (k % cols) * (ch.W * n + gap), gap + (k // cols) * (ch.H * n + gap)
        blit(out, OW, ox, oy, sf, n)
        previews(out, OW, ox, oy, h)
        if h.overlay:                    # 系統頁「？」的說明框（字比較小，另外用自己的倍率疊上去）
            x_, y_, fine, fs = h.overlay
            blit(out, OW, ox + x_, oy + y_, fine, fs)
        if s.get('setup'):               # 首次詢問對話框疊在右下角
            d = ch.SetupDialog(root, lambda *a: None, near=(0, 0), n=1)
            d.checks['autostart'] = True; d.hover = ('btn', 'ok')
            dsf = d.compose(); d.close()
            blit(out, OW, ox + (ch.W - d.W - 4) * n, oy + (ch.H - d.H - 26) * n, dsf, n)
    path = a.out or os.path.join(os.path.dirname(ROOT), f'house_{a.lang}.png')
    write_png(path, OW, OH, out)
    root.destroy()
    if px.missing: print('字表沒有這些字（畫成空心框；重烤字表見 tools\\bake_font.py）：', ''.join(sorted(px.missing)))
    print(f'{len(shots)} 張（{a.lang}，{n} 倍）→ {path}')


if __name__ == '__main__':
    main()
