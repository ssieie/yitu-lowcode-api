#!/usr/bin/env bash
# 把本工作区的技能源码同步到用户级技能目录。
# 用法: ./sync-skill.sh
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DST="${HOME}/.claude/skills/yitu-lowcode-api"

if [ ! -f "$SRC/SKILL.md" ]; then
  echo "找不到 $SRC/SKILL.md，请在技能源码目录内运行" >&2
  exit 1
fi

mkdir -p "$DST"
# --delete 保证删除的旧文件不会残留在安装目录；排除 __pycache__
rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' "$SRC/" "$DST/" 2>/dev/null \
  || {
    # Windows Git Bash 可能没有 rsync，退化为 rm + cp
    rm -rf "$DST/references" "$DST/scripts" "$DST/SKILL.md"
    cp -r "$SRC/SKILL.md" "$SRC/references" "$SRC/scripts" "$DST/"
    rm -rf "$DST/scripts/__pycache__"
  }

echo "已同步到 $DST"
find "$DST" -type f | sed "s|$DST/||" | sort
