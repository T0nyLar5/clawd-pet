# Mac 移植：給接手的人（和你的 Claude）

這隻 Clawd 目前只能在 **Windows 10／11** 跑。原作者沒有 Mac，所以 Mac 版交給你改、你測。這份文件說明哪些地方綁死在 Windows、哪些可以直接沿用，還有原作者希望保留的東西。

## 目前進度（2026-12-16，Mac 第一版）
建議順序的第 1～3 步做完了，第 4 步做了一部分。Windows 那邊的 Win32 程式碼只是搬家，呼叫的參數沒改；**原作者請在 Windows 上跑一次 `python src\clawd_pet.pyw --selftest` 確認沒壞**（Mac 這邊沒辦法測 Windows）。

### 在 Mac 上怎麼開
- 雙擊 `啟動Clawd.command`：它會找一個 Tk 8.6 以上的 Python 來跑 `clawd_pet.pyw`。
- 需要 **Tk 8.6 以上**的 Python：`brew install python-tk`（Homebrew 的 Python 本身不含 tkinter，要另外裝這個）。系統內建的 `/usr/bin/python3` 是 Tk 8.5，Clawd 會動，但小屋會是一片空白（程式會在 `error.log` 留一行提醒）。
- 測試：`python3 src/clawd_pet.pyw --selftest`（Mac 上實測 0 錯誤；開一個沒放到最大的視窗再跑，才會測到「站在視窗上」）。
- 不需要任何系統權限（不用「螢幕錄製」、「輔助使用」）。

### 做法
- 平台層：`pet_platform.py` 依系統選 `platform_win.py` 或 `platform_mac.py`，兩邊函式名稱一樣。主程式、`pixel_ui.py`、`clawd_house.py` 不再直接碰 `user32`。
- Mac 版一樣**只用內建的 tkinter + ctypes**（沒有 pyobjc）：CoreGraphics 拿游標、滑鼠鍵、閒置時間、所有視窗的位置；Objective-C runtime 拿螢幕工作區（`NSScreen.visibleFrame`，扣掉選單列和 Dock）、設定視窗。座標全部換成和 Windows 一樣的「左上角原點、y 往下」。
- **本體和塔不用 Tk 畫**：Tk 9.0.3 在 Mac 上的透明視窗（`-transparent` + `systemTransparent`）實測透明的地方會畫成黑底，試了好幾種設定都一樣。所以改成 `platform_mac.Sprite`：一個原生的 NSPanel（無邊框、不會搶前景、透明背景），裡面的 CALayer 直接顯示 1 倍大的 RGBA 小圖，用最近鄰放大，Retina 上一樣銳利。
- Sprite 收不到 Tk 事件，所以滑鼠改成每格輪詢（`App.sprite_mouse`）：游標在 Clawd 的像素上（含旁邊 1 格）才接收點擊，其他地方點擊穿透；按下、拖曳、放開、右鍵照樣呼叫原本的 `on_press`／`on_motion`／`on_release`／`on_menu`。
- 右鍵的像素選單（`pixel_ui.PixelMenu`）也畫在 Sprite（層級是選單層，永遠在 Clawd 上面），畫法和選單邏輯和 Windows 版完全一樣；滑鼠（移過去、在選項上放開）和方向鍵／Enter／Esc 改成每 16ms 輪詢（`PixelMenu._mac_poll`）。選單蓋在 Clawd 身上時，點下去算點選單。
- 地板是 Dock 的上緣（Dock 自動隱藏時就是螢幕底部）。站在視窗上用 `CGWindowListCopyWindowInfo` 的視窗位置，不讀標題，所以不用權限。
- 只能開一隻：暫存資料夾裡的 `clawd_pet.lock` 用 `fcntl.flock` 鎖住。
- Clawd 不會出現在 Dock 和 Cmd+Tab（Accessory App），每個桌面（Space）都看得到。
- 語言：`system_lang()` 用 `[NSLocale preferredLanguages]` 的第一個（例如 `zh-Hant-TW`），拿不到就看 `LANG`；系統選單和提示泡泡的字型照語言換（`UI_FONTS`：蘋方 TC／SC、Helvetica Neue）。**還沒在 Mac 上實測**（見[多語言](17-多語言.md)）。
- 插件：狀態檔在 Mac 是 `~/.clawd_cc.json`（Windows 不變，還是 `%TEMP%\clawd_cc.json`）；`hooks.json` 先跑 `python`，找不到再跑 `python3`，兩邊共用一份設定。
- **開機自動啟動**（2026-12-17 實測）：`~/Library/LaunchAgents/com.clawd.desktop-pet.plist`，執行「現在這個 python＋`clawd_pet.pyw`」。用 `launchctl bootstrap` 模擬登入，Clawd 由 launchd 叫起來（父程序 1）、畫面正常、沒有 error.log；關掉就刪 plist，下次登入不會再跑。**關掉時刻意不呼叫 `launchctl bootout`**：登入時由 launchd 開的那隻也算那個 job，bootout 會把正在跑的 Clawd 一起關掉；job 沒有 KeepAlive，留在這次登入期間無害，登出就消失。因為 .pyw 版也能開機啟動，**Mac 的 .pyw 版也會跳首次詢問**（只問開機啟動，沒有桌面捷徑那一列）。
- **FPS**：Tcl 9 拿掉了 `tcl_platform(threaded)`，Python 的 tkinter 因此當成沒開執行緒，`mainloop` 每 20ms 才看一次事件，`after` 最快約 47 FPS（選 60／90／120 都一樣）。`App.tick` 在目標超過 30 FPS 時用 `_tkinter.setbusywaitinterval(5)`，30 以下換回 20（待機不多吃 CPU）。實測移動 30／60／90／120 都準，待機 15／30／60 也準。

