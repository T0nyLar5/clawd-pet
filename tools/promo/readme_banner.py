"""README 最上方的標題動圖：Clawd 從土堆鑽出來、左看右看、揮手打招呼、開心冒愛心、再鑽回去（無縫循環）。

用法：
    python -X utf8 tools\\promo\\readme_banner.py      → docs\\images\\clawd_banner.gif
                                                 ＋預覽 promo\\banner_preview_light.png／banner_preview_dark.png
畫法和宣傳短片（tools\\promo\\promo_video.py）同一套：Clawd 用主程式的 compose 和真的姿勢（burrow_pose、welcome_pose、
reaction_pose）畫，土堆用主程式的 Grid（比影片的大一號、頂上有亮面）。背景透明（GitHub 淺色、深色主題都要好看），GIF 只有一位元透明，
所以只畫不透明的像素、整數倍放大，沒有半透明邊。需要 ffmpeg（palettegen／paletteuse）。

循環接縫：一圈從「靜止的土堆」開始，最後一段鑽回地下（burrow_pose('down')）收尾後又回到同一個靜止土堆，
所以最後一格接回第一格只是「土堆蓋起來」，不會跳。每一格的時間都在 1/FPS 的格點上，一圈剛好整數格。
"""
import os, shutil, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import promo_video as V                       # 會載入主程式（V.m）和同一套姿勢、土堆
from PIL import Image

m = V.m
LW, LH = 160, 40                               # 邏輯畫布（1 格 = Clawd 的 1 格），4:1
SCALE = 5                                      # 放大 5 倍 → 800×200
FPS = 12.5                                     # GIF 的每格時間以 1/100 秒為單位：12.5 FPS = 剛好 8/100 秒（15 FPS 會被捨入成 7/100，整圈變慢）
FEET_Y = LH - 5                                # 腳底（地面線的上一列）
CX = LW // 2                                   # Clawd 站的位置（腳底中心）
LINE_HALF = 52                                 # 地面線往左右各畫多長（實線），之後是越來越稀的點
LINE = '#b48a64'                               # 地面線：中間調的土色，白底、深色底都看得到
LINE_DOT = '#9a7658'

# 一圈的段落（秒）：加起來要是 1/FPS 的整數倍
BEATS = [('rest', 1.0), ('shake', 0.4), ('up', m.BURROW_UP), ('look_l', 0.25), ('look_r', 0.25), ('front', 0.2),
         ('wave', 1.4), ('happy', 1.15), ('down', m.BURROW_DOWN), ('settle', 0.2)]
TOTAL = sum(d for _, d in BEATS)


SOIL_HI = '#b9805a'                            # 土堆頂上的亮面（深色主題上土堆才不會糊成一團）


def mound(t=0.0, size=1.0, shake=False):
    """標題動圖用的土堆：比影片裡的大一號、頂上有亮面（用主程式的 Grid 和外框）。
    shake = 左右抖、土粒蹦起來；size < 1 = 剛落定、還小小的"""
    gr = m.Grid(); b = m.GH - 1
    fx = m.FEETX + ((1 if int(t * 24) % 2 else -1) if shake else 0)
    if size < 1:
        gr.px(fx - 3, b, 6, 1, m.SOIL); gr.px(fx - 1, b - 1, 2, 1, SOIL_HI)
    else:
        gr.px(fx - 5, b, 10, 1, m.SOIL); gr.px(fx - 4, b - 1, 8, 1, m.SOIL); gr.px(fx - 2, b - 2, 4, 1, m.SOIL)
        gr.px(fx - 2, b - 2, 2, 1, SOIL_HI); gr.px(fx - 3, b - 1, 2, 1, SOIL_HI)
        if shake and int(t * 12) % 2:
            gr.px(fx + 5, b - 3, 1, 1, m.SOIL); gr.px(fx - 7, b - 2, 1, 1, m.SOIL)
    gr.outline()
    return gr


def pose_at(t):
    """這一圈第 t 秒：回傳 (Clawd 的 (pose, effects, now) 或 None, 土堆 Grid 或 None)"""
    name, lt, dur = V.beats(t, BEATS)
    if name == 'rest': return None, mound()
    if name == 'shake': return None, mound(lt, shake=lt > 0.12)                       # 停一下才開始抖
    if name == 'up': return (m.burrow_pose('up', lt), (), t), None
    if name == 'look_l': return (V.pose_idle(-1), (), t), None
    if name == 'look_r': return (V.pose_idle(1), (), t), None
    if name == 'front': return (V.pose_idle(0, 0, blink=lt < 0.1), (), t), None
    if name == 'wave':                                     # App.welcome_pose：開心瞇眼、臉紅、舉右手揮（歡迎你回來）
        V.CLOCK[0] = lt
        p = {'eyes': 'open'}; V.APP.welcome_pose(p)
        return (p, (), t), None
    if name == 'happy':                                    # react('pet')：一直冒愛心，開頭跳一下
        p = V.with_hop(V.pose_react('pet'), lt / V.HOP_T)
        return (p, (('heart', t - lt),), t), None
    if name == 'down': return (m.burrow_pose('down', lt), (), t), None
    return None, mound(size=0.5 if lt < 0.1 else 1.0)                                   # settle：土落定，回到第一格的土堆


