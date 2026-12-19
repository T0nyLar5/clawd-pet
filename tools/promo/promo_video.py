"""宣傳短片的場景渲染器：把「像素桌面小劇場」畫成逐格 PNG（1920×1080、30 FPS）。

用法：
    python -X utf8 tools\\promo\\promo_video.py [--scenes 1-8] [--out 資料夾] [--keyframes] [--mp4]
預設輸出到 repo 根目錄的 promo\\frames\\frame_0000.png …（檔名是全片的格數，只畫幾幕也對得上）。
--keyframes 另外輸出幾張關鍵畫面（960×540）和總覽 promo\\keyframes\\sheet.png。
每次出影格都會順便混出音效 promo\\sfx.wav（tools\\promo\\promo_sfx.py 合成的 8-bit 音效）並印出事件清單。
接著用 tools\\promo\\promo_music.py 寫原創配樂 promo\\music.wav，和音效混成 promo\\mix.wav，並畫音量包絡圖 music_env.png
（--no-music 不做配樂）。
--mp4 輸出完影格後呼叫 ffmpeg 合成（H.264、yuv420p、30 FPS、不縮放，聲音 AAC 192k）：
      promo\\clawd_promo.mp4（配樂＋音效）、clawd_promo_sfx.mp4（只有音效）、clawd_promo_silent.mp4（無聲）；
      找不到 ffmpeg 只印提示。promo\\ 裡使用者自己放的檔案（mp3、clawd_promo_music.mp4）不會動到。
影片用到的腳本都放 tools\\promo\\，拆出輔助模組的話檔名以 promo_ 開頭。

畫法：
- 背景（桌布、視窗、工作列、游標）畫在 W×H = 480×270 的邏輯畫布，最近鄰放大 PX = 4 倍。
- Clawd 一律用主程式的 compose(pose, now, effects) 畫（姿勢 dict 照抄 step_pet／burrow_pose／reaction_pose），
  每格 Clawd 像素 = CS = 3 個背景像素（比背景大一級，是主角）。
- 物理（重力、走路速度、起跳拋物線、落地反彈）照主程式的數字，用 U_PER_REAL 換成背景像素。
- 畫面上沒有任何文字、Logo（使用者要求）；視窗內容只用線條和方塊暗示。

整支 29.5 秒共 8 幕：登場 → 跳上視窗 → 被拖走、最小化、摔暈 → 摸摸頭 → Claude Code 連動（終端機、打字、放大鏡、
小 Clawd 塔、等批准）→ 跑到第二個螢幕 → 全螢幕遊戲嚇得挖回地下 → 探出頭、睡著、淡出。
第 6～8 幕的「世界」比畫面寬（兩個螢幕並排），s.cam = 鏡頭往右移了幾個背景像素。

時間軸：SCENES 是一張表（名字、開始秒、長度、畫面函式、音效事件函式）。每幕裡用 beats(t, 表) 把時間切成
「動作段落」，位置用 Keys(關鍵影格 + 緩動) 補間。要調節奏改各幕最上面的 *_BEATS 表就好。
"""
import argparse, importlib.machinery, importlib.util, math, os, shutil, subprocess, sys, time

from PIL import Image, ImageDraw

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(REPO, 'src')
sys.path.insert(0, SRC)


