# Clawd Desktop Pet

<p align="center">
  <img src="docs/images/clawd_banner.gif" width="720" alt="Clawd pops out of the ground, waves, and digs back in">
</p>

**English** | [繁體中文](#clawd-桌寵)

<p align="center">
  <img src="docs/images/clawd_walk.gif" width="136" alt="walking">
  <img src="docs/images/clawd_pet.gif" width="136" alt="being petted">
  <img src="docs/images/clawd_typing.png" width="136" alt="typing along with Claude">
  <img src="docs/images/clawd_sleep.png" width="136" alt="sleeping">
</p>

A pixel-art Clawd that lives on your desktop. It runs on **Windows 10/11** and **macOS** (the Mac version is a first release). It is a single Python program that uses only the built-in `tkinter` and `ctypes`: no pip packages needed to run it.

> **Unofficial fan project.** Clawd is a character owned by Anthropic. This project is not affiliated with, endorsed by, or sponsored by Anthropic. See [Disclaimer](#disclaimer).

## Features

- **Desktop-pet mode (default)**: Clawd climbs out of the ground, sometimes holding up a little treasure, and lives on your taskbar. It strolls, sits, daydreams (with the odd blink, tiptoe or look around) and sleeps, sometimes with a dream bubble. It hops between monitors, stands on top of your windows (and rides along when you drag them), and runs away when your cursor gets close.
- **Follow mode**: Clawd sticks to the bottom-right of your cursor, gets dizzy when you shake the mouse, sits down when you stop, and falls asleep after a while. Clicks pass straight through it.
- **Play with it**: click it, pet it with the cursor, pick it up, shake it, throw it. Click it 10 times in a row and it sulks. It waves hello when you come back after being away.
- **Do-not-disturb**: let it sleep for 30 min, 60 min or indefinitely.
- **Hides during fullscreen** apps (games, video) and comes back afterwards.
- **Battery saver**: drops its frame rate when asleep or idle, and a bit more when a laptop is unplugged.
- **Clawd House**: a pixel-art settings window (right-click Clawd, then "Open Clawd House"). Choose the mode, the size (S/M/L), toggle habits (stand on windows, dodge cursor, cross monitors, hide on fullscreen, rainbow, zero gravity), pick the language and the system options (start with Windows, desktop shortcut, FPS, ...).
- **Claude Code link (optional plugin)**: Clawd reacts to what Claude Code is doing: types on a tiny keyboard while it edits files, scans with a magnifying glass while it searches, waves at you when it needs your approval, and sub-agents show up as smaller Clawds stacked on its head.
- **Languages**: Traditional Chinese, Simplified Chinese, English (follows your system language by default).
- **Privacy**: no network access, no keylogging. It only asks the OS how long since your last input (to know when you left and came back).

## Download

- **Windows**: download the latest `Clawd` zip from [GitHub Releases](../../releases), unzip it anywhere, and double-click `Clawd.exe` (keep the `_internal` folder next to it). The first launch asks (optionally) whether to create a desktop shortcut and start with Windows.
- **macOS**: there is no packaged app yet; run from source. You need Python 3 with **Tk 8.6 or newer** (`brew install python-tk`), then double-click `啟動Clawd.command` in Finder. No system permissions required.
- **Any platform, from source**: see [Run from source](#run-from-source-and-build).

## Controls

| Action | Windows | macOS |
|---|---|---|
| Switch between desktop-pet and follow mode | **F9** or Ctrl+Alt+C | **F9** (fn+F9 on laptops) or Ctrl+Option+C |
| Quit | Ctrl+Alt+Q, or right-click, then "Bye" | Ctrl+Option+Q, or right-click, then "Bye" |
| Can't find Clawd? Bring it back | Ctrl+Alt+H | Ctrl+Option+H |
| Right-click menu (desktop-pet mode) | Open Clawd House, size, do-not-disturb, quit | same |

All shortcuts are listed behind the "?" at the bottom of Clawd House. You can change the toggle key in `settings.json` (for example `"toggle_key": "F8"`; F1 to F24 on Windows, F1 to F20 on macOS), then restart Clawd.

## Claude Code plugin (optional)

The plugin `clawd-link` makes Clawd react to Claude Code. It only writes a tiny state file (no prompts or code are recorded) that Clawd reads; nothing goes over the network. It needs `python` on your PATH.

Run these in Claude Code, **one at a time** (the second command opens an install screen, so don't paste both together):

```
/plugin marketplace add T0nyLar5/clawd-pet
```

```
/plugin install clawd-link@clawd-pet
```

Choose "Install for you (user scope)", then run `/reload-plugins` if asked. The "System" tab of Clawd House also has buttons that copy these two lines for you and shows whether Clawd is receiving signals.

To remove: `/plugin uninstall clawd-link@clawd-pet`, then `/plugin marketplace remove clawd-pet`.

## Run from source and build

```
python src\clawd_pet.pyw              # Windows (or double-click 啟動Clawd.bat)
python3 src/clawd_pet.pyw             # macOS / or double-click 啟動Clawd.command
python src\clawd_pet.pyw --selftest   # built-in self test; last line should be "selftest errors: 0"
```

To build `Clawd\Clawd.exe` on Windows: `pip install pyinstaller`, then double-click `打包.bat`. Details are in [docs/09-打包exe.md](docs/09-打包exe.md).

The code is explained in [CLAUDE.md](CLAUDE.md) and `docs/`. They are written so that you can point Claude Code at this repo and ask it to make changes. Pull requests are welcome.

## Translating

All UI text lives in `src/lang/*.json`, one file per language (`zh-TW.json` is the base; missing keys fall back to it). To add or fix a language you only need to edit those JSON files; some text widths are limited, and `python -X utf8 tools\lang_check.py` checks them. See [docs/17-多語言.md](docs/17-多語言.md) (in Traditional Chinese) for the steps. If you add characters the pixel font does not have yet, the font table has to be re-baked (`tools\bake_font.py`); open an issue or PR and we will help.

## License

The source code is released under the [MIT License](LICENSE).

- The pixel font table (`src/pixel_font.py`) is derived from **Cubic 11** (俐方體11號) under the SIL Open Font License 1.1; see `licenses/`.
- The **Clawd character** is not covered by the MIT License; see below.

## Disclaimer

Clawd is a character created by Anthropic. This is an unofficial fan project: it is not affiliated with, endorsed by, or sponsored by Anthropic, and the name and likeness of Clawd remain the property of Anthropic. "Claude" and "Claude Code" are trademarks of Anthropic.

## Credits

- Pixel font: [Cubic 11](https://github.com/ACh-K/Cubic-11) (俐方體11號), SIL OFL 1.1.
- macOS port: GitHub [@Eas00000n](https://github.com/Eas00000n).

---

# Clawd 桌寵

[English](#clawd-desktop-pet) | **繁體中文**

一隻住在你桌面上的像素 Clawd。支援 **Windows 10／11** 和 **macOS**（Mac 版是第一版）。整支程式只用 Python 內建的 `tkinter` 和 `ctypes`，執行時不需要安裝任何套件。

> **非官方粉絲作品。** Clawd 是 Anthropic 的角色。本專案與 Anthropic 無關，也未經其認可或贊助。見[聲明](#聲明)。

## 功能

- **桌寵模式（預設）**：Clawd 從地底爬出來（有時會舉著挖到的小寶藏），住在工作列上。會散步、坐著、發呆（偶爾眨眨眼、踮踮腳、左右張望）、睡覺（有時會冒出夢泡泡）；會在多個螢幕之間跑，會站到視窗上（你拖視窗它也跟著走），游標靠近就跑開。
- **跟隨模式**：Clawd 黏在游標右下方跟著走，滑鼠甩太快會暈，停下來會坐下、再久一點就睡著。點擊會穿透它。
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
| 右鍵選單（桌寵模式） | 打開小屋、改大小、勿擾、結束 | 同左 |

所有快捷鍵可在小屋最下面的「？」查看。切換鍵可在 `settings.json` 改（例如 `"toggle_key": "F8"`；Windows 可用 F1～F24，Mac 可用 F1～F20），改完重開 Clawd。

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
