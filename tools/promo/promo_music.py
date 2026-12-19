"""宣傳短片的原創配樂（chiptune）：只用標準函式庫合成，波形和包絡沿用 promo_sfx.py。

風格：可愛、輕快、俏皮的小型像素遊戲主題曲。C 大調、基本速度 120 BPM（一拍 0.5 秒）。
- 旋律：圓角脈衝波（pulse，佔空比約 37%，邊緣用 tanh 磨圓，不刺耳）
- 低音：三角波；琶音：小聲的圓角方波；鈴聲：正弦＋三角（摸摸頭、搖籃曲）
- 鼓：大鼓 = 快速下滑的正弦；小鼓 = 雜訊＋一點三角；腳踏鈸 = 很短的高通雜訊

段落跟著 promo_video.py 的 SCENES 和各幕的 *_BEATS 表走（不寫死秒數）：每一幕開頭都是一個重拍，
幕裡用「這幕開始後第幾拍」排音符；重要事件（落地、批准、跳過縫、遊戲跳出來、淡出）的重音直接下在事件的時間。
改了影片的節奏，重跑一次音樂就會跟著移。

用法：
    python -X utf8 tools\\promo\\promo_music.py        → promo\\music.wav（只有音樂）、promo\\mix.wav（音樂＋音效）、
                                                promo\\music_env.png（音量包絡圖）；要先有 promo\\sfx.wav
平常由 promo_video.py 在出影格時一起呼叫（--no-music 可以不做）。
"""
import math, os, random, sys

import promo_sfx as fx

SR = fx.SR
TAU = fx.TAU
BPM = 120
BEAT = 60 / BPM                      # 一拍幾秒
MUSIC_BELOW_SFX_DB = 6.0             # 音樂比音效小聲幾 dB（兩邊「有聲音的地方」的平均響度比）
MIX_PEAK_DB = -3.5                   # 音樂＋音效混完的峰值上限（dBFS）
MIX_MAX_BOOST_DB = 4.0               # 混完太小聲時最多整體放大幾 dB
DIZZY_VIB, DIZZY_VIBF = 0.012, 2.2   # 第 3 幕頭暈的顫音：幅度（比例）、速度（Hz）。原本 0.028／2.6 聽起來像走音

NOTE_IX = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}


def N(name):
    """'C5'、'F#4'、'Eb3' → MIDI 音號"""
    k = NOTE_IX[name[0]]; rest = name[1:]
    while rest and rest[0] in '#b':
        k += 1 if rest[0] == '#' else -1; rest = rest[1:]
    return 12 * (int(rest) + 1) + k


def hz(n):
    return 440.0 * 2 ** ((n - 69) / 12)


CHORDS = {'C': ('C', 'E', 'G'), 'Am': ('A', 'C', 'E'), 'F': ('F', 'A', 'C'), 'G': ('G', 'B', 'D'),
          'Dm': ('D', 'F', 'A'), 'Em': ('E', 'G', 'B'), 'G7': ('G', 'B', 'F')}


def chord_notes(name, octave):
    """和弦的組成音（由低到高排在 octave 附近）"""
    out, prev = [], -1
    for nm in CHORDS[name]:
        n = N(nm + str(octave))
        while n <= prev: n += 12
        out.append(n); prev = n
    return out


# ───────────────────────── 音色 ─────────────────────────
def pulse(ph, c=0.38, k=4.0):
    """圓角脈衝波：sin 超過 c 的那一段是「高」→ 佔空比小於 50%（更像紅白機），tanh 把邊緣磨圓。直流由最後的高通濾掉"""
    return math.tanh(k * (math.sin(ph) - c))


WAVES = dict(fx.WAVES, pulse=pulse)


def osc(dur, f0, f1=None, wave='tri', vib=0.0, vibf=5.5, vib_delay=0.12, glide=1.0):
    """f0 → f1 的音（glide = 滑音佔整個音的比例，之後停在 f1）；vib 從 vib_delay 秒後慢慢加進來"""
    f1 = f0 if f1 is None else f1
    n = max(1, int(dur * SR)); out = [0.0] * n; ph = 0.0; fn = WAVES[wave]
    gl = max(1, int(n * glide)); r = f1 / f0
    for i in range(n):
        f = f0 * r ** min(1.0, i / gl)
        if vib:
            t = i / SR
            f *= 1 + vib * min(1.0, max(0.0, (t - vib_delay) / 0.15)) * math.sin(TAU * vibf * t)
        ph += TAU * f / SR
        out[i] = fn(ph)
    return out