def load_pet():
    loader = importlib.machinery.SourceFileLoader('clawd_pet', os.path.join(SRC, 'clawd_pet.pyw'))
    spec = importlib.util.spec_from_loader('clawd_pet', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


m = load_pet()
CLOCK = [0.0]
m.time.perf_counter = lambda: CLOCK[0]          # 主程式裡看時間的地方（例如 huh 撓頭）照影片的時間走


class FakeApp:
    """假的 App：只為了呼叫 App.reaction_pose 這類方法（和 tools\\frames.py 同一招）"""
    def __getattr__(self, name):
        v = getattr(m.App, name, None)
        if callable(v): return v.__get__(self)
        return 0
APP = FakeApp()

# ───────────────────────── 畫面規格 ─────────────────────────
W, H, PX = 480, 270, 4                         # 邏輯畫布 480×270，放大 4 倍 = 1920×1080
FPS = 30
CS = 3                                         # Clawd 的 1 格 = 3 個背景像素
U_PER_REAL = CS / 4                            # 真的桌寵（中尺寸 S = 4）螢幕上 1 像素 = 影片裡幾個背景像素
G_U = 2600 * U_PER_REAL                        # 重力（step_pet 的 G = 2600·f）
WALK_U = 38 * U_PER_REAL                       # 走路速度（step_pet 的 walk：38·f）
APEX_U = 55 * U_PER_REAL                       # 起跳最高點比目標高多少（launch_to 的 55·f）
BOUNCE_V = 500 * U_PER_REAL                    # 落地速度超過這個會彈一下（step_pet：vy > 500·f）
SQUASH_T = 0.12                                # 落地壓扁幾秒（step() 的 squash_t）
HOP_T = 0.35                                   # 點一下跳一下幾秒（step() 的 hop_t）

TASKBAR_H = 18
GROUND = H - TASKBAR_H                         # 地板 = 工作列上緣（Clawd 腳底站的那一列）
TITLE_H = 11                                   # 視窗標題列高

# 配色（取自 clawd_house.py／pixel_ui.py 的調色盤）
OUTLINE = m.OUTLINE
INK, MUTED = '#3a2a22', '#a08a7a'
PARCH, PARCH_D, PARCH_L = '#f8e9cf', '#d9bf9f', '#fffaf0'
SKY, GRASS, GRASS_D = '#cfe9f2', '#6ccf5a', '#3f8f3a'
GOLD, GOLD_D = '#ffd84a', '#c99a1c'
SLOT, SLOT_D, SLOT_L = '#5a3a28', '#3a2418', '#7a5238'
WALL = ('#fdf6ea', '#f9eedc', '#f4e4cd', '#efdabf')     # 桌布由上到下四段（中間用網點過渡）
CLOUD = '#fffcf5'
SHADOW = '#e4ceb0'                                      # 視窗的陰影
TITLE_A, TITLE_A_HI = '#7fb6c9', '#a9d3e0'              # Clawd 站的視窗：藍色標題列（和橘色的 Clawd 分得開）
TITLE_B, TITLE_B_HI = '#a8cf86', '#c6e3aa'              # 背景的圖片視窗：綠色標題列
BTN_X = '#e86a5a'
CODE = ('#7fb6c9', '#de9a6c', '#a8cf86', '#c9a0dc', '#d9bf9f')

# ───────────────────────── 補間 ─────────────────────────
def ease(kind, u):
    u = max(0.0, min(1.0, u))
    if kind == 'in': return u * u * u
    if kind == 'out': return 1 - (1 - u) ** 3
    if kind == 'io': return 4 * u * u * u if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2
    if kind == 'back':                         # 衝過頭一點再回來
        c = 1.70158; return 1 + (c + 1) * (u - 1) ** 3 + c * (u - 1) ** 2
    if kind == 'step': return 0.0 if u < 1 else 1.0
    return u


def lerp(a, b, u):
    if isinstance(a, tuple): return tuple(lerp(x, y, u) for x, y in zip(a, b))
    return a + (b - a) * u


class Keys:
    """關鍵影格：Keys((秒, 值), (秒, 值, 緩動), ...)。第三欄是「從上一格補到這一格」用的緩動（預設線性）"""
    def __init__(self, *keys):
        self.k = [(k[0], k[1], k[2] if len(k) > 2 else 'lin') for k in keys]

    def __call__(self, t):
        k = self.k
        if t <= k[0][0]: return k[0][1]
        for (t0, v0, _), (t1, v1, e) in zip(k, k[1:]):
            if t <= t1: return lerp(v0, v1, ease(e, (t - t0) / (t1 - t0) if t1 > t0 else 1))
        return k[-1][1]


def beats(t, table):
    """table = [(名字, 長度), ...] 依序的動作段落 → (名字, 段內秒數, 段長)。超過最後一段就停在最後一段"""
    s = 0.0
    for name, dur in table:
        if t < s + dur: return name, t - s, dur
        s += dur
    name, dur = table[-1]
    return name, t - (s - dur), dur


def beat_at(table, name):
    s = 0.0
    for n, dur in table:
        if n == name: return s
        s += dur
    raise KeyError(name)


def launch(fx, fy, tx, ty):
    """照抄 App.launch_to（單位換成背景像素）：回傳 (vx, vy0, 飛行秒數, 落地時的 vy)"""
    rise = fy - ty
    apex = max(rise, 0) + APEX_U
    vy0 = -math.sqrt(2 * G_U * apex)
    T = math.sqrt(2 * apex / G_U) + math.sqrt(2 * (apex - rise) / G_U)
    return (tx - fx) / T, vy0, T, vy0 + G_U * T


def bounce(vy):
    """落地反彈（step_pet：vy > 500·f 時 vy = -vy·0.25、vx 減半）：回傳 (往上的速度, 彈起來到落下的秒數)"""
    if vy <= BOUNCE_V: return 0.0, 0.0
    up = vy * 0.25
    return up, 2 * up / G_U

# ───────────────────────── Clawd 的姿勢（照抄主程式）─────────────────────────
def pose_idle(lx=0, ly=0, blink=False):        # step_pet 最後的發呆（look_at 決定 lx／ly）
    return {'eyes': 'closed' if blink else 'open', 'lx': lx, 'ly': ly}


def pose_walk(now, d):                          # step_pet 的 beh == 'walk'
    return {'eyes': 'open', 'walking': True, 'phase': int(now * 7) % 2, 'lx': d, 'stretch': int(now * 7) % 2}


def pose_squat(d):                              # step_pet 的準備起跳（self.launch）
    return {'squash': 1, 'eyes': 'squint', 'al': 1, 'ar': 1, 'lx': d}


def pose_air(**kw):                             # step_pet 在空中
    p = {'eyes': 'wide', 'al': -2, 'ar': -2}; p.update(kw); return p


def pose_react(kind, **kw):                     # App.reaction_pose（dizzy／happy …）
    p = {'eyes': 'open'}
    APP.reaction_pose(p, kind); p.update(kw); return p


def with_hop(p, u):                             # step() 的「跳一下」：u = 經過秒數 / HOP_T
    if 0 <= u < 1 and not p.get('sit'): p['hop'] = round(math.sin(math.pi * u) * 3)
    return p

# ───────────────────────── 場景佈置 ─────────────────────────
# 視窗 = (x, y, w, h)，背景像素
WIN_A = (214, 136, 140, 100)                   # Clawd 會跳上去、被拖、被最小化的那個
WIN_B = (30, 34, 150, 112)                     # 背景裡的圖片視窗（裝飾）
ICONS = ('folder', 'editor', 'picture', 'terminal', 'globe')   # 工作列中間的圖示；editor = WIN_A、picture = WIN_B、terminal = 第 5 幕的終端機
TERM = (318, 92, 148, 132)                     # 第 5 幕的終端機視窗
# 第二個螢幕（第 6～8 幕）：世界座標接在第一個螢幕右邊，中間隔一道深色邊框縫
M2_GAP = 14
M2X, M2W = W + M2_GAP, 380                     # 第二個螢幕的左邊、寬
M2Y0, M2Y1 = 22, 258                           # 第二個螢幕的上下緣（比較矮，地板比較高 → 要用跳的）
TASKBAR2_H = 16
GROUND2 = M2Y1 - TASKBAR2_H
WORLD_W = M2X + M2W + 40
CAM_END = WORLD_W - W - 4                      # 鏡頭最後停的位置
DESK, BEZEL = '#2b211c', '#151010'
WALL2 = ('#f2f8f3', '#e8f2ec', '#deece4', '#d4e6db')    # 第二個螢幕的桌布：淡薄荷色
ICON_GAP = 18


def icon_x(i):
    return W // 2 - (len(ICONS) * ICON_GAP - 6) // 2 + i * ICON_GAP


def win_btns(x, y, w):
    """標題列右邊三顆按鈕的左上角：(最小化, 最大化, 關閉)"""
    bx = x + w - 3 - 6
    return (bx - 16, y + 3), (bx - 8, y + 3), (bx, y + 3)


class Shot:
    """一格畫面要畫的東西（各幕的函式填好交給 render）"""
    def __init__(self):
        self.wins = []            # [(kind, x, y, w, h, active)]，由後往前
        self.mini = None          # 正在最小化的視窗 (kind, x, y, w, h)
        self.clawd = None         # (fx, fy, pose, effects, rot)：fx, fy = 腳底（背景像素）；rot = 順時針轉幾度
        self.extra = None         # (fx, fy, Grid)：Clawd 以外、用主程式 Grid 畫的東西（土堆）
        self.cursor = None        # (x, y, 按下去了嗎, 按下後幾秒)
        self.open = {'editor', 'picture'}   # 工作列上有開著的視窗（下方小橫條）
        self.active = 'editor'
        self.icon_hop = {}        # 圖示跳一下：{名字: 0～1}
        self.term = None          # 終端機視窗裡的內容狀態（dict，見 draw_term）
        self.tower = None         # 頭上的小 Clawd 塔：[(key, 欄, 列)]（主程式 tower_rows 的 draws）
        self.cam = 0              # 鏡頭（整個桌面）往右移了幾個背景像素；>0 就畫兩個螢幕的大桌面
        self.world = False        # True = 畫兩個螢幕的大桌面（cam = 0 也是）
        self.game = None          # 全螢幕遊戲：(x, y, w, h, 秒)
        self.fade = 0.0           # 淡出成黑：0～1


# ── 第 1 幕：登場（0–2 秒）──
EMERGE_X = 152
S1_BEATS = [('quiet', 0.30), ('mound', 0.18), ('burrow', m.BURROW_UP),
            ('look_l', 0.20), ('look_r', 0.22), ('front', 0.15)]


def mound_grid(t, dur):
    """挖出來之前地面先隆起一小堆土，土粒蹦一下（用主程式的 Grid 畫，外框一樣）"""
    gr = m.Grid(); fx, b = m.FEETX, m.GH - 1
    u = t / dur
    if u < 0.4: gr.px(fx - 2, b, 4, 1, m.SOIL)
    else:
        gr.px(fx - 3, b, 6, 1, m.SOIL); gr.px(fx - 1, b - 1, 3, 1, m.SOIL)
        gr.px(fx + 3, b - 2 - round(3 * math.sin(math.pi * (u - 0.4) / 0.6)), 1, 1, m.SOIL)
        gr.px(fx - 4, b - 1 - round(2 * math.sin(math.pi * (u - 0.4) / 0.6)), 1, 1, m.SOIL)
    gr.outline()
    return gr


def scene1(t, now):
    s = Shot()
    s.wins = [('picture', *WIN_B, False), ('editor', *WIN_A, True)]
    name, lt, dur = beats(t, S1_BEATS)
    if name == 'mound': s.extra = (EMERGE_X, GROUND, mound_grid(lt, dur))
    elif name == 'burrow': s.clawd = (EMERGE_X, GROUND, m.burrow_pose('up', lt), (), 0)
    elif name == 'look_l': s.clawd = (EMERGE_X, GROUND, pose_idle(-1), (), 0)
    elif name == 'look_r': s.clawd = (EMERGE_X, GROUND, pose_idle(1), (), 0)
    elif name == 'front': s.clawd = (EMERGE_X, GROUND, pose_idle(1, -1, blink=lt < 0.1), (), 0)
    return s


# ── 第 2 幕：走過去、跳上視窗（2–5.5 秒）──
S2_WALK = 1.10
WALK_END_X = EMERGE_X + WALK_U * S2_WALK
LAND_X = WIN_A[0] + 30
J_VX, J_VY, J_T, J_LAND_V = launch(WALK_END_X, GROUND, LAND_X, WIN_A[1])
J_BUP, J_BT = bounce(J_LAND_V)                 # 落在視窗上還會小彈一下（真的桌寵也會）
ON_X = LAND_X + J_VX * 0.5 * J_BT              # 彈完停下來的位置
S2_BEATS = [('walk', S2_WALK), ('peek', 0.30), ('squat', 0.25), ('jump', J_T), ('bounce', J_BT),
            ('land', SQUASH_T), ('idle', 0.22), ('happy', 3.5)]   # 最後一段長度不重要：幕長到了就切


def scene2(t, now):
    s = Shot()
    s.wins = [('picture', *WIN_B, False), ('editor', *WIN_A, True)]
    name, lt, dur = beats(t, S2_BEATS)
    if name == 'walk':
        s.clawd = (EMERGE_X + WALK_U * lt, GROUND, pose_walk(now, 1), (), 0)
    elif name == 'peek':                       # 停下來抬頭看一眼要跳的視窗
        s.clawd = (WALK_END_X, GROUND, pose_idle(1, -1), (), 0)
    elif name == 'squat':
        s.clawd = (WALK_END_X, GROUND, pose_squat(1), (), 0)
    elif name == 'jump':
        x = WALK_END_X + J_VX * lt
        y = GROUND + J_VY * lt + 0.5 * G_U * lt * lt
        s.clawd = (x, y, pose_air(), (), 0)
    elif name == 'bounce':
        y = WIN_A[1] - (J_BUP * lt - 0.5 * G_U * lt * lt)
        s.clawd = (LAND_X + J_VX * 0.5 * lt, y, pose_air(squash=1), (), 0)
    elif name == 'land':
        s.clawd = (ON_X, WIN_A[1], dict(pose_idle(), squash=1), (), 0)
    elif name == 'idle':
        s.clawd = (ON_X, WIN_A[1], pose_idle(0, 0), (), 0)
    else:                                      # 站穩了，開心跳一下冒愛心（= react('happy', 1.0, 'heart', hop=True)）
        t0 = now - lt
        s.clawd = (ON_X, WIN_A[1], with_hop(pose_react('happy'), lt / HOP_T), (('heart', t0),), 0)
    return s


# ── 第 3 幕：被拖著走 → 最小化 → 摔下來頭暈（5.5–9.5 秒）──
HEAD_FIRST = False                             # True = 影片專用的倒栽蔥著地（把畫好的整格轉 90°／180°）；使用者選了 False：照主程式腳先著地、壓扁、彈一下
DRAG_DX = 34                                   # 視窗被拖多遠
MIN_T = 0.32                                   # 最小化動畫幾秒
FALL_H = GROUND - WIN_A[1]
FALL_T = math.sqrt(2 * FALL_H / G_U)
POP_MUL = 1.5 if HEAD_FIRST else 1.0           # 倒栽蔥後彈起來翻正：比真的反彈（vy·0.25）大一點，翻身才看得清楚
F_BUP, F_BT = bounce(G_U * FALL_T)
F_BUP, F_BT = F_BUP * POP_MUL, F_BT * POP_MUL
S3_BEATS = [('approach', 0.45), ('press', 0.10), ('drag', 0.60), ('release', 0.10), ('to_min', 0.30),
            ('click', 0.08), ('hang', 0.25), ('fall', FALL_T)] + ([('head', 0.30)] if HEAD_FIRST else []) + \
           [('pop', F_BT), ('dizzy', 4.0)]
GRAB_DX = 108                                  # 游標抓標題列的哪裡（離視窗左邊）：離 Clawd 超過「一隻 Clawd」，真的桌寵才不會躲（step_pet 的 flee）


def scene3(t, now):
    s = Shot()
    B = {n: beat_at(S3_BEATS, n) for n, _ in S3_BEATS}
    ax, ay, aw, ah = WIN_A
    wx = Keys((B['drag'], ax), (B['release'], ax + DRAG_DX, 'io'))(t)
    grab = (ax + GRAB_DX, ay + 5)
    mb = win_btns(ax + DRAG_DX, ay, aw)[0]
    minbtn = (mb[0] + 3, mb[1] + 3)
    cur = Keys((0, (W + 12, 96)), (B['press'], grab, 'out'),
               (B['drag'], grab), (B['release'], (grab[0] + DRAG_DX, grab[1]), 'io'),
               (B['to_min'], (grab[0] + DRAG_DX, grab[1])), (B['click'], minbtn, 'io'),
               (B['fall'] + 0.4, minbtn), (4.0, (minbtn[0] + 22, minbtn[1] - 16), 'io'))(t)
    down = B['press'] <= t < B['release'] or B['click'] <= t < B['hang']
    since = t - (B['press'] if t < B['click'] else B['click'])
    s.cursor = (cur[0], cur[1], down, since)

    s.wins = [('picture', *WIN_B, False)]
    m0 = B['hang']                             # 放開最小化鈕的那一刻視窗開始縮
    if t < m0:
        s.wins.append(('editor', wx, ay, aw, ah, True))
    else:
        s.active = None
        u = ease('in', (t - m0) / MIN_T)
        if u < 1:
            ix = icon_x(ICONS.index('editor'))
            tgt = (ix, GROUND + 3, 12, 10)
            s.mini = ('editor', *lerp((wx, ay, aw, ah), tgt, u))
        else:
            hop = (t - m0 - MIN_T) / 0.2       # 縮進工作列後圖示跳一下
            if hop < 1: s.icon_hop['editor'] = hop

    name, lt, dur = beats(t, S3_BEATS)
    cx = ON_X + (wx - ax)                      # 站在視窗上：視窗動多少就跟著動多少（step_pet 的「載著走」）
    look = 1 if t > 0.25 else 0                # 游標從右邊進來，晚一拍才看過去（LOOK_DELAY）
    if name == 'approach':
        s.clawd = (cx, ay, pose_idle(look), (), 0)
    elif name in ('press', 'drag'):            # 腳下的視窗被拖走：眼睛睜大看著游標
        s.clawd = (cx, ay, dict(pose_idle(1), eyes='wide'), (), 0)
    elif name in ('release', 'to_min', 'click'):
        s.clawd = (cx, ay, pose_idle(1, blink=name == 'to_min' and 0.1 < lt < 0.2), (), 0)
    elif name == 'hang':                       # 腳下突然空了：懸空一瞬、冒「!」、往下看
        s.clawd = (cx, ay, pose_air(ly=1), (('bang', now - lt),), 0)
    elif name == 'fall':                       # fall_off(0)：直直往下掉
        y = ay + 0.5 * G_U * lt * lt
        u = lt / dur
        rot = 0 if not HEAD_FIRST or u < 0.3 else (90 if u < 0.65 else 180)
        s.clawd = (cx, y, pose_air(), (), rot)
    elif name == 'head':                       # 頭著地：倒栽蔥、腳在空中亂踢
        p = {'eyes': 'x', 'walking': True, 'phase': int(now * 14) % 2, 'al': -2, 'ar': -2}
        if lt < SQUASH_T: p['squash'] = 1
        s.clawd = (cx, GROUND, p, (), 180 if HEAD_FIRST else 0)
    elif name == 'pop' and HEAD_FIRST:         # 彈起來翻正（先轉到 270° 再正過來，繼續順時針翻）
        y = GROUND - (F_BUP * lt - 0.5 * G_U * lt * lt)
        s.clawd = (cx, y, pose_air(eyes='x'), (), 270 if lt < dur * 0.4 else 0)
    elif name == 'pop':                        # 腳先著地彈一下（step_pet：vy·0.25；空中還是在空中的姿勢，step() 疊上落地壓扁）
        y = GROUND - (F_BUP * lt - 0.5 * G_U * lt * lt)
        s.clawd = (cx, y, pose_air(squash=1) if lt < SQUASH_T else pose_air(), (), 0)
    else:                                      # 頭暈：主程式的 dizzy（×× 眼、星星繞圈）
        p = pose_react('dizzy')
        if lt < SQUASH_T: p['squash'] = 1
        s.clawd = (cx, GROUND, p, (), 0)
    return s


# ── 音效事件：每幕一個函式，從 beats 表算出時間，回傳 [(幕內秒數, 音效名, 參數)]（音效在 promo_sfx.py）──
# 改了 *_BEATS 的長度，音效會自動跟著移動
def events1(start, dur):
    B = {n: beat_at(S1_BEATS, n) for n, _ in S1_BEATS}
    out_t = B['burrow'] + 0.75                 # burrow_pose('up')：0.75 秒時整隻出來（小跳一下）
    return [(B['mound'], 'dig', {'dur': out_t - B['mound']}),
            (out_t, 'hop', {'vol': 0.45}),
            (B['burrow'] + 0.80, 'dig', {'dur': 0.12, 'vol': 0.5, 'seed': 11})]   # 抖一抖拍掉灰塵


def events2(start, dur):
    B = {n: beat_at(S2_BEATS, n) for n, _ in S2_BEATS}
    ev = []
    k = math.ceil((start + B['walk']) * 7)    # 腳步 = 走路姿勢換腳的那一格（phase = int(now·7) % 2）
    while k / 7 < start + B['walk'] + S2_WALK:
        ev.append((k / 7 - start, 'step', {'seed': k})); k += 1
    ev += [(B['jump'], 'hop', {}),
           (B['bounce'], 'land', {'vol': 0.7})]
    if J_BT: ev.append((B['land'], 'land', {'vol': 0.25}))   # 小彈一下後再落一次
    ev.append((B['happy'], 'ding', {}))
    return ev


def events3(start, dur):
    B = {n: beat_at(S3_BEATS, n) for n, _ in S3_BEATS}
    hit = B['head'] if HEAD_FIRST else B['pop']
    ev = [(B['press'], 'click', {}),
          (B['drag'], 'whoosh', {'dur': B['release'] - B['drag']}),
          (B['click'], 'click', {'vol': 0.7}),
          (B['hang'], 'minimize', {'dur': MIN_T}),
          (B['hang'] + 0.02, 'ping', {}),
          (B['fall'], 'fall', {'dur': FALL_T}),
          (hit, 'land', {'vol': 1.0})]
    if F_BT: ev.append((B['dizzy'], 'land', {'vol': 0.3}))
    ev.append((B['dizzy'], 'birds', {'dur': dur - B['dizzy']}))
    return ev


# 各幕的開始秒數（整支 29.5 秒）
T4, T5, T6, T7, T8, T_END = 9.5, 12.0, 19.0, 23.7, 26.2, 29.5   # 第 6 幕縮 0.3 秒讓給收尾（睡著要看得到）
X3 = ON_X + DRAG_DX                            # 第 3 幕摔下來後站的位置（第 4、5 幕都在這裡）
_MB = win_btns(WIN_A[0] + DRAG_DX, WIN_A[1], WIN_A[2])[0]
CUR3_END = (_MB[0] + 3 + 22, _MB[1] + 3 - 16)  # 第 3 幕結束時游標的位置
CUR_OFF = (W + 14, 40)                         # 游標停在畫面外（右上）
REST_TOP = m.compose({'eyes': 'open'}, 0.0).top   # 本體站好時的頭頂列（算塔的地面用）
DIZZY_DUR = 2.2                                # step_pet：落地太用力 react('dizzy', 2.2)


def calm_shot(term=None):
    """第 4 幕之後的桌面：WIN_A 已最小化，只剩圖片視窗（＋終端機）"""
    s = Shot()
    s.wins = [('picture', *WIN_B, False)]
    s.active = None
    if term is not None:
        s.wins.append(('terminal', *term, True)); s.open = s.open | {'terminal'}; s.active = 'terminal'
    return s


# ── 第 4 幕：摸摸頭（9.5–12 秒）──
DIZZY_LEFT = (5.5 + beat_at(S3_BEATS, 'dizzy') + DIZZY_DUR) - T4    # 第 3 幕的頭暈到第 4 幕還剩幾秒
RUB_HZ, RUB_AMP = 2.6, 11                      # 摸頭：左右來回幾次／秒、幅度（背景像素）
PET_DELAY = 0.3                                # 摸多久才開心（主程式 pet_meter 累積到 PET_THRESHOLD）
PET_LINGER = 0.6                               # 停手後開心多久（react('pet', 0.6)）
S4_BEATS = [('dizzy', DIZZY_LEFT), ('rub', 1.3), ('linger', PET_LINGER), ('idle', 9)]
HEAD = (X3 + 1, GROUND - (m.GH - REST_TOP) * CS + 1)   # 游標尖端摸的位置：頭頂外框往下一點


def scene4(t, now):
    s = calm_shot()
    B = {n: beat_at(S4_BEATS, n) for n, _ in S4_BEATS}
    name, lt, dur = beats(t, S4_BEATS)
    r0, r1 = B['rub'], B['linger']
    if t < r0: cur = Keys((0, CUR3_END), (r0, HEAD, 'io'))(t)
    elif t < r1:
        u = t - r0
        amp = RUB_AMP * min(1, u / 0.15) * min(1, (r1 - t) / 0.1)
        cur = (HEAD[0] + amp * math.sin(math.tau * RUB_HZ * u), HEAD[1] + abs(math.sin(math.tau * RUB_HZ * u)) * 1.5)
    else: cur = Keys((r1, HEAD), (r1 + 0.6, CUR_OFF, 'in'))(t)
    s.cursor = (cur[0], cur[1], False, 9)
    pet0 = r0 + PET_DELAY
    if name == 'dizzy':
        s.clawd = (X3, GROUND, pose_react('dizzy'), (), 0)
    elif pet0 <= t < r1 + PET_LINGER:          # 主程式的 pet 反應：^^ 眼、臉紅、一直冒愛心
        s.clawd = (X3, GROUND, pose_react('pet'), (('heart', now - (t - pet0)),), 0)
    else:                                      # 剛醒過來／被摸之前：抬頭看游標
        s.clawd = (X3, GROUND, pose_idle(0, -1 if t < r1 else 0, blink=0.05 < t - r0 < 0.15 or 0.2 < t - r1 - PET_LINGER < 0.3), (), 0)
    return s


def events4(start, dur):
    B = {n: beat_at(S4_BEATS, n) for n, _ in S4_BEATS}
    pet0 = B['rub'] + PET_DELAY
    return [(B['rub'], 'rub', {'dur': B['linger'] - B['rub'], 'hz': RUB_HZ}),
            (pet0, 'ding', {}),
            (pet0 + 0.8, 'ding', {'vol': 0.45})]       # hearts 每 0.8 秒冒一顆


# ── 第 5 幕：Claude Code 連動（12–19 秒）──
S5_BEATS = [('open', 0.3), ('type', 1.35), ('search', 1.15), ('tower', 1.3), ('ask', 0.9), ('done', 2.0)]
SUB_LEAVE = 0.0                                # 小 Clawd 在本體開始等批准時就做完工作、揮手掰掰（ask 開始後幾秒）
SS = 2                                         # 小 Clawd 的 1 格 = 2 個背景像素（主程式 S2 比 S 小一號；中尺寸 4→3 換算是 2.25，取整數 2）
SUBS = [{'seed': 2, 'state': 'type', 'drop': 0.0}, {'seed': 3, 'state': 'search', 'drop': 0.62}]   # 塔上兩隻（drop = 進塔階段後幾秒掉下來）
T_FALL = math.sqrt(2 * m.T_DROP / m.T_GRAV)    # 小 Clawd 從頭上 T_DROP 格掉下來疊好要幾秒
T_TH = m.T_BASE + math.ceil(17 * CS / SS) + 1  # 塔的格子高（tower_resize 的 TH）
APPROVE = (TERM[0] + 10, TERM[1] + TERM[3] - 16)   # 終端機裡「批准」方塊的左上角


def tower_ground(top):
    return m.T_BASE + ((m.GH - top + 1) * CS) // SS - 1     # tower_step 的 ground（地面在塔格子的第幾列）


def sub_stack(t, now, B):
    """塔上還疊著的小 Clawd（照 tower_step：從頭上 T_DROP 格用 T_GRAV 掉下來、疊好壓扁一下、要走了先揮手）。
    回傳 ([(key, 欄, 列)], 第一隻剛疊上去要不要壓扁本體)；列是塔格子的列（錨點 = 腳底）"""
    t0, leave, jump_at = B['tower'], B['ask'] + SUB_LEAVE, B['ask'] + SUB_LEAVE + m.T_WAVE
    out, feet, squash = [], m.T_BASE - 1, False
    for i, sb in enumerate(SUBS):
        d0 = t0 + sb['drop']
        if t < d0 or t >= jump_at: continue
        e = {'seed': sb['seed'], 'state': sb['state']}
        if t >= leave: e['leave'] = now - (t - leave)
        k = t - d0
        if k < T_FALL: row = feet - m.T_DROP + 0.5 * m.T_GRAV * k * k
        else:
            row = feet
            if k - T_FALL < 0.12: e['landed_t'] = now - (k - T_FALL); squash = squash or i == 0
        key = m.pose_key(m.sub_pose(e, now, None))
        out.append((key, m.TCX, round(row)))
        feet = round(row) - (m.GH - 1) + m.sprite(key)[1] - 2
    return out, squash


def sub_jumps(B):
    """每隻小 Clawd 跳下去的軌跡：(起跳秒數, [(往哪邊, 起跳列, 飛多久)])。起跳列 = 揮完手那一刻疊的位置；
    落地 = 回到塔格子的地面列（本體站好時的頭頂算出來的 ground）"""
    jump_at = B['ask'] + SUB_LEAVE + m.T_WAVE
    rows0 = [r for _, _, r in sub_stack(jump_at - 1e-4, T5 + jump_at - 1e-4, B)[0]]
    ground = tower_ground(REST_TOP)
    out = []
    for sb, jy0 in zip(SUBS, rows0):
        t_land = (24 + math.sqrt(24 * 24 + 2 * m.T_GRAV * max(0, ground - jy0))) / m.T_GRAV   # jvy = -24、T_GRAV
        out.append((1 if sb['seed'] % 2 else -1, jy0, t_land))
    return jump_at, out


def tower_state(t, now, top, B):
    """這一格塔上要畫的小圖：疊著的＋跳下去的（拋物線 jvx = ±17、jvy = -24）→ 落地揮手 0.45 秒 → 啵 T_POOF 秒"""
    draws, squash = sub_stack(t, now, B)
    jump_at, plan = sub_jumps(B)
    if t >= jump_at:
        jt = t - jump_at
        shift = tower_ground(top) - tower_ground(REST_TOP)     # 本體頭頂高低變了，塔格子的地面列跟著變（落地的留在地上）
        for sb, (d, jy0, t_land) in zip(SUBS, plan):
            e = {'seed': sb['seed'], 'state': sb['state']}
            if jt < t_land:
                e['jump'] = now - jt
                draws.append((m.pose_key(m.sub_pose(e, now, None)), m.TCX + round(d * 17 * jt),
                              round(jy0 - 24 * jt + 0.5 * m.T_GRAV * jt * jt)))
            else:
                lt = jt - t_land; col, row = m.TCX + round(d * 17 * t_land), tower_ground(REST_TOP) + shift
                if lt < 0.45:
                    e['land'] = now - lt; draws.append((m.pose_key(m.sub_pose(e, now, None)), col, row))
                elif lt < 0.45 + m.T_POOF: draws.append((('p', round((lt - 0.45) / m.T_POOF, 1)), col, row))
    return draws, squash


def sub_times(B):
    """每隻小 Clawd 的（落地、開始啵）時間，音效用"""
    jump_at, plan = sub_jumps(B)
    return [(jump_at + tl, jump_at + tl + 0.45) for _, _, tl in plan]


def term_state(t, B):
    """終端機裡畫什麼（沒有字，只有線條和方塊）"""
    st = {'lines': 0.0, 'scan': None, 'subs': 0, 'sub_prog': (0.0, 0.0), 'button': None, 'after': 0.0,
          'blink': int(t * 3) % 2 == 0}
    st['lines'] = 0.6 + 5.4 * max(0.0, min(1.0, (t - B['type']) / (B['search'] - B['type'])))
    if B['search'] <= t < B['tower']: st['scan'] = (t - B['search']) / (B['tower'] - B['search'])
    for i, sb in enumerate(SUBS):
        d0 = B['tower'] + sb['drop']
        if t >= d0:
            st['subs'] = i + 1
    st['sub_prog'] = tuple(max(0.0, min(1.0, (t - B['tower'] - sb['drop']) / 1.2)) for sb in SUBS)
    if B['ask'] <= t < B['done']: st['button'] = 'blink' if int((t - B['ask']) * 5) % 2 == 0 else 'dim'
    elif t >= B['done']:
        st['button'] = 'ok'; st['after'] = min(3.0, (t - B['done']) * 3.5)
    return st


def scene5(t, now):
    B = {n: beat_at(S5_BEATS, n) for n, _ in S5_BEATS}
    name, lt, dur = beats(t, S5_BEATS)
    ix = icon_x(ICONS.index('terminal'))
    if name == 'open':                         # 從工作列的圖示彈開（最小化的反過來）
        u = ease('out', lt / dur)
        s = calm_shot(); s.mini = ('terminal', *lerp((ix, GROUND + 3, 12, 10), TERM, u)); s.open = s.open | {'terminal'}
    else:
        s = calm_shot(TERM)
    s.term = term_state(t, B)
    click = B['done']
    cur = Keys((0, CUR_OFF), (B['ask'] + 0.25, CUR_OFF), (click - 0.08, (APPROVE[0] + 9, APPROVE[1] + 3), 'out'),
               (click + 0.35, (APPROVE[0] + 9, APPROVE[1] + 3)), (click + 1.2, CUR_OFF, 'in'))(t)
    s.cursor = (cur[0], cur[1], click <= t < click + 0.08, t - click)

    p = {'eyes': 'open'}; fx = ()
    if name == 'open':
        p = pose_idle(1)
    elif name in ('type', 'search', 'tower'):  # App.cc_pose：type 打小鍵盤、search 放大鏡、（塔疊上來時）listen 抬頭搓手
        APP.cc_state = {'type': 'type', 'search': 'search', 'tower': 'listen'}[name]
        APP.cc_pose(p, now, 0, 0)
    elif name == 'ask':                        # cc_pose 的 ask：看著游標（還沒進來就看鏡頭）、舉手招手、偶爾小跳；cc_overlay 疊「?」
        lx = 1 if t > B['ask'] + 0.25 + 0.25 else 0
        p.update(eyes='open', lx=lx, ly=1 if t > click - 0.3 else 0, al=0, ar=-4 + int(now * 5) % 2, ask=True)
        if now % 1.6 < 0.15: p['hop'] = 1
    else:                                      # 批准了：react('happy', 1.0, 'heart', hop=True)
        p = with_hop(pose_react('happy'), lt / HOP_T); fx = (('heart', now - lt),)
    top = m.compose(p, now, fx).top
    draws, squash = tower_state(t, now, top, B)
    if squash: p['squash'] = 1                 # 第一隻疊上來時本體被壓一下（tower_step 的 squash_t）
    s.clawd = (X3, GROUND, p, fx, 0)
    s.tower = draws or None
    return s


def events5(start, dur):
    B = {n: beat_at(S5_BEATS, n) for n, _ in S5_BEATS}
    ev = [(0.0, 'restore', {}),
          (B['type'], 'typing', {'dur': B['search'] - B['type']}),
          (B['search'], 'lens', {}),
          (B['search'] + 0.6, 'lens', {'vol': 0.6})]
    for sb in SUBS:
        ev.append((B['tower'] + sb['drop'], 'spawn', {}))
        ev.append((B['tower'] + sb['drop'] + T_FALL, 'land', {'vol': 0.18}))
    ev += [(B['ask'], 'wave_hi', {}),
           (B['done'], 'click', {}),
           (B['done'] + 0.03, 'ding', {}),
           (sub_jumps(B)[0], 'hop', {'vol': 0.35})]
    for land_t, poof_t in sub_times(B):
        ev.append((poof_t, 'poof', {}))
    return ev


# ── 第 6 幕：跨螢幕（19–24 秒）──
ROAM_U = 80 * U_PER_REAL                       # step_pet 的 roam：80·f 小跑步
EDGE_X = W - 9 * CS                            # ground_span：螢幕邊界往內 9 格
TX6 = M2X + 24 * CS                            # floor_targets：落點在隔壁螢幕邊界往內 24 格
RUN_T = (EDGE_X - X3) / ROAM_U
J6_VX, J6_VY, J6_T, J6_LAND_V = launch(EDGE_X, GROUND, TX6, GROUND2)
J6_BUP, J6_BT = bounce(J6_LAND_V)
X6 = TX6 + J6_VX * 0.5 * J6_BT
S6_BEATS = [('look', 0.3), ('run', RUN_T), ('squat', 0.25), ('jump', J6_T), ('bounce', J6_BT),
            ('land', SQUASH_T), ('idle', 9)]


def scene6(t, now):
    B = {n: beat_at(S6_BEATS, n) for n, _ in S6_BEATS}
    s = calm_shot(TERM); s.term = term_state(99, {n: beat_at(S5_BEATS, n) for n, _ in S5_BEATS})
    s.world = True
    s.cam = round(Keys((B['run'], 0), (B['jump'], CAM_END * 0.72, 'io'), (B['idle'] + 0.35, CAM_END, 'io'))(t))
    name, lt, dur = beats(t, S6_BEATS)
    if name == 'look':
        s.clawd = (X3, GROUND, pose_idle(1), (), 0)
    elif name == 'run':                        # roam：walking、phase = int(now·11) % 2、一步一伸
        s.clawd = (X3 + ROAM_U * lt, GROUND, {'eyes': 'open', 'walking': True, 'phase': int(now * 11) % 2, 'lx': 1,
                                             'stretch': int(now * 11) % 2}, (), 0)
    elif name == 'squat':
        s.clawd = (EDGE_X, GROUND, pose_squat(1), (), 0)
    elif name == 'jump':
        s.clawd = (EDGE_X + J6_VX * lt, GROUND + J6_VY * lt + 0.5 * G_U * lt * lt, pose_air(), (), 0)
    elif name == 'bounce':
        s.clawd = (TX6 + J6_VX * 0.5 * lt, GROUND2 - (J6_BUP * lt - 0.5 * G_U * lt * lt), pose_air(squash=1), (), 0)
    elif name == 'land':
        s.clawd = (X6, GROUND2, dict(pose_idle(), squash=1), (), 0)
    else:                                      # 落地後左右看看新螢幕
        k = int((lt + 0.2) / 0.45) % 3
        s.clawd = (X6, GROUND2, pose_idle((0, 1, -1)[k], blink=0.5 < lt < 0.6), (), 0)
    return s


def coin_dt():
    """起跳後幾秒正好飛過兩個螢幕中間的縫（縫的中點），金幣音效下在這裡"""
    return ((W + M2X) / 2 - EDGE_X) / J6_VX


def events6(start, dur):
    B = {n: beat_at(S6_BEATS, n) for n, _ in S6_BEATS}
    ev = [(B['run'], 'run', {'dur': RUN_T}), (B['jump'], 'hop', {'vol': 0.6}), (B['jump'] + coin_dt(), 'coin', {'vol': 0.55}),
          (B['bounce'], 'land', {'vol': 0.7})]
    if J6_BT: ev.append((B['land'], 'land', {'vol': 0.25}))
    return ev


# ── 第 7 幕：全螢幕遊戲 → 挖回地下（24–26.5 秒）──
GAME_GROW = 0.2                                # 遊戲畫面從中間擴張到全螢幕幾秒
S7_BEATS = [('calm', 0.12), ('startle', 0.45), ('down', m.BURROW_DOWN), ('game', 9)]
GAME_RECT = (M2X, M2Y0, M2W, M2Y1 - M2Y0)


def game_rect(u):
    gx, gy, gw, gh = GAME_RECT
    cx, cy = gx + gw / 2, gy + gh / 2
    return (cx - gw * u / 2, cy - gh * u / 2, gw * u, gh * u)


def scene7(t, now):
    B = {n: beat_at(S7_BEATS, n) for n, _ in S7_BEATS}
    s = calm_shot(TERM); s.world = True; s.cam = CAM_END
    s.term = term_state(99, {n: beat_at(S5_BEATS, n) for n, _ in S5_BEATS})
    g0 = B['startle'] - 0.05                   # 遊戲開始擴張的時間：Clawd 在它蓋滿之前就嚇到了
    if t >= g0: s.game = (*game_rect(ease('out', (t - g0) / GAME_GROW)), t - g0)
    name, lt, dur = beats(t, S7_BEATS)
    if name == 'calm':
        s.clawd = (X6, GROUND2, pose_idle(0), (), 0)
    elif name == 'startle':                    # react('startle', 0.7, 'bang', hop=True)：大眼、手舉高、「!」、跳一下
        s.clawd = (X6, GROUND2, with_hop(pose_react('startle'), lt / HOP_T), (('bang', now - lt),), 0)
    elif name == 'down':                       # burrow_pose('down')：鑽進地板
        s.clawd = (X6, GROUND2, m.burrow_pose('down', lt), (), 0)
    else:                                      # 鑽完就躲起來了（hide_now）：只剩一小堆土
        s.extra = (X6, GROUND2, mound_shake(0))
    return s                                   # 鑽完就躲起來了（hide_now），畫面上只剩遊戲


def events7(start, dur):
    B = {n: beat_at(S7_BEATS, n) for n, _ in S7_BEATS}
    return [(B['startle'] - 0.05, 'game_on', {}), (B['startle'], 'ping', {}),
            (B['down'], 'dig_down', {'dur': m.BURROW_DOWN})]


# ── 第 8 幕：收尾（26.5–29.5 秒）──
PEEK_T = 0.42                                  # burrow_pose('up') 頭冒出來、左右看的那段結束時間
FADE_T = 0.8
S8_BEATS = [('close', 0.12), ('shake', 0.28), ('peek', PEEK_T), ('hold', 0.28), ('climb', m.BURROW_UP - PEEK_T),
            ('blink', 0.3), ('drowsy', 0.22), ('sleep', 9)]


def mound_shake(t):
    """土堆抖一抖：左右晃一格、土粒蹦起來（Grid 畫，和第 1 幕的土堆同一套）"""
    gr = m.Grid(); fx, b = m.FEETX + (1 if int(t * 24) % 2 else 0), m.GH - 1
    gr.px(fx - 3, b, 6, 1, m.SOIL); gr.px(fx - 1, b - 1, 3, 1, m.SOIL)
    if int(t * 12) % 2: gr.px(fx + 3, b - 2, 1, 1, m.SOIL); gr.px(fx - 5, b - 1, 1, 1, m.SOIL)
    gr.outline()
    return gr


def scene8(t, now):
    B = {n: beat_at(S8_BEATS, n) for n, _ in S8_BEATS}
    s = calm_shot(TERM); s.world = True; s.cam = CAM_END
    s.term = term_state(99, {n: beat_at(S5_BEATS, n) for n, _ in S5_BEATS})
    name, lt, dur = beats(t, S8_BEATS)
    if name == 'close':                        # 遊戲關掉（縮回中間）
        s.game = (*game_rect(1 - ease('in', lt / dur)), 3.0 + lt)
        s.extra = (X6, GROUND2, mound_shake(0))
    elif name == 'shake':
        s.extra = (X6, GROUND2, mound_shake(lt))
    elif name == 'peek':                       # burrow_pose('up')：洞裂開、頭冒出來左看右看
        s.clawd = (X6, GROUND2, m.burrow_pose('up', lt), (), 0)
    elif name == 'hold':                       # 停在只露出頭的那一格，多張望一下
        p = m.burrow_pose('up', PEEK_T - 0.01); p['lx'] = (1, 0, -1)[min(2, int(lt / dur * 3))]
        s.clawd = (X6, GROUND2, p, (), 0)
    elif name == 'climb':
        s.clawd = (X6, GROUND2, m.burrow_pose('up', PEEK_T + lt), (), 0)
    elif name == 'blink':
        s.clawd = (X6, GROUND2, pose_idle(0, blink=0.05 < lt < 0.13 or 0.2 < lt < 0.28), (), 0)
    elif name == 'drowsy':                     # 想睡了：坐下、半睜眼
        s.clawd = (X6, GROUND2, {'sit': True, 'eyes': 'half'}, (), 0)
    else:                                      # step_pet 的 sleep：坐著閉眼、zzz、一呼一吸
        s.clawd = (X6, GROUND2, {'sit': True, 'eyes': 'closed', 'zzz': True,
                                 'stretch': 1 if math.sin(now * 2.5) > 0.3 else 0}, (), 0)
    s.fade = max(0.0, min(1.0, (t - (T_END - T8 - FADE_T)) / (FADE_T - 1 / FPS)))   # 最後一格全黑
    return s


def events8(start, dur):
    B = {n: beat_at(S8_BEATS, n) for n, _ in S8_BEATS}
    out_t = B['climb'] + (0.75 - PEEK_T)       # burrow_pose('up') 第 0.75 秒整隻出來（小跳一下）
    return [(B['shake'], 'dig', {'dur': B['hold'] - B['shake'], 'vol': 0.8, 'seed': 21}),
            (B['climb'], 'dig', {'dur': 0.33, 'seed': 22}),
            (out_t, 'hop', {'vol': 0.4}),
            (B['sleep'], 'purr', {'dur': dur - B['sleep'], 'vol': 0.55, 'period': math.tau / 2.5,
                                       'fade_out': FADE_T})]   # 呼吸和 sleep 的 stretch 一樣快；跟著畫面淡出


SCENES = [                                     # (名字, 開始秒, 長度, 畫面函式, 音效事件函式)
    ('登場', 0.0, 2.0, scene1, events1),
    ('上視窗', 2.0, 3.5, scene2, events2),
    ('摔暈', 5.5, 4.0, scene3, events3),
    ('摸摸頭', T4, T5 - T4, scene4, events4),
    ('Claude Code', T5, T6 - T5, scene5, events5),
    ('跨螢幕', T6, T7 - T6, scene6, events6),
    ('挖回地下', T7, T8 - T7, scene7, events7),
    ('收尾', T8, T_END - T8, scene8, events8),
]

# 關鍵畫面：(檔名, 第幾幕, 段落名, 段內秒數)
KEYFRAMES = [
    ('01_before', 1, 'quiet', 0.15),
    ('02_emerge', 1, 'burrow', 0.62),
    ('03_walk', 2, 'walk', 0.55),
    ('04_jump', 2, 'jump', 0.22),
    ('05_on_window', 2, 'happy', 0.15),
    ('06_dragged', 3, 'drag', 0.40),
    ('07_falling', 3, 'fall', FALL_T * 0.5),
    ('08_dizzy', 3, 'dizzy', 0.6),
    ('09_pet', 4, 'rub', 0.9),
    ('10_type', 5, 'type', 0.9),
    ('11_search', 5, 'search', 0.7),
    ('12_tower', 5, 'tower', 1.35),
    ('13_ask', 5, 'ask', 0.6),
    ('14_poof', 5, 'done', 1.05),
    ('15_run_pan', 6, 'run', RUN_T * 0.6),
    ('16_cross_jump', 6, 'jump', J6_T * 0.45),
    ('17_startle', 7, 'startle', 0.12),
    ('18_burrow_down', 7, 'down', 0.3),
    ('19_peek', 8, 'hold', 0.15),
    ('20_sleep', 8, 'sleep', 0.25),
]
SCENE_BEATS = {1: S1_BEATS, 2: S2_BEATS, 3: S3_BEATS, 4: S4_BEATS, 5: S5_BEATS, 6: S6_BEATS, 7: S7_BEATS, 8: S8_BEATS}

# ───────────────────────── 繪製 ─────────────────────────
_RGB = {}
def rgb(c):
    v = _RGB.get(c)
    if v is None: v = _RGB[c] = (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))
    return v


