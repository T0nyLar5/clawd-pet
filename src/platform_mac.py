# -*- coding: utf-8 -*-
"""平台層（macOS）：和 platform_win.py 一樣的函式名稱，主程式、小屋、選單只透過 pet_platform 呼叫。

一樣只用內建的 tkinter + ctypes，不需要 pyobjc：
- CoreGraphics（游標、滑鼠鍵、按鍵、閒置時間、所有視窗的位置）。
- Objective-C runtime（NSScreen 的工作區、NSWindow 的點擊穿透／層級／陰影、隱藏 Dock 圖示）。
座標全部換成和 Windows、Tk 一樣的「主螢幕左上角為原點、y 往下」。
需要的系統權限：無（視窗位置不用「螢幕錄製」權限，只有視窗標題才要，我們不讀標題）。
需要 Tk 8.6 以上（系統內建的 /usr/bin/python3 是 Tk 8.5，透明視窗不能用；見 docs/16）。
"""
import ctypes, ctypes.util, fcntl, os, platform, re, struct, threading, time, zlib
from ctypes import c_void_p, c_char_p, c_double, c_bool, c_int32, c_uint32, c_int64, c_long, c_ulong

IS_MAC, IS_WIN = True, False
UI_FONT = 'PingFang TC'                 # 提示泡泡、原生選單的字型（Windows 是 Microsoft JhengHei UI）
UI_FONTS = {'zh-CN': 'PingFang SC', 'en': 'Helvetica Neue'}   # 其他語言改用的系統字型（沒列的語言用 UI_FONT）
MENU_BUTTONS = ('2', '3')               # 右鍵：Tk 8.6 的 Aqua 是 Button-2，Tk 8.7／9 起改成 Button-3，兩個都綁
HAS_GLOBAL_HOTKEY = True                # Carbon 的 RegisterEventHotKey：不用任何權限（見 HotkeyThread）
ALT_NAME = 'Option'                     # 提示泡泡裡的按鍵名稱（Mac 的 Alt 叫 Option）
NATIVE_SPRITE = True                    # 本體和塔畫在原生視窗（Sprite），不用 Tk 的透明視窗（見 Sprite 的說明）
MY_PID = os.getpid()

_cg = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
_cf = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
ctypes.cdll.LoadLibrary('/System/Library/Frameworks/AppKit.framework/AppKit')   # NSScreen／NSApp（Tk 也會載入，這裡保險）
_objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library('objc') or '/usr/lib/libobjc.A.dylib')
_qc = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/QuartzCore.framework/QuartzCore')


class CGPoint(ctypes.Structure): _fields_ = [('x', c_double), ('y', c_double)]
class CGSize(ctypes.Structure): _fields_ = [('w', c_double), ('h', c_double)]
class CGRect(ctypes.Structure): _fields_ = [('o', CGPoint), ('s', CGSize)]
class NSEdgeInsets(ctypes.Structure): _fields_ = [('top', c_double), ('left', c_double), ('bottom', c_double), ('right', c_double)]

# ───────────────────────── Objective-C runtime 小工具 ─────────────────────────
_objc.objc_getClass.restype = c_void_p; _objc.objc_getClass.argtypes = [c_char_p]
_objc.sel_registerName.restype = c_void_p; _objc.sel_registerName.argtypes = [c_char_p]
_MSG = ctypes.cast(_objc.objc_msgSend, c_void_p).value
# x86_64 上回傳大結構（NSRect、NSEdgeInsets）要用 objc_msgSend_stret；arm64 沒有這個函式，一律用 objc_msgSend
_MSG_STRET = ctypes.cast(_objc.objc_msgSend_stret, c_void_p).value if platform.machine() == 'x86_64' else _MSG
_fns, _sels = {}, {}

def _sel(name):
    s = _sels.get(name)
    if s is None: s = _sels[name] = _objc.sel_registerName(name.encode())
    return s

def msg(obj, sel, *args, restype=c_void_p, argtypes=()):
    """[obj sel:args…]；argtypes 一定要給對，ctypes 才會照 ABI 傳參數"""
    if not obj: return None
    key = (restype, tuple(argtypes))
    f = _fns.get(key)
    if f is None:
        addr = _MSG_STRET if restype in (CGRect, NSEdgeInsets) else _MSG
        f = _fns[key] = ctypes.CFUNCTYPE(restype, c_void_p, c_void_p, *argtypes)(addr)
    return f(obj, _sel(sel), *args)

def cls(name): return _objc.objc_getClass(name.encode())

def nsapp(): return msg(cls('NSApplication'), 'sharedApplication')

# ───────────────────────── CoreGraphics ─────────────────────────
_cg.CGEventCreate.restype = c_void_p; _cg.CGEventCreate.argtypes = [c_void_p]
_cg.CGEventGetLocation.restype = CGPoint; _cg.CGEventGetLocation.argtypes = [c_void_p]
_cg.CGEventSourceButtonState.restype = c_bool; _cg.CGEventSourceButtonState.argtypes = [c_int32, c_uint32]
_cg.CGEventSourceKeyState.restype = c_bool; _cg.CGEventSourceKeyState.argtypes = [c_int32, ctypes.c_uint16]
_cg.CGEventSourceSecondsSinceLastEventType.restype = c_double
_cg.CGEventSourceSecondsSinceLastEventType.argtypes = [c_int32, c_uint32]
_cg.CGWindowListCopyWindowInfo.restype = c_void_p; _cg.CGWindowListCopyWindowInfo.argtypes = [c_uint32, c_uint32]
_cg.CGRectMakeWithDictionaryRepresentation.restype = c_bool
_cg.CGRectMakeWithDictionaryRepresentation.argtypes = [c_void_p, ctypes.POINTER(CGRect)]
_cg.CGWindowLevelForKey.restype = c_int32; _cg.CGWindowLevelForKey.argtypes = [c_int32]
_DESKTOP_LEVEL = _cg.CGWindowLevelForKey(18)      # kCGDesktopIconWindowLevelKey：一般桌面 Space 才有，原生全螢幕 Space 沒有
_cf.CFRelease.argtypes = [c_void_p]
_cf.CFArrayGetCount.restype = c_long; _cf.CFArrayGetCount.argtypes = [c_void_p]
_cf.CFArrayGetValueAtIndex.restype = c_void_p; _cf.CFArrayGetValueAtIndex.argtypes = [c_void_p, c_long]
_cf.CFDictionaryGetValue.restype = c_void_p; _cf.CFDictionaryGetValue.argtypes = [c_void_p, c_void_p]
_cf.CFNumberGetValue.restype = c_bool; _cf.CFNumberGetValue.argtypes = [c_void_p, c_long, c_void_p]
_cf.CFBooleanGetValue.restype = c_bool; _cf.CFBooleanGetValue.argtypes = [c_void_p]

