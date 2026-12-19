"""宣傳短片的 8-bit 音效合成器（只用標準函式庫，全部用程式合成，沒有外部音效素材）。

promo_video.py 會把時間軸上的事件 [(秒, 音效名, 參數), ...] 交給 mix()，混成一條 44.1 kHz 16-bit 單聲道 WAV。
每個音效是 SOUNDS 裡的一個函式，回傳 [-1, 1] 的浮點數取樣；參數（例如 dur、vol）由事件帶進來。
調音色：改各函式裡的頻率、長度、音量（amp）。整體音量偏輕，峰值最多 PEAK_DB（-3 dBFS 以下，留給之後配音樂）。

單獨試聽：python -X utf8 tools\\promo\\promo_sfx.py [輸出資料夾]   → 每個音效各存一個 wav
"""
import array, math, os, random, sys, wave

SR = 44100
PEAK_DB = -4.0                    # 混完後的峰值上限（dBFS），比 -3 再保守一點
MASTER = 0.9                      # 整體音量
TAU = 2 * math.pi


# ───────────────────────── 基本零件 ─────────────────────────
def tri(ph):                      # 三角波：最圓、最不刺耳
    return 2 / math.pi * math.asin(math.sin(ph))


def soft_square(ph, k=3.0):       # 圓角方波：有 8-bit 的味道但沒那麼尖
    return math.tanh(k * math.sin(ph)) / math.tanh(k)


WAVES = {'tri': tri, 'sq': soft_square, 'sin': math.sin}


def tone(dur, f0, f1=None, wave='tri', vib=0.0, vibf=0.0, curve='exp'):
    """音高從 f0 滑到 f1（exp = 聽起來均勻的滑音）；vib = 顫音深度（比例）、vibf = 顫音速度"""
    f1 = f0 if f1 is None else f1
    n = max(1, int(dur * SR)); out = [0.0] * n; ph = 0.0; fn = WAVES[wave]
    for i in range(n):
        u = i / n
        f = f0 * (f1 / f0) ** u if curve == 'exp' else f0 + (f1 - f0) * u
        if vib: f *= 1 + vib * math.sin(TAU * vibf * i / SR)
        ph += TAU * f / SR
        out[i] = fn(ph)
    return out


def noise(dur, seed):
    rnd = random.Random(seed)
    return [rnd.uniform(-1, 1) for _ in range(max(1, int(dur * SR)))]


def lowpass(sig, fc):
    """一階低通：把高頻磨圓，避免刺耳"""
    a = 1 - math.exp(-TAU * fc / SR); y = 0.0; out = [0.0] * len(sig)
    for i, x in enumerate(sig):
        y += a * (x - y); out[i] = y
    return out


def highpass(sig, fc):
    lp = lowpass(sig, fc)
    return [x - l for x, l in zip(sig, lp)]


def env(sig, attack=0.004, decay=None, release=0.006):
    """音量包絡：線性起音 attack 秒 → 指數衰減（decay = 時間常數，None 就維持）→ 最後 release 秒淡出（防爆音）"""
    n = len(sig); out = [0.0] * n
    na, nr = max(1, int(attack * SR)), max(1, int(release * SR))
    for i in range(n):
        g = min(1.0, i / na)
        if decay: g *= math.exp(-max(0, i - na) / (decay * SR))
        if i > n - nr: g *= (n - i) / nr
        out[i] = sig[i] * g
    return out


def shape(sig, fn):
    """自訂包絡：fn(u) 給 0～1 的進度回傳音量"""
    n = len(sig)
    return [x * fn(i / n) for i, x in enumerate(sig)]


def gain(sig, g):
    return [x * g for x in sig]


def add(dst, src, at=0, g=1.0):
    """把 src 疊進 dst 的第 at 個取樣（超出長度的自動延長 dst）"""
    need = at + len(src)
    if need > len(dst): dst.extend([0.0] * (need - len(dst)))
    for i, x in enumerate(src): dst[at + i] += x * g
    return dst


def seq(parts):
    """[(秒, 片段), ...] 疊成一段"""
    out = []
    for t, s in parts: add(out, s, int(t * SR))
    return out