def rect(d, x, y, w, h, col):
    if w <= 0 or h <= 0: return
    d.rectangle([x, y, x + w - 1, y + h - 1], fill=rgb(col))


BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


def make_wallpaper():
    """淡色桌布：由上到下四段暖色，段與段之間用網點過渡；上方幾朵淡淡的像素雲"""
    img = Image.new('RGB', (W, H)); px = img.load()
    n = len(WALL) - 1
    for y in range(GROUND):
        v = y / GROUND * n
        i = min(int(v), n - 1); fr = v - i
        for x in range(W):
            px[x, y] = rgb(WALL[i + 1] if fr * 16 > BAYER[y % 4][x % 4] + 0.5 else WALL[i])
    d = ImageDraw.Draw(img)
    for cx, cy, s in ((250, 22, 1.0), (412, 46, 0.8), (330, 98, 0.6)):
        for dx, dy, w, h in ((0, 4, 34, 6), (6, 0, 14, 5), (18, 1, 10, 4), (-4, 7, 42, 3)):
            rect(d, round(cx + dx * s), round(cy + dy * s), round(w * s), max(1, round(h * s)), CLOUD)
    return img


def draw_window(d, kind, x, y, w, h, active, shadow=True):
    x, y, w, h = round(x), round(y), round(w), round(h)
    if shadow: rect(d, x + 3, y + 3, w, h, SHADOW)
    rect(d, x, y, w, h, INK)
    if w < 6 or h < 6: return
    tb, hi = (TITLE_A, TITLE_A_HI) if kind == 'editor' else (TITLE_B, TITLE_B_HI)
    th = min(TITLE_H, h - 2) if h >= 24 else max(2, h // 3)
    rect(d, x + 1, y + 1, w - 2, th - 1, tb); rect(d, x + 1, y + 1, w - 2, 1, hi)
    rect(d, x + 1, y + th, w - 2, 1, INK)
    body = (x + 1, y + th + 1, w - 2, h - th - 2)
    if kind == 'editor':
        rect(d, *body, PARCH_L)
    else:
        rect(d, *body, SKY)
    if w < 60 or h < 40: return
    # 標題列：左邊一個小圖示 + 一條代表標題的淡線；右邊三顆按鈕
    rect(d, x + 4, y + 3, 5, 5, PARCH_L); rect(d, x + 5, y + 4, 3, 3, tb if kind == 'picture' else GOLD)
    rect(d, x + 12, y + 5, 26, 2, hi)
    (mx, my), (Mx, My), (cx, cy) = win_btns(x, y, w)
    for bx, by in ((mx, my), (Mx, My)):
        rect(d, bx, by, 6, 6, INK); rect(d, bx + 1, by + 1, 4, 4, PARCH_L)
    rect(d, mx + 1, my + 4, 4, 1, INK)                         # 最小化：底下一條線
    rect(d, Mx + 1, My + 1, 4, 1, INK)                         # 最大化：上緣粗一點的小框
    rect(d, cx, cy, 6, 6, INK); rect(d, cx + 1, cy + 1, 4, 4, BTN_X)
    for i in range(4): rect(d, cx + 1 + i, cy + 1 + i, 1, 1, PARCH_L); rect(d, cx + 4 - i, cy + 1 + i, 1, 1, PARCH_L)
    bx, by, bw, bh = body
    if kind == 'editor':                                       # 程式碼：左邊行號、右邊一行行彩色線條
        rect(d, bx, by, 9, bh, '#f1e6d2')
        lens = ((0, 22, 0), (6, 34, 1), (6, 18, 2), (12, 40, 3), (6, 26, 1), (0, 14, 0),
                (0, 0, 0), (0, 30, 2), (6, 46, 4), (12, 20, 1), (12, 28, 3), (6, 12, 0), (0, 8, 0))
        for i, (ind, ln, c) in enumerate(lens):
            yy = by + 4 + i * 6
            if yy + 2 > by + bh - 3 or ln == 0: continue
            rect(d, bx + 3, yy, 3, 2, PARCH_D)
            rect(d, bx + 13 + ind, yy, min(ln, bw - 18 - ind), 2, CODE[c])
            if ln > 20: rect(d, bx + 13 + ind + ln + 3, yy, min(10, max(0, bw - 22 - ind - ln)), 2, CODE[(c + 2) % 5])
    else:                                                      # 圖片：太陽、兩層小山
        rect(d, bx + bw - 30, by + 10, 10, 10, GOLD); rect(d, bx + bw - 31, by + 12, 12, 6, GOLD)
        rect(d, bx + bw - 28, by + 9, 6, 12, GOLD)
        for i in range(bw):
            h1 = round(26 + 10 * math.sin(i / 17.0) + 4 * math.sin(i / 7.0))
            h2 = round(14 + 6 * math.sin(i / 11.0 + 2))
            rect(d, bx + i, by + bh - h1, 1, h1 - h2, GRASS)
            rect(d, bx + i, by + bh - h2, 1, h2, GRASS_D)


ICON_ART = {   # 12×12 的工作列圖示（'.' 透明）
    'folder':  {'k': INK, 'y': GOLD, 'd': GOLD_D},
    'editor':  {'k': INK, 'w': PARCH_L, 'b': TITLE_A, 'o': '#de9a6c'},
    'picture': {'k': INK, 's': SKY, 'g': GRASS, 'd': GRASS_D, 'y': GOLD},
    'globe':   {'k': INK, 'b': '#5ab4ff', 'g': GRASS},
    'terminal': {'k': INK, 'd': '#2a2333', 't': '#62557a', 'g': '#8ee06a', 'w': '#f4efe6'},
}
ICON_ROWS = {
    'folder':  ['kkkkk.......', 'kyyyyk......', 'kyyyykkkkkkk', 'kddddddddddk', 'kyyyyyyyyyyk', 'kyyyyyyyyyyk',
                'kyyyyyyyyyyk', 'kyyyyyyyyyyk', 'kyyyyyyyyyyk', 'kyyyyyyyyyyk', 'kkkkkkkkkkkk', '............'],
    'editor':  ['.kkkkkkkkkk.', '.kbbbbbbbbk.', '.kkkkkkkkkk.', '.kwwwwwwwwk.', '.kwbbbbwwwk.', '.kwwwoooowk.',
                '.kwbbbwwwwk.', '.kwwwwbbbwk.', '.kwoooowwwk.', '.kwwwwwwwwk.', '.kkkkkkkkkk.', '............'],
    'picture': ['kkkkkkkkkkkk', 'kssssssssssk', 'ksssssssyysk', 'ksssssssyysk', 'kssssssssssk', 'ksssgssssssk',
                'kssgggssgssk', 'ksgggggggggk', 'kgggdddggddk', 'kddddddddddk', 'kkkkkkkkkkkk', '............'],
    'globe':   ['....kkkk....', '..kkbbbbkk..', '.kbbggbbbbk.', '.kbgggbbggk.', 'kbbggbbbgggk', 'kbbbgbbbbggk',
                'kbbbbbbgbbbk', 'kbggbbgggbbk', '.kgggbbggbk.', '.kbgbbbbbbk.', '..kkbbbbkk..', '....kkkk....'],
    'terminal': ['kkkkkkkkkkkk', 'kttttttttttk', 'kkkkkkkkkkkk', 'kddddddddddk', 'kdgddddddddk', 'kddgdddddddk',
                 'kdgdddwwwddk', 'kddddddddddk', 'kddddddddddk', 'kddddddddddk', 'kkkkkkkkkkkk', '............'],
}


def draw_art(d, rows, pal, x, y):
    for j, r in enumerate(rows):
        for i, ch in enumerate(r):
            if ch != '.': rect(d, x + i, y + j, 1, 1, pal[ch])


def draw_taskbar(d, s):
    rect(d, 0, GROUND, W, TASKBAR_H, SLOT_D)
    rect(d, 0, GROUND, W, 1, SLOT_L)
    for i, name in enumerate(ICONS):
        x = icon_x(i)
        hop = s.icon_hop.get(name)
        dy = -round(2 * math.sin(math.pi * hop)) if hop is not None else 0
        draw_art(d, ICON_ROWS[name], ICON_ART[name], x, GROUND + 3 + dy)
        if name == s.active: rect(d, x + 2, H - 3, 8, 2, GOLD)
        elif name in s.open: rect(d, x + 4, H - 3, 4, 2, MUTED)
    # 右下角系統匣：電池、兩個小點（不放時鐘文字）
    rect(d, W - 40, GROUND + 6, 10, 6, MUTED); rect(d, W - 39, GROUND + 7, 6, 4, GRASS); rect(d, W - 30, GROUND + 8, 1, 2, MUTED)
    rect(d, W - 24, GROUND + 8, 2, 2, MUTED); rect(d, W - 18, GROUND + 8, 2, 2, MUTED)


CURSOR_ROWS = [
    'k...........', 'kk..........', 'kwk.........', 'kwwk........', 'kwwwk.......', 'kwwwwk......',
    'kwwwwwk.....', 'kwwwwwwk....', 'kwwwwwwwk...', 'kwwwwwwwwk..', 'kwwwwwkkkkk.', 'kwwkwwk.....',
    'kwk.kwwk....', 'kk..kwwk....', 'k....kwwk...', '.....kwwk...', '......kk....']


def make_cursor():
    img = Image.new('RGBA', (len(CURSOR_ROWS[0]), len(CURSOR_ROWS)), (0, 0, 0, 0))
    pal = {'k': rgb('#120a06') + (255,), 'w': (255, 255, 255, 255)}
    for j, r in enumerate(CURSOR_ROWS):
        for i, ch in enumerate(r):
            if ch != '.': img.putpixel((i, j), pal[ch])
    return img.resize((img.width * PX, img.height * PX), Image.NEAREST)


def grid_image(gr):
    img = Image.new('RGBA', (m.GW, m.GH), (0, 0, 0, 0)); px = img.load()
    for y, row in enumerate(gr.c):
        for x, c in enumerate(row):
            if c:
                if c.lower() == m.KEY: raise ValueError('畫面裡出現透明鍵色')
                px[x, y] = rgb(c) + (255,)
    return img


ROT = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}