def lead(dur, n, vol=1.0, to=None, vib=0.006, glide=1.0, vibf=5.5):
    """主旋律：圓角脈衝波、尾巴帶一點顫音"""
    s = osc(dur, hz(n), hz(to) if to is not None else None, 'pulse', vib, vibf, 0.14, glide)
    s = fx.env(fx.lowpass(s, 3600), 0.004, max(0.12, dur * 0.9), 0.02)
    return fx.gain(s, 0.15 * vol)


def bass(dur, n, vol=1.0, to=None):
    s = osc(dur, hz(n), hz(to) if to is not None else None, 'tri')
    return fx.gain(fx.env(s, 0.003, max(0.08, dur * 0.8), 0.015), 0.30 * vol)


def arp(dur, n, vol=1.0):
    s = fx.lowpass(osc(dur, hz(n), wave='sq'), 3000)
    return fx.gain(fx.env(s, 0.002, 0.05, 0.01), 0.055 * vol)


def bell(dur, n, vol=1.0):
    """音樂盒的鈴：正弦＋高八度的三角，敲一下慢慢消失"""
    a = osc(dur, hz(n), wave='sin'); b = osc(dur, hz(n + 12), wave='tri')
    s = [x + 0.25 * y for x, y in zip(a, b)]
    return fx.gain(fx.env(s, 0.002, min(0.45, dur * 0.6), 0.03), 0.13 * vol)


def pad(dur, n, vol=1.0, vib=0.0, vibf=3.0):
    """軟軟的長音（三角波，慢起音），頭暈時加大顫音＝和聲搖晃"""
    s = osc(dur, hz(n), wave='tri', vib=vib, vibf=vibf, vib_delay=0.0)
    return fx.gain(fx.shape(s, lambda u: min(1, u * dur / 0.06) * min(1, (1 - u) * dur / 0.12)), 0.07 * vol)


def kick(vol=1.0):
    s = osc(0.16, 150, 42, 'sin')
    return fx.gain(fx.env(s, 0.001, 0.06, 0.01), 0.42 * vol)


def snare(vol=1.0, seed=31):
    nz = fx.env(fx.lowpass(fx.highpass(fx.noise(0.12, seed), 900), 5500), 0.001, 0.04, 0.01)
    body = fx.env(osc(0.08, 210, 160, 'tri'), 0.001, 0.03, 0.01)
    return fx.gain(fx.add(nz, body, 0, 0.5), 0.16 * vol)


def hat(vol=1.0, seed=32):
    return fx.gain(fx.env(fx.highpass(fx.noise(0.03, seed), 6000), 0.0005, 0.008, 0.004), 0.05 * vol)


def crash(dur=0.9, vol=1.0, seed=33):
    return fx.gain(fx.env(fx.lowpass(fx.highpass(fx.noise(dur, seed), 3000), 9000), 0.001, dur * 0.35, 0.05), 0.07 * vol)


# ───────────────────────── 樂譜（每幕一個函式）─────────────────────────
class Score:
    """收集 (秒, 片段, 音量)；最後一次疊起來"""
    def __init__(self, total):
        self.total = total; self.parts = []

    def put(self, t, sig, g=1.0):
        if t < self.total: self.parts.append((t, sig, g))

    def render(self):
        n = int(round(self.total * SR)); buf = [0.0] * n
        for t, sig, g in self.parts:
            at = int(round(t * SR))
            m = min(len(sig), n - at)
            for i in range(max(0, -at), m): buf[at + i] += sig[i] * g
        return buf


class Sec:
    """一幕的小樂譜：b(拍) → 秒；音符超過這一幕（或 cut 秒）就截掉"""
    def __init__(self, sc, t0, dur, beat=BEAT, cut=None):
        self.sc, self.t0, self.dur, self.beat = sc, t0, dur, beat
        self.end = t0 + (dur if cut is None else cut)

    def t(self, b): return self.t0 + b * self.beat

    def nbeats(self): return int((self.end - self.t0) / self.beat + 1e-6)

    def _put(self, at, fn, dur, *a, **kw):
        if at >= self.end - 1e-6: return
        dur = min(dur, self.end - at + 0.02)
        self.sc.put(at, fn(dur, *a, **kw))

    def note(self, b, d, fn, n, **kw):           # b、d 用拍數
        self._put(self.t(b), fn, d * self.beat, n, **kw)

    def note_at(self, sec, d, fn, n, **kw):      # 直接下在事件的秒數（幕內）
        self._put(self.t0 + sec, fn, d * self.beat, n, **kw)

    def hit(self, b, fn, **kw):
        if self.t(b) < self.end - 1e-6: self.sc.put(self.t(b), fn(**kw))

    def hit_at(self, sec, fn, **kw):
        if self.t0 + sec < self.end - 1e-6: self.sc.put(self.t0 + sec, fn(**kw))

    def b_of(self, sec):                         # 幕內秒數 → 拍
        return sec / self.beat


