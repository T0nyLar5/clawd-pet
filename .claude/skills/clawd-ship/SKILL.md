---
name: clawd-ship
description: Clawd 桌寵改完程式後的收尾流程：自我測試 → 打包 exe → 重開使用者的 Clawd → 等使用者實測 → 補決策紀錄 → commit（不自動 push）。改完 clawd_pet.pyw／clawd_house.py／claude-plugin 後要讓使用者看到新版，或使用者說「cmt」時使用。
---

# Clawd 改完後的收尾流程

依序做，任何一步失敗就停下來回報，不要跳過。

## 1. 自我測試
```powershell
python src\clawd_pet.pyw --selftest
```
最後一行必須是 `selftest errors: 0`。不是 0 就看終端機輸出裡的 `FAIL` 行，有例外再看 `src\error.log`，修好再繼續。
改了 `claude-plugin\` 或 `src\lang\`，另外照 `docs/08-測試與重開.md` 的表跑對應的測試。

## 2. 打包並重開 exe（使用者平常開的是 exe 版）
先關掉 `.pyw` 版。它開著的話，新的 exe 會因為「只能開一隻」默默結束，使用者會測到舊的：
```powershell
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -like '*clawd_pet*' } | ForEach-Object { Stop-Process -Id $_.ProcessId }
```
再從 PowerShell 執行（從 cmd 呼叫會因中文檔名失敗；`""|` 是為了跳過最後的 pause）：
```powershell
$out = "" | & ".\打包.bat"; if ($LASTEXITCODE -eq 0) { Start-Process ".\Clawd\Clawd.exe"; "打包成功" } else { $out | Select-Object -Last 30 }
```
打包會自己關掉舊的 Clawd.exe、保留 `Clawd\settings.json`。看到「打包成功」才算好；失敗時會印出最後 30 行，而且不會開 exe。

## 3. 請使用者實測
簡短列出這次改了什麼、要看哪幾點、哪些是模擬測的（沒用真滑鼠）。**等使用者說沒問題才往下**；使用者說「cmt」就是同意提交。

## 4. 補決策紀錄
這次有做「決定」（不是很小的調整）就在 `docs/11-決策紀錄.md` 最後加一條：`N. **標題**（日期）：原因一兩句。` 講到這次改動的文件（README、`docs/`）也要跟著改。

## 5. Commit
- 只 add 這次相關的檔案（不要 `git add -A`）。
- 訊息用中文一句話總結，結尾加系統提供的 Co-Authored-By 行。
- **不要自動 push**：使用者明確說要推上 GitHub 才 push。
- 完成後回報 commit 編號和 `git status --short` 是否乾淨。
