# -*- coding: utf-8 -*-
"""平台層（Windows）：原本寫在 clawd_pet.pyw 開頭的 Win32 程式碼原封不動搬過來，再加上幾個包裝函式。
函式名稱和 platform_mac.py 一樣，主程式、小屋、選單只透過 pet_platform 呼叫，不直接碰 user32。
（搬家時沒有改任何 Win32 呼叫的參數；新加的包裝函式也只是把原本散在各處的呼叫收進來。）
"""
import ctypes, ctypes.wintypes as wt, os, threading, time
from ctypes import wintypes as _wt

IS_MAC, IS_WIN = False, True
UI_FONT = 'Microsoft JhengHei UI'       # 提示泡泡、原生選單的字型
UI_FONTS = {'zh-CN': 'Microsoft YaHei UI', 'en': 'Segoe UI'}   # 其他語言改用的系統字型（沒列的語言用 UI_FONT）
MENU_BUTTONS = ('3',)                   # 右鍵是 Button-3
HAS_GLOBAL_HOTKEY = True
ALT_NAME = 'Alt'                        # 提示泡泡裡的按鍵名稱
NATIVE_SPRITE = False                   # 本體和塔都是 Tk 視窗，畫面用 open_layered() 直接交給系統（不行才用 -transparentcolor）


try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)      # 高 DPI 螢幕上像素才不會糊
except Exception:
    try: ctypes.windll.user32.SetProcessDPIAware()
    except Exception: pass

user32 = ctypes.windll.user32

# ───────────────────────── Win32 小工具 ─────────────────────────
class POINT(ctypes.Structure): _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]
class RECT(ctypes.Structure): _fields_ = [('l', ctypes.c_long), ('t', ctypes.c_long), ('r', ctypes.c_long), ('b', ctypes.c_long)]
class MONITORINFO(ctypes.Structure): _fields_ = [('cbSize', wt.DWORD), ('rcMonitor', RECT), ('rcWork', RECT), ('dwFlags', wt.DWORD)]
class LASTINPUTINFO(ctypes.Structure): _fields_ = [('cbSize', wt.UINT), ('dwTime', wt.DWORD)]

user32.MonitorFromPoint.argtypes = [POINT, wt.DWORD]; user32.MonitorFromPoint.restype = ctypes.c_void_p
user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]; user32.GetAncestor.restype = ctypes.c_void_p
user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]; user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]; user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
user32.GetAsyncKeyState.restype = ctypes.c_short
try:
    dwmapi = ctypes.windll.dwmapi          # 用來取得視窗真正的邊框、判斷視窗是否被系統隱藏
except Exception:
    dwmapi = None

GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x80000, 0x20, 0x80
WS_EX_NOACTIVATE, WS_EX_APPWINDOW = 0x8000000, 0x40000
HWND_TOPMOST = ctypes.c_void_p(-1)
SWP_FLAGS = 0x1 | 0x2 | 0x10          # NOSIZE | NOMOVE | NOACTIVATE

def cursor():
    p = POINT(); user32.GetCursorPos(ctypes.byref(p)); return p.x, p.y

def key_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)

def last_input_tick():
    # 只知道「最後一次有輸入的時間」（用來判斷你離開多久），不會讀到按了哪個鍵
    li = LASTINPUTINFO(); li.cbSize = ctypes.sizeof(li); user32.GetLastInputInfo(ctypes.byref(li)); return li.dwTime

def work_area(x, y):
    hm = user32.MonitorFromPoint(POINT(int(x), int(y)), 2)
    mi = MONITORINFO(); mi.cbSize = ctypes.sizeof(mi)
    user32.GetMonitorInfoW(hm, ctypes.byref(mi))
    r = mi.rcWork; return r.l, r.t, r.r, r.b

MONITORENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(RECT), ctypes.c_void_p)
user32.EnumDisplayMonitors.argtypes = [ctypes.c_void_p, ctypes.c_void_p, MONITORENUMPROC, ctypes.c_void_p]

def monitor_areas():
    """所有螢幕的工作區（扣掉工作列），由左到右：[(左, 上, 右, 下)]。「下」就是那個螢幕的地板"""
    out = []
    def cb(hm, hdc, rc, d):
        mi = MONITORINFO(); mi.cbSize = ctypes.sizeof(mi)
        if user32.GetMonitorInfoW(hm, ctypes.byref(mi)):
            r = mi.rcWork; out.append((r.l, r.t, r.r, r.b))
        return 1
    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), None)
    return sorted(out)

user32.GetForegroundWindow.restype = ctypes.c_void_p
user32.GetShellWindow.restype = ctypes.c_void_p
user32.GetDesktopWindow.restype = ctypes.c_void_p
user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, wt.DWORD]; user32.MonitorFromWindow.restype = ctypes.c_void_p

