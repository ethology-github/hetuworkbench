#!/bin/bash
# 启动科研工作台：自动探测可用 Python，不依赖裸 python3。
# macOS 自带 python3 可能版本过低、SQLite 不带 FTS5 trigram，或双击时 PATH 里没有 Homebrew。
cd "$(dirname "$0")" || exit 1

probe() {
  "$1" -c 'import sys,sqlite3; assert sys.version_info>=(3,9); sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize="+chr(39)+"trigram"+chr(39)+")")' >/dev/null 2>&1
}

PY=""
for c in python3.12 python3.11 python3.10 python3.9 python3 \
         /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11 /opt/homebrew/bin/python3.10 /opt/homebrew/bin/python3 \
         /usr/local/bin/python3.12 /usr/local/bin/python3.11 /usr/local/bin/python3.10 /usr/local/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12 \
         /Library/Frameworks/Python.framework/Versions/3.11/bin/python3.11 \
         /Library/Frameworks/Python.framework/Versions/3.10/bin/python3.10; do
  if command -v "$c" >/dev/null 2>&1 && probe "$c"; then
    PY="$c"
    break
  fi
done

if [ -z "$PY" ]; then
  echo "❌ 没找到可用的 Python（需要 3.9+，且 SQLite 支持 FTS5 trigram）。"
  echo "macOS 自带的 python3 往往不满足，请安装 Python 3.12 后再双击本脚本："
  echo "  方法一：到 https://www.python.org/downloads/ 下载安装 Python 3.12"
  echo "  方法二：已装 Homebrew 的，终端运行 brew install python@3.12"
  read -r -p "按回车关闭..."
  exit 1
fi

echo "使用 Python：$PY ($("$PY" --version 2>&1))"
"$PY" -m hetu.server &
PID=$!
sleep 2
if kill -0 "$PID" 2>/dev/null; then
  open http://127.0.0.1:8765
  wait "$PID"
else
  echo "❌ 工作台启动失败，请看上面的报错（常见为 8765 端口被占用）。"
  read -r -p "按回车关闭..."
  exit 1
fi
