#!/bin/bash
# 增量更新：先备份本地数据，再 git pull 只更新代码。
# 初始化设置、收藏、文献库都在本地文件里（已被 .gitignore 排除），pull 不会覆盖。
cd "$(dirname "$0")" || exit 1

# 同启动脚本：自动探测可用 Python（3.9+ 且 SQLite 支持 FTS5 trigram），不依赖裸 python3。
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

STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP="data/backup-$STAMP"
mkdir -p "$BACKUP"
echo "正在备份本地数据到 $BACKUP ..."
for f in config/local.json config/profile.json data/hetu.db data/top_state.json data/wiki_state.json; do
  [ -f "$f" ] && cp "$f" "$BACKUP/"
done
for d in data/wiki data/guanlan data/audio; do
  [ -d "$d" ] && cp -R "$d" "$BACKUP/"
done
echo "备份完成。正在拉取新版本（只更新代码）..."
if git pull --ff-only; then
  echo ""
  echo "✅ 更新完成，当前版本：$(cat VERSION 2>/dev/null || echo 未知)"
  echo "你的初始化设置、收藏与文献库已保留。请关闭旧的工作台窗口，重新双击「启动工作台.command」。"
  if [ -n "$PY" ]; then
    echo "启动时将使用 Python：$PY ($("$PY" --version 2>&1))"
  else
    echo "⚠️ 没探测到可用的 Python（需要 3.9+ 且 SQLite 支持 FTS5 trigram），启动前请先安装 Python 3.12：https://www.python.org/downloads/ 或 brew install python@3.12"
  fi
else
  echo ""
  echo "❌ 更新失败，本地数据未受影响（备份在 $BACKUP）。"
  echo "常见原因：网络不通，或本地改过代码文件导致冲突。"
  echo "回退方法：如需恢复数据，把 $BACKUP 里的文件拷回原位置即可；"
  echo "代码冲突可先运行 git stash 再重试本脚本，或联系维护者。"
fi
read -r -p "按回车关闭..."
