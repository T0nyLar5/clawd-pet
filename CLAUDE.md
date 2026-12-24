# Clawd 桌寵：接手文件

使用方式（怎麼開、怎麼玩）在 [README.md](README.md)，這裡講程式怎麼運作、怎麼改。

## 一句話總結

用 Python 內建的 **tkinter + ctypes** 寫的像素桌寵，執行時不需要安裝任何套件。原始碼都在 `src\`：主程式是 `clawd_pet.pyw`，設定視窗「Clawd 小屋」是 `clawd_house.py`，像素 UI 共用工具是 `pixel_ui.py`。系統呼叫都放在平台層：`pet_platform.py` 依系統選 `platform_win.py` 或 `platform_mac.py`，兩邊函式名稱一樣，加新函式時兩邊都要有。原作者沒有 Mac，在 Windows 改到共用的程式時，回報要說明 Mac 沒測過。

## 改之前要知道的事

- **Clawd 沒有嘴巴**（使用者的決定，決策 26）：表情只用眼睛、手和頭上的符號。
- **找程式用 `python tools\outline.py <關鍵字>`**，不要整份讀 `clawd_pet.pyw`（三千多行）。
- **不要手改** `src\pixel_font.py`（自動產生的字表）和 `Clawd\`（打包結果，每次打包整個重建）。用編輯工具改的話，`.claude\hooks\` 會擋下來。
- **介面文字用到字表裡沒有的字，就要重烤字表**，不然會畫成空心框。英文字母和數字都已經有了，多半是新的中文字才需要。改完 `src\lang\` 用 `tools\lang_check.py` 查缺字，重烤的做法見[多語言](docs/17-多語言.md)。
- **`settings.json` 和 `error.log` 各有兩份**：`.pyw` 版在 `src\`，exe 版在 `Clawd\`。
- **一次只能開一隻**：exe 版開著時，`啟動Clawd.bat`（直接跑 `.pyw` 版）會沒反應。
- **改了插件（`claude-plugin\`）要 push 給別人時**，要把 `plugin.json` 的版本號往上加，見[Claude Code 連動](docs/15-Claude-Code連動.md)。插件的市集檔在根目錄的 `.claude-plugin\`。
- **`README.md` 英文在上、繁中在下**，兩段內容要同步。
- **`.bat` 要用 CRLF 換行**（`.gitattributes` 已設定）。
- **宣傳短片和標題動圖的腳本在 `tools\promo\`**，只留在本機、不納入 git，說明在該資料夾的 `README.md`。

## 工作流程

- 流程：改原始碼 → 用 `.pyw` 版測好 → 打包 → 重開使用者的 Clawd。用 `/clawd-ship` 收尾，它會照順序做完。
- **改完程式後，記得重開使用者正在跑的那隻**，不然他看到的還是舊版。使用者平常開的是 **exe 版**（`Clawd\Clawd.exe`）。
- **做了決定就記進[決策紀錄](docs/11-決策紀錄.md)**（很小的調整除外），原因一兩句就好，讓接手的人知道為什麼。
- **repo 是公開的（GitHub `T0nyLar5/clawd-pet`），push 前先問使用者**。commit 和文件裡不要放個人資料（本機使用者路徑、信箱等），commit 作者用 GitHub 的 noreply 信箱。外人的 PR 照一般流程在 GitHub 審查、合併。
- **push 前會自動檢查**個資和測試（`tools\pre_push.py`），**不要用 `--no-verify` 跳過**。clone 後要執行一次 `git config core.hooksPath .githooks` 才會啟用。
- Windows 的 Release zip 放在 `release\`（不納入 git）。

## 文件目錄（要用到再讀）

- [01 程式結構與流程](docs/01-程式結構與流程.md)：每一格（`tick()` → `step()`）做什麼
- [02 畫面繪製](docs/02-畫面繪製.md)：邏輯畫布、`pose` 的鍵、透明色、放大倍率
- [03 視窗設定](docs/03-視窗設定.md)：視窗樣式、最上層、右鍵選單怎麼關
- [04 跟隨模式](docs/04-跟隨模式.md)：位置、姿勢優先順序
- [05 桌寵模式與視窗平台](docs/05-桌寵模式與視窗平台.md)：每一格的行為、站在視窗上、多螢幕
- [06 反應動畫](docs/06-反應動畫.md)：一次只播一個的規則、怎麼新增反應
- [07 設定檔](docs/07-設定檔.md)：`settings.json` 每個鍵
- [08 測試與重開](docs/08-測試與重開.md)：測試、逐格截圖、重開指令
- [09 打包exe](docs/09-打包exe.md)：PyInstaller 參數的原因
- [10 常調數字](docs/10-常調數字.md)：想調手感時去哪裡找
- [11 決策紀錄](docs/11-決策紀錄.md)：做過的決定與原因
- [12 已知限制](docs/12-已知限制.md)：還沒自動測試的、會誤判的情況
- [13 修改陷阱](docs/13-修改陷阱.md)：編碼、ctypes、縮放等踩過的坑
- [14 未來點子](docs/14-未來點子.md)
- [15 Claude Code 連動](docs/15-Claude-Code連動.md)：插件、狀態檔、事件對照、頭上的小 Clawd 塔
- [16 Mac 版](docs/16-Mac移植.md)：怎麼開、和 Windows 的對應與差異、還沒做的
- [17 多語言](docs/17-多語言.md)：新增語言、重烤字表、翻譯長度上限