def _cgkey(name): return c_void_p.in_dll(_cg, name).value
K_NUMBER, K_LAYER, K_BOUNDS = _cgkey('kCGWindowNumber'), _cgkey('kCGWindowLayer'), _cgkey('kCGWindowBounds')
K_PID, K_ALPHA, K_ONSCREEN = _cgkey('kCGWindowOwnerPID'), _cgkey('kCGWindowAlpha'), _cgkey('kCGWindowIsOnscreen')
STATE = 0                                  # kCGEventSourceStateCombinedSessionState
ON_SCREEN, INCLUDING, NO_DESKTOP = 1, 8, 16   # kCGWindowListOption…

def cursor():
    ev = _cg.CGEventCreate(None)
    p = _cg.CGEventGetLocation(ev); _cf.CFRelease(ev)
    return round(p.x), round(p.y)          # CG 的全域座標本來就是左上角原點、y 往下（和 Tk 一樣）

# Windows 的虛擬鍵碼 → Mac 的按鍵碼（主程式寫的是 Windows 的 VK，只翻譯用到的）
_VK = {0x11: (0x3B, 0x3E), 0x12: (0x3A, 0x3D), 0x43: (0x08,), 0x51: (0x0C,), 0x48: (0x04,),   # Ctrl、Alt（Option）、C、Q、H（叫回來）
       0x1B: (0x35,), 0x0D: (0x24, 0x4C), 0x25: (0x7B,), 0x26: (0x7E,), 0x27: (0x7C,), 0x28: (0x7D,)}   # Esc、Enter、←↑→↓（像素選單）
_FKEYS = (0x7A, 0x78, 0x63, 0x76, 0x60, 0x61, 0x62, 0x64, 0x65, 0x6D, 0x67, 0x6F,
          0x69, 0x6B, 0x71, 0x6A, 0x40, 0x4F, 0x50, 0x5A)                         # F1～F20
for _i, _k in enumerate(_FKEYS): _VK[0x70 + _i] = (_k,)
_BTN = {1: 0, 2: 1, 4: 2}                                                         # 左、右、中鍵

def key_down(vk):
    b = _BTN.get(vk)
    if b is not None: return bool(_cg.CGEventSourceButtonState(STATE, b))
    return any(_cg.CGEventSourceKeyState(STATE, k) for k in _VK.get(vk, ()))

def buttons_down():
    return any(_cg.CGEventSourceButtonState(STATE, b) for b in (0, 1, 2))

_li = [0, 1e18]
def last_input_tick():
    """Windows 的 GetLastInputInfo 回傳「最後一次輸入的時間」，主程式只比較它有沒有變。
    Mac 只有「距離上次輸入幾秒」，所以變小了（有新的輸入）就加 1"""
    s = _cg.CGEventSourceSecondsSinceLastEventType(STATE, 0xFFFFFFFF)   # kCGAnyInputEventType
    if s < _li[1] - 1e-3: _li[0] += 1
    _li[1] = s
    return _li[0]

def parse_fkey(name):
    try:
        n = int(str(name).upper().lstrip('F'))
        if 1 <= n <= 20: return 0x6F + n
    except Exception: pass
    return 0x78   # F9

# ── 全域熱鍵：Carbon 的 RegisterEventHotKey ──
# 不用「輸入監控」「輔助使用」權限（key_down 輪詢一般按鍵要權限，讀不到），按鍵只交給 Clawd、前景程式收不到，和 Windows 的 RegisterHotKey 一樣。
# 熱鍵事件由 Tk 的事件迴圈（NSApp）派送到 _hk_handler，在主執行緒跑；handler 只記下時間，不碰 Tk。
class _EventTypeSpec(ctypes.Structure): _fields_ = [('eventClass', c_uint32), ('eventKind', c_uint32)]
class _EventHotKeyID(ctypes.Structure): _fields_ = [('signature', c_uint32), ('id', c_uint32)]
def _fourcc(s): return int.from_bytes(s.encode('ascii'), 'big')
_HK_HANDLER = ctypes.CFUNCTYPE(c_int32, c_void_p, c_void_p, c_void_p)
_CTRL_OPT = 0x1000 | 0x0800                     # controlKey | optionKey（Carbon 的修飾鍵）
_carbon = None
_hk_cb = None                                   # handler 要一直留著參考，不然會被回收
_hk_on = {}                                     # 熱鍵 id → 按下時要呼叫的函式
_hk_keys = {}                                   # 熱鍵 id → (按鍵碼, 修飾鍵)（自我測試找熱鍵用）
_hk_next = [0]