def q(b, step=0.5):
    """拍數對齊到 step（預設八分音符）"""
    return round(b / step) * step


def oompah(s, b0, b1, chord, vol=1.0, octave=2):
    """蹦蹦跳跳的低音：正拍根音、反拍五度（八分音符）"""
    root = chord_notes(chord, octave)[0]; fifth = chord_notes(chord, octave)[2]
    b = b0
    while b < b1 - 1e-6:
        s.note(b, 0.4, bass, root if (b - b0) % 1 < 0.25 else fifth + (0 if fifth - root < 12 else -12), vol=vol)
        b += 0.5


def drums(s, b0, b1, kick_every=1.0, snare_on=(1, 3), hats=0.5, vol=1.0):
    b = b0
    while b < b1 - 1e-6:
        k = round((b - b0) / 0.25)
        if k % round(kick_every * 4) == 0: s.hit(b, kick, vol=0.9 * vol)
        if k % 4 == 0 and int(round(b - b0)) % 4 in snare_on: s.hit(b, snare, vol=vol)
        if hats and k % round(hats * 4) == 0: s.hit(b, hat, vol=(1.0 if k % 2 else 0.6) * vol)
        b += 0.25


def arpeggio(s, b0, b1, chord, octave=5, step=0.25, vol=1.0, pattern=(0, 1, 2, 1)):
    ns = chord_notes(chord, octave); ns = ns + [ns[0] + 12]
    b, k = b0, 0
    while b < b1 - 1e-6:
        s.note(b, step * 0.9, arp, ns[pattern[k % len(pattern)]], vol=vol)
        b += step; k += 1


def melody(s, notes, b_off=0.0, fn=None, **kw):
    for b, d, nm in notes:
        if nm: s.note(b + b_off, d, fn or lead, N(nm), **kw)


# 1. 登場：土堆冒出來時起音，Clawd 爬出來、左看右看 → 俏皮的小前奏
def sec1(sc, t0, dur, V, hits):
    s = Sec(sc, t0, dur)
    B = {n: V.beat_at(V.S1_BEATS, n) for n, _ in V.S1_BEATS}
    s.note_at(B['mound'], 1.0, bass, N('C3'))                           # 土堆冒出來：「咚」低音起音
    s.note_at(B['mound'], 0.3, arp, N('G4'), vol=1.2); hits.append(('前奏起音（土堆）', t0 + B['mound']))
    b = q(s.b_of(B['mound'])) + 0.5
    for i, nm in enumerate(('C5', 'D5', 'E5', 'G5')):                    # 往上爬的四個音（爬出來）
        s.note(b + i * 0.5, 0.35, arp, N(nm), vol=1.3)
    s.note_at(B['look_l'], 0.4, lead, N('E5'), vol=0.7)                 # 左看（叮）
    s.note_at(B['look_r'], 0.4, lead, N('G5'), vol=0.7)                 # 右看（咚）
    s.note_at(B['front'], 0.3, lead, N('B4'), vol=0.6)                  # 轉回來：導音，下一拍主旋律進來
    s.hit(q(s.b_of(B['burrow'])), hat, vol=0.6)


# 2. 散步、跳上視窗：主旋律進來，蹦蹦跳跳
THEME_A = [(0, .5, 'E5'), (.5, .5, 'G5'), (1, .25, 'A5'), (1.25, .25, 'G5'), (1.5, .5, 'E5'),
           (2, .5, 'C5'), (2.5, .5, 'E5')]


