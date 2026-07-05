#!/bin/bash
# HiSuite Backup Decryptor — Mac 启动脚本
# 双击或在终端 ./bin/run.command 即可启动 GUI

set -e
DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DIR"

# Python 优先级 (找带 tkinter 的):
# 1. /usr/bin/python3                 系统 Python (Tk 8.5 太老, 跟 macOS 26 不兼容, 可能黑窗)
# 2. /opt/homebrew/bin/python3.13     brew python@3.13 + python-tk@3.13 (Tk 9.0+, 推荐)
# 3. /opt/homebrew/bin/python3.14     brew python@3.14 (但 brew 没 python-tk@3.14)
# 4. /opt/homebrew/bin/python3.12     brew python@3.12 + python-tk@3.12
# 5. /opt/homebrew/bin/python3.11     brew python@3.11 (历史稳定)
# 6. /opt/homebrew/bin/python3        brew default (latest, 可能没 tkinter)
# 7. /usr/local/bin/python3           官方安装包
# 8. PATH 里的 python3
find_python_with_tkinter() {
  local best=""
  local best_score=-1

  for cand in \
    "/opt/homebrew/bin/python3.13" \
    "/opt/homebrew/bin/python3.14" \
    "/opt/homebrew/bin/python3.12" \
    "/opt/homebrew/bin/python3.11" \
    "/usr/local/bin/python3" \
    "/opt/homebrew/bin/python3" \
    "$(command -v python3 2>/dev/null || true)" \
    "/usr/bin/python3" \
  ; do
    [ -x "$cand" ] || continue
    local tk_v=$("$cand" -c "
import tkinter
r = tkinter.Tk()
v = r.tk.call('info', 'patchlevel')
r.destroy()
# Tk 9.0+ 给 10 分, 8.6+ 给 5 分, 8.5 给 0 分
import re
m = re.match(r'(\d+)\.(\d+)', v)
major = int(m.group(1))
minor = int(m.group(2))
score = 0
if major >= 9: score = 10
elif major == 8 and minor >= 6: score = 5
elif major == 8 and minor == 5: score = 0
print(score)
" 2>/dev/null | tail -1)
    if [ -n "$tk_v" ] && [ "$tk_v" -gt "$best_score" ]; then
      best_score="$tk_v"
      best="$cand"
    fi
  done
  echo "$best"
}

PY="$(find_python_with_tkinter)"
if [ -z "$PY" ]; then
  echo "❌ 所有候选 Python 都没装 tkinter"
  echo "   修复方案 (二选一):"
  echo "   A) 用 pyenv 装 3.12:  pyenv install 3.12 && pyenv global 3.12"
  echo "   B) 装 brew tkinter:    brew install python-tk@3.12"
  exit 1
fi

echo "🚀 启动 HiSuite Backup Decryptor..."
echo "   工程: $DIR"
echo "   Python: $($PY --version 2>&1)"
echo "   关闭: 关掉窗口, 或 Ctrl+C"

exec "$PY" "$DIR/src/main_gui.py" "$@"
