# -*- coding: utf-8 -*-
"""像素 UI 共用工具：邏輯畫布（Surface）、烤好的像素字、Clawd 小圖、整數倍放大顯示、像素右鍵選單（PixelMenu）。

只用 tkinter，不依賴 customtkinter。小屋（clawd_house.py）用它畫整個視窗，
主程式的右鍵選單（App.on_menu）用這裡的 PixelMenu。
做法和 clawd_pet.render() 一樣：先在 1 倍大的 RGB 緩衝區畫好，轉成 PPM，再用 Tk 的 copy -zoom 整數倍放大，
所以不會內插、不會糊。
"""
import time
import tkinter as tk
import pet_platform as P
from pixel_font import GLYPHS, LINE, ASCENT

# ── Clawd 的配色（和 clawd_pet.pyw 的顏色常數相同；這裡不 import 主程式，避免循環匯入） ──
OUTLINE = '#1a0f0c'
BODY, HI, SH, SIDE, LEG = '#de7a54', '#f6a47c', '#b55b3c', '#c86a48', '#9c4a2f'
EYE, BLUSH = '#1c100c', '#ff8fa0'
HEART, BANG, QC, STAR, SWEAT = '#ff6f91', '#ffd84a', '#9fd8ff', '#ffe066', '#8fd3ff'
HOLE, SOIL, DUST = '#2b1a12', '#8a5a3c', '#eadfce'
KEYON = '#8dffd9'
WHITE = '#ffffff'

missing = set()            # 畫的時候遇到字表裡沒有的字就記在這裡（--selftest 會檢查它是空的）
_rgb = {}


def rgb(c):
    v = _rgb.get(c)
    if v is None: v = _rgb[c] = bytes.fromhex(c[1:])
    return v


def text_width(s, scale=1):
    w = 0
    for ch in s:
        g = GLYPHS.get(ch)
        w += g[0] if g else 8
    return w * scale


def missing_chars(strings):
    """回傳這些字串裡、字表沒有的字（換行不算）"""
    return {c for s in strings for c in s if c not in GLYPHS and c != '\n'}


# ── 切行（多語言：英文照單字切、中日文照字切） ──
NO_START = set('，、。．：；！？）」』》〉,.;:!?)]}…～')   # 不能放在行首的標點：留在上一行行尾，可以凸出去一點（避頭點）
HANG = 13                                                  # 行尾標點最多凸出去幾格（一個全形字寬）


def is_wide(ch):
    """中日韓的字（一個字一個字切、直書頁籤可以一個字一個字往下排）"""
    return ord(ch) >= 0x2E80


def _tokens(s):
    out, word = [], ''
    for ch in s:
        if ch.isspace() or is_wide(ch):
            if word: out.append(word); word = ''
            out.append(ch)
        else:
            word += ch
    if word: out.append(word)
    return out


def wrap(s, width, first=None):
    """把 s 切成好幾行（回傳 list）。'\\n' 一定換行；其他照寬度自動切：英文等有空白的語言照單字，中日文照字。
    first：第一行的寬度（例如右邊有東西擋著），沒給就和 width 一樣。太長的單字自己一行（不硬切）"""
    out = []
    for para in s.split('\n'):
        line = ''
        for tok in _tokens(para):
            if tok.isspace() and not line: continue             # 換行後的空白不要留在行首
            w = first if (first is not None and not out) else width
            if line.strip() and not tok.isspace() and tok not in NO_START and text_width((line + tok).rstrip()) > w:
                out.append(line.rstrip()); line = tok
            else:
                line += tok
        out.append(line.rstrip())
    return out


def line_fits(line, width):
    """這一行放得進 width 嗎（行尾的標點可以凸出去 HANG 格）"""
    w = text_width(line)
    if line and line[-1] in NO_START: w = max(w - HANG, text_width(line[:-1]))
    return w <= width


