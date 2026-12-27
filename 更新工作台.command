#!/bin/bash
# 增量更新：先备份本地数据，再 git pull 只更新代码。
# 初始化设置、收藏、文献库都在本地文件里（已被 .gitignore 排除），pull 不会覆盖。
cd "$(dirname "$0")" || exit 1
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
else
  echo ""
  echo "❌ 更新失败，本地数据未受影响（备份在 $BACKUP）。"
  echo "常见原因：网络不通，或本地改过代码文件导致冲突。"
  echo "回退方法：如需恢复数据，把 $BACKUP 里的文件拷回原位置即可；"
  echo "代码冲突可先运行 git stash 再重试本脚本，或联系维护者。"
fi
read -r -p "按回车关闭..."