def fullscreen_app(own=None):
    """前景是全螢幕程式（遊戲、影片）嗎？是的話 Clawd 先躲起來。"""
    h = user32.GetForegroundWindow()
    if not h or h == own or h in (user32.GetShellWindow(), user32.GetDesktopWindow()): return False
    buf = ctypes.create_unicode_buffer(64); user32.GetClassNameW(h, buf, 64)
    if buf.value in ('Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd'): return False
    r = RECT(); user32.GetWindowRect(h, ctypes.byref(r))
    mi = MONITORINFO(); mi.cbSize = ctypes.sizeof(mi)
    user32.GetMonitorInfoW(user32.MonitorFromWindow(h, 2), ctypes.byref(mi))
    m = mi.rcMonitor
    return r.l <= m.l and r.t <= m.t and r.r >= m.r and r.b >= m.b

# ── 切換鍵（預設 F9）──
# 用 RegisterHotKey 註冊成系統熱鍵：按下去只有 Clawd 收到，不會同時觸發你正在用的程式。
# Clawd 躲起來（全螢幕遊戲）時會暫時取消註冊，把這個鍵還給遊戲。
WM_HOTKEY, WM_QUIT, WM_APP = 0x0312, 0x0012, 0x8000
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), ctypes.c_void_p, wt.UINT, wt.UINT]
user32.RegisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.UINT, wt.UINT]
user32.UnregisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]

def parse_fkey(name):
    try:
        n = int(str(name).upper().lstrip('F'))
        if 1 <= n <= 24: return 0x6F + n
    except Exception: pass
    return 0x78   # F9

class HotkeyThread(threading.Thread):
    def __init__(self, vk):
        super().__init__(daemon=True)
        self.vk, self.tid, self.ok, self.pressed = vk, None, None, False
        self.ready = threading.Event(); self.on_hit = None

    def run(self):
        self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
        msg, reg = wt.MSG(), False
        def setreg(on):
            nonlocal reg
            if on and not reg:
                reg = bool(user32.RegisterHotKey(None, 1, 0x4000, self.vk)); self.ok = reg   # 0x4000 = 按住不連發
            elif not on and reg:
                user32.UnregisterHotKey(None, 1); reg = False
        setreg(True); self.ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self.pressed = True
                if self.on_hit: self.on_hit()
            elif msg.message == WM_APP + 1: setreg(True)
            elif msg.message == WM_APP + 2: setreg(False)
        setreg(False)

    def enable(self, on):
        if self.tid: user32.PostThreadMessageW(self.tid, WM_APP + (1 if on else 2), 0, 0)

    def stop(self):
        if self.tid: user32.PostThreadMessageW(self.tid, WM_QUIT, 0, 0)

class ComboHotkeys:
    """Ctrl+Alt+字母（C／Q／H）：Windows 用 GetAsyncKeyState 輪詢就讀得到（不用權限），這裡不註冊；
    take() 一律回傳 None，主程式照原本的方式輪詢（Mac 版是真的全域熱鍵）"""
    def __init__(self, vks, plain=False): pass
    def take(self, vk): return None
    def stop(self): pass

def simulate_combo(vk, plain=False):
    """自我測試用（Mac 才有）：Windows 的 Ctrl+Alt 組合鍵是輪詢，不模擬，回傳 False"""
    return False

# ── 視窗平台：把看得到的視窗上緣當成可以站的地方 ──
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
for _fn in ('IsWindowVisible', 'IsIconic', 'IsZoomed', 'GetWindowTextLengthW', 'IsWindow'):
    getattr(user32, _fn).argtypes = [ctypes.c_void_p]
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
if dwmapi:
    dwmapi.DwmGetWindowAttribute.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD]
MY_PID = os.getpid()
NOT_PLATFORM = ('Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd')

def win_rect(h):
    """視窗真正看得到的範圍（不含 Windows 11 看不見的陰影邊框）"""
    r = RECT()
    if dwmapi and dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
        return (r.l, r.t, r.r, r.b)
    if user32.GetWindowRect(h, ctypes.byref(r)): return (r.l, r.t, r.r, r.b)
    return None

