#!/usr/bin/env bash
# 把本工作区的技能源码同步到用户级技能目录（默认同时同步 Claude Code 与 Antigravity/通用 .agents 目录）。
# 用法:
#   ./sync-skill.sh                        # 同步到默认目录 (~/.claude/skills 与 ~/.agents/skills)
#   ./sync-skill.sh <skills目录> [...]     # 仅同步到指定的 skills 父目录
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_NAME="yitu-lowcode-api"

if [ ! -f "$SRC/SKILL.md" ]; then
  echo "找不到 $SRC/SKILL.md，请在技能源码目录内运行" >&2
  exit 1
fi

TARGETS=()
if [ "$#" -gt 0 ]; then
  for dir in "$@"; do
    dir="${dir%/}"
    if [[ "$(basename "$dir")" == "$SKILL_NAME" ]]; then
      TARGETS+=("$dir")
    else
      TARGETS+=("$dir/$SKILL_NAME")
    fi
  done
else
  # 优先同步真实目录 .agents，再检测 .claude（若为指向同一目录的 junction/symlink 会自动跳过）
  TARGETS=(
    "${HOME}/.agents/skills/${SKILL_NAME}"
    "${HOME}/.claude/skills/${SKILL_NAME}"
  )
fi

resolve_real() {
  local p="$1"
  local py=""
  py="$(command -v python || command -v python3 || true)"
  if [ -n "$py" ]; then
    # Windows 下同时兼容 junction、symlink 与大小写不敏感路径
    "$py" -B -c 'import os, sys; print(os.path.normcase(os.path.realpath(sys.argv[1])))' "$p"
  elif [ -d "$p" ]; then
    (cd "$p" && pwd -P)
  else
    printf '%s\n' "$p"
  fi
}

sync_one() {
  local dst="$1"
  mkdir -p "$dst"

  if command -v rsync >/dev/null 2>&1; then
    # 仅同步技能产物（SKILL.md / references / scripts），避免带入 .git、.workbuddy、zip 等仓库文件
    rsync -a --exclude '__pycache__' --exclude '*.pyc' "$SRC/SKILL.md" "$dst/"
    rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' "$SRC/references/" "$dst/references/"
    rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' "$SRC/scripts/" "$dst/scripts/"
  else
    # Windows Git Bash 可能没有 rsync，退化为 rm + cp
    rm -rf "$dst/SKILL.md" "$dst/references" "$dst/scripts"
    cp -r "$SRC/SKILL.md" "$SRC/references" "$SRC/scripts" "$dst/"
    find "$dst" \( -name '__pycache__' -o -name '*.pyc' \) -exec rm -rf {} + 2>/dev/null || true
  fi

  echo "已同步到 $dst"
  find "$dst" -type f | sed "s|^$dst/|  |" | sort
}

SEEN_REALS=()
for dst in "${TARGETS[@]}"; do
  real="$(resolve_real "$dst")"
  dup=false
  for seen in "${SEEN_REALS[@]+"${SEEN_REALS[@]}"}"; do
    if [ "$seen" = "$real" ]; then
      dup=true
      break
    fi
  done
  if [ "$dup" = true ]; then
    echo "跳过 $dst（已指向同一目录: $real）"
    continue
  fi
  SEEN_REALS+=("$real")
  sync_one "$dst"
done