# ───────────────────────── 第 1～3 幕用的音效 ─────────────────────────
def dig(dur=1.0, vol=1.0, seed=1):
    """挖土沙沙：一顆顆很短的低通雜訊（土粒）"""
    rnd = random.Random(seed); out = [0.0] * int(dur * SR); t = 0.0
    while t < dur - 0.03:
        g = noise(rnd.uniform(0.012, 0.025), rnd.random())
        g = env(lowpass(g, rnd.uniform(1800, 3200)), 0.002, 0.006)
        add(out, g, int(t * SR), rnd.uniform(0.12, 0.26) * vol)
        t += rnd.uniform(0.03, 0.07)
    return out


def step(vol=1.0, seed=2):
    """輕腳步：很短的低音「嗒」＋一點點沙"""
    body = env(tone(0.035, 170, 95, 'tri'), 0.002, 0.012)
    sand = env(lowpass(noise(0.02, seed), 2000), 0.001, 0.005)
    return gain(add(body, sand, 0, 0.4), 0.10 * vol)


def hop(vol=1.0):
    """起跳「啵」：往上滑的短音"""
    return gain(env(lowpass(tone(0.10, 300, 980, 'sq'), 4000), 0.003, 0.05), 0.20 * vol)


def land(vol=1.0, seed=3):
    """落地「咚」：低音往下掉＋一小下雜訊"""
    body = env(tone(0.16, 160, 52, 'tri'), 0.002, 0.06)
    dust = env(lowpass(noise(0.05, seed), 1200), 0.001, 0.015)
    return gain(add(body, dust, 0, 0.45), 0.42 * vol)


def ding(vol=1.0):
    """開心冒愛心：叮鈴叮（三個上行音 E6 G6 C7）"""
    notes = [(0.00, 1319), (0.07, 1568), (0.14, 2093)]
    parts = [(t, env(tone(0.28, f, wave='tri'), 0.003, 0.08)) for t, f in notes]
    return gain(lowpass(seq(parts), 6000), 0.15 * vol)


def click(vol=1.0, seed=4):
    """游標按下「喀」"""
    tick = env(tone(0.012, 2200, 1600, 'tri'), 0.0005, 0.003)
    snap = env(highpass(noise(0.008, seed), 2500), 0.0005, 0.002)
    return gain(lowpass(add(tick, snap, 0, 0.5), 7000), 0.16 * vol)


def whoosh(dur=0.6, vol=1.0, seed=5):
    """視窗被拖動的輕咻聲：低通雜訊，中間大兩頭小"""
    s = lowpass(lowpass(noise(dur, seed), 900), 1400)
    return gain(shape(s, lambda u: math.sin(math.pi * u) ** 1.5), 0.30 * vol)


def minimize(dur=0.32, vol=1.0):
    """最小化「咻～」：往下滑的圓角方波"""
    s = lowpass(tone(dur, 1100, 240, 'sq'), 2600)
    return gain(shape(s, lambda u: min(1, u * 12) * (1 - u) ** 0.7), 0.13 * vol)


def ping(vol=1.0):
    """驚嚇「!」：短促的高音 ping"""
    a = env(tone(0.14, 1760, wave='tri'), 0.001, 0.035)
    b = env(tone(0.14, 2640, wave='sin'), 0.001, 0.02)
    return gain(lowpass(add(a, b, 0, 0.35), 6500), 0.16 * vol)


def fall(dur=0.35, vol=1.0):
    """掉落的下滑哨音"""
    s = tone(dur, 1500, 430, 'sin', vib=0.012, vibf=18)
    return gain(shape(s, lambda u: min(1, u * 15) * (1 - 0.4 * u)), 0.11 * vol)