def window_ok(h):
    return bool(user32.IsWindow(h) and user32.IsWindowVisible(h) and not user32.IsIconic(h) and not user32.IsZoomed(h))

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
    """由上到下（Z 順序）列出視窗，回傳 [(hwnd, 上緣y, 左x, 右x)]，被前面視窗蓋住的部分會扣掉"""
    wins = []
    def cb(h, _):
        try:
            if not user32.IsWindowVisible(h) or user32.IsIconic(h): return True
            pid = wt.DWORD(); user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value == MY_PID: return True                      # 自己（Clawd、提示泡泡、選單）
            if user32.GetWindowLongPtrW(h, GWL_EXSTYLE) & WS_EX_TOOLWINDOW: return True
            if user32.GetWindowTextLengthW(h) == 0: return True      # 沒標題的多半是隱形的系統視窗
            if dwmapi:
                cl = ctypes.c_int(0)
                if dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cl), 4) == 0 and cl.value: return True
            buf = ctypes.create_unicode_buffer(64); user32.GetClassNameW(h, buf, 64)
            if buf.value in NOT_PLATFORM: return True
            rc = win_rect(h)
            if rc and rc[2] - rc[0] > 0 and rc[3] - rc[1] > 0: wins.append((h, rc, bool(user32.IsZoomed(h))))
        except Exception:
            pass
        return True
    user32.EnumWindows(WNDENUMPROC(cb), 0)
    plats, above, mons = [], [], monitor_areas()
    for h, (l, t, r, b), zoomed in wins:
        if not zoomed and r - l >= min_w and b - t >= 60:
            wl, wtop, wr, wb = work_area((l + r) // 2, t + 5)
            if t - headroom >= wtop and t < wb - 20:                 # 上面要有空間站，也不能在工作列裡
                segs = _on_screens(l + 6, r - 6, t, mons)
                for al, at, ar, ab in above:
                    if at < t and ab > t - 24: segs = _subtract(segs, al, ar)
                for a, bb in segs:
                    if bb - a >= min_w: plats.append((h, t, a, bb))
        above.append((l, t, r, b))
    return plats

# ───────────────────────── 像素選單、小屋用（原本在 pixel_ui.py／clawd_house.py） ─────────────────────────
_mu = ctypes.WinDLL('user32')            # 自己的實例，設 argtypes 不影響上面共用的 windll.user32
_mu.GetCursorPos.argtypes = [ctypes.c_void_p]
_mu.GetAsyncKeyState.argtypes = [ctypes.c_int]; _mu.GetAsyncKeyState.restype = ctypes.c_short
_mu.GetForegroundWindow.restype = ctypes.c_void_p
_mu.SetForegroundWindow.argtypes = [ctypes.c_void_p]
_mu.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]; _mu.GetAncestor.restype = ctypes.c_void_p
_mu.MonitorFromPoint.argtypes = [_wt.POINT, _wt.DWORD]; _mu.MonitorFromPoint.restype = _wt.HMONITOR
_mu.GetMonitorInfoW.argtypes = [_wt.HMONITOR, ctypes.c_void_p]
_mu.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_mu.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
_mu.SetWindowLongPtrW.restype = ctypes.c_ssize_t
_mu.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
_msh = ctypes.WinDLL('shcore')
_msh.GetDpiForMonitor.argtypes = [_wt.HMONITOR, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]

def monitor_at(x, y):
    """(工作區 (l, t, r, b), DPI)：游標所在的螢幕"""
    mon = _mu.MonitorFromPoint(_wt.POINT(int(x), int(y)), 2)          # MONITOR_DEFAULTTONEAREST
    mi = (ctypes.c_long * 10)(40); _mu.GetMonitorInfoW(mon, mi)
    dx, dy = _wt.UINT(96), _wt.UINT(96)
    try: _msh.GetDpiForMonitor(mon, 0, ctypes.byref(dx), ctypes.byref(dy))
    except Exception: pass
    return (mi[5], mi[6], mi[7], mi[8]), dx.value

def primary_dpi():
    """主螢幕的 DPI（小屋的倍率照它算）"""
    dx, dy = _wt.UINT(96), _wt.UINT(96)
    prim = _mu.MonitorFromPoint(_wt.POINT(0, 0), 1)        # MONITOR_DEFAULTTOPRIMARY
    _msh.GetDpiForMonitor(prim, 0, ctypes.byref(dx), ctypes.byref(dy))
    return dx.value

def buttons_down():
    """左／右／中鍵現在有沒有按著（不分是哪個視窗收到）"""
    return any(_mu.GetAsyncKeyState(vk) & 0x8000 for vk in (1, 2, 4))

def system_dpi():
    return user32.GetDpiForSystem() or 96

# ───────────────────────── 語言 ─────────────────────────
def system_lang():
    """Windows 的顯示語言（例如 'zh-TW'、'zh-HK'、'en-US'）；i18n.normalize 再對到我們有的語言"""
    k = ctypes.windll.kernel32
    lid = k.GetUserDefaultUILanguage()
    buf = ctypes.create_unicode_buffer(85)                  # LOCALE_NAME_MAX_LENGTH
    if k.LCIDToLocaleName(lid, buf, 85, 0): return buf.value
    return ''

def ui_font(lang):
    """提示泡泡、原生選單用的系統字型（簡中用雅黑、英文用 Segoe UI，避免缺字或字形不對）"""
    return UI_FONTS.get(lang, UI_FONT)

# ───────────────────────── Tk 視窗 ─────────────────────────
def make_transparent(win, canvas, key):
    """畫成透明色 key 的地方變透明、點擊穿透（視窗和畫布的背景本來就填 key）。key='' 是取消。
    Tk 設這個（和 -alpha）都會叫 SetLayeredWindowAttributes，所以用 open_layered() 的視窗之後不能再碰，要先換回 Tk 圖片"""
    win.attributes('-transparentcolor', key)