def sec2(sc, t0, dur, V, hits):
    s = Sec(sc, t0, dur)
    B = {n: V.beat_at(V.S2_BEATS, n) for n, _ in V.S2_BEATS}
    bj, bl, bh = s.b_of(B['jump']), s.b_of(B['bounce']), s.b_of(B['happy'])
    s.hit(0, kick); s.hit(0, crash, vol=0.6); hits.append(('主旋律進來（第 2 幕開頭）', t0))
    oompah(s, 0, 2, 'C'); oompah(s, 2, q(bj, 1.0), 'Am')
    drums(s, 0, q(bj, 0.5), snare_on=(1, 3))
    melody(s, THEME_A)
    sq = q(s.b_of(B['squat']), 0.25)
    s.note(sq, bj - sq, lead, N('D5'), vol=0.9)                          # 蹲下：停在 D（懸著）
    s.note(bj, bl - bj, lead, N('D5'), to=N('G5'), glide=0.8)          # 跳起來：滑上去
    s.note(bj, bl - bj, bass, N('G2'), to=N('G3'))
    s.hit_at(B['bounce'], kick); s.hit_at(B['bounce'], crash, vol=0.5); hits.append(('落在視窗上（重拍）', t0 + B['bounce']))
    s.note_at(B['bounce'], 0.5, lead, N('C6'))
    s.note_at(B['bounce'], 1.0, bass, N('C3'))
    b = q(bl + 0.5, 0.5)
    oompah(s, b, s.nbeats() + 1, 'C')
    drums(s, b, s.nbeats() + 1, snare_on=(1, 3), vol=0.8)
    s.note(b, 0.25, lead, N('G5')); s.note(b + 0.25, 0.25, lead, N('A5'))
    s.note(q(bh, 0.5), s.nbeats() - q(bh, 0.5), lead, N('C6'), vib=0.012)   # 開心冒愛心：長音＋顫音
    arpeggio(s, q(bh, 0.5), s.nbeats(), 'C', 6, vol=0.7)


# 3. 被拖走、掉下來、頭暈
def sec3(sc, t0, dur, V, hits):
    s = Sec(sc, t0, dur)
    B = {n: V.beat_at(V.S3_BEATS, n) for n, _ in V.S3_BEATS}
    bp, bd, br = s.b_of(B['press']), s.b_of(B['drag']), s.b_of(B['release'])
    bc, bf, bpop, bz = s.b_of(B['click']), s.b_of(B['fall']), s.b_of(B['pop']), s.b_of(B['dizzy'])
    oompah(s, 0, q(bp), 'C', vol=0.9); drums(s, 0, q(bp), vol=0.8)
    melody(s, [(0, .5, 'G5'), (.5, .25, 'E5'), (.75, .25, 'G5')])
    s.note(q(bp, 0.25), 0.3, lead, N('Bb5'), vol=0.8)                   # 被抓住：「欸？」一個意外的音
    b, k = q(bd, 0.5), 0
    while b < br:                                                       # 被拖著走：低音半音一格格往上爬
        s.note(b, 0.4, bass, N('C3') + k); s.hit(b, hat, vol=0.8)
        b += 0.5; k += 1
    s.note(q(bc, 0.25), 0.25, lead, N('G5'), vol=0.7)                   # 按最小化
    s.note(q(bc, 0.25) + 0.25, 0.25, lead, N('D6'), vol=0.6)
    s.note(bf, bpop - bf, lead, N('C6'), to=N('C4'))                    # 掉下來：旋律跟著往下滑
    s.hit_at(B['pop'], kick, vol=1.1); s.note_at(B['pop'], 0.8, bass, N('C2'))
    hits.append(('摔到地上（重拍）', t0 + B['pop']))
    # 頭暈：和聲輕輕搖晃（小顫音、慢一點＝暈暈的可愛，不是走音），一直延續到第 4 幕頭暈結束
    z_end = (V.T4 - t0) + V.DIZZY_LEFT
    s2 = Sec(sc, t0, z_end)
    zb = q(bz, 0.5)
    for nm in ('C4', 'E4', 'G4'):
        s2.note(zb, (z_end / BEAT) - zb, pad, N(nm), vib=DIZZY_VIB, vibf=DIZZY_VIBF, vol=1.2)
    woozy = [(0, 'E5'), (1, 'Eb5'), (2, 'D5'), (3, 'Db5'), (4, 'C5')]   # 暈暈地一路往下走（半音，放輕）
    for i, (db, nm) in enumerate(woozy):
        s2.note(zb + db, 0.9, lead, N(nm), vib=DIZZY_VIB, vibf=DIZZY_VIBF, vol=0.4)
    s2.note(zb, (z_end / BEAT) - zb, bass, N('C2'), vol=0.6)