def paste_grid(frame, gr, fx, fy, rot=0):
    """把主程式畫好的一格（34×28 Grid）放大 CS·PX 倍貼上。沒轉：腳底中心（FEETX）對齊 (fx, fy)；
    有轉：整團的外框底邊對齊 fy、左右置中對齊 fx（頭朝下時就是頭頂碰地）"""
    img = grid_image(gr)
    if rot:
        img = img.transpose(ROT[rot])
        l, t, r, b = img.getbbox()
        ax, ay = fx - (l + r) / 2 * CS, fy - b * CS
    else:
        ax, ay = fx - m.FEETX * CS, fy - m.GH * CS
    big = img.resize((img.width * CS * PX, img.height * CS * PX), Image.NEAREST)
    frame.paste(big, (round(ax) * PX, round(ay) * PX), big)


TERM_BG, TERM_BAR, TERM_BAR_HI = '#2a2333', '#4a3f57', '#62557a'     # 終端機：深紫灰底、標題列
TERM_LINES = ((0, 46, 0), (0, 30, 2), (6, 58, 4), (6, 38, 1), (0, 52, 3), (6, 24, 2))   # (縮排, 長度, 顏色)：一行行「指令」
TERM_CUR = '#f4efe6'
OK_ON, OK_DIM, OK_DOWN = '#8ee06a', '#4f8a3c', '#3f7a30'