def photo_from_ppm(tk, master, ppm, key):
    return tk.PhotoImage(master=master, data=ppm, format='PPM')

def window_handle(widget):
    """Tk 元件所在的頂層視窗 HWND（GA_ROOT）"""
    return user32.GetAncestor(widget.winfo_id(), 2)

def frame_handle(win):
    return int(win.wm_frame(), 16)

def setup_app(): pass

def set_floating(win, level=3): pass

def set_pet_style(h, clickthrough):
    """本體：不上工作列、不搶焦點、置頂；跟隨模式時點擊穿透"""
    ex = user32.GetWindowLongPtrW(h, GWL_EXSTYLE)
    ex = (ex | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE) & ~WS_EX_APPWINDOW
    ex = ex | WS_EX_TRANSPARENT if clickthrough else ex & ~WS_EX_TRANSPARENT
    user32.SetWindowLongPtrW(h, GWL_EXSTYLE, ex)
    user32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0, SWP_FLAGS | 0x20)

def setup_tower(win, h):
    """塔：點擊一律穿過（不擋到本體和你的視窗），套用樣式並隱藏"""
    ex = user32.GetWindowLongPtrW(h, GWL_EXSTYLE)
    ex = (ex | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT) & ~WS_EX_APPWINDOW
    user32.SetWindowLongPtrW(h, GWL_EXSTYLE, ex)
    user32.SetWindowPos(h, None, 0, 0, 0, 0, 0x1 | 0x2 | 0x4 | 0x10 | 0x20 | 0x80)

def keep_on_top(h):
    user32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0, SWP_FLAGS)

def move_window(win, h, x, y):
    """直接叫 Windows 移視窗，比 tkinter 的 geometry 快很多"""
    user32.SetWindowPos(h, None, x, y, 0, 0, 0x1 | 0x4 | 0x10)

def show_window(win, h, x, y):
    user32.SetWindowPos(h, HWND_TOPMOST, x, y, 0, 0, 0x1 | 0x10 | 0x40)   # SWP_SHOWWINDOW，不搶焦點

def hide_window(win, h):
    user32.SetWindowPos(h, None, 0, 0, 0, 0, 0x1 | 0x2 | 0x4 | 0x10 | 0x80)   # SWP_HIDEWINDOW

def focus_window(h):
    user32.SetForegroundWindow(h)

# ── 本體和塔的畫面：直接交點陣圖給系統（UpdateLayeredWindow） ──
LAYERED_GIVE_UP = 1.0                   # 連續幾秒交不出去就放棄，主程式改用 Tk 圖片（見 Layered.broken）
_u32, _g32 = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')      # 自己的一份，型別宣告不影響別處
_u32.UpdateLayeredWindow.argtypes = [ctypes.c_void_p] * 6 + [wt.DWORD, ctypes.c_void_p, wt.DWORD]
_g32.CreateCompatibleDC.restype = _g32.SelectObject.restype = _g32.CreateDIBSection.restype = ctypes.c_void_p
_g32.CreateCompatibleDC.argtypes = _g32.DeleteDC.argtypes = _g32.DeleteObject.argtypes = [ctypes.c_void_p]
_g32.SelectObject.argtypes = [ctypes.c_void_p] * 2
# 下面幾個只有自我測試用（window_pixels、window_at、screen_pixel、gdi_objects）
_u32.GetDC.restype = _g32.CreateCompatibleBitmap.restype = _mu.WindowFromPoint.restype = ctypes.c_void_p
_u32.GetDC.argtypes = [ctypes.c_void_p]; _u32.ReleaseDC.argtypes = [ctypes.c_void_p] * 2; _mu.WindowFromPoint.argtypes = [_wt.POINT]
_u32.PrintWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.UINT]; _u32.GetGuiResources.argtypes = [ctypes.c_void_p, wt.DWORD]
_g32.GetPixel.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]; _g32.GetPixel.restype = wt.DWORD
_g32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
_g32.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]
_g32.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD]

