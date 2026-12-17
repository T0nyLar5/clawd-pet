# 打包exe

← [回到 CLAUDE.md](../CLAUDE.md)

## 打包成 exe

- 工具：**PyInstaller**，裝在系統的 Python 3.13（`python -m pip install pyinstaller`，2026-11-28 裝的是 6.22.3）。
- 方式：**一個資料夾 + exe**（`--onedir`）。使用者選這個，因為比單一 exe 不容易被防毒誤判，啟動也比較快（單一 exe 每次都要先解壓到暫存資料夾）。
- 流程：改 `clawd_pet.pyw` → 用 `.pyw` 版測好 → 雙擊 `打包.bat` → 開 `Clawd\Clawd.exe`。
- `打包.bat` 會依序：
  1. 關掉正在跑的 `Clawd.exe`，不然檔案被鎖住，打包會失敗。
  2. 把 `Clawd\settings.json` 先備份到 `%TEMP%`，打包完再放回去（PyInstaller 會清空整個輸出資料夾）。
  3. 沒有 `src\clawd.ico` 就先畫一個。
  4. 執行 PyInstaller，參數是 `--windowed --onedir --name Clawd --icon src\clawd.ico`，輸出到本資料夾的 `Clawd\`，暫存和 `.spec` 放 `build\`。
     - `--hidden-import clawd_house`：小屋是 `open_house()` 裡才 import 的，要明講。`--hidden-import pixel_ui`：右鍵選單也是在 `on_menu()` 裡才 import `pixel_ui`；平常會跟著小屋一起被收進去，明講是保險，以後小屋不再用它也不會漏。`pixel_font.py`（字表）是 `pixel_ui` import 的，會自動跟著進去。`--hidden-import platform_win`：平台層（`pet_platform.py`）是依系統在 if 裡 import 的，明講是保險；`platform_mac.py` 在 Windows 上不會被執行，打包時出現它缺 `fcntl` 的警告可以忽略。
     - `--add-data "%~dp0src\lang;lang"`：語言檔，會放在 `Clawd\_internal\lang\`。`i18n.lang_dirs()` 依序找 `Clawd\lang\`（exe 旁邊，可以不重新打包就放新的或改過的翻譯進去，同名的檔案以這裡的為準）、`Clawd\_internal\lang\`（打包進去的）、原始碼旁邊的 `lang\`（.pyw 版）。`--hidden-import i18n` 是保險（主程式一開頭就 import，本來就會被收進去）。
     - `--add-data "%~dp0licenses;licenses"`：字表的授權（`OFL.txt`）和出處說明要跟著散布，會放在 `Clawd\_internal\licenses\`。路徑要用 `%~dp0` 開頭，因為 `.spec` 在 `build\`，相對路徑會從那裡算。
     - 小屋已經不用 customtkinter，所以拿掉了原本的 `--collect-data customtkinter`。
- 用程式自動跑 `打包.bat` 時，最後的 `pause` 會卡住。要把標準輸入導到一個空檔案；PowerShell 5.1 直接 `cmd /c 打包.bat` 會因為中文檔名找不到檔案，要用 `Start-Process -FilePath ...\打包.bat -Wait -NoNewWindow -RedirectStandardInput 空檔案`。
- 結果：資料夾約 24 MB，exe 本身約 1.9 MB，執行時記憶體約 37 MB，和 `.pyw` 版差不多。

**和打包有關的程式碼**：
- `HERE`：打包後 `__file__` 會指到 `_internal` 裡面，所以凍結時（`sys.frozen`）改用 `sys.executable` 所在資料夾。設定和 `error.log` 因此會存在 `Clawd.exe` 旁邊。
- **只能開一隻**：主程式開頭建立具名 mutex `Local\ClawdDesktopPet`，已經存在就直接結束。這樣 exe 版和 `.pyw` 版不會同時跑出兩隻、互搶 F9。`--selftest` 不受這個限制。
  - 所以：**exe 版開著時，`啟動Clawd.bat` 會沒反應**。要測 `.pyw` 版，先關掉 exe 版。