def draw_term(d, x, y, w, h, st):
    """終端機裡的內容：沒有字，只有彩色線條、方塊游標、子代理的進度條、批准按鈕"""
    bx, by, bw = x + 6, y + TITLE_H + 6, w - 12
    n = st['lines']; full = int(n)
    yy = by
    for i, (ind, ln, c) in enumerate(TERM_LINES):
        if i > full: break
        L = min(ln, bw - ind) if i < full else round(min(ln, bw - ind) * (n - full))
        rect(d, bx + ind, yy, 3, 2, MUTED)                                  # 每行開頭一個小方點（提示符號的位置）
        rect(d, bx + ind + 5, yy, L, 2, CODE[c])
        if i == min(full, len(TERM_LINES) - 1) and st['button'] is None and st['subs'] == 0 and st['blink']:
            rect(d, bx + ind + 6 + L, yy - 2, 3, 5, TERM_CUR)               # 方塊游標
        yy += 7
    if st['scan'] is not None:                                             # search：一條亮光從上往下掃過每一行
        sy = by - 2 + round(st['scan'] * (len(TERM_LINES) * 7))
        rect(d, bx - 2, sy, bw + 4, 1, GOLD); rect(d, bx - 2, sy + 1, bw + 4, 1, GOLD_D)
    yy = by + len(TERM_LINES) * 7 + 3
    for i in range(st['subs']):                                            # 子代理：縮排的小方塊＋進度條
        pr = st['sub_prog'][i]
        rect(d, bx + 6, yy, 4, 4, ('#de9a6c', '#c9a0dc')[i])
        rect(d, bx + 14, yy, 60, 4, MUTED); rect(d, bx + 15, yy + 1, 58, 2, TERM_BG)
        rect(d, bx + 15, yy + 1, round(58 * pr), 2, ('#de9a6c', '#c9a0dc')[i])
        yy += 9
    a = st['after']
    for i in range(int(math.ceil(a))):                                     # 批准之後：又長出幾行
        L = round((36, 50, 22)[i] * min(1, a - i))
        rect(d, bx, yy + 2, 3, 2, MUTED); rect(d, bx + 5, yy + 2, L, 2, CODE[(i + 2) % 5])
        yy += 7
    b = st['button']
    if b:                                                                  # 批准按鈕：一顆會閃的綠色方塊（裡面一個打勾的像素）
        ax, ay = APPROVE
        down = b == 'ok'
        rect(d, ax, ay + (1 if down else 0), 18, 9, INK)
        rect(d, ax + 1, ay + 1 + (1 if down else 0), 16, 7, OK_DOWN if down else (OK_ON if b == 'blink' else OK_DIM))
        if not down: rect(d, ax + 1, ay + 8, 16, 1, OK_DIM if b == 'blink' else OK_DOWN)
        oy = ay + (1 if down else 0)
        for i, (cx_, cy_) in enumerate(((6, 4), (7, 5), (8, 6), (9, 5), (10, 4), (11, 3))):
            rect(d, ax + cx_, oy + cy_, 1, 1, '#ffffff')