class Layered:
    """把 BGRA 點陣圖和位置一次交給系統，不經過 Tk 的圖片、重畫和透明色比對。視窗還是 Tk 的，滑鼠事件照樣由 Tk 收；
    alpha 0 的地方看不見、點擊穿透，其他一律 alpha 255（不要有半透明）。系統會記住交過的圖，移動、藏起來再顯示都不用重交。
    同一個視窗不能再設 -transparentcolor／-alpha（SetLayeredWindowAttributes），設了之後 present() 會失敗"""
    def __init__(self, h):
        self.h, self.dc, self.bmp, self.size, self.view = h, _g32.CreateCompatibleDC(None), None, None, None
        self.dirty = self.shown = False; self.bad = None    # 有新的圖還沒交、至少成功交過一次、從什麼時候開始交不出去
        if not self.dc: raise OSError('CreateCompatibleDC')
        self.pos, self.sz, self.zero = POINT(), POINT(), POINT(0, 0)
        self.blend = (ctypes.c_ubyte * 4)(0, 0, 255, 1)     # BLENDFUNCTION：AC_SRC_OVER、整張 255、照每個像素的 alpha
        self.refs = [ctypes.byref(o) for o in (self.pos, self.sz, self.zero, self.blend)]
        ex = user32.GetWindowLongPtrW(h, GWL_EXSTYLE)       # LAYERED 清掉再設一次：之前用過透明色的話，這樣才能改交點陣圖
        user32.SetWindowLongPtrW(h, GWL_EXSTYLE, ex & ~WS_EX_LAYERED); user32.SetWindowLongPtrW(h, GWL_EXSTYLE, ex | WS_EX_LAYERED)

    def draw(self, w, h, bgra):
        """換一張 w×h 的圖（由上到下，每像素 4 bytes）。present() 才會真的顯示"""
        self.dirty = True
        if self.size != (w, h) and not self._resize(w, h): return
        self.view[:] = bgra

    def _resize(self, w, h):
        head = (wt.DWORD * 10)(40, w, -h & 0xFFFFFFFF, 1 | 32 << 16)      # BITMAPINFOHEADER：高度是負的＝第一列在最上面、32 位元
        bits = ctypes.c_void_p(); bmp = _g32.CreateDIBSection(None, head, 0, ctypes.byref(bits), None, 0)
        if not bmp: self.size = None; return False                        # 記憶體不夠之類的：present() 會回報失敗
        old = _g32.SelectObject(self.dc, bmp)
        if self.bmp: _g32.DeleteObject(self.bmp)
        else: self.stock = old                                            # DC 原本的那張，close() 要還回去
        self.bmp, self.size = bmp, (w, h); self.sz.x, self.sz.y = w, h
        self.view = memoryview((ctypes.c_ubyte * (w * h * 4)).from_address(bits.value)).cast('B')
        return True

    def present(self, x, y, full=False):
        """顯示在螢幕 (x, y)：有新圖就連圖一起換，沒有就只移動（便宜很多）。full＝沒有新圖也整張重交。回傳成功嗎"""
        self.pos.x, self.pos.y = x, y; p, s, z, b = self.refs
        if self.dirty or full:
            if not (self.size or self.dirty): return True                 # 還沒畫過，沒有東西好交
            ok = self.size and _u32.UpdateLayeredWindow(self.h, None, p, s, self.dc, z, 0, b, 2)      # ULW_ALPHA；size 是 None＝圖建不起來
            if ok: self.dirty = False; self.shown = True
        else: ok = _u32.UpdateLayeredWindow(self.h, None, p, None, None, None, 0, None, 0)
        if ok: self.bad = None
        elif self.bad is None: self.bad = time.perf_counter()
        return bool(ok)

    def broken(self):
        """交不出去時該放棄了嗎：從來沒成功過就馬上放棄；成功過的先留著舊畫面每格重試，連續失敗 LAYERED_GIVE_UP 秒才放棄"""
        return self.bad is not None and (not self.shown or time.perf_counter() - self.bad > LAYERED_GIVE_UP)

    def close(self):
        self.view = self.size = None
        if self.bmp: _g32.SelectObject(self.dc, self.stock); _g32.DeleteObject(self.bmp); self.bmp = None
        if self.dc: _g32.DeleteDC(self.dc); self.dc = None

def open_layered(h):
    """視窗 h 改成直接交點陣圖；不能用就回傳 None，主程式會改用 Tk 圖片＋透明色。環境變數 CLAWD_TK_IMAGE=1 可以強迫不用（測退路）"""
    if os.environ.get('CLAWD_TK_IMAGE'): return None
    try: return Layered(h)
    except Exception: return None

def tool_window(h):
    _mu.SetWindowLongPtrW(h, -20, _mu.GetWindowLongPtrW(h, -20) | 0x80)   # WS_EX_TOOLWINDOW

def app_window(h):
    """主程式的視窗是 WS_EX_TOOLWINDOW（不上工作列）；小屋要明確設成 APPWINDOW 才會出現在工作列"""
    ex = _mu.GetWindowLongPtrW(h, GWL_EXSTYLE)
    _mu.SetWindowLongPtrW(h, GWL_EXSTYLE, (ex | WS_EX_APPWINDOW) & ~WS_EX_TOOLWINDOW)

def is_foreground(h):
    """前景視窗還是 h 那一個（同一個頂層）嗎"""
    fg = _mu.GetForegroundWindow()
    return not (fg and _mu.GetAncestor(fg, 2) != _mu.GetAncestor(h, 2))   # GA_ROOT

_period = False
def timer_begin():
    """用 Tk 的 after 排程時才需要：系統計時器調成 1ms，不然會卡在約 64 FPS"""
    global _period
    if not _period: _period = True; ctypes.windll.winmm.timeBeginPeriod(1)

