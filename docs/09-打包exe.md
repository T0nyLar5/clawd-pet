# 打包exe

← [回到 CLAUDE.md](../CLAUDE.md)

## 怎麼打包

- 需要 **PyInstaller**（`python -m pip install pyinstaller`），只有打包時才用到。
- 手動：雙擊 `打包.bat`，再開 `Clawd\Clawd.exe`。
- 用程式自動跑（從 PowerShell；從 cmd 呼叫會因為中文檔名失敗，`""|` 是為了跳過最後的 `pause`）：

```powershell
$out = "" | & ".\打包.bat"; if ($LASTEXITCODE -eq 0) { Start-Process ".\Clawd\Clawd.exe"; "打包成功" } else { $out | Select-Object -Last 30 }
```

`打包.bat` 會先關掉正在跑的 `Clawd.exe`（不然檔案被鎖住，打包會失敗），但不會關 `.pyw` 版，要自己先關（指令見[測試與重開](08-測試與重開.md)）。它也會保留 `Clawd\settings.json`（PyInstaller 會清空整個輸出資料夾）。

## 參數為什麼這樣設

- **`--onedir`（一個資料夾 + exe）**：使用者選的。比單一 exe 不容易被防毒誤判，啟動也比較快（單一 exe 每次都要先解壓）。
- **`--hidden-import`**：這些模組是在函式或 `if` 裡才 import 的，明講才不會漏。新增這種 import 時要一起加。
- **`--add-data` 語言檔**：會放在 `Clawd\_internal\lang\`。只拿到 exe 的人想換翻譯，可以把檔案放在 exe 旁邊的 `lang\`，同名的以那裡為準。自己開發時請改 `src\lang\`，因為重新打包會清掉 `Clawd\lang\`。
- **`--add-data` 授權檔**：字表的授權（`licenses\`）要跟著散布。
- **路徑用 `%~dp0` 開頭**：`.spec` 在 `build\`，相對路徑會從那裡算。
- 出現 `platform_mac.py` 缺 `fcntl` 的警告可以忽略，那是 Mac 才用的。

## 和打包有關的程式碼

- `HERE`：打包後 `__file__` 會指到 `_internal` 裡面，所以 exe 版改用 `sys.executable` 所在的資料夾。設定和 `error.log` 因此存在 `Clawd.exe` 旁邊。
- **只能開一隻**：啟動時（`platform_win.single_instance()`）建立具名 mutex `Local\ClawdDesktopPet`，已經存在就直接結束，免得兩隻互搶 F9。exe 版和 `.pyw` 版算同一隻，所以要測 `.pyw` 版得先關掉 exe 版。`--selftest` 不受限制。