def draw_grid(img, gr):
    px = img.load()
    ox, oy = CX - m.FEETX, FEET_Y - m.GH
    for y, row in enumerate(gr.c):
        for x, c in enumerate(row):
            if c and 0 <= ox + x < LW and 0 <= oy + y < LH:
                if c.lower() == m.KEY: raise ValueError('畫面裡出現透明鍵色')
                px[ox + x, oy + y] = V.rgb(c) + (255,)


def frame(t):
    img = Image.new('RGBA', (LW, LH), (0, 0, 0, 0))
    px = img.load(); y = FEET_Y
    for x in range(LW):                                    # 地面線：中間實線，兩端越來越稀的點（只用不透明像素做出「淡出」）
        d = abs(x - CX)
        if d <= LINE_HALF: px[x, y] = V.rgb(LINE) + (255,)
        elif d <= LINE_HALF + 8 and d % 2 == 0: px[x, y] = V.rgb(LINE_DOT) + (255,)
        elif d <= LINE_HALF + 20 and d % 4 == 0: px[x, y] = V.rgb(LINE_DOT) + (255,)
    clawd, mound = pose_at(t)
    if mound is not None: draw_grid(img, mound)
    if clawd is not None:
        pose, fx, now = clawd
        draw_grid(img, m.compose(pose, now, fx))
    return img.resize((LW * SCALE, LH * SCALE), Image.NEAREST)


def preview(frames, bg, path, picks=(0.0, 0.18, 0.3, 0.4, 0.5, 0.6, 0.72, 0.85, 0.95)):
    """把幾格疊在指定底色上拼成一張，檢查透明邊"""
    w, h = frames[0].size
    cols = 3; rows = (len(picks) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * w + (cols + 1) * 8, rows * h + (rows + 1) * 8), bg)
    for k, u in enumerate(picks):                          # picks = 一圈裡的位置（0～1）
        f = frames[int(u * len(frames))]
        tile = Image.new('RGB', f.size, bg); tile.paste(f, (0, 0), f)
        sheet.paste(tile, (8 + (k % cols) * (w + 8), 8 + (k // cols) * (h + 8)))
    sheet.save(path)


def main():
    n = round(TOTAL * FPS)
    assert abs(n / FPS - TOTAL) < 1e-6, f'一圈 {TOTAL} 秒不是 1/{FPS} 的整數倍'
    frames = [frame(i / FPS) for i in range(n)]
    out = os.path.join(V.REPO, 'docs', 'images', 'clawd_banner.gif'); os.makedirs(os.path.dirname(out), exist_ok=True)
    exe = V.find_ffmpeg()
    if not exe: sys.exit('找不到 ffmpeg')
    tmp = tempfile.mkdtemp(prefix='clawd_banner_')
    try:
        for i, f in enumerate(frames): f.save(os.path.join(tmp, f'b_{i:03d}.png'))
        src = os.path.join(tmp, 'b_%03d.png')
        # 調色盤：保留一格透明；用時不抖動（像素圖）、alpha < 128 一律透明（本來就只有 0／255）
        # 每一格都畫完整一張（-gifflags -offsetting-transdiff），透明的地方才不會留下上一格的殘影
        flt = ('split[a][b];[a]palettegen=reserve_transparent=1:stats_mode=full[p];'
               '[b][p]paletteuse=dither=none:alpha_threshold=128')
        cmd = [exe, '-nostdin', '-y', '-loglevel', 'error', '-framerate', str(FPS), '-i', src,
               '-filter_complex', flt, '-gifflags', '-offsetting-transdiff', '-loop', '0', out]
        if not V.run_ffmpeg(cmd): sys.exit('GIF 沒有做出來')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    pdir = os.path.join(V.REPO, 'promo'); os.makedirs(pdir, exist_ok=True)
    preview(frames, (255, 255, 255), os.path.join(pdir, 'banner_preview_light.png'))
    preview(frames, (0x0d, 0x11, 0x17), os.path.join(pdir, 'banner_preview_dark.png'))
    print(f'{out}：{frames[0].size[0]}×{frames[0].size[1]}、{n} 格、{FPS:g} FPS（一圈 {TOTAL:.2f} 秒）、'
          f'{os.path.getsize(out) / 1024:.0f} KB')


if __name__ == '__main__':
    main()
