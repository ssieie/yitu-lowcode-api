#!/usr/bin/env bash
# 把技能源码打包成 yitu-lowcode-api.zip（zip 内保留 yitu-lowcode-api/ 顶层目录）。
# 用法: ./package-skill.sh
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="$SRC/yitu-lowcode-api.zip"
PY="$(command -v python || command -v python3)"

"$PY" - "$SRC" "$OUT" <<'PYEOF'
import os, sys, zipfile

src, out = sys.argv[1], sys.argv[2]
top = 'yitu-lowcode-api'
items = ['SKILL.md', 'references', 'scripts']

with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
    for item in items:
        path = os.path.join(src, item)
        if os.path.isfile(path):
            z.write(path, f'{top}/{item}')
        else:
            for root, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if d != '__pycache__']
                for f in files:
                    if f.endswith('.pyc'):
                        continue
                    full = os.path.join(root, f)
                    z.write(full, f'{top}/' + os.path.relpath(full, src).replace(os.sep, '/'))
print(f'已打包 {out}')
PYEOF

"$PY" - "$OUT" <<'PYEOF'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    for i in z.infolist():
        print(f'{i.file_size:>7}  {i.filename}')
PYEOF