def _hk_init():
    """載入 Carbon、裝一次 kEventHotKeyPressed 的 handler；失敗回傳 None（主程式改用輪詢）"""
    global _carbon, _hk_cb
    if _carbon is not None: return _carbon or None
    try:
        cb = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/Carbon.framework/Carbon')
        cb.GetApplicationEventTarget.restype = c_void_p; cb.GetApplicationEventTarget.argtypes = []
        cb.InstallEventHandler.argtypes = [c_void_p, _HK_HANDLER, c_ulong, ctypes.POINTER(_EventTypeSpec), c_void_p, ctypes.POINTER(c_void_p)]
        cb.RegisterEventHotKey.argtypes = [c_uint32, c_uint32, _EventHotKeyID, c_void_p, c_uint32, ctypes.POINTER(c_void_p)]
        cb.UnregisterEventHotKey.argtypes = [c_void_p]
        cb.GetEventParameter.argtypes = [c_void_p, c_uint32, c_uint32, c_void_p, c_ulong, c_void_p, c_void_p]
        cb.GetMainEventQueue.restype = c_void_p; cb.GetMainEventQueue.argtypes = []
        cb.CreateEvent.argtypes = [c_void_p, c_uint32, c_uint32, c_double, c_uint32, ctypes.POINTER(c_void_p)]
        cb.SetEventParameter.argtypes = [c_void_p, c_uint32, c_uint32, c_ulong, c_void_p]
        cb.PostEventToQueue.argtypes = [c_void_p, c_void_p, ctypes.c_int16]
        cb.ReleaseEvent.argtypes = [c_void_p]
        def handler(call, ev, ud):
            hk = _EventHotKeyID()
            if cb.GetEventParameter(ev, _fourcc('----'), _fourcc('hkid'), None, ctypes.sizeof(hk), None, ctypes.byref(hk)) == 0:
                fn = _hk_on.get(hk.id)
                if fn:
                    try: fn()
                    except Exception: pass
            return 0
        _hk_cb = _HK_HANDLER(handler)
        spec = _EventTypeSpec(_fourcc('keyb'), 5)  # kEventClassKeyboard, kEventHotKeyPressed
        ref = c_void_p()
        if cb.InstallEventHandler(cb.GetApplicationEventTarget(), _hk_cb, 1, ctypes.byref(spec), None, ctypes.byref(ref)) != 0:
            raise OSError('InstallEventHandler failed')
        _carbon = cb
    except Exception:
        _carbon = False
    return _carbon or None

def _hk_register(keycode, mods, fn):
    """註冊一個熱鍵：成功回傳 (ref, id)；被別的程式佔走或失敗回傳 None"""
    cb = _hk_init()
    if not cb: return None
    _hk_next[0] += 1; hid = _hk_next[0]
    ref = c_void_p()
    if cb.RegisterEventHotKey(keycode, mods, _EventHotKeyID(_fourcc('CLWD'), hid), cb.GetApplicationEventTarget(), 0, ctypes.byref(ref)) != 0:
        return None
    _hk_on[hid] = fn; _hk_keys[hid] = (keycode, mods)
    return ref, hid

def _hk_unregister(reg):
    if not reg: return
    ref, hid = reg
    _hk_on.pop(hid, None); _hk_keys.pop(hid, None)
    try: _carbon.UnregisterEventHotKey(ref)
    except Exception: pass

def _hk_post(vk, mods):
    """自我測試用：把「這個熱鍵被按了」的事件丟進主事件佇列，和真的按鍵一樣由 Tk 的事件迴圈派送（不用權限）。
    沒有註冊這個熱鍵回傳 False"""
    kc = (_VK.get(vk) or (None,))[0]
    hid = next((h for h, km in _hk_keys.items() if km == (kc, mods)), None)
    if hid is None or not _carbon: return False
    cb, ev = _carbon, c_void_p()
    if cb.CreateEvent(None, _fourcc('keyb'), 5, 0.0, 0, ctypes.byref(ev)) != 0: return False
    try:
        hk = _EventHotKeyID(_fourcc('CLWD'), hid)
        cb.SetEventParameter(ev, _fourcc('----'), _fourcc('hkid'), ctypes.sizeof(hk), ctypes.byref(hk))
        tgt = c_void_p(cb.GetApplicationEventTarget())
        cb.SetEventParameter(ev, _fourcc('ptrg'), _fourcc('etrg'), ctypes.sizeof(tgt), ctypes.byref(tgt))   # 派給 App 的 handler
        return cb.PostEventToQueue(cb.GetMainEventQueue(), ev, 1) == 0
    finally:
        cb.ReleaseEvent(ev)

def simulate_combo(vk, plain=False):
    """自我測試用：假裝按了 Ctrl+Option+vk（plain=True 是不加修飾鍵的 vk），走全域熱鍵那條路。沒註冊回傳 False"""
    return _hk_post(vk, 0 if plain else _CTRL_OPT)

class HotkeyThread:
    """切換模式的 F 鍵（預設 F9）。介面和 platform_win 的一樣（那邊是一條執行緒跑訊息迴圈；這裡不用執行緒，
    Carbon 熱鍵由 Tk 的事件迴圈派送）。ok=False（被別的程式或另一隻 Clawd 佔走）時主程式改用 key_down 輪詢"""
    def __init__(self, vk):
        self.vk, self.ok, self.pressed, self.reg = vk, None, False, None
        self.ready = threading.Event()
        self.keycode = (_VK.get(vk) or (None,))[0]

    def _hit(self): self.pressed = True

    def start(self):
        self.enable(True); self.ok = bool(self.reg); self.ready.set()

    def enable(self, on):
        """躲起來時（全螢幕）先放掉，讓 F 鍵回到前景程式；回來再註冊"""
        if on and not self.reg and self.keycode is not None:
            self.reg = _hk_register(self.keycode, 0, self._hit)
        elif not on and self.reg:
            _hk_unregister(self.reg); self.reg = None

    def stop(self): self.enable(False)

