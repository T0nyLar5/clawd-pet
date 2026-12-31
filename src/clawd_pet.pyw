# -*- coding: utf-8 -*-
"""
Clawd 桌寵 ／ 滑鼠小跟班
- 桌寵模式：住在工作列上，會散步、坐著、睡覺；可以拖起來丟、點它、摸它
- 跟隨模式：跟在滑鼠旁邊，依照你在做什麼換表情（移動、點擊、拖曳、甩滑鼠、發呆）
- Claude Code 連動：裝了 claude-plugin 之後，Claude 在寫程式／找東西／等你回答時 Clawd 會跟著反應（見 docs/15）
右鍵點 Clawd 開選單、打開 Clawd 小屋（桌寵模式）；F9 切換模式（Ctrl+Alt+C 也可以）；Ctrl+Alt+Q 結束
只用 Python 內建的 tkinter + ctypes，不用另外安裝任何東西。
"""
import json, math, os, random, sys, threading, time, traceback
from itertools import chain
import tkinter as tk
import _tkinter

# 打包成 exe 時，__file__ 會指到 exe 裡的內部資料夾；設定和記錄要放在 Clawd.exe 旁邊
HERE = os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__))
CFG_PATH = os.path.join(HERE, 'settings.json')
LOG_PATH = os.path.join(HERE, 'error.log')

# Windows／Mac 的差別都在平台層（platform_win.py／platform_mac.py），主程式只呼叫這些函式
import pet_platform as P
from pet_platform import (cursor, key_down, last_input_tick, work_area, monitor_areas, fullscreen_app,
                          parse_fkey, HotkeyThread, win_rect, window_ok, window_platforms)
# 介面文字都在 lang\<語言>.json，用 t('鍵名') 取（見 i18n.py、docs/17-多語言.md）
import i18n
from i18n import t

ON_ERROR = []              # 寫進 error.log 的是例外（有 Traceback）時要叫的函式；App 用它讓 Clawd 跌一跤（可能在別的執行緒叫）

def log(msg):
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as fh: fh.write(time.strftime('[%Y-%m-%d %H:%M:%S] ') + msg + '\n')
    except Exception: pass
    if 'Traceback' in msg:
        for fn in ON_ERROR:
            try: fn()
            except Exception: pass

# 設定的預設值（「全部恢復預設」也照這個；hinted／setup_asked／lang／toggle_key 不算使用者的設定，恢復時保留）
DEFAULTS = {'mode': 'pet', 'size': 1, 'hinted': False, 'toggle_key': 'F9', 'perch': True, 'perch_flee': True, 'zerog': True,
            'rainbow': True, 'roam': True, 'fullscreen_hide': True, 'lang': i18n.AUTO, 'fps': 60, 'idle_fps': 30,
            'battery_saver': True, 'setup_asked': False}
RESET_KEEP = ('hinted', 'setup_asked', 'lang', 'toggle_key')

def load_cfg():
    cfg = dict(DEFAULTS)
    try:
        with open(CFG_PATH, encoding='utf-8') as fh: cfg.update(json.load(fh))
    except Exception: pass
    cfg.pop('typing', None)            # 舊版的「陪你打字」已移除，順手清掉舊設定檔裡的這個鍵
    if cfg.get('fps') == 75: cfg['fps'] = 60   # 移動 FPS 舊預設 75 不在新檔位（30／60／90／120）上，改成新預設 60
    return cfg

def save_cfg(cfg):
    try:
        with open(CFG_PATH, 'w', encoding='utf-8') as fh: json.dump(cfg, fh, ensure_ascii=False, indent=2)
    except Exception: pass

# ───────────────────────── 像素畫 ─────────────────────────
GW, GH = 34, 28            # 小畫布（格子）大小
PPM_HEAD = b'P6 %d %d 255 ' % (GW, GH)   # render() 把每格畫面寫成這個大小的二進位 PPM（每像素 3 bytes RGB）
X0 = 9                     # Clawd 身體左上角的 x
FEETX = X0 + 8             # 腳底中心點
KEY = '#ff00fe'            # 透明色（視窗裡這個顏色會變成透明）
OUTLINE = '#1a0f0c'
BODY, HI, SH, SIDE, LEG = '#de7a54', '#f6a47c', '#b55b3c', '#c86a48', '#9c4a2f'

def rainbow_map(now):
    """彩虹 RGB 模式：身體各色只換色相（保留原本的明暗），色相隨時間快速轉"""
    import colorsys
    hue = (now * 1.8) % 1.0
    out = {}
    for c in (BODY, HI, SH, SIDE, LEG):
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
        _, l, sat = colorsys.rgb_to_hls(r, g, b)
        r, g, b = colorsys.hls_to_rgb(hue, l, min(1.0, sat + 0.15))
        out[c] = '#%02x%02x%02x' % (round(r * 255), round(g * 255), round(b * 255))
    return out
EYE, BLUSH = '#1c100c', '#ff8fa0'
ANGER = '#ff4a3c'
KB, KBHI, KEYC, KEYON = '#4d4a57', '#7d7989', '#bdb7c9', '#8dffd9'
ZC, HEART, BANG, QC, STAR, SWEAT, SPEED = '#e4eaff', '#ff6f91', '#ffd84a', '#9fd8ff', '#ffe066', '#8fd3ff', '#e8eef5'
HOLE, SOIL, DUST = '#2b1a12', '#8a5a3c', '#eadfce'   # 鑽地：地洞、土粒、拍掉的灰塵
LENS_RIM, LENS_GLASS, LENS_HANDLE = '#ffd84a', '#cfeeff', '#7a4a22'   # 放大鏡：金框、淡藍鏡片、木柄
CLOUD = '#ffffff'                                    # 夢泡泡的底色
PIP = '#e8eef5'                                      # 子代理太多時，塔頂「．．．」的小點

# 爬出來時偶爾帶出來的小東西（左手舉著）：每格一個字元對應下面的顏色，'.' 是空的
ITEM_COL = {'g': '#9a9aa8', 'h': '#d0d0dc', 'd': '#6f6f7e',            # 石頭灰
            'w': '#f4efe0', 's': '#cfc4a8',                            # 骨頭白／陰影
            'o': '#ff9a3c', 'r': '#e0701e', 'l': '#6ccf5a',            # 蘿蔔橘／深橘／葉綠
            'c': '#7be8ff', 'i': '#eaffff', 'b': '#3fb0d8',            # 寶石青／亮點／暗面
            'G': '#ffd84a', 'L': '#fff2a8', 'D': '#c99a1c', 'W': '#fffaf0'}   # 金幣：正面／左上亮邊／右下暗邊／刻痕的亮面
ITEMS = {
    'rock':   ['.hgg.', 'hgggg', 'gggdd', '.ddd.'],
    'bone':   ['ww...ww', '.wwwww.', 'ww.s.ww'],
    'carrot': ['l.l.l', '.lll.', 'ooooo', '.orro', '.oro.', '..o..'],
    'gem':    ['.iccc.', 'iccccb', '.cccb.', '..cb..'],
    # 左上亮、右下暗，中間一亮一暗是刻痕。不要整圈深框＋深色直條，會像一顆眼睛
    'coin':   ['...LLLL...', '.LLLGGLLD.', '.LGGGGGGD.', 'LLGGWDGGDD', 'LGGGWDGGGD',
               'LGGGWDGGGD', 'LLGGWDGGDD', '.LGGGGGGD.', '.DDDGGDDD.', '...DDDD...'],
}
ITEM_KINDS = list(ITEMS) + ['worm']                # 蚯蚓是會扭的，另外畫
BIG_ITEMS = ('coin',)                              # 太大一隻手拿不動：雙手舉在頭上（show_pose 的 lift）


# 夢泡泡是白底：骨頭原本的米白色會看不見，換深一點的
DREAM_COL = dict(ITEM_COL, w='#d2b67e', s='#a98a52')
DREAM_ITEMS = {'coin': ['.LLLL.', 'LGGGGD', 'LGWDGD', 'LGWDGD', 'LGGGGD', '.DDDD.']}   # 泡泡裡空間小，金幣用小一號的


