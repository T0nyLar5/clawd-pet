"""把一段反應動畫畫成逐格拼圖 PNG（不用開 Clawd、不用真的戳它）。

用法：
    python tools\\frames.py <反應> [--dur 秒] [--fps 每秒幾格] [--fx 特效] [--wake] [-o 輸出.png]
例如：
    python tools\\frames.py huff
    python tools\\frames.py welcome --wake --fps 6
    python tools\\frames.py pet --fx heart

<反應> 是 App.reaction_pose 認得的名字：dizzy / startle / happy / pet / huff / welcome / huh / stretch（勿擾結束伸懶腰）/ trip（出錯跌一跤）。
另外 sleep 是睡覺的樣子（不是反應，加 --moon 就是勿擾中，加 --dream carrot 就是夢泡泡）。
秒數沒給就用程式裡的 <反應>_DUR 常數（例如 HUFF_DUR），找不到就 1.5 秒。
每格下方不寫字；從左到右、由上到下是時間順序，終端機會印出每格的時間。
"""
import argparse, importlib.machinery, importlib.util, os, sys

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, ROOT)


def load_pet():
    path = os.path.join(ROOT, 'clawd_pet.pyw')
    loader = importlib.machinery.SourceFileLoader('clawd_pet', path)
    spec = importlib.util.spec_from_loader('clawd_pet', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('kind')
    ap.add_argument('--dur', type=float)
    ap.add_argument('--fps', type=float, default=8)
    ap.add_argument('--fx', help='頭上的特效，例如 heart / bang / q')
    ap.add_argument('--wake', action='store_true', help='welcome 用：從睡著醒來的版本')
    ap.add_argument('--moon', action='store_true', help='頭上加勿擾的小月亮')
    ap.add_argument('--dream', help='sleep 用：夢到什麼（carrot / bone / gem / coin / rock / worm）')
    ap.add_argument('--cols', type=int, default=8)
    ap.add_argument('--scale', type=int, default=5)
    ap.add_argument('-o', '--out')
    a = ap.parse_args()

    m = load_pet()
    dur = a.dur or getattr(m, a.kind.upper() + '_DUR', 1.5)
    clock = [0.0]
    m.time.perf_counter = lambda: clock[0]      # 讓動畫照我們指定的時間走

    class Fake:
        """假的 App：只提供 reaction_pose 需要的東西，沒設過的屬性一律當 0"""
        def __getattr__(self, name):
            v = getattr(m.App, name, None)
            if callable(v): return v.__get__(self)
            return 0
    app = Fake()
    t0 = 100.0
    app.react_t0, app.react_kind, app.welcome_wake = t0, a.kind, a.wake

    n = max(1, int(dur * a.fps + 0.5))
    frames = []
    for i in range(n):
        clock[0] = t0 + i / a.fps
        p = {'eyes': 'open'}
        if a.kind == 'sleep':                    # 睡覺（和 step_pet 的 sleep 一樣）
            p.update(m.sleep_pose(i / a.fps))
            if a.dream: p.pop('zzz', None); p['dream'] = m.dream_value(a.dream, i / a.fps)
        elif not app.reaction_pose(p, a.kind):
            sys.exit(f'reaction_pose 不認得「{a.kind}」')
        if a.moon: p['moon'] = True
        fx = ((a.fx, t0),) if a.fx else ()
        frames.append(m.compose(p, clock[0], fx))
        print(f'#{i + 1:02d}  t={i / a.fps:.2f}s')

    cols, sc, GW, GH = min(a.cols, n), a.scale, m.GW, m.GH
    rows = (n + cols - 1) // cols
    W, H = cols * GW * sc, rows * GH * sc
    pix = bytearray(W * H * 4)
    for y in range(H):
        for x in range(W):
            v = 200 if ((x // 10) + (y // 10)) % 2 else 235
            if x % (GW * sc) == 0 or y % (GH * sc) == 0: v = 120   # 格線
            pix[(y * W + x) * 4:(y * W + x) * 4 + 4] = bytes((v, v, v, 255))
    for k, gr in enumerate(frames):
        ox, oy = (k % cols) * GW * sc, (k // cols) * GH * sc
        for y in range(GH):
            for x in range(GW):
                c = gr.c[y][x]
                if not c: continue
                rgb = bytes((int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16), 255))
                for j in range(sc):
                    base = ((oy + y * sc + j) * W + ox + x * sc) * 4
                    pix[base:base + sc * 4] = rgb * sc
    out = a.out or os.path.join(os.path.dirname(ROOT), f'frames_{a.kind}.png')
    m.write_png(out, W, H, pix)
    print(f'{n} 格（{dur:.2f} 秒，每秒 {a.fps:g} 格）→ {out}')


if __name__ == '__main__':
    main()
