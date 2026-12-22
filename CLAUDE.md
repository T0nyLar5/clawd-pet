# Clawd 桌寵：接手文件

使用方式（怎麼開、怎麼玩）在 [README.md](README.md)，這裡講程式怎麼運作、怎麼改。

---
## 一句話總結

一支 Python 檔案（`src\clawd_pet.pyw`），只用內建的 **tkinter + ctypes**，不需要安裝任何套件；系統相關的呼叫都在平台層（Windows：Win32 API；Mac：CoreGraphics + Objective-C runtime，見 [Mac 移植](docs/16-Mac移植.md)）；設定視窗「Clawd 小屋」（`clawd_house.py`）也是純 tkinter 畫的像素風（共用 `pixel_ui.py`），不再需要 customtkinter。
另外可以用 PyInstaller 打包成 `Clawd\Clawd.exe`（見[打包exe](docs/09-打包exe.md)），打包工具只有打包時才需要。

---
## 檔案

**程式都放在 `src\`**（下表沒寫路徑的 `.py`／`.pyw`／`lang\`／`clawd.ico` 都在 `src\` 底下）；根目錄只留文件、啟動／打包腳本、`tools\`、`docs\`、`licenses\`、`claude-plugin\`、`Clawd\`。

| 檔案                                                    | 說明                                                                                                                                                                                                           |
| ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `clawd_pet.pyw`                                       | 整支程式（行數用 `wc -l src/clawd_pet.pyw` 查）。**要改 Clawd 優先改這個檔**                                                                                                                                                    |
| `pet_platform.py`、`platform_win.py`、`platform_mac.py` | 平台層：`pet_platform` 依系統選一個，兩邊函式名稱一樣。Win32 的東西全在 `platform_win.py`（原本在主程式開頭，原封不動搬過來）；Mac 版另有 `Sprite`（本體和塔用的原生透明視窗）                                                                                            |
| `clawd_house.py`                                      | 設定視窗「Clawd 小屋」（純 tkinter `Toplevel` + 一張 Canvas 圖，「地洞收藏室」像素風，掛在主程式的 `self.root` 底下）。由 `App.open_house()` 載入，開關都呼叫 App 的 `toggle_*`／`set_mode`／`set_size`                                                     |
| `pixel_ui.py`                                         | 像素 UI 共用工具：邏輯畫布 `Surface`（畫好再整數倍 `copy -zoom`）、像素字、Clawd 小圖、共用圖示。小屋在用；也有像素右鍵選單 `PixelMenu`（見[視窗設定](docs/03-視窗設定.md)）                                                                                         |
| `pixel_font.py`                                       | 烤好的像素中文字表（自動產生，**不要手改**）。字形取自俐方體11號（OFL 1.1），授權和出處在 `licenses\`                                                                                                                                              |
| `tools\bake_font.py`                                  | 從字型檔重新烤 `pixel_font.py`：`python -X utf8 tools\bake_font.py <字型.ttf>`。**改了 `lang\` 裡的文字就要重跑**（會自動收集所有語言檔的字）（漏烤的字 `--selftest` 會抓到）。字型原檔不放進專案                                                                  |
| `lang\`                                               | 介面文字，每種語言一個 JSON（`zh-TW.json` 是基準，缺的退回繁中）。見[多語言](docs/17-多語言.md)                                                                                                                                             |
| `i18n.py`                                             | 載入語言檔、`t('鍵名')`、系統語言對應                                                                                                                                                                                       |
| `tools\lang_check.py`、`tools\house_shot.py`           | 檢查翻譯（漏鍵、格式參數、超寬）；把小屋每頁畫成一張 PNG                                                                                                                                                                               |
| `licenses\`                                           | `OFL.txt`（字型授權全文）和 `pixel_font_出處.txt`，打包時一起帶進 exe                                                                                                                                                           |
| `claude-plugin\`                                      | Claude Code 插件 `clawd-link`（市集檔在 repo 最上層的 `.claude-plugin\marketplace.json`，市集名 `clawd-pet`）：hook 腳本把 Claude 的動作寫進 `%TEMP%\clawd_cc.json`，Clawd 讀它做出反應（見[Claude Code 連動](docs/15-Claude-Code連動.md)）。納入 git  |
| `tools\pre_push.py`、`.githooks\pre-push`              | push 前自動檢查（git hook，人和 Claude 推都會跑）：信箱要是 noreply、新增內容不能有本機使用者路徑／帳號名／私人信箱、不能推封存的舊歷史，再跑 `test_hook.py`，改到 `src\` 時跑 `--selftest`。clone 後執行一次 `git config core.hooksPath .githooks` 啟用。**不要用 `--no-verify` 跳過** |
| `tools\test_hook.py`                                  | 測 `clawd_hook.py` 的唯讀指令判斷（`python -X utf8 tools\test_hook.py`，印 OK 才算過）                                                                                                                                      |
| `tools\outline.py`                                    | 程式地圖：`python tools\outline.py [關鍵字]` 現查段落與函式（見[程式結構與流程](docs/01-程式結構與流程.md)）                                                                                                                                 |
| `tools\frames.py`                                     | 逐格截圖：`python -X utf8 tools\frames.py <反應>` 把一段反應動畫畫成拼圖 PNG（也可用 `/clawd-frames`）                                                                                                                              |
| `tools\promo\`（promo_video、promo_sfx、promo_music）     | 宣傳短片：用主程式的姿勢逐格畫出 29.5 秒像素小劇場，加合成音效和原創配樂。`python -X utf8 tools\promo\promo_video.py --mp4` 輸出到 `promo\`（腳本和輸出都只留在本機、不納入 git，要 ffmpeg）                                                                         |
| `tools\promo\readme_banner.py`                        | README 最上方的標題動圖：輸出 `docs\images\clawd_banner.gif`（透明背景、無縫循環，要 ffmpeg；腳本不納入 git，gif 本身有納入）                                                                                                                    |
| `.claude\`                                            | Claude Code 專案設定（納入 git）：`settings.json` 的 hooks（擋手改 `pixel_font.py`／`Clawd\`、改完 Python 檔自動檢查語法，腳本在 `hooks\`）、`agents\clawd-dev.md`（派工用的實作子代理，規則都寫在裡面）、`skills\`（`/clawd-ship` 收尾、`/clawd-frames` 逐格截圖）      |
| `啟動Clawd.bat`                                         | 開發用：用 `pythonw` 直接跑 `src\clawd_pet.pyw`，改完馬上看結果。Windows 的 `.pyw` 不一定有關聯到 Python，用這個 .bat 最保險                                                                                                                 |
| `啟動Clawd.command`                                     | Mac 用的 `啟動Clawd.bat`：在 Finder 雙擊，自動找 Tk 8.6 以上的 Python 來跑                                                                                                                                                    |
| `打包.bat`                                              | 雙擊就重新打包出 `Clawd\Clawd.exe`（見[打包exe](docs/09-打包exe.md)）                                                                                                                                                       |
| `clawd.ico`                                           | exe 的圖示，由 `--icon` 指令畫出來（見[測試與重開](docs/08-測試與重開.md)）                                                                                                                                                         |
| `Clawd\`                                              | 打包結果。這是使用者平常開的那隻，**不要手動改裡面的東西**，每次打包都會整個重建                                                                                                                                                                   |
| `build\`                                              | PyInstaller 的暫存檔，可以刪                                                                                                                                                                                         |
| `settings.json`                                       | 自動產生，記住使用者的設定（見[設定檔](docs/07-設定檔.md)）。注意 **`.pyw` 版和 exe 版各有一份**：一份在 `src\` 裡，一份在 `Clawd\` 裡                                                                                                                 |
| `error.log`                                           | 執行中出錯才會產生，裡面是完整的 traceback。一樣在執行的那個版本旁邊（`src\` 或 `Clawd\`）                                                                                                                                                   |
| `README.md`                                           | 給使用者看的說明，英文在上、繁中在下（同一個檔，用連結跳轉；兩段內容要同步）                                                                                                                                                                       |
| `LICENSE`                                             | MIT（Clawd 角色本身不在範圍內，見 README 的 Disclaimer）                                                                                                                                                                   |
| `CLAUDE.md`                                           | 本文件                                                                                                                                                                                                          |
| `.gitignore`、`.gitattributes`                         | 本資料夾是 git 儲存庫，遠端在 GitHub（公開 repo `T0nyLar5/clawd-pet`）；**push 前先問使用者**。`Clawd\`、`build\`、`settings.json`、`error.log` 不納入版本控制；`.bat` 固定用 CRLF 換行                                                              |

---
## 文件目錄

| 文件 | 內容 |
|---|---|
| [程式結構與流程](docs/01-程式結構與流程.md) | 程式由上到下的區塊分布，以及每一格（`tick()` → `step()`）的執行流程 |
| [畫面繪製](docs/02-畫面繪製.md) | 邏輯畫布、`pose` 常用的鍵、外框、透明色、放大倍率 |
| [視窗設定](docs/03-視窗設定.md) | 延伸視窗樣式、移動、保持最上層、高 DPI 等 Win32 設定 |
| [跟隨模式](docs/04-跟隨模式.md) | 跟隨模式的位置計算與姿勢優先順序 |
| [桌寵模式與視窗平台](docs/05-桌寵模式與視窗平台.md) | 桌寵模式每一格的行為、把桌面視窗變成可站的平台 |
| [反應動畫](docs/06-反應動畫.md) | 反應一次只播一個的規則、各種反應的樣子，以及如何新增反應 |
| [設定檔](docs/07-設定檔.md) | `settings.json` 每個鍵的預設值與說明 |
| [測試與重開](docs/08-測試與重開.md) | 三個測試指令、`--selftest` 檢查項目、改完後如何重開 |
| [打包exe](docs/09-打包exe.md) | PyInstaller 打包流程、和打包有關的程式碼、只能開一隻的限制 |
| [常調數字](docs/10-常調數字.md) | 想調整手感時，各個數字在程式的哪裡 |
| [決策紀錄](docs/11-決策紀錄.md) | 做過的決定與原因，依時間順序 |
| [已知限制](docs/12-已知限制.md) | 尚未自動測試的部分、多螢幕 DPI、各種誤判等限制 |
| [修改陷阱](docs/13-修改陷阱.md) | 編碼、ctypes 型別、半透明、`pythonw` 除錯等修改時要注意的事 |
| [未來點子](docs/14-未來點子.md) | 之後可以做的點子 |
| [Claude Code 連動](docs/15-Claude-Code連動.md) | 插件架構、狀態檔格式、事件對照、無重力／被拎著時的規則 |
| [Mac 移植](docs/16-Mac移植.md) | 綁在 Windows 上的部分、Mac 的對應做法、建議順序（給 Mac 接手的人） |
| [多語言](docs/17-多語言.md) | `lang\` 架構、新增語言的步驟、翻譯者須知（欄位寬度上限） |

---
## 工作流程

- **改完程式後，記得重開使用者正在跑的那隻**，不然他看到的還是舊版。使用者平常開的是 **exe 版**。重開指令見[測試與重開](docs/08-測試與重開.md)。
- **做了決定就記進[決策紀錄](docs/11-決策紀錄.md)**（很小的調整除外），原因一兩句就好，讓接手的人知道為什麼。
- 流程：改 `clawd_pet.pyw` → 用 `.pyw` 版測好 → 雙擊 `打包.bat`（細節見[打包exe](docs/09-打包exe.md)）→ 開 `Clawd\Clawd.exe`。
- **repo 是公開的（GitHub `T0nyLar5/clawd-pet`）**：commit 和文件裡不要放個人資料（本機使用者路徑、信箱等），commit 作者用 GitHub 的 noreply 信箱。外人的 PR 照一般流程在 GitHub 審查、合併。Windows 的 Release zip 放在 `release\`（不納入 git）。
