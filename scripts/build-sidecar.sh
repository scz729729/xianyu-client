#!/usr/bin/env bash
# Build FastAPI sidecar with PyInstaller and place into src-tauri/binaries/
# Target platforms for this project: Windows + macOS (Linux not maintained).
# Naming convention (Tauri externalBin):
#   fastapi-server-x86_64-apple-darwin
#   fastapi-server-aarch64-apple-darwin
#   fastapi-server-x86_64-pc-windows-msvc.exe
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

TARGET="${1:-}"
if [[ -z "$TARGET" ]]; then
  OS="$(uname -s)"
  ARCH="$(uname -m)"
  case "$OS-$ARCH" in
    Darwin-arm64) TARGET="aarch64-apple-darwin" ;;
    Darwin-x86_64) TARGET="x86_64-apple-darwin" ;;
    Linux-x86_64) TARGET="x86_64-unknown-linux-gnu" ;;
    Linux-aarch64) TARGET="aarch64-unknown-linux-gnu" ;;
    MINGW*|MSYS*|CYGWIN*) TARGET="x86_64-pc-windows-msvc" ;;
    *) echo "Unknown platform; pass target triple explicitly"; exit 1 ;;
  esac
fi

echo "[build-sidecar] target=$TARGET"
PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || PY=python
"$PY" -m pip install -q pyinstaller

# Playwright: QR login uses channel="chrome" (system Google Chrome).
# We still need the Playwright Python package + its Node driver inside the
# sidecar (collected by pyinstaller.spec). Browser binaries are NOT copied
# into the bundle (size). install-deps may no-op on macOS runners.
echo "[build-sidecar] ensuring playwright driver tooling..."
"$PY" -c "import playwright; print('playwright', getattr(playwright, '__version__', '?'))" \
  || { echo "ERROR: playwright not importable; install backend/requirements.txt first"; exit 1; }
[[ -n "${SKIP_PW_INSTALL:-}" ]] || "$PY" -m playwright install-deps 2>/dev/null || echo "[build-sidecar] playwright install-deps skipped/noop"
# Optional: download chromium for CI sanity only — NOT bundled into sidecar.
# Runtime QR login uses system Chrome via channel=chrome.
[[ -n "${SKIP_PW_INSTALL:-}" ]] || "$PY" -m playwright install 2>/dev/null || echo "[build-sidecar] playwright install skipped/noop"

"$PY" -m PyInstaller --noconfirm --clean backend/pyinstaller.spec

OUT_DIR="$ROOT/src-tauri/binaries"
mkdir -p "$OUT_DIR"
SRC="$ROOT/dist/fastapi-server"
NAME="fastapi-server-$TARGET"
if [[ "$TARGET" == *windows* ]]; then
  NAME="${NAME}.exe"
  SRC="${SRC}.exe"
fi
test -f "$SRC" || { echo "missing $SRC"; ls -la "$ROOT/dist" || true; exit 1; }
cp -f "$SRC" "$OUT_DIR/$NAME"
chmod +x "$OUT_DIR/$NAME" || true
echo "[build-sidecar] wrote $OUT_DIR/$NAME"
echo "Remember: tauri.conf.json externalBin is 'binaries/fastapi-server' (triple suffix added by Tauri)."