# 4. 摸摸頭：甜甜的一小句（音樂盒、高八度琶音）
def sec4(sc, t0, dur, V, hits):
    s = Sec(sc, t0, dur)
    pet0 = V.beat_at(V.S4_BEATS, 'rub') + V.PET_DELAY
    bz = s.b_of(V.DIZZY_LEFT); bp = s.b_of(pet0)
    s.note(bz, 4.5 - bz, pad, N('F4'), vol=1.0); s.note(bz, 4.5 - bz, pad, N('A4'), vol=0.9)   # 醒過來：回到乾淨的和聲
    s.note(bz, 2.0, bass, N('F2'), vol=0.7)
    for i, nm in enumerate(('F5', 'A5', 'C6', 'E6')):                    # 開始開心：往上的琶音
        s.note(bp + i * 0.25, 0.8, bell, N(nm))
    hits.append(('摸摸頭開心（琶音）', t0 + pet0))
    melody(s, [(3.0, .5, 'D6'), (3.5, .5, 'C6'), (4.0, .5, 'A5'), (4.5, .5, 'B5')], fn=bell)
    s.note(3.0, 2.0, bass, N('G2'), vol=0.7)
    s.note(3.0, 2.0, pad, N('B4'), vol=0.8); s.note(3.0, 2.0, pad, N('D5'), vol=0.7)


# 5. Claude Code：忙碌的十六分音符律動，批准時開心上行
def sec5(sc, t0, dur, V, hits):
    s = Sec(sc, t0, dur)
    B = {n: s.b_of(V.beat_at(V.S5_BEATS, n)) for n, _ in V.S5_BEATS}
    segs = [(0, q(B['search']), ('C', 'Am')), (q(B['search']), q(B['tower']), ('F', 'G')),
            (q(B['tower']), q(B['ask']), ('Am', 'F'))]
    for b0, b1, (c1, c2) in segs:                                       # 打字／找／疊塔：每段兩個和弦
        mid = q((b0 + b1) / 2, 1.0)
        for c, x0, x1 in ((c1, b0, mid), (c2, mid, b1)):
            b = x0; k = 0
            while b < x1 - 1e-6:                                        # 十六分音符的低音八度跳
                r = chord_notes(c, 2)[0]
                s.note(b, 0.2, bass, r + (12 if k % 2 else 0), vol=0.75); b += 0.25; k += 1
            arpeggio(s, x0, x1, c, 5, vol=0.9, pattern=(0, 1, 2, 3, 2, 1))
        drums(s, b0, b1, snare_on=(1, 3), hats=0.25, vol=0.85)
    hits.append(('打字開始（十六分音符）', t0 + q(B['type'], 0.25) * BEAT))
    # 打字時旋律打一個「電報」小動機，找東西時左右掃
    melody(s, [(q(B['type']) + 0.5, .25, 'E5'), (q(B['type']) + 0.75, .25, 'E5'), (q(B['type']) + 1.0, .5, 'G5')], vol=0.7)
    melody(s, [(q(B['search']), .5, 'A5'), (q(B['search']) + .5, .5, 'F5'), (q(B['search']) + 1.0, .5, 'A5'),
               (q(B['search']) + 1.5, .5, 'C6')], vol=0.6)
    for i, b in enumerate((q(B['tower'], 0.25), q(B['tower'] + V.SUBS[1]['drop'] / BEAT, 0.25))):   # 小 Clawd 掉下來：兩個「嘟」
        s.note(b, 0.4, lead, N(('E6', 'G6')[i]), to=N(('E5', 'G5')[i]), vol=0.5, glide=0.6)
    # 等批准：只剩腳踏鈸和懸著的 G7，旋律問「？」
    ba, bd = q(B['ask']), B['done']
    b = ba
    while b < bd - 1e-6:
        s.note(b, 0.4, bass, N('G2'), vol=0.7); s.hit(b + 0.25, hat); b += 0.5
    arpeggio(s, ba, bd, 'G7', 5, step=0.5, vol=0.8, pattern=(0, 2))
    s.note(ba, 0.5, lead, N('G5'), vol=0.8); s.note(ba + 0.5, 0.75, lead, N('A5'), vol=0.8, vib=0.01)
    # 批准點下去：開心的小上行（十六分音符）落在 C
    s.hit(bd, kick); s.hit(bd, crash, vol=0.6); hits.append(('按下批准（開心上行）', t0 + bd * BEAT))
    for i, nm in enumerate(('G4', 'C5', 'E5', 'G5')):
        s.note(bd + i * 0.25, 0.25, lead, N(nm))
    melody(s, [(bd + 1, .75, 'C6'), (bd + 1.75, .25, 'B5'), (bd + 2, .5, 'A5'), (bd + 2.5, .5, 'G5'),
               (bd + 3, .5, 'E5'), (bd + 3.5, .5, 'G5')])
    for c, x0 in (('C', bd), ('F', bd + 2)):
        oompah(s, x0, x0 + 2, c)
        arpeggio(s, x0, x0 + 2, c, 5, vol=0.6)
    drums(s, bd, s.nbeats(), snare_on=(1, 3), hats=0.5)


