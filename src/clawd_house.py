# -*- coding: utf-8 -*-
"""Clawd 小屋：設定視窗（純 tkinter 像素風，「地洞收藏室」造型）

由 clawd_pet.pyw 的 App.open_house() 建立，掛在主程式的 tk.Tk（app.root）底下，共用同一個 mainloop。
關掉只是收起來（withdraw），再開一次叫出同一個視窗。
所有設定都透過 App 現有的 toggle_* / set_mode / set_size / set_lang / start_rainbow / start_zerog 改，改完馬上生效並存檔。

畫法：整個視窗是一張 Canvas 上的一張圖。每次狀態變了，就在 W×H 的邏輯畫布（pixel_ui.Surface）重畫一次，
再用整數倍 N 放大顯示（N 打開時照主螢幕倍率算一次，之後固定，見 docs/11 第 30 條）。
滑鼠事件換算回邏輯座標，對照畫的時候記下的感應區（self.regions）。

文字全部從 lang\\*.json 來（i18n.t），各語言的字寬不同：會變長的地方（頁籤、說明板、圖例、標題木牌）照字量排，
其他欄位有寬度上限，check_layout() 量給 --selftest 和 tools\\lang_check.py 看（見 docs/17-多語言.md）。
"""
import os, random, sys, time
import tkinter as tk
import pet_platform as P
import pixel_ui as px
import i18n
from i18n import t
from pixel_ui import (OUTLINE, BODY, HI, SH, LEG, EYE, BANG, QC, SWEAT, HOLE, SOIL, KEYON, WHITE,
                      ICON_RAINBOW, PAL_RAINBOW, ICON_ROCKET, PAL_ROCKET, SPARK, clawd, text_width, wrap, line_fits, is_wide)

W, H = 240, 344                  # 邏輯畫布大小
PX, PY, PW, PH = 30, 46, 204, 272   # 羊皮紙面板
TAB_X, TAB_Y, TAB_H = 4, PY + 4, 46  # 頁籤：最矮 TAB_H（中文兩個字剛好）
TAB_H_MAX, TAB_SPACE = 62, 6     # 字比較長的語言頁籤會變高，最多 TAB_H_MAX（再高下面兩個圖示頁籤就擠出面板）；頁籤之間隔 TAB_SPACE
LANG_TAB_H = 26                  # 下面只有圖示的「語言」「系統」頁籤
PV_W, PV_H = 20, 12              # 大小預覽：站著的 Clawd 含外框佔幾格

# 各欄位的字寬上限（邏輯像素，1 倍字；中文一個字約 13、英文字母約 5～7）。check_layout() 照這些量
TITLE_MAX = W - 62 - 32          # 標題木牌：2 倍字放不下就自動改 1 倍字，1 倍也要 ≤ 這個
HEAD_W = PW - 16                 # 每頁第一行：左邊標題 + 右邊灰色提示加起來
CARD_W = (PW - 26) // 2          # 互動頁、模式頁的兩張大卡片
SIZE_COL = (PW - 16) // 3        # 大小：三欄
SLOT_W = 58                      # 習慣頁的收藏格
BOARD_W = PW - 32                # 說明板（自動切行，最多 BOARD_LINES_MAX 行）
BOARD_LINES_MAX = 3
NOTE_W = PW - 8                  # 每頁最下面一行灰字（置中）
FOLLOW_W, FOLLOW_LINES = PW - 42, 3   # 互動頁：跟著滑鼠時舞台上的說明
SYS_W = PW - 18                  # 系統頁：一列的寬
SYS_LINE_W = SYS_W - 8           # 系統頁：連動那一行（標題＋「？」＋燈號＋狀態）
TIP_FINE = False                 # 「？」說明框的字用比較小的倍率畫（tip_scale）；False＝和小屋其他字一樣大
TIP_W = 240 if TIP_FINE else 180 # 說明框的字寬上限（說明框自己的格子；自動切行，最多 TIP_LINES 行）
TIP_LINES = 4
FPS_LABEL_W = 70                 # 系統頁：「移動時 FPS」這種標題（右邊是 4 顆數字鈕）
COPY_W = SYS_W - 30              # 系統頁：「複製安裝指令」按鈕（右邊站一隻小 Clawd）
FPS_CHOICES = (30, 60, 90, 120)  # 系統頁可選的移動 FPS（settings.json 的 fps；tick 每格讀，馬上生效）
IDLE_FPS_CHOICES = (15, 30, 60)  # 可選的待機 FPS（idle_fps）
COPIED_SHOW = 4.0                # 按了複製之後，「複製好了」顯示幾秒
RESET_CONFIRM = 3.0              # 「全部恢復預設」按第一下後，幾秒內再按一次才真的恢復
RESET_DONE_SHOW = 2.0            # 恢復好了，「恢復好了！」顯示幾秒
RECALL_W = SYS_W - 16            # 互動頁「叫我回來」按鈕（右邊是「？」）
DND_BTN_H = 15                   # 互動頁勿擾那一排數字鈕的高
SETUP_W = 208                    # 首次詢問對話框的寬（邏輯像素）
MENU_TEXT_MAX = 150              # 右鍵選單一項（選單會照字變寬，這只是別讓它太寬）
SAMPLE = {'key': 'F12', 'alt': 'Option'}   # 量寬度時代入最長的參數

SKY, GRASS, GRASS_D = '#cfe9f2', '#6ccf5a', '#3f8f3a'
PARCH, PARCH_D, PARCH_L = '#f8e9cf', '#d9bf9f', '#fffaf0'
INK, MUTED = '#3a2a22', '#a08a7a'
TIP_INK = '#6a5446'              # 「？」說明框的說明文字（字比較小，用深一點的灰褐）
SLOT, SLOT_ON, SLOT_D, SLOT_L = '#5a3a28', '#6a4630', '#3a2418', '#7a5238'
GOLD, GOLD_D, GOLD_L = '#ffd84a', '#c99a1c', '#fff2a8'
TAB_OFF, TAB_HOV = '#a87850', '#c99a6a'
LAMP_OFF = '#5a4a44'
OK_GREEN, WARN = '#3f8f3a', '#a0603c'

# Win32／Mac 的呼叫都在平台層（pet_platform → platform_win.py／platform_mac.py）

TABS = ('house.tab.perform', 'house.tab.mode', 'house.tab.habits')   # 第 4、5 個頁籤（LANG_TAB、SYS_TAB）是語言、系統，只有圖示
LANG_TAB, SYS_TAB = 3, 4
ICON_TABS = {LANG_TAB: 'house.lang.title', SYS_TAB: 'house.sys.title'}   # 圖示頁籤停一下冒的小紙條
MODES = (('pet', 'house.mode.pet'), ('follow', 'house.mode.follow'))
SIZES = ('size.small', 'size.medium', 'size.large')

# ── 收藏格的小圖示（2 倍大畫） ──
ICON_PERCH = ['.hhhhhhh.', '.beebeeb.', '.bbbbbbb.', '..l.l.l..', 'kkkkkkkkk', 'kqqqqqqqk', 'kwwwwwwwk', 'kwwwwwwwk', 'kkkkkkkkk']
ICON_FLEE = ['k..........', 'kk...hhhhhh', 'kwk.-bebbeb', 'kwwk-bbbbbb', 'kwkk..l..l.', 'kk.........', '...--......']
ICON_ROAM = ['kkkkk.kkkkk', 'kqqqk.kqqqk', 'kqqqkykqqqk', 'kqqqyyyqqqk', 'kkkkkykkkkk', '..k.....k..', '.kkk...kkk.']
ICON_HIDE = ['kkkkkkkkk', 'kqqqqqqqk', 'kqqqqqqqk', 'kqqqqqqqk', 'kkkkkkkkk', '...k.k...', '.hhhhhhh.', '.bebbbeb.']
PAL = {'k': OUTLINE, 'h': HI, 'b': BODY, 'e': EYE, 'l': LEG, 'q': QC, 'w': '#f4efe0', 'y': GOLD, '-': '#e8eef5'}
ICON_LOCK = ['.kkk.', 'k...k', 'kkkkk', 'kyyyk', 'kkkkk']
SHOVEL = ['....kk', '...kgk', '..kgk.', '.kwk..', 'kwk...', 'kk....']
ICON_GLOBE = ['..kkkkk..', '.kqgqqwk.', 'kqgggqqqk', 'kqqggqggk', 'kqqgqqggk', 'kqqqqqgqk', 'kgqqqqqqk', '.kggqqqk.', '..kkkkk..']
PAL_GLOBE = {'k': OUTLINE, 'q': '#5ab4ff', 'g': GRASS, 'w': WHITE}
ARROW_DOWN = ['kkkkkkk', '.kyyyk.', '..kyk..', '...k...']
CHECK = ['......kk', '.....kk.', 'kk..kk..', '.kkkk...', '..kk....']
ICON_GEAR = ['...kgk...', '.kkgggkk.', '.kgggggk.', 'kggdkdggk', 'kggkokggk', 'kggdkdggk', '.kgggggk.', '.kkgggkk.', '...kgk...']
PAL_GEAR = {'k': OUTLINE, 'g': '#d8d2e2', 'd': '#9a94a8', 'o': BODY}
HELP_ICON = ['..kkkkk..', '.kwwwwwk.', 'kwwqqqwwk', 'kwwwwqwwk', 'kwwwqqwwk', 'kwwwqwwwk', 'kwwwwwwwk', '.kwwqwwk.', '..kkkkk..']   # 系統頁的「？」
HELP_KEYS = {'autostart': ('house.sys.autostart', 'house.sys.autostart_help'), 'shortcut': ('house.sys.shortcut', 'house.sys.shortcut_help'),
             'fps': ('house.sys.fps', 'house.sys.fps_help'), 'idle_fps': ('house.sys.idle_fps', 'house.sys.idle_fps_help'),
             'cc': ('house.sys.cc_title', 'house.sys.cc_help'), 'battery': ('house.sys.battery', 'house.sys.battery_help'),
             'reset': ('house.sys.reset', 'house.sys.reset_help'),
             'recall': ('house.perform.recall', 'house.perform.recall_help'), 'dnd': ('house.perform.dnd_name', 'house.perform.dnd_help')}   # 「？」說明框：(標題, 說明)
KEY_LINES = ('house.keys.toggle', 'house.keys.toggle2', 'house.keys.recall', 'house.keys.quit')   # 底下那行旁邊的「？」：快捷鍵一覽（一鍵一行）
DND_KEYS = {30: 'house.perform.dnd_30', 60: 'house.perform.dnd_60', None: 'house.perform.dnd_forever'}
ICON_BATT = ['kkkkkkkk.', 'kggggggkk', 'kggggggkk', 'kggggggkk', 'kkkkkkkk.']   # 系統頁「拔插頭就省電」：g 照現在有沒有插電換顏色
MOON_ART = ['.yyy', 'yy..', 'yy..', 'yy..', '.yyy']                      # 勿擾的小月亮
DND_CHOICES_H = (30, 60, None)                                            # 勿擾可選幾分鐘（和 clawd_pet 的 DND_CHOICES 一樣；None＝睡到叫醒）
ICON_UNDO = ['..k.....', '.kk.....', 'kkkkkk..', '.kk...k.', '..k...k.', '......k.', '..kkkk..']   # 「全部恢復預設」：繞回來的箭頭
ICON_RECALL = ['..k..', '.kyk.', 'kyyyk', '..y..', '..y..', '.....', 'hhhhh']  # 「叫我回來」：從地洞往上的箭頭
ICON_POWER = ['...k...', '.k.k.k.', 'k..k..k', 'k.....k', 'k.....k', '.k...k.', '..kkk..']
ICON_SCREEN = ['kkkkkkkkk', 'kqqqqqqqk', 'kqbbbqqqk', 'kqbebqqqk', 'kqqqqqqqk', 'kkkkkkkkk', '...kkk...', '..kkkkk..']
PAL_SCREEN = {'k': OUTLINE, 'q': '#cfe9f2', 'b': BODY, 'e': EYE}