def timer_end():
    global _period
    if _period: _period = False; ctypes.windll.winmm.timeEndPeriod(1)

class FrameTimer:
    """高解析度等待計時器（Windows 10 1803 起）：不用 timeBeginPeriod 也準到約 0.5 ms；wait() 一直睡到時間到或有視窗訊息，
    不會像 Tk 的 after 那樣在最後不到 1 ms 時空轉（Tcl 把等待時間捨去成 0 ms 一直重問）"""
    def __init__(self):
        k = self.k = ctypes.WinDLL('kernel32'); self.u = ctypes.WinDLL('user32')
        k.CreateWaitableTimerExW.restype = ctypes.c_void_p
        k.CreateWaitableTimerExW.argtypes = [ctypes.c_void_p, wt.LPCWSTR, wt.DWORD, wt.DWORD]
        k.SetWaitableTimer.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.LONG, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL]
        self.u.MsgWaitForMultipleObjectsEx.argtypes = [wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.DWORD]
        self.h = k.CreateWaitableTimerExW(None, None, 2, 0x1F0003)      # CREATE_WAITABLE_TIMER_HIGH_RESOLUTION
        self.ok = bool(self.h); self.arr = (ctypes.c_void_p * 1)(self.h); self.due = ctypes.c_longlong(0); self.ref = ctypes.byref(self.due)
    def arm(self, sec):
        self.due.value = -max(1, int(sec * 1e7)); self.k.SetWaitableTimer(self.h, self.ref, 0, None, None, False)
    def wake(self):
        """馬上跑下一格（別的執行緒也能叫）"""
        self.k.SetWaitableTimer(self.h, ctypes.byref(ctypes.c_longlong(-1)), 0, None, None, False)
    def wait(self, ms=0xFFFFFFFF):
        """True = 該跑下一格了"""
        return self.u.MsgWaitForMultipleObjectsEx(1, self.arr, ms, 0x4FF, 4) == 0     # QS_ALLINPUT, MWMO_INPUTAVAILABLE

class _DwmTiming(ctypes.Structure):
    """DWM_TIMING_INFO：只用前面幾欄，後面的（全是影格計數）留空間就好"""
    _pack_ = 1
    _fields_ = [('cbSize', wt.UINT), ('rateRefresh', wt.UINT * 2), ('qpcRefreshPeriod', ctypes.c_ulonglong), ('rateCompose', wt.UINT * 2),
                ('qpcVBlank', ctypes.c_ulonglong), ('rest', ctypes.c_ubyte * 256)]

_qpf = ctypes.c_longlong(); ctypes.windll.kernel32.QueryPerformanceFrequency(ctypes.byref(_qpf))
def vblank():
    """(最近一次螢幕更新的時間, 每次間隔)，單位秒、和 time.perf_counter() 同一個時鐘；問不到就 None。多螢幕時是主螢幕的"""
    t = _DwmTiming(); t.cbSize = ctypes.sizeof(t)
    if dwmapi is None or dwmapi.DwmGetCompositionTimingInfo(None, ctypes.byref(t)) != 0: return None
    T = t.qpcRefreshPeriod / _qpf.value
    return (t.qpcVBlank / _qpf.value, T) if 0.001 < T < 0.05 else None

def window_pixels(h, w, height):
    """自我測試用：視窗 h 現在真正顯示的內容（每像素 3 bytes RGB，透明的地方是黑色），被別的視窗擋住也看得到。抓不到回傳 None"""
    dwmapi.DwmFlush(); dwmapi.DwmFlush()                    # 剛換的圖要等桌面更新過才抓得到
    scr = _u32.GetDC(None); dc = _g32.CreateCompatibleDC(scr); bmp = _g32.CreateCompatibleBitmap(scr, w, height); old = _g32.SelectObject(dc, bmp)
    ok = _u32.PrintWindow(h, dc, 2)                          # PW_RENDERFULLCONTENT
    _g32.SelectObject(dc, old)
    head = (wt.DWORD * 10)(40, w, -height & 0xFFFFFFFF, 1 | 32 << 16); buf = ctypes.create_string_buffer(w * height * 4)
    ok = ok and _g32.GetDIBits(dc, bmp, 0, height, buf, head, 0)
    _g32.DeleteObject(bmp); _g32.DeleteDC(dc); _u32.ReleaseDC(None, scr)
    if not ok: return None
    px = bytearray(w * height * 3); px[0::3], px[1::3], px[2::3] = buf.raw[2::4], buf.raw[1::4], buf.raw[0::4]
    return bytes(px)

def window_at(x, y):
    """自我測試用：滑鼠點在螢幕 (x, y) 會點到的頂層視窗"""
    return user32.GetAncestor(_mu.WindowFromPoint(_wt.POINT(int(x), int(y))), 2)

