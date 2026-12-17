# Clawd 桌寵

[English](README.md) | **繁體中文**

<p align="center">
  <img src="docs/images/clawd_walk.gif" width="136" alt="走路">
  <img src="docs/images/clawd_pet.gif" width="136" alt="摸摸">
  <img src="docs/images/clawd_typing.png" width="136" alt="陪 Claude 打字">
  <img src="docs/images/clawd_sleep.png" width="136" alt="睡覺">
</p>

一隻住在你桌面上的像素 Clawd。支援 **Windows 10／11** 和 **macOS**（Mac 版是第一版）。整支程式只用 Python 內建的 `tkinter` 和 `ctypes`，執行時不需要安裝任何套件。

> **非官方粉絲作品。** Clawd 是 Anthropic 的角色。本專案與 Anthropic 無關，也未經其認可或贊助。見[聲明](#聲明)。

## 功能

- **桌寵模式（預設）**：Clawd 從螢幕上方掉下來，住在工作列上。會散步、坐著、發呆、睡覺；會在多個螢幕之間跑，會站到視窗上（你拖視窗它也跟著走），游標靠近就跑開。
- **跟隨模式**：Clawd 跟在游標右下方小跑步，滑鼠甩太快會暈，停下來會坐下、再久一點就睡著。點擊會穿透它。
- **互動**：點它、用游標摸它、拎起來、甩、丟出去。連點 10 下它會賭氣；你離開很久回來，它會揮手歡迎。
- **勿擾（讓我睡）**：睡 30 分、60 分或一直睡。
- **全螢幕自動躲起來**（遊戲、影片），離開後再回來。
- **省電**：睡著或閒置時降低更新頻率，筆電拔掉電源時再省一點。
- **Clawd 小屋**：像素風設定視窗（右鍵點 Clawd →「打開 Clawd 小屋」）。可選模式、大小（小／中／大）、開關各種習慣（站視窗、躲游標、跨螢幕、全螢幕躲、彩虹、無重力）、換語言、系統選項（開機啟動、桌面捷徑、FPS…）。
- **跟 Claude Code 連動（可選插件）**：Claude Code 改檔案時 Clawd 坐下打字、搜尋時拿放大鏡、等你批准時舉手招手；子代理會變成疊在頭上的小 Clawd。
- **語言**：繁體中文、簡體中文、English（預設照系統語言）。
- **隱私**：不連網、不記錄按鍵。只問系統「多久沒動滑鼠鍵盤」，用來判斷你離開又回來。

## 下載

- **Windows**：到 [GitHub Releases](../../releases) 下載最新的 `Clawd` zip，解壓縮到任何地方，雙擊 `Clawd.exe`（旁邊的 `_internal` 資料夾要一起放）。第一次開會詢問（可略過）要不要建桌面捷徑、開機自動啟動。
- **macOS**：目前沒有打包好的 App，要從原始碼執行。需要 Python 3 和 **Tk 8.6 以上**（`brew install python-tk`），再在 Finder 雙擊 `啟動Clawd.command`。不需要任何系統權限。
- **從原始碼執行**：見[從原始碼執行與打包](#從原始碼執行與打包)。

## 操作

| 動作 | Windows | macOS |
|---|---|---|
| 切換桌寵／跟隨模式 | **F9** 或 Ctrl+Alt+C | **F9**（筆電按 fn+F9）或 Ctrl+Option+C |
| 離開 | Ctrl+Alt+Q，或右鍵 →「說掰掰」 | Ctrl+Option+Q，或右鍵 →「說掰掰」 |
| 找不到 Clawd，叫它回來 | Ctrl+Alt+H | Ctrl+Option+H |
| 右鍵選單（桌寵模式） | 打開小屋、改大小、結束 | 同左 |

所有快捷鍵可在小屋最下面的「？」查看。切換鍵可在 `settings.json` 改（`"toggle_key": "F1"` ～ `"F12"`）。

## Claude Code 插件（可選）

插件 `clawd-link` 讓 Clawd 跟著 Claude Code 反應。它只寫一個小狀態檔（不含你的訊息或程式碼），Clawd 讀它；完全不連網。需要 `python` 在 PATH 裡。

在 Claude Code 裡**分兩次**貼上送出（第二行會打開安裝畫面，不能一起貼）：

```
/plugin marketplace add T0nyLar5/clawd-pet
```

```
/plugin install clawd-link@clawd-pet
```

選「Install for you (user scope)」，若提示再輸入 `/reload-plugins`。小屋「系統」頁也有複製這兩行的按鈕，並會顯示 Clawd 有沒有收到訊號。

移除：`/plugin uninstall clawd-link@clawd-pet`，再 `/plugin marketplace remove clawd-pet`。

## 從原始碼執行與打包

```
python src\clawd_pet.pyw              # Windows（或雙擊 啟動Clawd.bat）
python3 src/clawd_pet.pyw             # macOS（或雙擊 啟動Clawd.command）
python src\clawd_pet.pyw --selftest   # 內建自我測試，最後一行要是 "selftest errors: 0"
```

在 Windows 打包 `Clawd\Clawd.exe`：`pip install pyinstaller`，再雙擊 `打包.bat`。細節見 [docs/09-打包exe.md](docs/09-打包exe.md)。

程式怎麼運作寫在 [CLAUDE.md](CLAUDE.md) 和 `docs/`，寫法是讓你可以直接叫 Claude Code 讀這個 repo 來幫你改。歡迎發 PR。

## 翻譯

所有介面文字都在 `src/lang/*.json`，一種語言一個檔（`zh-TW.json` 是基準，缺的鍵退回它）。新增或修正語言只要改這些 JSON；有些欄位寬度有上限，用 `python -X utf8 tools\lang_check.py` 檢查。步驟見 [docs/17-多語言.md](docs/17-多語言.md)。如果用了像素字表還沒有的字，需要重烤字表（`tools\bake_font.py`），開 issue 或 PR 我們會幫忙。

## 授權

原始碼採 [MIT 授權](LICENSE)。

- 像素字表（`src/pixel_font.py`）取自**俐方體11號**（Cubic 11），依 SIL Open Font License 1.1，見 `licenses/`。
- **Clawd 角色**不在 MIT 授權範圍內，見下方聲明。

## 聲明

Clawd 是 Anthropic 創造的角色。這是非官方的粉絲作品，與 Anthropic 無關，未經其認可或贊助；Clawd 的名稱與形象權利屬於 Anthropic。「Claude」和「Claude Code」是 Anthropic 的商標。

## 致謝

- 像素字型：[俐方體11號 Cubic 11](https://github.com/ACh-K/Cubic-11)，SIL OFL 1.1。
- macOS 移植：GitHub [@Eas00000n](https://github.com/Eas00000n)。
