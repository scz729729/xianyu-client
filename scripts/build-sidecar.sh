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
python3 -m pip install -q pyinstaller
python3 -m PyInstaller --noconfirm --clean backend/pyinstaller.spec

OUT_DIR="$ROOT/src-tauri/binaries"
mkdir -p "$OUT_DIR"
SRC="$ROOT/dist/fastapi-server"
NAME="fastapi-server-$TARGET"
if [[ "$TARGET" == *windows* ]]; then
  NAME="${NAME}.exe"
  SRC="${SRC}.exe"
fi
cp -f "$SRC" "$OUT_DIR/$NAME"
chmod +x "$OUT_DIR/$NAME" || true
echo "[build-sidecar] wrote $OUT_DIR/$NAME"
echo "Remember: tauri.conf.json externalBin is 'binaries/fastapi-server' (triple suffix added by Tauri)."