def screen_pixel(x, y):
    """自我測試用：螢幕 (x, y) 現在看到的顏色（3 bytes RGB），和後面的東西混過之後的結果"""
    scr = _u32.GetDC(None); c = _g32.GetPixel(scr, int(x), int(y)); _u32.ReleaseDC(None, scr)
    return (c & 0xFFFFFF).to_bytes(3, 'little')

def gdi_objects():
    """自我測試用：這個程序現在佔用幾個 GDI 物件（DC、點陣圖…），檢查有沒有洩漏"""
    return _u32.GetGuiResources(ctypes.c_void_p(-1), 0)       # -1＝自己這個程序

def simulate_key(vk):
    """自我測試用：模擬按一下 vk"""
    user32.keybd_event(vk, 0, 0, 0); user32.keybd_event(vk, 0, 2, 0)
    return True

# ── 效能量測、電源（--selftest 的效能數字、拔掉電源時自動省電） ──
class _FILETIME(ctypes.Structure): _fields_ = [('lo', wt.DWORD), ('hi', wt.DWORD)]
class _POWER_STATUS(ctypes.Structure):
    _fields_ = [('ACLineStatus', ctypes.c_ubyte), ('BatteryFlag', ctypes.c_ubyte), ('BatteryLifePercent', ctypes.c_ubyte),
                ('SystemStatusFlag', ctypes.c_ubyte), ('BatteryLifeTime', wt.DWORD), ('BatteryFullLifeTime', wt.DWORD)]
_k32 = ctypes.windll.kernel32
_k32.GetCurrentProcess.restype = ctypes.c_void_p
_k32.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(_FILETIME)] * 4

def cpu_time():
    """這個程序到目前為止用掉的 CPU 秒數（使用者＋核心，所有執行緒；GetProcessTimes）"""
    c, e, k, u = _FILETIME(), _FILETIME(), _FILETIME(), _FILETIME()
    if not _k32.GetProcessTimes(_k32.GetCurrentProcess(), ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
        import time; return time.process_time()
    return (((k.hi << 32) | k.lo) + ((u.hi << 32) | u.lo)) / 1e7     # 單位是 100 ns

def on_battery():
    """拔掉電源、用電池在跑嗎：True／False；問不到（桌機、沒電池、API 失敗）是 None＝當作插著電"""
    s = _POWER_STATUS()
    if not _k32.GetSystemPowerStatus(ctypes.byref(s)): return None
    if s.BatteryFlag == 128 or s.ACLineStatus == 255: return None    # 128＝沒有電池；255＝不知道
    return s.ACLineStatus == 0

def open_path(path):
    """用系統預設的程式打開檔案或資料夾（出錯泡泡的「打開紀錄」用）"""
    os.startfile(path)

_single = None
def single_instance():
    """同時只能有一隻（exe 和 .bat 都能開，避免不小心開出兩隻、搶 F9）。已經有一隻在跑回傳 False"""
    global _single
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    _single = k32.CreateMutexW(None, False, 'Local\\ClawdDesktopPet')
    return k32.GetLastError() != 183     # ERROR_ALREADY_EXISTS：已經有一隻在跑了

# ───────────────────────── 開機自動啟動、桌面捷徑、剪貼簿（小屋「系統」頁和首次詢問用） ─────────────────────────
# 只有打包版（Clawd.exe）提供：.pyw 版要靠 pythonw 和這台電腦的 Python，放進開機啟動很容易壞掉，launch_cmd 回傳 None
import subprocess, sys
STARTUP_NAME = 'Clawd'                  # 登錄檔 Run 裡那筆值的名字
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
APPROVED_KEY = r'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'   # 工作管理員「啟動應用程式」的開關
SHORTCUT_NAME = 'Clawd'                 # 桌面捷徑的檔名（Clawd.lnk）
HAS_SHORTCUT = True

def launch_cmd(script=None):
    """開機啟動、捷徑要執行的東西（清單：程式＋參數）。Windows 只有打包版有，.pyw 版回傳 None"""
    return [sys.executable] if getattr(sys, 'frozen', False) else None

def _cmdline(cmd): return ' '.join(f'"{a}"' for a in cmd)   # 每段加引號（路徑有空白也不會斷掉）

def _reg_get(key, name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k: return winreg.QueryValueEx(k, name)[0]
    except OSError: return None

def _reg_del(key, name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k: winreg.DeleteValue(k, name)
    except OSError: pass

def _reg_set(key, name, value):
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)

def autostart_enabled():
    """照系統現在的設定（不看 settings.json）：Run 有這筆，而且沒有在工作管理員被停用（StartupApproved 第一個位元組是單數＝停用）"""
    if not _reg_get(RUN_KEY, STARTUP_NAME): return False
    flag = _reg_get(APPROVED_KEY, STARTUP_NAME)
    return not (isinstance(flag, bytes) and flag and flag[0] & 1)

def autostart_set(on, cmd):
    """打開＝寫入 Run（並清掉工作管理員的停用記號）；關掉＝刪掉。回傳設定後系統的狀態是不是如願"""
    if on:
        if not cmd: return False
        _reg_set(RUN_KEY, STARTUP_NAME, _cmdline(cmd))
    else:
        _reg_del(RUN_KEY, STARTUP_NAME)
    _reg_del(APPROVED_KEY, STARTUP_NAME)
    return autostart_enabled() == bool(on)

def autostart_sync(cmd):
    """開著的話，把登錄值改成現在這個 exe 的位置（資料夾搬走、或指到別的 Clawd 也會更新）。回傳有沒有改"""
    if not cmd or not autostart_enabled(): return False
    want = _cmdline(cmd)
    if os.path.normcase(str(_reg_get(RUN_KEY, STARTUP_NAME))) == os.path.normcase(want): return False
    _reg_set(RUN_KEY, STARTUP_NAME, want)
    return True

class _GUID(ctypes.Structure):
    _fields_ = [('a', ctypes.c_uint32), ('b', ctypes.c_uint16), ('c', ctypes.c_uint16), ('d', ctypes.c_ubyte * 8)]

def desktop_dir():
    """桌面資料夾：問系統（SHGetKnownFolderPath），OneDrive 備份的桌面、改過位置、中文路徑都對"""
    try:
        sh, ole = ctypes.WinDLL('shell32'), ctypes.WinDLL('ole32')
        sh.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(_GUID), wt.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        sh.SHGetKnownFolderPath.restype = ctypes.c_long
        ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        fid = _GUID(0xB4BFCC3A, 0xDB2C, 0x424C, (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41))   # FOLDERID_Desktop
        p = ctypes.c_void_p()
        if sh.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(p)) == 0 and p.value:
            try: return ctypes.wstring_at(p.value)
            finally: ole.CoTaskMemFree(p)
    except Exception: pass
    return os.path.join(os.path.expanduser('~'), 'Desktop')

def shortcut_path(folder=None): return os.path.join(folder or desktop_dir(), SHORTCUT_NAME + '.lnk')

def shortcut_exists(folder=None): return os.path.exists(shortcut_path(folder))

# 路徑都用環境變數傳給 PowerShell（不拼進指令字串：引號、中文、空白都不會出事）
_PS_LNK = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:CLAWD_LNK); "
           "$s.TargetPath = $env:CLAWD_TARGET; $s.Arguments = $env:CLAWD_ARGS; $s.WorkingDirectory = $env:CLAWD_DIR; "
           "$s.IconLocation = $env:CLAWD_TARGET + ',0'; $s.Save()")