### 和 Windows 版不一樣的地方（已知）
- **快捷鍵是系統全域熱鍵（Carbon `RegisterEventHotKey`），不用任何權限**（2026-12-17）：F9（切換鍵）、Ctrl+Option+C／Q／H 一開就註冊，像素選單開著時再註冊方向鍵／Enter／Esc、關選單就放掉。按鍵只交給 Clawd，前景程式收不到（和 Windows 的 `RegisterHotKey` 一樣）。熱鍵事件由 Tk 的事件迴圈派送到 `platform_mac._hk_init` 裝的 handler，handler 只記時間，主程式每格用 `App.combo_hit`／`hk.pressed` 取。原本用 `CGEventSourceKeyState` 輪詢：沒有「輸入監控」權限讀不到一般按鍵，而且權限會記在「誰開了 Clawd」（終端機／python／登入項目），換個開法就失效，所以不用。筆電的 F9 要按 fn+F9。Carbon 允許兩個程式註冊同一組熱鍵（不像 Windows 會失敗），所以開著 Clawd 跑 `--selftest` 也註冊得到；自我測試用 `simulate_key`／`simulate_combo` 把熱鍵事件丟進自己的事件佇列，走和真的按鍵一樣的路。
- 全螢幕：Mac 的全螢幕 App 在自己的 Space，Clawd 本來就不會出現在那裡；`fullscreen_app()` 還是會偵測，讓它照樣鑽下去躲好。
- 點 Clawd 不會讓 App 跳到前景（NonactivatingPanel），和 Windows 的 `WS_EX_NOACTIVATE` 一樣。
- 還沒做：打包成 `.app`、多螢幕實機測試（目前只在單一螢幕測過）。

## 先讀
- [CLAUDE.md](../CLAUDE.md)：整體架構、檔案、工作流程。
- [01 程式結構與流程](01-程式結構與流程.md)、[03 視窗設定](03-視窗設定.md)（Win32 的部分幾乎都在這裡講）、[12 已知限制](12-已知限制.md)。
- `python tools/outline.py <關鍵字>` 可以查段落與函式位置，`clawd_pet.pyw` 很長，不要整份讀。

## 綁在 Windows 上的部分
用 `grep -n "windll\|user32\|WinDLL\|WNDPROC\|wintypes" src/clawd_pet.pyw src/pixel_ui.py src/clawd_house.py` 找得到全部。大致是：