def draw_terminal_window(d, x, y, w, h, st, shadow=True):
    x, y, w, h = round(x), round(y), round(w), round(h)
    if shadow: rect(d, x + 3, y + 3, w, h, SHADOW)
    rect(d, x, y, w, h, INK)
    if w < 6 or h < 6: return
    th = min(TITLE_H, h - 2) if h >= 24 else max(2, h // 3)
    rect(d, x + 1, y + 1, w - 2, th - 1, TERM_BAR); rect(d, x + 1, y + 1, w - 2, 1, TERM_BAR_HI)
    rect(d, x + 1, y + th, w - 2, 1, INK)
    rect(d, x + 1, y + th + 1, w - 2, h - th - 2, TERM_BG)
    if w < 60 or h < 40: return
    rect(d, x + 4, y + 3, 5, 5, TERM_BG); rect(d, x + 5, y + 6, 2, 1, GRASS)
    (mx, my), (Mx, My), (cx, cy) = win_btns(x, y, w)
    for bx, by in ((mx, my), (Mx, My)):
        rect(d, bx, by, 6, 6, INK); rect(d, bx + 1, by + 1, 4, 4, TERM_BAR_HI)
    rect(d, mx + 1, my + 4, 4, 1, INK); rect(d, Mx + 1, My + 1, 4, 1, INK)
    rect(d, cx, cy, 6, 6, INK); rect(d, cx + 1, cy + 1, 4, 4, BTN_X)
    for i in range(4): rect(d, cx + 1 + i, cy + 1 + i, 1, 1, PARCH_L); rect(d, cx + 4 - i, cy + 1 + i, 1, 1, PARCH_L)
    if st: draw_term(d, x, y, w, h, st)


def make_wallpaper2():
    """第二個螢幕的桌布：淡薄荷色網點漸層＋兩朵雲（顏色和第一個螢幕不一樣，一眼看得出是另一個螢幕）"""
    w, h = M2W, GROUND2 - M2Y0
    img = Image.new('RGB', (w, h)); px = img.load()
    n = len(WALL2) - 1
    for y in range(h):
        v = y / h * n
        i = min(int(v), n - 1); fr = v - i
        for x in range(w):
            px[x, y] = rgb(WALL2[i + 1] if fr * 16 > BAYER[y % 4][x % 4] + 0.5 else WALL2[i])
    d = ImageDraw.Draw(img)
    for cx, cy, s in ((70, 26, 0.9), (300, 52, 0.7)):
        for dx, dy, ww, hh in ((0, 4, 34, 6), (6, 0, 14, 5), (18, 1, 10, 4), (-4, 7, 42, 3)):
            rect(d, round(cx + dx * s), round(cy + dy * s), round(ww * s), max(1, round(hh * s)), '#fbfefc')
    return img


ICONS2 = ('folder', 'picture', 'globe')


def draw_taskbar2(d):
    rect(d, M2X, GROUND2, M2W, TASKBAR2_H, SLOT_D); rect(d, M2X, GROUND2, M2W, 1, SLOT_L)
    x0 = M2X + 8                                              # 第二個螢幕的工作列圖示靠左
    for i, name in enumerate(ICONS2):
        draw_art(d, ICON_ROWS[name], ICON_ART[name], x0 + i * ICON_GAP, GROUND2 + 2)
    rect(d, M2X + M2W - 16, GROUND2 + 7, 2, 2, MUTED); rect(d, M2X + M2W - 10, GROUND2 + 7, 2, 2, MUTED)


GAME_SKY = ('#2d2260', '#3d2f7d', '#5a3f98', '#8352a8', '#c066a0')    # 遊戲：晚霞（由上到下）
GAME_HILL_B, GAME_HILL_F = '#4a3a8c', '#2b5f6e'
GAME_GROUND, GAME_GROUND_D = '#3c8f4a', '#2a6a36'


def make_game(t):
    """全螢幕「遊戲」：晚霞色塊、大大的月亮、兩層往左捲的像素山、一條條往左跑的地面，和一個在跳的小方塊主角。沒有字"""
    w, h = M2W, M2Y1 - M2Y0
    img = Image.new('RGB', (w, h)); d = ImageDraw.Draw(img)
    bh = h * 0.62 / len(GAME_SKY)
    for i, c in enumerate(GAME_SKY): rect(d, 0, round(i * bh), w, round(bh) + 1, c)
    rect(d, 300, 24, 28, 28, '#ffe9a8'); rect(d, 296, 28, 36, 20, '#ffe9a8'); rect(d, 304, 20, 20, 36, '#ffe9a8')
    rect(d, 308, 30, 6, 5, '#f2d88a'); rect(d, 318, 42, 4, 4, '#f2d88a')
    for k in range(14):                                          # 星星：閃一閃
        sx, sy = (k * 97) % w, 8 + (k * 53) % 70
        if (int(t * 6) + k) % 4: rect(d, sx, sy, 1, 1, '#fff6d8')
    gy = round(h * 0.72)
    for layer, (col, amp, per, spd, base) in enumerate(((GAME_HILL_B, 26, 41.0, 30, 62), (GAME_HILL_F, 16, 23.0, 70, 30))):
        off = t * spd
        for x in range(w):
            u = x + off
            hh = round(base + amp * math.sin(u / per) + amp * 0.4 * math.sin(u / (per * 0.37)))
            hh = hh - hh % 3                                       # 山的邊緣一階一階（像素感）
            rect(d, x, gy - hh, 1, hh, col)
    rect(d, 0, gy, w, h - gy, GAME_GROUND)
    off = int(t * 120)
    for x in range(-24, w + 24, 24): rect(d, x - off % 24, gy + 6, 12, 3, GAME_GROUND_D)
    for x in range(-40, w + 40, 40): rect(d, x - (off * 2) % 40, gy + 20, 18, 4, GAME_GROUND_D)
    rect(d, 0, gy, w, 2, '#7fd07a')
    hy = round(abs(math.sin(t * 5.0)) * 22)                       # 小主角：一個會跳的方塊（有一隻眼睛）
    hx = 210
    rect(d, hx - 1, gy - 15 - hy, 14, 15, INK); rect(d, hx, gy - 14 - hy, 12, 13, '#ff7a59')
    rect(d, hx + 7, gy - 11 - hy, 2, 3, INK)
    return img


def tower_image(draws, ground):
    """主程式 tower_rows 貼好的塔格子 → 透明底小圖"""
    rows = m.tower_rows(draws, T_TH, ground)
    img = Image.new('RGBA', (m.TW, T_TH), (0, 0, 0, 0)); px = img.load()
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c:
                if c.lower() == m.KEY: raise ValueError('塔裡出現透明鍵色')
                px[x, y] = rgb(c) + (255,)
    return img


_WALL = None
_WALL2 = None
_CURSOR = None


def render(s, now):
    global _WALL, _WALL2, _CURSOR
    if _WALL is None: _WALL, _WALL2, _CURSOR = make_wallpaper(), make_wallpaper2(), make_cursor()
    cam = round(s.cam) if s.world else 0
    if s.world:                                                    # 兩個螢幕的大桌面：桌子（深色）、螢幕邊框、第二個螢幕
        bg = Image.new('RGB', (WORLD_W, H), rgb(DESK)); bg.paste(_WALL, (0, 0)); d = ImageDraw.Draw(bg)
        rect(d, W, 0, 5, H, BEZEL)
        rect(d, M2X - 5, M2Y0 - 5, M2W + 10, M2Y1 - M2Y0 + 10, BEZEL)
        bg.paste(_WALL2, (M2X, M2Y0)); draw_taskbar2(d)
    else:
        bg = _WALL.copy(); d = ImageDraw.Draw(bg)
    for kind, x, y, w, h, act in s.wins:
        if kind == 'terminal': draw_terminal_window(d, x, y, w, h, s.term)
        else: draw_window(d, kind, x, y, w, h, act)
    draw_taskbar(d, s)
    if s.mini:
        if s.mini[0] == 'terminal': draw_terminal_window(d, *s.mini[1:], None, shadow=False)
        else: draw_window(d, *s.mini, True, shadow=False)
    if s.game:                                                     # 全螢幕遊戲：從中間擴張開來（外面一圈黑框）
        gx, gy, gw, gh, gt = s.game
        if gw >= 1 and gh >= 1:
            gimg = make_game(gt)
            l, t_ = round(gx - M2X), round(gy - M2Y0)
            box = (max(0, l), max(0, t_), min(M2W, l + round(gw)), min(M2Y1 - M2Y0, t_ + round(gh)))
            if box[2] > box[0] and box[3] > box[1]:
                bg.paste(gimg.crop(box), (M2X + box[0], M2Y0 + box[1]))
                if gw < M2W - 1: d.rectangle([M2X + box[0] - 1, M2Y0 + box[1] - 1, M2X + box[2], M2Y0 + box[3]], outline=rgb(INK))
    if s.world: bg = bg.crop((cam, 0, cam + W, H))
    frame = bg.resize((W * PX, H * PX), Image.NEAREST)
    if s.extra:
        fx, fy, gr = s.extra; paste_grid(frame, gr, fx - cam, fy)
    if s.clawd:
        fx, fy, pose, fx_list, rot = s.clawd
        gr = m.compose(pose, now, fx_list)
        if s.tower:                                                # 頭上的小 Clawd 塔（主程式塔視窗的位置算法，比本體小一號）
            img = tower_image(s.tower, tower_ground(gr.top))
            tx0 = fx - m.TCX * SS; ty0 = fy - m.GH * CS + gr.top * CS - CS - m.T_BASE * SS
            big = img.resize((img.width * SS * PX, img.height * SS * PX), Image.NEAREST)
            frame.paste(big, (round(tx0 - cam) * PX, round(ty0) * PX), big)
        paste_grid(frame, gr, fx - cam, fy, rot)
    if s.cursor:
        x, y, down, since = s.cursor
        x, y = round(x) - cam, round(y)
        if down and since < 0.18:                              # 按下去的一瞬間：游標尖端旁邊四條小光芒
            fd = ImageDraw.Draw(frame)
            for dx, dy, w, h in ((-5, -1, 3, 1), (-1, -5, 1, 3), (-4, -4, 1, 1), (2, -4, 1, 1)):
                fd.rectangle([(x + dx) * PX, (y + dy) * PX, (x + dx + w) * PX - 1, (y + dy + h) * PX - 1], fill=rgb(GOLD))
        frame.paste(_CURSOR, (x * PX, y * PX), _CURSOR)
    if s.fade > 0:                                                 # 最後淡出成黑
        frame = Image.blend(frame, Image.new('RGB', frame.size, (0, 0, 0)), min(1.0, s.fade))
    return frame


def shot_at(T):
    """全片第 T 秒的畫面內容"""
    for name, start, dur, fn, _ in SCENES:
        if T < start + dur or fn is SCENES[-1][3]:
            CLOCK[0] = T
            return fn(min(T - start, dur), T)


def parse_scenes(spec):
    if '-' in spec:
        a, b = spec.split('-'); return list(range(int(a), int(b) + 1))
    return [int(x) for x in spec.split(',')]


MP4_CRF = 18                                   # H.264 畫質（越小越清楚、檔案越大）


def find_ffmpeg():
    """找 ffmpeg：先看目前的 PATH；剛用 winget 裝好時這個 shell 的 PATH 可能還沒更新，再查登錄檔裡的使用者／系統 PATH
    和 winget 的捷徑資料夾"""
    exe = shutil.which('ffmpeg')
    if exe: return exe
    dirs = []
    if sys.platform == 'win32':
        try:
            import winreg
            for root, key in ((winreg.HKEY_CURRENT_USER, r'Environment'),
                              (winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment')):
                try:
                    with winreg.OpenKey(root, key) as k: dirs += os.path.expandvars(winreg.QueryValueEx(k, 'Path')[0]).split(';')
                except OSError: pass
        except ImportError: pass
        dirs.append(os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Microsoft', 'WinGet', 'Links'))
    return shutil.which('ffmpeg', path=os.pathsep.join(d for d in dirs if d))


FFMPEG_TIMEOUT = 300                           # ffmpeg 最多跑幾秒（卡住就放棄，不讓整支腳本掛著）


def run_ffmpeg(cmd):
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, timeout=FFMPEG_TIMEOUT)
    except subprocess.TimeoutExpired:
        print(f'ffmpeg 超過 {FFMPEG_TIMEOUT} 秒沒跑完，放棄'); return False
    if r.returncode != 0: print(f'ffmpeg 失敗（代碼 {r.returncode}）')
    return r.returncode == 0


def make_mp4(frames_dir, first, count, out):
    """把 frame_####.png 串成 H.264 MP4（yuv420p、30 FPS、不縮放）。找不到 ffmpeg 就印提示，不當掉"""
    exe = find_ffmpeg()
    if not exe:
        print('找不到 ffmpeg，略過 MP4。裝好後（例如 winget install ffmpeg）重開終端機再跑一次 --mp4，或自己執行：\n'
              f'  ffmpeg -framerate {FPS} -start_number {first} -i "{os.path.join(frames_dir, "frame_%04d.png")}" '
              f'-frames:v {count} -c:v libx264 -crf {MP4_CRF} -pix_fmt yuv420p "{out}"')
        return False
    cmd = [exe, '-nostdin', '-y', '-loglevel', 'error', '-framerate', str(FPS), '-start_number', str(first),
           '-i', os.path.join(frames_dir, 'frame_%04d.png'), '-frames:v', str(count),
           '-c:v', 'libx264', '-preset', 'slow', '-tune', 'animation', '-crf', str(MP4_CRF),
           '-pix_fmt', 'yuv420p', '-r', str(FPS), '-movflags', '+faststart', out]
    # 不加任何縮放濾鏡：影格本來就是 1920×1080；像素是 4 的倍數，yuv420p 的 2×2 色度格剛好對齊，邊緣不會糊
    if not run_ffmpeg(cmd): print('MP4 沒有做出來'); return False
    print(f'MP4 → {out}（{count} 格，{count / FPS:.2f} 秒）')
    return True


def mux_audio(video, wav, out):
    """把聲音（音效或音樂＋音效）放進影片：畫面直接複製（不重新壓縮），聲音轉 AAC 192k"""
    exe = find_ffmpeg()
    if not exe: return False
    # 單聲道複製成左右兩聲道：ffmpeg 9.1 內建的 AAC 編碼器遇到「單聲道 44.1k + 192k」會卡住不動（實測），雙聲道沒問題。
    # 用 pan 原封不動複製（-ac 2 的升混會把音量壓 3 dB）
    if not run_ffmpeg([exe, '-nostdin', '-y', '-loglevel', 'error', '-i', video, '-i', wav, '-map', '0:v', '-map', '1:a',
                       '-c:v', 'copy', '-af', 'pan=stereo|c0=c0|c1=c0', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', out]):
        print(f'{out} 沒有做出來（無聲版還在）'); return False
    print(f'MP4（{os.path.basename(wav)}）→ {out}')
    return True


def collect_events(scenes):
    """全片的音效事件 [(秒, 音效名, 參數)]，依時間排好"""
    ev = []
    for k in scenes:
        name, start, dur, fn, efn = SCENES[k - 1]
        for t, snd, kw in efn(start, dur):
            if 0 <= t < dur: ev.append((start + t, snd, kw))
    return sorted(ev, key=lambda e: e[0])


def make_sfx(scenes, t0, t1, path):
    """把 t0～t1 秒的音效事件混成 WAV（長度和影片一樣），回傳事件清單"""
    import promo_sfx
    ev = collect_events(scenes)
    samples = promo_sfx.mix([(t - t0, snd, kw) for t, snd, kw in ev], t1 - t0)
    promo_sfx.write_wav(path, samples)
    print(f'音效 → {path}（{t1 - t0:.2f} 秒，{len(ev)} 個事件，峰值 {promo_sfx.peak_db(samples):.1f} dBFS）')
    for t, snd, kw in ev:
        extra = ' '.join(f'{k}={v:.2f}' if isinstance(v, float) else f'{k}={v}' for k, v in kw.items() if k != 'seed')
        print(f'  {t:6.2f} 秒（第 {round(t * FPS):3d} 格）  {snd:9s} {extra}')
    return ev


def make_music(t0, t1, sfx_wav, pdir):
    """配樂（tools\\promo\\promo_music.py）：寫 music.wav（已調成混音裡的音量）、和音效混好的 mix.wav、音量包絡圖 music_env.png。
    回傳 mix.wav 的路徑"""
    import promo_music
    music, hits = promo_music.compose_music(sys.modules[__name__], t0, t1)
    sfx = promo_music.read_wav(sfx_wav)
    mixed, music_out, info = promo_music.mix_with_sfx(music, sfx)
    mpath, xpath = os.path.join(pdir, 'music.wav'), os.path.join(pdir, 'mix.wav')
    promo_music.fx.write_wav(mpath, music_out); promo_music.fx.write_wav(xpath, mixed)
    k = 10 ** (info['gain_all_db'] / 20)
    promo_music.envelope_png(os.path.join(pdir, 'music_env.png'), music_out, [x * k for x in sfx], sys.modules[__name__],
                             hits, t0)
    print(f'配樂 → {mpath}（峰值 {info["music_peak"]:.1f} dBFS、響度 {info["music_loud"]:.1f} dB；音效響度 {info["sfx_loud"]:.1f} dB）')
    print(f'混音 → {xpath}（峰值 {info["mix_peak"]:.1f} dBFS，整體 {info["gain_all_db"]:+.1f} dB）')
    for h, t in hits:
        print(f'  重音 {t + t0:6.2f} 秒  {h}')
    return xpath


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scenes', default=f'1-{len(SCENES)}')
    ap.add_argument('--out', default=os.path.join(REPO, 'promo', 'frames'))
    ap.add_argument('--keyframes', action='store_true', help='另外輸出關鍵畫面與總覽 sheet.png')
    ap.add_argument('--no-frames', action='store_true', help='只輸出關鍵畫面')
    ap.add_argument('--mp4', action='store_true', help='輸出完影格後用 ffmpeg 合成 promo\\clawd_promo.mp4')
    ap.add_argument('--no-music', action='store_true', help='不做配樂（只出音效版和無聲版）')
    a = ap.parse_args()
    wall0 = time.time()                        # time.perf_counter 已被換成影片時鐘，計時用 time.time
    scenes = parse_scenes(a.scenes)
    if a.mp4 and a.no_frames: sys.exit('--mp4 需要影格，不能和 --no-frames 一起用')
    if a.mp4 and scenes != list(range(scenes[0], scenes[-1] + 1)): sys.exit('--mp4 的幕要連續（例如 1-3）')

    if not a.no_frames:
        os.makedirs(a.out, exist_ok=True)
        n = 0
        first = round(SCENES[scenes[0] - 1][1] * FPS)
        for k in scenes:
            name, start, dur = SCENES[k - 1][:3]
            f0, f1 = round(start * FPS), round((start + dur) * FPS)
            for i in range(f0, f1):
                T = i / FPS
                render(shot_at(T), T).save(os.path.join(a.out, f'frame_{i:04d}.png'), compress_level=1)
                n += 1
            print(f'第 {k} 幕「{name}」：{f1 - f0} 格（{start:g}–{start + dur:g} 秒）')
        print(f'{n} 格 → {a.out}（{time.time() - wall0:.1f} 秒）')
        pdir = os.path.join(REPO, 'promo')
        wav = os.path.join(pdir, 'sfx.wav')
        make_sfx(scenes, first / FPS, (first + n) / FPS, wav)
        mixwav = None if a.no_music else make_music(first / FPS, (first + n) / FPS, wav, pdir)
        if a.mp4:                              # 使用者自己放進 promo\ 的 mp3、clawd_promo_music.mp4 不會動到
            silent = os.path.join(pdir, 'clawd_promo_silent.mp4')
            if make_mp4(a.out, first, n, silent):
                mux_audio(silent, wav, os.path.join(pdir, 'clawd_promo_sfx.mp4'))
                if mixwav: mux_audio(silent, mixwav, os.path.join(pdir, 'clawd_promo.mp4'))

    if a.keyframes:
        kdir = os.path.join(REPO, 'promo', 'keyframes'); os.makedirs(kdir, exist_ok=True)
        thumbs = []
        for fname, sc, beat, off in KEYFRAMES:
            T = SCENES[sc - 1][1] + beat_at(SCENE_BEATS[sc], beat) + off
            T = round(T * FPS) / FPS                               # 對齊到真的影格
            img = render(shot_at(T), T).resize((960, 540), Image.NEAREST)
            img.save(os.path.join(kdir, fname + '.png'))
            thumbs.append(img.resize((480, 270), Image.NEAREST))
            print(f'關鍵畫面 {fname}：第 {T:.2f} 秒（第 {round(T * FPS)} 格）')
        cols, gap = 4, 4
        rows = (len(thumbs) + cols - 1) // cols
        sheet = Image.new('RGB', (cols * 480 + (cols + 1) * gap, rows * 270 + (rows + 1) * gap), rgb(INK))
        for k, im in enumerate(thumbs):
            sheet.paste(im, (gap + (k % cols) * (480 + gap), gap + (k // cols) * (270 + gap)))
        sheet.save(os.path.join(kdir, 'sheet.png'))
        print(f'總覽 → {os.path.join(kdir, "sheet.png")}')


if __name__ == '__main__':
    main()