# 6. 跨螢幕：冒險感、往上推，跳過縫那一下重拍
def sec6(sc, t0, dur, V, hits):
    B = {n: V.beat_at(V.S6_BEATS, n) for n, _ in V.S6_BEATS}
    nb = int(dur / BEAT)                                                 # 不滿一拍的尾巴留白：遊戲跳出來前的「停頓」
    s = Sec(sc, t0, dur, cut=nb * BEAT)
    bs, bj, bl = s.b_of(B['squat']), s.b_of(B['jump']), s.b_of(B['bounce'])
    s.hit(0, kick); hits.append(('第 6 幕開頭', t0))
    chords = ['F', 'G', 'Am']
    for i, c in enumerate(chords):                                       # 每兩拍往上推一級
        x0 = i * 2
        if x0 >= q(bj, 1.0): break
        b = x0
        while b < min(x0 + 2, q(bs, 0.5)) - 1e-6:                        # 疾走的低音（八分，四個一組）
            r = chord_notes(c, 2)[0]
            s.note(b, 0.22, bass, r, vol=0.8); s.note(b + 0.25, 0.22, bass, r + 12, vol=0.6); b += 0.5
        drums(s, x0, min(x0 + 2, q(bs, 0.5)), snare_on=(1, 3), hats=0.5)
        base = N(('C5', 'D5', 'E5')[i])
        for db, d, iv in ((0, .5, 0), (.5, .5, 2), (1, 1, 4)):           # 同一個小動機一次比一次高
            s.note(x0 + db, d, lead, base + iv)
    b = q(bs, 0.25)
    while b < bj - 1e-6:                                                 # 蹲下準備：小鼓連打，越來越緊
        s.hit(b, snare, vol=0.5 + 0.5 * (b - bs) / max(0.1, bj - bs)); b += 0.25
    s.note(q(bs, 0.25), bj - q(bs, 0.25), lead, N('G5'), vib=0.02)
    s.note(q(bs, 0.25), bj - q(bs, 0.25), bass, N('G2'))
    # 跳過縫：音樂讓開，讓音效的「金幣」（promo_sfx.coin，下在越過縫的中點）當主角；低音輕輕往上帶
    s.note_at(B['jump'], bl - bj, bass, N('C2'), to=N('C3'), vol=0.5)
    hits.append(('越過螢幕的縫：金幣音效', t0 + B['jump'] + V.coin_dt()))
    s.hit_at(B['bounce'], kick); hits.append(('落在第二個螢幕', t0 + B['bounce']))
    s.note_at(B['bounce'], 1.0, bass, N('C3'))
    b = q(bl, 0.5) + 0.5
    melody(s, [(b, .5, 'G5'), (b + .5, .5, 'E6'), (b + 1.0, 1.0, 'D6')], vol=0.85)    # 新螢幕：張望
    arpeggio(s, b, nb, 'G', 5, vol=0.6)
    s.note(b, nb - b, bass, N('G2'), vol=0.6)


# 7. 全螢幕遊戲：「叮咚叮～」提示音（明亮的上行琶音）→ 俏皮的小緊張 → 挖下去（往下滑）→ 屏息
def sec7(sc, t0, dur, V, hits):
    s = Sec(sc, t0, dur, cut=dur - 0.15)
    B = {n: V.beat_at(V.S7_BEATS, n) for n, _ in V.S7_BEATS}
    g0 = B['startle'] - 0.05
    for i, nm in enumerate(('G5', 'C6', 'E6', 'G6')):                   # 提示音：像系統通知／遊戲開始的「叮咚叮～」
        s.note_at(g0 + i * 0.06, 0.9 if i == 3 else 0.5, bell, N(nm), vol=1.3)
        s.note_at(g0 + i * 0.06, 0.12, lead, N(nm), vol=0.35)            # 一點點方波，讓頭更亮
    s.note_at(g0, 1.0, bass, N('C3'), vol=0.6)
    hits.append(('全螢幕遊戲跳出來（提示音）', t0 + g0))
    b = q(s.b_of(g0) + 1.0, 0.5); k = 0
    bdn = s.b_of(B['down'])
    while b < s.nbeats() + 1:                                            # 小緊張（俏皮版）：大調的低音一跳一跳、音量放輕
        s.note(b, 0.3, bass, (N('C3'), N('G2'), N('A2'), N('G2'))[k % 4], vol=0.5 * (1 - 0.5 * (b > bdn + 1.2)))
        if b < bdn: s.hit(b + 0.25, hat, vol=0.5)
        b += 0.5; k += 1
    b = q(s.b_of(g0) + 1.0, 0.25)
    while b < bdn - 1e-6:                                                # 踮腳尖的高音：E5／G5 輪流
        s.note(b, 0.2, arp, N('G5') if round(b * 4) % 2 else N('E5'), vol=0.55); b += 0.25
    s.note_at(B['down'], s.b_of(V.m.BURROW_DOWN), lead, N('G4'), to=N('C3'), vol=0.8)   # 挖下去：往下滑
    hits.append(('挖下去（滑音）', t0 + B['down']))