class ComboHotkeys:
    """Ctrl+Option+字母（C 換模式、Q 結束、H 叫回來）的全域熱鍵。take(vk)：剛剛（0.5 秒內）按過回傳 True、否則 False，
    取了就清掉；那個鍵沒註冊成功回傳 None，主程式改用 key_down 輪詢（Windows 版一律回傳 None）。
    plain=True：不加修飾鍵（像素選單開著時的方向鍵／Enter／Esc，關選單就 stop() 放掉）"""
    FRESH = 0.5                                 # 躲起來時按的不要留到回來才生效
    def __init__(self, vks, plain=False):
        self.t, self.regs = {}, {}
        for vk in vks:
            for kc in _VK.get(vk, ()):           # Enter 有兩個鍵（主鍵盤、數字鍵盤），都註冊
                reg = _hk_register(kc, 0 if plain else _CTRL_OPT, lambda vk=vk: self.t.__setitem__(vk, time.perf_counter()))
                if reg: self.regs.setdefault(vk, []).append(reg)

    def take(self, vk):
        if vk not in self.regs: return None
        t = self.t.pop(vk, None)
        return t is not None and time.perf_counter() - t < self.FRESH

    def stop(self):
        for regs in self.regs.values():
            for reg in regs: _hk_unregister(reg)
        self.regs = {}

# ───────────────────────── 螢幕 ─────────────────────────
def _screen_infos():
    """[(frame, visibleFrame, safe_top)]，已換成左上角原點：(l, t, r, b)；safe_top 是瀏海安全區高度（非瀏海機為 0）"""
    arr = msg(cls('NSScreen'), 'screens')
    n = msg(arr, 'count', restype=c_ulong) or 0
    out, H0 = [], None
    for i in range(n):
        s = msg(arr, 'objectAtIndex:', i, argtypes=(c_ulong,))
        f = msg(s, 'frame', restype=CGRect); v = msg(s, 'visibleFrame', restype=CGRect)
        if H0 is None: H0 = f.o.y + f.s.h            # 第 0 個是主螢幕（有選單列的那個）
        conv = lambda r: (round(r.o.x), round(H0 - r.o.y - r.s.h), round(r.o.x + r.s.w), round(H0 - r.o.y))
        safe_top = (round(msg(s, 'safeAreaInsets', restype=NSEdgeInsets).top)
                    if msg(s, 'respondsToSelector:', _sel('safeAreaInsets'), restype=c_bool, argtypes=(c_void_p,)) else 0)
        out.append((conv(f), conv(v), safe_top))
    return out

def _screens():
    """[(frame, visibleFrame)]，已換成左上角原點：(l, t, r, b)"""
    return [(f, v) for f, v, _ in _screen_infos()]

def monitor_areas():
    """所有螢幕的工作區（扣掉選單列和 Dock），由左到右。「下」就是地板（Dock 上緣）"""
    return sorted(v for f, v in _screens())

def _nearest(x, y, rects):
    best, bd = None, None
    for r in rects:
        dx = max(r[0] - x, 0, x - r[2] + 1); dy = max(r[1] - y, 0, y - r[3] + 1)
        d = dx * dx + dy * dy
        if bd is None or d < bd: best, bd = r, d
    return best

def work_area(x, y):
    sc = _screens()
    if not sc: return (0, 25, 1440, 900)
    f = _nearest(x, y, [s[0] for s in sc])
    return next(v for ff, v in sc if ff == f)

def monitor_at(x, y):
    """(工作區, DPI)。Tk 在 Mac 上用「點」當單位，Retina 由系統放大，所以 DPI 一律當 96（100%）"""
    return work_area(x, y), 96

def system_dpi(): return 96
def primary_dpi(): return 96

# ───────────────────────── 語言 ─────────────────────────
def system_lang():
    """系統偏好的第一個語言（例如 'zh-Hant-TW'、'zh-Hans-CN'、'en-US'）；i18n.normalize 再對到我們有的語言。
    [NSLocale preferredLanguages] 拿不到就看環境變數 LANG（從終端機開的時候有）"""
    try:
        arr = msg(cls('NSLocale'), 'preferredLanguages')
        if arr and msg(arr, 'count', restype=c_ulong):
            s = msg(msg(arr, 'objectAtIndex:', 0, argtypes=(c_ulong,)), 'UTF8String', restype=c_char_p)
            if s: return s.decode('utf-8', 'replace')
    except Exception:
        pass
    return os.environ.get('LC_ALL') or os.environ.get('LANG') or ''

def ui_font(lang):
    """提示泡泡、原生選單用的系統字型"""
    return UI_FONTS.get(lang, UI_FONT)

# ───────────────────────── 視窗清單（站在別的視窗上、全螢幕） ─────────────────────────
def _num(d, key, typ=c_int64, code=4):           # kCFNumberSInt64Type=4、kCFNumberDoubleType=13
    v = _cf.CFDictionaryGetValue(d, key)
    if not v: return None
    out = typ(); _cf.CFNumberGetValue(v, code, ctypes.byref(out)); return out.value

def _windows(opt=ON_SCREEN | NO_DESKTOP, wid=0):
    """由前到後：[(視窗編號, pid, layer, alpha, (l, t, r, b), onscreen)]"""
    arr = _cg.CGWindowListCopyWindowInfo(opt, wid)
    if not arr: return []
    out = []
    try:
        for i in range(_cf.CFArrayGetCount(arr)):
            d = _cf.CFArrayGetValueAtIndex(arr, i)
            rc = CGRect(); b = _cf.CFDictionaryGetValue(d, K_BOUNDS)
            if not b or not _cg.CGRectMakeWithDictionaryRepresentation(b, ctypes.byref(rc)): continue
            on = _cf.CFDictionaryGetValue(d, K_ONSCREEN)
            out.append((_num(d, K_NUMBER), _num(d, K_PID), _num(d, K_LAYER), _num(d, K_ALPHA, c_double, 13),
                        (round(rc.o.x), round(rc.o.y), round(rc.o.x + rc.s.w), round(rc.o.y + rc.s.h)),
                        bool(on and _cf.CFBooleanGetValue(on))))
    finally:
        _cf.CFRelease(arr)
    return out

