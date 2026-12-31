#!/bin/bash
# Mac 用：在 Finder 雙擊就能開 Clawd（等同 Windows 的 啟動Clawd.bat）。
# 找一個 tkinter 是 Tk 8.6 以上的 Python（系統內建的 /usr/bin/python3 是 Tk 8.5，小屋會是一片空白）。
# 想指定用哪個 Python：CLAWD_PYTHON=/路徑/python3 ./啟動Clawd.command
cd "$(dirname "$0")" || exit 1
for py in "$CLAWD_PYTHON" \
          /opt/homebrew/bin/python3 /opt/homebrew/bin/python3.1[0-9] \
          /usr/local/bin/python3 /usr/local/bin/python3.1[0-9] \
          /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
          "$HOME"/.local/bin/python3.1[0-9] "$HOME"/.local/bin/python3 \
          python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
  [ -n "$py" ] || continue
  command -v "$py" >/dev/null 2>&1 || continue
  if "$py" -c 'import sys, tkinter; sys.exit(0 if tkinter.TkVersion >= 8.6 else 1)' >/dev/null 2>&1; then
    nohup "$py" -X utf8 src/clawd_pet.pyw >/dev/null 2>&1 &
    disown
    echo "Clawd 開好了（用的是 $py）。這個終端機視窗可以關掉。"
    exit 0
  fi
done
echo "找不到 Tk 8.6 以上的 Python。請先在終端機執行：  brew install python-tk"
echo "（若 Homebrew 裝的是指定版本 Python，請執行對應的 brew install python-tk@3.x）"
echo "（按任意鍵關閉）"; read -r -n 1