# (屬性名, App 的切換方法, 圖示, 調色盤)；格子上的短名、完整名稱、說明在語言檔的 house.sw.<屬性名>.short／name／desc
SWITCHES = (
    ('perch', 'toggle_perch', ICON_PERCH, PAL),
    ('perch_flee', 'toggle_perch_flee', ICON_FLEE, PAL),
    ('roam', 'toggle_roam', ICON_ROAM, PAL),
    ('fullscreen_hide', 'toggle_fullscreen_hide', ICON_HIDE, PAL),
    ('rainbow', 'toggle_rainbow', ICON_RAINBOW, PAL_RAINBOW),
    ('zerog', 'toggle_zerog', ICON_ROCKET, PAL_ROCKET),
)
STATE_KEYS = {'on': 'house.habits.on', 'off': 'house.habits.off', 'disabled': 'house.habits.disabled'}


# ── 文字（code=None 就是目前的語言；check_layout 會傳別的語言進來量） ──
def sw_text(attr, part, code=None): return t(f'house.sw.{attr}.{part}', code)
def need_perch(code=None): return t('house.habits.need_perch', code, perch=sw_text('perch', 'short', code))
def state_label(st, code=None): return t(STATE_KEYS[st], code)


def desc_lines(attr, st, code=None):
    """說明板的說明（切好行）：(各行, 其中前幾行是灰字；剩下的是「要先打開…」的警告色)"""
    bw = text_width(state_label(st, code)) + 8                    # 右上角狀態小牌子擋住第一行的右邊
    d = wrap(sw_text(attr, 'desc', code), BOARD_W, BOARD_W - bw - 2)
    if st == 'disabled': return d[:1] + wrap(need_perch(code), BOARD_W), 1
    return d, len(d)


def board_lines(code=None):
    """說明板要留幾行（整個語言取最多的，滑來滑去板子才不會忽大忽小）"""
    n = len(wrap(t('house.habits.board_empty', code), BOARD_W))
    for s in SWITCHES:
        for st in (('on', 'off', 'disabled') if s[0] == 'perch_flee' else ('on', 'off')):
            n = max(n, len(desc_lines(s[0], st, code)[0]))
    return max(2, n)


def _tab_stacked(name): return bool(name) and all(is_wide(c) for c in name)


def _tab_need(name):
    """頁籤要多高：中日文一個字一個字往下排（每字 15 格），其他語言整串轉 90° 像書背"""
    return 15 * len(name) + 16 if _tab_stacked(name) else text_width(name) + 16


def tab_height(code=None): return min(TAB_H_MAX, max([TAB_H] + [_tab_need(t(k, code)) for k in TABS]))


def tab_y(i, th):
    """第 i 個頁籤的上緣：先排三個字的頁籤（高 th），再排圖示頁籤（高 LANG_TAB_H）"""
    n = min(i, len(TABS))
    return TAB_Y + n * (th + TAB_SPACE) + max(0, i - len(TABS)) * (LANG_TAB_H + TAB_SPACE)


def cc_label(st, code=None): return t('house.sys.cc_' + st, code)


def help_text(k, code=None, **kw):
    """「？」說明框的內容：(標題, 切好行的說明)。kw＝代入的參數（key、alt）；'keys' 是快捷鍵一覽，一鍵一行"""
    kw = {'key': 'F9', 'alt': P.ALT_NAME, **kw}
    if k == 'keys': return t('house.keys.title', code), [r for kk in KEY_LINES for r in wrap(t(kk, code, **kw), TIP_W)]
    a, b = HELP_KEYS[k]
    return t(a, code), wrap(t(b, code, **kw), TIP_W)


def nearest(v, choices):
    """設定裡的 FPS 最接近哪一個檔位（不是數字就當第一個）"""
    try: return min(choices, key=lambda c: (abs(c - float(v)), c))
    except (TypeError, ValueError): return choices[0]