def draw_item(gr, kind, x, y, now, dx=0, dy=0, dream=False):
    """在 (x, y)（小東西的底部中央）畫 kind。dx、dy 是被丟出去時的偏移；dream：畫在夢泡泡裡"""
    x, y = x + dx, y + dy
    if kind == 'worm':                             # 一隻粉紅蚯蚓，6 節輪流上下扭
        for i in range(6):
            gr.px(x - 3 + i, y - 2 + round(math.sin(now * 12 + i * 1.1)), 1, 1, '#e88fa0' if i % 2 else '#c4607a')
        return
    rows, cols = ITEMS.get(kind), DREAM_COL if dream else ITEM_COL
    if not rows: return
    if dream: rows = DREAM_ITEMS.get(kind, rows)
    h, w = len(rows), len(rows[0])
    for j, r in enumerate(rows):
        for i, ch in enumerate(r):
            if ch != '.': gr.px(x - w // 2 + i, y - h + 1 + j, 1, 1, cols[ch])
    if kind == 'gem' and int(now * 6) % 2 == 0:    # 寶石偶爾閃一下
        gr.px(x + 4, y - h - 1, 1, 1, '#ffffff'); gr.px(x - 5, y - h + 2, 1, 1, '#ffffff')


Z4 = ['####', '..#.', '.#..', '####']
Z5 = ['#####', '...#.', '..#..', '.#...', '#####']
HEART_G = ['.#.#.', '#####', '.###.', '..#..']
Q_G = ['###', '..#', '.##', '...', '.#.']
ANGER_G = ['##.##', '#...#', '.....', '#...#', '##.##']     # 💢：四個彎角
ANGER_S = ['#.#', '...', '#.#']                              # 小一號（一脹一縮地跳）
OOPS_G = ['.#', '##', '##']                                  # 大一點的汗滴（Claude Code 的工具出錯時冒一滴）
MOON_G = ['.##', '##.', '#..', '##.', '.##']                 # 勿擾的彎月（開口朝右），在頭的左上方
MOON = '#ffe58a'

# Claude Code 連動用的畫面數字（時間、隻數等行為相關的數字在 App 上方的 CC_ 常數）
OOPS_DUR = 1.4                                               # 汗滴從冒出來到滑完幾秒

# 頭上的小 Clawd 塔（一隻子代理一隻）：另開一個透明、點擊穿透的視窗畫（App.tower_*），倍率比本體小一號
TOWER_MAX = 2              # 頭上最多疊幾隻（含本體共 3 隻）；更多的在塔頂畫「．．．」
TW, T_BASE = 60, 34        # 塔視窗寬幾格；第 T_BASE 列 = 本體頭頂外框那一列（第一隻小 Clawd 的腳踩在它上面）
TCX = TW // 2              # 塔的中心欄（對齊本體的身體中心）
T_SWAY_K, T_SWAY_C = 190.0, 9.0   # 疊疊樂晃動：彈簧（越大回得越快）、阻尼（越大越快停）
T_SWAY_MAX = (2, 3)        # 每一層最多偏離下面那層幾格（第一層相對本體 2 格，往上每層 3 格），不會晃到散掉
T_GRAV = 110.0             # 小 Clawd 掉下來的重力（格／秒²）
T_WAVE, T_POOF = 1.0, 0.45 # 要走了：先揮手幾秒；跳到地上之後「啵」一聲消失的長度
T_DROP = 14                # 新的小 Clawd 從頭上幾格高的地方掉下來疊上去


def poof_grid(a):
    """小 Clawd 離開時「啵」的一下（a = 0～1）：中間一團煙，四顆小星星往外飛。錨點同 compose（FEETX, 最底列）"""
    gr = Grid()
    cx, cy = FEETX, GH - 5
    if a < 0.4:
        r = 1 + round(a * 3)
        gr.px(cx - r, cy - r + 1, 2 * r + 1, 2 * r - 1, DUST); gr.px(cx - r + 1, cy - r, 2 * r - 1, 2 * r + 1, DUST)
    d = 4 + a * 8
    for k in range(4):
        ang = k * math.pi / 2 + math.pi / 4
        sx, sy = cx + math.cos(ang) * d, cy + math.sin(ang) * d * 0.8
        if a < 0.85: gr.px(sx, sy - 1, 1, 3, STAR); gr.px(sx - 1, sy, 3, 1, STAR)
        else: gr.px(sx, sy, 1, 1, STAR)
    gr.outline()
    return gr


def dots_grid(lit):
    """塔頂的「．．．」：還有更多子代理在跑。三個小點輪流輕輕跳一格（lit = 正在跳的那一個）"""
    gr = Grid()
    for k in range(3):
        gr.px(FEETX - 4 + k * 4, GH - 4 - (1 if k == lit else 0), 1, 1, PIP)
    gr.outline()
    return gr


def sub_pose(e, now, ctx):
    """塔上一隻小 Clawd 這一格的姿勢（沒有嘴巴）。e = 塔裡的一筆，ctx = 本體現在的狀況：
    'held'（被拎著／甩很快 → 抓緊）、'air'（被丟出去、在掉 → 抓緊、睜大眼）、'dizzy'（本體暈了 → 一起暈）、None"""
    seed = e['seed']
    p = {}
    if e.get('jump') is not None:                          # 跳下去：兩手舉高「咻～」
        return {'eyes': 'happy', 'al': -3, 'ar': -3, 'legs': 3}
    if e.get('land') is not None:                          # 落地了，最後揮一下手
        t = now - e['land']
        p = {'eyes': 'happy', 'blush': True, 'ar': -4 + int(t * 8) % 2}
        if t < 0.1: p['squash'] = 1
        return p
    if e.get('leave') is not None:                         # 要走了：開心揮手掰掰
        t = now - e['leave']
        return {'eyes': 'happy', 'blush': True, 'ar': -4 + int(t * 6) % 2, 'al': 0}
    if ctx == 'dizzy': return {'eyes': 'x', 'al': 1, 'ar': 1}
    if ctx in ('held', 'air'):                             # 抓緊下面那隻的頭，不要掉下去
        return {'eyes': 'wide' if ctx == 'air' else 'squint', 'al': 2, 'ar': 2, 'legs': 2}
    st = e.get('state')
    if st == 'type':
        r = random.Random(int(now * 10) * 7919 + seed)     # 每隻打字的節奏都不一樣
        ph = r.random() < 0.5
        p.update(sit=True, keyboard=True, ly=1, al=2 if ph else 0, ar=0 if ph else 2, key_on=r.randrange(11))
    elif st == 'search':
        t = round((now + seed % 97 * 0.1) * 20) / 20      # 每隻掃的方向錯開；量化到 0.05 秒，圖才快取得住
        p.update(lx=lens_dir(t), ar=3, lens=t)
    else:                                                  # 閒著：慢慢左看右看，偶爾晃一下手
        u = (now * 0.35 + seed % 13 * 0.31) % 1.0
        p['lx'] = -1 if u < 0.3 else (1 if 0.5 <= u < 0.8 else 0)
        if (now * 0.5 + seed % 7 * 0.17) % 1.0 < 0.08: p.update(al=-1, ar=-1)
    if now < e.get('oops_until', 0):                       # 這隻的工具出錯：縮眼睛冒汗
        p['oops'] = round((OOPS_DUR - (e['oops_until'] - now)) * 20) / 20
        if p.get('eyes', 'open') == 'open': p['eyes'] = 'squint'
    elif (now + seed % 31 * 0.23) % 3.7 < 0.12 and 'eyes' not in p:
        p['eyes'] = 'closed'                               # 各自眨眼
    if e.get('landed_t') is not None and now - e['landed_t'] < 0.12: p['squash'] = 1   # 剛疊上去：壓扁一下
    return p


_SPRITES = {}
def sprite(key):
    """塔上用的小圖（快取）：key[0] = 'c'（小 Clawd，後面是姿勢）／'p'（啵，值 0～1）／'d'（「．．．」）。
    回傳 (非空格子 [(x, y, 顏色)], 頭頂列)。座標和 compose 一樣：錨點是 (FEETX, 最底列)"""
    v = _SPRITES.get(key)
    if v is None:
        if len(_SPRITES) > 200: _SPRITES.clear()       # 放大鏡、汗滴的時間有量化，正常用不到這麼多
        k = key[0]
        gr = compose(dict(key[1:]), 0.0) if k == 'c' else (poof_grid(key[1]) if k == 'p' else dots_grid(key[1]))
        cells = [(x, y, c) for y, row in enumerate(gr.c) for x, c in enumerate(row) if c]
        v = _SPRITES[key] = (cells, getattr(gr, 'top', GH - 10))
    return v


def pose_key(p):
    return ('c',) + tuple(sorted(p.items()))


def tower_rows(draws, th, clip):
    """把塔上的每個小圖（draws = [(key, 錨點欄, 錨點列)]）貼到 TW × th 的格子上；clip 以下（地面）不畫"""
    rows = [[None] * TW for _ in range(th)]
    last = min(th - 1, clip)
    for key, col, row in draws:
        cells, _ = sprite(key)
        ox, oy = col - FEETX, row - (GH - 1)
        for x, y, c in cells:
            y += oy
            if 0 <= y <= last:
                x += ox
                if 0 <= x < TW: rows[y][x] = c
    return rows


def stack_draws(poses, offs=(), base=T_BASE - 1):
    """不含動畫的疊法（--sheet 用）：poses 由下往上，offs = 每層左右偏幾格。回傳 (draws, 最上面那隻頭頂再上去的腳底列)"""
    draws, feet = [], base
    for i, p in enumerate(poses):
        key = pose_key(p); draws.append((key, TCX + (offs[i] if i < len(offs) else 0), feet))
        feet = feet - (GH - 1) + sprite(key)[1] - 2
    return draws, feet


def lens_dir(t):
    """放大鏡現在往哪邊掃（1 右、-1 左），搜尋姿勢的眼睛跟著看"""
    return 1 if math.cos(t * 2.6) > 0 else -1


def draw_lens(gr, x, top, t):
    """放大鏡左右掃（t = 秒）：鏡片 6×6 在臉上來回掃過兩隻眼睛，裡面是放大的眼睛；柄拉到右手"""
    sw = math.sin(t * 2.6)
    lx, ly = x + 6 + round(sw * 3), top + 1
    gr.px(lx + 1, ly, 4, 1, LENS_RIM); gr.px(lx + 1, ly + 5, 4, 1, LENS_RIM)
    gr.px(lx, ly + 1, 1, 4, LENS_RIM); gr.px(lx + 5, ly + 1, 1, 4, LENS_RIM)
    gr.px(lx + 1, ly + 1, 4, 4, LENS_GLASS)
    d = lens_dir(t)
    gr.px(lx + 2 + d, ly + 2, 2, 2, EYE); gr.px(lx + 1, ly + 1, 1, 1, '#ffffff')
    x0, y0, x1, y1 = lx + 5, ly + 5, x + 15, top + 6          # 柄：從鏡片右下角拉到右手
    n = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(n + 1): gr.px(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, 1, 1, LENS_HANDLE)


class Grid:
    def __init__(self):
        self.c = [[None] * GW for _ in range(GH)]

    def px(self, x, y, w=1, h=1, col=None):
        x, y = int(round(x)), int(round(y))
        for j in range(max(0, y), min(GH, y + h)):
            row = self.c[j]
            for i in range(max(0, x), min(GW, x + w)):
                row[i] = col

    def glyph(self, rows, x, y, col):
        x, y = round(x), round(y)                          # 整個圖案一起取整：一格一格取的話，剛好在半格時會變形
        for j, r in enumerate(rows):
            for i, ch in enumerate(r):
                if ch == '#': self.px(x + i, y + j, 1, 1, col)

    def outline(self):
        c, add = self.c, []; W, B = GW - 1, GH - 1        # 只看有顏色的格子的四鄰（空格占八成多，不用一格一格問）
        for y, row in enumerate(c):
            if not any(row): continue
            up = c[y - 1] if y else None; dn = c[y + 1] if y < B else None
            for x, v in enumerate(row):
                if v:
                    if x and row[x - 1] is None: add.append((row, x - 1))
                    if x < W and row[x + 1] is None: add.append((row, x + 1))
                    if up is not None and up[x] is None: add.append((up, x))
                    if dn is not None and dn[x] is None: add.append((dn, x))
        for r, x in add: r[x] = OUTLINE


def draw_clawd(gr, x, y, p, legs):
    top = y - p.get('stretch', 0) + p.get('squash', 0)
    bot = y + 7; h = bot - top + 1
    if legs:
        for i, lx in enumerate((3, 6, 9, 12)):
            ln = legs - (1 if p.get('walking') and i % 2 == p.get('phase', 0) else 0)
            gr.px(x + lx, bot + 1, 1, ln, LEG)
    gr.px(x + 2, top, 12, 1, HI)
    gr.px(x + 1, top + 1, 14, h - 2, BODY)
    gr.px(x + 14, top + 1, 1, h - 2, SIDE)
    gr.px(x + 2, bot, 12, 1, SH)
    al, ar = p.get('al', 0), p.get('ar', 0)
    if 'lift' in p:                                # 雙手扶著頭上的大東西（金幣）兩側，跟著一起上下
        for hx in (x + 1, x + 13): gr.px(hx, top - 4 - p['lift'], 2, 1, BODY); gr.px(hx, top - 3 - p['lift'], 2, 1, SH)
    elif not p.get('noarms'):                        # noarms：圖示小尺寸用，拿掉細手讓身體更大
        gr.px(x - 1, top + 3 + al, 2, 1, BODY); gr.px(x - 1, top + 4 + al, 2, 1, SH)
        gr.px(x + 15, top + 3 + ar, 2, 1, BODY); gr.px(x + 15, top + 4 + ar, 2, 1, SH)
    if p.get('grab'):                              # 爬出來：手往外伸、扒住地面
        gr.px(x - 2, top + 3 + al, 1, 1, BODY); gr.px(x + 17, top + 3 + ar, 1, 1, BODY)
    lx, ly, e = p.get('lx', 0), p.get('ly', 0), p.get('eyes', 'open')
    if e == 'open':
        gr.px(x + 4 + lx, top + 2 + ly, 1, 2, EYE); gr.px(x + 11 + lx, top + 2 + ly, 1, 2, EYE)
    elif e == 'wide':
        gr.px(x + 3 + lx, top + 2 + ly, 2, 2, EYE); gr.px(x + 11 + lx, top + 2 + ly, 2, 2, EYE)
    elif e == 'closed':
        gr.px(x + 3, top + 3, 2, 1, EYE); gr.px(x + 11, top + 3, 2, 1, EYE)
    elif e == 'half':
        gr.px(x + 4 + lx, top + 3, 1, 1, EYE); gr.px(x + 11 + lx, top + 3, 1, 1, EYE)
    elif e == 'happy':
        for cx in (x + 4, x + 11):
            gr.px(cx - 1, top + 3, 1, 1, EYE); gr.px(cx, top + 2, 1, 1, EYE); gr.px(cx + 1, top + 3, 1, 1, EYE)
    elif e == 'x':
        for cx in (x + 4, x + 11):
            for dx, dy in ((-1, 1), (1, 1), (0, 2), (-1, 3), (1, 3)): gr.px(cx + dx, top + dy, 1, 1, EYE)
    elif e == 'squint':
        for dx, dy in ((3, 1), (4, 2), (3, 3), (12, 1), (11, 2), (12, 3)): gr.px(x + dx, top + dy, 1, 1, EYE)
    if p.get('blush'):
        gr.px(x + 2, top + 5, 2, 1, BLUSH); gr.px(x + 12, top + 5, 2, 1, BLUSH)
    return top


def draw_badges(gr, p, now, effects, top, k=None):
    """頭上的小符號：「?」、汗滴、月亮、一次性的 effects。compose() 用 k=None；
    自轉時（compose_spin）符號保持正的、身體在下面轉，k = 離正面多遠（0～1）：符號往外讓一點，才不會壓到轉過來的手腳"""
    out = round(2 * k) if k else 0
    if p.get('ask'):                               # 黃色「?」在頭的右上方輕輕上下晃（和單擊的藍色「?」分得開）
        y = top - 8 + round(math.sin(now * 7))
        gr.glyph(Q_G, X0 + 17 + out, y if k is None else max(1, y), BANG)      # 自轉的畫布上面只剩 1 列，外框不能被裁掉
    if p.get('oops') is not None:                  # 汗滴：先冒出來一小顆，變大後沿著臉的右側滑下去
        a = p['oops']
        if a < 0.2: gr.px(X0 + 12, top - 3, 1, 2, SWEAT)
        elif a < OOPS_DUR: gr.glyph(OOPS_G, X0 + 12, round(top - 3 + (a - 0.2) * 7), SWEAT)
    if p.get('moon'):                              # 勿擾中：頭的左上方一彎小月亮（Z 在右邊）
        gr.glyph(MOON_G, X0 - round(7 * (k or 0)), top - 7, MOON)
    for kind, t0 in effects:
        age = now - t0
        if kind == 'heart' and age < 1.0:
            if k is None: gr.glyph(HEART_G, X0 + 11 + math.sin(age * 6), top - 5 - age * 7, HEART)
            else: gr.glyph(HEART_G, X0 + 18 + math.sin(age * 6), 8 - age * 7, HEART)   # 自轉時頭上沒空間，改從身體右邊飄上去
        elif kind == 'bang' and age < 0.7:
            yy = top - 7 - (1 if age < 0.06 else 0)
            gr.px(X0 + 17 + out, yy, 1, 3, BANG); gr.px(X0 + 17 + out, yy + 4, 1, 1, BANG)
        elif kind == 'q' and age < 0.9:
            gr.glyph(Q_G, X0 + 16 + out, top - 7 - (1 if age < 0.06 else 0), QC)


def compose(p, now, effects=()):
    gr = Grid()
    sit = p.get('sit', False)
    legs = 0 if sit else p.get('legs', 2)
    y0 = GH - 8 - legs - p.get('hop', 0) + p.get('sink', 0)   # sink：鑽進地裡幾格，超出畫布底的部分自然被裁掉
    top = draw_clawd(gr, X0, y0, p, legs)
    if p.get('item'):                              # 左手舉著從地底挖到的小東西（item_dx/dy：丟出去時的偏移）
        ix, iy = (X0 + 8, top - 2 - p.get('lift', 0)) if p['item'] in BIG_ITEMS else (X0, top + 3 + p.get('al', 0))   # 大的頂在頭上正中間
        draw_item(gr, p['item'], ix, iy, now, p.get('item_dx', 0), p.get('item_dy', 0))
    hole = p.get('hole', 0)                        # 地洞寬幾格（0 = 沒有洞）
    if hole >= 10:                                 # 洞口兩邊的小土堆
        hx = FEETX - hole // 2
        gr.px(hx - 1, GH - 2, 2, 1, SOIL); gr.px(hx + hole - 1, GH - 2, 2, 1, SOIL)
    if p.get('dirt') is not None:                  # 鑽下去時往兩邊噴的土粒（拋物線）
        a = p['dirt']
        for vx, vy in ((-9, -20), (-5, -26), (6, -24), (10, -18)):
            if a >= 0.5: break
            gr.px(FEETX + (-10 if vx < 0 else 9) + vx * a, GH - 2 + vy * a + 70 * a * a, 1, 1, SOIL)
    if p.get('dust') is not None and p['dust'] < 0.22:   # 爬出來後抖一抖，灰塵往兩邊飛
        s = round(p['dust'] * 18)
        for yy in (top + 2, top + 5):
            gr.px(X0 - 3 - s, yy, 1, 1, DUST); gr.px(X0 + 18 + s, yy, 1, 1, DUST)

    if p.get('puff') is not None and p['puff'] < PUFF_T:   # 重重落地：腳邊兩團灰塵貼著地往外滾，越滾越小
        a = p['puff']; n = 2 if a < PUFF_T * 0.6 else 1
        s = 1 + round(a * 20); yy = GH - 1 - n - (1 if a > PUFF_T * 0.3 else 0)
        gr.px(X0 - 1 - s - n, yy, n, n, DUST); gr.px(X0 + 17 + s, yy, n, n, DUST)

    if p.get('keyboard'):                          # 小鍵盤
        kx, ky = X0 - 4, GH - 3
        gr.px(kx + 1, ky, 22, 1, KBHI); gr.px(kx, ky + 1, 24, 2, KB)
        on = p.get('key_on', -1)
        for i in range(11): gr.px(kx + 2 + i * 2, ky + 1, 1, 1, KEYON if i == on else KEYC)
    if p.get('hearts'):
        for k in range(3):
            age = (now - k * 0.8) % 2.4              # 每 0.8 秒冒一顆，每顆飄 1.2 秒
            if age >= 1.2: continue
            gr.glyph(HEART_G, X0 + 1 + k * 5 + math.sin(age * 5 + k), top - 4 - age * 6, HEART)
    if p.get('stars'):
        for k in range(3):
            a = now * 5 + k * 2.094
            sx, sy = X0 + 8 + math.cos(a) * 7, top - 2 + math.sin(a) * 1.5
            gr.px(sx, sy - 1, 1, 3, STAR); gr.px(sx - 1, sy, 3, 1, STAR)
    if p.get('speed'):
        d, sh = p['speed'], int(now * 20) % 3
        for row, ln in ((1, 4), (4, 5), (6, 3)):
            bx = X0 - 2 - ln - sh if d > 0 else X0 + 18 + sh
            gr.px(bx, top + row, ln, 1, SPEED)
    if p.get('sweat'):
        gr.px(X0 + 1, top - 3, 1, 2, SWEAT)
    if p.get('strain') is not None:                # 頭上扛著小 Clawd 走路很吃力：頭的左上角滑下一滴汗（值 = 秒）
        gr.px(X0 - 1, top - 1 + int(p['strain'] * 2.5 % 1 * 3), 1, 2, SWEAT)
    # Claude Code 連動：放大鏡、等你回答的「?」、出錯的汗滴（子代理的小 Clawd 在另一個視窗，見 tower_step）
    if p.get('lens') is not None: draw_lens(gr, X0, top, p['lens'])
    if p.get('anger'):                             # 💢 在頭的右上角，1 = 小、2 = 大
        if p['anger'] >= 2: gr.glyph(ANGER_G, X0 + 13, top - 6, ANGER)
        else: gr.glyph(ANGER_S, X0 + 14, top - 4, ANGER)
    draw_badges(gr, p, now, effects, top)
    if p.get('dream'):                             # 夢泡泡：(小東西, 第幾段 1～3, 秒)。先冒兩顆小圓點，再冒出泡泡
        kind, stage, dt = p['dream']
        gr.px(X0 + 14, top - 2, 1, 1, CLOUD)
        if stage >= 2: gr.px(X0 + 16, top - 4, 2, 1, CLOUD)
        if stage >= 3:
            gr.px(X0 + 13, top - 13, 10, 8, CLOUD); gr.px(X0 + 12, top - 12, 12, 6, CLOUD)
            draw_item(gr, kind, X0 + 18, top - (8 if kind in ('bone', 'worm') else 7), dt, dream=True)
    gr.outline()
    z = p.get('zzz')                               # 睡覺的兩個 Z 接連往上飄：值 = 飄到第幾秒（True = 照現在的時間）
    if z is not None and z is not False:           # Z 用陰影不用外框，字中間才不會被填滿
        for k in range(2):
            age = ((now if z is True else z) - k * Z_CYCLE / 2) % Z_CYCLE
            zx = round(X0 + 12 + age * 2.4 + math.sin(age * 3) * 0.8)   # 先取整再畫：剛好在 .5 時一列一列各自四捨五入會把字拉歪
            zy = round(top - 3 - age * 4.5)
            g = Z4 if age < 1.2 else Z5
            gr.glyph(g, zx + 1, zy + 1, OUTLINE); gr.glyph(g, zx, zy, ZC)
    if hole:                                       # 地洞畫在最底一列、外框之後：身體像是從一條黑縫裡進出
        gr.px(FEETX - hole // 2, GH - 1, hole, 1, HOLE)
    gr.top = top                                   # 頭頂（亮色那一列）在第幾列：頭上的小 Clawd 塔疊在這上面
    return gr


# 無重力自轉：身體以「螢幕像素」為單位旋轉（方塊邊緣跟著斜，不是在 34×28 格上轉），符號保持正的。
# 身體平常貼在畫布底，自轉時改放在畫布中央（往上 SPIN_DY 格），任何角度都不會被裁掉；視窗位置由 place() 補回來，畫面不會跳。
SPIN_DY = 8                                        # 自轉時身體往上移幾格
SPIN_CX, SPIN_CY = FEETX, 14.5                     # 旋轉中心（格）：身體連腳的正中間
SPIN_TURN = (6.0, 10.0)                            # 轉一圈幾秒（隨機）
SPIN_SOFT, SPIN_HIT = 0.8, 3.0                     # 轉速變化多快（弧度／秒²）：剛飄起來慢慢加、撞牆後很快反過來
SPIN_HIT_GAP = 0.5                                 # 撞牆改轉向之後，幾秒內再撞不改（卡角落時才不會抖）
SPIN_HOME = 8.0                                    # 結束前幾秒開始安排「剛好轉回正面」
SPIN_EASE_IN, SPIN_EASE_OUT = 1.0, 2.5             # 轉回正面：先用幾秒換到算好的轉速、最後幾秒慢慢停
SPIN_RIGHT = 0.2                                   # 提早結束時，半圈用幾秒在空中轉正

def spin_away(a):
    """離正面多遠：0 = 正面朝上，約 50 度以上就是 1"""
    return min(1.0, 3 * (1 - math.cos(a)))

def spin_extent(a):
    """轉到角度 a 時，身體從旋轉中心往左右、上下各佔幾格（正面時剛好是平常的手寬和腳底，所以起飛、落地都接得上）"""
    c, s, o = abs(math.cos(a)), abs(math.sin(a)), 1.2 * spin_away(a)     # o：外框
    return 9 * c + 5.5 * s + o, 5.5 * c + 9 * s + o

def spin_home_plan(a, w, want, left):
    """還剩 left 秒：照現在的方向轉到下一個正面，回傳 (起點角度, 方向, 現在轉速, 巡航轉速, 秒數)。
    只會比平常慢，不會變快或倒著轉"""
    d = 1 if (w or want) > 0 else -1; w = abs(w)
    a %= 2 * math.pi
    dist = 2 * math.pi - a if d > 0 else a
    k = left - (SPIN_EASE_IN + SPIN_EASE_OUT) / 2  # 走過的角度 = w·EASE_IN/2 + 巡航·k
    if dist < w * SPIN_EASE_IN / 2 + 0.04 * k: dist += 2 * math.pi       # 太近了，來不及慢慢停 → 多轉一圈
    return a, d, w, (dist - w * SPIN_EASE_IN / 2) / k, left

def spin_home_at(plan, t):
    """照 plan 走了 t 秒 → (角度, 轉速)"""
    a, d, w, v, left = plan
    t = min(t, left); u = min(t, SPIN_EASE_IN); out = left - SPIN_EASE_OUT
    dist = w * u + (v - w) * u * u / (2 * SPIN_EASE_IN); sp = w + (v - w) * u / SPIN_EASE_IN
    if t > SPIN_EASE_IN: dist += v * (min(t, out) - SPIN_EASE_IN)
    if t > out:
        r = left - t; sp = v * r / SPIN_EASE_OUT
        dist += v * (SPIN_EASE_OUT - r * r / SPIN_EASE_OUT) / 2
    return a + d * dist, d * sp

def compose_spin(p, now, effects=()):
    """自轉用的畫面：(身體, 符號或 None, 頭頂列)。身體是還沒轉的正面；頭頂列照一般畫布算（和 compose 的 gr.top 一樣意思）"""
    gr = Grid(); legs = p.get('legs', 2)
    top = draw_clawd(gr, X0, GH - 8 - legs - SPIN_DY, p, legs)
    gr.outline()
    ic = None
    if effects or p.get('ask') or p.get('moon') or p.get('oops') is not None:
        ic = Grid(); draw_badges(ic, p, now, effects, GH - 11 - SPIN_DY, spin_away(p['spin'])); ic.outline()
        if p.get('badge_left'):                    # 快碰到螢幕右邊：符號改放左邊，才不會跑出螢幕
            keep = ic; ic = Grid()
            for y, row in enumerate(keep.c):       # 整塊平移（不能鏡射，「?」會變反的）
                xs = [x for x, c in enumerate(row) if c]
                for x in xs: ic.px(x - 24 if x >= 24 else x, y, 1, 1, row[x])   # 汗滴在身體上，不用搬
    return gr, ic, top + SPIN_DY - p.get('hop', 0)

def grid_rects(rows):
    """把同色相連的格子併成長方形：[(x0, y0, x1, y1, 顏色)]，旋轉時一塊一塊畫比一格一格快很多"""
    out, live = [], {}
    for y, row in enumerate(rows):
        runs = {}; x = 0
        while x < GW:
            c = row[x]; x0 = x
            while x < GW and row[x] == c: x += 1
            if c: runs[(x0, x, c)] = live.get((x0, x, c), y)      # 和上一列一模一樣的段 → 往下長
        for k, y0 in live.items():
            if k not in runs: out.append((k[0], y0, k[1], y, k[2]))
        live = runs
    out += [(k[0], y0, k[1], GH, k[2]) for k, y0 in live.items()]
    return out

def spin_raster(buf, bpp, S, rects, ang, badges, run):
    """把 rects 繞 (SPIN_CX, SPIN_CY) 轉 ang（順時針），畫進 GW·S × GH·S 的 buf（每像素 bpp bytes，已填好透明色）。
    run(顏色) = 一整列那麼長的該色 bytes。逐掃描線算每塊的左右端點，再用切片整段填，不混色；
    相鄰兩塊共用的邊用同一個式子算，所以既不會有縫也不會重疊"""
    c, s = math.cos(ang), math.sin(ang)
    if abs(c) < 1e-6: c = 1e-6                     # 剛好 0／90 度：避免除以 0（誤差遠小於 1 像素）
    if abs(s) < 1e-6: s = 1e-6
    W, H = GW * S, GH * S; stride = W * bpp
    ox, oy = SPIN_CX * S - 0.5, SPIN_CY * S - 0.5  # 像素中心在 +0.5
    # 反算回原圖：u = c·dx + s·dy、v = -s·dx + c·dy。邊 u = U 在第 y 列的 x 是 U/c + ku[y]，邊 v = V 是 -V/s + kv[y]
    tc, ts = s / c, c / s
    ku = [ox - (y - oy) * tc for y in range(H)]
    kv = [ox + (y - oy) * ts for y in range(H)]
    for x0, y0, x1, y1, col in rects:
        u0, u1, v0, v1 = (x0 - SPIN_CX) * S, (x1 - SPIN_CX) * S, (y0 - SPIN_CY) * S, (y1 - SPIN_CY) * S
        ys = (s * u0 + c * v0, s * u1 + c * v0, s * u0 + c * v1, s * u1 + c * v1)
        ya, yb = max(0, int(min(ys) + oy)), min(H, int(max(ys) + oy) + 2)
        a0, a1 = (u0 / c, u1 / c) if c > 0 else (u1 / c, u0 / c)
        b0, b1 = (-v1 / s, -v0 / s) if s > 0 else (-v0 / s, -v1 / s)
        px = run(col); o = ya * stride
        for p, q in zip(ku[ya:yb], kv[ya:yb]):
            lo, hi = a0 + p, a1 + p
            l2, h2 = b0 + q, b1 + q
            if l2 > lo: lo = l2
            if h2 < hi: hi = h2
            if hi > lo:
                i, j = (int(lo) + 1) * bpp, (int(hi) + 1) * bpp
                if j > i: buf[o + i:o + j] = px[:j - i]
            o += stride
    for x0, y0, x1, y1, col in badges:             # 符號不轉，直接放大
        n = (x1 - x0) * S * bpp; px = run(col)[:n]
        for y in range(y0 * S, y1 * S):
            o = y * stride + x0 * S * bpp; buf[o:o + n] = px


# 全螢幕躲起來：鑽進地板／爬出來各幾秒（要短，不拖慢遊戲切換）
BURROW_DOWN, BURROW_UP = 0.6, 0.95
CARRY_CHANCE = 1 / 3                               # 爬出來時手上帶著地底挖到的小東西的機率
SHOW_TIME = (2.0, 4.0)                             # 舉起來給你看幾秒（隨機），最後 TOSS_T 秒是丟掉
TOSS_T = 0.4
SINK_MAX = 10                                      # 下沉這麼多格就整隻看不到了（含舉高的手）

def burrow_pose(phase, t):
    """鑽地（phase='down'）／爬出來（'up'）第 t 秒的姿勢。sink = 身體往下沉幾格，地面線以下不畫"""
    def ease(u): return max(0.0, min(1.0, u))
    if phase == 'down':
        if t < 0.12:                               # 預備：縮一下、手舉起來，腳下裂開一個洞
            return {'squash': 1, 'eyes': 'squint', 'al': -2, 'ar': -2, 'hole': 10 + round(8 * t / 0.12)}
        u = ease((t - 0.12) / 0.4)
        wig = int(t * 20) % 2                      # 手輪流揮，像在挖
        p = {'sink': round(SINK_MAX * u * u), 'eyes': 'closed', 'al': -4 + wig, 'ar': -3 - wig,
             'hole': 18, 'dirt': t - 0.12}
        if t > 0.52: p['hole'] = max(0, round(18 * (1 - (t - 0.52) / 0.08)))   # 鑽完，洞闔起來
        return p
    if t < 0.1:                                    # 地面先裂開
        return {'sink': SINK_MAX, 'hole': round(18 * t / 0.1)}
    if t < 0.42:                                   # 頭冒出來，左看右看（手還在地下）
        u = ease((t - 0.1) / 0.12)
        return {'sink': SINK_MAX - round(5 * u), 'hole': 18, 'al': 3, 'ar': 3,
                'lx': 0 if t < 0.22 else (-1 if t < 0.32 else 1)}
    if t < 0.55:                                   # 兩隻手啪一下扒住地面
        return {'sink': 5, 'hole': 18, 'al': 0, 'ar': 0, 'grab': True}
    if t < 0.75:                                   # 用力把自己撐上來（手留在地面上）
        u = ease((t - 0.55) / 0.2)
        sk = round(5 * (1 - u) ** 2)
        return {'sink': sk, 'hole': 18, 'al': 5 - sk, 'ar': 5 - sk, 'grab': True, 'eyes': 'squint'}
    u = ease((t - 0.75) / 0.2)                     # 出來了：洞闔起來、抖一抖拍掉灰塵
    p = {'hole': round(18 * (1 - u)), 'dust': t - 0.78 if t >= 0.78 else None}
    if t < 0.8: p['hop'] = 1
    elif t < 0.92:
        sh = int(t * 50) % 2
        p.update(eyes='closed', lx=1 if sh else -1, al=-1 if sh else 1, ar=1 if sh else -1)
    else: p['eyes'] = 'happy'
    return p


def show_pose(kind, t, dur):
    """爬出來後舉著小東西給你看（kind = 小東西，t = 經過秒數，dur = 總長）。最後 TOSS_T 秒把它丟到旁邊"""
    if kind in BIG_ITEMS:                          # 雙手從頭頂慢慢撐高（lift = 高幾格），丟的時候拋遠一點，才不會從臉上掃過去
        if t < 0.3: return {'eyes': 'wide', 'item': kind, 'lift': int(t / 0.1) - 2, 'hop': 1 if t < 0.12 else 0}
        if t < dur - TOSS_T: return {'eyes': 'happy', 'blush': True, 'item': kind, 'lift': int(t * 3) % 2}
        u = (t - (dur - TOSS_T)) / TOSS_T
        p = {'eyes': 'open', 'item': kind, 'item_dx': -round(26 * u), 'item_dy': round(-10 * u + 26 * u * u)}
        if u <= 0.2: p['lift'] = 0
        return p
    if t < 0.3:                                    # 咦？挖到東西了：大眼、手慢慢舉高、小跳一下
        return {'eyes': 'wide', 'al': -(1 + int(t / 0.1)), 'ar': 0, 'item': kind, 'hop': 1 if t < 0.12 else 0}
    if t < dur - TOSS_T:                           # 開心舉著，輕輕上下晃
        return {'eyes': 'happy', 'blush': True, 'al': -3 - (int(t * 3) % 2), 'ar': 1, 'item': kind}
    u = (t - (dur - TOSS_T)) / TOSS_T              # 丟出去：手放下、小東西往左上拋出去
    return {'eyes': 'open', 'al': 0 if u > 0.2 else -3, 'ar': 0, 'item': kind,
            'item_dx': -round(18 * u), 'item_dy': round(-10 * u + 26 * u * u)}


# 睡覺：SLEEP_CYCLE 秒一輪，吸氣（撐高）→ 吐氣（扁一點）→ 停一下；兩個 Z 照自己的節奏（每個飄 Z_CYCLE 秒）接連往上飄
SLEEP_CYCLE, Z_CYCLE = 3.6, 2.6

def sleep_pose(t):
    """睡著第 t 秒的姿勢。Z 的時間量化到 0.1 秒（一次最多移動半格，看不出差別），中間的格子不用重畫"""
    u = t % SLEEP_CYCLE
    p = {'sit': True, 'eyes': 'closed', 'zzz': round(t % Z_CYCLE, 1)}
    if 0.4 <= u < 1.5: p['stretch'] = 1
    elif 2.2 <= u < 3.2: p['squash'] = 1
    return p


# 夢泡泡：睡一陣子後偶爾夢到地底挖過的小東西（取代 Z），醒來馬上消失
DREAM_DUR = 4.0                                    # 一個夢幾秒
DREAM_FIRST, DREAM_GAP = (12, 30), (40, 120)       # 睡著後多久做第一個夢、兩個夢之間隔多久（秒，隨機）

def dream_value(kind, t):
    """夢到第 t 秒時 pose['dream'] 的值；只有會動的（蚯蚓、寶石）才帶時間，其他的不用一直重畫"""
    stage = 1 if t < 0.3 or t >= DREAM_DUR - 0.2 else (2 if t < 0.6 else 3)
    return (kind, stage, round(t, 1) if kind in ('worm', 'gem') and stage == 3 else 0)


# 被嚇到：直接彈高 → 落地略扁 → 恢復
STARTLE_DUR, STARTLE_AIR, STARTLE_HOP = 0.6, 0.34, 6   # 總長、在空中幾秒、跳幾格高

def startle_pose(t):
    if t < STARTLE_AIR:
        u = t / STARTLE_AIR
        return {'eyes': 'wide', 'al': -4, 'ar': -4, 'hop': max(2, round(math.sin(math.pi * u) * STARTLE_HOP)),
                'stretch': 2 if u < 0.4 else 1}
    if t < STARTLE_AIR + 0.14: return {'eyes': 'wide', 'squash': 1 if t > STARTLE_AIR + 0.08 else 2, 'al': 0, 'ar': 0}
    return {'eyes': 'wide'}


# 跳躍：蹲 → 上升 → 最高點 → 下墜 → 落地（依衝擊速度壓扁 1～2 格）→ 回彈。速度都是「px／秒 ÷ DPI 倍率」
CROUCH_T = 0.25                                    # 起跳前蹲幾秒
AIR_FLOAT = 250                                    # 上下速度小於這個算「最高點」
LAND_HARD = 1000                                   # 落地速度超過多少才壓 2 格、有灰塵和回彈（約從 190px 高掉下來）。平常跳上視窗約 535，要比它高
LAND_STEP, PUFF_T = 0.08, 0.28                     # 壓扁每格維持幾秒、灰塵幾秒
LAND_MAX = LAND_STEP * 4                           # 落地動畫（含灰塵）最長幾秒

def crouch_pose(left, d):
    """起跳前還剩 left 秒：先縮一下，再蹲到底。d = 往哪邊跳"""
    k = 1 if left > CROUCH_T / 2 else 2
    return {'squash': k, 'eyes': 'squint', 'al': k, 'ar': k, 'lx': d}

def air_pose(v):
    """在空中，v = 往下的速度：往上衝時拉長、手被甩在下面；最高點飄一下；往下掉時手被風吹高"""
    if v < -AIR_FLOAT: return {'eyes': 'open', 'ly': -1, 'stretch': 2, 'al': 2, 'ar': 2}
    if v > AIR_FLOAT: return {'eyes': 'wide', 'stretch': 1, 'al': -3, 'ar': -3}
    return {'eyes': 'wide', 'al': -1, 'ar': -1}

def land_level(v):
    return 2 if v > LAND_HARD else 1

def land_len(lv):
    """落地動畫幾秒"""
    return 0.12 if lv < 2 else LAND_STEP * (lv + 1)

def land_pose(t, lv):
    """落地後第 t 秒，lv = 壓幾格（1 輕輕的，只扁一下；2 每 LAND_STEP 秒少扁一格，最後往上彈一下）"""
    if t < 0 or t >= max(land_len(lv), PUFF_T if lv >= 2 else 0): return {}
    p = {'puff': round(t, 2)} if lv >= 2 and t < PUFF_T else {}
    if t >= land_len(lv): return p
    if lv < 2: p['squash'] = 1; return p
    k = lv - int(t / LAND_STEP)
    if k > 0: p['squash'] = k
    else: p['stretch'] = 1
    if k >= 2: p['eyes'] = 'squint'
    return p


# 揮手：手很短，所以靠大幅度、慢一點、揮幾下停一下，才像揮手不像發抖
WAVE_T, WAVE_N = 0.4, 3                            # 揮一下（上、下各一半）幾秒、連揮幾下
WAVE_REST = 0.4                                    # 歡迎時：揮完停幾秒
ASK_SCRATCH, ASK_REST = 1.2, 1.4                   # 等你批准時：抓頭幾秒、舉著手停幾秒

def wave_arm(t, rest):
    """揮手第 t 秒，手的上下位置：只有上（-4）、下（-1）兩格直接跳，不畫中間（平滑滑過去和像素風不搭）；停的時候手舉著"""
    u = t % (WAVE_T * WAVE_N + rest)
    return -4 if u >= WAVE_T * WAVE_N or u % WAVE_T < WAVE_T / 2 else -1

def scratch_arm(t):
    """小幅度抓抓頭（「嗯？」和等你批准共用）：手在頭邊差 1 格來回跳"""
    return -3 if int(t * 5) % 2 else -2

def ask_pose(p, t):
    """等你批准：抓幾下頭、舉著手等一下，一直重複；每輪開始小跳 1 格"""
    u = t % (ASK_SCRATCH + ASK_REST)
    p.update(al=0, ar=scratch_arm(u) if u < ASK_SCRATCH else -3)
    if u < 0.15: p['hop'] = 1


# 發呆時的小動作：每 FIDGET_EVERY 秒（隨機）做一個。名稱 → 幾秒
FIDGET_EVERY = (8, 20)
FIDGETS = {'blink': 0.36, 'tiptoe': 0.8, 'look': 1.1}

def fidget_pose(kind, t):
    """小動作第 t 秒要蓋上去的姿勢：blink 連眨兩下、tiptoe 踮腳兩次、look 左看右看"""
    if kind == 'blink': return {'eyes': 'closed'} if t < 0.12 or t >= 0.24 else {}
    if kind == 'tiptoe': return {'legs': 3, 'al': -1, 'ar': -1} if t < 0.3 or 0.45 <= t < 0.75 else {}
    if t < 0.45: return {'lx': -1, 'ly': 0}
    if t < 0.57: return {'eyes': 'closed'}
    return {'lx': 1, 'ly': 0}


# ───────────────────────── 主程式 ─────────────────────────
# 偶爾發生的小驚喜：平均幾秒一次。只算「在地上／視窗上站著」的時間（飄著、被拎著、躲起來、跟隨模式都不算），
# 所以不管換動作快慢、互動多寡，平均間隔都一樣。兩者各自獨立。
RAINBOW_EVERY = 600        # 彩虹 RGB 變色：平均 10 分鐘一次
ZEROG_EVERY = 600          # 無重力飄 30 秒：平均 10 分鐘一次

PET_DECAY, PET_THRESHOLD = 120, 240   # 摸摸頭：游標在身上每秒要動超過 PET_DECAY px 才會累積，累積到 PET_THRESHOLD px 就開心（慢慢摸也行）
PET_MAX = 300                         # 摸摸最多累積到幾 px：停手後大約 (PET_MAX - PET_THRESHOLD) / PET_DECAY + 0.6 秒就不冒愛心了；要比 PET_THRESHOLD 高一些，來回摸到身體外面時才不會斷
HEARTS, LIGHT = ('pet', 'happy'), ('click', 'q')   # 冒愛心的反應，會被其他反應取代；LIGHT 太輕了，不取代
LOOK_DELAY = 0.25                   # 眼睛追游標慢幾秒才轉過去（太即時會像在監視你）

# 少量、會回應你行為的小彩蛋（不隨機、不進選單）
POKE_COUNT, POKE_WINDOW = 10, 4.0   # 戳太多下會生氣：POKE_WINDOW 秒內點了 POKE_COUNT 下
HUFF_DUR = 5.0                      # 生氣總長：瞇眼冒 💢 → 背對你 → 轉回來
HUFF_FRONT, HUFF_TURN = 0.8, 0.9    # 其中：一開始面對你瞇眼冒 💢 幾秒、最後轉回來幾秒（中間就是背對你）
WELCOME_IDLE = 300                  # 滑鼠鍵盤多久沒動算「你離開了」：之後一動就揮手歡迎你
WELCOME_DUR, WELCOME_WAKE = 2.4, 0.8   # 揮手總長；睡著時先伸懶腰醒來的那一段（含在總長裡）
HOVER_STILL = 5.0                   # 游標停在身上完全不動幾秒，它會走開
HUH_DUR = 0.9                       # 走開前抬頭「嗯？」幾秒
HOVER_WALK = (2.0, 3.0)             # 走開走多久（秒，隨機；速度同平常散步，約 80～115 px）
HOVER_COOLDOWN = 20.0               # 走開後幾秒內不再觸發，免得追著你走

# 省電：深度待機、用電池時、站著不動時少掃視窗、畫面沒變就不重畫（量測數字見 --selftest 的 perf 行）
DEEP_IDLE_AFTER = 6.0               # 睡著（或勿擾）而且沒動靜超過幾秒 → 深度待機
# tkinter 以為 Tcl 沒開執行緒時（Tcl 9 拿掉了 tcl_platform(threaded)，Mac 的 Tk 9 就是這樣），mainloop 每 BUSYWAIT_IDLE 毫秒
# 才看一次事件，after 最快約 47 FPS，選 60／90／120 都一樣。超過 30 FPS 時改成 BUSYWAIT_FAST，待機時換回來（省 CPU）。
# Tcl 有開執行緒（Tk 8.6）時 tkinter 不用這個間隔，設了也沒影響
BUSYWAIT_IDLE, BUSYWAIT_FAST = 20, 5
DEEP_IDLE_FPS = 10                  # 深度待機的 FPS（睡覺的 Z 和呼吸都是照時間算的，10 FPS 看起來一樣）
VSYNC_AT = 0.35                     # 移動時每一格排在螢幕更新後多久（幾個更新間隔）：離前後兩次更新都遠，差一點點也不會落到別次
CALM_FPS, CALM_AFTER = 15, 1.0      # 醒著、畫面完全沒在動、游標停了 CALM_AFTER 秒 → 用這個 FPS 看有沒有動靜
DEEP_WAKE_DIST = 160                # 游標離 Clawd 多近（px，會乘 DPI 倍率）算「有動靜」，馬上回到正常 FPS
BATTERY_FPS, BATTERY_IDLE_FPS = 30, 15   # 拔掉電源（用電池）時移動／待機 FPS 的上限（小屋系統頁可以關掉這個功能）
POWER_POLL = 10.0                   # 幾秒問一次系統有沒有插電
PLAT_SCAN = 0.25                    # 幾秒重新看一次桌面上有哪些視窗（站在視窗上不動也一樣，使用者選的：拖視窗時要馬上跟上；站在地板上不用掃）
TIME_KEYS = ('item', 'hearts', 'stars', 'speed', 'ask')   # 姿勢裡有這些鍵時，畫面會隨時間動，不能用「姿勢沒變就不重畫」

# 叫回來（Ctrl+Alt+H／小屋按鈕）、勿擾、出錯時跌一跤、恢復預設
RECALL_VK = 0x48                    # 叫 Clawd 回來的熱鍵：Ctrl+Alt+H（和 Ctrl+Alt+C／Q 一樣用輪詢；Mac 是 Ctrl+Option+H）
STRETCH_DUR = 1.8                   # 勿擾結束（時間到或被點醒）伸懶腰多久
DND_CHOICES = (30, 60, None)        # 勿擾可選幾分鐘；None＝睡到你叫醒
TRIP_DUR = 2.2                      # 出錯時跌一跤（暈眩）多久
ERR_QUIET = 600.0                   # 出錯泡泡冒過之後，幾秒內再出錯不再吵（錯誤照樣寫進 error.log）
ERR_BUBBLE_SHOW = 12.0              # 出錯泡泡顯示幾秒

# Claude Code 連動（hook 腳本寫狀態檔，這裡讀；見 docs/15-Claude-Code連動.md）
# 測試時可用環境變數 CLAWD_CC_FILE 換成假的狀態檔
CC_PATH = os.environ.get('CLAWD_CC_FILE') or (
    (os.path.join(os.environ.get('TEMP') or os.environ.get('TMP') or os.path.expanduser('~'), 'clawd_cc.json') if os.name == 'nt'
     else os.path.expanduser('~/.clawd_cc.json')))   # Mac：家目錄的隱藏檔（TMPDIR 在 Claude Code 的 hook 裡可能和 Clawd 看到的不一樣）
CC_POLL = 0.5                       # 幾秒看一次狀態檔（檔案的修改時間沒變就不解析）
CC_STALE = 120.0                    # 某個 session 超過這麼多秒沒有新事件，就當作 idle（免得一直敲鍵盤）
CC_OOPS_FRESH = 3.0                 # 出錯事件超過幾秒就不補演了（例如剛開 Clawd 時看到的舊事件）
CC_LINGER = 4.0                     # 連動結束後至少維持醒著發呆幾秒，才會再隨機選行為（避免剛忙完就睡著）
CC_ORDER = ('ask', 'type', 'search', 'listen')   # 多個 session 的優先順序：有人在等你 > 寫程式 > 找東西 > 剛收到你的話
CC_LINK_FRESH = 600.0               # 小屋「系統」頁：狀態檔幾秒內有更新就顯示「已連上」
CC_INSTALL = ('/plugin marketplace add T0nyLar5/clawd-pet',   # 小屋「複製安裝指令」分兩次放進剪貼簿的兩行（在 Claude Code 裡各貼一次）
              '/plugin install clawd-link@clawd-pet')
SETUP_DELAY = 2.0                   # 第一次開 Clawd.exe：登場後幾秒跳出首次詢問（問捷徑、開機啟動）
CC_AGENT_TTL = 600.0                # 子代理超過幾秒沒有任何事件就當作已經結束（漏掉 SubagentStop 的保險，和 hook 腳本的 AGENT_TTL 一樣）

def rgba_bytes(rows, cache, cmap=None):
    """畫面（每格是顏色字串或 None）→ 每像素 4 bytes 的 RGBA；空格和透明色 alpha=0（Mac 的 Sprite 用）"""
    out = []
    for row in rows:
        for c in row:
            if c and cmap: c = cmap.get(c, c)
            v = cache.get(c)
            if v is None: v = cache[c] = bytes.fromhex(c[1:]) + b'\xff' if c and c != KEY else b'\0\0\0\0'
            out.append(v)
    return b''.join(out)


SIZE_KEYS = ('size.small', 'size.medium', 'size.large')   # 大小的名字（語言檔的鍵），右鍵選單用
DND_MENU_KEYS = {30: 'menu.dnd_30', 60: 'menu.dnd_60', None: 'menu.dnd_forever'}   # 右鍵選單勿擾子選單（DND_CHOICES 的每一項）


class _RGB(dict):
    """'#rrggbb' → 3 bytes（空格＝透明色）"""
    def __missing__(self, c): v = self[c] = bytes.fromhex((c or KEY)[1:]); return v


class _BGRA(dict):
    """'#rrggbb' → S 個同色像素的 BGRA（Windows 的 P.Layered 用）；空格和透明色 alpha=0"""
    def __init__(self, S): self.S = S
    def __missing__(self, c):
        if len(self) > 256: self.clear()                 # 彩虹每格有新顏色，太大就清掉免得一直長
        v = self[c] = (bytes.fromhex(c[1:])[::-1] + b'\xff' if c and c != KEY else b'\0\0\0\0') * self.S; return v


def enlarge(rows, px):
    """畫面整數倍最近鄰放大成 BGRA：橫的每格換成 S 個像素（px 是 _BGRA），直的整列重複 S 次"""
    return b''.join([b''.join(map(px.__getitem__, row)) * px.S for row in rows])


class _At:
    """假的 Tk 事件：只帶游標位置（Mac 的 Sprite 收不到 Tk 事件，輪詢到右鍵時用它叫出選單）"""
    def __init__(self, x, y): self.x_root, self.y_root = x, y


def chance(dt, every):
    """經過 dt 秒的這一格，要不要觸發「平均 every 秒一次」的事件（每格機率 dt/every）"""
    return random.random() < dt / every


class App:
    def __init__(self, selftest=False):
        self.selftest = selftest
        self.errors = 0
        self.cfg = load_cfg()
        i18n.set_lang(i18n.resolve(self.cfg.get('lang'), P.system_lang))   # 'auto' 就照系統語言
        r = self.root = tk.Tk()
        r.withdraw()
        if P.IS_MAC and tk.TkVersion < 8.6:            # 系統內建的 Python（Tk 8.5）：Clawd 會動，但小屋畫不出來
            log('Tk %s 太舊（要 8.6 以上），小屋會是空白的；請改用 Homebrew 的 python-tk（見 docs/16）' % tk.TkVersion)
        P.setup_app()
        dpi = P.system_dpi()
        self.f = dpi / 96
        r.tk.call('tk', 'scaling', dpi / 72)
        r.overrideredirect(True)
        r.configure(bg=KEY)
        r.attributes('-topmost', True)
        self.cv = tk.Canvas(r, bg=KEY, highlightthickness=0, bd=0)
        self.cv.pack()
        self.img_item = self.cv.create_image(0, 0, anchor='nw')   # 整個畫面就這一個 item，圖在 apply_size() 建
        self.img = None; self.rgb = _RGB()
        # Windows：平常把點陣圖直接交給系統（self.lw）；不能用才用 Tk 圖片（self.img）＋透明色，見 open_output()
        self.lw = self.tw_lw = None; self.bgra = self.bgra2 = {}; self.hwnd = None      # tw_lw、bgra2：頭上的塔用的
        # Mac：本體和塔畫在原生視窗（P.Sprite），Tk 的 root 一直藏著，只拿來跑 mainloop、當小屋和選單的主人
        self.sprite = P.Sprite() if P.NATIVE_SPRITE else None
        self.rgba = {}; self.cur_rows = None                       # Sprite 用：顏色 → RGBA 快取、目前這格（滑鼠點到哪用）
        self.m_lb = self.m_rb = self.m_down = False                # Sprite 用：上一格的左右鍵、是不是在 Clawd 身上按下的

        self.ft = P.FrameTimer() if hasattr(P, 'FrameTimer') else None; self.by_after = True; self.tick_job = None
        now = time.perf_counter()
        self.mode = self.cfg.get('mode', 'pet') if self.cfg.get('mode') in ('pet', 'follow') else 'pet'
        self.size = min(2, max(0, int(self.cfg.get('size', 1))))
        self.S = 3
        self.last_key = None; self.geom = None
        self.effects = []
        cx, cy = cursor()
        self.prev_c = (cx, cy); self.prev_li = last_input_tick()
        self.prev_lb = self.prev_rb = False
        self.prev_hot = {}
        self.cspeed = 0.0; self.cvx = 0.0; self.last_sgn = 0; self.reversals = []
        self.last_move = self.last_act = now
        self.react_kind = None; self.react_until = 0      # 目前正在播的反應動畫（一次只播一個）
        self.react_t0 = 0                                  # 這個反應從什麼時候開始（有分段的反應用）
        self.pokes = []; self.huff_poke = -9               # 連戳計時；生氣時被戳的時間
        self.in_t = now; self.welcome_wake = False         # 最後一次有輸入的時間（躲起來時也會更新）；歡迎時是不是剛睡醒
        self.hover_t0 = None; self.hover_cd = 0; self.huh_end = 0   # 游標停在身上：開始時間、冷卻、「嗯？」結束時間
        self.fast = True; self.px_v = 0.0; self.calm_idle = False
        self.vb = None; self.vb_t = -9; self.vb_ideal = None       # 螢幕更新節拍（vsync）
        self.hop_t = -9; self.squash_t = -9; self.last_click = -9
        self.land_lv = 1                                   # 這次落地壓扁幾格（land_pose），squash_t 是落地的時間
        self.blink_until = 0; self.next_blink = now + 2
        self.fidget = None; self.fidget_at = now + random.uniform(*FIDGET_EVERY); self.idle_seen = 0   # 發呆小動作：(名稱, 開始時間)、下一個什麼時候
        self.sleep_t0 = self.sleep_seen = -1e9; self.dream = None; self.dream_at = 0   # 這一覺什麼時候開始、上一次睡著的格子；夢：(小東西, 開始時間)
        self.sleeping = False; self.face = 1
        # 桌寵物理
        self.vx = self.vy = 0.0; self.air = True
        self.held = False; self.press = None; self.hist = []; self.held_t = 0
        self.beh = 'idle'; self.beh_until = now + 1.5; self.walk_dir = 1
        self.pet_meter = 0.0; self.heart_flags = (False,) * 9; self.heart_talk = None   # 摸了多少；check_hearts 上一格看到的狀況
        self.topmost_t = 0
        self.hidden = False; self.fs_check_t = 0
        self.burrow = None         # 全螢幕躲起來的動畫：('down' 鑽下去 | 'up' 爬出來 | 'show' 舉著小東西, 開始時間)
        self.carry = None          # 爬出來時帶著的小東西名稱（None = 沒帶）
        self.show_dur = 0.0
        self.burrow_spot = None    # 鑽下去的地方：(視窗 hwnd 或 None, 在視窗上緣的相對位置 0~1, 螢幕 x)
        self.fvx = self.fvy = 0.0
        self.perch = bool(self.cfg.get('perch', True))                 # 可以站在視窗上
        self.zerog = bool(self.cfg.get('zerog', True)); self.zerog_until = 0   # 無重力模式：開關、到什麼時候結束
        self.spin_a = self.spin_w = self.spin_want = 0.0               # 無重力自轉：角度（弧度，順時針）、轉速、想要的轉速
        self.spin_acc = SPIN_SOFT; self.spin_hit = -1e9; self.spin_home = None   # 轉速變化率、上次撞牆改轉向、轉回正面的計畫 (開始時間, plan)
        self.spin_off = 0; self.placed_off = 0                         # 這格畫面比平常往上畫了幾格（place() 補回來）、視窗現在補了幾格
        self.spin_rows = None; self.spin_rects = {}; self.spin_run = {}   # 自轉的畫面（滑鼠點到哪用）、長方形快取、整列同色的 bytes
        self.rainbow_until = 0                                         # 彩虹 RGB 模式到什麼時候結束
        self.rainbow = bool(self.cfg.get('rainbow', True))             # 偶爾自己變彩虹色
        self.roam = bool(self.cfg.get('roam', True))                   # 自己走去別的螢幕
        self.cc_mt = None; self.cc_t = 0; self.cc_sessions = {}        # Claude Code 連動：狀態檔修改時間、上次檢查時間、解析結果
        self.cc_state = None; self.cc_agents = 0                       # 主代理合併後的狀態（ask／type／search／listen／None）和子代理數
        self.tower = []                                                # 頭上的小 Clawd（一隻子代理一筆，由下往上），見 tower_sync
        self.tw = None; self.tw_hwnd = None; self.tw_shown = False     # 塔的視窗（另開、透明、點擊穿透）
        self.tw_key = None; self.tw_geom = None; self.tw_t = now; self.tw_bx = None
        self.head_top = GH - 10                                        # 本體頭頂在第幾列（render 時更新，塔疊在這上面）
        self.S2 = 2; self.TH = 60
        self.cc_oops_seen = 0; self.cc_oops_until = 0                  # 已處理過的出錯事件時間；汗滴演到什麼時候
        self.fullscreen_hide = bool(self.cfg.get('fullscreen_hide', True))   # 全螢幕程式在前面時躲起來
        self.house = None                                              # 設定視窗「Clawd 小屋」（clawd_house.py）
        self.menu = None                                               # 開著的像素右鍵選單（pixel_ui.PixelMenu）；開著時 Clawd 站著不走
        self.perch_flee = bool(self.cfg.get('perch_flee', True))       # 站在視窗上時游標靠近會躲開
        self.plats = []; self.plat_t = 0
        self.calm_t = now; self.deep = False                           # 深度待機：最後一次「有動靜」的時間、現在是不是深度待機
        self.battery = None; self.power_t = -1e9                       # 用電池嗎（None＝不知道，當作插電）、上次問的時間
        self.last_pose = None                                          # 上一格的姿勢（沒變、又沒有隨時間動的東西就不重畫）
        self.dnd_until = 0.0                                           # 勿擾到什麼時候（0＝沒開、inf＝睡到叫醒）；重開程式不保留
        self.recall_wave = False                                       # 叫回來：爬出地洞後揮手
        self.fs_snooze = False                                         # 叫回來時前面是全螢幕程式：等它關掉之前不再躲
        self.err_pending = False; self.err_t = -1e9; self.err_bubble = None   # 出錯：要不要跌一跤、上次冒泡泡的時間、泡泡
        self.mons = monitor_areas(); self.mons_t = 0; self.roam_dir = 1   # 多螢幕：每個螢幕的地板
        self.last_cross = -1e9; self.home_mon = None; self.cross_ok = True  # 跨螢幕冷卻（預設 5 分鐘一次）
        self.on = None; self.on_rect = None; self.on_seg = None          # 現在站在哪個視窗上（None = 工作列）
        self.fleeing = False; self.flee_dir = 1; self.walk_off = False
        self.launch_at = 0; self.launch = None
        self.toggle_vk = parse_fkey(self.cfg.get('toggle_key', 'F9')); self.prev_toggle = False
        self.hk = HotkeyThread(self.toggle_vk); self.hk.on_hit = lambda: self.wake(); self.hk.start(); self.hk.ready.wait(1)
        self.combos = P.ComboHotkeys((0x43, 0x51, RECALL_VK))   # Ctrl+Alt+C／Q／H：Mac 註冊全域熱鍵；Windows 照樣輪詢（見 combo_hit）
        self.alive = True; self.frames = 0; self.t_start = time.perf_counter()
        self.perf = [0.0, 0.0, 0]                  # 效能量測：step 總秒數、其中 render 總秒數、格數（--selftest 的效能段落讀）
        self.apply_size()
        if not self.sprite:                          # 先在螢幕外開好視窗、選好輸出方式，下面 place() 才移進來，不會閃一下
            r.geometry('+-32000+-32000'); r.deiconify(); self.open_output()
        l, t, rr, b = work_area(cx, cy)
        if self.mode == 'pet':                       # 登場：從這個螢幕的地板爬出來（視窗移進螢幕前就先畫好還在土裡的第一格）
            self.fx = random.uniform(l + 150 * self.f, rr - 150 * self.f); self.fy = b
            self.emerge(time.perf_counter())
        else:
            self.fx, self.fy = cx + 40 * self.f, cy + 60 * self.f
        if not self.sprite: r.update_idletasks()
        self.place()
        if self.sprite:
            self.sprite.show(); self.hwnd = self.sprite.handle
            self.set_clickthrough(self.mode == 'follow')
        self.tower_window()

        self.cv.bind('<ButtonPress-1>', self.on_press)
        self.cv.bind('<B1-Motion>', self.on_motion)
        self.cv.bind('<ButtonRelease-1>', self.on_release)
        for b in P.MENU_BUTTONS: self.cv.bind(f'<ButtonPress-{b}>', self.on_menu)   # 右鍵（Mac 的 Tk 版本不同，鍵號也不同）

        self.bubble = None
        # 首次詢問（只問一次）：先問捷徑和開機啟動，問完才冒說明泡泡，兩個不會同時跳。
        # 有 launch_cmd 才問：Windows 只有 Clawd.exe 有；Mac 的 .pyw 版也有（開機啟動是「python＋這支檔」），所以 Mac 也會問
        self.setup = None; self.setup_at = 0; self.hint_later = False; self.shortcut_job = None
        self.hint_wait = False                       # 說明泡泡等爬出來之後才冒（見 step()）
        can_launch = bool(self.launch_cmd())
        if can_launch and not selftest:
            try: P.autostart_sync(self.launch_cmd())          # 開機啟動開著的話，改成指向現在這個 exe／.pyw（資料夾搬走也不失效）
            except Exception: log(traceback.format_exc())
        if can_launch and not selftest and not self.cfg.get('setup_asked'):
            self.setup_at = time.perf_counter() + SETUP_DELAY
            self.hint_later = not self.cfg.get('hinted')
        elif not self.cfg.get('hinted') and not selftest:
            self.hint_wait = True
        ON_ERROR.append(self.on_error)
        self.last = time.perf_counter()
        if self.burrow:
            if self.fullscreen_hide and fullscreen_app(self.hwnd): self.hide_now()   # 一開就有全螢幕程式：先不出來，等它關掉再爬
            else: self.burrow = ('up', self.last)    # 上面的準備工作花了一點時間，動畫從現在才開始算
        self.by_after = True; P.timer_begin(); self.tick_job = r.after(30, self.tick)

    def save(self):
        if not self.selftest: save_cfg(self.cfg)   # 自我測試時不要蓋掉你的設定

    # ── 視窗 ──
    def apply_size(self):
        base = ([2, 3, 4] if self.mode == 'follow' else [3, 4, 5])[self.size]
        self.S = max(2, round(base * self.f))
        if not self.lw: self.cv.config(width=GW * self.S, height=GH * self.S)
        if self.sprite: self.sprite.resize(GW * self.S, GH * self.S)
        self.last_key = None; self.geom = None; self.bgra = _BGRA(self.S)
        self.make_img()
        self.tower_resize()

    def make_img(self):
        """Tk 圖片輸出用：整個程式只有這一張（換大小時重建），render() 把新畫面複製進去。
        self.img 一定要留著參考：PhotoImage 被 Python 回收時 Tk 的圖也會被刪掉，畫面就空了"""
        if self.sprite or self.lw or not self.hwnd: self.cv.itemconfigure(self.img_item, image=''); self.img = None; return
        self.img = tk.PhotoImage(master=self.root, width=GW * self.S, height=GH * self.S)
        self.cv.itemconfigure(self.img_item, image=self.img)

    def open_output(self, layered=True):
        """選本體的畫面怎麼輸出：layered＝直接把點陣圖交給系統（P.Layered，省 CPU）；不行就用 Tk 圖片＋透明色。
        開程式時叫一次，之後交不出去時再叫一次改用 Tk。兩種不能混用，所以先設好透明色、再開 P.Layered；hwnd 保險起見重新拿"""
        if self.lw: self.lw.close(); self.lw = None
        P.make_transparent(self.root, self.cv, '' if layered else KEY)
        self.root.update_idletasks()
        self.hwnd = P.window_handle(self.cv)
        if layered:
            self.lw = P.open_layered(self.hwnd)
            if not self.lw: self.open_output(False); return
        self.spin_run.clear(); self.make_img()
        self.set_clickthrough(self.mode == 'follow')
        self.last_key = self.geom = None                 # 下一格整張重畫、重設位置

    def set_clickthrough(self, on):
        if self.sprite: self.sprite.set_clickthrough(on)   # 桌寵模式時 sprite_mouse 每格會再依游標位置調整
        else: P.set_pet_style(self.hwnd, on)

    def place(self):
        S = self.S
        x, y = round(self.fx - FEETX * S), round(self.fy - GH * S) + self.spin_off * S
        if self.lw: self.place_layered(x, y); return
        if bool(self.spin_off) != bool(self.placed_off) and not self.sprite:
            self.root.update_idletasks()     # 剛換成／換回自轉的畫法：先讓新畫面上去再移視窗，才不會閃一下
        self.placed_off = self.spin_off
        if self.sprite:
            if (x, y) != self.geom: self.sprite.move(x, y); self.geom = (x, y)
            return
        if self.geom is None:
            self.root.geometry(f'{GW * S}x{GH * S}+{x}+{y}'); self.root.update_idletasks(); self.geom = (x, y)     # 馬上套用，不然會被定時置頂蓋掉、留在舊位置
        elif (x, y) != self.geom:            # Windows：直接叫系統移視窗，比 tkinter 的 geometry 快很多
            P.move_window(self.root, self.hwnd, x, y)
            self.geom = (x, y)

    def place_layered(self, x, y):
        """圖和位置一次交給系統，所以換畫法、換大小都不會閃。這樣移動時 Tk 不知道視窗在哪裡，叫 Tk 改大小一定要連位置一起給，不然會被搬回舊的地方"""
        lw = self.lw
        if (x, y) == self.geom and not lw.dirty: return
        if lw.present(x, y, self.geom is None):
            if self.geom is None:                        # 換了大小：Tk 裡面的畫布也要一樣大，才收得到滑鼠
                w, h = GW * self.S, GH * self.S
                self.cv.config(width=w, height=h); self.root.geometry(f'{w}x{h}+{x}+{y}'); self.root.update_idletasks()
            self.geom = (x, y)
        elif lw.broken(): log('畫面交不出去（UpdateLayeredWindow），改用 Tk 圖片'); self.open_output(False)

    def render(self, pose, now):
        """把整格畫面放大成 BGRA 交給 self.lw；用 Tk 圖片時做成 1 倍大的 PPM 小圖，再用 copy -zoom 整數倍放大複製進 self.img"""
        t0 = time.perf_counter()
        try: self._render(pose, now)
        finally: self.perf[1] += time.perf_counter() - t0

    def _render(self, pose, now):
        # 畫面不會變就連 compose 都跳過：姿勢和上一格一樣，而且沒有隨時間動的東西（Z、愛心、效果、彩虹…）
        pk = None
        if not self.effects and now >= self.rainbow_until and self.last_key is not None and not any(k in pose for k in TIME_KEYS):
            try: pk = (tuple(sorted(pose.items())), self.S)
            except TypeError: pk = None
            if pk is not None and pk == self.last_pose: return
        self.last_pose = pk
        if pose.get('spin') is not None: self._render_spin(pose, now); return
        self.spin_off = 0; self.spin_rows = None
        gr = compose(pose, now, self.effects)
        self.head_top = gr.top
        if now < self.rainbow_until:          # 彩虹模式：把身體顏色換掉
            cmap = rainbow_map(now)
            rows = tuple(tuple(cmap.get(c, c) for c in row) for row in gr.c)
        else:
            rows = tuple(map(tuple, gr.c))
        key = (rows, self.S)
        if key == self.last_key: return
        self.last_key = key
        if self.sprite:                        # Mac：1 倍大的 RGBA 直接交給原生視窗，它自己最近鄰放大
            self.cur_rows = rows
            if len(self.rgba) > 256: self.rgba.clear()     # 彩虹每格有新顏色，太大就清掉
            self.sprite.set_image(GW, GH, rgba_bytes(rows, self.rgba)); return
        if self.lw: self.lw.draw(GW * self.S, GH * self.S, enlarge(rows, self.bgra)); return
        rgb = self.rgb                         # '#rrggbb' → 3 bytes；彩虹每格有新顏色，太大就清掉免得一直長
        if len(rgb) > 256: rgb.clear()
        small = P.photo_from_ppm(tk, self.root, PPM_HEAD + b''.join(map(rgb.__getitem__, chain.from_iterable(rows))), KEY)   # Mac：透明色換成真的透明（alpha）
        # 最近鄰整數倍放大、整塊覆蓋（set），不會混色，透明色維持剛好 KEY
        self.root.tk.call(self.img, 'copy', small, '-zoom', self.S, self.S, '-compositingrule', 'set')

    def _render_spin(self, pose, now):
        """無重力自轉的一格：身體轉 pose['spin']，用實際像素畫好整張圖（不經過 -zoom）"""
        S, ang = self.S, pose['spin']
        gr, ic, self.head_top = compose_spin(pose, now, self.effects)
        self.spin_off = SPIN_DY - pose.get('hop', 0)          # 小跳改成移視窗，才不會跳出畫布
        rows = tuple(map(tuple, gr.c)); badge = tuple(map(tuple, ic.c)) if ic else ()
        cmap = rainbow_map(now) if now < self.rainbow_until else {}
        self.spin_rows = (rows, ang)
        key = ('spin', rows, badge, ang, S, tuple(cmap.values()))
        if key == self.last_key: return
        self.last_key = key
        rects = self.spin_rects.get(rows)
        if rects is None:
            if len(self.spin_rects) > 64: self.spin_rects.clear()
            rects = self.spin_rects[rows] = grid_rects(rows)
        W, H = GW * S, GH * S; bpp = 4 if self.sprite or self.lw else 3
        if len(self.spin_run) > 64: self.spin_run.clear()
        def run(c):
            c = cmap.get(c, c); r = self.spin_run.get((c, S))
            if r is None: r = self.spin_run[(c, S)] = self.bgra[c] * GW if self.lw else (bytes.fromhex(c[1:]) + b'\xff' * (bpp - 3)) * W
            return r
        buf = bytearray(W * H * 4) if bpp == 4 else bytearray(bytes.fromhex(KEY[1:]) * (W * H))
        spin_raster(buf, bpp, S, rects, ang, grid_rects(badge) if badge else (), run)
        if self.sprite: self.sprite.set_image(W, H, bytes(buf)); return   # Mac：圖和視窗一樣大，原生視窗照 1:1 顯示
        if self.lw: self.lw.draw(W, H, buf); return
        big = P.photo_from_ppm(tk, self.root, b'P6 %d %d 255 ' % (W, H) + buf, KEY)
        self.root.tk.call(self.img, 'copy', big, '-compositingrule', 'set')

    def show_hint(self):
        self.show_bubble(t('hint.bubble', key=self.key_name(), alt=P.ALT_NAME))

    def show_bubble(self, text, link=None, life=9.0):
        """Clawd 頭上的說明泡泡（系統字型），點一下或 life 秒後消失。link＝(字, 回呼)：下面多一行可以點的連結"""
        self.close_hint()
        font = P.ui_font(i18n.current())
        b = self.bubble = tk.Toplevel(self.root)
        b.overrideredirect(True); b.attributes('-topmost', True); b.configure(bg='#3a2a22')
        box = tk.Frame(b, bg='#fff6ee'); box.pack(padx=1, pady=1)
        tk.Label(box, text=text, font=(font, 10), bg='#fff6ee', fg='#3a2a22', justify='left',
                 padx=10, pady=6 if not link else 4).pack(anchor='w')
        if link:
            lab, fn = link
            a = tk.Label(box, text='▸ ' + lab, font=(font, 10, 'underline'), bg='#fff6ee', fg='#b5532c', cursor='hand2', padx=10)
            a.pack(anchor='w', pady=(0, 6))
            a.bind('<Button-1>', lambda e: fn())          # 接著 Toplevel 的綁定把泡泡關掉
        b.bind('<Button-1>', lambda e: self.close_hint())
        b.update_idletasks()
        try: P.set_floating(b)
        except Exception: pass
        self.bubble_t = time.perf_counter(); self.bubble_life = life

    def key_name(self):
        """切換模式的熱鍵名稱（settings.json 的 toggle_key，預設 F9），提示泡泡和小屋的字會代入它"""
        return str(self.cfg.get('toggle_key', 'F9')).upper()

    def close_hint(self):
        if self.bubble: self.bubble.destroy(); self.bubble = None

    def update_hint(self, now):
        if not self.bubble: return
        if now - self.bubble_t > self.bubble_life: self.close_hint(); return
        b = self.bubble; b.update_idletasks()
        w, h = b.winfo_width(), b.winfo_height()
        b.geometry(f'+{round(self.fx - w / 2)}+{round(self.fy - 14 * self.S - h - 6 * self.f)}')

    # ── 模式 ──
    def set_mode(self, m):
        if m == self.mode: return
        self.mode = m; self.cfg['mode'] = m; self.save()
        self.stop_zerog(False)                # 飄到一半切模式：無重力結束，切回來時不會接著飄
        self.apply_size()
        self.set_clickthrough(m == 'follow')
        self.held = False; self.press = None; self.m_down = False; self.sleeping = False; self.launch = None     # 蹲到一半切模式：不跳了
        if self.burrow and self.burrow[0] in ('up', 'show'): self.burrow = None   # 爬到一半換模式：直接出來
        self.carry = None
        self.fprev = cursor()                 # 跟隨模式算游標速度用
        now = time.perf_counter()
        if m == 'pet':                        # 放下來：帶著一點跟隨時的速度掉回工作列
            lim = 1500 * self.f
            self.air = True
            self.vx = max(-lim, min(lim, self.fvx * 0.6)); self.vy = max(-lim, min(lim, self.fvy * 0.6))
        self.react('switch', 0.6, 'bang', hop=True)

    def toggle_perch(self):
        self.perch = not self.perch; self.cfg['perch'] = self.perch; self.save()
        self.plats = []; self.plat_t = 0
        if not self.perch and self.on: self.fall_off(0)

    def toggle_perch_flee(self):
        self.perch_flee = not self.perch_flee; self.cfg['perch_flee'] = self.perch_flee; self.save()
        self.fleeing = False

    def toggle_zerog(self):
        self.zerog = not self.zerog; self.cfg['zerog'] = self.zerog; self.save()
        if not self.zerog and self.zerog_until:          # 正在飄就馬上結束、掉下來
            self.stop_zerog()

    def toggle_rainbow(self):
        self.rainbow = not self.rainbow; self.cfg['rainbow'] = self.rainbow; self.save()

    def toggle_roam(self):
        self.roam = not self.roam; self.cfg['roam'] = self.roam; self.save()
        if not self.roam and self.beh == 'roam': self.beh_until = 0     # 正在去別的螢幕就停下來重選

    def toggle_fullscreen_hide(self):
        self.fullscreen_hide = not self.fullscreen_hide; self.cfg['fullscreen_hide'] = self.fullscreen_hide; self.save()

    def start_rainbow(self, now=None):
        """彩虹 RGB 變色幾秒（隨機觸發和小屋按鈕共用）"""
        now = time.perf_counter() if now is None else now
        self.rainbow_until = now + random.uniform(3, 5)

    def start_zerog(self, now=None):
        """無重力 30 秒，往上飄起來（隨機觸發和小屋按鈕共用）"""
        if self.mode != 'pet' or self.held or self.hidden or self.burrow or self.heavy(): return False   # 頭上有小 Clawd 太重了，飄不起來
        now = time.perf_counter() if now is None else now
        if not self.zerog_until: self.spin_w = 0.0            # 已經在飄（又按一次小屋的按鈕）→ 接著現在的轉速
        self.zerog_until = now + 30; self.launch = None
        self.spin_home = None; self.spin_acc = SPIN_SOFT
        self.spin_want = random.choice((-1, 1)) * 2 * math.pi / random.uniform(*SPIN_TURN)
        a = random.uniform(-2.4, -0.7); self.vx, self.vy = math.cos(a) * 90 * self.f, math.sin(a) * 90 * self.f
        return True

    def stop_zerog(self, fall=True):
        """提早結束無重力。fall：恢復重力掉下來（歪著的話在空中很快轉正，見 step_pet）；False：直接回正（躲起來、叫回來、換模式）"""
        self.zerog_until = 0; self.spin_home = None; self.spin_w = 0.0
        if fall: self.air = True; self.vy = 0
        else: self.spin_a = 0.0

    def spin_step(self, now, dt):
        """飄浮中的一格：轉速慢慢追上想要的轉速；最後 SPIN_HOME 秒照計畫剛好轉回正面"""
        left = self.zerog_until - now
        if self.spin_home is None and left <= SPIN_HOME:
            if left > SPIN_HOME - 0.3: self.spin_home = (now, spin_home_plan(self.spin_a, self.spin_w, self.spin_want, left))
            elif not (self.spin_a or self.spin_w): return      # 快結束時才被放開：來不及轉一圈，正正地飄完
        if self.spin_home:
            self.spin_a, self.spin_w = spin_home_at(self.spin_home[1], now - self.spin_home[0]); return
        d = self.spin_want - self.spin_w; lim = self.spin_acc * dt
        self.spin_w += max(-lim, min(lim, d))
        self.spin_a = (self.spin_a + self.spin_w * dt) % (2 * math.pi)

    def spin_bump(self, now):
        """碰到螢幕邊緣：反過來轉，轉速重新隨機。快結束、正在轉回正面時不改"""
        if self.spin_home or now - self.spin_hit < SPIN_HIT_GAP: return
        self.spin_hit = now; self.spin_acc = SPIN_HIT
        d = -1 if self.spin_want > 0 else 1; old = abs(self.spin_want)
        new = 2 * math.pi / random.uniform(*SPIN_TURN)
        if abs(new - old) < 0.05: new = old - 0.1 if old > 0.8 else old + 0.1     # 太接近就看不出有變
        self.spin_want = d * new

    def spin_settle(self, p):
        """這一格沒有在自轉（被拎著、站著、跟隨模式…）→ 角度歸零，不會留到下次"""
        if 'spin' not in p: self.spin_a = self.spin_w = 0.0; self.spin_home = None

    # ── 叫回來、勿擾、出錯跌一跤、恢復預設（小屋、右鍵選單、熱鍵呼叫） ──
    def recall(self):
        """叫 Clawd 回來（Ctrl+Alt+H／小屋按鈕）：不管躲起來、在別的螢幕、跑出畫面、在地洞裡，
        都從主螢幕地板的正中間鑽出來，再揮手打招呼。跟著滑鼠走時它本來就在你旁邊，開心跳一下就好"""
        now = time.perf_counter()
        self.close_menu(); self.close_hint()
        self.dnd_until = 0                                   # 叫它就是要它醒著
        if self.hidden: self.fs_snooze = True                # 前面是全螢幕程式：這次先不躲（全螢幕關掉後恢復正常）
        if self.mode == 'follow':
            if self.hidden: self.come_back(now, *cursor())
            self.sleeping = False; self.react_until = 0; self.react('happy', 1.0, 'heart', hop=True)
            return
        l, t_, r, b = work_area(0, 0)                        # 主螢幕（左上角是 (0, 0) 的那個）
        self.burrow_spot = (None, 0.5, (l + r) / 2)
        self.held = False; self.press = None; self.m_down = False; self.stop_zerog(False); self.launch = None; self.fleeing = False
        self.react_until = 0; self.effects = []; self.rainbow_until = 0
        self.last_cross = now; self.home_mon = None          # 剛回來，先別跑去別的螢幕
        if self.hidden:
            self.come_back(now, *cursor())
        else:
            self.land_at_spot(now); self.burrow = ('up', now)
            self.last_key = None; self.render(burrow_pose('up', 0), now); self.place()
        self.carry = None                                    # 趕路回來，手上不帶東西
        self.recall_wave = True
        self.beh = 'idle'; self.beh_until = now + BURROW_UP + 2

    def after_emerge(self, now):
        """從地洞爬出來之後：如果是被叫回來的，揮手打招呼"""
        if not self.recall_wave: return
        self.recall_wave = False; self.welcome_wake = False
        self.react_until = 0; self.react('welcome', WELCOME_DUR, 'heart')
        self.beh = 'idle'; self.beh_until = now + WELCOME_DUR + 0.5

    def dnd_on(self, now=None):
        """勿擾中嗎"""
        return bool(self.dnd_until) and (time.perf_counter() if now is None else now) < self.dnd_until

    def dnd_left(self):
        """勿擾還剩幾分鐘（無條件進位）；睡到叫醒是 None；沒開是 0"""
        if not self.dnd_on(): return 0
        if self.dnd_until == float('inf'): return None
        return max(1, math.ceil((self.dnd_until - time.perf_counter()) / 60))

    def set_dnd(self, minutes):
        """勿擾 minutes 分鐘（None＝睡到你叫醒）：安靜睡覺、不亂跑，只有 Claude Code 連動和你點它會醒；FPS 用深度待機"""
        now = time.perf_counter()
        self.dnd_until = now + minutes * 60 if minutes else float('inf')
        if self.zerog_until: self.stop_zerog()
        self.react_until = 0; self.effects = []; self.fleeing = False; self.rainbow_until = 0; self.launch = None
        if self.mode == 'pet': self.beh = 'sleep'; self.beh_until = now + 5
        else: self.sleeping = True
        self.calm_t = now - DEEP_IDLE_AFTER                  # 馬上進深度待機

    def end_dnd(self):
        """勿擾結束（時間到、被點、按「叫醒」）：伸個懶腰醒來"""
        if not self.dnd_until: return
        now = time.perf_counter()
        self.dnd_until = 0; self.sleeping = False
        self.last_act = self.calm_t = now
        if self.mode == 'pet': self.beh = 'idle'; self.beh_until = now + STRETCH_DUR + 1.0
        self.react_until = 0; self.react('stretch', STRETCH_DUR)

    def on_error(self):
        """log() 寫了例外：記下來，下一格讓 Clawd 跌一跤（這裡可能在別的執行緒，不能碰 Tk）"""
        self.err_pending = True

    def show_oops(self, now):
        """出錯了：跌一跤＋冒泡泡（附「打開紀錄」）。ERR_QUIET 秒內只吵一次；自我測試、躲起來、勿擾、正在冒別的泡泡時先不演"""
        if self.selftest or now - self.err_t < ERR_QUIET: self.err_pending = False; return
        if self.hidden or self.burrow or self.bubble or self.setup or self.dnd_on(now): return
        self.err_pending = False; self.err_t = now
        if self.mode == 'pet' and self.beh == 'sleep': self.beh = 'idle'; self.beh_until = now + TRIP_DUR + 0.5
        self.sleeping = False
        self.react_until = 0; self.react('trip', TRIP_DUR)
        self.show_bubble(t('err.bubble'), (t('err.open'), self.open_log), ERR_BUBBLE_SHOW)

    def open_log(self):
        """打開 error.log（沒有的話打開它所在的資料夾）"""
        try: P.open_path(LOG_PATH if os.path.exists(LOG_PATH) else HERE)
        except Exception: pass

    def toggle_battery_saver(self):
        self.cfg['battery_saver'] = not self.cfg.get('battery_saver', True); self.save()

    def reset_defaults(self):
        """小屋「全部恢復預設」：開關、大小、模式、FPS、省電回到 DEFAULTS。語言、切換鍵、首次詢問／提示泡泡的紀錄保留；
        開機啟動和桌面捷徑是系統的狀態，不在 settings.json 裡，也不動"""
        for attr in ('perch', 'perch_flee', 'roam', 'fullscreen_hide', 'rainbow', 'zerog'):
            if bool(getattr(self, attr)) != DEFAULTS[attr]: getattr(self, 'toggle_' + attr)()
        if self.size != DEFAULTS['size']: self.set_size(DEFAULTS['size'])
        if self.mode != DEFAULTS['mode']: self.set_mode(DEFAULTS['mode'])
        for k in list(self.cfg):
            if k not in DEFAULTS: self.cfg.pop(k)            # 手動加的進階鍵（例如 cross_cooldown）也拿掉
        for k, v in DEFAULTS.items():
            if k not in RESET_KEEP: self.cfg[k] = v
        self.save()
        self.react_until = 0; self.react('happy', 1.2, 'heart', hop=True)

    def open_house(self):
        """打開設定視窗「Clawd 小屋」；已經開著就叫到前面，不會開第二個"""
        import clawd_house
        if self.house is None: self.house = clawd_house.House(self)
        self.house.show()

    # ── 系統：開機自動啟動、桌面捷徑、FPS、Claude Code 連動狀態（小屋「系統」頁和首次詢問呼叫；系統相關的事在平台層） ──
    def launch_cmd(self):
        """開機啟動和捷徑要執行的東西；Windows 只有 Clawd.exe 有（.pyw 版是 None，小屋顯示不能用）"""
        return P.launch_cmd(os.path.abspath(__file__))

    def autostart_on(self):
        """系統現在的設定（登錄檔／LaunchAgent），不看 settings.json；在工作管理員關掉的也算關"""
        try: return bool(P.autostart_enabled())
        except Exception: return False

    def set_autostart(self, on):
        cmd = self.launch_cmd()
        if not cmd: return False
        try: return P.autostart_set(on, cmd)
        except Exception: log(traceback.format_exc()); return False

    def toggle_autostart(self):
        if self.set_autostart(not self.autostart_on()) and self.autostart_on(): self.react('happy', 1.0, 'heart')

    def shortcut_state(self):
        """桌面捷徑：'unsupported'／'busy'（建立中）／'exists'／'fail'（剛剛沒建成）／'none'"""
        if not P.HAS_SHORTCUT or not self.launch_cmd(): return 'unsupported'
        if self.shortcut_job == 'busy': return 'busy'
        try:
            if P.shortcut_exists(): return 'exists'
        except Exception: pass
        return 'fail' if self.shortcut_job == 'fail' else 'none'

    def make_shortcut(self):
        """在背景建立桌面捷徑（PowerShell 要一兩秒，不卡畫面）；做好了 Clawd 開心一下（在 tick 裡看 shortcut_job）"""
        cmd = self.launch_cmd()
        if not cmd or not P.HAS_SHORTCUT or self.shortcut_job == 'busy': return
        self.shortcut_job = 'busy'
        def work():
            try: ok = P.shortcut_create(cmd)
            except Exception: log(traceback.format_exc()); ok = False
            self.shortcut_job = 'ok' if ok else 'fail'
        threading.Thread(target=work, daemon=True).start()

    def set_fps(self, key, v):
        """小屋選 FPS（key＝'fps' 移動時／'idle_fps' 待機時）；tick 每格都讀 cfg，馬上生效"""
        self.cfg[key] = int(v); self.save()

    def cc_link_state(self):
        """Claude Code 插件的狀態檔：'live'（CC_LINK_FRESH 秒內有更新）／'old'（有檔案但很久沒動）／'none'（沒有檔案）"""
        try: age = time.time() - os.stat(CC_PATH).st_mtime
        except OSError: return 'none'
        return 'live' if age <= CC_LINK_FRESH else 'old'

    def copy_install(self, step=0):
        """把插件安裝指令的第 step 行（CC_INSTALL）放進剪貼簿，Clawd 開心一下。
        一次只放一行：第 2 行 /plugin install 會打開詳細畫面，兩行一起貼的話第 2 行會被吃掉"""
        text = CC_INSTALL[step]
        try: ok = P.copy_text(text, self.hwnd)
        except Exception: log(traceback.format_exc()); ok = False
        if not ok:                                   # 備援：Tk 的剪貼簿（Clawd 開著時一定貼得出來）
            try: self.root.clipboard_clear(); self.root.clipboard_append(text); ok = True
            except Exception: ok = False
        if ok: self.react('happy', 1.0, 'heart')
        return ok

    def open_setup(self):
        """首次詢問的像素對話框（clawd_house.SetupDialog）"""
        import clawd_house
        try: self.setup = clawd_house.SetupDialog(self.root, self.setup_done, near=(self.fx, self.fy))
        except Exception: log(traceback.format_exc()); self.setup_done(False, False)

    def setup_done(self, shortcut, autostart):
        """首次詢問按了「好」或「之後再說」（都算問過）：照勾的做，接著冒原本的說明泡泡"""
        self.setup = None
        self.cfg['setup_asked'] = True; self.save()
        if shortcut: self.make_shortcut()
        if autostart: self.set_autostart(True)
        if shortcut or autostart: self.react('happy', 1.0, 'heart')
        if self.hint_later and self.alive:
            self.hint_later = False; self.show_hint(); self.cfg['hinted'] = True; self.save()

    def fall_off(self, vx):
        self.on = None; self.on_rect = None; self.on_seg = None; self.fleeing = False
        self.air = True; self.vx = vx; self.vy = 0

    def set_size(self, s):
        self.size = s; self.cfg['size'] = s; self.save(); self.apply_size()

    def set_lang(self, code):
        """換介面語言（小屋的語言頁呼叫）：小屋馬上重畫，右鍵選單下次打開就是新語言"""
        self.cfg['lang'] = i18n.set_lang(code); self.save()
        self.close_menu()
        if self.house: self.house.last_key = None; self.house.render()

    # ── 反應動畫：一次只播一個，播完才接受下一個 ──
    # 「點一下跳一下」是最輕的反應，可以被其他反應蓋掉（不然連點兩下的愛心會被擋掉）
    def react(self, kind, dur, fx=None, hop=False):
        now = time.perf_counter()
        if kind not in HEARTS + LIGHT: self.stop_hearts()   # 暈、嚇到、生氣…：取代愛心
        if now < self.react_until and self.react_kind != 'click':
            if kind == self.react_kind == 'pet': self.react_until = now + dur   # 一直摸就一直開心
            return False
        self.react_kind, self.react_until, self.react_t0 = kind, now + dur, now
        self.effects = [(fx, now)] if fx else []
        if hop: self.hop_t = now
        return True

    def stop_hearts(self):
        """不冒愛心了，摸摸也從頭算：要重新摸夠才會再冒"""
        self.pet_meter = 0.0
        if self.react_kind in HEARTS: self.react_until = 0; self.effects = []; self.react_kind = None

    def check_hearts(self, now):
        """每格一次：冒愛心時發生別的事（下面任何一項剛開始，或模式、Claude 連動狀態變了）就停。
        busy 期間摸摸也不累積：被拎著、在空中時游標本來就在身上，不是在摸"""
        busy = (self.held, self.air, bool(self.launch), bool(self.zerog_until), bool(self.burrow), self.hidden, self.fleeing, self.menu is not None)
        flags = busy + (now < self.cc_oops_until,); talk = (self.mode, self.cc_state)
        if talk != self.heart_talk or any(b and not a for a, b in zip(self.heart_flags, flags)): self.stop_hearts()
        elif any(busy): self.pet_meter = 0.0
        self.heart_flags, self.heart_talk = flags, talk

    def welcome(self, now):
        """你離開很久又回來了 → 揮手。飄著、在空中、被拎著、準備起跳時不觸發；睡著的先醒來"""
        if self.held or self.zerog_until or self.launch or self.hidden or self.burrow or self.dnd_on(now): return
        if self.mode == 'pet' and self.air: return
        wake = self.beh == 'sleep' if self.mode == 'pet' else self.sleeping
        self.react_until = 0
        if not self.react('welcome', WELCOME_DUR, None if wake else 'heart'): return
        self.welcome_wake = wake
        if wake: self.sleeping = False
        if self.mode == 'pet': self.beh = 'idle'; self.beh_until = max(self.beh_until, now + WELCOME_DUR + 0.5)

    def reaction(self, now):
        return self.react_kind if now < self.react_until else None

    def reaction_pose(self, p, kind):
        if kind == 'dizzy': p.update(eyes='x', stars=True, al=1, ar=1); return True
        if kind == 'startle': p.update(startle_pose(time.perf_counter() - self.react_t0)); return True
        if kind in ('happy', 'pet'): p.update(eyes='happy', blush=True, hearts=(kind == 'pet')); return True
        if kind == 'huff': self.huff_pose(p); return True
        if kind == 'welcome': self.welcome_pose(p); return True
        if kind == 'huh': p.update(eyes='open', lx=0, ly=-1, ar=scratch_arm(time.perf_counter())); return True
        if kind == 'stretch': self.stretch_pose(p); return True
        if kind == 'trip': self.trip_pose(p); return True
        return False          # click / q / switch：只有跳一下或頭上的符號，身體照原本狀態

    def huff_pose(self, p):
        """生氣：面對你瞇眼冒 💢 → 背對你賭氣 → 轉回來斜眼看一下。被戳時瞥你一眼再背回去（不會重新計時）"""
        now = time.perf_counter(); t = now - self.react_t0
        if t < HUFF_FRONT:
            sh = int(t * 14) % 2
            p.update(eyes='squint', anger=2 if int(t * 6) % 2 else 1, al=-2 + sh, ar=-2 + (1 - sh))
        elif t < HUFF_DUR - HUFF_TURN:
            if now - self.huff_poke < 0.35:
                p.update(eyes='squint', anger=2, al=-3, ar=-3)
            else:
                p.update(eyes='none', anger=1 if int(now * 2.5) % 2 else 0, al=1, ar=1)
        else:
            p.update(eyes='half', lx=self.face, al=0, ar=0)

    def welcome_pose(self, p):
        """歡迎你回來：睡著的先伸懶腰醒來，然後開心地揮手（前兩下邊揮邊小跳）"""
        t = time.perf_counter() - self.react_t0
        if self.welcome_wake and t < WELCOME_WAKE:
            p.update(eyes='half' if t > WELCOME_WAKE * 0.5 else 'closed', al=-3, ar=-3, stretch=1)
        else:
            t -= WELCOME_WAKE if self.welcome_wake else 0
            p.update(eyes='happy', blush=True, lx=0, ar=wave_arm(t, WAVE_REST))
            if t < WAVE_T * 2:                       # 前兩下邊揮邊開心小跳，另一隻手也舉起來
                u = t % WAVE_T / WAVE_T
                p['al'] = -2
                if u < 0.75: p['hop'] = round(math.sin(math.pi * u / 0.75) * 3)
                else: p['squash'] = 1

    def stretch_pose(self, p):
        """勿擾結束：坐著閉眼伸懶腰 → 站起來半睜眼再伸一下 → 睜開眼開心小跳"""
        t = time.perf_counter() - self.react_t0
        if t < 0.7: p.update(sit=True, eyes='closed', al=-3, ar=-3, stretch=1)
        elif t < 1.3: p.update(eyes='half', al=-4, ar=-4, stretch=1, lx=0)
        else: p.update(eyes='happy', al=-1, ar=-1, hop=1 if t < 1.45 else 0)

    def trip_pose(self, p):
        """出錯了：絆一下（大眼、手舉高、跳起來）→ 啪一聲趴扁 → 轉圈圈的星星、冒汗 → 不好意思地瞇眼臉紅"""
        t = time.perf_counter() - self.react_t0
        if t < 0.25: p.update(eyes='wide', al=-3, ar=-3, hop=2)
        elif t < 0.5: p.update(eyes='x', al=2, ar=2, squash=1)
        elif t < TRIP_DUR - 0.5: p.update(eyes='x', stars=True, al=1, ar=1, sweat=True)
        else: p.update(eyes='squint', blush=True, al=0, ar=-2)

    def quit(self):
        if not self.alive: return
        self.alive = False
        if self.tick_job:
            try: self.root.after_cancel(self.tick_job)
            except Exception: pass
            self.tick_job = None
        self.save()
        try: self.hk.stop()
        except Exception: pass
        try: self.combos.stop()
        except Exception: pass
        try: P.timer_end()
        except Exception: pass
        for lw in (self.lw, self.tw_lw):
            if lw: lw.close()
        self.lw = self.tw_lw = None
        self.root.destroy()

    def menu_items(self):
        """右鍵選單的內容（像素選單和原生備援共用；--selftest 也拿來檢查字表）"""
        return [('item', t('menu.open_house'), 'house', self.open_house),     # 模式和各種開關都在小屋裡
                ('sep',),
                ('sub', t('menu.size'), 'size', [('item', t(k), None, (lambda i=i: self.set_size(i)), self.size == i)
                                                 for i, k in enumerate(SIZE_KEYS)]),
                self.dnd_menu_item(),
                ('sep',),
                ('item', t('menu.quit'), 'bye', self.quit)]

    def dnd_menu_item(self):
        """右鍵選單的勿擾：沒開時是子選單（30 分／60 分／睡到叫醒），開著時變成「叫醒我」"""
        if self.dnd_on(): return ('item', t('menu.wake'), 'sun', self.end_dnd)
        return ('sub', t('menu.dnd'), 'moon', [('item', t(DND_MENU_KEYS[m]), None, (lambda m=m: self.set_dnd(m))) for m in DND_CHOICES])

    def close_menu(self):
        if self.menu: self.menu.close()

    def _menu_closed(self, m):
        if self.menu is m: self.menu = None

    def on_menu(self, e):
        """右鍵：像素選單（pixel_ui.PixelMenu）；建不起來就退回原生 tk.Menu，錯誤寫進 error.log"""
        if self.mode != 'pet': return
        self.close_menu()
        try:
            import pixel_ui
            self.menu = pixel_ui.PixelMenu(self.root, self.menu_items(), e.x_root, e.y_root, on_close=self._menu_closed,
                                           close_if=lambda: self.mode != 'pet' or self.hidden or not self.alive)
        except Exception:
            log('像素選單失敗，改用原生選單\n' + traceback.format_exc())
            try:
                if self.menu: self.menu.close()
            except Exception: pass
            self.menu = None
            self.native_menu(e)

    def native_menu(self, e):
        """備援：原生 tk.Menu（像素選單出錯時才用）"""
        m = tk.Menu(self.root, tearoff=0, font=(P.ui_font(i18n.current()), 10))
        m.add_command(label='　' + t('menu.open_house'), command=self.open_house)   # 模式和各種開關都在小屋裡
        m.add_separator()
        for i, k in enumerate(SIZE_KEYS):
            m.add_command(label=('✓ ' if self.size == i else '　') + t('menu.size_item', name=t(k)), command=lambda i=i: self.set_size(i))
        it = self.dnd_menu_item()
        if it[0] == 'item': m.add_command(label='　' + it[1], command=it[3])
        else:
            for s_ in it[3]: m.add_command(label='　' + s_[1], command=s_[3])
        m.add_separator()
        m.add_command(label='　' + t('menu.quit'), command=self.quit)
        if not self.sprite: P.focus_window(self.hwnd)    # Mac 的系統選單不用先拿焦點
        m.tk_popup(e.x_root, e.y_root)

    # ── 桌寵模式的滑鼠操作 ──
    def sprite_hit(self, cx, cy):
        """游標在 Clawd 畫出來的像素上嗎（含旁邊 1 格，比較好點）"""
        if not self.geom: return False
        if self.spin_rows:                               # 自轉中：把游標轉回正面的座標再查
            rows, ang = self.spin_rows; c, s = math.cos(ang), math.sin(ang)
            dx, dy = (cx - self.geom[0]) / self.S - SPIN_CX, (cy - self.geom[1]) / self.S - SPIN_CY
            gx, gy = math.floor(c * dx + s * dy + SPIN_CX), math.floor(c * dy - s * dx + SPIN_CY)
            return any(rows[y][x] for y in range(max(0, gy - 1), min(GH, gy + 2)) for x in range(max(0, gx - 1), min(GW, gx + 2)))
        if not self.cur_rows: return False
        gx, gy = math.floor((cx - self.geom[0]) / self.S), math.floor((cy - self.geom[1]) / self.S)
        for yy in range(gy - 1, gy + 2):
            if 0 <= yy < GH:
                row = self.cur_rows[yy]
                for xx in range(gx - 1, gx + 2):
                    if 0 <= xx < GW and row[xx] and row[xx] != KEY: return True
        return False

    def sprite_mouse(self, cx, cy):
        """Mac：原生視窗收不到 Tk 事件，改成每格輪詢滑鼠，照 Windows 版的 on_press／on_motion／on_release／on_menu 走。
        游標在 Clawd 身上才接收點擊（不然點擊穿透到後面的視窗）；在身上按下去之後一直接收到放開為止"""
        lb_raw, rb_raw = key_down(1), key_down(2)
        ctrl_click = lb_raw and not self.m_lb and not self.m_down and key_down(0x11)
        rb = rb_raw or ctrl_click
        on_menu = bool(self.menu and not self.menu.closed and self.menu.contains_screen(cx, cy))
        hit = self.mode == 'pet' and not on_menu and self.sprite_hit(cx, cy)   # 選單蓋在 Clawd 身上時，點的是選單
        self.sprite.set_clickthrough(not (hit or self.m_down))
        if lb_raw and not self.m_lb and not ctrl_click and hit:
            self.m_down = True; self.on_press(None)
        elif lb_raw and self.m_down:
            self.on_motion(None)
        elif not lb_raw and self.m_down:
            self.m_down = False; self.on_release(None)
        if rb and not self.m_rb and hit: self.on_menu(_At(cx, cy))
        self.m_lb, self.m_rb = lb_raw, rb

    def on_press(self, e):
        self.wake()
        self.close_menu()                                # 本體是 NOACTIVATE，按它不會讓選單失去焦點，要自己關
        if self.mode != 'pet': return
        if self.burrow:
            if self.burrow[0] != 'show': return          # 鑽下去／爬出來的動畫期間不能拎；展示小東西時可以
            self.burrow = None; self.carry = None; self.effects = []     # 按下去 → 中斷展示
            self.beh = 'idle'; self.beh_until = time.perf_counter() + 1.0
        cx, cy = cursor()
        self.press = (cx, cy, time.perf_counter())
        self.grab = (cx - self.fx, cy - self.fy)
        self.hist = []

    def on_motion(self, e):
        if self.mode != 'pet' or not self.press: return
        cx, cy = cursor()
        if not self.held and math.hypot(cx - self.press[0], cy - self.press[1]) > 5 * self.f:
            self.wake(); self.held = True; self.held_t = time.perf_counter(); self.sleeping = False
            self.on = None; self.launch = None
            self.react_until = 0; self.effects = []      # 被抓起來 → 原本的反應直接結束，換成被抓的動作

    def on_release(self, e):
        if self.mode != 'pet' or not self.press: return
        self.wake(); now = time.perf_counter()
        if self.held:
            self.held = False
            h = [p for p in self.hist if now - p[0] < 0.1]
            if len(h) >= 2 and h[-1][0] > h[0][0]:
                dt = h[-1][0] - h[0][0]
                lim = 3500 * self.f
                self.vx = max(-lim, min(lim, (h[-1][1] - h[0][1]) / dt))
                self.vy = max(-lim, min(lim, (h[-1][2] - h[0][2]) / dt))
            else:
                self.vx = self.vy = 0
            self.air = True
        else:
            if self.reaction(now) == 'huff':
                self.huff_poke = now; self.hop_t = now          # 生氣中被戳：只是瞥一眼，不重新計時
            elif self.dnd_on(now):
                self.end_dnd()                                  # 勿擾中被點：提早醒來伸懶腰
            else:
                self.pokes = [t for t in self.pokes if now - t < POKE_WINDOW] + [now]
                if len(self.pokes) >= POKE_COUNT:               # 戳太多下 → 生氣
                    self.pokes = []; self.react_until = 0
                    self.react('huff', HUFF_DUR, hop=True)
                elif self.beh == 'sleep':
                    self.react('startle', STARTLE_DUR, 'bang')
                else:
                    self.react('happy', 1.2, 'heart', hop=True)
            self.beh = 'idle'; self.beh_until = now + 1.5
        self.press = None

    # ── 每一格 ──
    def tick(self):
        if not self.alive: return
        t0 = time.perf_counter(); self.px_v = 0.0      # px_v 只有正在走路的那一格會設；切模式、鑽地時不能留著，不然動畫會變慢
        try:
            self.step()
        except Exception:
            self.errors += 1
            log(traceback.format_exc())
            if self.selftest: self.quit(); return
        self.perf[0] += time.perf_counter() - t0; self.perf[2] += 1     # 效能量測（--selftest 印出來）：step 總時間、格數
        if not self.alive: return
        if self.hidden:                      # 躲起來時慢慢檢查就好，不吃效能
            self.schedule(0.2); return
        self.frames += 1
        fps = max(1, self.target_fps())
        bw = BUSYWAIT_FAST if fps > 30 else BUSYWAIT_IDLE
        if bw != getattr(self, 'busywait', None):
            self.busywait = bw
            try: _tkinter.setbusywaitinterval(bw)
            except Exception: pass
        period = 1.0 / fps
        now = time.perf_counter()
        prev = getattr(self, 'next_frame', now) if self.vb_ideal is None else self.vb_ideal; self.vb_ideal = None
        self.next_frame = max(prev + period, now)   # 用累計的時間點排程，速率才會準
        sec = self.next_frame - now
        if self.px_v:                            # 走路一秒只移動四十幾個像素：睡到下一個像素該動的時候，中間的格子畫面一模一樣
            x = self.fx - FEETX * self.S; d = (round(x) + 0.5 - x) if self.px_v > 0 else (x - round(x) + 0.5)
            px = d / abs(self.px_v) + 0.0003 - (now - self.last)
            if px > sec: self.next_frame = now + px; sec = px
        elif self.fast and not self.by_after:
            self.next_frame = self.vsync(now, self.next_frame, period); sec = max(0, self.next_frame - now)
        self.schedule(sec)

    def vsync(self, now, t, period):
        """把下一格的時間 t 對準螢幕更新的節拍（每次更新後 VSYNC_AT 個間隔）。不對準的話，移動的時間點會在更新前後飄，
        同一個位置有時停 1 次更新、有時停 3 次，丟出去、掉落時看起來像 lag。FPS 不能整除螢幕更新率時只能盡量接近"""
        if now - self.vb_t > 1: self.vb_t = now; self.vb = P.vblank() if hasattr(P, 'vblank') else None
        if not self.vb: return t
        v, T = self.vb; k = period / T; n = max(1, round(k)); base = v + VSYNC_AT * T
        if abs(k - n) < 0.03:                    # 整除：固定每 n 次更新動一次（從這一格所在的節拍往後數，不會累積誤差）
            t = base + (round((t - period - base) / T) + n) * T
            while t <= now: t += T
            return t
        s = base + round((t - base) / T) * T     # 不整除：時間照原本的速率累計（vb_ideal），只把醒來的時間對齊
        self.vb_ideal = t
        return s if s > now else s + T

    def wake(self):
        """有人點它／按熱鍵：不等下一格，馬上反應"""
        if self.ft and self.ft.ok and not self.by_after: self.next_frame = 0; self.ft.wake()

    def schedule(self, sec):
        """排下一格。平常用高解析度計時器；有別的 after 在等（小屋、選單開著）就照舊用 Tk 的 after（拖小屋標題列時系統會卡在自己的迴圈，只有 after 還會跑）"""
        ft = self.ft
        if ft and ft.ok and not self.root.tk.call('after', 'info'):
            if self.by_after: self.by_after = False; P.timer_end()
            self.tick_job = None
            ft.arm(sec)
        else:
            if not self.by_after: self.by_after = True; P.timer_begin()
            self.tick_job = self.root.after(max(1, int(sec * 1000)), self.tick)

    def mainloop(self):
        ft, tk_ = self.ft, self.root.tk
        if not (ft and ft.ok): self.root.mainloop(); return
        DW = _tkinter.DONT_WAIT
        while self.alive:
            if self.by_after: tk_.dooneevent(0); continue
            if ft.wait(10 if tk_.call('after', 'info') else 0xFFFFFFFF): self.tick()
            while self.alive and tk_.dooneevent(DW): pass

    def target_fps(self):
        """這一格之後要用幾 FPS：在移動 → fps（預設 60）；待機（坐著、睡覺、發呆）→ idle_fps（30），小屋「系統」頁可選。
        用電池而且開著省電 → 上限 BATTERY_FPS／BATTERY_IDLE_FPS；睡著沒動靜一陣子 → 深度待機 DEEP_IDLE_FPS"""
        try: fps = int(self.cfg.get('fps', 60)) if self.fast else int(self.cfg.get('idle_fps', 30))
        except (TypeError, ValueError): fps = 60 if self.fast else 30
        if self.battery and self.cfg.get('battery_saver', True):
            fps = min(fps, BATTERY_FPS if self.fast else BATTERY_IDLE_FPS)
        if self.deep and not self.fast: fps = min(fps, DEEP_IDLE_FPS)
        elif self.calm_idle and not self.fast: fps = min(fps, CALM_FPS)
        return max(1, fps)

    def asleep(self):
        """現在是睡著的樣子嗎（桌寵：在地上睡覺；跟隨：打瞌睡）"""
        if self.mode == 'pet': return self.beh == 'sleep' and not (self.air or self.held or self.zerog_until or self.launch)
        return self.sleeping

    def update_calm(self, now, cx, cy):
        """深度待機：睡著（或勿擾）、沒有反應、沒有連動、沒有小 Clawd 塔、游標不在附近，維持 DEEP_IDLE_AFTER 秒以上。
        一有動靜就把 calm_t 拉到現在，下一格起回到正常 FPS"""
        near = math.hypot(cx - self.fx, cy - (self.fy - 6 * self.S)) < DEEP_WAKE_DIST * self.f
        quiet = (self.asleep() and not self.fast and not self.reaction(now) and not self.cc_state and not self.tw_shown
                 and now >= self.cc_oops_until and now >= self.rainbow_until and not self.bubble and not self.err_pending
                 and (not near or self.dnd_on(now)))           # 勿擾時游標靠近也不理
        if not quiet: self.calm_t = now
        self.deep = now - self.calm_t >= DEEP_IDLE_AFTER
        # 醒著但什麼都沒在動（沒眨眼、沒小動作、游標停著）→ CALM_FPS
        self.calm_idle = (self.mode == 'pet' and self.beh in ('idle', 'sit') and not self.fast and not self.fidget and now >= self.blink_until
                          and now - max(self.last_move, self.last_act) > CALM_AFTER and not self.reaction(now) and not self.cc_state
                          and not self.tw_shown and now >= self.cc_oops_until and not self.bubble and self.menu is None
                          and not (key_down(0x11) and key_down(0x12)))      # 按著 Ctrl+Alt：組合鍵是輪詢的，太慢會漏掉

    def poll_power(self, now):
        """每 POWER_POLL 秒問一次有沒有插電（Windows：GetSystemPowerStatus；Mac：IOKit；沒有電池是 None＝當作插電）"""
        if now - self.power_t < POWER_POLL: return
        self.power_t = now
        try: self.battery = P.on_battery()
        except Exception: self.battery = None

    def step(self):
        now = time.perf_counter()
        dt = max(0.001, min(0.1, now - self.last)); self.last = now
        cx, cy = cursor()
        f = self.f

        # 有全螢幕程式（遊戲、影片）在前面 → 先躲起來，不打擾你
        if now - self.fs_check_t > 0.5:
            self.fs_check_t = now
            fs = self.fullscreen_hide and fullscreen_app(self.hwnd)   # 關掉「全螢幕時躲起來」就當作沒有全螢幕
            if self.fs_snooze:                                         # 你在全螢幕時叫它回來：這次全螢幕結束前不再躲
                if not fs: self.fs_snooze = False
                fs = False
            if fs and not self.hidden and not (self.burrow and self.burrow[0] == 'down'):
                self.close_hint(); self.press = None
                standing = self.mode == 'pet' and not (self.held or self.zerog_until or self.air or self.launch)
                self.remember_spot()
                if standing: self.burrow = ('down', now)      # 站著 → 原地鑽下去，鑽完才真的隱藏
                else: self.hide_now()                          # 被拎著、飄著、在空中、跟隨模式 → 直接躲
            elif not fs and self.hidden:
                self.come_back(now, cx, cy)
        # 叫回來（Ctrl+Alt+H）：躲起來、鑽地途中也要聽得到，所以放在最前面
        if self.combo_hit(RECALL_VK): self.recall(); now = time.perf_counter()
        self.check_hearts(now)
        if self.hidden: self.in_t = now; return                  # 躲起來的時間不算「離開」，回來不會誤觸歡迎
        if self.sprite: self.sprite_mouse(cx, cy)
        if self.burrow:
            self.in_t = now
            if self.step_burrow(now, cx, cy): return

        self.cc_poll(now)
        self.poll_power(now)
        if self.dnd_until and now >= self.dnd_until: self.end_dnd()      # 勿擾時間到：自己醒來伸懶腰
        if self.err_pending: self.show_oops(now)

        # 熱鍵
        for vk, act in ((0x43, 'toggle'), (0x51, 'quit')):
            if self.combo_hit(vk):
                if act == 'toggle': self.set_mode('follow' if self.mode == 'pet' else 'pet')
                else: self.quit(); return

        # 你正在做什麼？
        dist = math.hypot(cx - self.prev_c[0], cy - self.prev_c[1])
        moved = dist > 0
        self.cvx = (cx - self.prev_c[0]) / dt
        self.cspeed = self.cspeed * 0.6 + 0.4 * dist / dt
        self.prev_c = (cx, cy)
        li = last_input_tick(); input_changed = li != self.prev_li; self.prev_li = li
        lb, rb = key_down(1), key_down(2)
        if moved: self.last_move = now
        if moved or input_changed:
            self.last_act = now
            gap, self.in_t = now - self.in_t, now
            if gap >= WELCOME_IDLE: self.welcome(now)          # 離開很久後第一次動 → 歡迎回來
        click = lb and not self.prev_lb
        rclick = rb and not self.prev_rb
        # F9（切換鍵）→ 放下來／跟著走。註冊失敗（被別的程式佔走）時改用輪詢
        toggle = False
        if self.hk.ok:
            if self.hk.pressed: self.hk.pressed = False; toggle = True
        else:
            down = key_down(self.toggle_vk); toggle = down and not self.prev_toggle; self.prev_toggle = down
        if toggle: self.set_mode('pet' if self.mode == 'follow' else 'follow')
        self.prev_lb, self.prev_rb = lb, rb

        # 甩滑鼠偵測（左右快速來回）
        shaking_ok = (self.mode == 'follow' and not self.dnd_on(now)) or self.held
        if shaking_ok and abs(self.cvx) > 900 * f:
            sgn = 1 if self.cvx > 0 else -1
            if self.last_sgn and sgn != self.last_sgn: self.reversals.append(now)
            self.last_sgn = sgn
        self.reversals = [t for t in self.reversals if now - t < 1.2]
        if len(self.reversals) >= 4:
            self.react('dizzy', 2.5); self.reversals = []

        if now > self.next_blink:
            self.blink_until = now + 0.12; self.next_blink = now + random.uniform(2.5, 5.5)

        if self.mode == 'follow':
            p = self.step_follow(now, dt, cx, cy, moved, input_changed, click, rclick, lb)
        else:
            p = self.step_pet(now, dt, cx, cy, dist, lb)

        self.spin_settle(p)
        self.cc_overlay(p, now)

        # 共用：點擊跳一下、落地壓扁、眨眼
        u = (now - self.hop_t) / 0.35
        if 0 <= u < 1 and not p.get('sit'): p['hop'] = round(math.sin(math.pi * u) * 3)
        elif 1 <= u < 1.3: p['squash'] = 1
        elif not self.held and now - self.squash_t < LAND_MAX: self.land_overlay(p, now)
        if p.get('eyes', 'open') == 'open' and now < self.blink_until: p['eyes'] = 'closed'

        if not self.reaction(now): self.effects = []
        if self.dnd_on(now): p['moon'] = True   # 勿擾中：頭上一彎小月亮
        self.render(p, now)
        self.place()
        self.tower_step(now, p)
        self.update_hint(now)
        self.update_calm(now, cx, cy)
        # 爬出來、舉著小東西的時候走不到這裡，所以首次詢問和說明泡泡都會等它演完（或被打斷）才出現
        if self.setup_at and now >= self.setup_at: self.setup_at = 0; self.open_setup()
        if self.hint_wait: self.hint_wait = False; self.show_hint(); self.cfg['hinted'] = True; self.save()
        if self.shortcut_job == 'ok': self.shortcut_job = None; self.react('happy', 1.0, 'heart')   # 背景建好捷徑了
        if now - self.topmost_t > 2:
            self.topmost_t = now
            P.keep_on_top(self.hwnd)
            if self.tw_shown: P.keep_on_top(self.tw_hwnd)   # 塔要在本體上面

    def land_overlay(self, p, now):
        """落地的壓扁、灰塵、回彈疊在現在的姿勢上（頭上的塔看頭頂的位置，會跟著一起下沉）"""
        t = now - self.squash_t
        q = land_pose(t, self.land_lv)
        if self.reaction(now) or p.get('sit'): q.pop('eyes', None)   # 頭暈的 ×× 眼、打字的眼睛不要蓋掉
        if 'squash' in q: p.pop('stretch', None)
        if self.air and 'squash' in q: p.update(al=0, ar=0)          # 還在小彈跳：不要一格舉手一格放下
        p.update(q)

    # ── 全螢幕躲起來：鑽進地板、之後從同一處爬出來 ──
    def remember_spot(self):
        rc = self.on_rect if self.on and not (self.air or self.held or self.zerog_until) else None
        frac = (self.fx - rc[0]) / max(1, rc[2] - rc[0]) if rc else 0.5
        self.burrow_spot = (self.on if rc else None, frac, self.fx)

    def combo_hit(self, vk):
        """Ctrl+Alt+vk 剛按下去嗎（每格問一次）。Mac：全域熱鍵（P.ComboHotkeys）；Windows 或沒註冊成功：輪詢按鍵狀態，按下的那一格算一次"""
        hit = self.combos.take(vk)
        if hit is not None: return hit
        down = key_down(0x11) and key_down(0x12) and key_down(vk)
        hit = down and not self.prev_hot.get(vk)
        self.prev_hot[vk] = down
        return hit

    def hide_now(self):
        self.hidden = True; self.burrow = None; self.carry = None; self.effects = []; self.held = False; self.press = None
        self.stop_zerog(False); self.launch = None; self.fleeing = False; self.vx = self.vy = 0
        self.hk.enable(False)
        if self.sprite: self.sprite.hide(); self.m_down = False
        else: self.root.withdraw()
        self.tower_hide()

    def land_at_spot(self, now):
        """回來時站哪裡：原本的視窗還在、那段上緣看得到 → 按相對位置站回去；否則站所在螢幕的地板"""
        h, frac, x = self.burrow_spot or (None, 0.5, self.fx)
        S = self.S
        self.mons = monitor_areas() or self.mons; self.mons_t = now
        self.vx = self.vy = 0; self.air = False; self.fleeing = False
        rc = win_rect(h) if h and self.perch and window_ok(h) else None
        if rc:
            wx = rc[0] + frac * (rc[2] - rc[0])
            self.plats = window_platforms(18 * S, 13 * S); self.plat_t = now
            for hh, y, a, bb in self.plats:
                if hh == h and abs(y - rc[1]) < 2 and a - 2 <= wx <= bb + 2:
                    self.fx, self.fy = min(bb, max(a, wx)), y
                    self.on, self.on_rect, self.on_seg = h, rc, (a, bb)
                    return
        self.on = self.on_rect = self.on_seg = None
        m = self.mon_at(x)
        l, t, r, b = m or work_area(x, self.fy - 4 * S)
        x = min(r - 9 * S, max(l + 9 * S, x))
        minx, maxx = self.ground_span(x, b)
        self.fx, self.fy = min(maxx, max(minx, x)), b

    def emerge(self, now):
        """開始從地裡爬出來，偶爾帶著小東西（啟動登場、全螢幕結束回來共用）。
        先把位置和第一格（還在地下）準備好，呼叫的地方再顯示視窗，才不會閃一下"""
        self.land_at_spot(now); self.burrow = ('up', now)
        kinds = [k for k in ITEM_KINDS if not (self.tower and k in BIG_ITEMS)]     # 頭上疊著小 Clawd 時沒地方舉大的
        self.carry = random.choice(kinds) if random.random() < CARRY_CHANCE else None
        self.render(burrow_pose('up', 0), now)

    def come_back(self, now, cx, cy):
        self.hidden = False; self.geom = None; self.last_key = None
        if self.mode == 'pet': self.emerge(now)
        self.place()
        if self.sprite: self.sprite.show()
        else: self.root.deiconify()
        self.hk.enable(True); self.hk.pressed = False
        self.set_clickthrough(self.mode == 'follow')
        self.prev_c = (cx, cy); self.prev_li = last_input_tick(); self.last_act = now

    def step_burrow(self, now, cx, cy):
        """鑽地／爬出來的一格。回傳 True = 這一格處理完了；爬出來播完回傳 False，接著跑一般流程"""
        kind, t0 = self.burrow; t = now - t0
        self.prev_c = (cx, cy); self.prev_li = last_input_tick()
        if kind == 'down' and t >= BURROW_DOWN:
            self.hide_now(); return True
        if kind == 'up' and t >= BURROW_UP and self.carry:          # 手上有東西 → 接著舉起來給你看
            self.burrow = ('show', now); kind, t0, t = 'show', now, 0.0
            self.show_dur = random.uniform(*SHOW_TIME)
            self.effects = [('bang', now)]
        if kind == 'show' and t >= self.show_dur:
            self.carry = None; self.effects = []
            self.burrow = None; self.beh = 'idle'; self.beh_until = now + 1.0; self.last_act = now
            self.after_emerge(now)
            return False
        if kind == 'up' and t >= BURROW_UP:
            self.burrow = None; self.beh = 'idle'; self.beh_until = now + 1.0; self.last_act = now
            self.after_emerge(now)
            return False
        if self.on:                              # 視窗在動畫途中被拖動 → 跟著動（不見了就交給一般流程處理）
            rc = win_rect(self.on) if window_ok(self.on) else None
            if rc and self.on_rect:
                dx, dy = rc[0] - self.on_rect[0], rc[1] - self.on_rect[1]
                self.fx += dx; self.fy += dy; self.on_rect = rc
                if self.on_seg: self.on_seg = (self.on_seg[0] + dx, self.on_seg[1] + dx)
        self.fast = True
        self.render(show_pose(self.carry, t, self.show_dur) if kind == 'show' else burrow_pose(kind, t), now)
        self.place()
        self.tower_step(now, None)
        return True

    def look_at(self, p, cx, cy):
        dx = cx - self.fx; dy = cy - (self.fy - 6 * self.S)
        want = (0 if abs(dx) < 12 * self.f else (1 if dx > 0 else -1),
                -1 if dy < -20 * self.f else (1 if dy > 60 * self.f else 0))
        now = time.perf_counter()                   # 眼睛晚一拍才看過去（LOOK_DELAY），比較像在「注意到」你
        if want != getattr(self, 'look_want', None): self.look_want, self.look_t = want, now
        if now - self.look_t >= LOOK_DELAY or not hasattr(self, 'look_cur'): self.look_cur = want
        p['lx'], p['ly'] = self.look_cur

    def typing_pose(self, p, now):
        """拿出小鍵盤打字（Claude Code 的 type 狀態專用）"""
        r = random.Random(int(now * 10))
        ph = r.random() < 0.5
        p.update(sit=True, keyboard=True, ly=1, lx=0, al=2 if ph else 0, ar=0 if ph else 2, key_on=r.randrange(11))

    # ── Claude Code 連動：讀 hook 腳本寫的狀態檔 %TEMP%\clawd_cc.json（格式見 docs/15） ──
    def cc_poll(self, now):
        """每 CC_POLL 秒看一次狀態檔；修改時間沒變就不重新解析（但逾時要每次重算）。沒裝插件、檔案不存在時什麼都不會發生"""
        if now - self.cc_t < CC_POLL: return
        self.cc_t = now
        try: mt = os.stat(CC_PATH).st_mtime_ns
        except OSError: mt = None
        if mt != self.cc_mt:
            if mt is None:
                self.cc_sessions = {}; self.cc_mt = None
            else:
                try:
                    with open(CC_PATH, encoding='utf-8') as fh: sess = json.load(fh).get('sessions')
                    self.cc_sessions = sess if isinstance(sess, dict) else {}
                    self.cc_mt = mt
                except Exception: pass         # 剛好在換檔、或內容壞掉 → 沿用舊的，下次再試
        try: self.cc_merge(now)
        except Exception: log(traceback.format_exc()); self.cc_state = None

    def cc_merge(self, now):
        """多個 session 合併。主代理：超過 CC_STALE 秒沒事件的當 idle；狀態取 CC_ORDER 裡最前面的；出錯取最新的。
        子代理（agents）各算各的：超過 CC_AGENT_TTL 秒沒事件就當作結束；全部 session 的子代理依開始時間排成塔（tower_sync）"""
        wall = time.time(); best = None; oops = 0.0; subs = []
        for sid, s in self.cc_sessions.items():
            if not isinstance(s, dict): continue
            try: ts = float(s.get('ts', 0))
            except (TypeError, ValueError): ts = 0.0
            if wall - ts <= CC_STALE:
                st = s.get('state')
                if st in CC_ORDER and (best is None or CC_ORDER.index(st) < CC_ORDER.index(best)): best = st
                try: oops = max(oops, float(s.get('oops', 0)))
                except (TypeError, ValueError): pass
            ag = s.get('agents')
            if not isinstance(ag, dict): continue
            for aid, r in ag.items():
                try:
                    if isinstance(r, dict):
                        ats = float(r.get('ts', 0)); start = float(r.get('start', ats))
                        ast, aoops = r.get('state'), float(r.get('oops', 0))
                    else:                                  # 舊格式（v1）：值只有開始時間
                        ats = start = float(r); ast, aoops = 'idle', 0.0
                except (TypeError, ValueError):
                    continue
                if wall - ats > CC_AGENT_TTL: continue
                subs.append((start, '%s/%s' % (sid, aid), ast if ast in ('type', 'search') else 'idle', aoops))
        subs.sort()
        self.cc_state, self.cc_agents = best, len(subs)
        if oops > self.cc_oops_seen:                 # 主代理有新的出錯事件 → 冒一滴汗（太舊的不補演）
            self.cc_oops_seen = oops
            if wall - oops < CC_OOPS_FRESH: self.cc_oops_until = now + OOPS_DUR
        self.tower_sync(subs, now, wall)

    def cc_hold(self, now):
        """Claude 在忙的每一格：叫醒它、停下手邊的行為，而且不算「沒人理它」，所以結束後也不會馬上睡著"""
        self.last_act = now
        if self.mode == 'pet':
            if self.beh == 'sleep': self.hop_t = now          # 睡著時來了新事件 → 小跳一下醒來
            self.beh = 'idle'; self.beh_until = now + CC_LINGER
        elif self.sleeping:
            self.sleeping = False; self.hop_t = now

    def cc_pose(self, p, now, cx, cy):
        """需要換整個姿勢的連動動作（聽、打字、找、抓頭）。呼叫的地方負責擋掉被拎著、反應中、飄著、在空中、躲起來"""
        s = self.cc_state
        if s == 'type':
            self.typing_pose(p, now)
        elif s == 'search':                               # 拿放大鏡左右掃，眼睛跟著鏡片看
            p.update(eyes='open', lx=lens_dir(now), ly=0, al=0, ar=3, lens=now)
        elif s == 'ask':                                  # 看著你（游標）、抓幾下頭、舉著手等一下；頭上的「?」由 cc_overlay 畫
            self.look_at(p, cx, cy)
            p['eyes'] = 'open'; ask_pose(p, now)
        else:                                             # listen：抬頭看、兩隻手輕輕搓一搓，準備開工
            k = int(now * 4) % 2
            p.update(eyes='open', lx=0, ly=-1, al=-1 - k, ar=-2 + k)

    def cc_overlay(self, p, now):
        """只是疊在頭上的小圖示：「?」、汗滴（只看主代理）。飄著、被拎著也會顯示；反應動畫播放中先不疊（一次只播一個）。
        子代理的小 Clawd 不在這裡，是另一個視窗疊在頭上（tower_step）"""
        if self.reaction(now): return
        if self.cc_state == 'ask': p['ask'] = True
        if now < self.cc_oops_until:
            p['oops'] = OOPS_DUR - (self.cc_oops_until - now)
            if p.get('eyes', 'open') == 'open': p['eyes'] = 'squint'      # 縮一下眼睛

    def sleep_look(self, p, now):
        """睡覺的姿勢（桌寵、跟隨、勿擾共用），偶爾做夢。只有真的在睡的格子會呼叫，所以一醒來夢泡泡就不見了"""
        if now - self.sleep_seen > 1.0:                    # 剛睡著（中間醒過）：重新算時間
            self.sleep_t0 = now; self.dream = None; self.dream_at = now + random.uniform(*DREAM_FIRST)
        self.sleep_seen = now
        p.update(sleep_pose(now - self.sleep_t0))
        if self.dream is None and now >= self.dream_at and not self.tower:   # 頭上有小 Clawd 時沒地方放泡泡
            self.dream = (random.choice(ITEM_KINDS), now)
        if self.dream:
            t = now - self.dream[1]
            if t >= DREAM_DUR or self.tower: self.dream = None; self.dream_at = now + random.uniform(*DREAM_GAP)
            else: p.pop('zzz', None); p['dream'] = dream_value(self.dream[0], t)

    def fidget_look(self, p, now):
        """發呆時偶爾做個小動作。只有真的在發呆的格子會呼叫，反應、連動、睡覺、被拎著時都走不到這裡"""
        if now - self.idle_seen > 0.5:                     # 剛開始發呆：上次沒做完的不接著做，也不要一停下來就動
            self.fidget = None; self.fidget_at = max(self.fidget_at, now + 1.0)
        self.idle_seen = now
        if self.fidget is None and now >= self.fidget_at:
            self.fidget = (random.choice(list(FIDGETS)), now)
        if self.fidget:
            kind, t0 = self.fidget
            if now - t0 >= FIDGETS[kind]: self.fidget = None; self.fidget_at = now + random.uniform(*FIDGET_EVERY)
            else: p.update(fidget_pose(kind, now - t0))

    # 跟隨模式
    def step_follow(self, now, dt, cx, cy, moved, active, click, rclick, lb):
        S, f = self.S, self.f
        l, t, r, b = work_area(cx, cy)
        side = -1 if cx > r - 110 * f else 1
        tx = cx + side * (12 * f + 8 * S)
        ty = cy + 20 * f + 10 * S
        if ty > b + 3 * S: ty = cy - 8 * f                 # 太靠近螢幕底部 → 改站在游標上方
        self.fx, self.fy = tx, ty                          # 直接黏在游標旁邊，不追、不延遲（換邊時瞬間跳過去）
        pcx, pcy = getattr(self, 'fprev', (cx, cy)); self.fprev = (cx, cy)
        vx, vy = (cx - pcx) / dt, (cy - pcy) / dt          # 速度看游標本身，換邊的瞬移不算
        self.fvx, self.fvy = vx, vy                        # F9 放下來時帶著這個速度掉下去
        self.fast = moved or now - self.last_move < 0.2    # 游標在動才用高 FPS，一停就降回待機 FPS
        sp = self.cspeed                                   # 平滑過的游標速度，踏步才不會一格走一格停
        if abs(vx) > 15 * f: self.face = 1 if vx > 0 else -1

        dnd = self.dnd_on(now)                             # 勿擾：一直打瞌睡，你點哪裡、游標動都不理（只有連動會叫醒它）
        if click and not dnd:
            if now - self.last_click < 0.4: self.react('happy', 1.0, 'heart', hop=True)
            else: self.react('click', 0.35, hop=True)
            self.last_click = now
        if rclick and not dnd: self.react('q', 0.9, 'q')

        if self.cc_state: self.cc_hold(now)                # Claude 在忙：醒著、不算沒人理它
        idle = now - self.last_act
        if idle > 30 or (dnd and not self.cc_state): self.sleeping = True
        if self.sleeping and (moved or active) and not dnd:
            self.sleeping = False; self.react('startle', STARTLE_DUR, 'bang')

        p = {'eyes': 'open'}
        if self.reaction_pose(p, self.reaction(now)):
            pass
        elif lb and now - self.last_move < 0.2 and not dnd:        # 拖曳中 → 幫忙用力拉
            p.update(eyes='squint', al=-3, ar=-3, sweat=True, lx=self.face)   # 黏著走，不踏步
        elif self.cspeed > 2200 * f and not dnd:                   # 滑鼠飛很快 → 抓緊！
            p.update(eyes='wide', al=-1, ar=-1, speed=self.face, lx=self.face)
        elif self.cc_state:
            self.cc_pose(p, now, cx, cy)
        elif self.sleeping:
            self.sleep_look(p, now)
        elif sp > 40 * f:                                          # 跟著移動：黏在游標旁，不踏步，只看移動方向
            p.update(lx=self.face)
        else:
            self.look_at(p, cx, cy)
            if idle > 12: p['sit'] = True
            if idle > 22: p['eyes'] = 'half'
        return p

    # 桌寵模式
    def step_pet(self, now, dt, cx, cy, dist, lb):
        S, f = self.S, self.f
        G = 2600 * f
        if now - self.mons_t > 2:                        # 螢幕設定可能被改，偶爾重抓
            self.mons_t = now; self.mons = monitor_areas() or self.mons
        heavy = self.heavy()                             # 頭上疊著小 Clawd → 太重了，只能待在地面（見 heavy()）
        self.cross_ok = (self.roam and not heavy and
                         now - self.last_cross >= self.cfg.get('cross_cooldown', 300))   # 距離上次跨螢幕夠久了嗎（太重時螢幕邊界是牆）
        l, t, r, b = self.mon_at(self.fx) or work_area(self.fx, self.fy - 4 * S)
        if self.mons:                                    # 在空中：整個桌面（所有螢幕）都能去
            minx, maxx = min(m[0] for m in self.mons) + 9 * S, max(m[2] for m in self.mons) - 9 * S
        else:
            minx, maxx = l + 9 * S, r - 9 * S
        p = {'eyes': 'open'}
        self.fast = False

        # 每 PLAT_SCAN 秒重新看一次桌面上有哪些視窗
        # 站在地板上時用不到視窗清單：等要選下一個行為（跳上視窗）才看。站在視窗上、在空中、被拎著、準備跳 → 照樣每 PLAT_SCAN 秒
        if now - self.plat_t > PLAT_SCAN and (self.on or self.air or self.held or self.launch or self.zerog_until or now >= self.beh_until):
            self.plat_t = now
            self.plats = window_platforms(18 * S, 13 * S) if self.perch else []

        if self.held:
            self.fx, self.fy = cx - self.grab[0], cy - self.grab[1]
            self.hist.append((now, self.fx, self.fy)); self.hist = self.hist[-12:]
            p.update(legs=3, al=-3, ar=-3, sweat=True,
                     eyes='wide' if now - self.held_t < 0.7 else ('squint' if self.cspeed > 1500 * f else 'open'))
            if self.reaction(now) == 'dizzy': p.update(eyes='x', stars=True)
            self.vx = self.vy = 0; self.fast = True
            return p

        # 站在視窗上：視窗移動就跟著移動，視窗不見／最大化／被蓋住就掉下去
        if self.on and not self.air:
            rc = win_rect(self.on) if window_ok(self.on) else None
            if not rc:
                self.fall_off(0)
            else:
                dx, dy = rc[0] - self.on_rect[0], rc[1] - self.on_rect[1]
                if dx or dy:
                    self.fx += dx; self.fy += dy; self.on_seg = (self.on_seg[0] + dx, self.on_seg[1] + dx)
                    self.fast = True
                self.on_rect = rc
                if self.plat_t == now:                   # 剛重新掃描 → 確認腳下這段還看得到
                    segs = [(a, bb) for h, y, a, bb in self.plats if h == self.on and abs(y - rc[1]) < 2]
                    hit = [sg for sg in segs if sg[0] - 2 <= self.fx <= sg[1] + 2]
                    if hit: self.on_seg = hit[0]
                    else: self.fall_off(0)

        if heavy:
            if self.zerog_until: self.stop_zerog()   # 飄到一半小 Clawd 爬上來 → 太重，提早落地
            self.launch = None                                                       # 準備要跳 → 跳不動了
            if self.beh == 'roam': self.beh = 'idle'
            if self.on and not self.air: self.fall_off(self.walk_dir * 60 * f)      # 站在視窗上 → 撐不住，從旁邊滑下去

        # 準備跳上別的視窗：先蹲一下再起跳
        if self.launch:
            if now < self.launch_at:
                p.update(crouch_pose(self.launch_at - now, 1 if self.launch[0] > 0 else -1)); self.fast = True
                return p
            self.vx, self.vy = self.launch; self.launch = None
            self.on = None; self.on_rect = None; self.on_seg = None; self.air = True

        # 無重力模式：像在太空一樣慢慢飄，碰到螢幕邊緣輕輕彈回；時間到就恢復重力掉下來
        if self.zerog_until:
            if now >= self.zerog_until:
                if self.spin_home: self.spin_a = 0.0             # 照計畫剛好轉回正面了，差的是不到一格的零頭
                self.stop_zerog()
            else:
                self.on = None; self.on_rect = None; self.on_seg = None; self.air = False; self.fleeing = False
                lim = 260 * f
                self.vx = max(-lim, min(lim, self.vx * (1 - 0.08 * dt) + random.uniform(-8, 8) * f * dt))
                self.vy = max(-lim, min(lim, self.vy * (1 - 0.08 * dt) + random.uniform(-8, 8) * f * dt))
                if math.hypot(self.vx, self.vy) < 40 * f:      # 太慢了就推自己一下，換個方向繼續漂
                    a = random.uniform(0, 2 * math.pi); self.vx, self.vy = math.cos(a) * 90 * f, math.sin(a) * 90 * f
                self.fx += self.vx * dt; self.fy += self.vy * dt
                self.spin_step(now, dt)
                # 邊界跟著角度變（斜著比較寬）；上面留整個視窗的高度，頭上的「?」才不會跑出螢幕。
                # 往外飄著碰到才算撞牆；只是轉寬了、或飄進比較矮的螢幕，就慢慢推回來，不要瞬移
                ex, ey = spin_extent(self.spin_a)
                x0, x1 = minx + (ex - 9) * S, maxx - (ex - 9) * S
                y0, y1 = t + (GH - SPIN_DY) * S, b + (GH - SPIN_DY - SPIN_CY - ey) * S
                push = max(300 * f, lim) * dt; hit = False
                if self.fx < x0: hit |= self.vx < 0; self.fx = min(x0, self.fx + push); self.vx = abs(self.vx) * (0.8 if self.vx < 0 else 1)
                if self.fx > x1: hit |= self.vx > 0; self.fx = max(x1, self.fx - push); self.vx = -abs(self.vx) * (0.8 if self.vx > 0 else 1)
                if self.fy < y0: hit |= self.vy < 0; self.fy = min(y0, self.fy + push); self.vy = abs(self.vy) * (0.8 if self.vy < 0 else 1)
                if self.fy > y1: hit |= self.vy > 0; self.fy = max(y1, self.fy - push); self.vy = -abs(self.vy) * (0.8 if self.vy > 0 else 1)
                if hit: self.spin_bump(now)
                if self.fx + 15 * S > maxx + 9 * S: p['badge_left'] = True      # 右邊放不下頭上的符號
                p['spin'] = self.spin_a
                sw = math.sin(now * 2)
                p.update(legs=3, al=round(-1 - sw), ar=round(-1 + sw), eyes='happy' if sw > -0.6 else 'open',
                         lx=1 if self.vx > 0 else -1)
                self.fast = True
                return p

        if self.air:
            pfy = self.fy
            self.vy += G * dt
            self.fx += self.vx * dt; self.fy += self.vy * dt
            if self.fx < minx: self.fx = minx; self.vx = -self.vx * 0.4
            if self.fx > maxx: self.fx = maxx; self.vx = -self.vx * 0.4
            if self.fy < t + GH * S * 0.5 and self.vy < 0: self.vy *= 0.5
            land = None
            if self.vy > 0:                              # 往下掉時，穿過哪個視窗上緣就停在那裡
                for h, y, a, bb in ([] if heavy else self.plats):   # 太重了：視窗接不住，直接掉到地面
                    if pfy <= y <= self.fy and a <= self.fx <= bb and (land is None or y < land[1]):
                        land = (h, y, a, bb)
                if land is None and self.fy >= b: land = (None, b, minx, maxx)
            if land:
                h, y, a, bb = land
                self.fy = y
                if self.vy > 1600 * f: self.react('dizzy', 2.2)
                if self.vy > LAND_HARD * f:
                    self.land_lv = land_level(self.vy / f); self.squash_t = now
                    self.vy = -self.vy * 0.25; self.vx *= 0.5
                else:
                    self.vy = self.vx = 0; self.air = False
                    if now - self.squash_t >= land_len(self.land_lv): self.land_lv = 1; self.squash_t = now   # 上一下的動畫還在播就讓它播完
                    self.beh = 'idle'; self.beh_until = now + 1.2
                    self.on = h; self.on_seg = (a, bb) if h else None
                    self.on_rect = win_rect(h) if h else None
                    if h and not self.on_rect: self.fall_off(0)
            else:
                p.update(air_pose(self.vy / f)); self.fast = True
                if self.spin_a:                          # 無重力提早結束、還歪著 → 往近的方向很快轉正
                    a = (self.spin_a + math.pi) % (2 * math.pi) - math.pi; step = math.pi * dt / SPIN_RIGHT
                    self.spin_a = 0.0 if abs(a) <= step else a - math.copysign(step, a)
                    if self.spin_a: p['spin'] = self.spin_a
                return p

        if self.air:
            self.fast = True; return p
        if self.on:
            minx, maxx = self.on_seg
        else:
            if b > self.fy + 3:                          # 走進地板比較低的螢幕 → 輕輕跳下去
                self.air = True; self.vx = self.walk_dir * 120 * f; self.vy = -350 * f
                self.beh = 'idle'; self.fast = True
                return p
            self.fy = b
            here = self.mon_at(self.fx)
            if here and self.home_mon and here != self.home_mon: self.last_cross = now; self.cross_ok = False   # 剛換了螢幕
            if here: self.home_mon = here
            minx, maxx = self.ground_span(self.fx, b)
            self.fx = min(maxx, max(minx, self.fx))

        if self.menu is not None:                        # 右鍵選單開著：站著抬頭看選單，不走、不躲、不觸發彩虹／無重力
            self.beh = 'idle'; self.beh_until = max(self.beh_until, now + 0.5); self.fleeing = False
            p.update(ly=-1)
            return p
        if not self.dnd_on(now): self.roll_rare(now, dt)   # 彩虹／無重力：按「站著的時間」算機率（勿擾時不會）
        if self.zerog_until: self.fast = True; return p  # 剛開始飄，下一格起就交給無重力那段
        if now >= self.beh_until: self.pick_behavior(now)

        # 站在視窗上時，游標靠近就躲開（怕擋到你要點的東西）；在工作列上就隨它
        # 距離以「一隻 Clawd」為單位：游標離身體邊緣不到一個身體寬就開始跑，拉開到一個身體寬就停
        BW = 16 * S                                      # 一個身體寬（含兩隻手）
        gap = abs(self.fx - cx) - 8 * S                  # 游標到身體邊緣的水平距離（在身上時是負的）
        in_band = self.fy - 10 * S - BW <= cy <= self.fy + BW * 0.5
        if self.on and self.perch_flee and self.reaction(now) != 'dizzy' and in_band and not self.dnd_on(now):   # 勿擾：睡死了不躲
            if not self.fleeing and gap < BW:
                self.fleeing = True
                if self.beh == 'sleep': self.react('startle', STARTLE_DUR, 'bang')
            elif self.fleeing and gap >= BW:
                self.fleeing = False                     # 剛好維持一隻 Clawd 的距離
            if self.fleeing:
                if abs(self.fx - cx) > 2: self.flee_dir = 1 if self.fx >= cx else -1
                self.beh = 'idle'; self.beh_until = max(self.beh_until, now + 1.0)
        else:
            self.fleeing = False
        if self.on and self.fleeing and self.reaction(now) == 'startle':   # 睡到一半被嚇醒：先彈起來，落地後才跑
            self.reaction_pose(p, 'startle'); self.fast = True
            return p
        if self.on and self.fleeing:
            self.fx += self.flee_dir * 240 * f * dt
            self.fast = True
            if self.fx < minx or self.fx > maxx:         # 跑到邊邊 → 直接跳下去
                self.fall_off(self.flee_dir * 160 * f)
            p.update(walking=True, phase=int(now * 16) % 2, lx=self.flee_dir, eyes='wide', sweat=True)
            return p

        # 摸摸頭：游標在身上來回移動
        over = abs(cx - self.fx) < 8 * S and self.fy - 11 * S < cy < self.fy
        if over and not lb: self.pet_meter = min(PET_MAX * f, self.pet_meter + dist)
        self.pet_meter = max(0.0, self.pet_meter - PET_DECAY * f * dt)
        petting = self.pet_meter > PET_THRESHOLD * f
        if petting and self.beh != 'sleep': self.react('pet', 0.6)

        # 游標停在身上完全不動 → 抬頭「嗯？」之後自己走開一小段（睡著、特殊狀態、有反應在播時不算）
        still = (over and dist == 0 and not lb and self.beh in ('idle', 'sit', 'walk') and now >= self.hover_cd
                 and not self.cc_state and now >= self.rainbow_until and self.reaction(now) in (None, 'huh'))
        if not still:
            self.hover_t0 = None
            if self.reaction(now) == 'huh': self.react_until = 0; self.huh_end = 0   # 游標動了／離開 → 取消
        elif self.hover_t0 is None: self.hover_t0 = now
        elif now - self.hover_t0 >= HOVER_STILL and self.reaction(now) is None and not self.huh_end:
            if self.react('huh', HUH_DUR, 'q'): self.huh_end = self.react_until
        if self.huh_end and now >= self.huh_end:
            if now - self.huh_end < 0.3:                  # 「嗯？」演完了 → 往空間比較大的那邊走開
                self.walk_dir = 1 if maxx - self.fx > self.fx - minx else -1
                self.walk_off = False
                self.beh = 'walk'; self.beh_until = now + random.uniform(*HOVER_WALK)
            self.huh_end = 0; self.hover_t0 = None; self.hover_cd = now + HOVER_COOLDOWN

        beh = self.beh
        self.fast = self.fast or beh == 'walk' or self.reaction(now) is not None or now - self.squash_t < LAND_MAX or now < self.rainbow_until
        if self.reaction_pose(p, self.reaction(now)):
            if beh in ('sit', 'sleep') and self.reaction(now) in ('happy', 'pet'): p['sit'] = True
            return p
        if self.cc_state:                                # Claude Code 連動：站著（不在飄、不在空中、沒被拎、沒在播反應）才接上
            self.cc_hold(now)
            self.cc_pose(p, now, cx, cy)
            return p
        if beh == 'climb':
            self.beh = 'idle'; self.beh_until = now + 1.0
            self.start_climb(now)
        if beh == 'roam':                                # 去另一個螢幕：小跑步到邊邊，地板比較高就跳上去
            self.walk_dir = self.roam_dir
            self.fx += self.walk_dir * 80 * f * dt
            if self.fx <= minx or self.fx >= maxx:
                self.fx = min(maxx, max(minx, self.fx))
                up = [c for c in self.floor_targets() if (c[2] - self.fx) * self.walk_dir > 0]
                self.beh = 'idle'; self.beh_until = now + 1.0
                if up:
                    h, y, tx = up[0]; self.launch_to(tx, y, now)
            p.update(walking=True, phase=int(now * 11) % 2, lx=self.walk_dir, stretch=int(now * 11) % 2)
            self.fast = True
        elif beh == 'walk':
            self.fx += self.walk_dir * (22 if heavy else 38) * f * dt     # 扛著小 Clawd 走得慢
            if not heavy: self.px_v = self.walk_dir * 38 * f
            if self.fx <= minx or self.fx >= maxx:
                if self.on and self.walk_off: self.fall_off(self.walk_dir * 70 * f)   # 走到視窗邊緣跳下去
                else: self.walk_dir *= -1; self.fx = min(maxx, max(minx, self.fx))
            if heavy:                                    # 吃力：縮著眼睛、一步一沉（頭上的塔跟著一上一下）、頭邊滑下汗
                ph = int(now * 4) % 2
                p.update(walking=True, phase=ph, lx=self.walk_dir, eyes='squint', squash=ph, strain=now)
            else:
                p.update(walking=True, phase=int(now * 7) % 2, lx=self.walk_dir, stretch=int(now * 7) % 2)
        elif beh == 'sit':
            p['sit'] = True; self.look_at(p, cx, cy)
        elif beh == 'sleep':
            self.sleep_look(p, now); p['blush'] = over
        else:
            if math.hypot(cx - self.fx, cy - self.fy) < 400 * f: self.look_at(p, cx, cy)
            else: p['lx'] = self.walk_dir
            self.fidget_look(p, now)
        return p

    def climb_targets(self):
        f, S = self.f, self.S
        out = []
        for h, y, a, bb in self.plats:
            if h == self.on: continue
            rise = self.fy - y
            if abs(rise) < 40 * f or rise > 700 * f or rise < -500 * f: continue
            tx = min(max(self.fx, a + 12 * S), bb - 12 * S)
            if abs(tx - self.fx) > 600 * f: continue
            out.append((h, y, tx))
        if not self.on:                                  # 在地板上、靠近比較高的隔壁螢幕 → 也可以跳過去
            out += [c for c in self.floor_targets() if abs(c[2] - self.fx) <= 600 * f]
        return out

    # ── 頭上的小 Clawd 塔：一隻子代理一隻，像樂高一樣疊在本體頭上（含本體最多 3 隻） ──
    # 畫在另一個透明、點擊穿透、置頂的視窗（self.tw），跟著本體移動；本體視窗不加高，點擊範圍不變。
    # 倍率 S2 比本體小一號，一樣用系統 DPI（和本體同一套，所以跨螢幕時兩個視窗的比例不會跑掉）。
    def heavy(self):
        """頭上疊著小 Clawd（桌寵模式）→ 太重了：只能待在地面、不能跳、不會無重力、走得慢"""
        return self.mode == 'pet' and any(e.get('jump') is None and e.get('land') is None for e in self.tower)

    def tower_scale(self):
        """小 Clawd 的倍率：比本體小一號（大 → 中、中 → 小）；本體已經最小就照「小÷中」的比例再縮，最小 1 倍"""
        bases = [2, 3, 4] if self.mode == 'follow' else [3, 4, 5]
        b = bases[self.size - 1] if self.size > 0 else bases[0] * bases[0] / bases[1]
        return max(1, min(round(b * self.f), self.S - 1))   # 四捨五入後可能和本體一樣大（例如 125% 的跟隨模式），至少小 1 倍

    def tower_resize(self):
        self.S2 = self.tower_scale()
        self.TH = T_BASE + math.ceil(17 * self.S / self.S2) + 1    # 往下要畫到地面（跳下去的小 Clawd 落地用）
        self.tw_key = None; self.tw_geom = None
        if self.tw is None: return
        w, h = TW * self.S2, self.TH * self.S2
        if self.sprite: self.tw.resize(w, h); return
        if self.tw_lw: self.bgra2 = _BGRA(self.S2); return   # 大小由 present() 決定；點擊一律穿過，Tk 的畫布不用跟著變
        self.tw_cv.config(width=w, height=h)
        self.tw_img = tk.PhotoImage(master=self.root, width=w, height=h)   # 一樣要留著參考
        self.tw_cv.itemconfigure(self.tw_item, image=self.tw_img)
        self.tw.geometry(f'{w}x{h}')

    def tower_window(self, layered=True):
        """開程式時就建好塔的視窗再藏起來：之後只用 SetWindowPos 顯示／隱藏（不會搶走你視窗的焦點）"""
        if self.sprite:                                  # Mac：一樣用原生視窗，點擊一律穿透
            self.tw = P.Sprite(); self.tw_hwnd = self.tw.handle; self.tw_shown = False
            self.tower_resize(); return
        # layered：和本體的 open_output() 一樣，先試直接交點陣圖，不行就重開一個用 Tk 圖片的
        if self.tw_lw: self.tw_lw.close(); self.tw_lw = None
        if self.tw: self.tw.destroy()
        w = self.tw = tk.Toplevel(self.root)
        w.overrideredirect(True); w.configure(bg=KEY)
        w.attributes('-topmost', True)
        self.tw_cv = tk.Canvas(w, bg=KEY, highlightthickness=0, bd=0); self.tw_cv.pack()
        if not layered: P.make_transparent(w, self.tw_cv, KEY)
        self.tw_item = self.tw_cv.create_image(0, 0, anchor='nw')
        if not layered: self.tower_resize()
        w.geometry(f'+{-32000}+{-32000}')
        w.update_idletasks()
        h = self.tw_hwnd = P.window_handle(self.tw_cv)
        P.setup_tower(w, h)                                          # 點擊一律穿過（不擋到本體和你的視窗），套用樣式並隱藏
        self.tw_shown = False
        if not layered: return
        self.tw_lw = P.open_layered(h)
        if self.tw_lw: self.tower_resize()
        else: self.tower_window(False)

    def tower_hide(self):
        if self.tw_shown and self.tw_hwnd:
            P.hide_window(self.tw, self.tw_hwnd)
        self.tw_shown = False; self.tw_key = None; self.tw_geom = None; self.tw_bx = None

    def tower_sync(self, subs, now, wall):
        """狀態檔的子代理（依開始時間排好）→ 塔。新的放最上面；不見了的開始揮手離開；出錯的冒一滴汗"""
        have = {e['id']: e for e in self.tower}
        live = set()
        for start, key, st, oops in subs:
            live.add(key)
            e = have.get(key)
            if e is None:
                e = {'id': key, 'start': start, 'seed': random.randrange(1 << 20), 'oops_seen': oops,
                     'leave': None, 'y': None, 'sx': None}
                self.tower.append(e)
            elif e['leave'] is not None and e.get('jump') is None and e.get('land') is None:
                e['leave'] = None                         # 揮手到一半又有事件（例如逾時後又動了）→ 不走了
            e['state'] = st
            if oops > e['oops_seen']:
                e['oops_seen'] = oops
                if wall - oops < CC_OOPS_FRESH: e['oops_until'] = now + OOPS_DUR
        for e in self.tower:
            if e['id'] not in live and e['leave'] is None: e['leave'] = now
        self.tower.sort(key=lambda e: e['start'])

    def tower_step(self, now, bp):
        """每格：晃動（彈簧＋阻尼）、疊的位置（掉下來補位）、離開的動畫，再畫到塔的視窗上。bp = 本體這一格的姿勢"""
        if not self.tower or self.geom is None or self.hidden:
            if self.tw_shown: self.tower_hide()
            return
        dt = max(0.0, min(0.05, now - self.tw_t)); self.tw_t = now
        S, S2, f = self.S, self.S2, self.f
        gx, gy = self.geom; gy -= self.spin_off * S       # 自轉時視窗往下補了幾格，扣回來
        bx = gx + FEETX * S                               # 本體身體中心（螢幕 x）
        if self.reaction(now) == 'dizzy': ctx = 'dizzy'
        elif self.mode == 'pet' and self.held: ctx = 'held'
        elif self.mode == 'pet' and self.air: ctx = 'air'
        elif self.mode == 'follow' and self.cspeed > 2200 * f: ctx = 'held'
        else: ctx = None

        stack = [e for e in self.tower if e.get('jump') is None and e.get('land') is None]
        for e in stack[TOWER_MAX:]:                       # 沒露臉（在「．．．」裡）的直接走，不用演
            if e['leave'] is not None: self.tower.remove(e)
        stack = [e for e in self.tower if e.get('jump') is None and e.get('land') is None]
        shown = stack[:TOWER_MAX]
        for e in shown:                                   # 揮完手 → 往旁邊跳下去
            if e['leave'] is not None and now - e['leave'] >= T_WAVE and e.get('y') is not None:
                d = 1 if e['seed'] % 2 else -1
                e.update(jump=now, jx=(e['sx'] - bx) / S2 if e.get('sx') is not None else 0.0, jy=e['y'],
                         jvx=d * 17.0, jvy=-24.0)
        stack = [e for e in self.tower if e.get('jump') is None and e.get('land') is None]
        shown = stack[:TOWER_MAX]

        # 疊疊樂晃動：每一層用彈簧＋阻尼追下面那一層，越上層晃越多；每層最多偏 T_SWAY_MAX 格
        prev = self.tw_bx; self.tw_bx = bx
        if prev is not None and abs(bx - prev) > 80 * f:  # 瞬移（跟隨模式換邊）→ 整座塔一起過去，不甩
            for e in shown:
                if e.get('sx') is not None: e['sx'] += bx - prev
            prev = bx
        if prev is None: prev = bx
        bvx = (bx - prev) / dt if dt > 0 else 0.0
        walking = bool(bp and bp.get('walking'))
        for e in shown:
            if e.get('sx') is None: e['sx'] = float(bx); e['svx'] = 0.0
        n = max(1, math.ceil(dt / 0.008)); h = dt / n if n else 0
        for k in range(n):
            tt = now - dt + h * (k + 1)
            ax = prev + (bx - prev) * (k + 1) / n + (0.6 * S2 * math.sin(tt * 13.0) if walking else 0.0)   # 走路一步一步地推
            av = bvx
            for i, e in enumerate(shown):
                acc = T_SWAY_K * (ax - e['sx']) - T_SWAY_C * (e['svx'] - av)
                e['svx'] += acc * h; e['sx'] += e['svx'] * h
                lim = T_SWAY_MAX[min(i, 1)] * S2
                if abs(e['sx'] - ax) > lim: e['sx'] = ax + math.copysign(lim, e['sx'] - ax); e['svx'] = av
                ax, av = e['sx'], e['svx']

        # 由下往上疊：每一隻的腳踩在下面那隻頭頂外框的上面；上面空出來就往下掉（重力），落地壓扁一下
        draws = []
        feet = T_BASE - 1
        col = TCX
        for i, e in enumerate(shown):
            pose = sub_pose(e, now, ctx)
            key = pose_key(pose)
            if e.get('y') is None: e['y'] = float(feet - T_DROP); e['vy'] = 0.0   # 新來的從上面掉下來
            if e['y'] < feet:
                e['vy'] += T_GRAV * dt; e['y'] += e['vy'] * dt
                if e['y'] >= feet:
                    if e['vy'] > 8:
                        e['landed_t'] = now
                        if i == 0 and self.mode == 'pet' and not (self.held or self.air): self.squash_t = now; self.land_lv = 1   # 本體被壓了一下
                    e['y'] = float(feet); e['vy'] = 0.0
            else:
                e['y'] = float(feet); e['vy'] = 0.0
            row = round(e['y'])
            col = TCX + round((e['sx'] - bx) / S2)
            draws.append((key, col, row))
            feet = row - (GH - 1) + sprite(key)[1] - 2
        if len(stack) > len(shown):                       # 還有更多 →「．．．」站在最上面那隻頭上
            draws.append((('d', int(now * 2.5) % 3), col, feet + 1))

        # 鑽地／爬出來：塔跟著沉下去（比本體快，本體整隻下去時塔也全部在地下）；地面以下不畫
        ground = T_BASE + ((GH - self.head_top + 1) * S) // S2 - 1
        if self.burrow:
            kind, t0 = self.burrow; t = now - t0
            kk = min(1.0, max(0.0, (t - 0.05) / 0.45)) if kind == 'down' else (
                1.0 - min(1.0, max(0.0, (t - 0.6) / 0.3)) if kind == 'up' else 0.0)
            sink = round(kk * (T_BASE - feet + 4))
            if sink: draws = [(k_, c_, r_ + sink) for k_, c_, r_ in draws]

        # 離開中的：跳下去（拋物線）→ 落地揮手 → 啵一聲消失
        for e in list(self.tower):
            if e.get('jump') is not None:
                e['jvy'] += T_GRAV * dt; e['jx'] += e['jvx'] * dt; e['jy'] += e['jvy'] * dt
                if e['jvy'] > 0 and e['jy'] >= ground:
                    e['jy'] = float(ground); e['jump'] = None; e['land'] = now
                else:
                    draws.append((pose_key(sub_pose(e, now, ctx)), TCX + round(e['jx']), round(e['jy'])))
                    continue
            if e.get('land') is not None:
                t = now - e['land']
                c_, r_ = TCX + round(e['jx']), ground
                if t < 0.45: draws.append((pose_key(sub_pose(e, now, ctx)), c_, r_))
                elif t < 0.45 + T_POOF: draws.append((('p', round((t - 0.45) / T_POOF, 1)), c_, r_))
                else: self.tower.remove(e)
        if not self.tower:
            self.tower_hide(); return

        cmap = rainbow_map(now) if now < self.rainbow_until else None   # 彩虹時小 Clawd 也一起變色
        key = (tuple(draws), ground, S2, self.TH, tuple(sorted(cmap.items())) if cmap else None)
        if key != self.tw_key:
            self.tw_key = key
            self.tower_render(tower_rows(draws, self.TH, ground), cmap)
        x = round(bx - TCX * S2)
        y = round(gy + self.head_top * S - S - T_BASE * S2)
        lw = self.tw_lw
        if lw and (lw.dirty or (x, y) != self.tw_geom) and not lw.present(x, y):
            if lw.broken(): log('塔的畫面交不出去（UpdateLayeredWindow），改用 Tk 圖片'); self.tower_window(False)
            return                                                      # 下一格再試（位置和圖都還沒換）
        if not self.tw_shown:
            P.show_window(self.tw, self.tw_hwnd, x, y)                  # 顯示，不搶焦點
            self.tw_shown = True
        elif not lw and (x, y) != self.tw_geom:
            P.move_window(self.tw, self.tw_hwnd, x, y)
        self.tw_geom = (x, y)

    def tower_render(self, rows, cmap):
        """同 render()：放大 S2 倍交給 self.tw_lw；用 Tk 圖片時做成 1 倍大的 PPM，再用 copy -zoom S2 整數倍放大進 self.tw_img"""
        if self.tw_lw:
            if cmap: rows = [[cmap.get(c, c) for c in row] for row in rows]
            self.tw_lw.draw(TW * self.S2, len(rows) * self.S2, enlarge(rows, self.bgra2)); return
        if self.sprite:
            if len(self.rgba) > 256: self.rgba.clear()
            self.tw.set_image(TW, len(rows), rgba_bytes(rows, self.rgba, cmap)); return
        rgb = self.rgb
        if len(rgb) > 256: rgb.clear()
        data = [b'P6 %d %d 255 ' % (TW, len(rows))]
        for row in rows:
            for c in row:
                if c and cmap: c = cmap.get(c, c)
                v = rgb.get(c)
                if v is None: v = rgb[c] = bytes.fromhex((c or KEY)[1:])
                data.append(v)
        small = P.photo_from_ppm(tk, self.root, b''.join(data), KEY)
        self.root.tk.call(self.tw_img, 'copy', small, '-zoom', self.S2, self.S2, '-compositingrule', 'set')

    # ── 多螢幕 ──
    def mon_at(self, x):
        for m in self.mons:
            if m[0] <= x < m[2]: return m
        return None

    def ground_span(self, x, b):
        """在地板上能走的左右範圍。隔壁螢幕的地板一樣高或比較低，就能直接走過去（比較低會跳下去）；
        比較高就是一道牆，要用跳的（見 floor_targets）"""
        S = self.S; m = self.mon_at(x)
        if not m: l, t, r, bb = work_area(x, b - 4); return l + 9 * S, r - 9 * S
        lo, hi = m[0], m[2]
        if not self.cross_ok: return lo + 9 * S, hi - 9 * S     # 冷卻中：螢幕邊界當牆
        ok = lambda n: n[3] >= b - 4 and n[1] <= b - GH * S
        grown = True
        while grown:
            grown = False
            for n in self.mons:
                if abs(n[0] - hi) <= 2 and n[2] > hi and ok(n): hi = n[2]; grown = True
                if abs(n[2] - lo) <= 2 and n[0] < lo and ok(n): lo = n[0]; grown = True
        return lo + 9 * S, hi - 9 * S

    def floor_targets(self):
        """可以跳上去的隔壁螢幕地板：[('floor', 地板y, 落點x)]"""
        if self.on or not self.mons or not self.cross_ok: return []
        S, f = self.S, self.f
        lo, hi = self.ground_span(self.fx, self.fy)
        lo -= 9 * S; hi += 9 * S
        out = []
        for n in self.mons:
            rise = self.fy - n[3]
            if not (4 < rise <= 700 * f): continue       # 只算比較高、而且跳得上去的
            if abs(n[0] - hi) <= 2: out.append(('floor', n[3], n[0] + 24 * S))
            elif abs(n[2] - lo) <= 2: out.append(('floor', n[3], n[2] - 24 * S))
        return out

    def start_climb(self, now):
        if self.heavy(): return                          # 太重了跳不上去
        c = self.climb_targets()
        if not c: return
        h, y, tx = random.choice(c)
        self.launch_to(tx, y, now)

    def launch_to(self, tx, y, now):
        """蹲一下，再用拋物線跳到 (tx, y)，最高點比目標高 55"""
        G = 2600 * self.f
        rise = self.fy - y
        apex = max(rise, 0) + 55 * self.f
        vy0 = -math.sqrt(2 * G * apex)
        T = math.sqrt(2 * apex / G) + math.sqrt(2 * (apex - rise) / G)
        self.launch = ((tx - self.fx) / T, vy0); self.launch_at = now + CROUCH_T

    def roll_rare(self, now, dt):
        """彩虹、無重力：每格各自擲一次「平均 RAINBOW_EVERY／ZEROG_EVERY 秒一次」的骰子。
        只在桌寵模式、站在地上或視窗上時呼叫（飄著、被拎著、在空中、躲起來時不會走到這裡）"""
        if self.rainbow and now >= self.rainbow_until and chance(dt, RAINBOW_EVERY):
            self.start_rainbow(now)                      # 變色幾秒，不影響原本在做的事
        if self.zerog and chance(dt, ZEROG_EVERY) and self.start_zerog(now):
            self.beh = 'idle'; self.beh_until = now + 30   # 飄的時候不重選；結束後再選

    def pick_behavior(self, now):
        if self.dnd_on(now):                             # 勿擾：一直睡（連動結束、被放下來之後也回去睡）
            self.beh = 'sleep'; self.beh_until = now + 5; return
        lonely = now - self.last_act > 90
        climb_w = 0
        heavy = self.heavy()                             # 頭上有小 Clawd：不跳上視窗、不去別的螢幕
        if self.perch and not heavy and self.climb_targets(): climb_w = 0.8 if self.on else 2.5   # 預設比較喜歡待在視窗上
        opts = [('idle', 3, (2, 5)), ('walk', 3, (2, 6)), ('sit', 1.5, (4, 9)),
                ('sleep', 5 if lonely else 0.5, (10, 25)), ('climb', climb_w, (1, 1)),
                ('roam', 0.6 if (self.roam and not heavy and not self.on and len(self.mons) > 1 and self.cross_ok) else 0, (60, 60))]   # 去另一個螢幕逛逛
        tot = sum(w for _, w, _ in opts); x = random.uniform(0, tot)
        for name, w, (a, b) in opts:
            x -= w
            if x <= 0 and w > 0: break
        self.beh = name; self.beh_until = now + random.uniform(a, b)
        if name == 'walk': self.walk_dir = random.choice((-1, 1)); self.walk_off = random.random() < 0.35
        if name == 'roam':                               # 往別的螢幕的方向走
            others = [m for m in self.mons if not (m[0] <= self.fx < m[2])]
            if others:
                m = random.choice(others); self.roam_dir = 1 if (m[0] + m[2]) / 2 > self.fx else -1
            else: self.beh = 'idle'


# ───────────────────────── 自我檢查用 ─────────────────────────
PERF_DUR = 3.0             # --selftest 的效能量測：每種狀態量幾秒
PERF_SETTLE = 400          # 換狀態後先等幾毫秒才開始量（讓 FPS 穩下來）

def write_png(path, w, h, pix):
    import zlib, struct
    raw = b''.join(b'\x00' + bytes(pix[y * w * 4:(y + 1) * w * 4]) for y in range(h))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)) +
                 chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))