class Surface:
    """1 倍大的 RGB 畫布。座標都是邏輯像素；畫超出範圍的部分自動裁掉。"""
    def __init__(self, w, h, bg='#000000'):
        self.w, self.h = w, h
        self.buf = bytearray(rgb(bg) * (w * h))

    # ── 基本形狀 ──
    def px(self, x, y, w=1, h=1, c=OUTLINE):
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(self.w, int(x) + w), min(self.h, int(y) + h)
        if x1 <= x0 or y1 <= y0: return
        run = rgb(c) * (x1 - x0)
        W, b = self.w, self.buf
        for j in range(y0, y1):
            i = (j * W + x0) * 3
            b[i:i + len(run)] = run

    def hline(self, x, y, w, c): self.px(x, y, w, 1, c)
    def vline(self, x, y, h, c): self.px(x, y, 1, h, c)

    def rect(self, x, y, w, h, c):
        self.hline(x, y, w, c); self.hline(x, y + h - 1, w, c)
        self.vline(x, y, h, c); self.vline(x + w - 1, y, h, c)

    def rrect(self, x, y, w, h, c):
        """切掉四個角的外框（像素風的圓角）"""
        self.hline(x + 1, y, w - 2, c); self.hline(x + 1, y + h - 1, w - 2, c)
        self.vline(x, y + 1, h - 2, c); self.vline(x + w - 1, y + 1, h - 2, c)

    def box(self, x, y, w, h, c, edge=None):
        self.px(x, y, w, h, c)
        if edge: self.rect(x, y, w, h, edge)

    def bevel(self, x, y, w, h, fill, light, dark, edge=OUTLINE):
        """凸起的方塊：外框、上左亮邊、下右暗邊"""
        self.px(x + 1, y + 1, w - 2, h - 2, fill)
        self.hline(x + 1, y + 1, w - 2, light); self.vline(x + 1, y + 1, h - 3, light)
        self.hline(x + 1, y + h - 2, w - 2, dark); self.vline(x + w - 2, y + 2, h - 3, dark)
        self.rrect(x, y, w, h, edge)

    def inset(self, x, y, w, h, fill, dark, light):
        """凹進去的格子：上左暗、下右亮"""
        self.px(x, y, w, h, fill)
        self.hline(x, y, w, dark); self.vline(x, y, h, dark)
        self.hline(x + 1, y + h - 1, w - 1, light); self.vline(x + w - 1, y + 1, h - 1, light)

    def dashed(self, x, y, w, h, c, step=3):
        for i in range(0, w, step): self.px(x + i, y, 2, 1, c); self.px(x + i, y + h - 1, 2, 1, c)
        for j in range(0, h, step): self.px(x, y + j, 1, 2, c); self.px(x + w - 1, y + j, 1, 2, c)

    def art(self, x, y, rows, pal, s=1):
        """字串畫：每個字元查 pal 的顏色，查不到（例如 '.'）就是透明"""
        for j, r in enumerate(rows):
            for i, ch in enumerate(r):
                c = pal.get(ch)
                if c: self.px(x + i * s, y + j * s, s, s, c)

    def paste(self, other, x, y):
        for j in range(other.h):
            yy = y + j
            if not 0 <= yy < self.h: continue
            a0, a1 = max(0, x), min(self.w, x + other.w)
            if a1 <= a0: continue
            src = (j * other.w + (a0 - x)) * 3
            dst = (yy * self.w + a0) * 3
            self.buf[dst:dst + (a1 - a0) * 3] = other.buf[src:src + (a1 - a0) * 3]

    # ── 字 ──
    def text(self, x, y, s, c, scale=1, shadow=None):
        """(x, y) 是這一行的左上角（行高 LINE）；回傳寬度"""
        if shadow: self._text(x + scale, y + scale, s, shadow, scale)
        return self._text(x, y, s, c, scale)

    def _text(self, x, y, s, c, scale):
        cx = x
        for ch in s:
            g = GLYPHS.get(ch)
            if g is None:                                       # 字表沒有：畫個空心框，並記下來
                missing.add(ch)
                self.rect(cx + scale, y + 2 * scale, 6 * scale, 9 * scale, c); cx += 8 * scale; continue
            adv, x0, y0, w, rows = g
            for j, bits in enumerate(rows):
                if not bits: continue
                i = 0
                while i < w:                                    # 一段一段連續的點一次畫
                    if bits >> (w - 1 - i) & 1:
                        k = i
                        while k < w and bits >> (w - 1 - k) & 1: k += 1
                        self.px(cx + (x0 + i) * scale, y + (y0 + j) * scale, (k - i) * scale, scale, c)
                        i = k
                    else:
                        i += 1
            cx += adv * scale
        return cx - x

    def ctext(self, cx, y, s, c, scale=1, shadow=None):
        return self.text(cx - text_width(s, scale) // 2, y, s, c, scale, shadow)

    def lines(self, x, y, rows, c, step=16):
        """一行一行往下畫（rows 是 wrap() 的結果）"""
        for i, r in enumerate(rows): self.text(x, y + i * step, r, c)

    def rtext(self, x, y, s, c):
        """順時針轉 90° 的字（像書背，由上往下讀）：佔寬 LINE、高 text_width(s)，(x, y) 是左上角"""
        w = text_width(s)
        if w <= 0: return
        tmp = Surface(w, LINE, '#000000')
        tmp._text(0, 0, s, '#ffffff', 1)
        on, b = rgb('#ffffff'), tmp.buf
        for v in range(LINE):
            for u in range(w):
                i = (v * w + u) * 3
                if b[i:i + 3] == on: self.px(x + LINE - 1 - v, y + u, 1, 1, c)

    # ── 輸出 ──
    def ppm(self):
        return b'P6\n%d %d\n255\n' % (self.w, self.h) + bytes(self.buf)

    def rgba(self, key):
        """每像素 4 bytes 的 RGBA（預乘 alpha，透明的地方是 0,0,0,0；Mac 的原生透明視窗 P.Sprite 用）"""
        k, b = rgb(key), self.buf
        return b''.join(b'\x00\x00\x00\x00' if b[i:i + 3] == k else bytes(b[i:i + 3]) + b'\xff' for i in range(0, len(b), 3))

    def show(self, master, img, n, key=None):
        """整數倍 n 放大後整塊蓋進 img（PhotoImage）；最近鄰放大，不會混色。
        key：透明色（透明視窗用；Mac 要把它換成真的透明，見 platform_mac.photo_from_ppm）"""
        if key: small = P.photo_from_ppm(tk, master, self.ppm(), key)
        else: small = tk.PhotoImage(master=master, data=self.ppm(), format='PPM')
        master.tk.call(img, 'copy', small, '-zoom', n, n, '-compositingrule', 'set')


def clawd(sf, x, y, eyes='open', legs=2, s=1, blush=False, arms=(0, 0), outline=True):
    """照 clawd_pet.draw_clawd 畫一隻 Clawd（含外框，沒有嘴巴）。(x, y) = 身體左上角；s = 每格幾個邏輯像素"""
    g = {}
    def p(a, b, w, h, c):
        for i in range(w):
            for j in range(h): g[(a + i, b + j)] = c
    bot = 7
    for lx in (3, 6, 9, 12): p(lx, bot + 1, 1, legs, LEG)
    p(2, 0, 12, 1, HI); p(1, 1, 14, bot - 1, BODY); p(14, 1, 1, bot - 1, SIDE); p(2, bot, 12, 1, SH)
    al, ar = arms
    p(-1, 3 + al, 2, 1, BODY); p(-1, 4 + al, 2, 1, SH); p(15, 3 + ar, 2, 1, BODY); p(15, 4 + ar, 2, 1, SH)
    if eyes == 'open': p(4, 2, 1, 2, EYE); p(11, 2, 1, 2, EYE)
    elif eyes == 'wide': p(3, 2, 2, 2, EYE); p(11, 2, 2, 2, EYE)
    elif eyes == 'closed': p(3, 3, 2, 1, EYE); p(11, 3, 2, 1, EYE)
    elif eyes == 'happy':
        for cx in (4, 11): p(cx - 1, 3, 1, 1, EYE); p(cx, 2, 1, 1, EYE); p(cx + 1, 3, 1, 1, EYE)
    if blush: p(2, 5, 2, 1, BLUSH); p(12, 5, 2, 1, BLUSH)
    if outline:
        for (a, b) in list(g):
            for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if (a + da, b + db) not in g: sf.px(x + (a + da) * s, y + (b + db) * s, s, s, OUTLINE)
    for (a, b), c in g.items(): sf.px(x + a * s, y + b * s, s, s, c)


# ── 共用的小圖示（自己畫的） ──
ICON_RAINBOW = ['..rrrrr..', '.roooooor', 'royyyyyor', 'roygggyor', 'roygbgyor', 'roy...yor']
PAL_RAINBOW = {'r': '#ff5a5a', 'o': '#ffa03c', 'y': '#ffe066', 'g': '#6ccf5a', 'b': '#5ab4ff'}
ICON_ROCKET = ['...k...', '..kwk..', '..wbw..', '..www..', '.owwwo.', 'oo.r.oo', '...y...']
PAL_ROCKET = {'k': OUTLINE, 'w': '#f4efe0', 'b': QC, 'o': BODY, 'r': '#ff5a3c', 'y': BANG}
SPARK = ['.y.', 'yyy', '.y.']


def ui_scale(dpi):
    """像素 UI 的整數倍率：100%、125% → 2，150% → 3，200% → 4（小屋和選單共用）"""
    return max(1, int(2 * dpi / 96 + 0.25))


# ───────────────────────── 像素右鍵選單 ─────────────────────────
# 主選單和子選單畫在同一個無邊框、置頂的視窗裡，沒用到的地方填透明色（點擊會穿透到後面）。
# 關閉的三層保險：視窗失去焦點、Clawd 本體被按（App 自己呼叫 close）、每 50ms 輪詢滑鼠按鍵
# （選單打開後「新按下」且游標不在選單上就關）。不用 grab_set_global／低階滑鼠 hook：
# 前者一出例外就可能鎖住整個桌面的輸入，後者在 Python 裡又重又危險。

# Win32／Mac 的呼叫都在平台層（pet_platform → platform_win.py／platform_mac.py）

MENU_KEY = '#ff00fe'                     # 透明色（和主程式的 KEY 一樣）
M_IH, M_SEP, M_PAD, M_SHADOW = 18, 7, 3, 3
M_BG, M_EDGE, M_HOV = '#3a2418', SOIL, '#6a4630'
M_TEXT, M_GOLD, M_SHADE = '#f3dcc0', '#ffd84a', '#120a06'
MENU_ICONS = {
    'house': ['...k...', '..kbk..', '.kbbbk.', 'kbbbbbk', '.kwwwk.', '.kwkwk.', '.kkkkk.'],
    'size': ['k......', 'kk.....', 'kbk....', 'kbbk...', 'kbbbk..', 'kbbbbk.', 'kkkkkkk'],
    'bye': ['.b.b.b.', '.b.b.b.', 'bbbbbb.', 'bbbbbbb', '.bbbbbb', '..bbbb.', '..bbb..'],
    'moon': ['..yyy..', '.yy....', 'yy.....', 'yy.....', 'yy.....', '.yy....', '..yyy..'],     # 勿擾
    'sun': ['y..y..y', '.......', '..yyy..', 'y.yyy.y', '..yyy..', '.......', 'y..y..y'],      # 叫醒我
}
MENU_ICON_PAL = {'k': '#120a06', 'b': BODY, 'w': '#fdf3e3', 'y': '#ffe58a'}
MENU_ARROW = ['k...', 'kk..', 'kkk.', 'kk..', 'k...']
SUB_CLOSE_MS = 280                       # 游標離開「大小」後，子選單等這麼久才收（斜著移過去不會誤關）
MAC_POLL_MS = 16                         # Mac：每幾毫秒看一次游標、滑鼠鍵、方向鍵（原生視窗收不到 Tk 事件）
# Mac：方向鍵／Enter／Esc 的 Windows 虛擬鍵碼（平台層會翻成 Mac 的按鍵碼）→ 要呼叫的方法名稱
MAC_KEYS = ((0x1B, '_esc'), (0x26, '_up'), (0x28, '_down'), (0x25, '_left'), (0x27, '_right'), (0x0D, '_enter'))
_mac_sprite = []                         # Mac：選單用的原生視窗只開一個，關掉時藏起來、下次重用（不反覆建立／釋放 NSPanel）


class _Ev:
    """假的 Tk 事件：只帶相對選單視窗左上角的座標（Mac 輪詢時用，和 Tk 事件的 e.x／e.y 一樣）"""
    def __init__(self, x, y): self.x, self.y = x, y
MENU_TIMEOUT = 30.0                      # 這麼久沒動作就自動關


def menu_layout(main_wh, sub_wh, sub_row, cursor, work, gap=1):
    """選單位置（全部是實體像素）。main_wh／sub_wh：主／子選單的寬高（含陰影）；sub_row：子選單要對齊的那一列
    距主選單頂端多遠；cursor：游標；work：游標所在螢幕的工作區 (l, t, r, b)。
    右邊放不下就往左開、下面放不下就往上開，最後夾在工作區裡；子選單右邊放不下就開在主選單左邊。
    回傳 (mx, my, sx, sy)"""
    (mw, mh), (sw, sh), (cx, cy), (l, t, r, b) = main_wh, sub_wh, cursor, work
    mx = cx + 1 if cx + 1 + mw <= r else cx - mw - 1
    my = cy + 1 if cy + 1 + mh <= b else cy - mh - 1
    mx = max(l, min(mx, r - mw)); my = max(t, min(my, b - mh))
    sx = mx + mw + gap if mx + mw + gap + sw <= r else mx - sw - gap
    sx = max(l, min(sx, r - sw))
    sy = max(t, min(my + sub_row, b - sh))
    return mx, my, sx, sy


def monitor_at(x, y):
    """(工作區 (l, t, r, b), DPI)：游標所在的螢幕"""
    return P.monitor_at(x, y)


class PixelMenu:
    """像素右鍵選單。items：
         ('item', 文字, 圖示名或 None, 回呼[, 打勾])
         ('sub', 文字, 圖示名, [子項目…])      子項目也是 'item'；可以有好幾個子選單（一次只開一個）
         ('sep',)
    選項在放開滑鼠鍵（或 Enter）時才觸發：先關選單，再用 after_idle 執行回呼。"""

    def __init__(self, master, items, x, y, on_close=None, close_if=None, work=None, dpi=None):
        self.master, self.items = master, items
        self.on_close, self.close_if = on_close, close_if
        self.closed = False
        self.sub_open = False
        self.hover = None            # ('m', i) 或 ('s', j)
        self.level = 0               # 鍵盤目前在主選單(0)或子選單(1)
        self.sub_job = None
        self.t_last = time.perf_counter()
        if work is None or dpi is None:
            work2, dpi2 = monitor_at(x, y)
            work, dpi = work or work2, dpi or dpi2
        n = self.n = ui_scale(dpi)
        # 尺寸（邏輯像素）
        self.mw, self.mh, self.mrows = self._measure(items)
        # 每個子選單各自算位置（相對主選單）；視窗涵蓋主選單和所有子選單的範圍（沒畫的地方是透明的，點擊會穿透）
        mx = my = None; rel = {}
        for i, it in enumerate(items):
            if it[0] != 'sub': continue
            sw, sh, srows = self._measure(it[3])
            srow = self.mrows[i][0] - M_PAD
            mx, my, sx, sy = menu_layout((self.mw * n, self.mh * n), (sw * n, sh * n), srow * n, (x, y), work)
            # 子選單相對主選單的位置要是 n 的整數倍，才能畫在同一張邏輯畫布上
            rel[i] = (it[3], sw, sh, srows, round((sx - mx) / n), round((sy - my) / n))
        if mx is None: mx, my, _, _ = menu_layout((self.mw * n, self.mh * n), (0, 0), 0, (x, y), work)
        ox = min([0] + [r[4] for r in rel.values()]); oy = min([0] + [r[5] for r in rel.values()])
        self.main_at = (-ox, -oy)
        self.subs = {i: (its, sw, sh, srows, (dx - ox, dy - oy)) for i, (its, sw, sh, srows, dx, dy) in rel.items()}
        self.W = max([self.main_at[0] + self.mw] + [v[4][0] + v[1] for v in self.subs.values()])
        self.H = max([self.main_at[1] + self.mh] + [v[4][1] + v[2] for v in self.subs.values()])
        self.origin = (mx + ox * n, my + oy * n)          # 視窗左上角（實體像素）
        self.sub_idx = None
        self._use_sub(next(iter(self.subs), None))

        w = self.win = tk.Toplevel(master, bg=MENU_KEY)
        w.withdraw()
        self.sprite = None
        if P.NATIVE_SPRITE:
            # Mac：Tk 9 的透明視窗會把透明處畫成黑底，所以和 Clawd 本體一樣畫在原生透明視窗（P.Sprite）。
            # Tk 視窗一直藏著，只拿來排 after；滑鼠和方向鍵改成輪詢（_mac_poll），其他邏輯和 Windows 版完全一樣
            if not _mac_sprite: _mac_sprite.append(P.Sprite(level=101))   # 選單層級，永遠在 Clawd 上面
            sp = self.sprite = _mac_sprite[0]
            self.hwnd = sp.handle
            sp.resize(self.W * n, self.H * n); sp.move(*self.origin)
            self.render(); sp.set_clickthrough(True); sp.show()
            self.prev_btn = self._buttons()          # 打開時已經按著的鍵（叫出選單的那下右鍵）不算
            self.m_btn = self.prev_btn; self.m_cur = None
            self.m_keys = {vk: P.key_down(vk) for vk, _ in MAC_KEYS}
            # 方向鍵／Enter／Esc：選單開著時註冊成全域熱鍵（不用權限；關選單就放掉），沒註冊成的鍵才輪詢
            self.m_hk = P.ComboHotkeys([vk for vk, _ in MAC_KEYS], plain=True)
            self.poll_job = w.after(50, self._poll)
            self.mac_job = w.after(MAC_POLL_MS, self._mac_poll)
            return
        w.overrideredirect(True)
        w.attributes('-topmost', True)
        self.img = tk.PhotoImage(master=w, width=self.W * n, height=self.H * n)   # 要一直留著參考
        self.cv = tk.Canvas(w, width=self.W * n, height=self.H * n, highlightthickness=0, bd=0, bg=MENU_KEY)
        P.make_transparent(w, self.cv, MENU_KEY)
        self.cv.create_image(0, 0, image=self.img, anchor='nw'); self.cv.pack()
        w.geometry(f'{self.W * n}x{self.H * n}+{self.origin[0]}+{self.origin[1]}')
        self.cv.bind('<Motion>', self._motion)
        self.cv.bind('<ButtonRelease-1>', self._release)
        for b in P.MENU_BUTTONS: self.cv.bind(f'<ButtonRelease-{b}>', self._release)
        for k, fn in (('<Escape>', self._esc), ('<Up>', lambda e: self._move(-1)), ('<Down>', lambda e: self._move(1)),
                      ('<Left>', self._left), ('<Right>', self._right), ('<Return>', self._enter), ('<KP_Enter>', self._enter)):
            w.bind(k, fn)
        w.bind('<FocusOut>', self._focus_out)
        self.render()
        w.deiconify(); w.lift(); w.update_idletasks()
        try:
            self.hwnd = P.frame_handle(w)
            P.tool_window(self.hwnd)                       # 不上工作列
            P.focus_window(self.hwnd)
        except Exception:
            self.hwnd = None
        w.focus_force()
        self.prev_btn = self._buttons()              # 打開時已經按著的鍵（叫出選單的那下右鍵）不算
        self.poll_job = w.after(50, self._poll)

    def _use_sub(self, i):
        """切換「目前的子選單」（第 i 項；None＝沒有子選單）。換之前先收起原本開著的"""
        if i == self.sub_idx and hasattr(self, 'subitems'): return
        self.sub_open = False
        self.sub_idx = i
        self.subitems, self.sw, self.sh, self.srows, self.sub_at = self.subs[i] if i is not None else ([], 0, 0, [], (0, 0))

    # ── 尺寸／感應區 ──
    @staticmethod
    def _measure(items):
        arrow = any(it[0] == 'sub' for it in items)
        tw = max([text_width(it[1]) for it in items if it[0] != 'sep'] + [12])
        w = max(48, tw + 16 + (16 if arrow else 8)) + 2 * M_PAD
        rows, y = [], M_PAD
        for it in items:
            h = M_SEP if it[0] == 'sep' else M_IH
            rows.append((y, h)); y += h
        return w + M_SHADOW, y + M_PAD + M_SHADOW, rows

    def rects(self):
        """[(level, index, x, y, w, h)]：可以點的每一列（邏輯座標）"""
        out = []
        ax, ay = self.main_at
        for i, (y, h) in enumerate(self.mrows):
            if self.items[i][0] != 'sep': out.append((0, i, ax + M_PAD, ay + y, self.mw - M_SHADOW - 2 * M_PAD, h))
        if self.sub_open:
            bx, by = self.sub_at
            for j, (y, h) in enumerate(self.srows):
                if self.subitems[j][0] != 'sep': out.append((1, j, bx + M_PAD, by + y, self.sw - M_SHADOW - 2 * M_PAD, h))
        return out

    def hit(self, lx, ly):
        for lv, i, x, y, w, h in self.rects():
            if x <= lx < x + w and y <= ly < y + h: return ('m', i) if lv == 0 else ('s', i)
        return None

    def contains_screen(self, px_, py_):
        """實體像素的螢幕座標是不是在看得到的選單上（主選單，和打開時的子選單）"""
        n, (ox, oy) = self.n, self.origin
        lx, ly = (px_ - ox) / n, (py_ - oy) / n
        boxes = [(*self.main_at, self.mw, self.mh)]
        if self.sub_open: boxes.append((*self.sub_at, self.sw, self.sh))
        return any(x <= lx < x + w and y <= ly < y + h for x, y, w, h in boxes)

    # ── 畫 ──
    def _frame(self, sf, x, y, w, h):
        w, h = w - M_SHADOW, h - M_SHADOW
        sf.px(x + M_SHADOW, y + M_SHADOW, w, h, M_SHADE)          # 實心陰影（不能半透明）
        sf.box(x, y, w, h, M_BG); sf.rrect(x - 0, y - 0, w, h, OUTLINE)
        sf.rect(x + 1, y + 1, w - 2, h - 2, M_EDGE)

    def _rows(self, sf, items, rows, ox, oy, width, level):
        iw = width - M_SHADOW - 2 * M_PAD
        for i, (it, (y, h)) in enumerate(zip(items, rows)):
            x0, y0 = ox + M_PAD, oy + y
            if it[0] == 'sep':
                for k in range(0, iw - 6, 4): sf.px(x0 + 3 + k, y0 + 3, 2, 1, '#704a32')
                continue
            hov = self.hover == (('m', i) if level == 0 else ('s', i)) or (level == 0 and it[0] == 'sub' and self.sub_open and i == self.sub_idx)
            if hov:
                sf.box(x0, y0, iw, h, M_HOV); sf.rrect(x0, y0, iw, h, M_GOLD)
                sf.px(x0 + 2, y0 + 2, 1, 1, M_GOLD); sf.px(x0 + iw - 3, y0 + 2, 1, 1, M_GOLD)
            tc = M_GOLD if hov else M_TEXT
            icon = it[2] if len(it) > 2 else None
            if icon in MENU_ICONS: sf.art(x0 + 4, y0 + 5, MENU_ICONS[icon], MENU_ICON_PAL)
            if it[0] == 'item' and len(it) > 4 and it[4]:          # 目前選中的：綠色小燈
                sf.px(x0 + 4, y0 + 6, 6, 6, OUTLINE); sf.px(x0 + 5, y0 + 7, 4, 4, KEYON)
            sf.text(x0 + 16, y0 + 2, it[1], tc)
            if it[0] == 'sub': sf.art(x0 + iw - 8, y0 + 6, MENU_ARROW, {'k': tc})

    def render(self):
        if self.closed: return
        sf = Surface(self.W, self.H, MENU_KEY)
        ax, ay = self.main_at
        self._frame(sf, ax, ay, self.mw, self.mh)
        self._rows(sf, self.items, self.mrows, ax, ay, self.mw, 0)
        if self.sub_open:
            bx, by = self.sub_at
            self._frame(sf, bx, by, self.sw, self.sh)
            self._rows(sf, self.subitems, self.srows, bx, by, self.sw, 1)
        if self.sprite: self.sprite.set_image(self.W, self.H, sf.rgba(MENU_KEY)); return
        sf.show(self.win, self.img, self.n, MENU_KEY)

    # ── 子選單 ──
    def _cancel_sub_close(self):
        if self.sub_job:
            try: self.win.after_cancel(self.sub_job)
            except Exception: pass
        self.sub_job = None

    def open_sub(self):
        self._cancel_sub_close()
        if not self.sub_open and self.subitems: self.sub_open = True; self.render()

    def close_sub(self):
        self._cancel_sub_close()
        if self.sub_open:
            self.sub_open = False; self.level = 0
            if self.hover and self.hover[0] == 's': self.hover = None
            self.render()

    # ── 滑鼠 ──
    def _motion(self, e):
        self.t_last = time.perf_counter()
        h = self.hit(e.x // self.n, e.y // self.n)
        if h == self.hover: return
        self.hover = h
        if h and h[0] == 'm' and h[1] in self.subs and h[1] != self.sub_idx:   # 指到另一個子選單：馬上換過去
            self._cancel_sub_close(); self._use_sub(h[1])
        if h == ('m', self.sub_idx): self.level = 0; self.open_sub()
        elif h and h[0] == 's': self.level = 1; self._cancel_sub_close()
        elif self.sub_open and not self.sub_job:                     # 離開「大小」：等一下才收
            self.sub_job = self.win.after(SUB_CLOSE_MS, self.close_sub)
        if h and h[0] == 'm': self.level = 0
        self.render()

    def _release(self, e):
        h = self.hit(e.x // self.n, e.y // self.n)
        if h: self.activate(h)

    def activate(self, h):
        """按下某一項（放開滑鼠鍵／Enter；--selftest 也直接呼叫）"""
        lv, i = h
        it = self.items[i] if lv == 'm' else self.subitems[i]
        if it[0] == 'sub':
            self._use_sub(i)
            self.hover = ('m', i); self.open_sub(); self.level = 1
            self.hover = ('s', next((j for j, s in enumerate(self.subitems) if len(s) > 4 and s[4]), 0)); self.render()
            return
        if it[0] != 'item': return
        cb = it[3]
        self.close()
        if cb: self.master.after_idle(cb)                # 先關選單、再做事（「說掰掰」也是這樣才不會關到一半）

    # ── 鍵盤 ──
    def _selectable(self, level):
        items = self.items if level == 0 else self.subitems
        return [i for i, it in enumerate(items) if it[0] != 'sep']

    def _move(self, d):
        self.t_last = time.perf_counter()
        sel = self._selectable(self.level)
        tag = 'm' if self.level == 0 else 's'
        cur = self.hover[1] if self.hover and self.hover[0] == tag else None
        k = sel.index(cur) if cur in sel else (-1 if d > 0 else 0)
        self.hover = (tag, sel[(k + d) % len(sel)])
        if self.level == 0 and self.sub_open and self.hover != ('m', self.sub_idx): self.close_sub()
        self.render()

    def _up(self, e=None): self._move(-1)

    def _down(self, e=None): self._move(1)

    def _right(self, e=None):
        if self.level == 0 and self.hover and self.hover[0] == 'm' and self.hover[1] in self.subs: self.activate(self.hover)

    def _left(self, e=None):
        if self.level == 1: self.close_sub(); self.hover = ('m', self.sub_idx); self.render()

    def _enter(self, e=None):
        if self.hover: self.activate(self.hover)

    def _esc(self, e=None):
        if self.level == 1 and self.sub_open: self._left()
        else: self.close()

    # ── 關閉 ──
    @staticmethod
    def _buttons():
        """左／右／中鍵現在有沒有按著（不分是哪個視窗收到）"""
        return P.buttons_down()

    @staticmethod
    def _cursor():
        return P.cursor()

    def _poll(self):
        if self.closed: return
        try:
            down = self._buttons()
            if down and not self.prev_btn and not self.contains_screen(*self._cursor()):
                self.close(); return                      # 在選單外面按下去
            self.prev_btn = down
            if time.perf_counter() - self.t_last > MENU_TIMEOUT or (self.close_if and self.close_if()):
                self.close(); return
        except Exception:
            self.close(); raise
        self.poll_job = self.win.after(50, self._poll)

    def _mac_poll(self):
        """Mac：代替 Tk 的 <Motion>、<ButtonRelease>、按鍵事件。游標在選單上才接收點擊，其他地方點擊穿透"""
        if self.closed: return
        try:
            cx, cy = self._cursor()
            n, (ox, oy) = self.n, self.origin
            lx, ly = cx - ox, cy - oy                      # 和 Tk 事件的 e.x／e.y 一樣：相對視窗左上角
            inside = self.contains_screen(cx, cy)
            self.sprite.set_clickthrough(not inside)
            in_win = 0 <= lx < self.W * n and 0 <= ly < self.H * n
            if in_win and (cx, cy) != self.m_cur: self._motion(_Ev(lx, ly))
            self.m_cur = (cx, cy)
            down = self._buttons()
            if self.m_btn and not down and inside: self._release(_Ev(lx, ly))   # 在選項上放開（左鍵或右鍵）
            self.m_btn = down
            for vk, name in MAC_KEYS:
                if self.closed: return
                hit = self.m_hk.take(vk)
                if hit is None:                            # 沒註冊成：輪詢（要「輸入監控」權限才讀得到）
                    k = P.key_down(vk); hit = k and not self.m_keys.get(vk); self.m_keys[vk] = k
                if hit: self.t_last = time.perf_counter(); getattr(self, name)()
        except Exception:
            self.close(); raise
        if not self.closed: self.mac_job = self.win.after(MAC_POLL_MS, self._mac_poll)

    def _focus_out(self, e):
        # 焦點在視窗內部的元件間移動也會觸發，等一下再確認前景真的不是選單
        if not self.closed: self.master.after(60, self._check_focus)     # 排在主視窗：選單先關掉也不會出錯

    def _check_focus(self):
        if self.closed or not self.hwnd: return
        if not P.is_foreground(self.hwnd): self.close()

    def close(self):
        if self.closed: return
        self.closed = True
        self._cancel_sub_close()
        try: self.win.after_cancel(self.poll_job)
        except Exception: pass
        if self.sprite:
            try: self.win.after_cancel(self.mac_job)
            except Exception: pass
            try: self.m_hk.stop()                          # 方向鍵／Enter／Esc 還給前景程式
            except Exception: pass
            try: self.sprite.set_clickthrough(True); self.sprite.hide()
            except Exception: pass
        try: self.win.destroy()
        except Exception: pass
        if self.on_close:
            try: self.on_close(self)
            except Exception: pass
