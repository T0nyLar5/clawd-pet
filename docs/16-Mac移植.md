# Mac 版

← [回到 CLAUDE.md](../CLAUDE.md)

Mac 版由協作者移植和實測，程式和 Windows 共用，差別都收在平台層 `platform_mac.py`。原作者沒有 Mac，所以：**在 Windows 改了共用的程式，Mac 沒人測過就要說明；在 Mac 改了，也要請原作者在 Windows 跑一次 `--selftest`**。

## 在 Mac 上怎麼開

- 雙擊 `啟動Clawd.command`，它會找一個 Tk 8.6 以上的 Python 來跑 `clawd_pet.pyw`。
- 需要 **Tk 8.6 以上**：`brew install python-tk`（Homebrew 的 Python 本身不含 tkinter）。系統內建的 `/usr/bin/python3` 是 Tk 8.5，Clawd 會動，但小屋會一片空白（`error.log` 會留一行提醒）。
- 測試：`python3 src/clawd_pet.pyw --selftest`（`python3` 要是上面說的 Tk 8.6 以上那個）。先開一個沒放到最大的視窗，才會測到「站在視窗上」。
- 不需要任何系統權限（「螢幕錄製」「輔助使用」「輸入監控」都不用）。改東西時請維持這一點。

## 和 Windows 的對應

Mac 版一樣只用內建的 tkinter + ctypes，不用 pyobjc。座標都換成和 Windows 一樣的「左上角原點、y 往下」。

| 功能 | Windows | Mac |
|---|---|---|
| 本體、塔、右鍵選單的透明視窗 | Tk 視窗；本體和塔直接交點陣圖（`platform_win.Layered`），選單用 `-transparentcolor` | 原生 NSPanel（`platform_mac.Sprite`） |
| 點擊穿透 | `WS_EX_TRANSPARENT` | 每格看游標是不是在 Clawd 的像素上，在才接收點擊 |
| 點了不搶前景 | `WS_EX_NOACTIVATE` | NonactivatingPanel |
| 站在視窗上 | `EnumWindows` | `CGWindowListCopyWindowInfo`（只讀位置、不讀標題，所以不用權限） |
| 地板 | 工作列上緣 | Dock 上緣（Dock 自動隱藏時是螢幕底部） |
| 全域熱鍵 | F9 用 `RegisterHotKey`，Ctrl+Alt 組合用輪詢 | 全部用 Carbon `RegisterEventHotKey` |
| 只能開一隻 | 具名 mutex | 家目錄的 `~/.clawd_pet.lock`（`fcntl.flock`；launchd 和終端機的 `TMPDIR` 可能不同，不能放暫存資料夾） |
| 開機啟動 | 登錄檔 `Run`，只有 exe 版 | `~/Library/LaunchAgents/com.clawd.desktop-pet.plist`，`.pyw` 版就有 |
| 桌面捷徑 | 有，只有 exe 版 | 沒有（`HAS_SHORTCUT = False`） |
| 首次詢問 | 只有 exe 版會問 | `.pyw` 版會問，只問開機啟動 |
| 有沒有用電池 | `GetSystemPowerStatus` | IOKit |
| Claude Code 狀態檔 | `%TEMP%\clawd_cc.json` | `~/.clawd_cc.json` |

## 為什麼這樣做

- **不用 Tk 的透明視窗**：Tk 9.0.3 在 Mac 上，透明的地方實測會變黑底，換了好幾種設定都一樣。所以自己開 NSPanel，用最近鄰放大小圖，Retina 上一樣銳利（決策 36）。
- **滑鼠用輪詢**：Sprite 收不到 Tk 事件。`App.sprite_mouse` 每格檢查，再呼叫原本的 `on_press`／`on_motion`／`on_release`／`on_menu`。右鍵選單用 `PixelMenu._mac_poll`，畫法和邏輯和 Windows 共用。
- **熱鍵不用輪詢**：`CGEventSourceKeyState` 沒有「輸入監控」權限讀不到一般按鍵，而且權限會記在「誰開了 Clawd」，換個開法就失效（決策 47）。Carbon 允許兩個程式註冊同一組熱鍵，所以開著 Clawd 也能跑 `--selftest`。
- **關掉開機啟動時，不要呼叫 `launchctl bootout`**：登入時由 launchd 開的 Clawd 就是那個 job，bootout 會把正在跑的 Clawd 一起關掉。只刪 plist，下次登入就不會再跑（決策 45）。
- **超過 30 FPS 時要調 `_tkinter.setbusywaitinterval`**：Tcl 9 下的 tkinter 每 20ms 才看一次事件，不調的話最快約 47 FPS（決策 46）。
- **Tk 對話框和泡泡改用浮動層級（`set_floating`）**：Tk 9 在 macOS 上對 `overrideredirect` 的 Toplevel 只設 `-topmost` 容易被蓋住，建立後再把 `NSWindow` 設成 `NSFloatingWindowLevel`（level 3）。

## 和 Windows 不一樣的地方

- 筆電的 F9 要按 fn+F9。
- Mac 的全螢幕 App 在自己的 Space，Clawd 本來就不會出現在那裡；偵測到時還是會鑽下去躲好（有瀏海的 MacBook 會扣掉 `safeAreaInsets` 的上緣高度，並確認該螢幕沒有桌面層，避免 Dock 自動隱藏＋一般視窗最大化時誤判）。
- Clawd 不會出現在 Dock 和 Cmd+Tab，每個桌面（Space）都看得到。
- 在「系統設定 > 登入項目」裡關掉 Clawd 時，小屋偵測不到，仍然顯示開著。

## 還沒做、還沒測

- 打包成 `.app`（做好後，開機啟動要改指向它）。
- 多螢幕實機測試。