def pixel_ui_missing():
    import pixel_ui
    return ''.join(sorted(pixel_ui.missing))

# 戳太多下生氣、歡迎你回來、游標停著「嗯？」用到的姿勢（含新的 anger／eyes='none'），給 sprite_sheet 和 --selftest 用
NEW_POSES = [
    ({'eyes': 'squint', 'anger': 2, 'al': -2, 'ar': -1}, ()),   # 生氣：💢 大
    ({'eyes': 'squint', 'anger': 1, 'al': -1, 'ar': -2}, ()),   # 💢 小
    ({'eyes': 'none', 'anger': 1, 'al': 1, 'ar': 1}, ()),                      # 背對你賭氣
    ({'eyes': 'half', 'lx': 1}, ()),                                           # 轉回來斜眼看
    ({'eyes': 'half', 'al': -3, 'ar': -3, 'stretch': 1}, ()),                 # 睡醒伸懶腰
    ({'eyes': 'happy', 'blush': True, 'ar': -4}, (('heart', 0.1),)),                         # 揮手歡迎
    ({'eyes': 'open', 'lx': 0, 'ly': -1, 'ar': -3}, (('q', 0.1),)),                          # 抬頭「嗯？」
    # Claude Code 連動：聽、放大鏡（右／中／左）、等你回答抓頭、出錯冒汗
    ({'eyes': 'open', 'lx': 0, 'ly': -1, 'al': -1, 'ar': -2}, ()),
    ({'eyes': 'open', 'lx': 1, 'ar': 3, 'lens': 0.6}, ()), ({'eyes': 'open', 'lx': 1, 'ar': 3, 'lens': 0.0}, ()),
    ({'eyes': 'open', 'lx': -1, 'ar': 3, 'lens': 1.8}, ()),
    ({'eyes': 'open', 'ar': -4, 'ask': True}, ()),
    ({'eyes': 'squint', 'oops': 0.1}, ()), ({'eyes': 'squint', 'oops': 0.7}, ()),
    # 頭上扛著小 Clawd 走路（吃力：縮眼睛、一步一沉、汗）；塔上小 Clawd 的姿勢：抓緊、揮手掰掰、跳下去、啵
    ({'walking': True, 'phase': 1, 'eyes': 'squint', 'squash': 1, 'strain': 0.1}, ()),
    ({'walking': True, 'phase': 0, 'eyes': 'squint', 'strain': 0.3}, ()),
    ({'eyes': 'squint', 'al': 2, 'ar': 2}, ()), ({'eyes': 'happy', 'blush': True, 'ar': -4}, ()),
    ({'eyes': 'happy', 'al': -3, 'ar': -3, 'legs': 3}, ()), ({'eyes': 'x', 'al': 1, 'ar': 1}, ()),
    # 跳躍：蹲、上升、最高點、下墜、重重落地、回彈；驚嚇彈高；夢泡泡（每種小東西）；踮腳
    (crouch_pose(0.05, 1), ()), (dict(air_pose(-500), hop=5), ()), (dict(air_pose(0), hop=7), ()), (dict(air_pose(500), hop=5), ()),
    (land_pose(0.02, 2), ()), (land_pose(0.1, 2), ()), (land_pose(0.2, 2), ()), (startle_pose(0.12), (('bang', 0.4),)),
] + [({'sit': True, 'eyes': 'closed', 'dream': dream_value(k, 2.0)}, ()) for k in ITEM_KINDS] + [
    (dict({'eyes': 'open'}, **fidget_pose('tiptoe', 0.1)), ()),
]