def birds(dur=1.3, vol=1.0, seed=6):
    """頭暈小鳥啾啾：高音顫音小短句循環，音量慢慢收"""
    rnd = random.Random(seed); out = [0.0] * int(dur * SR); t = 0.0; k = 0
    while t < dur - 0.1:
        f = (2700, 3150)[k % 2] * rnd.uniform(0.98, 1.02)
        c = env(tone(0.085, f, f * 1.18, 'tri', vib=0.03, vibf=32), 0.004, 0.03)
        add(out, c, int(t * SR), (1 - 0.75 * t / dur))
        t += 0.11 if k % 2 == 0 else 0.25; k += 1
    return gain(lowpass(out, 5000), 0.11 * vol)


# ───────────────────────── 第 5～8 幕用的音效 ─────────────────────────
def typing(dur=1.5, vol=1.0, seed=7):
    """打字喀喀：小鍵盤一下下的輕點"""
    rnd = random.Random(seed); out = [0.0] * int(dur * SR); t = 0.0
    while t < dur - 0.03:
        c = env(tone(0.018, rnd.uniform(1100, 1500), None, 'sq'), 0.0005, 0.005)
        c = add(c, env(highpass(noise(0.006, rnd.random()), 2000), 0.0005, 0.002), 0, 0.4)
        add(out, lowpass(c, 5000), int(t * SR), rnd.uniform(0.6, 1.0))
        t += rnd.uniform(0.06, 0.13)
    return gain(out, 0.09 * vol)


def lens(vol=1.0):
    """放大鏡：亮晶晶的下行三連音"""
    parts = [(i * 0.05, env(tone(0.16, f, wave='tri', vib=0.01, vibf=25), 0.002, 0.05))
             for i, f in enumerate((2637, 2349, 1976))]
    return gain(lowpass(seq(parts), 6000), 0.12 * vol)


def spawn(vol=1.0):
    """子代理冒出來：「啵」一聲泡泡＋小叮"""
    pop = env(tone(0.06, 380, 1300, 'sin'), 0.001, 0.02)
    return gain(seq([(0, pop), (0.05, env(tone(0.15, 1760, wave='tri'), 0.002, 0.05))]), 0.16 * vol)


def wave_hi(vol=1.0):
    """揮手：「嗨～」兩個友善的音（A5 → D6 往上滑一點）"""
    a = env(tone(0.12, 880, wave='tri'), 0.004, 0.06)
    b = env(tone(0.22, 1175, 1245, 'tri', vib=0.01, vibf=7), 0.004, 0.10)
    return gain(lowpass(seq([(0, a), (0.11, b)]), 5000), 0.15 * vol)


def run(dur=1.0, vol=1.0):
    """跨螢幕小跑步：比走路快、比走路亮一點的腳步"""
    out = []; t = 0.0; k = 0
    while t < dur - 0.04:
        add(out, step(1.0, seed=10 + k), int(t * SR), 1.3 if k % 2 else 1.0)
        t += 1 / 11; k += 1
    return gain(out, vol)


def dig_down(dur=0.6, vol=1.0, seed=8):
    """挖下去：沙沙聲＋往下沉的低音"""
    s = dig(dur, 1.0, seed)
    sink = shape(tone(dur, 520, 130, 'tri'), lambda u: 0.5 * math.sin(math.pi * min(1, u * 1.2)))
    return gain(add(s, sink, 0, 0.25), vol)


def purr(dur=2.0, vol=1.0, seed=9, period=1.6, fade_out=0.0):
    """睡覺呼嚕：很低的雜訊，一呼一吸地起伏（period = 一呼一吸幾秒；fade_out = 最後幾秒慢慢收掉，配合畫面淡出）"""
    s = lowpass(lowpass(noise(dur, seed), 260), 320)
    hum = tone(dur, 55, wave='tri')
    s = [a + 0.25 * b for a, b in zip(s, hum)]
    fo = lambda u: min(1.0, (1 - u) * dur / fade_out) if fade_out else 1.0
    return gain(shape(s, lambda u: (0.5 - 0.5 * math.cos(TAU * u * dur / period)) * min(1, u * dur / 0.2) * fo(u)), 0.35 * vol)