| 功能 | Windows 做法 | Mac 上可能的方向 |
|---|---|---|
| 透明、無邊框、最上層的視窗 | tkinter + `-transparentcolor` + 延伸視窗樣式 | tkinter 在 Mac 沒有 `-transparentcolor`；可試 `-transparent` + `systemTransparent` 背景，或改用 pyobjc 的 `NSWindow`（`setOpaque_(False)`、`setLevel_`） |
| 點擊穿透（頭上的小 Clawd 塔） | `WS_EX_TRANSPARENT` | `NSWindow.setIgnoresMouseEvents_(True)` |
| 站在別的視窗上（視窗平台） | `EnumWindows` 抓所有視窗的位置 | `CGWindowListCopyWindowInfo`；**需要「螢幕錄製」權限**才拿得到別的 App 的視窗標題，位置本身通常不用 |
| 全螢幕時躲起來 | 前景視窗是否蓋滿螢幕 | `NSWorkspace` 前景 App + 視窗大小，或偵測全螢幕 Space |
| 全域熱鍵（F9、Ctrl+Alt+Q） | `RegisterHotKey` | **已做**：Carbon `RegisterEventHotKey`（不用權限，見上面「和 Windows 版不一樣的地方」） |
| 游標位置、螢幕與 DPI | `GetCursorPos`、`EnumDisplayMonitors`、`GetDpiForSystem` | `NSEvent.mouseLocation()`、`NSScreen.screens()`、`backingScaleFactor`（**注意 Mac 的 y 軸從下往上**） |
| 只能開一隻 | 具名 mutex | 鎖檔（`fcntl.flock`） |
| 開機啟動、桌面捷徑、剪貼簿 | 登錄檔 `Run`、PowerShell 建 `.lnk`、Win32 剪貼簿 | **已實測（2026-12-17，見上面「做法」）**：`platform_mac.py` 的 `autostart_*` 在 `~/Library/LaunchAgents/com.clawd.desktop-pet.plist` 放 `RunAtLoad`，指向目前的 python ＋ `clawd_pet.pyw`（有 `.app` 後改指它）；偵測不到「系統設定 > 登入項目」裡被關掉的情況。桌面捷徑先不支援（`HAS_SHORTCUT = False`，小屋那列會鎖住）。剪貼簿用 `pbcopy`。Mac 沒有打包版，所以不會跳首次詢問 |
| 用電池嗎（省電）、CPU 時間、打開檔案 | `GetSystemPowerStatus`、`GetProcessTimes`、`os.startfile` | `on_battery()` 用 IOKit 的 `IOPSGetProvidingPowerSourceType`（`'Battery Power'` 就是用電池；沒有電池的桌機回 `None`，當成插著電；不用權限，一次約 0.08ms）；`cpu_time()` 用 `resource.getrusage`；`open_path()` 用 `open`。叫回來的 Ctrl+Option+H 已加進 `_VK`（H＝`0x04`） |
| exe 打包 | PyInstaller | PyInstaller 打成 `.app` 或 `py2app` |

建議：先把這些包成一個小小的「平台層」（例如 `platform_win.py`／`platform_mac.py`，同樣的函式名稱），主程式只呼叫平台層。這樣 Windows 版不會被改壞，原作者那邊也能繼續用。

## 可以直接沿用的部分
- 所有繪圖：邏輯畫布、`compose()`、`draw_clawd()`、反應動畫、彩蛋。
- 行為邏輯：走路、跳、飄浮、鑽地、跟隨模式的位置計算（只要平台層給對座標）。
- 小屋（`clawd_house.py`）和右鍵選單（`pixel_ui.PixelMenu`）的畫法；它們用整數倍放大，Retina 上倍率要另外算。
- 像素字表 `pixel_font.py`（不要手改，見 CLAUDE.md）。

## Claude Code 插件（`claude-plugin/`）
- hook 腳本 `clawd_hook.py` 用 `%TEMP%` 寫狀態檔；改成 `tempfile.gettempdir()` 就跨平台，Clawd 那邊讀檔的路徑也要一致。
- `hooks.json` 的指令在 Windows 上透過 Git Bash 跑 `python`；Mac 上通常是 `python3`。
- 細節見 [15 Claude Code 連動](15-Claude-Code連動.md)。

## 建議的順序
1. 抽平台層，Windows 行為不變（原作者可以用 `python src\clawd_pet.pyw --selftest` 驗證）。
2. Mac 第一版：透明視窗、在螢幕底部走、右鍵選單、反應動畫。先**不做**站在別的視窗上和全域熱鍵，避開權限問題。
3. 插件跨平台。
4. 再補視窗平台、熱鍵、全螢幕躲藏。

## 原作者在意的事
- **Clawd 沒有嘴巴**：表情只用眼睛、手、頭上的符號（[決策紀錄](11-決策紀錄.md)第 26 條）。
- 做了決定就記進 [決策紀錄](11-決策紀錄.md)，原因一兩句。
- 用 `python tools/frames.py <反應>` 可以畫逐格圖，不用開程式就能檢查動畫。