def sprite_sheet(path):
    poses = [
        ({'eyes': 'open', 'lx': -1, 'ly': -1}, ()), ({'walking': True, 'phase': 0, 'lx': 1}, ()),
        ({'walking': True, 'phase': 1, 'lx': 1, 'stretch': 1}, ()), ({'eyes': 'happy', 'blush': True, 'hearts': True}, ()),
        ({'sit': True, 'keyboard': True, 'ly': 1, 'al': 2, 'key_on': 3}, ()), ({'sit': True, 'eyes': 'closed', 'zzz': 0.5}, ()),
        ({'eyes': 'x', 'stars': True, 'al': 1, 'ar': 1}, ()), (startle_pose(0.17), (('bang', 0.1),)),
        ({'legs': 3, 'al': -3, 'ar': -3, 'sweat': True, 'eyes': 'wide'}, ()), ({'eyes': 'squint', 'al': -3, 'ar': -3, 'sweat': True}, ()),
        ({'eyes': 'wide', 'al': -1, 'ar': -1, 'speed': 1, 'lx': 1}, ()), ({'eyes': 'open'}, (('q', 0.1),)),
        (burrow_pose('down', 0.4), ()), (burrow_pose('up', 0.36), ()),     # 鑽地、探頭
        (burrow_pose('up', 0.6), ()), (burrow_pose('up', 0.86), ()),      # 扒地爬上來、抖一抖
        (show_pose('gem', 1.0, 3), ()), (show_pose('bone', 1.0, 3), ()),   # 爬出來舉著挖到的小東西
        (show_pose('carrot', 1.2, 3), ()), (show_pose('worm', 1.0, 3), ()),
        (show_pose('coin', 1.0, 3), ()), (show_pose('rock', 2.8, 3), ()),   # 硬幣、石頭（丟出去的瞬間）
        (show_pose('gem', 0.1, 3), (('bang', 0.1),)), (show_pose('bone', 2.7, 3), ()),
    ] + NEW_POSES
    cols, sc = 4, 6
    rows = (len(poses) + cols - 1) // cols
    W, H = cols * GW * sc, rows * GH * sc
    pix = bytearray(W * H * 4)
    for y in range(H):
        for x in range(W):
            v = 200 if ((x // 12) + (y // 12)) % 2 else 235
            pix[(y * W + x) * 4:(y * W + x) * 4 + 4] = bytes((v, v, v, 255))
    for n, (p, fx) in enumerate(poses):
        gr = compose(p, 0.5, fx)
        ox, oy = (n % cols) * GW * sc, (n // cols) * GH * sc
        for y in range(GH):
            for x in range(GW):
                c = gr.c[y][x]
                if not c: continue
                rgb = bytes((int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16), 255))
                for j in range(sc):
                    base = ((oy + y * sc + j) * W + ox + x * sc) * 4
                    pix[base:base + sc * 4] = rgb * sc
    write_png(path, W, H, pix)
    tower_sheet(os.path.splitext(path)[0] + '_tower.png')


def _sub(state='idle', **kw):
    e = {'state': state, 'seed': 3, 'leave': None}; e.update(kw); return e

TOWER_SCENES = [   # (本體姿勢, 塔上由下往上的小 Clawd, 每層偏幾格, 多的「．．．」, 旁邊跳下去的)
    ({'eyes': 'open'}, [_sub('type')], (), False, None),                                       # 主代理沒事、子代理在打字
    ({'eyes': 'open'}, [_sub('search'), _sub('idle', seed=8)], (), False, None),                # 2 隻
    ({'eyes': 'open', 'lx': 1}, [_sub('type'), _sub('search', seed=5)], (), True, None),        # 4 隻：塔頂「．．．」
    ({'sit': True, 'keyboard': True, 'ly': 1, 'al': 2, 'key_on': 3}, [_sub('idle'), _sub('type', seed=9)], (), False, None),   # 主代理也在打字
    ({'walking': True, 'phase': 1, 'eyes': 'squint', 'squash': 1, 'strain': 0.1}, [_sub('idle'), _sub('search')], (-1, -3), False, None),   # 扛著走，塔往後晃
    ({'legs': 3, 'al': -3, 'ar': -3, 'sweat': True, 'eyes': 'wide'}, [('held', _sub()), ('held', _sub(seed=4))], (1, 3), False, None),   # 被拎著：抓緊
    ({'eyes': 'open'}, [_sub('idle'), _sub('idle', oops_until=9e9)], (), False, None),          # 上面那隻出錯冒汗
    ({'eyes': 'open'}, [_sub('type'), _sub(leave=0.0)], (), False, None),                       # 上面那隻要走了：揮手
    ({'eyes': 'open'}, [_sub('type')], (), False, ('jump', 15, -6)),                            # 跳下去
    ({'eyes': 'open'}, [_sub('type')], (), False, ('poof', 17, 0)),                             # 落地「啵」
]

def tower_sheet(path, S=4, S2=3):
    """頭上的小 Clawd 塔：照實際的兩種倍率（本體 S、塔 S2）把本體和塔疊成一張圖，檢查外觀用（--sheet 會一起輸出）"""
    cw, ch = 70 * S2, 70 * S2
    cols = 5; rows_n = (len(TOWER_SCENES) + cols - 1) // cols
    W, H = cols * cw, rows_n * ch
    pix = bytearray(W * H * 4)
    for y in range(H):
        for x in range(W):
            v = 200 if ((x // 12) + (y // 12)) % 2 else 235
            pix[(y * W + x) * 4:(y * W + x) * 4 + 4] = bytes((v, v, v, 255))
    def put(ox, oy, rows, sc):
        for y, row in enumerate(rows):
            for x, c in enumerate(row):
                if not c: continue
                rgb = bytes((int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16), 255))
                for j in range(sc):
                    yy = oy + y * sc + j
                    if not 0 <= yy < H: continue
                    base = (yy * W + ox + x * sc) * 4
                    if ox + x * sc < 0 or ox + x * sc + sc > W: continue
                    pix[base:base + sc * 4] = rgb * sc
    for n, (bp, subs, offs, more, side) in enumerate(TOWER_SCENES):
        ox, oy = (n % cols) * cw, (n // cols) * ch
        gr = compose(bp, 0.5)
        bx0 = ox + cw // 2 - FEETX * S; by0 = oy + ch - 4 * S2 - GH * S           # 本體視窗左上角
        put(bx0, by0, gr.c, S)
        poses = [sub_pose(e[1], 0.5, e[0]) if isinstance(e, tuple) else sub_pose(e, 0.5, None) for e in subs]
        draws, feet = stack_draws(poses, offs)
        if more: draws.append((('d', 1), TCX + (offs[-1] if offs else 0), feet + 1))
        ground = T_BASE + ((GH - gr.top + 1) * S) // S2 - 1
        if side:
            kind, dx, dy = side
            draws.append((pose_key(sub_pose({'jump': 1, 'seed': 1}, 0.5, None)), TCX + dx, ground + dy) if kind == 'jump'
                         else (('p', 0.3), TCX + dx, ground))
        tx0 = bx0 + FEETX * S - TCX * S2; ty0 = by0 + gr.top * S - S - T_BASE * S2  # 塔視窗左上角（和 tower_step 一樣算）
        put(tx0, ty0, tower_rows(draws, T_BASE + math.ceil(17 * S / S2) + 1, ground), S2)
    write_png(path, W, H, pix)


def make_icon(path):
    """把 Clawd 畫成 Windows 圖示（.ico，內含 16～256 多種大小）。打包.bat 會用到。"""
    import zlib, struct
    def crop(pose):
        g = compose(pose, 0.5, ())
        pts = [(x, y) for y in range(GH) for x in range(GW) if g.c[y][x]]
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts) + 1
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts) + 1
        return g, x0, y0, x1 - x0, y1 - y0
    full = crop({'eyes': 'happy', 'blush': True})                     # 含手：大尺寸用
    small = crop({'eyes': 'happy', 'blush': True, 'noarms': True})    # 拿掉細手：小尺寸用，身體寬 16 格剛好 1x／2x／3x 填滿

    def render(n):
        gr, x0, y0, bw, bh = full if n >= 64 else small
        s = n // bw if n >= 64 else n / bw         # 大尺寸整數倍保持銳利（留不到 1 格邊）；小尺寸填滿，24 px 是 1.5 倍最近鄰
        ox, oy = (n - bw * s) / 2, (n - bh * s) / 2
        pix = bytearray(n * n * 4)
        for y in range(n):
            gy = int((y + 0.5 - oy) // s)
            if not 0 <= gy < bh: continue
            for x in range(n):
                gx = int((x + 0.5 - ox) // s)
                c = gr.c[y0 + gy][x0 + gx] if 0 <= gx < bw else None
                if c: pix[(y * n + x) * 4:(y * n + x) * 4 + 4] = bytes((int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16), 255))
        raw = b''.join(b'\x00' + bytes(pix[y * n * 4:(y + 1) * n * 4]) for y in range(n))
        def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
        return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', n, n, 8, 6, 0, 0, 0)) +
                chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))

    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = [render(n) for n in sizes]
    out = struct.pack('<HHH', 0, 1, len(sizes)); off = 6 + 16 * len(sizes)
    for n, d in zip(sizes, imgs):
        out += struct.pack('<BBBBHHII', n % 256, n % 256, 0, 0, 1, 32, len(d), off); off += len(d)
    with open(path, 'wb') as fh: fh.write(out + b''.join(imgs))


if __name__ == '__main__':
    if '--sheet' in sys.argv:
        sprite_sheet(sys.argv[sys.argv.index('--sheet') + 1]); sys.exit(0)
    if '--icon' in sys.argv:
        make_icon(sys.argv[sys.argv.index('--icon') + 1]); sys.exit(0)
    selftest = '--selftest' in sys.argv
    if selftest:
        # 和外面的環境隔開：真的全螢幕程式（看影片、玩遊戲）會讓 Clawd 躲起來、選單關掉；
        # 真的 Claude Code 正在跑時狀態檔有內容，會蓋掉測試設好的塔和連動狀態
        fullscreen_app = lambda hwnd: False
        if not os.environ.get('CLAWD_CC_FILE'):
            CC_PATH = os.path.join(os.path.dirname(CC_PATH), 'clawd_cc_selftest_%d.json' % os.getpid())
    def pump_window_events(R, limit=500):
        """自我測試用：只派送視窗事件（Mac 的全域熱鍵也在這裡），直到佇列空了。
        不用 R.update()：它會連排好的計時器（後面的其他測試）一起跑"""
        for _ in range(limit):
            if not R.tk.dooneevent(_tkinter.WINDOW_EVENTS | _tkinter.DONT_WAIT): break
    # 同時只能有一隻 Clawd（exe 和 .bat 都能開，避免不小心開出兩隻、搶 F9）
    if not selftest:
        if not P.single_instance(): sys.exit(0)       # 已經有一隻在跑了（Windows 用具名 mutex，Mac 用鎖檔）
    try:
        app = App(selftest=selftest)
        if selftest:
            R = app.root
            def press_toggle():
                if not app.hk.ok or not P.simulate_key(app.toggle_vk):   # F9 被別的 Clawd（例如正開著的 exe）佔走：不要真的按，會切到那一隻     # Mac 模擬按鍵要「輔助使用」權限：直接走 F9 會走的那條路
                    app.set_mode('pet' if app.mode == 'follow' else 'follow')
            res = []; lock = []
            def crashed(*exc): app.errors += 1; print('FAIL: 測試中途出錯', ''.join(traceback.format_exception(*exc)))
            R.report_callback_exception = crashed             # 測試函式自己丟例外也要算錯誤（Tk 預設只印出來，總數還是 0）
            def appear_check():                               # 啟動登場：桌寵模式一開始就在地板的土裡，還沒露出來
                if app.mode != 'pet': print('appear test: follow mode, skipped'); return
                m_ = app.mon_at(app.fx) or work_area(app.fx, app.fy - 4)
                body = any(c in (BODY, HI, SH, SIDE, EYE) for row in compose(burrow_pose('up', 0), 0.0).c for c in row)
                ok = app.burrow and app.burrow[0] == 'up' and not app.air and app.fy == m_[3] and m_[0] <= app.fx <= m_[2] and not body
                if not ok: app.errors += 1; print('appear FAIL: start', app.burrow, app.air, app.fx, app.fy, m_, body)
                app.carry = None                              # 後面的測試照時間表走，不等它展示小東西（小東西在 feature_test 測）
                def out():
                    if app.burrow or app.air or app.fy != m_[3]: app.errors += 1; print('appear FAIL: not out', app.burrow, app.air, app.fy, m_)
                    else: print('appear test: done')
                R.after(int(BURROW_UP * 1000) + 130, out)
            appear_check()
            R.after(500, lambda: lock.append((app.react('dizzy', 0.6), app.react('happy', 1.0, 'heart'))))
            R.after(1200, press_toggle)
            R.after(1600, lambda: res.append(app.mode))
            R.after(2400, lambda: app.set_size(2))
            R.after(3000, press_toggle)
            R.after(3400, lambda: res.append(app.mode))
            perch = []
            def drop_test():
                pl = window_platforms(18 * app.S, 13 * app.S)
                if not pl: perch.append('no window to test'); return
                h, y, x1, x2 = pl[0]
                app.fx, app.fy, app.vx, app.vy, app.air, app.on = (x1 + x2) / 2, y - 250, 0, 0, True, None
                app.plat_t = 0
                R.after(1100, lambda: perch.append(('landed on window' if app.on == h else f'NOT landed (on={app.on}, y={app.fy:.0f} vs {y})'))) 
            R.after(3600, drop_test)
            R.after(5400, lambda: print('drop test:', perch))
            def pose_test():
                for pp, fx in NEW_POSES: compose(pp, 0.5, fx)
                for k in ('huff', 'welcome', 'huh', 'startle'):   # 反應姿勢走一遍（含分段）
                    app.react_until = 0; app.react(k, 5.0)
                    for dtm in (0.1, 0.4, 0.9, 2.0, 4.5):
                        app.react_t0 = time.perf_counter() - dtm; q = {}; app.reaction_pose(q, k); compose(q, 0.5, ())
                app.react_until = 0
            def cc_test():                                    # 連動：用假資料（不碰狀態檔）檢查合併規則、子代理分開算、塔和各個姿勢
                w = time.time()
                def ss(st, age=0, ag=0): return {'state': st, 'ts': w - age, 'agents': {str(i): w for i in range(ag)}}   # 舊格式 agents
                def ag(st, age=0): return {'state': st, 'ts': w - age, 'start': w - age - 1}
                cases = [({'a': ss('listen'), 'b': ss('type')}, 'type', 0), ({'a': ss('type'), 'b': ss('ask')}, 'ask', 0),
                         ({'a': ss('type', CC_STALE + 5)}, None, 0), ({'a': ss('search', 0, 1), 'b': ss('listen', 0, 2)}, 'search', 3), ({}, None, 0),
                         ({'a': {'state': 'idle', 'ts': w, 'agents': {'x': ag('type'), 'y': ag('search')}}}, None, 2),          # 主代理閒著、子代理在忙
                         ({'a': {'state': 'idle', 'ts': w - 999, 'agents': {'x': ag('type', 30)}}}, None, 1),                  # 主代理逾時，子代理還在
                         ({'a': {'state': 'type', 'ts': w, 'agents': {'x': ag('type', CC_AGENT_TTL + 5), 'y': w - 10}}}, 'type', 1),   # 10 分鐘逾時、舊格式混用
                         ({'a': {'state': 'idle', 'ts': w, 'agents': {'x': {'state': 'type', 'ts': 'bad'}, 'y': None}}}, None, 0)]   # 壞資料
                for sess, st, n in cases:
                    app.cc_sessions = sess; app.cc_merge(time.perf_counter())
                    if (app.cc_state, app.cc_agents) != (st, n): app.errors += 1; print('cc merge FAIL:', (app.cc_state, app.cc_agents), '!=', (st, n))
                for st in CC_ORDER:
                    app.cc_state, app.cc_oops_until = st, time.perf_counter() + 1
                    q = {'eyes': 'open'}; app.cc_pose(q, 1.0, 0, 0); app.cc_overlay(q, time.perf_counter()); compose(q, 0.5, ())
                app.cc_state, app.cc_agents, app.cc_oops_until = None, 0, 0
                # 塔：4 隻子代理 → 畫 2 隻＋「．．．」；太重了不能無重力；一隻一隻結束 → 揮手、跳下去、啵；全部走完塔就收起來
                app.mode = 'pet'; app.held = False; app.air = False; app.zerog_until = 0
                subs = [(w + i, 's/a%d' % i, ('type', 'search', 'idle', 'type')[i], 0.0) for i in range(4)]
                app.tower = []; app.tower_sync(subs, time.perf_counter(), w)
                t0 = time.perf_counter()
                for k in range(40): app.tower_step(t0 + k * 0.03, {'walking': k % 2 == 0})
                drew = app.tw_key and any(d[0] == 'd' for d, _, _ in app.tw_key[0])
                if not (app.heavy() and app.tw_shown and drew): app.errors += 1; print('tower FAIL: heavy/shown/dots', app.heavy(), app.tw_shown, drew)
                if app.start_zerog(): app.errors += 1; app.zerog_until = 0; print('tower FAIL: zero-g while heavy')
                for i in range(4):
                    app.tower_sync(subs[i + 1:], t0, w)
                    for k in range(120): app.tower_step(t0 + 1.2 + k * 0.03, None)
                    t0 += 3.6
                    for e in app.tower: e['sx'] = None
                    if len(app.tower) != 3 - i: app.errors += 1; print('tower FAIL: left', len(app.tower), 'expected', 3 - i)
                if app.tw_shown or app.heavy(): app.errors += 1; print('tower FAIL: still shown after all left')
                for ctx in (None, 'held', 'air', 'dizzy'):        # 各種狀況的小 Clawd 姿勢都畫一遍
                    for e in (_sub('type'), _sub('search'), _sub('idle', oops_until=9e9), _sub(leave=0.0), _sub(jump=1.0), _sub(land=0.3)):
                        sprite(pose_key(sub_pose(e, 0.5, ctx)))
                for a_ in (0.0, 0.5, 0.9): sprite(('p', a_))
                tower_sheet(os.devnull)                           # 塔的整張圖也畫一遍（不留檔）
                app.cc_sessions = {}; app.tower = []
            def spin_test():                                  # 無重力自轉：用假的時間飄完 30 秒（不等），再試每一種提早結束
                def fail(msg): app.errors += 1; print('spin FAIL:', msg)
                keep = dict(vars(app)); keep_cfg = dict(app.cfg)
                lo, hi = (2 * math.pi / x for x in reversed(SPIN_TURN))
                clock = [time.perf_counter()]; H = 1 / 60
                def frame(draw=False):
                    clock[0] += H; app.mons_t = app.plat_t = clock[0]
                    p = app.step_pet(clock[0], H, -5000, -5000, 0, False)
                    app.spin_settle(p); app.cc_overlay(p, clock[0])
                    if draw: app.render(p, clock[0]); app.place()
                    return p
                def begin(secs=0):                            # 從地板正中間飄起來，先飄 secs 秒
                    l_, t_, r_, b_ = app.mon_at(app.fx) or work_area(app.fx, app.fy)
                    app.mode = 'pet'; app.held = app.air = app.hidden = False; app.burrow = app.launch = app.menu = None
                    app.on = app.on_rect = app.on_seg = None; app.tower = []; app.dnd_until = 0; app.react_until = 0
                    app.plats = []; app.fx, app.fy = (l_ + r_) / 2, b_; app.zerog = True; app.zerog_until = 0
                    app.cc_state = None; app.cc_oops_until = 0; app.effects = []; app.rainbow_until = 0
                    if not app.start_zerog(clock[0]): fail('飄不起來')
                    for _ in range(int(secs / H)): frame()
                try:
                    seen = set(); hits = 0; top_w = 0; jump = 0
                    begin()
                    while app.zerog_until:                    # 完整飄一次
                        want, a0, x0, y0 = app.spin_want, app.spin_a, app.fx, app.fy
                        homing = app.spin_home is not None
                        p = frame()
                        if not app.zerog_until: break
                        seen.add(int(app.spin_a / (math.pi / 4) + 1e-9) % 8); top_w = max(top_w, abs(app.spin_w))
                        jump = max(jump, math.hypot(app.fx - x0, app.fy - y0))
                        if app.spin_want != want:
                            hits += 1
                            if app.spin_want * want > 0 or abs(app.spin_want - want) < 0.05 or not lo - 0.11 <= abs(app.spin_want) <= hi + 0.11:
                                fail('撞牆後的轉速不對 %.2f -> %.2f' % (want, app.spin_want))
                    if len(seen) != 8: fail('沒有轉完一圈：%s' % sorted(seen))
                    if top_w > hi + 0.15: fail('轉太快 %.2f' % top_w)
                    if jump > 12 * app.f: fail('位置跳了 %.1f px' % jump)
                    a_end = (a0 + math.pi) % (2 * math.pi) - math.pi
                    if abs(a_end) > 0.02 or 'spin' in p or app.spin_a or not app.air: fail('結束時沒有回正 %.3f %s' % (a_end, p))
                    for side in (-1, 1):                      # 撞左右牆一定會改轉向
                        begin(2); app.spin_hit = -1e9; want = app.spin_want
                        app.fx = -1e6 if side < 0 else 1e6; app.vx = side * 100 * app.f; frame()
                        if app.spin_want * want >= 0: fail('撞牆沒有反過來轉')
                    # 提早結束：下一格（或在空中 SPIN_RIGHT 秒內）就是正的
                    def tower_heavy(): app.tower = [{'id': 'x', 'start': 0, 'leave': None}]
                    def grabbed(): app.held = True; app.held_t = clock[0]; app.grab = (0, 0); app.hist = []
                    ways = {'抓起來': grabbed, '關掉開關': app.toggle_zerog, '勿擾': lambda: app.set_dnd(30), '太重': tower_heavy,
                            '換模式': lambda: app.set_mode('follow'), '全螢幕躲起來': app.hide_now, '叫回來': app.recall}
                    for name, act in ways.items():
                        begin(4)
                        if not app.spin_a: fail(name + '：還沒開始轉')
                        act()
                        if name in ('換模式', '全螢幕躲起來', '叫回來'): p = {}     # 這幾種不走 step_pet，角度要馬上歸零
                        else:
                            for _ in range(1 if name == '抓起來' else int(SPIN_RIGHT / H) + 2): p = frame()
                        if app.spin_a or 'spin' in p: fail(name + '：歪歪的 %.2f' % app.spin_a)
                        if name != '抓起來' and app.zerog_until: fail(name + '：還在飄')
                        app.held = False
                        if name == '全螢幕躲起來': app.come_back(time.perf_counter(), 0, 0)
                    # 畫出來：「?」要完整、只有調色盤裡的顏色，畫完換回一般畫法要重畫
                    begin(3); app.cc_state = 'ask'
                    for k in range(24):
                        a = k * math.pi / 12; q = {'legs': 3, 'al': 0, 'ar': -2, 'eyes': 'open', 'spin': a}; app.cc_overlay(q, k * 0.1)
                        for left in (False, True):
                            q['badge_left'] = left; ic = compose_spin(q, k * 0.1)[1]
                            n = sum(c == BANG for row in ic.c for c in row)
                            if n != sum(r_.count('#') for r_ in Q_G) or any(ic.c[0][x] == BANG for x in range(GW)): fail('「?」被裁掉了 %.1f' % a)
                    p = frame(True); app.cc_state = 'ask'; p = frame(True)
                    if not p.get('ask') or app.spin_off != SPIN_DY or not app.spin_rows: fail('自轉時沒畫出「?」')
                    if not app.sprite:                        # 視窗真正顯示出來的每個像素（透明的地方抓到的是黑色）
                        R.update_idletasks(); px = P.window_pixels(app.hwnd, GW * app.S, GH * app.S) or fail('抓不到視窗畫面') or b''
                        cols = {px[i:i + 3] for i in range(0, len(px), 3)}
                        ok = {bytes.fromhex(c[1:]) for c in ('#000000', OUTLINE, BODY, HI, SH, SIDE, LEG, EYE, BANG)}
                        if cols - ok: fail('混到別的顏色 %s' % (cols - ok))
                        if not {bytes.fromhex(c[1:]) for c in ('#000000', BODY, OUTLINE, BANG)} <= cols: fail('自轉的畫面沒有顯示出來 %s' % cols)
                    app.render({'eyes': 'open'}, clock[0]); app.place()
                    if app.spin_off or app.spin_rows or app.last_key[0] == 'spin': fail('沒有換回一般畫法')
                    # 每格畫圖時間（現在的 S，和最大的 10）
                    ts = []
                    for S_ in (app.S, 10):
                        rects = grid_rects(compose_spin({'legs': 3, 'spin': 0.6}, 0)[0].c); t0 = time.perf_counter()
                        for k in range(20):
                            spin_raster(bytearray(bytes.fromhex(KEY[1:]) * (GW * GH * S_ * S_)), 3, S_, rects, k * 0.3, (), lambda c: bytes.fromhex(c[1:]) * (GW * S_))
                        ts.append('S=%d %.2f ms' % (S_, (time.perf_counter() - t0) / 20 * 1000))
                    print('spin test: done, wall hits %d, top speed %.2f rad/s, raster %s' % (hits, top_w, ', '.join(ts)))
                finally:                                      # 全部還原（位置、模式、開關…），視窗大小照原本的模式重設
                    keep['errors'] = app.errors               # 錯誤數不能還原，不然這裡的失敗不會算進總數
                    vars(app).update(keep); app.cfg.clear(); app.cfg.update(keep_cfg)
                    app.apply_size(); app.set_clickthrough(app.mode == 'follow'); app.render({'eyes': 'open'}, time.perf_counter()); app.place()
            def house_test():                                 # 小屋：字表涵蓋所有文字、每頁每種狀態畫一遍、每個感應區都叫得到 App
                import clawd_house, pixel_ui
                def fail(msg): app.errors += 1; print('house FAIL:', msg)
                app.open_house(); h = app.house               # 每個語言檔的缺字在 i18n_test 查
                keep = (app.mode, app.size, {s[0]: bool(getattr(app, s[0])) for s in clawd_house.SWITCHES})
                def sw(attr): return next(('sw', s[0], s[1]) for s in clawd_house.SWITCHES if s[0] == attr)
                for m in ('pet', 'follow'):                   # 兩種模式 × 四頁 × 每個感應區的 hover／按下／小紙條
                    app.mode = m
                    for tab in (0, 1, 2, clawd_house.LANG_TAB, clawd_house.SYS_TAB):
                        h.tab = tab; h.hover = h.pressed = h.tip = None; h.render()
                        for r in [g[4] for g in h.regions]:
                            h.hover = h.pressed = h.tip = r; h.render()
                h.hover = h.pressed = h.tip = None; app.mode = 'pet'
                for s in clawd_house.SWITCHES:                # 每個開關按兩下：切換、再切回來
                    if s[0] == 'perch_flee' and not app.perch: continue
                    b = bool(getattr(app, s[0]))
                    h.activate(sw(s[0]))
                    if bool(getattr(app, s[0])) == b: fail(s[0] + ' 沒有切換')
                    h.activate(sw(s[0]))
                    if bool(getattr(app, s[0])) != b: fail(s[0] + ' 沒有切回來')
                if app.perch: h.activate(sw('perch'))
                f = bool(app.perch_flee); h.activate(sw('perch_flee'))
                if bool(app.perch_flee) != f or h.enabled(sw('perch_flee')): fail('perch 關掉時「躲開」應該停用')
                if not app.perch: h.activate(sw('perch'))
                if bool(app.perch) != keep[2]['perch']: h.activate(sw('perch'))
                for i in (0, 1, 2):
                    h.activate(('size', i))
                    if app.size != i: fail(f'大小 {i}')
                    for m in ('pet', 'follow'):               # 大小預覽要和桌面上真正的 Clawd 一樣大
                        app.mode = m; app.apply_size()
                        if h.real_scale(i) != app.S: fail(f'{m} 大小 {i} 預覽倍率 {h.real_scale(i)} != 實際 {app.S}')
                    app.mode = 'pet'; app.apply_size()
                h.activate(('mode', 'follow'))
                if app.mode != 'follow': fail('模式 follow')
                app.rainbow_until = 0; h.activate(('act', 'rainbow'))
                if app.rainbow_until: fail('跟隨模式不該能表演')
                h.activate(('mode', 'pet'))
                if app.mode != 'pet': fail('模式 pet')
                h.activate(('act', 'rainbow'))
                if app.rainbow_until <= time.perf_counter(): fail('現在變色沒有呼叫 start_rainbow')
                app.rainbow_until = 0
                if pixel_ui.missing: fail('畫的時候遇到字表沒有的字：' + ''.join(sorted(pixel_ui.missing)))
                for k, v in keep[2].items():
                    if bool(getattr(app, k)) != v: fail(k + ' 沒有還原')
                if app.size != keep[1]: app.set_size(keep[1])
                if app.mode != keep[0]: app.set_mode(keep[0])
                h.hide()
                if h.is_open(): fail('hide 之後還開著')
                print('house test: done, scale x%d, glyphs %d' % (h.N, len(pixel_ui.GLYPHS)))
            def menu_test():                                  # 像素右鍵選單：字表、翻邊計算、開關、各選項回呼、點外面關閉
                import pixel_ui
                def fail(msg): app.errors += 1; print('menu FAIL:', msg)
                if pixel_ui.Surface(2, 2, pixel_ui.MENU_KEY).rgba(pixel_ui.MENU_KEY)[:4] != b'\x00\x00\x00\x00':
                    fail('透明像素沒有轉成全 0（premultiplied alpha）')
                its = app.menu_items()
                labels = [it[1] for it in its if it[0] != 'sep'] + [s[1] for it in its if it[0] == 'sub' for s in it[3]]
                miss = pixel_ui.missing_chars(labels)
                if miss: fail('字表沒有這些字（重跑 tools\\bake_font.py）：' + ''.join(sorted(miss)))
                if its[-1][3] != app.quit: fail('最後一項不是說掰掰')
                L = pixel_ui.menu_layout                      # (主寬高, 子寬高, 子選單列, 游標, 工作區) → (mx, my, sx, sy)
                for args, want in ((((100, 80), (50, 60), 30, (500, 300), (0, 0, 1000, 800)), (501, 301, 602, 331)),     # 中間：往右下
                                   (((100, 80), (50, 60), 30, (990, 790), (0, 0, 1000, 800)), (889, 709, 838, 739)),     # 右下角：往左上，子選單在左
                                   (((100, 80), (50, 60), 30, (850, 10), (0, 0, 1000, 800)), (851, 11, 800, 41)),        # 右邊放得下主選單、放不下子選單
                                   (((100, 80), (50, 60), 70, (-1900, 760), (-1920, 0, 0, 780)), (-1899, 679, -1798, 720))):   # 左邊的副螢幕（負座標）、子選單被往上推
                    got = L(*args)
                    if got != want: fail(f'翻邊 {args} -> {got}，應該是 {want}')
                class E: x_root, y_root = 400, 300
                was_mode, was_size = app.mode, app.size
                app.mode = 'pet'; app.on_menu(E); m = app.menu
                if not isinstance(m, pixel_ui.PixelMenu): fail('沒有開出像素選單（退回原生了？看 error.log）'); return
                m.render(); m.open_sub(); m.hover = ('s', 0); m.render()
                m._esc(); m._esc()
                if not m.closed or app.menu is not None: fail('Esc 沒有關掉選單')
                for i in (2, 0, 1):                           # 大小子選單的每一項
                    app.on_menu(E); m = app.menu; m.activate(('m', 2))
                    if not m.sub_open: fail('大小沒有打開子選單')
                    m.activate(('s', i)); R.update_idletasks()
                    if app.size != i or app.menu is not None: fail(f'選大小 {i}：size={app.size} menu={app.menu}')
                app.on_menu(E); m = app.menu                  # 鍵盤：Down → Enter = 打開小屋（Mac 走選單開著時註冊的全域熱鍵）
                m._cursor = lambda: (-99999, -99999); m._buttons = lambda: False   # 真的游標剛好停在選單上會改掉 hover
                if P.simulate_combo(0x28, plain=True):
                    pump_window_events(R); m._mac_poll()      # 事件迴圈先派送熱鍵，選單下一次輪詢才拿得到
                    P.simulate_combo(0x0D, plain=True); pump_window_events(R); m._mac_poll(); R.update_idletasks()
                    if not m.closed: fail('Mac：選單的 Down／Enter 熱鍵沒有作用')
                    if P.simulate_combo(0x28, plain=True): fail('選單關了，方向鍵熱鍵還沒放掉')
                else: m._move(1); m._enter(); R.update_idletasks()
                if not (app.house and app.house.is_open()): fail('打開 Clawd 小屋…沒有作用')
                else: app.house.hide()
                app.on_menu(E); m = app.menu                  # 點外面（假裝）→ 輪詢關掉；按在選單上不關；叫出選單那下右鍵不算
                m.prev_btn = True; m._buttons = lambda: True; m._cursor = lambda: (-99999, -99999); m._poll()
                if m.closed: fail('叫出選單時按著的鍵被當成點外面')
                m.prev_btn = False; m._cursor = lambda: (m.origin[0] + 10 * m.n, m.origin[1] + 10 * m.n); m._poll()
                if m.closed: fail('按在選單上卻關掉了')
                m.prev_btn = False; m._cursor = lambda: (-99999, -99999); m._poll()   # 放開後在外面重新按下
                if not m.closed: fail('點外面沒有關掉選單')
                app.on_menu(E); app.mode = 'follow'; app.menu._poll()
                if app.menu is not None: fail('切到跟隨模式選單沒關')
                app.mode = 'pet'
                if was_size != app.size: app.set_size(was_size)
                app.mode = was_mode
                print('menu test: done')
            def i18n_test():                                  # 多語言：語言檔格式、鍵、參數、缺字、排版寬度；退回繁中；切換語言時小屋和選單跟著換
                import clawd_house, pixel_ui
                def fail(msg): app.errors += 1; print('i18n FAIL:', msg)
                codes = i18n.available()
                if i18n.BASE not in codes: fail('找不到 lang\\zh-TW.json'); return
                for c in codes:
                    errs, todo = i18n.check(c)
                    for e in errs: fail(e)
                    miss = pixel_ui.missing_chars(i18n.shown_strings(c))
                    if miss: fail(f'{c}: 字表沒有這些字（重跑 tools\\bake_font.py）：' + ''.join(sorted(miss)))
                    for k, e in clawd_house.check_layout(c): fail(f'{c}: {k} {e}')
                    print(f'i18n {c}: {len(i18n.keys(c))}/{len(i18n.keys())} keys, {len(todo)} fall back to {i18n.BASE}')
                for p_ in i18n.problems: fail(p_)
                if i18n.t('house.title', 'xx-NONE') != i18n.t('house.title', i18n.BASE): fail('沒有的語言沒有退回繁中')
                if i18n.t('no.such.key') != 'no.such.key': fail('找不到的鍵沒有回傳鍵名')
                if 'X9' not in i18n.t('menu.size_item', name='X9'): fail('格式參數沒有代入')
                if i18n.t('menu.size_item', nope=1) != i18n.raw('menu.size_item'): fail('參數不對時沒有退回原句')
                for tag, want in (('zh-TW', 'zh-TW'), ('zh-HK', 'zh-TW'), ('zh_MO', 'zh-TW'), ('zh-Hant-TW', 'zh-TW'), ('zh-CN', 'zh-CN'),
                                  ('zh-SG', 'zh-CN'), ('zh-Hans-CN', 'zh-CN'), ('en-US', 'en'), ('ja-JP', 'en'), ('', 'zh-TW'), (None, 'zh-TW')):
                    if i18n.normalize(tag) != want: fail(f'normalize({tag!r}) = {i18n.normalize(tag)!r}，應該是 {want!r}')
                if i18n.resolve('zh-TW', lambda: 'en-US') != 'zh-TW' or i18n.resolve('auto', lambda: 1 / 0) != 'zh-TW': fail('resolve')
                try: print('system lang:', repr(P.system_lang()), '->', i18n.normalize(P.system_lang()))
                except Exception as e: fail(f'system_lang 出錯：{e!r}')
                was, was_cfg = i18n.current(), app.cfg.get('lang')
                app.open_house(); h = app.house
                for c in codes:                                # 每個語言：小屋四頁 × 每個感應區都畫一遍、右鍵選單也開一次
                    h.tab = clawd_house.LANG_TAB; h.hover = h.pressed = h.tip = None
                    if c != i18n.current():
                        h.activate(('lang', c))
                        if i18n.current() != c or app.cfg.get('lang') != c: fail(f'小屋換不到 {c}'); continue
                    if h.win.title() != i18n.t('house.title'): fail(f'{c}: 小屋標題沒換')
                    for tab in (0, 1, 2, clawd_house.LANG_TAB, clawd_house.SYS_TAB):
                        h.tab = tab; h.hover = h.pressed = h.tip = None; h.render()
                        for r in [g[4] for g in h.regions]:
                            h.hover = h.pressed = h.tip = r; h.render()
                    h.hover = h.pressed = h.tip = None
                    if app.menu_items()[0][1] != i18n.t('menu.open_house'): fail(f'{c}: 右鍵選單沒換語言')
                    if not app.sprite:
                        class E: x_root, y_root = 400, 300
                        app.on_menu(E)
                        if app.menu: app.menu.render(); app.menu.open_sub(); app.menu.render(); app.menu.close()
                if pixel_ui.missing: fail('換語言後畫的時候遇到字表沒有的字：' + ''.join(sorted(pixel_ui.missing)))
                app.set_lang(was); app.cfg['lang'] = was_cfg
                h.tab = 2; h.hide()
                print('i18n test: done, languages', codes)
            R.after(5440, cc_test)
            R.after(5445, spin_test)
            R.after(5450, pose_test)
            R.after(5460, house_test)
            R.after(5470, menu_test)
            R.after(5480, i18n_test)
            def system_test():                                # 系統頁：開機啟動（假的登錄機碼／暫存資料夾）、捷徑（暫存資料夾）、首次詢問、FPS、複製、連動狀態
                import clawd_house, tempfile, shutil
                def fail(msg): app.errors += 1; print('system FAIL:', msg)
                PM = sys.modules[P.autostart_set.__module__]  # platform_win／platform_mac：把位置換成測試用的，測完換回來
                if getattr(sys, 'frozen', False) is False and P.IS_WIN and app.launch_cmd() is not None: fail('.pyw 版不該有 launch_cmd')
                tmp = tempfile.mkdtemp(prefix='Clawd 測試 ')
                fake = [os.path.join(tmp, '搬家 後', 'Clawd.exe')]
                try:
                    if P.IS_WIN:
                        import winreg
                        keep = (PM.RUN_KEY, PM.APPROVED_KEY)
                        PM.RUN_KEY, PM.APPROVED_KEY = r'Software\ClawdSelftest\Run', r'Software\ClawdSelftest\Approved'
                    else:
                        keep = PM.LAUNCH_DIR; PM.LAUNCH_DIR = tmp
                    try:
                        if P.autostart_enabled(): fail('測試位置一開始就是開的')
                        if not P.autostart_set(True, fake) or not P.autostart_enabled(): fail('開機啟動打不開')
                        if P.IS_WIN:
                            if PM._reg_get(PM.RUN_KEY, PM.STARTUP_NAME) != f'"{fake[0]}"': fail('登錄值不是加引號的路徑')
                            PM._reg_set(PM.APPROVED_KEY, PM.STARTUP_NAME, 'x')   # 先建機碼
                            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PM.APPROVED_KEY, 0, winreg.KEY_SET_VALUE) as k:
                                winreg.SetValueEx(k, PM.STARTUP_NAME, 0, winreg.REG_BINARY, b'\x03' + bytes(11))   # 假裝在工作管理員停用
                            if P.autostart_enabled(): fail('工作管理員停用了卻還當作開著')
                            if P.autostart_sync(fake): fail('停用時不該改路徑')
                            if not P.autostart_set(True, fake) or not P.autostart_enabled(): fail('停用後再打開沒有生效')
                        moved = [os.path.join(tmp, 'new', 'Clawd.exe')]
                        if not P.autostart_sync(moved): fail('路徑變了沒有更新')
                        if P.autostart_sync(moved): fail('路徑一樣還在改')
                        if not P.autostart_set(False, moved) or P.autostart_enabled(): fail('開機啟動關不掉')
                    finally:
                        if P.IS_WIN:
                            for kk in (PM.RUN_KEY, PM.APPROVED_KEY, r'Software\ClawdSelftest'):
                                try: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, kk)
                                except OSError: pass
                            PM.RUN_KEY, PM.APPROVED_KEY = keep
                        else: PM.LAUNCH_DIR = keep
                    if P.HAS_SHORTCUT:                        # 真的跑一次 PowerShell，捷徑建在暫存資料夾（中文＋空白路徑）
                        if P.shortcut_exists(tmp): fail('暫存資料夾裡怎麼已經有捷徑')
                        if not P.shortcut_create([sys.executable], tmp) or not P.shortcut_exists(tmp): fail('捷徑建不起來')
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
                st = app.cc_link_state()
                if st not in ('live', 'old', 'none'): fail(f'cc_link_state={st!r}')
                # 首次詢問：勾一個按「好」、按「之後再說」、Esc；都只回呼一次、視窗關掉
                got = []
                d = clawd_house.SetupDialog(R, lambda a_, b_: got.append((a_, b_)))
                if P.IS_MAC and (P.msg(P.frame_handle(d.win), 'level', restype=P.c_long) or 0) < 3:
                    fail('Mac：首次詢問視窗沒有設成浮動層級（level < 3）')
                d.render(); d.activate(('chk', 'autostart')); d.hover = ('btn', 'ok'); d.render(); d.activate(('btn', 'ok')); d.activate(('btn', 'ok'))
                d2 = clawd_house.SetupDialog(R, lambda a_, b_: got.append((a_, b_))); d2.activate(('chk', 'shortcut')); d2.activate(('btn', 'later'))
                if got != [(False, True), (False, False)] or not d.closed or not d2.closed: fail(f'首次詢問回呼 {got}')
                esc_got = []
                d3 = clawd_house.SetupDialog(R, lambda a_, b_: esc_got.append((a_, b_))); d3.compose()   # 不支援捷徑的平台（Mac）不能出現捷徑那一列
                if any(r_[4] == ('chk', 'shortcut') for r_ in d3.regions) != bool(P.HAS_SHORTCUT): fail('首次詢問的捷徑列和 HAS_SHORTCUT 不一致')
                if P.IS_MAC:
                    d3.win.update_idletasks()
                    d3._cursor = lambda: (-99999, -99999); d3._mac_poll()
                    if P.simulate_combo(0x1B, plain=True): fail('Mac：游標不在首次詢問視窗上，卻註冊了全域 Esc 熱鍵')
                    d3._cursor = lambda: (d3.win.winfo_x() + 10, d3.win.winfo_y() + 10); d3._mac_poll()
                    if P.simulate_combo(0x1B, plain=True):
                        pump_window_events(R); d3._mac_poll()
                        if not d3.closed or esc_got != [(False, False)]: fail(f'Mac：首次詢問 Esc 熱鍵沒作用 closed={d3.closed} got={esc_got}')
                        if P.simulate_combo(0x1B, plain=True): fail('首次詢問關了，Esc 熱鍵還沒放掉')
                d3.close()
                calls = []
                was = (app.make_shortcut, app.set_autostart, app.hint_later, dict(app.cfg))
                app.make_shortcut = lambda: calls.append('sc'); app.set_autostart = lambda on: calls.append(('auto', on)); app.hint_later = False
                app.cfg['setup_asked'] = False; app.setup_done(True, True)
                if calls != ['sc', ('auto', True)] or not app.cfg.get('setup_asked'): fail(f'setup_done {calls} {app.cfg.get("setup_asked")}')
                app.make_shortcut, app.set_autostart, app.hint_later = was[:3]; app.cfg.clear(); app.cfg.update(was[3])
                # 小屋系統頁：FPS 鈕寫進 cfg、複製鈕（不碰真的剪貼簿）
                app.open_house(); h = app.house; h.tab = clawd_house.SYS_TAB; h.render()
                for key, choices in (('fps', clawd_house.FPS_CHOICES), ('idle_fps', clawd_house.IDLE_FPS_CHOICES)):
                    old = app.cfg.get(key)
                    for v in choices:
                        h.activate(('fps', key, v))
                        if app.cfg.get(key) != v: fail(f'{key} 選 {v} 沒寫進去')
                    app.cfg[key] = old
                for v_, want_ in ((75, 60), (100, 90), (60, 60), (1000, 120), (None, 30), ('x', 30)):   # 手動填的 FPS 亮最接近的檔位
                    if clawd_house.nearest(v_, clawd_house.FPS_CHOICES) != want_: fail(f'nearest({v_!r}) != {want_}')
                copied = []; real = P.copy_text                # 分兩次複製：第 1 行 → 第 2 行 → 「複製好了」→ 再按從第 1 行重來；換頁也重來
                P.copy_text = lambda s_, o_=None: copied.append(s_) or True
                try:
                    ph = [h.copy_phase()]
                    for _ in range(3): h.activate(('sys', 'copy')); h.render(); ph.append(h.copy_phase())
                    h.activate(('tab', 0)); ph.append(h.copy_phase()); h.tab = clawd_house.SYS_TAB
                finally: P.copy_text = real
                want = [CC_INSTALL[0], CC_INSTALL[1], CC_INSTALL[0]]
                if copied != want or ph != ['start', 'half', 'done', 'half', 'start']: fail(f'複製安裝指令 {copied} {ph}')
                h.copied_until = 0; h.copy_step = 0
                if h.enabled(('sys', 'autostart')) != bool(app.launch_cmd()): fail('開機啟動能不能按和 launch_cmd 不一致')
                h.tab = 2; h.hide()
                if pixel_ui_missing(): fail('系統頁／首次詢問遇到字表沒有的字：' + pixel_ui_missing())
                print('system test: done')
            R.after(5490, system_test)
            def feature_test():                               # 叫回來、勿擾、深度待機、電池省電、出錯跌一跤、恢復預設、兩個子選單
                import clawd_house, pixel_ui
                def fail(msg): app.errors += 1; print('feature FAIL:', msg)
                keep_cfg = dict(app.cfg); keep = (app.mode, app.size, {a_: getattr(app, a_) for a_ in ('perch', 'perch_flee', 'roam', 'fullscreen_hide', 'rainbow', 'zerog')})
                now = time.perf_counter()
                # 叫回來：在別的地方、在空中 → 主螢幕地板正中間的地洞爬出來，爬完揮手
                app.mode = 'pet'; app.fx, app.fy, app.air = -5000, -5000, True
                app.recall()
                l_, t_, r_, b_ = work_area(0, 0)
                if not (app.burrow and app.burrow[0] == 'up') or not (l_ <= app.fx <= r_): fail(f'叫回來沒有從主螢幕爬出來 burrow={app.burrow} fx={app.fx}')
                app.burrow = ('up', now - BURROW_UP - 0.1); app.step_burrow(time.perf_counter(), 0, 0)
                if app.reaction(time.perf_counter()) != 'welcome': fail('叫回來爬出來後沒有揮手')
                app.react_until = 0; app.hide_now(); app.recall()
                if app.hidden or not app.fs_snooze: fail('躲起來時叫回來，沒有出來或沒有暫停全螢幕躲')
                app.fs_snooze = False; app.burrow = None; app.recall_wave = False
                # 爬出來帶小東西：抽中 → 舉起來 → 演完放下；沒抽中 → 直接出來。說明泡泡要等演完
                rnd = random.random
                for roll, want in ((0.0, True), (0.999, False)):
                    random.random = lambda: roll
                    try: app.emerge(time.perf_counter())
                    finally: random.random = rnd
                    if bool(app.carry) != want: fail(f'爬出來帶小東西 roll={roll} carry={app.carry}')
                    if want:
                        app.burrow = ('up', time.perf_counter() - BURROW_UP - 0.01)
                        if not app.step_burrow(time.perf_counter(), 0, 0) or app.burrow[0] != 'show': fail('帶著小東西卻沒有舉起來')
                        app.burrow = ('show', time.perf_counter() - app.show_dur - 0.01)
                    else: app.burrow = ('up', time.perf_counter() - BURROW_UP - 0.01)
                    if app.step_burrow(time.perf_counter(), 0, 0) or app.burrow or app.carry or app.air: fail('爬出來沒有演完')
                # 全域組合鍵（Mac：Carbon 熱鍵；Windows 是輪詢，simulate_combo 回傳 False 就跳過）：Ctrl+Alt+H 叫回來
                app.burrow = None; app.react_until = 0; app.fx, app.fy, app.air = -5000, -5000, True
                if P.simulate_combo(RECALL_VK):
                    pump_window_events(R); app.step()
                    if not (app.burrow and app.burrow[0] == 'up'): fail(f'全域熱鍵 Ctrl+Alt+H 沒有叫回來 burrow={app.burrow}')
                    if app.combo_hit(RECALL_VK): fail('同一下熱鍵被算了兩次')
                app.burrow = None; app.recall_wave = False; app.react_until = 0; app.air = False
                # 勿擾：睡覺、點一下醒來伸懶腰；睡到叫醒；時間到自己醒
                app.air = False; app.set_dnd(30)
                if not app.dnd_on() or app.beh != 'sleep' or app.dnd_left() != 30: fail(f'勿擾 30 分 {app.dnd_left()} {app.beh}')
                app.pick_behavior(time.perf_counter())
                if app.beh != 'sleep': fail('勿擾時 pick_behavior 沒選睡覺')
                # 不依賴外面的狀況：真的 Claude Code 正在工作時狀態檔會有內容（cc_state），反應／泡泡也可能還在
                was_cc = app.cc_state; app.cc_state = None; app.react_until = 0; app.cc_oops_until = app.rainbow_until = 0
                app.fast = False; now_ = time.perf_counter(); app.calm_t = now_ - DEEP_IDLE_AFTER - 1
                app.update_calm(now_, app.fx + 9999, app.fy)
                if not app.deep or app.target_fps() != DEEP_IDLE_FPS:
                    fail(f'勿擾沒有進深度待機 deep={app.deep} fps={app.target_fps()} bubble={bool(app.bubble)} tw={app.tw_shown} err={app.err_pending}')
                app.cc_state = was_cc
                its = app.menu_items()
                if not any(it[0] == 'item' and it[3] == app.end_dnd for it in its): fail('勿擾時右鍵選單沒有「叫醒我」')
                app.press = (0, 0, now); app.held = False; app.on_release(None)
                if app.dnd_on() or app.reaction(time.perf_counter()) != 'stretch': fail('勿擾時點一下沒有醒來伸懶腰')
                app.react_until = 0; app.set_dnd(None)
                if app.dnd_left() is not None: fail('睡到叫醒的剩餘時間應該是 None')
                app.dnd_until = time.perf_counter() - 1; app.step()
                if app.dnd_until or app.reaction(time.perf_counter()) != 'stretch': fail('勿擾時間到沒有自己醒來')
                app.react_until = 0
                for k in ('stretch', 'trip'):                 # 新反應的每一段都畫一遍
                    for dtm in (0.1, 0.4, 1.0, 1.4, 2.0):
                        app.react_t0 = time.perf_counter() - dtm; q = {}; app.reaction_pose(q, k); q['moon'] = True; compose(q, 0.5, ())
                # 夢泡泡：到時間才出現、不和 Z 一起、醒來再睡要重新算；發呆小動作：到時間才做、做完會排下一個
                app.tower = []; app.sleep_seen = -1e9; tq = time.perf_counter(); q = {}; app.sleep_look(q, tq)
                if 'dream' in q or app.dream_at < tq + DREAM_FIRST[0]: fail('剛睡著就做夢')
                app.sleep_seen = app.dream_at; q = {}; app.sleep_look(q, app.dream_at)
                if 'dream' not in q or 'zzz' in q: fail(f'睡久了沒有夢泡泡 {q}')
                q = {}; app.sleep_look(q, app.sleep_seen + 5)
                if 'dream' in q: fail('醒來又睡著，夢泡泡還在')
                app.sleep_seen = -1e9; app.dream = None
                for k in FIDGETS:
                    app.fidget = None; app.idle_seen = app.fidget_at = tq; q = {'eyes': 'open'}; app.fidget_look(q, tq)
                    if not app.fidget: fail('發呆小動作沒有開始')
                    te = tq + FIDGETS[k] + 0.01; app.fidget = (k, tq); app.idle_seen = te; app.fidget_look(q, te)
                    if app.fidget or not FIDGET_EVERY[0] - 0.01 <= app.fidget_at - te <= FIDGET_EVERY[1]: fail(f'小動作 {k} 沒有結束或沒排下一個')
                    for i in range(12): compose(dict({'eyes': 'open'}, **fidget_pose(k, i * 0.1)), 0.5, ())
                app.idle_seen = 0
                # 落地分級：每一級每一段都畫一遍，壓扁的格數不超過級數，演完要回到原樣
                for v_, lv in ((200, 1), (550, 1), (1200, 2), (1500, 2)):
                    if land_level(v_) != lv: fail(f'落地分級 {v_} -> {land_level(v_)}')
                    for i in range(20):
                        q = land_pose(i * 0.02, lv); compose(q, 0.5, ())
                        if q.get('squash', 0) > lv: fail('落地壓太扁')
                    if land_pose(LAND_MAX, lv): fail('落地動畫沒有結束')
                # 電池：上限
                app.battery = True; app.deep = False; app.cfg['battery_saver'] = True; app.cfg['fps'] = 120; app.cfg['idle_fps'] = 60
                app.fast = True; a1 = app.target_fps(); app.fast = False; a2 = app.target_fps()
                app.cfg['battery_saver'] = False; app.fast = True; a3 = app.target_fps()
                if (a1, a2, a3) != (BATTERY_FPS, BATTERY_IDLE_FPS, 120): fail(f'電池省電 FPS {(a1, a2, a3)}')
                app.battery = None
                # 出錯：自我測試時不彈；不是自我測試時跌一跤＋泡泡
                real_log = LOG_PATH; globals()['LOG_PATH'] = os.devnull      # 假的錯誤不要寫進真的 error.log
                try: log('Traceback (selftest): 假的錯誤，測試出錯泡泡用')
                finally: globals()['LOG_PATH'] = real_log
                if not app.err_pending: fail('log 寫了例外卻沒有通知')
                app.show_oops(time.perf_counter())
                if app.err_pending or app.bubble: fail('自我測試時不該冒出錯泡泡')
                app.selftest = False; app.err_pending = True; app.err_t = -1e9; app.setup = None; app.close_hint()
                try:
                    app.show_oops(time.perf_counter())
                    if not app.bubble or app.reaction(time.perf_counter()) != 'trip': fail('出錯時沒有跌一跤冒泡泡')
                    app.close_hint(); app.react_until = 0; app.err_pending = True; app.show_oops(time.perf_counter())
                    if app.bubble: fail('ERR_QUIET 內又冒了泡泡')
                finally:
                    app.selftest = True; app.close_hint(); app.react_until = 0; app.err_pending = False
                # 恢復預設
                app.cfg['fps'] = 90; app.cfg['cross_cooldown'] = 5; app.cfg['lang'] = 'en'; app.toggle_rainbow(); app.set_size(2)
                app.reset_defaults()
                if app.cfg.get('fps') != 60 or 'cross_cooldown' in app.cfg or app.cfg.get('lang') != 'en' or not app.rainbow or app.size != 1:
                    fail(f'恢復預設 {app.cfg} rainbow={app.rainbow} size={app.size}')
                app.react_until = 0
                # 小屋：叫我回來、勿擾鈕、叫醒、省電開關、恢復預設要按兩下
                app.open_house(); h = app.house; h.tab = 0; h.render()
                calls = []; was_r, was_d = app.recall, app.reset_defaults
                app.recall = lambda: calls.append('recall'); app.reset_defaults = lambda: calls.append('reset')
                try:
                    h.activate(('cmd', 'recall'))
                    for m in (30, 60, None):
                        h.activate(('dnd', m)); h.render()
                        if not app.dnd_on(): fail(f'小屋勿擾 {m} 沒開')
                        h.activate(('cmd', 'wake'))
                        if app.dnd_on(): fail('小屋「叫醒」沒有作用')
                    app.react_until = 0
                    h.tab = clawd_house.SYS_TAB; b0 = app.cfg.get('battery_saver')
                    h.activate(('sys', 'battery'))
                    if app.cfg.get('battery_saver') == b0: fail('省電開關沒有切換')
                    h.activate(('sys', 'battery'))
                    h.activate(('sys', 'reset')); h.render()
                    if calls != ['recall'] or h.reset_phase() != 'confirm': fail(f'恢復預設按一下就做了 {calls}')
                    h.activate(('sys', 'reset')); h.render()
                    if calls != ['recall', 'reset'] or h.reset_phase() != 'done': fail(f'恢復預設按兩下沒做 {calls}')
                    for tip in ('keys', 'battery', 'reset', 'recall', 'dnd'):
                        h.tab = 0 if tip in ('recall', 'dnd') else clawd_house.SYS_TAB
                        h.hover = h.tip = ('help', tip); h.render()
                        if not h.help_items.get(tip) or h.overlay is None: fail(f'「？」{tip} 沒有說明框')
                    h.hover = h.tip = None
                finally:
                    app.recall, app.reset_defaults = was_r, was_d
                h.reset_done = 0; h.tab = 2; h.hide()
                # 右鍵選單：兩個子選單（大小、勿擾）各自打開，選勿擾 30 分（Mac 也跑：像素選單在 Mac 畫在 Sprite）
                class E: x_root, y_root = 400, 300
                app.on_menu(E); m = app.menu
                di = next(i for i, it in enumerate(m.items) if it[0] == 'sub' and it[2] == 'moon')
                m.activate(('m', 2)); m.render()
                if m.subitems is not m.items[2][3]: fail('大小子選單沒打開')
                m.activate(('m', di)); m.render()
                if not m.sub_open or m.subitems is not m.items[di][3]: fail('勿擾子選單沒打開')
                m.activate(('s', 0)); R.update()
                if not app.dnd_on() or app.dnd_left() != 30: fail('右鍵選單選勿擾 30 分沒有作用')
                app.dnd_until = 0; app.react_until = 0
                if pixel_ui_missing(): fail('新畫面遇到字表沒有的字：' + pixel_ui_missing())
                app.cfg.clear(); app.cfg.update(keep_cfg)
                for a_, v_ in keep[2].items():
                    if getattr(app, a_) != v_: getattr(app, 'toggle_' + a_)()
                if app.size != keep[1]: app.set_size(keep[1])
                if app.mode != keep[0]: app.set_mode(keep[0])
                print('feature test: done')
            def heart_test():                                 # 冒愛心：持續摸不中斷；別的事一發生就停，而且不會自己再冒
                def fail(msg): app.errors += 1; print('heart FAIL:', msg)
                g = globals(); real = {k: g[k] for k in ('cursor', 'key_down', 'fullscreen_app', 'time')}
                keep = dict(vars(app)); keep_cfg = dict(app.cfg)
                clock = [real['time'].perf_counter()]; mouse = [0, 0]; H = 1 / 60
                class Clock:                                  # 假的時間、滑鼠：不等、也不受使用者的滑鼠影響
                    perf_counter = staticmethod(lambda: clock[0])
                    def __getattr__(self, k): return getattr(real['time'], k)
                g.update(cursor=lambda: tuple(mouse), key_down=lambda vk: False, fullscreen_app=lambda h: False, time=Clock())
                app.cc_poll = app.welcome = app.save = app.roll_rare = lambda *a: None
                def frame(dx=0, dy=0): clock[0] += H; mouse[0] += dx; mouse[1] += dy; app.step()
                def hearts(): return app.reaction(clock[0]) in HEARTS or app.pet_meter > PET_THRESHOLD * app.f or any(k == 'heart' for k, _ in app.effects)
                def begin():
                    l_, t_, r_, b_ = work_area(0, 0)
                    app.mode = 'pet'; app.held = app.air = app.hidden = app.fleeing = app.sleeping = False; app.press = app.burrow = app.launch = app.menu = app.carry = None
                    app.zerog_until = app.dnd_until = app.cc_oops_until = app.rainbow_until = app.react_until = app.huh_end = app.setup_at = 0
                    app.on = app.on_rect = app.on_seg = app.cc_state = app.react_kind = None; app.tower = []; app.effects = []; app.reversals = []; app.pokes = []
                    app.perch = False; app.plats = []; app.pet_meter = 0.0; app.vx = app.vy = 0.0; app.err_pending = False
                    app.fx, app.fy = (l_ + r_) / 2, b_; app.beh = 'idle'; app.beh_until = clock[0] + 999; app.last = app.last_act = app.in_t = clock[0]
                    mouse[:] = [app.fx, app.fy - 5 * app.S]; app.prev_c = tuple(mouse); frame()
                def rub(secs, speed=600):                     # 在身上來回摸，回傳 (多久開始冒, 中間斷了幾格)
                    first = None; gap = 0; d = 1
                    for i in range(int(secs / H)):
                        if abs(mouse[0] + d * speed * app.f * H - app.fx) > 6 * app.S: d = -d
                        frame(d * speed * app.f * H)
                        if app.reaction(clock[0]) == 'pet': first = i * H if first is None else first
                        elif first is not None: gap += 1
                    return first, gap
                def still(name, secs=4):                      # 游標停著不動：一格都不能冒
                    for i in range(int(secs / H)):
                        frame()
                        if hearts(): fail('%s：第 %d 格又冒愛心' % (name, i)); return
                try:
                    took = []
                    for speed in (600, 200):
                        begin(); first, gap = rub(6, speed); took.append(first)
                        if first is None or gap: fail('一直摸（%d px/s）沒冒或中斷 %s' % (speed, (first, gap)))
                    begin(); app.cc_state = 'type'; frame()
                    if rub(3)[0] is None: fail('連動狀態沒變時摸不出愛心')
                    begin(); rub(20); n = 0                   # 摸很久再停手：很快就停
                    while hearts() and n < 600: frame(); n += 1
                    if n * H > (PET_MAX - PET_THRESHOLD) / PET_DECAY + 0.7: fail('停手後還冒了 %.1f 秒' % (n * H))
                    for shake in (False, True):               # 拎起（甩動）→ 放開 → 落地
                        begin(); rub(3); app.on_press(None); mouse[1] -= 60 * app.f; app.on_motion(None)
                        if not app.held: fail('沒有拎起來')
                        for i in range(60): frame((40 if i // 6 % 2 else -40) * app.f if shake else 0, -2 * app.f)
                        if hearts(): fail('拎著時還在冒愛心')
                        app.on_release(None); n = 0
                        while (app.air or n < 2) and n < 600: frame(); n += 1; mouse[:] = [app.fx, app.fy - 5 * app.S]; app.prev_c = tuple(mouse)
                        if app.air: fail('沒有落地')
                        still('甩完落地' if shake else '拎起放下')
                    begin(); app.press = (*mouse, clock[0]); app.on_release(None)      # 點一下的愛心也一樣
                    if app.reaction(clock[0]) != 'happy': fail('點一下沒有愛心')
                    app.fall_off(0); app.fy -= 60 * app.f; frame(); still('點一下後掉落', 2)
                    acts = {'起跳': lambda: app.launch_to(app.fx + 50, app.fy - 50 * app.f, clock[0]), '鑽地': lambda: setattr(app, 'burrow', ('down', clock[0])),
                            '躲起來': app.hide_now, '無重力': lambda: app.start_zerog(clock[0]), '換模式': lambda: app.set_mode('follow'),
                            '連動開始': lambda: setattr(app, 'cc_state', 'ask'), '連動出錯': lambda: setattr(app, 'cc_oops_until', clock[0] + 1)}
                    for name, act in acts.items():
                        begin(); rub(3)
                        if not hearts(): fail(name + '：一開始就沒有愛心')
                        act(); frame(); frame(); still(name, 1)
                        if app.hidden: app.come_back(clock[0], *mouse)
                        if app.mode != 'pet': app.set_mode('pet')
                    for kind in ('dizzy', 'startle', 'huff', 'trip', 'stretch', 'switch'):
                        begin(); rub(3)
                        if not app.react(kind, 1.0) or app.reaction(clock[0]) != kind: fail(kind + ' 沒有取代愛心')
                        still(kind, 3)
                    print('heart test: done, first heart %s s' % ' / '.join('%.2f' % x for x in took if x is not None))
                finally:
                    g.update(real); keep['errors'] = app.errors
                    for k in ('cc_poll', 'welcome', 'save', 'roll_rare'): vars(app).pop(k, None)
                    vars(app).update(keep); app.cfg.clear(); app.cfg.update(keep_cfg); app.last = time.perf_counter()
                    app.apply_size(); app.set_clickthrough(app.mode == 'follow'); app.render({'eyes': 'open'}, time.perf_counter()); app.place()
            R.after(5448, heart_test)
            def last_tests():                                 # 前一個完全跑完才排下一個：feature_test 裡的 R.update() 會連排好的計時器一起跑，不能讓它們疊在一起
                try: feature_test()
                finally: R.after(200, output_then_perf)
            def output_then_perf():
                try: output_test()
                finally: R.after(0, perf_phase)
            R.after(5495, last_tests)
            def output_test():                                # 畫面輸出：視窗真正顯示的內容和 compose() 逐像素比、點擊穿透、藏起來再出現、GDI 洩漏、交不出去時的退路
                def fail(msg): app.errors += 1; print('output FAIL:', msg)
                if app.sprite: print('output test: skipped (native sprite)'); return
                keep = dict(vars(app)); keep_cfg = dict(app.cfg)
                def expect(rows, S):                          # 照定義放大（不用 render() 的寫法）：每個螢幕像素 = 它所在那一格的顏色
                    rgb = [[bytes.fromhex(c[1:]) if c and c != KEY else b'\0\0\0' for c in row] for row in rows]
                    return b''.join(rgb[y // S][x // S] for y in range(len(rows) * S) for x in range(len(rows[0]) * S))
                def check(tag, hwnd, rows, S, pos):
                    w, h = len(rows[0]) * S, len(rows) * S; want = expect(rows, S)
                    for _ in range(10):                       # Tk 圖片要等 Tk 重畫、桌面更新後才看得到，最多等 10 次；最後一定要每個像素都對
                        pump_window_events(R); R.update_idletasks(); got = P.window_pixels(hwnd, w, h)
                        if got == want: break
                    if got != want: fail('%s：畫面不對，差 %s 個像素' % (tag, sum(got[i:i + 3] != want[i:i + 3] for i in range(0, len(want), 3)) if got else '全部'))
                    r_ = P.RECT(); P.user32.GetWindowRect(hwnd, P.ctypes.byref(r_))
                    if (r_.l, r_.t, r_.r - r_.l, r_.b - r_.t) != (*pos, w, h): fail('%s：視窗位置或大小不對 %s，應該是 %s' % (tag, (r_.l, r_.t, r_.r - r_.l, r_.b - r_.t), (*pos, w, h)))
                poses = [{'eyes': 'open'}, {'sit': True, 'eyes': 'closed', 'zzz': 1.2}, {'eyes': 'happy', 'blush': True, 'hop': 3}, burrow_pose('down', 0.5)]
                def look(tag):
                    for p in poses:
                        app.render(p, 5.0); app.place(); check(tag, app.hwnd, compose(p, 5.0, ()).c, app.S, app.geom)
                    app.render(poses[0], 5.0); app.place(); R.update_idletasks(); P.keep_on_top(app.hwnd); P.window_pixels(app.hwnd, 1, 1)
                    S = app.S; x, y = app.geom                # 身體點得到、透明的角落點不到
                    if P.window_at(x + FEETX * S, y + (GH - 7) * S) != app.hwnd: fail(tag + '：點不到身體')
                    if P.screen_pixel(x + FEETX * S, y + (GH - 7) * S) != bytes.fromhex(BODY[1:]): fail(tag + '：身體在螢幕上的顏色不對（透出後面的東西？）')
                    if app.lw and not set(app.lw.view[3::4]) <= {0, 255}: fail(tag + '：有半透明的像素')
                    if P.window_at(x + 1, y + 1) == app.hwnd: fail(tag + '：透明的地方沒有穿透')
                try:
                    l_, t_, r_, b_ = work_area(0, 0)
                    app.mode = 'pet'; app.held = app.air = app.hidden = False; app.burrow = None; app.effects = []; app.rainbow_until = 0; app.tower = []
                    app.fx, app.fy = (l_ + r_) / 2, (t_ + b_) / 2; app.apply_size(); app.set_clickthrough(False)
                    want_lw = not P.IS_MAC and not os.environ.get('CLAWD_TK_IMAGE')
                    if bool(app.lw) != want_lw or bool(app.tw_lw) != want_lw: fail('輸出方式不對 %s %s' % (app.lw, app.tw_lw))
                    for size in (0, 1, 2):
                        app.size = size; app.apply_size(); look('大小 %d' % size)
                    for _ in range(5): app.fx += 11; app.place()
                    check('移動', app.hwnd, compose(poses[0], 5.0, ()).c, app.S, app.geom)
                    # 移動後換大小：不能被 Tk 搬回舊位置
                    app.size = 1; app.apply_size(); R.update_idletasks(); look('移動後換大小')
                    app.hide_now(); app.come_back(5.0, 0, 0); app.burrow = None; app.carry = None; look('藏起來再出現')
                    w = time.time(); app.tower_sync([(w, 's/a', 'type', 0.0), (w + 1, 's/b', 'search', 0.0)], 5.0, w)      # 塔
                    drawn = []; tr = app.tower_render; app.tower_render = lambda rows, cmap: (drawn.append(rows), tr(rows, cmap))
                    for k in range(20): app.tower_step(5.0 + k * 0.05, poses[0])
                    del app.tower_render
                    check('塔', app.tw_hwnd, drawn[-1], app.S2, app.tw_geom)
                    app.tower = []; app.tower_hide()
                    n0 = P.gdi_objects()
                    for k in range(30):                       # 反覆換大小、藏起來再出現：GDI 物件不能越來越多
                        app.size = k % 3; app.apply_size(); app.render(poses[k % 4], 5.0); app.place()
                        if k % 5 == 0: app.hide_now(); app.come_back(5.0, 0, 0); app.burrow = None
                    R.update_idletasks()
                    if P.gdi_objects() > n0 + 5: fail('GDI 物件越來越多 %d -> %d' % (n0, P.gdi_objects()))
                    if want_lw:                               # 執行到一半交不出去：先每格重試，超過時間改用 Tk 圖片，畫面和點擊都一樣
                        real_log = LOG_PATH; globals()['LOG_PATH'] = os.devnull
                        try:
                            app.size = 1; app.apply_size(); look('弄壞之前'); lw = app.lw; h0, lw.h = lw.h, 1
                            app.render(poses[2], 5.0); app.place()
                            if app.lw is not lw or lw.bad is None: fail('失敗一次就放棄了')
                            lw.h = h0; app.place()
                            if lw.bad is not None: fail('恢復後沒有重新計時')
                            check('重試成功', app.hwnd, compose(poses[2], 5.0, ()).c, app.S, app.geom)
                            lw.h = 1; app.render(poses[0], 5.0); app.place(); lw.bad -= P.LAYERED_GIVE_UP + 1; app.place()
                            if app.lw or not app.img: fail('一直交不出去卻沒有改用 Tk 圖片')
                            look('改用 Tk 圖片')
                        finally: globals()['LOG_PATH'] = real_log
                        app.open_output(); look('換回來')
                        if not app.lw or app.img: fail('沒有換回直接輸出')
                    print('output test: done, %s, GDI %d -> %d' % ('layered' if app.lw else 'tk image', n0, P.gdi_objects()))
                finally:                                      # 還原；視窗和輸出可能重建過，這幾個不能還原
                    for k_ in ('hwnd', 'lw', 'tw', 'tw_hwnd', 'tw_lw', 'tw_cv', 'tw_item', 'tw_img', 'img', 'errors', 'bgra', 'bgra2'): keep[k_] = getattr(app, k_, None)
                    vars(app).pop('tower_render', None); vars(app).update(keep); app.cfg.clear(); app.cfg.update(keep_cfg)
                    app.tower_hide(); app.apply_size(); app.set_clickthrough(app.mode == 'follow'); app.render({'eyes': 'open'}, time.perf_counter()); app.place()
            # 效能：待機（站著發呆）、睡覺（睡很久了）、走路各量 PERF_DUR 秒：實際 FPS、每格 step／render 平均毫秒、本程序 CPU%
            perf_out = []
            def perf_state(beh):
                now = time.perf_counter()
                app.fullscreen_hide = False; app.mode = 'pet'; app.held = False; app.press = None   # 不存檔，只是量測時別躲起來
                app.air = False; app.on = app.on_rect = app.on_seg = None; app.zerog_until = 0; app.launch = None
                app.react_until = 0; app.effects = []; app.rainbow_until = 0; app.cc_state = None
                app.squash_t = app.hop_t = -9                     # 前面的塔測試用未來的時間點跑過 tower_step，這裡歸零
                l_, t_, r_, b_ = app.mon_at(app.fx) or work_area(app.fx, app.fy)
                app.fx = (l_ + r_) / 2; app.fy = b_
                app.beh = beh; app.beh_until = now + 999; app.walk_dir = 1
                app.calm_t = now - 999                            # 已經很久沒動靜（深度待機要的條件）
            def perf_phase(i=0):
                phases = (('idle', 'idle'), ('sleep', 'sleep'), ('walk', 'walk'))
                if i >= len(phases):
                    for line in perf_out: print(line)
                    app.quit(); return
                name, beh = phases[i]
                perf_state(beh)
                def start():
                    perf_state(beh); app.perf[:] = [0.0, 0.0, 0]
                    c0, w0 = P.cpu_time(), time.perf_counter()
                    def done():
                        w = time.perf_counter() - w0; c = P.cpu_time() - c0
                        st, rn, n = app.perf
                        perf_out.append('perf %-5s: %5.1f fps | step %.3f ms | render %.3f ms | cpu %4.1f%%'
                                        % (name, n / w, st / max(1, n) * 1000, rn / max(1, n) * 1000, c / w * 100))
                        perf_phase(i + 1)
                    R.after(int(PERF_DUR * 1000), done)
                R.after(PERF_SETTLE, start)
        app.mainloop()
        if selftest:
            print('hotkey registered:', app.hk.ok, '| mode after toggle presses:', res)
            print('reaction lock (dizzy accepted, happy blocked) ->', lock)
            pl = window_platforms(18 * app.S, 13 * app.S)
            print('window platforms found:', len(pl), [(y, b - a) for _, y, a, b in pl[:8]])
            print('selftest errors:', app.errors, ' avg fps: %.0f' % (app.frames / (time.perf_counter() - app.t_start)))
            sys.exit(1 if app.errors else 0)
    except Exception:
        log(traceback.format_exc())
        if selftest: raise
