#!/bin/bash
# 启动科研工作台（macOS）：自动探测 Python ≥3.12 并校验 SQLite FTS5 trigram。
# 背景（反馈4-F4-1 的最终修法）：server.py 含 Python 3.12+ 语法（f-string 内反斜杠），
# 而 macOS 自带 /usr/bin/python3 是 3.9——它虽然 SQLite 带 trigram、能通过"≥3.9"的
# 低门槛探测，但一启动就 SyntaxError。所以本脚本：
#   1) 版本下限直接提到 3.12；
#   2) 探测路径覆盖 python.org 安装器、Homebrew（Apple Silicon/Intel）、uv 托管解释器；
#   3) 找不到时给出三种安装方案，找到后校验通过才启动。
cd "$(dirname "$0")" || exit 1
PORT=8765

probe() {  # 校验：版本 ≥3.12 且 SQLite 支持 FTS5 trigram
  "$1" -c 'import sys,sqlite3; assert sys.version_info>=(3,12); sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize="+chr(39)+"trigram"+chr(39)+")")' >/dev/null 2>&1
}

PY=""
for c in python3.13 python3.12 python3 \
         /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 \
         /usr/local/bin/python3.13 /usr/local/bin/python3.12 \
         /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
         "$HOME"/.local/share/uv/python/*/bin/python3* ; do
  if { command -v "$c" >/dev/null 2>&1 || [ -x "$c" ]; } && probe "$c"; then
    PY="$c"; break
  fi
done

if [ -z "$PY" ]; then
  echo "❌ 没找到可用的 Python（本程序需要 ≥3.12，且 SQLite 支持 FTS5 trigram）。"
  echo "   注意：macOS 自带的 /usr/bin/python3 是 3.9，跑不了本程序。"
  echo "   三种安装方案任选其一："
  echo "   1. 到 https://www.python.org/downloads/ 安装 Python 3.12+ 后重新双击"
  echo "   2. 已装 Homebrew：终端运行 brew install python@3.12"
  echo "   3. 已装 uv：终端运行 uv python install 3.12"
  read -r -p "按回车关闭..."
  exit 1
fi

echo "使用 Python：$PY ($("$PY" --version 2>&1))"
"$PY" -m hetu.server &
PID=$!
sleep 2
if kill -0 "$PID" 2>/dev/null; then
  open "http://127.0.0.1:$PORT"
  wait "$PID"
else
  echo "❌ 工作台启动失败。常见原因：8765 端口已被占用（可能已有一个工作台在跑，"
  echo "   浏览器打开 http://127.0.0.1:8765 即可使用）；其余请看上方报错。"
  read -r -p "按回车关闭..."
  exit 1
fi
