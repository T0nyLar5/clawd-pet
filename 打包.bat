@echo off
chcp 65001 >nul
rem Rebuild Clawd.exe from src\clawd_pet.pyw (PyInstaller, one-folder mode)
cd /d "%~dp0"
setlocal

echo.
echo  === 重新打包 Clawd.exe ===
echo.

rem 1. 先把正在跑的 Clawd.exe 關掉，不然檔案會被鎖住
taskkill /im Clawd.exe /f >nul 2>&1

rem 2. 保留 exe 旁邊的設定，打包會清空整個資料夾
if exist "Clawd\settings.json" copy /y "Clawd\settings.json" "%TEMP%\clawd_settings_backup.json" >nul

rem 3. 沒有圖示就重新畫一個
if not exist "src\clawd.ico" python src\clawd_pet.pyw --icon src\clawd.ico

rem 4. 打包：輸出到「Clawd」資料夾，暫存檔放在 build
python -m PyInstaller --noconfirm --clean --windowed --onedir --name Clawd ^
  --icon "%~dp0src\clawd.ico" --distpath "%~dp0." --workpath "%~dp0build" --specpath "%~dp0build" ^
  --hidden-import clawd_house --hidden-import pixel_ui --hidden-import platform_win --hidden-import i18n --add-data "%~dp0licenses;licenses" --add-data "%~dp0src\lang;lang" --exclude-module numpy ^
  src\clawd_pet.pyw
if errorlevel 1 (
  echo.
  echo  打包失敗，請看上面的錯誤訊息。
  pause
  exit /b 1
)

rem 5. 把設定放回去
if exist "%TEMP%\clawd_settings_backup.json" (
  copy /y "%TEMP%\clawd_settings_backup.json" "Clawd\settings.json" >nul
  del "%TEMP%\clawd_settings_backup.json"
)

echo.
echo  完成！新的 Clawd.exe 在「Clawd」資料夾裡。
echo.
pause