# 8. 收尾：搖籃曲（音樂盒，放慢），最後的和弦落在淡出開始那一刻、自然消失
def sec8(sc, t0, dur, V, hits):
    fade0 = dur - V.FADE_T
    s = Sec(sc, t0, dur, beat=fade0 / 4)                                 # 四拍走到淡出：速度放慢成約 96 BPM
    for b, nm in ((0.5, 'G5'), (1.0, 'E5'), (1.5, 'F5'), (2.0, 'D5'), (2.5, 'E5'), (3.0, 'C5'), (3.5, 'D5')):
        s.note(b, 1.2, bell, N(nm), vol=0.9)
    for b, nm in ((0, 'C3'), (1, 'F2'), (2, 'C3'), (3, 'G2')):
        s.note(b, 1.0, bass, N(nm), vol=0.45)
        for n_ in chord_notes({'C3': 'C', 'F2': 'F', 'G2': 'G'}[nm], 4)[:2]: s.note(b, 1.0, pad, n_, vol=0.6)
    tail = dur - fade0 + 0.05
    for n_ in (N('C4'), N('E4'), N('G4'), N('C5')):                     # 最後的 C 和弦：落在淡出開始，跟著畫面一起消失
        s.sc.put(t0 + fade0, fx.gain(fx.shape(osc(tail, hz(n_), wave='sin'), lambda u: (1 - u) ** 1.6), 0.09))
        s.sc.put(t0 + fade0, fx.gain(fx.shape(osc(tail, hz(n_ + 12), wave='tri'), lambda u: math.exp(-u * 5)), 0.02))
    s.sc.put(t0 + fade0, fx.gain(fx.shape(osc(tail, hz(N('C3')), wave='tri'), lambda u: (1 - u) ** 1.6), 0.18))
    hits.append(('最後的和弦（淡出開始）', t0 + fade0))


SECTIONS = [sec1, sec2, sec3, sec4, sec5, sec6, sec7, sec8]


# ───────────────────────── 組起來、混音 ─────────────────────────
def compose_music(V, t0=0.0, t1=None):
    """依 V（promo_video 模組）的 SCENES 寫出整首，再切出 t0～t1 秒。回傳 (取樣, 重音清單 [(說明, 秒)])"""
    total = V.SCENES[-1][1] + V.SCENES[-1][2]
    t1 = total if t1 is None else t1
    sc = Score(total); hits = []
    for (name, start, dur, _, _), fn in zip(V.SCENES, SECTIONS):
        fn(sc, start, dur, V, hits)
    buf = sc.render()
    buf = fx.highpass(buf, 25)                                           # 脈衝波的直流、太低的嗡嗡
    nf = int(V.FADE_T * SR)                                              # 保險：最後淡出那段整條乘上去，結尾一定是靜音
    for i in range(nf):
        buf[-nf + i] *= (1 - i / nf) ** 1.2
    s0, s1 = int(round(t0 * SR)), int(round(t1 * SR))
    return buf[s0:s1], [(h, t - t0) for h, t in hits if t0 <= t < t1]


def loudness_db(sig, win=0.1, floor=-50.0):
    """「有聲音的地方」的平均響度：每 win 秒算一次 RMS，只取高於 floor dB 的窗，平均功率換回 dB"""
    n = int(win * SR); acc = []
    for i in range(0, len(sig) - n, n):
        p = sum(x * x for x in sig[i:i + n]) / n
        if p > 0 and 10 * math.log10(p) > floor: acc.append(p)
    return 10 * math.log10(sum(acc) / len(acc)) if acc else floor