def tip_scale(n):
    """說明框的字幾倍大（小屋其他東西是 n 倍）：100%／125%（n=2）→ 1 倍＝俐方體原本的 11px；150%（3）→ 2；200%（4）→ 2"""
    return max(1, n * 2 // 3) if TIP_FINE else n


def legend_width(code=None):
    """習慣頁最下面的圖例（開、關、鎖頭＋要先打開…）總寬"""
    return 10 + sum(10 + text_width(state_label(st, code)) + 9 for st in ('on', 'off')) + 2 + 8 + text_width(need_perch(code))


def check_layout(code):
    """這個語言的字放不放得進小屋和右鍵選單：回傳 [(鍵, 說明)]，空的＝都放得下。--selftest 和 tools\\lang_check.py 用"""
    errs = []
    def T(k): return t(k, code, perch=sw_text('perch', 'short', code), name=t('size.medium', code), **SAMPLE)
    def fit(k, limit, s=None):
        s = T(k) if s is None else s
        w = max(text_width(l) for l in s.split('\n'))
        if w > limit: errs.append((k, f'太寬：{w} > {limit}「{s}」'))
    def lines(k, width, most, s=None):
        rows = wrap(T(k) if s is None else s, width)
        bad = [r for r in rows if not line_fits(r, width)]
        if len(rows) > most: errs.append((k, f'切成 {len(rows)} 行，最多 {most} 行（寬 {width}）：{rows}'))
        if bad: errs.append((k, f'有一段太長、切不開（寬 {width}）：{bad}'))
    fit('house.title', TITLE_MAX)
    fit('house.footer', W - 24)
    for k in TABS:
        need = _tab_need(T(k))
        if need > TAB_H_MAX: errs.append((k, f'頁籤放不下：中日文最多 3 個字，其他語言最多 {TAB_H_MAX - 16} 寬（現在 {need - 16}）'))
    for a, b in (('house.perform.title', 'house.perform.hint'), ('house.habits.title', 'house.habits.hint'),
                 ('house.lang.title', 'house.lang.hint')):
        if text_width(T(a)) + 8 + text_width(T(b)) > HEAD_W:
            errs.append((a, f'和 {b} 同一行，加起來 {text_width(T(a)) + 8 + text_width(T(b))} > {HEAD_W}'))
    fit('house.mode.title', HEAD_W)
    if text_width(T('house.mode.size_title')) + 12 + text_width(T('house.mode.size_hint')) > HEAD_W:
        errs.append(('house.mode.size_title', f'和 house.mode.size_hint 同一行，加起來太寬（> {HEAD_W}）'))
    for k in ('house.perform.rainbow', 'house.perform.zerog', 'house.mode.pet', 'house.mode.follow'): fit(k, CARD_W - 6)
    for k in SIZES: fit(k, SIZE_COL - 4)
    for k in ('house.perform.note', 'house.mode.note', 'house.lang.note'): fit(k, NOTE_W)
    lines('house.perform.follow_note', FOLLOW_W, FOLLOW_LINES)
    lines('house.habits.board_empty', BOARD_W, BOARD_LINES_MAX)
    for k in ('house.habits.click_on', 'house.habits.click_off'): fit(k, BOARD_W)
    fit('house.habits.need_perch', BOARD_W)
    for k in STATE_KEYS.values(): fit(k, 40)
    if legend_width(code) > PW - 2:
        errs.append(('house.habits.need_perch', f'圖例（開、關、{need_perch(code)}）加起來 {legend_width(code)} > {PW - 2}'))
    for s in SWITCHES:
        fit(f'house.sw.{s[0]}.short', SLOT_W - 4)
        fit(f'house.sw.{s[0]}.name', BOARD_W)
        for st in (('on', 'off', 'disabled') if s[0] == 'perch_flee' else ('on', 'off')):
            rows, _ = desc_lines(s[0], st, code)
            if len(rows) > BOARD_LINES_MAX:
                errs.append((f'house.sw.{s[0]}.desc', f'切成 {len(rows)} 行，最多 {BOARD_LINES_MAX} 行：{rows}'))
            if not all(line_fits(r, BOARD_W) for r in rows):
                errs.append((f'house.sw.{s[0]}.desc', f'有一段太長、切不開（寬 {BOARD_W}）：{rows}'))
    fit('house.lang.hello', PW - 30)
    if tab_y(SYS_TAB, TAB_H_MAX) + LANG_TAB_H > PY + PH - 4:
        errs.append(('house.tab', f'頁籤疊起來超出面板（TAB_H_MAX={TAB_H_MAX} 太大）'))
    for b in ('house.sys.hint', 'house.sys.need_exe'):
        if text_width(T('house.sys.title')) + 8 + text_width(T(b)) > HEAD_W:
            errs.append(('house.sys.title', f'和 {b} 同一行，加起來 {text_width(T("house.sys.title")) + 8 + text_width(T(b))} > {HEAD_W}'))
    on_w = max(text_width(state_label(st, code)) for st in ('on', 'off'))
    for k in ('house.sys.autostart', 'house.sys.shortcut', 'house.sys.shortcut_done', 'house.sys.shortcut_busy', 'house.sys.shortcut_fail'):
        fit(k, SYS_W - 30 - 12 - max(on_w + 18, 16))                 # 右邊還有「？」
    for k in ('house.sys.fps', 'house.sys.idle_fps'): fit(k, FPS_LABEL_W)
    for st in ('live', 'old', 'none'):
        need = text_width(T('house.sys.cc_title')) + 12 + 8 + 10 + text_width(cc_label(st, code))
        if need > SYS_LINE_W: errs.append((f'house.sys.cc_{st}', f'和 house.sys.cc_title、「？」同一行，加起來 {need} > {SYS_LINE_W}'))
    for hk, (a_, b_) in HELP_KEYS.items():
        fit(a_, TIP_W); lines(b_, TIP_W, TIP_LINES)
    fit('house.keys.title', TIP_W)
    for k in KEY_LINES: fit(k, TIP_W)
    fit('house.perform.recall', RECALL_W - 24)
    dnd_l = 7 + 4 + text_width(T('house.perform.dnd')) + 4 + 9 + 6
    dnd_b = sum(max(20, text_width(T(k)) + 8) + 2 for k in DND_KEYS.values())
    if dnd_l + dnd_b > SYS_W: errs.append(('house.perform.dnd', f'勿擾那一排（標題＋「？」＋三顆鈕）加起來 {dnd_l + dnd_b} > {SYS_W}'))
    wake_b = max(20, text_width(T('house.perform.wake')) + 8)
    for k in ('house.perform.dnd_left', 'house.perform.dnd_held'):
        need = 11 + text_width(t(k, code, min=60)) + 6 + wake_b
        if need > SYS_W: errs.append((k, f'勿擾中那一排（月亮＋字＋「叫醒」鈕）加起來 {need} > {SYS_W}'))
    on_w2 = max(text_width(state_label(st, code)) for st in ('on', 'off')) + 18
    if 12 + text_width(T('house.sys.battery')) + 4 + 9 + 6 + on_w2 > SYS_W:
        errs.append(('house.sys.battery', f'和「？」、開關同一行，太寬（> {SYS_W}）'))
    for k in ('house.sys.reset', 'house.sys.reset_confirm', 'house.sys.reset_done'): fit(k, SYS_W - 40)
    for k in ('house.sys.copy', 'house.sys.copy2', 'house.sys.copied'): fit(k, COPY_W - 8)
    for k in ('house.sys.note', 'house.sys.half_note', 'house.sys.copied_note'): fit(k, NOTE_W)
    fit('setup.ask', SETUP_W - 28)
    for k in ('setup.shortcut', 'setup.autostart'): fit(k, SETUP_W - 44)
    fit('setup.note', SETUP_W - 20)
    for k in ('setup.ok', 'setup.later'): fit(k, (SETUP_W - 36) // 2 - 8)
    fit('_meta.name', PW - 18 - 28, i18n.name_of(code))
    for k in ('menu.open_house', 'menu.size', 'menu.quit'): fit(k, MENU_TEXT_MAX)
    return errs


def _dim(c):
    """關掉的格子：圖示顏色壓暗、偏灰"""
    r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
    m = (r + g + b) // 3
    return '#%02x%02x%02x' % ((r + m * 2) // 4 + 20, (g + m * 2) // 4 + 14, (b + m * 2) // 4 + 8)


def _icon_path():
    """開發版用旁邊的 clawd.ico；exe 版直接用 exe 自己的圖示"""
    if getattr(sys, 'frozen', False): return sys.executable
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'clawd.ico')
    return p if os.path.exists(p) else None


def _scale_for(dpi, work_w, work_h):
    """整數倍率：100% → 2、125% → 2、150% → 3、200% → 4；螢幕放不下就再縮"""
    n = px.ui_scale(dpi)
    while n > 1 and (W * n > work_w - 40 or H * n > work_h - 80): n -= 1
    return n


class House:
    def __init__(self, app):
        self.app = app
        self.polling = False
        self.N = 0
        self.tab = 2                     # 一打開先看「習慣」頁（開關最常用）
        self.hover = self.pressed = self.tip = None
        self.tip_job = None
        self.regions = []; self.poll_job = None
        self.last_key = None
        self.title_lang = None
        self.copied_until = 0            # 兩行都複製完後，「複製好了」顯示到這個時間
        self.copy_step = 0               # 下一次按複製要放第幾行（0＝第 1 行 marketplace add、1＝第 2 行 plugin install）
        self.reset_until = 0             # 「全部恢復預設」按了第一下：到這個時間前再按一次才恢復
        self.reset_done = 0              # 恢復好了：「恢復好了！」顯示到這個時間
        rnd = random.Random(7)           # 泥土裡的小顆粒，固定位置
        self.specks = [(rnd.randrange(W), rnd.randrange(40, H), rnd.choice((1, 2)), rnd.choice((HOLE, '#a0704c', '#704a32')))
                       for _ in range(300)]

        w = self.win = tk.Toplevel(app.root, bg=SOIL)
        w.withdraw()
        self._set_title()
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.hide)      # 按 X 只是收起來，Clawd 照樣在桌面
        ic = _icon_path()
        if ic and P.IS_WIN:                            # Mac 上 iconbitmap 會變成標題列的文件代表圖示（空白檔案圖）
            try: w.iconbitmap(ic)
            except Exception: pass
        self.img = tk.PhotoImage(master=w)             # 顯示用的圖要一直留著參考（docs/13）
        self.cv = tk.Canvas(w, highlightthickness=0, bd=0, bg=SOIL)
        self.cv.create_image(0, 0, image=self.img, anchor='nw')
        self.pv_cache = {}               # 大小預覽的小圖（照實際大小，見 _preview_img）
        self.pv_place = []
        self.pv_items = [self.cv.create_image(0, 0, anchor='nw', state='hidden') for _ in SIZES]
        self.cv.pack()
        self.cv.bind('<Motion>', self.on_motion)
        self.cv.bind('<Leave>', self.on_leave)
        self.cv.bind('<ButtonPress-1>', self.on_press)
        self.cv.bind('<ButtonRelease-1>', self.on_release)
        w.bind('<Escape>', lambda e: self.hide())
        self._set_scale(2)
        w.update_idletasks()
        self._show_in_taskbar()

    # ── 視窗 ──
    def _hwnd(self):
        return P.frame_handle(self.win)

    def _set_title(self):
        """視窗標題跟著語言（工作列上看到的也是這個）"""
        cur = i18n.current()
        if cur != self.title_lang: self.win.title(t('house.title')); self.title_lang = cur

    def _show_in_taskbar(self):
        """主程式的視窗是 WS_EX_TOOLWINDOW（不上工作列）；小屋要明確設成 APPWINDOW 才會出現在工作列"""
        try:
            P.app_window(self._hwnd())
        except Exception:
            pass

    def _set_scale(self, n):
        """換放大倍率（只在收起來的時候換）：圖和畫布直接設成 W×n、H×n 實體像素"""
        if n == self.N: return
        self.N = n
        self.img.configure(width=W * n, height=H * n)
        self.cv.configure(width=W * n, height=H * n)
        self.last_key = None

    def show(self):
        w = self.win
        if w.state() == 'withdrawn':
            # 開在游標所在的螢幕；倍率一律照主螢幕（第 24、30 條），之後拖到別的螢幕也不變
            (l, t_, r, b), _ = P.monitor_at(*P.cursor())            # 游標所在螢幕的工作區
            self._set_scale(_scale_for(P.primary_dpi(), r - l, b - t_))
            self.hover = self.pressed = self.tip = None
            ww, wh = W * self.N, H * self.N
            w.geometry(f'+{max(l, l + (r - l - ww) // 2)}+{max(t_, t_ + (b - t_ - wh) // 3)}')
        self._show_in_taskbar()
        w.deiconify(); w.lift(); w.focus_force()
        self.refresh()
        if not self.polling:
            self.polling = True; self.poll_job = w.after(400, self._poll)

    def hide(self):
        self.polling = False
        if self.poll_job: self.win.after_cancel(self.poll_job); self.poll_job = None     # 馬上重開時才不會多排一份
        self.copy_step = 0
        self._cancel_tip()
        self.win.withdraw()

    def is_open(self):
        try: return self.win.winfo_exists() and self.win.state() != 'withdrawn'
        except Exception: return False

    def _poll(self):
        """F9、右鍵選單也會改模式和大小，開著的時候定時同步畫面"""
        if not self.polling or not self.app.alive: self.polling = False; return
        try: self.refresh()
        except Exception: pass
        self.poll_job = self.win.after(400, self._poll)

    def refresh(self):
        self.render()

    # ── 狀態 ──
    def _sw_state(self, attr):
        a = self.app
        if attr == 'perch_flee' and not a.perch: return 'disabled'
        return 'on' if getattr(a, attr) else 'off'

    def enabled(self, rid):
        if rid is None: return False
        k = rid[0]
        if k == 'act': return self.app.mode == 'pet'
        if k == 'sw': return self._sw_state(rid[1]) != 'disabled'
        if k == 'tab': return rid[1] != self.tab
        if k == 'mode': return rid[1] != self.app.mode
        if k == 'size': return rid[1] != self.app.size
        if k == 'lang': return rid[1] != i18n.current()
        if k == 'cmd': return True                   # 叫我回來、叫醒
        if k == 'dnd': return True
        if k == 'sys':
            if rid[1] == 'autostart': return bool(self.app.launch_cmd())
            if rid[1] == 'shortcut': return self._shortcut() in ('none', 'fail')
            return True
        if k == 'fps': return self.app.cfg.get(rid[1]) != rid[2]   # 亮著的是最接近的檔位，但設定值不剛好等於它時還是能按（按了才寫入）
        if k == 'help': return False                 # 「？」只是指著看說明，不能按
        return True

    def _shortcut(self):
        st = self.app.shortcut_state()
        return st if st in ('unsupported', 'busy', 'exists', 'fail') else 'none'

    def _cc(self):
        st = self.app.cc_link_state()
        return st if st in ('live', 'old') else 'none'

    def _sys_key(self):
        """系統頁的狀態（重畫的判斷用；只在系統頁時讀登錄檔、捷徑、狀態檔）"""
        if self.tab != SYS_TAB: return None
        a = self.app
        return (bool(a.launch_cmd()), a.autostart_on(), self._shortcut(), self._cc(), a.cfg.get('fps'), a.cfg.get('idle_fps'),
                self.copy_phase(), a.cfg.get('battery_saver', True), a.battery, self.reset_phase())

    def reset_phase(self):
        """「全部恢復預設」鈕：'idle'／'confirm'（按了一下，等第二下）／'done'（剛恢復好）"""
        now = time.perf_counter()
        if now < self.reset_until: return 'confirm'
        return 'done' if now < self.reset_done else 'idle'

    def copy_phase(self):
        """「複製安裝指令」走到哪：'start'（還沒按）／'half'（第 1 行複製了，等著複製第 2 行）／'done'（兩行都複製了，顯示 COPIED_SHOW 秒）"""
        if self.copy_step == 1: return 'half'
        return 'done' if time.perf_counter() < self.copied_until else 'start'

    def key_name(self):
        """切換模式的熱鍵名稱（App.key_name：settings.json 的 toggle_key，預設 F9）"""
        return self.app.key_name()

    # ── 滑鼠 ──
    def hit(self, e):
        n = self.N or 1
        x, y = e.x // n, e.y // n
        for rx, ry, rw, rh, rid in reversed(self.regions):
            if rx <= x < rx + rw and ry <= y < ry + rh: return rid
        return None

    def _cancel_tip(self):
        if self.tip_job:
            try: self.win.after_cancel(self.tip_job)
            except Exception: pass
        self.tip_job = None

    def _set_hover(self, rid):
        if rid == self.hover: return
        self.hover = rid
        self._cancel_tip(); self.tip = None
        if rid and (rid[0] == 'sw' or (rid[0] == 'tab' and rid[1] in ICON_TABS)):   # 停一下才冒小紙條，晃過去不會一直閃
            self.tip_job = self.win.after(350, self._show_tip, rid)
        elif rid and rid[0] == 'help':               # 「？」本來就是要看說明的，等短一點
            self.tip_job = self.win.after(120, self._show_tip, rid)
        self.cv.configure(cursor='hand2' if self.enabled(rid) else '')
        self.render()

    def _show_tip(self, rid):
        self.tip_job = None
        if self.hover == rid: self.tip = rid; self.render()

    def on_motion(self, e): self._set_hover(self.hit(e))

    def on_leave(self, e):
        self.pressed = None
        self._set_hover(None)

    def on_press(self, e):
        rid = self.hit(e)
        self.pressed = rid if self.enabled(rid) else None
        self._cancel_tip(); self.tip = None
        self.render()

    def on_release(self, e):
        rid, p = self.hit(e), self.pressed
        self.pressed = None
        if p is not None and rid == p: self.activate(p)
        self.cv.configure(cursor='hand2' if self.enabled(self.hover) else '')
        self.render()

    def activate(self, rid):
        """按下某個感應區（滑鼠放開時；--selftest 也直接呼叫）"""
        if not self.enabled(rid): return
        k = rid[0]
        if k == 'tab': self.tab = rid[1]; self.copy_step = 0; self.reset_until = 0   # 換頁：複製安裝指令從第 1 行重來、恢復預設要重按
        elif k == 'cmd': self.app.recall() if rid[1] == 'recall' else self.app.end_dnd()
        elif k == 'dnd': self.app.set_dnd(rid[1])
        elif k == 'act': self.do_rainbow() if rid[1] == 'rainbow' else self.do_zerog()
        elif k == 'mode': self.on_mode(rid[1])
        elif k == 'size': self.on_size(rid[1])
        elif k == 'sw': self.on_switch(rid[1], rid[2])
        elif k == 'lang': self.app.set_lang(rid[1])
        elif k == 'sys': self.on_sys(rid[1])
        elif k == 'fps': self.app.set_fps(rid[1], rid[2])
        self.render()

    # ── 動作 ──
    def do_rainbow(self):
        if self.app.mode != 'pet': return
        self.app.start_rainbow(time.perf_counter())

    def do_zerog(self):
        if self.app.mode != 'pet': return
        self.app.start_zerog(time.perf_counter())

    def on_mode(self, m):
        if m != self.app.mode: self.app.set_mode(m)

    def on_size(self, i):
        if i != self.app.size: self.app.set_size(i)

    def on_sys(self, what):
        if what == 'autostart': self.app.toggle_autostart()
        elif what == 'shortcut': self.app.make_shortcut()
        elif what == 'copy':                             # 分兩次：先第 1 行，再第 2 行，最後「複製好了」
            step = self.copy_step
            if self.app.copy_install(step):
                self.copy_step = 1 - step
                self.copied_until = time.perf_counter() + COPIED_SHOW if step == 1 else 0
        elif what == 'battery': self.app.toggle_battery_saver()
        elif what == 'reset':                            # 按兩下才恢復：第一下變成「再按一次就恢復」
            now = time.perf_counter()
            if now < self.reset_until:
                self.reset_until = 0; self.reset_done = now + RESET_DONE_SHOW
                self.app.reset_defaults()
            else:
                self.reset_until = now + RESET_CONFIRM

    def on_switch(self, attr, meth):
        if self._sw_state(attr) != 'disabled': getattr(self.app, meth)()

    # ── 畫 ──
    def compose(self):
        """畫出整個小屋（邏輯畫布）；tools\\house_shot.py 也直接拿它存圖"""
        self.regions = []
        self.pv_place = []               # 模式頁才會填：大小預覽 Clawd 的實體像素位置
        self.help_items = {}             # 系統頁才會填：「？」的位置和它說明的項目範圍
        self.overlay = None              # 系統頁的說明框：(實體 x, 實體 y, 細格子畫布, 倍率)，render() 疊上去
        sf = px.Surface(W, H, SOIL)
        self._frame(sf)
        (self._page_perform, self._page_mode, self._page_habits, self._page_lang, self._page_sys)[self.tab](sf)
        self._tab_tip(sf)
        self._help_tip(sf)
        return sf

    def render(self):
        a = self.app
        key = (self.N, self.tab, self.hover, self.pressed, self.tip, a.mode, a.size, i18n.current(),
               tuple(bool(getattr(a, s[0])) for s in SWITCHES), self._sys_key(), a.dnd_left() if self.tab == 0 else None)
        if key == self.last_key: return
        self.last_key = key
        self._set_title()
        sf = self.compose()
        sf.show(self.win, self.img, self.N)
        if self.overlay:                 # 說明框的字比較小：另外用自己的倍率放大，直接蓋進大圖的那個位置
            ox, oy, fine, s = self.overlay
            small = tk.PhotoImage(master=self.win, data=fine.ppm(), format='PPM')
            self.win.tk.call(self.img, 'copy', small, '-zoom', s, s, '-to', ox, oy)
        self._place_previews()

    # ── 大小預覽：照桌面上的實際大小畫的 Clawd ──
    # 實際大小是 S 實體像素一格，不一定是 N 的倍數，所以不經過邏輯畫布，
    # 而是各自做一張 S 倍放大的小圖（背景透明），直接用實體像素座標疊在 Canvas 上
    def real_scale(self, i, mode=None):
        """和 clawd_pet.App.apply_size 一樣的算法：S = max(2, round(base × f))"""
        base = ([2, 3, 4] if (mode or self.app.mode) == 'follow' else [3, 4, 5])[i]
        return max(2, round(base * getattr(self.app, 'f', 1.0)))

    def _preview_img(self, s, sel):
        k = (s, sel)
        img = self.pv_cache.get(k)
        if img is None:
            KEYC = '#ff00fe'
            sm = px.Surface(PV_W, PV_H, KEYC)
            clawd(sm, 2, 1, eyes='happy' if sel else 'open', legs=2, blush=sel)   # 站著的樣子（含外框）
            small = tk.PhotoImage(master=self.win, data=sm.ppm(), format='PPM')
            key = px.rgb(KEYC)
            for yy in range(PV_H):
                for xx in range(PV_W):
                    i = (yy * PV_W + xx) * 3
                    if sm.buf[i:i + 3] == key: small.transparency_set(xx, yy, True)
            img = tk.PhotoImage(master=self.win, width=PV_W * s, height=PV_H * s)
            img.tk.call(img, 'copy', small, '-zoom', s, s, '-compositingrule', 'set')
            self.pv_cache[k] = img                     # 要一直留著參考（docs/13）
        return img

    def _place_previews(self):
        for i, it in enumerate(self.pv_items):
            if i < len(self.pv_place):
                x, y, s, sel = self.pv_place[i]
                self.cv.itemconfigure(it, image=self._preview_img(s, sel), state='normal')
                self.cv.coords(it, x, y)
            else:
                self.cv.itemconfigure(it, state='hidden')

    def region(self, x, y, w, h, rid): self.regions.append((x, y, w, h, rid))

    def _frame(self, sf):
        for x, y, w, c in self.specks: sf.px(x, y, w, 1, c)
        # 地面：天空、Clawd 從洞裡探出頭、草
        sf.px(0, 0, W, 36, SKY)
        sf.px(176, 8, 16, 3, WHITE); sf.px(180, 6, 8, 2, WHITE)
        clawd(sf, 8, 20, eyes='open', legs=0, s=2, arms=(-1, -1))
        sf.px(0, 34, W, 4, GRASS); sf.hline(0, 38, W, GRASS_D)
        for gx in range(2, W, 7): sf.px(gx, 32, 1, 2, GRASS); sf.px(gx + 3, 33, 1, 1, GRASS_D)
        sf.px(2, 34, 44, 4, HOLE)
        sf.px(48, 30, 2, 2, SOIL); sf.px(53, 26, 2, 2, SOIL); sf.px(51, 22, 1, 1, SOIL)   # 噴出來的土
        # 標題木牌（2 倍字；比較長的語言放不下就改 1 倍字）
        tt = t('house.title'); sc = 2 if text_width(tt, 2) <= TITLE_MAX else 1
        tw = text_width(tt, sc)
        sx = 62 + (W - 62 - tw - 16) // 2; sw = tw + 16
        sf.vline(sx + sw // 2, 30, 8, '#7a4a22'); sf.vline(sx + sw // 2 + 1, 30, 8, '#5e3a1a')
        sf.box(sx, 3, sw, 28, PARCH); sf.rrect(sx - 1, 2, sw + 2, 30, OUTLINE); sf.hline(sx, 29, sw, PARCH_D)
        sf.hline(sx, 3, sw, PARCH_L)
        sf.text(sx + 8, 2 if sc == 2 else 9, tt, INK, sc, PARCH_D)
        # 面板
        sf.box(PX, PY, PW, PH, PARCH); sf.rrect(PX - 1, PY - 1, PW + 2, PH + 2, OUTLINE)
        sf.hline(PX, PY, PW, PARCH_L); sf.hline(PX, PY + PH - 1, PW, PARCH_D); sf.vline(PX + PW - 1, PY, PH, PARCH_D)
        # 左邊直書頁籤：中日文一個字一個字往下排，其他語言整串轉 90°（像書背）；最下面是地球圖示的語言頁籤
        th = tab_height()
        for i in range(len(TABS) + len(ICON_TABS)):
            x, y = TAB_X, tab_y(i, th)
            h = LANG_TAB_H if i in ICON_TABS else th
            on, hv = i == self.tab, self.hover == ('tab', i)
            if on:
                sf.box(x, y, 30, h, PARCH); sf.rrect(x - 1, y - 1, 32, h + 2, OUTLINE)
                sf.hline(x, y, 30, PARCH_L); sf.px(x + 26, y, 5, h, PARCH)     # 接到面板
            else:
                sf.box(x + 3, y, 22, h, TAB_HOV if hv else TAB_OFF); sf.rrect(x + 2, y - 1, 24, h + 2, OUTLINE)
                sf.hline(x + 3, y, 22, '#d0a070' if hv else '#bf8c5c')
            ox, col = x + (7 if on else 8), INK if on else (HOLE if hv else '#f3dcc0')
            if i == LANG_TAB:
                sf.art(x + (6 if on else 5), y + 4, ICON_GLOBE, PAL_GLOBE, 2)
            elif i == SYS_TAB:
                sf.art(x + (6 if on else 5), y + 4, ICON_GEAR, PAL_GEAR, 2)
            else:
                name = t(TABS[i])
                if _tab_stacked(name):
                    for j, ch in enumerate(name): sf.text(ox, y + 8 + j * 15, ch, col)
                else:
                    sf.rtext(ox, y + (h - text_width(name)) // 2, name, col)
            self.region(x, y, 28, h, ('tab', i))
        # 底部
        fy = H - 22
        sf.art(8, fy + 4, SHOVEL, {'k': OUTLINE, 'g': '#bdb7c9', 'w': '#7a4a22'})
        lw = sf.text(20, fy + 3, t('house.footer', key=self.key_name()), '#fff0dc', 1, HOLE)
        self._help(sf, 20 + lw + 5, fy + 6, 'keys', (0, fy, W, 22))      # 快捷鍵一覽（說明框往上冒）

    def _tab_tip(self, sf):
        """停在圖示頁籤上冒小紙條：地球寫「語言」並附上英文 Language（看不懂目前語言的人也找得到怎麼換回來）；齒輪寫「系統」"""
        if not (self.tip and self.tip[0] == 'tab' and self.tip[1] in ICON_TABS): return
        i = self.tip[1]
        s = t(ICON_TABS[i])
        if i == LANG_TAB and s != 'Language': s += ' / Language'
        x, y = TAB_X + 34, tab_y(i, tab_height()) + 4
        tw = text_width(s) + 12
        sf.px(x + 2, y + 2, tw, 18, HOLE)
        sf.box(x, y, tw, 18, PARCH_L); sf.rrect(x - 1, y - 1, tw + 2, 20, OUTLINE)
        sf.art(x - 4, y + 6, ['..k', '.kw', 'kww', '.kw', '..k'], {'k': OUTLINE, 'w': PARCH_L})
        sf.text(x + 6, y + 2, s, INK)

    def _heading(self, sf, title, hint=None):
        """每頁第一行：左邊標題、右邊灰色提示"""
        x, y, w = PX, PY, PW
        sf.text(x + 8, y + 6, t(title), INK)
        if hint:
            s = t(hint); sf.text(x + w - 8 - text_width(s), y + 6, s, MUTED)

    # 互動頁
    def _card(self, sf, x, y, w, h, icon, pal, label, rid):
        dis = not self.enabled(rid); hov = self.hover == rid and not dis; prs = self.pressed == rid
        dy = 1 if prs else (-1 if hov else 0)
        if not prs: sf.px(x + 2, y + h, w - 2, 2, HOLE if not dis else PARCH_D)
        fill = '#efe0cc' if dis else ('#fbe4c4' if hov or prs else PARCH_L)
        sf.bevel(x, y + dy, w, h, fill, WHITE, GOLD_D if hov else PARCH_D, '#bfae9f' if dis else OUTLINE)
        if hov:
            for a, b in ((4, 4), (w - 8, 6), (6, h - 22)): sf.art(x + a, y + dy + b, SPARK, {'y': GOLD})
        p = pal if not dis else {k: '#c9b8a8' for k in pal}
        iw = len(icon[0]) * 3
        sf.art(x + (w - iw) // 2, y + dy + 9, icon, p, 3)
        sf.ctext(x + w // 2, y + dy + h - 19, label, '#bfae9f' if dis else INK)
        self.region(x, y, w, h, rid)

    def _page_perform(self, sf):
        """互動頁：上面兩張大卡片（現在變色、現在飄）＋小舞台；虛線下面是「叫我回來」和勿擾"""
        x, y, w = PX, PY, PW
        a = self.app
        pet = a.mode == 'pet'
        dnd = a.dnd_left()                                   # 0＝沒開、None＝睡到叫醒、數字＝還剩幾分
        self._heading(sf, 'house.perform.title', 'house.perform.hint')
        cw = CARD_W
        self._card(sf, x + 9, y + 28, cw, 62, ICON_RAINBOW, PAL_RAINBOW, t('house.perform.rainbow'), ('act', 'rainbow'))
        self._card(sf, x + 17 + cw, y + 28, cw, 62, ICON_ROCKET, PAL_ROCKET, t('house.perform.zerog'), ('act', 'zerog'))
        # 小舞台：桌寵模式時 Clawd 在台上等著（勿擾時在台上睡覺）；跟著滑鼠走時台上空著，寫原因
        st_y, st_h = y + 98, 70
        sf.inset(x + 9, st_y, w - 18, st_h, '#fff4e0', PARCH_D, WHITE)
        sf.px(x + 10, st_y + st_h - 16, w - 20, 15, SOIL); sf.hline(x + 10, st_y + st_h - 16, w - 20, GRASS)
        sf.hline(x + 10, st_y + st_h - 15, w - 20, GRASS_D)
        if pet and dnd != 0:
            cx_ = x + w // 2 - 16
            clawd(sf, cx_, st_y + st_h - 16 - 22, eyes='closed', legs=0, s=2)
            sf.art(cx_ - 8, st_y + 10, MOON_ART, {'y': GOLD})
            sf.art(cx_ + 36, st_y + 14, ['kkk', '..k', '.k.', 'kkk'], {'k': MUTED})
            sf.art(cx_ + 42, st_y + 6, ['kkkk', '...k', '..k.', '.k..', 'kkkk'], {'k': MUTED})
        elif pet:
            clawd(sf, x + w // 2 - 16, st_y + st_h - 16 - 22, eyes='happy', legs=2, s=2, blush=True, arms=(-1, -2))
            for a_, b_ in ((30, 12), (w - 46, 20), (52, 34), (w - 70, 8)): sf.art(x + a_, st_y + b_, SPARK, {'y': GOLD})
        else:
            sf.art(x + 22, st_y + 12, ['.q.', 'qqq', 'qqq', '.q.'], {'q': SWEAT})
            sf.lines(x + 30, st_y + 8, wrap(t('house.perform.follow_note', key=self.key_name()), FOLLOW_W), WARN, step=14)
        # 虛線下面：叫我回來（右邊「？」寫快捷鍵）、勿擾
        dv = y + 176
        rx = x + 9
        for i in range(0, SYS_W, 4): sf.px(rx + i, dv, 2, 1, PARCH_D)
        by = dv + 8
        dy, _ = self._sys_row(sf, rx, by, RECALL_W, 20, ('cmd', 'recall'))
        lab = t('house.perform.recall'); lw = text_width(lab)
        lx = rx + (RECALL_W - lw - 10) // 2
        sf.art(lx, by + 5 + dy, ICON_RECALL, {'k': OUTLINE, 'y': GOLD, 'h': HOLE})
        sf.text(lx + 10, by + 3 + dy, lab, INK)
        self._help(sf, rx + RECALL_W + 5, by + 6, 'recall', (rx - 3, by - 3, SYS_W + 6, 26))
        ry = dv + 38
        if dnd == 0:                                         # 沒開：月亮＋「勿擾」＋「？」，右邊 30分／60分／一直睡
            sf.art(rx + 3, ry + 4, MOON_ART, {'y': '#c9a640'})
            lw = sf.text(rx + 14, ry + 1, t('house.perform.dnd'), INK)
            self._help(sf, rx + 14 + lw + 4, ry + 4, 'dnd', (rx, ry - 2, SYS_W, 19))
            ws = [max(20, text_width(t(DND_KEYS[m])) + 8) for m in DND_CHOICES_H]
            cx = rx + SYS_W - sum(ws) - 2 * (len(ws) - 1)
            for m, bw in zip(DND_CHOICES_H, ws):
                self._small_btn(sf, cx, ry, bw, t(DND_KEYS[m]), ('dnd', m))
                cx += bw + 2
        else:                                                # 勿擾中：月亮＋還剩幾分，右邊「叫醒」
            sf.art(rx + 3, ry + 4, MOON_ART, {'y': GOLD})
            msg = t('house.perform.dnd_held') if dnd is None else t('house.perform.dnd_left', min=dnd)
            sf.text(rx + 14, ry + 1, msg, INK)
            lab = t('house.perform.wake'); bw = max(20, text_width(lab) + 8)
            self._small_btn(sf, rx + SYS_W - bw, ry, bw, lab, ('cmd', 'wake'), gold=True)
        sf.ctext(x + w // 2, y + PH - 22, t('house.perform.note'), MUTED)

    def _small_btn(self, sf, cx, y, bw, label, rid, gold=False):
        """一排小按鈕裡的一顆（和 FPS 數字鈕同樣子）"""
        hov = self.hover == rid; prs = self.pressed == rid
        dy = 1 if prs else (-1 if hov else 0)
        if not prs: sf.px(cx + 1, y + DND_BTN_H, bw - 1, 1, HOLE)
        sf.bevel(cx, y + dy, bw, DND_BTN_H, GOLD if gold else ('#fff6e6' if hov else PARCH_L),
                 GOLD_L if gold else WHITE, GOLD_D if gold else PARCH_D)
        if hov: sf.rrect(cx - 1, y + dy - 1, bw + 2, DND_BTN_H + 2, WHITE)
        sf.ctext(cx + bw // 2, y + dy + 1, label, INK)
        self.region(cx, y, bw, DND_BTN_H, rid)

    # 模式頁
    def _page_mode(self, sf):
        x, y, w = PX, PY, PW
        self._heading(sf, 'house.mode.title')
        cw = CARD_W
        for i, (m, key) in enumerate(MODES):
            cx, cy = x + 9 + i * (cw + 8), y + 26
            rid = ('mode', m); sel = self.app.mode == m
            hov = self.hover == rid and not sel; prs = self.pressed == rid
            dy = 1 if prs else (-1 if hov else 0)
            if not prs: sf.px(cx + 2, cy + 56, cw - 2, 2, HOLE)
            sf.bevel(cx, cy + dy, cw, 56, GOLD if sel else ('#fff6e6' if hov else PARCH_L),
                     GOLD_L if sel else WHITE, GOLD_D if sel else PARCH_D)
            if hov: sf.rrect(cx - 2, cy + dy - 2, cw + 4, 60, WHITE); sf.rrect(cx - 3, cy + dy - 3, cw + 6, 62, OUTLINE)
            if m == 'pet':
                sf.box(cx + 24, cy + dy + 21, 40, 13, WHITE, OUTLINE); sf.px(cx + 25, cy + dy + 22, 38, 3, QC)
                clawd(sf, cx + 36, cy + dy + 9, legs=2)
            else:
                clawd(sf, cx + 28, cy + dy + 11, legs=2, arms=(0, -2))
                sf.art(cx + 56, cy + dy + 6, ['k.....', 'kk....', 'kwk...', 'kwwk..', 'kwwwk.', 'kwwkk.', 'kk.kwk', '....kk'],
                       {'k': OUTLINE, 'w': WHITE})
            sf.ctext(cx + cw // 2, cy + dy + 37, t(key), INK)
            if sel: sf.art(cx + cw // 2 - 3, cy - 7, ARROW_DOWN, {'k': OUTLINE, 'y': GOLD})
            self.region(cx, cy, cw, 56, rid)
        # 大小：三隻照「實際大小」畫的 Clawd 站在土台上（跟著目前模式），選中的頭上有金箭頭
        yy = y + 104
        st = t('house.mode.size_title')
        sf.text(x + 8, yy, st, INK); sf.text(x + 8 + text_width(st) + 12, yy, t('house.mode.size_hint'), MUTED)
        n = self.N
        tall = -(-PV_H * self.real_scale(2, 'pet') // n)          # 最大的一隻佔幾個邏輯像素高（往上取整）
        gy = yy + 30 + tall
        sf.px(x + 8, gy, w - 16, 10, SOIL); sf.hline(x + 8, gy, w - 16, GRASS); sf.hline(x + 8, gy + 1, w - 16, GRASS_D)
        sf.rect(x + 7, gy - 1, w - 14, 12, OUTLINE)
        colw = SIZE_COL
        for i, key in enumerate(SIZES):
            c0 = x + 8 + i * colw; mid = c0 + colw // 2
            rid = ('size', i); sel = self.app.size == i; hov = self.hover == rid and not sel; prs = self.pressed == rid
            s = self.real_scale(i)
            hl = -(-PV_H * s // n)
            # 預覽圖用實體像素放：腳底（外框最下面那列）貼著土台上緣，左右置中；按下去往下沉 1 格
            self.pv_place.append((mid * n - PV_W * s // 2, gy * n - PV_H * s + (n if prs else 0), s, sel))
            if sel: sf.art(mid - 3, gy - hl - 10, ARROW_DOWN, {'k': OUTLINE, 'y': GOLD})
            if hov:
                sf.dashed(c0 + 2, gy - hl - 12, colw - 4, hl + 36, WHITE); sf.dashed(c0 + 1, gy - hl - 13, colw - 2, hl + 38, OUTLINE)
            sf.ctext(mid, gy + 13, t(key), WARN if sel else INK)
            self.region(c0, gy - tall - 14, colw, tall + 40, rid)
        sf.ctext(x + w // 2, y + PH - 22, t('house.mode.note', key=self.key_name()), MUTED)

    # 習慣頁
    def _slot(self, sf, x, y, w, h, s):
        attr, meth, icon, pal = s
        rid = ('sw', attr, meth)
        st = self._sw_state(attr); on, dis = st == 'on', st == 'disabled'
        hov = self.hover == rid; prs = self.pressed == rid
        o = 1 if prs else 0
        sf.inset(x, y, w, h, SLOT_ON if on else SLOT, SLOT_D, SLOT_L)
        if on:
            sf.rrect(x - 1, y - 1, w + 2, h + 2, GOLD); sf.rrect(x - 2, y - 2, w + 4, h + 4, OUTLINE)
            sf.px(x + 2, y + 2, 2, 2, GOLD); sf.px(x + 2, y + h - 4, 2, 2, GOLD)
        else:
            sf.rrect(x - 1, y - 1, w + 2, h + 2, OUTLINE)
        sf.px(x + w - 9, y + 3, 6, 6, OUTLINE); sf.px(x + w - 8, y + 4, 4, 4, KEYON if on else LAMP_OFF)   # 右上角的小燈
        if hov: sf.rrect(x - 3, y - 3, w + 6, h + 6, WHITE); sf.rrect(x - 4, y - 4, w + 8, h + 8, OUTLINE)
        iw, ih = len(icon[0]) * 2, len(icon) * 2
        p = pal if on else {k: ('#7a6a62' if dis else _dim(v)) for k, v in pal.items()}
        sf.art(x + (w - iw) // 2, y + 5 + o + (22 - ih) // 2, icon, p, 2)
        if dis:                                          # 被鏈子鎖住
            for i in range(0, w - 4, 4): sf.px(x + 2 + i, y + 14 + (i // 4) % 2, 3, 2, '#bdb7c9')
            sf.art(x + w // 2 - 3, y + 10, ICON_LOCK, {'k': OUTLINE, 'y': GOLD})
        sf.ctext(x + w // 2, y + h - 17 + o, sw_text(attr, 'short'), GOLD if on else ('#8a7a72' if dis else '#e8d3bb'))
        self.region(x - 3, y - 3, w + 6, h + 6, rid)

    def _page_habits(self, sf):
        x, y, w = PX, PY, PW
        self._heading(sf, 'house.habits.title', 'house.habits.hint')
        sw_, sh_ = SLOT_W, 58
        pos = {}
        for i, s in enumerate(SWITCHES):
            cx = x + 9 + (i % 3) * (sw_ + 7); cy = y + 28 + (i // 3) * (sh_ + 10)
            pos[s[0]] = (cx, cy, i // 3)
            self._slot(sf, cx, cy, sw_, sh_, s)
        # 說明板：游標指著哪一格，就寫那一格的完整名稱、現在開或關、在做什麼（說明自動切行，板子高度照整個語言最多幾行）
        by, bh = y + 28 + 2 * (sh_ + 10) + 2, 30 + 16 * board_lines()
        sf.inset(x + 9, by, w - 18, bh, PARCH_L, PARCH_D, WHITE)
        sf.rrect(x + 8, by - 1, w - 16, bh + 2, '#b89a78')
        cur = next((s for s in SWITCHES if self.hover and self.hover[0] == 'sw' and self.hover[1] == s[0]), None)
        if cur is None:
            sf.lines(x + 16, by + 14, wrap(t('house.habits.board_empty'), BOARD_W), MUTED)
        else:
            st = self._sw_state(cur[0])
            sf.text(x + 16, by + 5, sw_text(cur[0], 'name'), INK)
            lab = state_label(st); col = {'on': OK_GREEN, 'off': MUTED, 'disabled': '#8a7a72'}[st]
            bw = text_width(lab) + 8
            sf.box(x + w - 16 - bw, by + 22, bw, 15, col); sf.rrect(x + w - 17 - bw, by + 21, bw + 2, 17, OUTLINE)
            sf.text(x + w - 12 - bw, by + 22, lab, WHITE)
            rows, nd = desc_lines(cur[0], st)
            for i, r in enumerate(rows): sf.text(x + 16, by + 24 + i * 16, r, MUTED if i < nd else WARN)
        # 圖例（照字寬往右排）
        ly = y + PH - 22; lx = x + 10
        for st in ('on', 'off'):
            sf.px(lx, ly + 4, 6, 6, OUTLINE); sf.px(lx + 1, ly + 5, 4, 4, KEYON if st == 'on' else LAMP_OFF)
            lx = lx + 10 + sf.text(lx + 10, ly, state_label(st), INK) + 9
        lx += 2
        sf.art(lx, ly + 3, ICON_LOCK, {'k': OUTLINE, 'y': GOLD}); sf.text(lx + 8, ly, need_perch(), INK)
        # 停一下冒出的小紙條：第一排往下冒、第二排往上冒
        if self.tip and self.tip[0] == 'sw' and self.tip[1] in pos:
            s = next(s for s in SWITCHES if s[0] == self.tip[1])
            cx, cy, row = pos[s[0]]
            st = self._sw_state(s[0])
            name = sw_text(s[0], 'name')
            l2 = {'on': t('house.habits.click_off'), 'off': t('house.habits.click_on'), 'disabled': need_perch()}[st]
            tw = max(text_width(name), text_width(l2)) + 14; th = 38
            tx = min(max(x + 4, cx + sw_ // 2 - tw // 2), x + w - 4 - tw)
            ty = cy + sh_ + 8 if row == 0 else cy - th - 8
            sf.px(tx + 2, ty + 2, tw, th, HOLE)                       # 實心陰影（不能半透明）
            sf.box(tx, ty, tw, th, PARCH_L); sf.rrect(tx - 1, ty - 1, tw + 2, th + 2, OUTLINE)
            ax = cx + sw_ // 2 - 2
            if row == 0: sf.art(ax, ty - 4, ['..k..', '.kwk.', 'kwwwk', 'wwwww'], {'k': OUTLINE, 'w': PARCH_L})
            else: sf.art(ax, ty + th - 1, ['wwwww', 'kwwwk', '.kwk.', '..k..'], {'k': OUTLINE, 'w': PARCH_L})
            sf.text(tx + 7, ty + 4, name, INK)
            sf.text(tx + 7, ty + 20, l2, OK_GREEN if st != 'disabled' else WARN)

    # 語言頁
    def _page_lang(self, sf):
        """一列一個語言（名字用各語言自己的寫法）；下面的小舞台上 Clawd 舉著對話框，用游標指著的語言打招呼"""
        x, y, w = PX, PY, PW
        self._heading(sf, 'house.lang.title', 'house.lang.hint')
        cur, codes = i18n.current(), i18n.available()
        cw, rh, step = w - 18, 24, 30
        for i, code in enumerate(codes):
            cx, cy = x + 9, y + 28 + i * step
            rid = ('lang', code); sel = code == cur
            hov = self.hover == rid and not sel; prs = self.pressed == rid
            dy = 1 if prs else (-1 if hov else 0)
            if not prs: sf.px(cx + 2, cy + rh, cw - 2, 2, HOLE)
            sf.bevel(cx, cy + dy, cw, rh, GOLD if sel else ('#fff6e6' if hov else PARCH_L),
                     GOLD_L if sel else WHITE, GOLD_D if sel else PARCH_D)
            if hov: sf.rrect(cx - 2, cy + dy - 2, cw + 4, rh + 4, WHITE); sf.rrect(cx - 3, cy + dy - 3, cw + 6, rh + 6, OUTLINE)
            sf.px(cx + 8, cy + dy + 9, 6, 6, OUTLINE); sf.px(cx + 9, cy + dy + 10, 4, 4, KEYON if sel else LAMP_OFF)
            sf.text(cx + 20, cy + dy + 5, i18n.name_of(code), INK)
            if sel: sf.art(cx + cw - 16, cy + dy + 8, CHECK, {'k': OUTLINE})
            self.region(cx, cy, cw, rh, rid)
        # 小舞台（語言太多、放不下就不畫）
        st_y = y + 28 + len(codes) * step + 4
        st_h = y + PH - 30 - st_y
        if st_h >= 72:
            sf.inset(x + 9, st_y, w - 18, st_h, '#fff4e0', PARCH_D, WHITE)
            gy = st_y + st_h - 16
            sf.px(x + 10, gy, w - 20, 15, SOIL); sf.hline(x + 10, gy, w - 20, GRASS); sf.hline(x + 10, gy + 1, w - 20, GRASS_D)
            show = self.hover[1] if self.hover and self.hover[0] == 'lang' else cur
            clawd(sf, x + w // 2 - 16, gy - 22, eyes='happy', legs=2, s=2, blush=True, arms=(0, -3))
            g = t('house.lang.hello', show); gw = text_width(g) + 12
            bx, by = x + w // 2 - gw // 2, gy - 22 - 28
            sf.px(bx + 2, by + 2, gw, 18, PARCH_D)
            sf.box(bx, by, gw, 18, WHITE); sf.rrect(bx - 1, by - 1, gw + 2, 20, OUTLINE)
            sf.art(x + w // 2 + 4, by + 18, ['kwwk', '.kwk', '..kk', '...k'], {'k': OUTLINE, 'w': WHITE})   # 對話框的尾巴指向 Clawd 舉起來的手
            sf.ctext(x + w // 2, by + 2, g, INK)
        sf.ctext(x + w // 2, y + PH - 22, t('house.lang.note'), MUTED)

    # 系統頁
    def _sys_row(self, sf, x, y, w, h, rid, on=False):
        """系統頁一列（和語言頁同樣的按鈕樣子）；回傳 (按下去往下沉幾格, 能不能按)"""
        ok = self.enabled(rid); hov = self.hover == rid and ok; prs = self.pressed == rid
        dy = 1 if prs else (-1 if hov else 0)
        if not prs: sf.px(x + 2, y + h, w - 2, 2, HOLE if ok else PARCH_D)
        fill = GOLD if on else ('#fff6e6' if hov else (PARCH_L if ok else '#efe0cc'))
        sf.bevel(x, y + dy, w, h, fill, GOLD_L if on else WHITE, GOLD_D if on else PARCH_D, OUTLINE if ok or on else '#bfae9f')
        if hov: sf.rrect(x - 2, y + dy - 2, w + 4, h + 4, WHITE); sf.rrect(x - 3, y + dy - 3, w + 6, h + 6, OUTLINE)
        self.region(x, y, w, h, rid)
        return dy, ok

    def _help(self, sf, x, y, key, item):
        """小小的「？」：指著它才冒說明框（self.tip → _help_tip）。item＝這個設定項目的範圍 (x, y, w, h)，說明框不會蓋住它"""
        rid = ('help', key)
        on = self.hover == rid
        sf.art(x, y, HELP_ICON, {'k': OUTLINE, 'w': GOLD if on else WHITE, 'q': INK if on else MUTED})
        self.region(x - 2, y - 2, len(HELP_ICON[0]) + 4, len(HELP_ICON) + 4, rid)
        self.help_items[key] = (x + len(HELP_ICON[0]) // 2, item)

    def _fps_row(self, sf, x, y, key, label, choices):
        """FPS：左邊標題＋「？」、右邊一排數字鈕（選中的是金色）；什麼時候用到寫在「？」的說明框"""
        lw = sf.text(x + 4, y + 1, t(label), INK)
        cur = nearest(self.app.cfg.get(key), choices)   # 手動填了不在檔位上的數字：亮最接近的那顆（選了才寫入）
        ws = [max(20, text_width(str(v)) + 8) for v in choices]
        cx = x + SYS_W - sum(ws) - 2 * (len(ws) - 1)
        self._help(sf, x + 4 + lw + 4, y + 3, key, (x, y - 2, SYS_W, 19))
        for v, cw in zip(choices, ws):
            rid = ('fps', key, v); sel = cur == v; hov = self.hover == rid and not sel; prs = self.pressed == rid
            dy = 1 if prs else (-1 if hov else 0)
            if not prs: sf.px(cx + 1, y + 15, cw - 1, 1, HOLE)
            sf.bevel(cx, y + dy, cw, 15, GOLD if sel else ('#fff6e6' if hov else PARCH_L),
                     GOLD_L if sel else WHITE, GOLD_D if sel else PARCH_D)
            if hov: sf.rrect(cx - 1, y + dy - 1, cw + 2, 17, WHITE)
            sf.ctext(cx + cw // 2, y + dy + 1, str(v), INK)
            self.region(cx, y, cw, 15, rid)
            cx += cw + 2

    def _page_sys(self, sf):
        """系統頁：開機自動啟動、桌面捷徑｜移動／待機 FPS、拔插頭就省電｜Claude Code 連動（狀態＋分兩次複製安裝指令）｜全部恢復預設。
        每項旁邊有「？」，說明平常不顯示，指著「？」才冒說明框（見 _help_tip）"""
        x, y, w = PX, PY, PW
        a = self.app
        exe = bool(a.launch_cmd())
        sf.text(x + 8, y + 6, t('house.sys.title'), INK)
        hint = t('house.sys.hint') if exe else t('house.sys.need_exe')       # .pyw 版：右邊改寫為什麼不能用
        sf.text(x + w - 8 - text_width(hint), y + 6, hint, MUTED if exe else WARN)
        rx = x + 9
        # 開機自動啟動：右邊是開／關小牌
        ry = y + 26
        on = exe and a.autostart_on()
        dy, ok = self._sys_row(sf, rx, ry, SYS_W, 20, ('sys', 'autostart'))
        ink = INK if ok else '#a89888'
        sf.art(rx + 9, ry + 6 + dy, ICON_POWER, {'k': OK_GREEN if on else ink})
        lw = sf.text(rx + 24, ry + 3 + dy, t('house.sys.autostart'), ink)
        self._help(sf, rx + 24 + lw + 4, ry + 5 + dy, 'autostart', (rx - 3, ry - 3, SYS_W + 6, 26))
        if ok: self._chip(sf, rx + SYS_W - 6, ry + 3 + dy, on)
        else: sf.art(rx + SYS_W - 14, ry + 7 + dy, ICON_LOCK, {'k': OUTLINE, 'y': GOLD})
        # 桌面捷徑：按一下就建；已經有了就打勾
        ry = y + 52
        sc = self._shortcut()
        dy, ok = self._sys_row(sf, rx, ry, SYS_W, 20, ('sys', 'shortcut'))
        key = {'exists': 'house.sys.shortcut_done', 'busy': 'house.sys.shortcut_busy', 'fail': 'house.sys.shortcut_fail'}.get(sc, 'house.sys.shortcut')
        sf.art(rx + 7, ry + 5 + dy, ICON_SCREEN, PAL_SCREEN if sc != 'unsupported' else {k: '#c9b8a8' for k in PAL_SCREEN})
        lw = sf.text(rx + 24, ry + 3 + dy, t(key), WARN if sc == 'fail' else (INK if ok or sc == 'exists' else '#a89888'))
        self._help(sf, rx + 24 + lw + 4, ry + 5 + dy, 'shortcut', (rx - 3, ry - 3, SYS_W + 6, 26))
        if sc == 'exists': sf.art(rx + SYS_W - 16, ry + 8 + dy, CHECK, {'k': OK_GREEN})
        elif sc == 'unsupported': sf.art(rx + SYS_W - 14, ry + 7 + dy, ICON_LOCK, {'k': OUTLINE, 'y': GOLD})
        # FPS（選了馬上生效、寫進 settings.json）、拔插頭就省電
        dv = y + 81
        for i in range(0, SYS_W, 4): sf.px(rx + i, dv, 2, 1, PARCH_D)
        self._fps_row(sf, rx, dv + 8, 'fps', 'house.sys.fps', FPS_CHOICES)
        self._fps_row(sf, rx, dv + 28, 'idle_fps', 'house.sys.idle_fps', IDLE_FPS_CHOICES)
        by = dv + 48
        bon = bool(a.cfg.get('battery_saver', True))
        bat = getattr(a, 'battery', None)                    # True＝用電池、False＝插著電、None＝不知道
        sf.art(rx + 4, by + 5, ICON_BATT, {'k': OUTLINE, 'g': WARN if bat else (OK_GREEN if bat is False else '#c9b8a8')})
        lw = sf.text(rx + 16, by + 1, t('house.sys.battery'), INK)
        self._help(sf, rx + 16 + lw + 4, by + 3, 'battery', (rx, by - 2, SYS_W, 19))
        lab = state_label('on' if bon else 'off'); bw = text_width(lab) + 18
        bx = rx + SYS_W - bw
        rid = ('sys', 'battery'); hov = self.hover == rid; prs = self.pressed == rid
        dy = 1 if prs else (-1 if hov else 0)
        if not prs: sf.px(bx + 1, by + 15, bw - 1, 1, HOLE)
        sf.box(bx, by + dy, bw, 14, OK_GREEN if bon else MUTED); sf.rrect(bx - 1, by - 1 + dy, bw + 2, 16, WHITE if hov else OUTLINE)
        sf.px(bx + 3, by + 4 + dy, 6, 6, OUTLINE); sf.px(bx + 4, by + 5 + dy, 4, 4, KEYON if bon else LAMP_OFF)
        sf.text(bx + 12, by - 1 + dy, lab, WHITE)
        self.region(bx - 1, by - 1, bw + 2, 16, rid)
        # Claude Code 連動：標題＋「？」、右邊燈號；下面是複製鈕和小 Clawd、提示
        dv = y + 153
        for i in range(0, SYS_W, 4): sf.px(rx + i, dv, 2, 1, PARCH_D)
        cc = self._cc()
        lw = sf.text(rx + 4, dv + 6, t('house.sys.cc_title'), INK)
        self._help(sf, rx + 4 + lw + 4, dv + 9, 'cc', (rx, dv + 4, SYS_W, 66))
        lab = cc_label(cc); lx = rx + SYS_W - 4 - text_width(lab)
        sf.px(lx - 10, dv + 11, 6, 6, OUTLINE); sf.px(lx - 9, dv + 12, 4, 4, KEYON if cc == 'live' else LAMP_OFF)
        sf.text(lx, dv + 6, lab, OK_GREEN if cc == 'live' else MUTED)
        phase = self.copy_phase(); copied = phase != 'start'
        by = dv + 24
        dy, _ = self._sys_row(sf, rx, by, COPY_W, 20, ('sys', 'copy'), on=phase == 'done')
        sf.ctext(rx + COPY_W // 2, by + 3 + dy, t({'start': 'house.sys.copy', 'half': 'house.sys.copy2', 'done': 'house.sys.copied'}[phase]), INK)
        # 按鈕旁的小 Clawd：連上了開心、沒訊號在打瞌睡；複製了舉手
        cx = rx + COPY_W + 8
        if copied:
            clawd(sf, cx, by + 6, eyes='happy', legs=2, blush=True, arms=(-2, -2))
            sf.art(cx + 16, by - 1, SPARK, {'y': GOLD})
        else:
            clawd(sf, cx, by + 6, eyes='happy' if cc == 'live' else 'closed', legs=2)
            if cc != 'live': sf.art(cx + 15, by - 2, ['kkk', '..k', '.k.', 'kkk'], {'k': MUTED})   # 小小的 z
        note = t({'start': 'house.sys.note', 'half': 'house.sys.half_note', 'done': 'house.sys.copied_note'}[phase])
        sf.ctext(x + w // 2, by + 25, note, OK_GREEN if copied else MUTED)
        # 全部恢復預設：按一下變「再按一次就恢復」，RESET_CONFIRM 秒內再按才真的恢復
        dv = y + 222
        for i in range(0, SYS_W, 4): sf.px(rx + i, dv, 2, 1, PARCH_D)
        ry = dv + 8
        rp = self.reset_phase()
        dy, _ = self._sys_row(sf, rx, ry, SYS_W - 16, 20, ('sys', 'reset'), on=rp == 'done')
        lab = t({'idle': 'house.sys.reset', 'confirm': 'house.sys.reset_confirm', 'done': 'house.sys.reset_done'}[rp])
        lw = text_width(lab); lx = rx + (SYS_W - 16 - lw - 12) // 2
        sf.art(lx, ry + 6 + dy, ICON_UNDO, {'k': WARN if rp == 'confirm' else INK})
        sf.text(lx + 12, ry + 3 + dy, lab, WARN if rp == 'confirm' else INK)
        self._help(sf, rx + SYS_W - 11, ry + 6, 'reset', (rx - 3, ry - 3, SYS_W + 6, 26))

    def _chip(self, sf, right, y, on):
        """開／關小牌（右緣對齊 right）"""
        lab = state_label('on' if on else 'off'); bw = text_width(lab) + 18
        bx = right - bw
        sf.box(bx, y, bw, 14, OK_GREEN if on else MUTED); sf.rrect(bx - 1, y - 1, bw + 2, 16, OUTLINE)
        sf.px(bx + 3, y + 4, 6, 6, OUTLINE); sf.px(bx + 4, y + 5, 4, 4, KEYON if on else LAMP_OFF)
        sf.text(bx + 12, y - 1, lab, WHITE)

    def _help_tip(self, sf):
        """指著「？」時的說明框：第一行是項目名稱，下面是說明（自動切行）。
        放在項目的正下方（下面放不下就放正上方），左右夾在面板裡，不蓋住正在看的項目。
        字用比較小的倍率畫（tip_scale），另外存成 self.overlay，render() 再疊到大圖上（見 docs/02）"""
        self.overlay = None
        if not (self.tip and self.tip[0] == 'help' and self.tip[1] in self.help_items): return
        k = self.tip[1]
        ax, (ix, iy, iw, ih) = self.help_items[k]
        title, rows = help_text(k, key=self.key_name())
        n = self.N or 2; s = tip_scale(n)
        tw = max(text_width(r) for r in [title] + rows) + 10          # 說明框的大小（細格子）
        th = 4 + 14 * (1 + len(rows)) + 2
        lw, lh = -(-tw * s // n), -(-th * s // n)                     # 換算成邏輯像素（往上取整）
        lx = min(max(PX + 3, ax - lw // 2), PX + PW - 3 - lw)
        ly = iy + ih + 5 if iy + ih + 5 + lh <= PY + PH - 3 else iy - 5 - lh
        fine = px.Surface(tw, th, PARCH_L)
        fw, fh = tw, th
        fine.text(5, 2, title, INK)
        for i, r in enumerate(rows): fine.text(5, 2 + 14 * (i + 1), r, TIP_INK)   # 小字用比 MUTED 深的顏色，比較好讀
        sf.px(lx + 2, ly + 2, lw, lh, HOLE)                           # 實心陰影、外框畫在大圖上（和小屋其他小紙條一樣粗）
        sf.box(lx, ly, lw, lh, PARCH_L); sf.rrect(lx - 1, ly - 1, lw + 2, lh + 2, OUTLINE)
        below = ly > iy                                               # 在下面：上緣對齊尖角；在上面：下緣對齊尖角
        if below: sf.art(ax - 2, ly - 3, ['..k..', '.kwk.', 'kwwwk'], {'k': OUTLINE, 'w': PARCH_L})   # 小尖角指著「？」
        else: sf.art(ax - 2, ly + lh, ['kwwwk', '.kwk.', '..k..'], {'k': OUTLINE, 'w': PARCH_L})
        self.overlay = (lx * n, ly * n if below else (ly + lh) * n - th * s, fine, s)


class SetupDialog:
    """第一次開 Clawd.exe 時的小對話框：Clawd 舉著牌子問要不要「在桌面建立捷徑」「開機時自動啟動」。
    預設都不勾；按「好」照勾的做，按「之後再說」（或 Esc）都不做，兩個都算問過（App.setup_done 記進 settings.json）。
    平台不支援桌面捷徑（Mac，P.HAS_SHORTCUT=False）時只問開機啟動，對話框矮一列。
    和小屋同樣的畫法：邏輯畫布整數倍放大；--selftest 直接呼叫 activate() 模擬按鈕。"""
    def __init__(self, master, on_done, near=None, n=None):
        self.on_done, self.closed = on_done, False
        self.checks = {'shortcut': False, 'autostart': False}
        self.rows = (('shortcut', 'setup.shortcut'),) * bool(P.HAS_SHORTCUT) + (('autostart', 'setup.autostart'),)
        self.dy = 22 * (len(self.rows) - 2)              # 少一列：下面的小字和按鈕往上移
        self.hover = self.pressed = None; self.regions = []; self.drag = None
        self.W, self.H = SETUP_W, 166 + self.dy
        self.win = w = tk.Toplevel(master, bg=OUTLINE)
        w.withdraw(); w.overrideredirect(True); w.attributes('-topmost', True)
        cx, cy = near or P.cursor()
        (l, t_, r, b), _ = P.monitor_at(cx, cy)
        self.N = n or _scale_for(P.primary_dpi(), r - l, b - t_)
        self.img = tk.PhotoImage(master=w, width=self.W * self.N, height=self.H * self.N)   # 要一直留著參考（docs/13）
        self.cv = tk.Canvas(w, width=self.W * self.N, height=self.H * self.N, highlightthickness=0, bd=0, bg=SOIL)
        self.cv.create_image(0, 0, image=self.img, anchor='nw'); self.cv.pack()
        self.cv.bind('<Motion>', self._motion); self.cv.bind('<Leave>', self._leave)
        self.cv.bind('<ButtonPress-1>', self._press); self.cv.bind('<B1-Motion>', self._drag)
        self.cv.bind('<ButtonRelease-1>', self._release)
        w.bind('<Return>', lambda e: self.activate(('btn', 'ok'))); w.bind('<Escape>', lambda e: self.activate(('btn', 'later')))
        ww, wh = self.W * self.N, self.H * self.N
        w.geometry(f'+{max(l, l + (r - l - ww) // 2)}+{max(t_, t_ + (b - t_ - wh) // 3)}')
        self.render()
        w.deiconify(); w.lift()
        try: P.set_floating(w)                           # Mac（Tk 9）上無框視窗要拉到浮動層級才不會被一般視窗蓋住
        except Exception: pass
        try: w.focus_force()
        except Exception: pass
        self.m_hk = self.mac_job = None
        if P.IS_MAC:                                     # Mac 的無框視窗收不到鍵盤事件：游標在視窗上時才暫時註冊 Enter／Esc，離開就放掉
            self.mac_job = w.after(50, self._mac_poll)

    def region(self, x, y, w, h, rid): self.regions.append((x, y, w, h, rid))

    def compose(self):
        """畫整個對話框（邏輯畫布）；tools\\house_shot.py 也拿它存圖"""
        W, H = self.W, self.H
        self.regions = []
        sf = px.Surface(W, H, OUTLINE)
        # 上半：天空，Clawd 站在草地上舉著牌子
        sf.px(1, 1, W - 2, 62, SKY)
        sf.px(20, 10, 12, 3, WHITE); sf.px(23, 8, 6, 2, WHITE); sf.px(W - 40, 14, 14, 3, WHITE)
        q = t('setup.ask'); qw = text_width(q) + 14
        sx = (W - qw) // 2
        mx = W // 2 - 16                                   # Clawd 身體左緣（2 倍大，32 寬）
        for px_ in (mx - 1, mx + 31):                      # 兩根木棍，從牌子下緣接到舉高的手
            sf.px(px_, 26, 2, 14, '#7a4a22'); sf.px(px_ + 1, 26, 1, 14, '#5e3a1a')
        sf.box(sx, 6, qw, 21, PARCH); sf.rrect(sx - 1, 5, qw + 2, 23, OUTLINE)
        sf.hline(sx, 6, qw, PARCH_L); sf.hline(sx, 25, qw, PARCH_D)
        sf.text(sx + 7, 9, q, INK)
        clawd(sf, mx, 40, eyes='happy', legs=2, s=2, blush=True, arms=(-3, -3))
        sf.px(1, 60, W - 2, 4, GRASS); sf.hline(1, 64, W - 2, GRASS_D)
        for gx in range(3, W - 2, 7): sf.px(gx, 58, 1, 2, GRASS)
        # 下半：羊皮紙，兩個勾選項、小字、兩顆按鈕
        sf.px(1, 65, W - 2, H - 66, PARCH); sf.hline(1, 65, W - 2, PARCH_L)
        for i, (k, label) in enumerate(self.rows):
            ry = 74 + i * 22; rid = ('chk', k); hov = self.hover == rid
            if hov: sf.box(10, ry - 2, W - 20, 19, '#fff6e6'); sf.rrect(9, ry - 3, W - 18, 21, WHITE)
            sf.box(16, ry + 1, 13, 13, WHITE, OUTLINE)
            if self.checks[k]: sf.art(18, ry + 5, CHECK, {'k': OK_GREEN}); sf.px(19, ry + 4, 2, 1, PARCH_L)
            sf.text(36, ry, t(label), INK)
            if k == 'shortcut': sf.art(W - 30, ry + 2, ICON_SCREEN, PAL_SCREEN)
            else: sf.art(W - 28, ry + 3, ICON_POWER, {'k': OK_GREEN if self.checks[k] else MUTED})
            self.region(10, ry - 2, W - 20, 19, rid)
        sf.ctext(W // 2, 118 + self.dy, t('setup.note'), MUTED)
        bw = (W - 36) // 2
        for i, (k, label) in enumerate((('later', 'setup.later'), ('ok', 'setup.ok'))):
            bx, by, bh = 12 + i * (bw + 12), 138 + self.dy, 20
            rid = ('btn', k); hov = self.hover == rid; prs = self.pressed == rid; main = k == 'ok'
            dy = 1 if prs else (-1 if hov else 0)
            if not prs: sf.px(bx + 2, by + bh, bw - 2, 2, HOLE)
            sf.bevel(bx, by + dy, bw, bh, (GOLD if main else ('#fff6e6' if hov else PARCH_L)),
                     GOLD_L if main else WHITE, GOLD_D if main else PARCH_D)
            if hov: sf.rrect(bx - 2, by + dy - 2, bw + 4, bh + 4, WHITE); sf.rrect(bx - 3, by + dy - 3, bw + 6, bh + 6, OUTLINE)
            sf.ctext(bx + bw // 2, by + dy + 3, t(label), INK)
            self.region(bx, by, bw, bh, rid)
        return sf

    def render(self):
        if self.closed: return
        self.compose().show(self.win, self.img, self.N)

    def hit(self, e):
        x, y = e.x // self.N, e.y // self.N
        for rx, ry, rw, rh, rid in reversed(self.regions):
            if rx <= x < rx + rw and ry <= y < ry + rh: return rid
        return None

    def _set_hover(self, rid):
        if rid != self.hover and not self.closed:
            self.hover = rid; self.cv.configure(cursor='hand2' if rid else ''); self.render()

    def _motion(self, e):
        if P.IS_MAC and not self.closed: self._mac_set_keys(True)
        if not self.drag: self._set_hover(self.hit(e))

    def _leave(self, e):
        self._set_hover(None)
        if P.IS_MAC: self._mac_set_keys(False)

    def _press(self, e):
        rid = self.hit(e)
        if rid: self.pressed = rid; self.render()
        else: self.drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())   # 按在空白處：拖著走

    def _drag(self, e):
        if self.drag: self.win.geometry(f'+{e.x_root - self.drag[0]}+{e.y_root - self.drag[1]}')

    def _release(self, e):
        p, self.pressed, self.drag = self.pressed, None, None
        if p and self.hit(e) == p: self.activate(p)
        elif not self.closed: self.render()

    def activate(self, rid):
        """按下勾選項或按鈕（--selftest 也直接呼叫）"""
        if self.closed or not rid: return
        if rid[0] == 'chk': self.checks[rid[1]] = not self.checks[rid[1]]; self.render(); return
        if rid[0] == 'btn':
            ok = rid[1] == 'ok'
            self.close()
            self.on_done(ok and self.checks['shortcut'], ok and self.checks['autostart'])

    @staticmethod
    def _cursor(): return P.cursor()

    def _cursor_inside(self):
        cx, cy = self._cursor()
        x, y = self.win.winfo_x(), self.win.winfo_y()
        return x <= cx < x + self.W * self.N and y <= cy < y + self.H * self.N

    def _mac_set_keys(self, on):
        if on and not self.m_hk:
            self.m_hk = P.ComboHotkeys((0x0D, 0x1B), plain=True)
        elif not on and self.m_hk:
            try: self.m_hk.stop()
            except Exception: pass
            self.m_hk = None

    def _mac_poll(self):
        if self.closed: return
        self._mac_set_keys(self._cursor_inside())
        if self.m_hk:
            if self.m_hk.take(0x0D): self.activate(('btn', 'ok')); return
            if self.m_hk.take(0x1B): self.activate(('btn', 'later')); return
        if not self.closed: self.mac_job = self.win.after(50, self._mac_poll)

    def close(self):
        if self.closed: return
        self.closed = True
        if self.mac_job:
            try: self.win.after_cancel(self.mac_job)
            except Exception: pass
            self.mac_job = None
        self._mac_set_keys(False)
        try: self.win.destroy()
        except Exception: pass