def shortcut_create(cmd, folder=None):
    """用 PowerShell 的 WScript.Shell 建 .lnk（不閃黑框；要一兩秒，請在背景執行緒呼叫）。回傳捷徑有沒有建好"""
    if not cmd: return False
    path = shortcut_path(folder)
    env = dict(os.environ, CLAWD_LNK=path, CLAWD_TARGET=cmd[0], CLAWD_ARGS=_cmdline(cmd[1:]), CLAWD_DIR=os.path.dirname(cmd[0]))
    ps = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    subprocess.run([ps if os.path.exists(ps) else 'powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                    '-Command', _PS_LNK], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   creationflags=0x08000000, timeout=30)          # CREATE_NO_WINDOW
    return os.path.exists(path)

_cb_u, _cb_k = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
_cb_u.OpenClipboard.argtypes = [ctypes.c_void_p]
_cb_u.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]; _cb_u.SetClipboardData.restype = ctypes.c_void_p
_cb_k.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]; _cb_k.GlobalAlloc.restype = ctypes.c_void_p
_cb_k.GlobalLock.argtypes = [ctypes.c_void_p]; _cb_k.GlobalLock.restype = ctypes.c_void_p
_cb_k.GlobalUnlock.argtypes = [ctypes.c_void_p]
_cb_k.GlobalFree.argtypes = [ctypes.c_void_p]; _cb_k.GlobalFree.restype = ctypes.c_void_p

def copy_text(s, owner=None):
    """放進剪貼簿。直接交資料給 Windows（不是 Tk 的延遲提供），Clawd 關掉之後還貼得出來。owner＝我們的某個視窗 HWND"""
    data = (s.replace('\r\n', '\n').replace('\n', '\r\n') + '\0').encode('utf-16-le')
    if not _cb_u.OpenClipboard(owner): return False
    try:
        _cb_u.EmptyClipboard()
        h = _cb_k.GlobalAlloc(0x0002, len(data))                 # GMEM_MOVEABLE
        if not h: return False
        p = _cb_k.GlobalLock(h); ctypes.memmove(p, data, len(data)); _cb_k.GlobalUnlock(h)
        if not _cb_u.SetClipboardData(13, h):                    # CF_UNICODETEXT；成功後記憶體歸系統管
            _cb_k.GlobalFree(h); return False
        return True
    finally:
        _cb_u.CloseClipboard()