# ───────────────────────── 第 4～8 幕補的 ─────────────────────────
def rub(dur=1.2, vol=1.0, hz=2.6, seed=11):
    """摸摸頭沙沙：很柔的高通雜訊，跟著游標左右來回一下一下起伏（一個來回兩下）"""
    s = lowpass(highpass(noise(dur, seed), 1400), 4200)
    return gain(shape(s, lambda u: abs(math.sin(math.pi * hz * u * dur)) ** 1.5 * min(1, u * dur / 0.12, (1 - u) * dur / 0.1)),
                0.07 * vol)


def poof(vol=1.0, seed=12):
    """小 Clawd 消失「啵」：短短的往上滑泡泡音＋一點煙的沙"""
    pop = env(tone(0.07, 520, 1700, 'sin'), 0.001, 0.025)
    puff = env(lowpass(noise(0.09, seed), 2600), 0.002, 0.04)
    return gain(add(pop, puff, int(0.01 * SR), 0.35), 0.17 * vol)


def restore(dur=0.3, vol=1.0):
    """視窗從工作列彈開：往上滑的圓角方波（最小化的反過來）"""
    s = lowpass(tone(dur, 260, 1000, 'sq'), 2600)
    return gain(shape(s, lambda u: min(1, u * 10) * (1 - u) ** 0.8), 0.11 * vol)


def game_on(vol=1.0):
    """全螢幕遊戲打開：一聲很輕的低音＋往上刷的琶音（8-bit 遊戲開場的感覺；配樂那邊是「叮咚叮～」的提示音）"""
    thump = gain(env(lowpass(tone(0.10, 110, 80, 'sq'), 900), 0.002, 0.04), 0.35)
    arp = seq([(0.03 + i * 0.035, env(lowpass(tone(0.05, f, wave='sq'), 3500), 0.002, 0.02))
               for i, f in enumerate((523, 659, 784, 1047))])
    return gain(add(thump, arp, 0, 0.55), 0.20 * vol)


def coin(vol=1.0):
    """越過螢幕的縫「叮～叮！」：經典遊戲吃金幣的兩音上行（B5 短、E6 長、很快衰減），明亮的方波"""
    a = env(tone(0.07, 988, wave='sq'), 0.001, None, 0.004)
    b = env(tone(0.35, 1319, wave='sq'), 0.001, 0.09, 0.02)
    return gain(lowpass(seq([(0, a), (0.07, b)]), 7000), 0.24 * vol)


SOUNDS = {f.__name__: f for f in (dig, step, hop, land, ding, click, whoosh, minimize, ping, fall, birds,
                                  typing, lens, spawn, wave_hi, run, dig_down, purr, rub, poof, restore, game_on, coin)}


# ───────────────────────── 混音、輸出 ─────────────────────────
def mix(events, dur, normalize=True):
    """events = [(秒, 音效名, 參數 dict), ...] → 長 dur 秒的取樣（normalize：超過 PEAK_DB 就整條等比例壓下來）"""
    n = int(round(dur * SR)); buf = [0.0] * n
    for t, name, kw in events:
        s = SOUNDS[name](**kw)
        at = int(round(t * SR))
        for i, x in enumerate(s):
            j = at + i
            if 0 <= j < n: buf[j] += x * MASTER
    peak = max((abs(x) for x in buf), default=0.0)
    lim = 10 ** (PEAK_DB / 20)
    if normalize and peak > lim: buf = [x * lim / peak for x in buf]
    return buf


def write_wav(path, samples):
    data = array.array('h', (max(-32767, min(32767, int(round(x * 32767)))) for x in samples))
    if sys.byteorder == 'big': data.byteswap()
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(data.tobytes())


def peak_db(samples):
    p = max((abs(x) for x in samples), default=0.0)
    return 20 * math.log10(p) if p > 0 else -float('inf')


if __name__ == '__main__':                     # 每個音效各存一個 wav 試聽
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'promo', 'sfx_test')
    os.makedirs(out, exist_ok=True)
    for name, fn in SOUNDS.items():
        s = mix([(0.05, name, {})], 0.1 + len(fn()) / SR, normalize=False)
        write_wav(os.path.join(out, name + '.wav'), s)
        print(f'{name:9s} {len(s) / SR:.2f} 秒')
    print('→', out)
