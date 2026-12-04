#!/usr/bin/env bash
# 一键复现「HH-721 转站 + SH-824 交班 + 补签回查 + 两本账核对」验收。
# 用临时数据库启动一个隔离后端，运行 scripts/verify_relocation_scenario.py 的 65 项断言，
# 结束后自动关闭后端。不影响 backend/runtime/workbench.sqlite3 的正式演示状态。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8011}"
TMP_DIR="$(mktemp -d)"
DB="$TMP_DIR/workbench.sqlite3"
PY="$ROOT/backend/.venv/bin/python"
if [ ! -x "$PY" ]; then
  PY="python3"
fi

echo "== 启动隔离后端：http://127.0.0.1:${PORT}  DB=${DB}"
WORKBENCH_DB="$DB" "$PY" -m uvicorn app.main:app \
  --app-dir "$ROOT/backend" --host 127.0.0.1 --port "$PORT" \
  >"$TMP_DIR/server.log" 2>&1 &
SRV=$!
cleanup() {
  kill "$SRV" 2>/dev/null || true
  wait "$SRV" 2>/dev/null || true
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

curl -s --retry 40 --retry-connrefused --retry-delay 1 \
  "http://127.0.0.1:${PORT}/api/health" >/dev/null

python3 "$ROOT/scripts/verify_relocation_scenario.py" --base-url "http://127.0.0.1:${PORT}"
