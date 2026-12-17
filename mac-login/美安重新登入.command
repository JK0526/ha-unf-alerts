#!/bin/bash
# Double-click to re-login. Uses your installed Google Chrome; downloads no browser.
cd "$(dirname "$0")" || exit 1
VENV="$HOME/.unf-alerts/venv"
if [ ! -x "$VENV/bin/python" ]; then
  echo "第一次使用：建立執行環境…"
  mkdir -p "$HOME/.unf-alerts"
  python3 -m venv "$VENV" || { echo "無法建立 Python 環境"; read -r -p "按 Enter 關閉"; exit 1; }
fi
if ! "$VENV/bin/python" -c "import playwright" 2>/dev/null; then
  "$VENV/bin/python" -m pip install --quiet playwright || { echo "安裝 playwright 失敗"; read -r -p "按 Enter 關閉"; exit 1; }
fi
"$VENV/bin/python" login_helper.py
read -r -p "按 Enter 關閉"