def mix_with_sfx(music, sfx):
    """音樂調到比音效小 MUSIC_BELOW_SFX_DB，兩條加起來；峰值超過 MIX_PEAK_DB 就整體壓下來，太小聲最多放大 MIX_MAX_BOOST_DB。
    回傳 (混好的, 調好音量的音樂, 資訊 dict)"""
    n = max(len(music), len(sfx))
    music = music + [0.0] * (n - len(music)); sfx = sfx + [0.0] * (n - len(sfx))
    ls, lm = loudness_db(sfx), loudness_db(music)
    g = 10 ** ((ls - MUSIC_BELOW_SFX_DB - lm) / 20)
    mixed = [a + b * g for a, b in zip(sfx, music)]
    peak = max(abs(x) for x in mixed)
    k = min(10 ** (MIX_MAX_BOOST_DB / 20), 10 ** (MIX_PEAK_DB / 20) / peak)
    mixed = [x * k for x in mixed]
    music_out = [x * g * k for x in music]
    info = {'sfx_loud': ls + 20 * math.log10(k), 'music_loud': lm + 20 * math.log10(g * k),
            'mix_peak': fx.peak_db(mixed), 'music_peak': fx.peak_db(music_out), 'gain_all_db': 20 * math.log10(k)}
    return mixed, music_out, info


def envelope_png(path, music, sfx, V, hits, t0=0.0, win=0.05):
    """整首的音量包絡圖：橘 = 音樂、藍 = 音效（dBFS，每 50 ms 一點的 RMS），直線 = 各幕邊界，下方小三角 = 重音"""
    from PIL import Image, ImageDraw
    total = len(music) / SR
    Wd, Ht, L, R, T, Bm = 1800, 520, 60, 20, 30, 50
    img = Image.new('RGB', (Wd, Ht), (250, 246, 238)); d = ImageDraw.Draw(img)
    X = lambda t: L + (Wd - L - R) * t / total
    Y = lambda db: T + (Ht - T - Bm) * (min(0, max(-60, db)) / -60)
    for db in range(0, -61, -10):
        d.line([(L, Y(db)), (Wd - R, Y(db))], fill=(225, 215, 200)); d.text((8, Y(db) - 6), f'{db} dB', fill=(120, 100, 90))
    for k, (name, start, dur, _, _) in enumerate(V.SCENES):
        start -= t0
        if not 0 <= start < total: continue
        d.line([(X(start), T), (X(start), Ht - Bm)], fill=(150, 120, 100), width=2)
        d.text((X(start) + 4, T - 18), f'{k + 1}', fill=(90, 60, 50))
    for s_ in range(math.ceil(t0), int(t0 + total) + 1):
        d.text((X(s_ - t0) - 4, Ht - Bm + 6), f'{s_}', fill=(120, 100, 90))
    for sig, col in ((sfx, (90, 150, 220)), (music, (230, 120, 50))):
        n = int(win * SR); pts = []
        for i in range(0, len(sig) - n, n):
            p = sum(x * x for x in sig[i:i + n]) / n
            pts.append((X(i / SR), Y(10 * math.log10(p) if p > 1e-12 else -60)))
        d.line(pts, fill=col, width=2)
    for h, t in hits:
        x = X(t); d.polygon([(x, Ht - Bm - 2), (x - 5, Ht - Bm + 4), (x + 5, Ht - Bm + 4)], fill=(200, 60, 80))
    d.text((L, Ht - 18), 'orange = music   blue = sfx   lines = scene starts   red marks = accents (sec)', fill=(90, 60, 50))
    img.save(path)


def main():
    """單獨重做配樂：用現有的 promo\\sfx.wav（沒有就先跑一次 promo_video.py）"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import promo_video as V
    pdir = os.path.join(V.REPO, 'promo')
    wav = os.path.join(pdir, 'sfx.wav')
    if not os.path.exists(wav): sys.exit('找不到 promo\\sfx.wav：先跑一次 python -X utf8 tools\\promo\\promo_video.py --no-music')
    V.make_music(0.0, V.SCENES[-1][1] + V.SCENES[-1][2], wav, pdir)


def read_wav(path):
    import array, wave
    with wave.open(path, 'rb') as w:
        assert w.getsampwidth() == 2 and w.getframerate() == SR
        ch = w.getnchannels(); data = array.array('h', w.readframes(w.getnframes()))
    if sys.byteorder == 'big': data.byteswap()
    return [data[i] / 32767 for i in range(0, len(data), ch)]


if __name__ == '__main__':
    main()
