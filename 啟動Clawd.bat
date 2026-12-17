@echo off
rem Double-click to start Clawd (desktop pet / mouse buddy). No console window stays open.
cd /d "%~dp0"
start "" pythonw "%~dp0src\clawd_pet.pyw"