def _zoomed(rc):
    l, t, r, b = work_area((rc[0] + rc[2]) // 2, (rc[1] + rc[3]) // 2)
    return rc[0] <= l + 2 and rc[1] <= t + 2 and rc[2] >= r - 2 and rc[3] >= b - 2

def win_rect(h):
    w = _windows(INCLUDING, h) if h else []
    return w[0][4] if w and w[0][0] == h else None

def window_ok(h):
    w = _windows(INCLUDING, h) if h else []
    return bool(w and w[0][0] == h and w[0][5] and not _zoomed(w[0][4]))

def _subtract(segs, x1, x2):
    out = []
    for a, b in segs:
        if x2 <= a or x1 >= b: out.append((a, b)); continue
        if x1 > a: out.append((a, x1))
        if x2 < b: out.append((x2, b))
    return out

def _on_screens(a, b, y, mons):
    """高度 y 的橫線 a～b 落在螢幕裡的部分（mons 由左到右），緊鄰的螢幕接成一段：視窗拖出螢幕外的那一截不能站，不然 Clawd 會走到看不見的地方"""
    out = []
    for l, t, r, bt in mons:
        x1, x2 = max(a, l), min(b, r)
        if not t <= y < bt or x1 >= x2: continue
        if out and x1 - out[-1][1] <= 2: out[-1] = (out[-1][0], max(x2, out[-1][1]))
        else: out.append((x1, x2))
    return out

def window_platforms(min_w, headroom):
    """同 Windows 版：由前到後列出一般視窗（layer 0），回傳 [(視窗編號, 上緣y, 左x, 右x)]，被前面視窗蓋住的部分扣掉"""
    plats, above, mons = [], [], monitor_areas()
    for wid, pid, layer, alpha, (l, t, r, b), on in _windows():
        if layer != 0 or pid == MY_PID or (alpha is not None and alpha < 0.1): continue
        if r - l <= 0 or b - t <= 0: continue
        if r - l >= min_w and b - t >= 60 and not _zoomed((l, t, r, b)):
            wl, wtop, wr, wb = work_area((l + r) // 2, t + 5)
            if t - headroom >= wtop and t < wb - 20:             # 上面要有空間站，也不能在 Dock 裡
                segs = _on_screens(l + 6, r - 6, t, mons)
                for al, at, ar, ab in above:
                    if at < t and ab > t - 24: segs = _subtract(segs, al, ar)
                for a, bb in segs:
                    if bb - a >= min_w: plats.append((wid, t, a, bb))
        above.append((l, t, r, b))
    return plats

def fullscreen_app(own=None):
    """最前面的一般視窗蓋滿整個螢幕（全螢幕影片、遊戲）？
    註：Mac 的全螢幕 App 在自己的 Space，Clawd 本來就不會出現在那裡；這裡讓它照 Windows 版一樣鑽下去躲好。
    瀏海機原生全螢幕時視窗從瀏海／選單列下方開始，這時該螢幕沒有桌面層（_DESKTOP_LEVEL）；
    一般桌面即使把 Dock 設成自動隱藏、視窗拉到最大，桌面層仍在，不會誤判"""
    wins, infos = _windows(ON_SCREEN), _screen_infos()
    for wid, pid, layer, alpha, rc, on in wins:
        if layer != 0 or pid == MY_PID or (alpha is not None and alpha < 0.1): continue
        for f, v, safe_top in infos:
            if rc[0] <= f[0] and rc[1] <= f[1] and rc[2] >= f[2] and rc[3] >= f[3]:
                return True
            if (safe_top > 0 and rc[0] <= f[0] and rc[1] <= max(v[1], f[1] + safe_top)
                    and rc[2] >= f[2] and rc[3] >= f[3]
                    and not any(ly == _DESKTOP_LEVEL and drc[0] < f[2] and drc[2] > f[0] and drc[1] < f[3] and drc[3] > f[1]
                                for _, _, ly, _, drc, _ in wins)):
                return True
        return False
    return False

# ───────────────────────── Tk 視窗 ─────────────────────────
def make_transparent(win, canvas, key):
    """Tk 的透明視窗（-transparent + systemTransparent）。注意：在 Tk 9.0.3 + macOS 實測透明的地方會畫成黑底，
    所以本體、塔、像素選單都改用下面的 Sprite，Mac 版現在沒有地方呼叫這個（留著和 Windows 版對應）"""
    win.attributes('-transparent', bool(key))
    win.configure(bg='systemTransparent')
    canvas.configure(bg='systemTransparent')

def _png(w, h, rgba):
    raw = b''.join(b'\x00' + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(raw, 1)) + chunk(b'IEND', b''))

_PPM_HEAD = re.compile(rb'P6\s+(\d+)\s+(\d+)\s+255\s')

def photo_from_ppm(tk, master, ppm, key):
    """PPM（P6、每像素 3 bytes）→ PhotoImage；透明色 key 的像素變成 alpha=0（Windows 版直接用 PPM）"""
    m = _PPM_HEAD.match(ppm)                         # 'P6 寬 高 255' + 一個空白字元，後面是像素（主程式用空白、pixel_ui 用換行）
    w, h, px = int(m.group(1)), int(m.group(2)), ppm[m.end():]
    k = bytes.fromhex(key[1:])
    rgba = b''.join(px[i:i + 3] + (b'\x00' if px[i:i + 3] == k else b'\xff') for i in range(0, len(px), 3))
    return tk.PhotoImage(master=master, data=_png(w, h, rgba), format='png')

_NSW = {}
def window_handle(win):
    """Tk 視窗對應的 NSWindow 指標。Tk 在 Mac 上的 winfo_id 不是 NSWindow，
    所以暫時把標題改成獨一無二的字串，再到 [NSApp windows] 裡找"""
    win = win.winfo_toplevel()                 # 傳畫布進來也可以（Windows 版傳的是畫布）
    key = str(win)
    if key in _NSW: return _NSW[key]
    win.update_idletasks()
    old = win.title(); tag = f'clawd-{id(win)}-{time.perf_counter_ns()}'
    win.title(tag); win.update_idletasks()
    found = None
    arr = msg(nsapp(), 'windows')
    for i in range(msg(arr, 'count', restype=c_ulong) or 0):
        w = msg(arr, 'objectAtIndex:', i, argtypes=(c_ulong,))
        t = msg(w, 'title')
        s = msg(t, 'UTF8String', restype=c_char_p) if t else None
        if s and s.decode('utf-8', 'replace') == tag: found = w; break
    win.title(old)
    if found:
        _NSW[key] = found
        win.bind('<Destroy>', lambda e, k=key: _NSW.pop(k, None) if str(e.widget) == k else None, add='+')
    return found

_BEHAVIOR = (1 << 0) | (1 << 4) | (1 << 6)   # 每個桌面（Space）都在、切換桌面時不動、Cmd+` 不會切到它

def frame_handle(win): return window_handle(win)

def setup_app():
    """不要在 Dock 和 Cmd+Tab 出現（像 Windows 的 WS_EX_TOOLWINDOW）"""
    try: msg(nsapp(), 'setActivationPolicy:', 1, restype=c_bool, argtypes=(c_long,))   # Accessory
    except Exception: pass

def set_floating(win, level=3):
    """讓無邊框 Tk 視窗（提示泡泡、首次詢問）在 Mac 上真的浮在一般視窗上；overrideredirect 視窗的 -topmost 在 Tk 9 會失效"""
    h = window_handle(win)
    if not h: return
    msg(h, 'setLevel:', level, restype=None, argtypes=(c_long,))
    msg(h, 'setCollectionBehavior:', _BEHAVIOR, restype=None, argtypes=(c_ulong,))

def set_pet_style(h, clickthrough):
    """桌寵本體、塔：每個桌面都看得到、沒有陰影、可選點擊穿透"""
    if not h: return
    msg(h, 'setIgnoresMouseEvents:', bool(clickthrough), restype=None, argtypes=(c_bool,))
    msg(h, 'setHasShadow:', False, restype=None, argtypes=(c_bool,))
    msg(h, 'setCollectionBehavior:', _BEHAVIOR, restype=None, argtypes=(c_ulong,))
    msg(h, 'setLevel:', 3, restype=None, argtypes=(c_long,))   # NSFloatingWindowLevel，和 Tk 的 -topmost 一樣

def setup_tower(win, h):
    """塔：點擊一律穿過，先藏起來"""
    set_pet_style(h, True)
    hide_window(win, h)

def keep_on_top(h):
    if h and msg(h, 'isVisible', restype=c_bool):
        msg(h, 'orderFrontRegardless', restype=None)

def move_window(win, h, x, y):
    if isinstance(win, Sprite): win.move(x, y)
    else: win.geometry(f'+{x}+{y}')

def show_window(win, h, x, y):
    """顯示（不搶焦點）並移到 (x, y)"""
    if isinstance(win, Sprite): win.move(x, y); win.show(); return
    win.geometry(f'+{x}+{y}')
    if h: msg(h, 'orderFrontRegardless', restype=None)
    else: win.deiconify()

def hide_window(win, h):
    if isinstance(win, Sprite): win.hide()
    elif h: msg(h, 'orderOut:', None, restype=None, argtypes=(c_void_p,))
    else: win.withdraw()

# ───────────────────────── 原生透明小視窗（本體、塔） ─────────────────────────
# Tk 9 在 Mac 上的「透明視窗」實測會把透明的地方畫成黑底，所以本體和塔不用 Tk 畫：
# 開一個 NSPanel（無邊框、不會讓 App 變成前景、透明背景），裡面放一個 CALayer，
# 把 1 倍大的 RGBA 小圖直接當 layer 的內容，用最近鄰（nearest）放大到視窗大小，像素不會糊。
# 這個視窗收不到 Tk 的事件：滑鼠由主程式每格輪詢（App.sprite_mouse），
# 游標在 Clawd 不透明的像素上時才接收點擊，其他時候點擊穿透（setIgnoresMouseEvents）。
_cg.CGColorSpaceCreateDeviceRGB.restype = c_void_p
_cg.CGDataProviderCreateWithCFData.restype = c_void_p; _cg.CGDataProviderCreateWithCFData.argtypes = [c_void_p]
_cg.CGImageCreate.restype = c_void_p
_cg.CGImageCreate.argtypes = [ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t,
                              c_void_p, c_uint32, c_void_p, c_void_p, c_bool, c_int32]
_cg.CGImageRelease.argtypes = [c_void_p]
_cf.CFDataCreate.restype = c_void_p; _cf.CFDataCreate.argtypes = [c_void_p, c_char_p, c_long]
_RGB = None
_H0 = [None, 0.0]                        # 主螢幕高度（Cocoa 的 y 從下往上，要換算），每 2 秒重查一次

def _primary_h():
    now = time.perf_counter()
    if _H0[0] is None or now - _H0[1] > 2:
        sc = _screens(); _H0[0] = sc[0][0][3] if sc else 900; _H0[1] = now
    return _H0[0]

class Sprite:
    def __init__(self, level=3):
        """level：視窗層級。3 = NSFloatingWindowLevel（本體、塔，和 Tk 的 -topmost 一樣）；
        101 = NSPopUpMenuWindowLevel（像素選單：永遠在本體上面，本體每 2 秒置頂一次也蓋不到它）"""
        global _RGB
        if _RGB is None: _RGB = _cg.CGColorSpaceCreateDeviceRGB()
        self.x, self.y, self.w, self.h = -32000, -32000, 1, 1
        self.visible = False; self.through = None
        p = msg(cls('NSPanel'), 'alloc')
        p = msg(p, 'initWithContentRect:styleMask:backing:defer:', CGRect(CGPoint(-32000, -32000), CGSize(1, 1)),
                1 << 7, 2, False, argtypes=(CGRect, c_ulong, c_ulong, c_bool))    # 無邊框 + NonactivatingPanel；Buffered
        self.handle = p
        for sel, v in (('setReleasedWhenClosed:', False), ('setHidesOnDeactivate:', False), ('setOpaque:', False),
                       ('setHasShadow:', False), ('setBecomesKeyOnlyIfNeeded:', True)):
            msg(p, sel, v, restype=None, argtypes=(c_bool,))
        msg(p, 'setBackgroundColor:', msg(cls('NSColor'), 'clearColor'), restype=None, argtypes=(c_void_p,))
        msg(p, 'setLevel:', level, restype=None, argtypes=(c_long,))
        msg(p, 'setCollectionBehavior:', _BEHAVIOR, restype=None, argtypes=(c_ulong,))
        self.set_clickthrough(True)
        view = msg(p, 'contentView')
        msg(view, 'setWantsLayer:', True, restype=None, argtypes=(c_bool,))
        lay = self.layer = msg(cls('CALayer'), 'layer')
        msg(lay, 'retain')
        nearest = c_void_p.in_dll(_qc, 'kCAFilterNearest').value
        msg(lay, 'setMagnificationFilter:', nearest, restype=None, argtypes=(c_void_p,))
        msg(lay, 'setMinificationFilter:', nearest, restype=None, argtypes=(c_void_p,))
        msg(lay, 'setAutoresizingMask:', 2 | 16, restype=None, argtypes=(c_uint32,))   # 跟著視窗變寬變高
        msg(msg(view, 'layer'), 'addSublayer:', lay, restype=None, argtypes=(c_void_p,))

    def _frame(self):
        r = CGRect(CGPoint(self.x, _primary_h() - self.y - self.h), CGSize(self.w, self.h))
        msg(self.handle, 'setFrame:display:', r, False, restype=None, argtypes=(CGRect, c_bool))
        lay = CGRect(CGPoint(0, 0), CGSize(self.w, self.h))
        self._tx(lambda: msg(self.layer, 'setFrame:', lay, restype=None, argtypes=(CGRect,)))

    @staticmethod
    def _tx(fn):
        """關掉 Core Animation 的隱含動畫（不然換圖、移動會有淡入淡出）"""
        ca = cls('CATransaction')
        msg(ca, 'begin', restype=None); msg(ca, 'setDisableActions:', True, restype=None, argtypes=(c_bool,))
        try: fn()
        finally: msg(ca, 'commit', restype=None)

    def resize(self, w, h):
        if (w, h) != (self.w, self.h): self.w, self.h = w, h; self._frame()

    def move(self, x, y):
        if (x, y) != (self.x, self.y): self.x, self.y = x, y; self._frame()

    def set_image(self, w, h, rgba):
        """rgba：w×h 的 1 倍大小圖（每像素 4 bytes，透明的地方 alpha=0）；顯示時放大到視窗大小"""
        data = _cf.CFDataCreate(None, rgba, len(rgba))
        prov = _cg.CGDataProviderCreateWithCFData(data)
        img = _cg.CGImageCreate(w, h, 8, 32, w * 4, _RGB, 1, prov, None, False, 0)   # kCGImageAlphaPremultipliedLast
        _cf.CFRelease(prov); _cf.CFRelease(data)
        self._tx(lambda: msg(self.layer, 'setContents:', img, restype=None, argtypes=(c_void_p,)))
        _cg.CGImageRelease(img)                                                      # layer 自己會 retain

    def show(self):
        if not self.visible: msg(self.handle, 'orderFrontRegardless', restype=None); self.visible = True

    def hide(self):
        if self.visible: msg(self.handle, 'orderOut:', None, restype=None, argtypes=(c_void_p,)); self.visible = False

    def set_clickthrough(self, on):
        on = bool(on)
        if on != self.through:
            msg(self.handle, 'setIgnoresMouseEvents:', on, restype=None, argtypes=(c_bool,)); self.through = on

def open_layered(h):
    """Windows 版直接交點陣圖給系統用的（platform_win.Layered）。Mac 的本體和塔畫在 Sprite，用不到"""
    return None

def focus_window(h):
    try:
        msg(nsapp(), 'activateIgnoringOtherApps:', True, restype=None, argtypes=(c_bool,))
        if h: msg(h, 'makeKeyAndOrderFront:', None, restype=None, argtypes=(c_void_p,))
    except Exception: pass

def tool_window(h): pass                 # Mac：App 已經是 Accessory，不會出現在 Dock
def app_window(h): pass

def is_foreground(h):
    """選單還是前景嗎（切到別的 App 就關選單）"""
    return bool(msg(nsapp(), 'isActive', restype=c_bool))

def timer_begin(): pass                  # Windows 要把計時器調成 1ms，Mac 不用
def timer_end(): pass

def window_pixels(h, w, height):
    """自我測試用（Windows 版抓視窗真正顯示的內容）。Mac 沒做，回傳 None，主程式會跳過"""
    return None

def window_at(x, y): return None             # 同上
def screen_pixel(x, y): return None          # 同上
def gdi_objects(): return 0                  # GDI 只有 Windows 有

def simulate_key(vk):
    """自我測試用：假裝按了 vk（只限註冊成全域熱鍵的切換鍵，走真的熱鍵那條路）。真的模擬按鍵要「輔助使用」權限，不做；
    沒註冊回傳 False，測試改走同一條切換程式"""
    return _hk_post(vk, 0)

# ── 效能量測、電源（--selftest 的效能數字、拔掉電源時自動省電） ──
def cpu_time():
    """這個程序到目前為止用掉的 CPU 秒數（使用者＋核心）"""
    try:
        import resource
        r = resource.getrusage(resource.RUSAGE_SELF); return r.ru_utime + r.ru_stime
    except Exception:
        return time.process_time()

_io = None
def _iokit():
    """IOKit 的電源 API（第一次用到才載入）"""
    global _io
    if _io is None:
        _io = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/IOKit.framework/IOKit')
        _io.IOPSCopyPowerSourcesInfo.restype = c_void_p; _io.IOPSCopyPowerSourcesInfo.argtypes = []
        _io.IOPSCopyPowerSourcesList.restype = c_void_p; _io.IOPSCopyPowerSourcesList.argtypes = [c_void_p]
        _io.IOPSGetProvidingPowerSourceType.restype = c_void_p; _io.IOPSGetProvidingPowerSourceType.argtypes = [c_void_p]
        _cf.CFStringGetCString.restype = c_bool
        _cf.CFStringGetCString.argtypes = [c_void_p, ctypes.c_char_p, c_long, c_uint32]
    return _io

def on_battery():
    """拔掉電源、用電池在跑嗎：True／False；問不到（桌機沒有電池、API 失敗）是 None＝當作插著電（和 Windows 版一樣）。
    IOKit 的 IOPSGetProvidingPowerSourceType：現在的電從哪來，'AC Power'／'Battery Power'／'UPS Power'。不用權限"""
    io = _iokit()
    info = io.IOPSCopyPowerSourcesInfo()
    if not info: return None
    try:
        lst = io.IOPSCopyPowerSourcesList(info)
        if not lst: return None
        try: n = _cf.CFArrayGetCount(lst)
        finally: _cf.CFRelease(lst)
        if n == 0: return None                       # 沒有電池（Mac mini、iMac、Mac Studio）
        src = io.IOPSGetProvidingPowerSourceType(info)   # Get 規則：不用 release
        if not src: return None
        buf = ctypes.create_string_buffer(64)
        if not _cf.CFStringGetCString(src, buf, 64, 0x08000100): return None   # kCFStringEncodingUTF8
        return buf.value == b'Battery Power'
    finally:
        _cf.CFRelease(info)

def open_path(path):
    """用系統預設的程式打開檔案或資料夾（出錯泡泡的「打開紀錄」用）"""
    import subprocess
    subprocess.Popen(['open', path])

_lock_fh = None
def single_instance():
    """同時只能有一隻：鎖住家目錄下固定位置的檔（launchd 和終端機的 TMPDIR 不同，用固定路徑才共用同一個鎖；程式結束鎖就自動放開）。已經有一隻在跑回傳 False"""
    global _lock_fh
    try:
        _lock_fh = open(os.path.expanduser('~/.clawd_pet.lock'), 'w')
        fcntl.flock(_lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False

# ───────────────────────── 開機自動啟動、桌面捷徑、剪貼簿（小屋「系統」頁用） ─────────────────────────
# 開機啟動用 LaunchAgent（見 docs/16）；桌面捷徑先不支援
import plistlib, subprocess, sys
LAUNCH_DIR = os.path.expanduser('~/Library/LaunchAgents')
LAUNCH_LABEL = 'com.clawd.desktop-pet'
HAS_SHORTCUT = False

def launch_cmd(script=None):
    """開機啟動要執行的東西：還沒有 .app，所以是「現在這個 python ＋ clawd_pet.pyw」（打包成 .app 後就是它自己）"""
    if getattr(sys, 'frozen', False): return [sys.executable]
    return [sys.executable, os.path.abspath(script)] if script else None

def _plist_path(): return os.path.join(LAUNCH_DIR, LAUNCH_LABEL + '.plist')

def _plist():
    try:
        with open(_plist_path(), 'rb') as fh: return plistlib.load(fh)
    except Exception: return None

def autostart_enabled():
    """照系統現在的設定：LaunchAgents 裡有我們的 plist，而且沒被標成 Disabled（系統設定 > 登入項目 關掉的那種偵測不到）"""
    d = _plist()
    return bool(d) and not d.get('Disabled')

def autostart_set(on, cmd):
    p = _plist_path()
    if on:
        if not cmd: return False
        os.makedirs(LAUNCH_DIR, exist_ok=True)
        with open(p, 'wb') as fh:
            plistlib.dump({'Label': LAUNCH_LABEL, 'ProgramArguments': list(cmd), 'RunAtLoad': True,
                           'WorkingDirectory': os.path.dirname(cmd[-1]), 'ProcessType': 'Interactive'}, fh)
    else:
        try: os.remove(p)
        except OSError: pass
    return autostart_enabled() == bool(on)

def autostart_sync(cmd):
    """開著的話，把 plist 指到現在的位置（資料夾搬走也不失效）。回傳有沒有改"""
    d = _plist()
    if not cmd or not d or d.get('Disabled') or d.get('ProgramArguments') == list(cmd): return False
    return autostart_set(True, cmd)

def desktop_dir(): return os.path.expanduser('~/Desktop')
def shortcut_exists(folder=None): return False
def shortcut_create(cmd, folder=None): return False

def copy_text(s, owner=None):
    """pbcopy 放進剪貼簿（Clawd 關掉後還在）"""
    subprocess.run(['pbcopy'], input=s.encode('utf-8'), env=dict(os.environ, LANG='en_US.UTF-8'), timeout=5, check=True)
    return True
